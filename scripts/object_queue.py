#!/usr/bin/env python3
"""CIR-01 (research fork, D4 + D5): a dynamic queue of objects, shared by GitHub runners through git refs.

The P1A pool (scripts/mutation_pool.py) is used as it is: its write-once log interface, the fold that derives the
state of a task from the log (task_state, fold), the claim (create claims/<task>/<epoch+1>; a newer epoch fences every
older one), the content check of a result (result_problem) and the Heartbeat. What is new here is only:

  GitRefLog  the log on a git remote: a record is a blob, its name a ref under refs/<namespace>/; a record is created
             with a create-only push (--force-with-lease=<ref>:), which the server refuses atomically when the ref
             exists, so of two workers that claim the same epoch exactly one wins (measured on the fork: 6 concurrent
             creates, 1 winner). A ref is never moved or replaced; a record whose digest does not match is ignored.
  tasks      the task set: the objects (object-id/1) of the catalogue, a task holding whole objects (a small object is
             bundled with others of its file up to min_task_seconds), the cost from measured seconds per mutant
  worker     one prepared go-mutants session (tools/objmutexec, D5) per worker, then claim -> measure -> result, until
             every task is final; the worker checks that its session's catalogue is the task set's
  finalize   every task DONE (else refused), every catalogued mutant measured exactly once, the result per object

Time: a lease is judged by wall clock across machines. A lease that runs out too early (clock skew, a slow push) only
costs a repeated measurement: the newer epoch fences the older one, so a result is never accepted twice. Correctness
does not depend on the clocks.

Refusals print `REFUSED <CODE>: detail` and exit 2.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import threading
import time
from collections import Counter
from pathlib import Path
from typing import Any, Callable

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mutation_pool as mp  # noqa: E402  (unchanged: the log interface, fold, claim, result_problem, Heartbeat)
import object_mutation as om  # noqa: E402  (attribution to object-id/1, the per-object report)

TASKSET_SCHEMA = "object-queue-task-set/1"
FINAL_SCHEMA = "object-queue-final/1"
EXECUTOR_RULES = "tools/objmutexec/covering-tests-then-kill/1"
STATUS_OUTCOME = {
    "KILLED": "killed",
    "LIVED": "survived",
    "TIMED OUT": "timed-out",
    "NOT COVERED": "survived",
    "NOT VIABLE": "not-viable",
}


# --------------------------------------------------------------------------- the log on git refs


class GitRefLog(mp.Log):
    """mutation_pool.Log on a git remote: write_once, records, one and sealed, read from a refreshed snapshot."""

    def __init__(
        self,
        repo: str | Path,
        remote: str,
        namespace: str,
        clock: Callable[[], float] = time.time,
        git: Callable[..., subprocess.CompletedProcess] | None = None,
    ):
        """repo: a local clone that holds the objects; remote: where the refs live; namespace: refs/<namespace>/."""
        super().__init__(repo, clock=clock, wall=clock)
        self.repo, self.remote, self.ns = str(repo), remote, namespace.strip("/")
        self.mirror = "refs/objq-mirror/" + self.ns
        self.snapshot: dict[str, dict] = {}
        self._git = git or self._run
        # CIR-01 P3 work stealing: records may also live on per-worker log branches (refs/<ns>/log/<worker>, one
        # writer, fast-forward only); a blob already parsed is not parsed again; records() reads an index
        self.refs: list[str] = (
            []
        )  # every ref of the namespace on the remote, as of the last refresh
        self.branches: dict[str, str] = {}  # worker -> tip commit of its log branch
        self.duplicates: list[str] = (
            []
        )  # a record path found in two places (never written so: refused by finalize)
        self._blobs: dict[str, dict | None] = {}
        self._index: dict[str, dict[str, dict]] | None = None
        self._lock = threading.RLock()
        self._append_lock = threading.Lock()
        self._own_tip: dict[str, str] = {}

    def _run(
        self, *args: str, data: bytes | None = None, env: dict | None = None
    ) -> subprocess.CompletedProcess:
        """git in the repo, output captured."""
        return subprocess.run(
            ["git", "-C", self.repo, *args],
            input=data,
            capture_output=True,
            check=False,
            env={**os.environ, **env} if env else None,
        )

    def _put(self, rel: str, rec: dict) -> None:
        """A record written by this process, into the snapshot and its index."""
        with self._lock:
            self.snapshot[rel] = rec
            self._index = None

    def ref(self, rel: str) -> str:
        """The remote ref of a record."""
        return f"refs/{self.ns}/{rel}"

    def write_once(self, rel: str, body: dict) -> bool:
        """Create the record rel with body (stamped, digested); False if it exists already. Retried, then refused."""
        rec = {
            "schema": mp.RECORD_SCHEMA,
            **body,
            "at": self.clock(),
            "wall": self.wall(),
        }
        rec["digest"] = mp.digest(rec)
        blob = self._git("hash-object", "-w", "--stdin", data=mp.canon(rec))
        if blob.returncode:
            raise mp.PoolError(
                "LOG_IO",
                f"{rel}: hash-object: {blob.stderr.decode(errors='replace').strip()}",
            )
        sha, ref = blob.stdout.decode().strip(), self.ref(rel)
        for attempt in range(5):
            r = self._git(
                "push",
                "--porcelain",
                self.remote,
                f"--force-with-lease={ref}:",
                f"{sha}:{ref}",
            )
            text = r.stdout.decode(errors="replace") + r.stderr.decode(errors="replace")
            line = next(
                (x for x in text.splitlines() if ref in x and x[:1] in "*!= "), ""
            )
            if r.returncode == 0 and line.startswith("*"):
                self._put(rel, rec)
                return True
            if line.startswith("!") and (
                "already exists" in line or "stale info" in line
            ):
                return False
            if attempt == 4:
                raise mp.PoolError("LOG_IO", f"{rel}: push: {text.strip()[-400:]}")
            time.sleep(1.0 * (attempt + 1))
        return False  # not reached

    def write_many(self, items: list[tuple[str, dict]]) -> bool:
        """Create several records in ONE atomic push (git push --atomic, a create-only lease per ref): all are created,
        or none (False when one of them exists already; last_conflicts then names those that exist, as far as the
        push said). Retried on an I/O error, then refused.
        """
        self.last_conflicts: list[str] = []
        recs, specs = [], []
        for rel, body in items:
            rec = {
                "schema": mp.RECORD_SCHEMA,
                **body,
                "at": self.clock(),
                "wall": self.wall(),
            }
            rec["digest"] = mp.digest(rec)
            blob = self._git("hash-object", "-w", "--stdin", data=mp.canon(rec))
            if blob.returncode:
                raise mp.PoolError(
                    "LOG_IO",
                    f"{rel}: hash-object: {blob.stderr.decode(errors='replace').strip()}",
                )
            ref = self.ref(rel)
            recs.append((rel, rec))
            specs += [
                f"--force-with-lease={ref}:",
                f"{blob.stdout.decode().strip()}:{ref}",
            ]
        leases = [x for x in specs if x.startswith("--")]
        refspecs = [x for x in specs if not x.startswith("--")]
        for attempt in range(5):
            r = self._git(
                "push", "--porcelain", "--atomic", self.remote, *leases, *refspecs
            )
            text = r.stdout.decode(errors="replace") + r.stderr.decode(errors="replace")
            if r.returncode == 0:
                for rel, rec in recs:
                    self._put(rel, rec)
                return True
            if "already exists" in text or "stale info" in text:
                # the records whose ref exists already (the others are refused only because the push is atomic)
                self.last_conflicts = [
                    rel
                    for rel, _ in recs
                    if any(
                        self.ref(rel) in ln
                        and ("already exists" in ln or "stale info" in ln)
                        for ln in text.splitlines()
                    )
                ]
                return False
            if attempt == 4:
                raise mp.PoolError("LOG_IO", f"atomic push: {text.strip()[-400:]}")
            time.sleep(1.0 * (attempt + 1))
        return False  # not reached

    def refresh(self) -> None:
        """Read every record of the namespace from the remote (one fetch), verifying each digest: a ref that names a
        blob is one record; a log branch (log/<worker>) holds the records of one worker as files of its tip tree.
        A blob parsed before is not parsed again."""
        f = self._git(
            "fetch",
            "--no-tags",
            "--prune",
            self.remote,
            f"+refs/{self.ns}/*:{self.mirror}/*",
        )
        if f.returncode:
            raise mp.PoolError(
                "LOG_IO", f"fetch: {f.stderr.decode(errors='replace').strip()[-400:]}"
            )
        listing = self._git(
            "for-each-ref",
            "--format=%(objectname) %(objecttype) %(refname)",
            self.mirror + "/",
        )
        entries: list[tuple[str, str]] = []  # (blob sha, record path)
        refs, branches = [], {}
        for ln in listing.stdout.decode().splitlines():
            if not ln:
                continue
            sha, kind, name = ln.split(" ", 2)
            rel = name[len(self.mirror) + 1 :]
            refs.append(rel)
            if kind == "commit" and rel.startswith("log/"):
                branches[rel[len("log/") :]] = sha
                tree = self._git("ls-tree", "-r", sha)
                for t in tree.stdout.decode().splitlines():
                    meta, path = t.split("\t", 1)
                    entries.append((meta.split()[2], path))
            elif kind == "blob":
                entries.append((sha, rel))
        first_rel: dict[str, str] = {}
        for sha, rel in entries:
            first_rel.setdefault(sha, rel)
        new = sorted({sha for sha, _ in entries if sha not in self._blobs})
        if new:
            cat = self._git(
                "cat-file", "--batch", data="".join(x + "\n" for x in new).encode()
            )
            out, pos = cat.stdout, 0
            for sha in new:
                nl = out.index(b"\n", pos)
                header = out[pos:nl].decode().split()
                size = int(header[2]) if len(header) == 3 else -1
                content = out[nl + 1 : nl + 1 + size] if size >= 0 else b""
                pos = nl + 1 + max(size, 0) + (1 if size >= 0 else 0)
                self._blobs[sha] = self._parse(content, first_rel[sha])
        snap: dict[str, dict] = {}
        dups = []
        for sha, rel in entries:
            rec = self._blobs.get(sha)
            if rec is None:
                continue
            if rel in snap and snap[rel] != rec:
                dups.append(rel)
                continue
            snap[rel] = rec
        with self._lock:
            self.snapshot, self.refs, self.branches = snap, refs, branches
            self.duplicates = sorted(set(dups))
            self._index = None

    def append(self, worker: str, items: list[tuple[str, dict]]) -> None:
        """Add records to this worker's log branch (refs/<ns>/log/<worker>) as one commit, fast-forward only: the
        push leases the tip this process wrote last, so a second writer of the branch is refused, never merged.
        Every commit also renews alive/<worker>.json (the worker's last sign of life).
        """
        with self._append_lock:
            ref = self.ref(f"log/{worker}")
            tip = self._own_tip.get(worker, "")
            stamped = []
            for rel, body in items + [
                (f"alive/{worker}.json", {"kind": "alive", "worker": worker})
            ]:
                rec = {
                    "schema": mp.RECORD_SCHEMA,
                    **body,
                    "at": self.clock(),
                    "wall": self.wall(),
                }
                rec["digest"] = mp.digest(rec)
                stamped.append((rel, rec))
            # a private index in the git directory, by an absolute path (a relative GIT_INDEX_FILE would be read
            # against the directory git runs in, and a worktree's .git is a file)
            gitdir = self._ok(self._git("rev-parse", "--absolute-git-dir"), "rev-parse")
            idx = os.path.join(
                gitdir, f"objq-index-{os.getpid()}-{threading.get_ident()}"
            )
            env = {"GIT_INDEX_FILE": idx}
            try:
                if tip:
                    self._ok(self._git("read-tree", tip, env=env), "read-tree")
                else:
                    self._ok(self._git("read-tree", "--empty", env=env), "read-tree")
                for rel, rec in stamped:
                    blob = self._ok(
                        self._git("hash-object", "-w", "--stdin", data=mp.canon(rec)),
                        "hash-object",
                    )
                    self._ok(
                        self._git(
                            "update-index",
                            "--add",
                            "--cacheinfo",
                            f"100644,{blob},{rel}",
                            env=env,
                        ),
                        "update-index",
                    )
                tree = self._ok(self._git("write-tree", env=env), "write-tree")
            finally:
                try:
                    os.unlink(idx)
                except FileNotFoundError:
                    pass
            parent = ["-p", tip] if tip else []
            commit = self._ok(
                self._git(
                    "commit-tree",
                    tree,
                    *parent,
                    "-m",
                    f"objq {worker}",
                    env={
                        "GIT_AUTHOR_NAME": "objq",
                        "GIT_AUTHOR_EMAIL": "objq@invalid",
                        "GIT_COMMITTER_NAME": "objq",
                        "GIT_COMMITTER_EMAIL": "objq@invalid",
                    },
                ),
                "commit-tree",
            )
            for attempt in range(5):
                r = self._git(
                    "push",
                    "--porcelain",
                    self.remote,
                    f"--force-with-lease={ref}:{tip}",
                    f"{commit}:{ref}",
                )
                text = r.stdout.decode(errors="replace") + r.stderr.decode(
                    errors="replace"
                )
                if r.returncode == 0:
                    break
                if (
                    "stale info" in text
                    or "already exists" in text
                    or "non-fast-forward" in text
                ):
                    raise mp.PoolError(
                        "LOG_BRANCH", f"{ref}: another writer moved the branch"
                    )
                if attempt == 4:
                    raise mp.PoolError("LOG_IO", f"{ref}: push: {text.strip()[-400:]}")
                time.sleep(1.0 * (attempt + 1))
            self._own_tip[worker] = commit
            for rel, rec in stamped:
                self._put(rel, rec)

    def _ok(self, r: subprocess.CompletedProcess, what: str) -> str:
        """The output of a local git command, or a refusal."""
        if r.returncode:
            raise mp.PoolError(
                "LOG_IO", f"{what}: {r.stderr.decode(errors='replace').strip()[-300:]}"
            )
        return r.stdout.decode().strip()

    def _parse(self, content: bytes, rel: str) -> dict | None:
        """A record from its bytes, or None if it is not one (remembered in corrupt)."""
        try:
            rec = json.loads(content)
        except ValueError:
            rec = None
        if not isinstance(rec, dict) or rec.get("digest") != mp.digest(
            {k: v for k, v in rec.items() if k != "digest"}
        ):
            self.corrupt.append(rel)
            return None
        return rec

    def records(self, rel: str) -> dict[str, dict]:
        """{name: record} of the records directly under rel (from an index of the snapshot, built once per change)."""
        with self._lock:
            if self._index is None:
                index: dict[str, dict[str, dict]] = {}
                for k in sorted(self.snapshot):
                    d, _, n = k.rpartition("/")
                    index.setdefault(d, {})[n] = self.snapshot[k]
                self._index = index
            return dict(self._index.get(rel.rstrip("/"), {}))

    def one(self, rel: str) -> dict | None:
        """The record at rel, if it exists and is valid."""
        return self.snapshot.get(rel)

    def delete_all(self) -> int:
        """Delete every ref of the namespace on the remote (after the log was saved); the count deleted."""
        self.refresh()
        refs = [self.ref(rel) for rel in self.refs]
        for i in range(0, len(refs), 200):
            r = self._git("push", self.remote, *(":" + x for x in refs[i : i + 200]))
            if r.returncode:
                raise mp.PoolError(
                    "LOG_IO",
                    f"delete: {r.stderr.decode(errors='replace').strip()[-400:]}",
                )
        return len(refs)


# --------------------------------------------------------------------------- the task set


def tree_of(repo: str) -> str:
    """The tree id of HEAD: what is measured."""
    return subprocess.run(
        ["git", "-C", repo, "rev-parse", "HEAD^{tree}"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def make_tasks(
    catalogue: dict,
    inventory: dict,
    module: str,
    root: str,
    cost: dict,
    tree: str,
    tools: dict,
    jobs: int,
    min_task_seconds: float,
    max_task_seconds: float = float("inf"),
    selection: dict | None = None,
    covering: dict | None = None,
) -> dict:
    """Whole objects as tasks, the dearest first; the small objects of a file bundled up to min_task_seconds.

    An object dearer than max_task_seconds is cut into parts (its mutants in source order); the parts are tasks of
    their own, the result stays the object's (finalize and the report attribute by the catalogue, not by the task).
    """
    all_muts = om.catalogue_mutants(catalogue)
    owner = om.attribute(all_muts, inventory, module, root)
    muts = (
        selected_mutants(all_muts, owner, selection, covering, module)
        if selection
        else all_muts
    )
    groups: dict[tuple[str, str], list[dict]] = {}
    for m in muts:
        # a mutant in no single object is a group of its file's own: measured, never attributed
        key = (m["path"], owner[m["id"]] or f"unattributed:{m['path']}")
        groups.setdefault(key, []).append(m)

    def seconds(ms: list[dict]) -> float:
        spm = (
            cost["files"]
            .get(ms[0]["path"], {})
            .get("seconds_per_mutant", cost["default_seconds_per_mutant"])
        )
        return spm * len(ms) / max(1, jobs)

    units = sorted(groups.items(), key=lambda kv: (-seconds(kv[1]), kv[0]))
    bundles: list[tuple[list[str], list[dict]]] = []
    open_by_file: dict[str, int] = {}
    for (path, oid), ms in list(units):
        n = (
            math.ceil(seconds(ms) / max_task_seconds)
            if seconds(ms) > max_task_seconds
            else 1
        )
        if n > 1:
            units.remove(((path, oid), ms))
            ordered = sorted(ms, key=lambda m: (m["start_byte"], m["id"]))
            size = math.ceil(len(ordered) / n)
            for k in range(0, len(ordered), size):
                bundles.append(
                    (
                        [f"{oid}#part{k // size + 1}/{math.ceil(len(ordered) / size)}"],
                        ordered[k : k + size],
                    )
                )
    for (path, oid), ms in units:
        i = open_by_file.get(path)
        if i is not None and seconds(bundles[i][1]) < min_task_seconds:
            bundles[i][0].append(oid)
            bundles[i][1].extend(ms)
            continue
        bundles.append(([oid], list(ms)))
        open_by_file[path] = len(bundles) - 1
    input_hash = mp.digest(
        {
            "tree": tree,
            "catalogue": om.digest(catalogue["mutants"]),
            "tools": tools,
            "rules": EXECUTOR_RULES,
        },
        mp.INPUT_PREFIX,
    )
    tasks = []
    for objs, ms in bundles:
        expected = sorted(m["id"] for m in ms)
        body: dict[str, Any] = {"objects": sorted(objs), "expected": expected}
        tasks.append(
            {
                "task_id": mp.digest(body, mp.TASK_PREFIX),
                **body,
                "input_merkle_hash": input_hash,
                "cost": round(seconds(ms), 3),
                "unit": {
                    "pkg": ms[0].get("package", ""),
                    "files": sorted({m["path"] for m in ms}),
                },
            }
        )
    tasks.sort(key=lambda t: (-t["cost"], t["task_id"]))
    ts_body: dict[str, Any] = {
        "schema": TASKSET_SCHEMA,
        "tree": tree,
        "tools": tools,
        "catalogue_digest": om.digest(catalogue["mutants"]),
        "catalogue_ids": sorted(m["id"] for m in all_muts),
        "tasks": tasks,
    }
    if selection:
        # diff mode: the tasks hold the selected mutants only; the session still prepares the whole catalogue
        ts_body["selected_ids"] = sorted(m["id"] for m in muts)
        ts_body["selection"] = {
            k: selection[k] for k in ("base", "head", "full", "include")
        } | {
            "digest": om.digest(selection),
            "tests_covering_nothing": tests_covering_nothing(
                all_muts, selection, covering, module
            ),
        }
    return {**ts_body, "plan_digest": mp.digest(ts_body)}


def planned_ids(ts: dict) -> list[str]:
    """The mutants the task set measures: its selection in diff mode, else its whole catalogue."""
    ids: list[str] = ts.get("selected_ids", ts["catalogue_ids"])
    return ids


def selected_mutants(
    muts: list[dict],
    owner: dict[str, str | None],
    selection: dict,
    covering: dict | None,
    module: str,
) -> list[dict]:
    """The mutants an object-diff-selection/1 reaches (scripts/object_diff.py).

    Whole packages: every mutant of the package. Objects: the mutants attributed to them. Changed test functions: the
    objects of their own package (mutation_plan selects that package for a test change) whose mutants they cover in
    the covering map of the prepared session; so a test change reaches what it tests, not its whole package.
    """
    if selection.get("schema") != "object-diff-selection/1":
        raise mp.PoolError("SELECTION", "not an object-diff-selection/1")
    whole = set(selection["packages"])
    objs = set(selection["objects"])
    tests = selection.get("tests", {})
    if tests:
        if not covering:
            raise mp.PoolError(
                "SELECTION", "changed tests need the covering map of the session"
            )
        names = [tuple(t) for t in covering["tests"]]
        wanted = {
            i
            for i, (pkg, name) in enumerate(names)
            for d, ts_ in tests.items()
            if pkg in (f"{module}/{d}", f"{module}/{d}_test") and name in ts_
        }
        for m in muts:
            if owner[m["id"]] and wanted & set(covering["covering"].get(m["id"], [])):
                if os.path.dirname(m["path"]) in tests:
                    objs.add(owner[m["id"]])  # type: ignore[arg-type]
    return [
        m
        for m in muts
        if os.path.dirname(m["path"]) in whole or (owner[m["id"]] in objs)
    ]


def tests_covering_nothing(
    muts: list[dict], selection: dict, covering: dict | None, module: str
) -> list[str]:
    """The changed test functions that cover no mutant of their package in this session: said, not swallowed.

    Such a test is skipped here (e.g. an e2e test that needs CIC_ORACLE_MODULE: upstream e99eb60) or covers nothing
    of the package; neither diff mode nor mutation-pr's package mode can measure what it changes in this environment.
    """
    if not covering:
        return []
    names = [tuple(t) for t in covering["tests"]]
    hit: set[int] = set()
    for m in muts:
        hit.update(covering["covering"].get(m["id"], []))
    out = []
    for d, tests in sorted(selection.get("tests", {}).items()):
        for name in tests:
            idx = {
                i
                for i, (pkg, n) in enumerate(names)
                if n == name and pkg in (f"{module}/{d}", f"{module}/{d}_test")
            }
            if not idx & hit:
                out.append(f"{d}.{name}")
    return out


def check_taskset(ts: dict) -> None:
    """The task set is intact and partitions its catalogue."""
    body = {k: v for k, v in ts.items() if k != "plan_digest"}
    if ts.get("schema") != TASKSET_SCHEMA or ts.get("plan_digest") != mp.digest(body):
        raise mp.PoolError("TASKSET", "not an intact object-queue-task-set/1")
    held = [i for t in ts["tasks"] for i in t["expected"]]
    if sorted(held) != planned_ids(ts) or len(held) != len(set(held)):
        raise mp.PoolError("TASKSET", "the tasks do not partition the planned mutants")
    if not set(planned_ids(ts)) <= set(ts["catalogue_ids"]):
        raise mp.PoolError("TASKSET", "a selected mutant is not in the catalogue")


# --------------------------------------------------------------------------- the worker


class Executor:
    """tools/objmutexec serve as a child: one prepared session, then one request per task."""

    def __init__(self, argv: list[str]):
        """Start it and read its prepared line (the catalogue and the PreparedDigest)."""
        self.proc = subprocess.Popen(
            argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
        )
        self.prepared = self._line("before it was prepared")
        self.ready: dict = {}

    def _line(self, when: str) -> dict:
        """One JSON line of the executor, or a refusal if it ended."""
        line = self.proc.stdout.readline() if self.proc.stdout else ""
        if not line:
            raise mp.PoolError(
                "EXECUTOR", f"objmutexec ended {when} (exit {self.proc.wait()})"
            )
        return json.loads(line)

    def setup(self, shared: dict | None) -> dict:
        """Hand it a shared covering map, or let it compute one; returns the ready line."""
        assert self.proc.stdin
        self.proc.stdin.write(
            json.dumps({"shared": shared} if shared else {"compute": True}) + "\n"
        )
        self.proc.stdin.flush()
        self.ready = self._line("during its setup")
        return self.ready

    def measure(self, task: str, ids: list[str]) -> dict:
        """One request, one answer."""
        assert self.proc.stdin and self.proc.stdout
        self.proc.stdin.write(json.dumps({"task": task, "mutants": ids}) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        if not line:
            raise mp.PoolError(
                "EXECUTOR",
                f"objmutexec ended during task {task[:20]} (exit {self.proc.wait()})",
            )
        return json.loads(line)

    def close(self) -> None:
        """End the session."""
        if self.proc.stdin:
            self.proc.stdin.close()
        self.proc.wait(timeout=120)


def shared_setup(
    shared: GitRefLog, executor: Executor, name: str, wait: float, out=print
) -> dict | None:
    """The covering map of this prepared session from another worker, or None after computing it here.

    The first worker to create <PreparedDigest>/claim.json computes the map (executor.setup) and publishes it; the
    others wait for it. A map is taken only for the same PreparedDigest (go-mutants' key for reusing evidence between
    sessions; objmutexec refuses any other). If it does not come within `wait`, a worker computes its own.
    """
    key = executor.prepared["prepared_digest"]
    shared.refresh()
    rec = shared.one(f"{key}/covering.json")
    if rec:
        return rec["shared"]
    if shared.write_once(
        f"{key}/claim.json", {"kind": "covering-claim", "worker": name}
    ):
        ready = executor.setup(None)
        shared.write_once(
            f"{key}/covering.json",
            {"kind": "covering", "worker": name, "shared": ready["shared"]},
        )
        out(f"{name}: computed and shared the covering map of {key[:16]}")
        return None
    deadline = time.time() + wait
    while time.time() < deadline:
        time.sleep(5)
        shared.refresh()
        rec = shared.one(f"{key}/covering.json")
        if rec:
            out(f"{name}: took the covering map of {key[:16]} from {rec['worker']}")
            return rec["shared"]
    out(f"{name}: no shared covering map within {wait:.0f}s, computing its own")
    return None


# --------------------------------------------------------------------------- weighted, batched claims (CIR-01 P3)


def task_weight(task: dict, seconds: dict[str, float] | None, jobs: int) -> float:
    """The expected wall seconds of a task: from measured seconds per mutant when every mutant of the task has one
    (a task runs `jobs` mutants at once, so it lasts at least its longest mutant and at least its sum over `jobs`),
    else the task set's predicted cost. Only the order of claims depends on it, never what is measured.
    """
    if seconds and all(i in seconds for i in task["expected"]):
        d = [seconds[i] for i in task["expected"]]
        return max(max(d, default=0.0), sum(d) / max(jobs, 1))
    return float(task["cost"])


def claim_batch(
    log: GitRefLog,
    ts: dict,
    policy: dict,
    worker: str,
    weights: dict[str, float],
    states: dict[str, dict] | None = None,
) -> list[tuple[dict, int]]:
    """Claim a batch of READY tasks in ONE atomic push: the heaviest READY task first, then the next heaviest while the
    batch holds fewer than policy["batch_size"] tasks and its weight stays within max(the first task's weight,
    policy["batch_weight_seconds"]); so a heavy task is claimed alone and small ones together.

    Every task keeps its own claim record and epoch (claims/<task>/<epoch+1>), exactly as a single claim; the push
    creates all of them or none. When another worker got a task of the batch first, the refused push says which one:
    it is struck from this worker's candidates and the next batch is built from the rest, WITHOUT reading the log
    again (as mutation_pool.claim moves on to its next candidate); so the workers spread over the head of the list
    instead of all re-reading and aiming at the same task. A worker that starts late begins with the heaviest task
    still free. [] when no candidate is left (the caller reads the log again) or the log is sealed.
    """
    if log.sealed():
        return []
    size = int(policy.get("batch_size", 1))
    cap = float(policy.get("batch_weight_seconds", 0.0))
    if states is None:
        states = mp.fold(log, ts, policy, log.clock())
    ready = sorted(
        (t for t in ts["tasks"] if states[t["task_id"]]["state"] == "READY"),
        key=lambda t: (-weights[t["task_id"]], t["task_id"]),
    )
    while ready:
        limit = max(weights[ready[0]["task_id"]], cap)
        batch, load = [ready[0]], weights[ready[0]["task_id"]]
        for t in ready[1:]:
            if len(batch) >= size:
                break
            if load + weights[t["task_id"]] <= limit:
                batch.append(t)
                load += weights[t["task_id"]]
        got = [(t, states[t["task_id"]]["epoch"] + 1) for t in batch]
        recs = [
            (
                f"claims/{mp.plain(t['task_id'])}/{mp.epoch_name(e)}",
                {
                    "kind": "claim",
                    "task_id": t["task_id"],
                    "epoch": e,
                    "worker": worker,
                    "lease_seconds": policy["lease_seconds"],
                    "batch": len(got),
                },
            )
            for t, e in got
        ]
        if log.write_many(recs):
            return got
        # unnamed by the push: strike the whole batch (its free tasks come back with the next read of the log)
        taken = set(log.last_conflicts) or {r for r, _ in recs}
        gone = {t["task_id"] for (t, _), (r, _) in zip(got, recs) if r in taken}
        ready = [t for t in ready if t["task_id"] not in gone]
    return []


class BatchHeartbeat(threading.Thread):
    """Beats for every claimed task of a batch that is not finished yet, all in one atomic push per interval, so a task
    waiting behind others of its batch keeps its lease (the records are mutation_pool.Heartbeat's).
    """

    def __init__(self, log: GitRefLog, worker: str, interval: float):
        """Beats of `worker` every `interval` seconds into `log`."""
        super().__init__(daemon=True)
        self.log, self.worker, self.interval = log, worker, interval
        self.pending: dict[tuple[str, int], int] = {}
        self.lock = threading.Lock()
        self.halt = threading.Event()

    def add(self, task_id: str, epoch: int) -> None:
        """Beat for (task, epoch) from now on: it is claimed and waits or runs."""
        with self.lock:
            self.pending[(task_id, epoch)] = 0

    def done(self, task_id: str, epoch: int) -> None:
        """No more beats for (task, epoch): its records are written."""
        with self.lock:
            self.pending.pop((task_id, epoch), None)

    def run(self) -> None:
        """Every interval, one atomic push of a beat for every pending task, until stopped."""
        while not self.halt.wait(self.interval):
            with self.lock:
                for k in self.pending:
                    self.pending[k] += 1
                items = [
                    (
                        f"beats/{mp.plain(tid)}/{e:06d}/{n:06d}.json",
                        {
                            "kind": "beat",
                            "task_id": tid,
                            "epoch": e,
                            "worker": self.worker,
                        },
                    )
                    for (tid, e), n in self.pending.items()
                ]
            if items:
                self.log.write_many(items)

    def stop(self) -> None:
        """Stop beating and wait for the thread."""
        self.halt.set()
        self.join()


def work_for(log: GitRefLog, ts: dict, policy: dict) -> str | None:
    """Why a worker that has not prepared yet is still wanted; None: it would only prepare to leave.

    Preparing costs a runner one to one and a half minutes (round 4: four workers got a runner after the others had
    taken every task). A worker is wanted while a task can be claimed (READY: never claimed, or its lease ran out and
    an attempt is left), or while a standby slot is free and some task is not final (it may still need taking over).
    The same rule as the loop of worker(), asked before the session instead of after it.
    """
    log.refresh()
    states = mp.fold(log, ts, policy, log.clock())
    if mp.all_final(states):
        return None
    ready = sum(st["state"] == "READY" for st in states.values())
    if ready:
        return f"{ready} task(s) to claim"
    slots = int(policy.get("standby_workers", 1))
    taken = len(log.records("standby"))
    if taken < slots:
        return f"standby slot {taken + 1} of {slots} is free"
    return None


def wait_file(path: str, seconds: float) -> str | None:
    """The stripped content of path once it exists, None after `seconds`."""
    deadline = time.time() + seconds
    while time.time() < deadline:
        if os.path.exists(path):
            return Path(path).read_text().strip()
        time.sleep(1)
    return None


def wait_taskset(log: GitRefLog, seconds: float) -> dict:
    """The published task set, waited for up to `seconds` (the plan job publishes it while workers start)."""
    deadline = time.time() + seconds
    while True:
        log.refresh()
        rec = log.one("taskset.json")
        if rec:
            return rec["taskset"]
        if time.time() > deadline:
            raise mp.PoolError("TASKSET", "no task set was published")
        time.sleep(5)


def worker(
    log: GitRefLog,
    ts: dict,
    policy: dict,
    name: str,
    executor: Executor,
    poll: float = 5.0,
    out=print,
    shared: GitRefLog | None = None,
    share_wait: float = 600.0,
) -> dict:
    """Claim, measure and record tasks until every task is final; returns this worker's account.

    shared: where the covering map of the prepared session is shared (shared_setup). None: computed here.
    """
    check_taskset(ts)
    session_ids = sorted(m["id"] for m in executor.prepared["mutants"])
    if session_ids != ts["catalogue_ids"]:
        raise mp.PoolError(
            "CATALOGUE_DRIFT",
            f"the prepared session holds {len(session_ids)} mutants, the task set {len(ts['catalogue_ids'])}",
        )
    taken = shared_setup(shared, executor, name, share_wait, out) if shared else None
    if (
        not executor.ready
    ):  # shared_setup's winner has already computed and handed it over
        executor.setup(taken)
    out(
        f"{name}: session ready {json.dumps({k: v for k, v in executor.ready.items() if k not in ('mutants', 'shared')})}"
    )
    log.refresh()
    log.write_once(
        f"workers/{name}.json",
        {
            "kind": "worker",
            "worker": name,
            "ready": {
                k: v
                for k, v in executor.ready.items()
                if k not in ("mutants", "shared")
            },
        },
    )
    done = 0
    busy = 0.0
    standby = False
    while True:
        log.refresh()
        states = mp.fold(log, ts, policy, log.clock())
        if mp.all_final(states):
            break
        got = mp.claim(log, ts, policy, name)
        if got is None:
            if not standby and not any(
                st["state"] == "READY" for st in states.values()
            ):
                # nothing left to claim, only running tasks: policy["standby_workers"] workers stay, each to take over
                # a task whose lease runs out (the creators of standby/1..K.json; a standby that takes a task over is
                # busy, and the next one is still free). Every other worker leaves instead of idling on a runner.
                slots = int(policy.get("standby_workers", 1))
                standby = any(
                    log.write_once(
                        f"standby/{k}.json",
                        {"kind": "standby", "worker": name, "slot": k},
                    )
                    for k in range(1, slots + 1)
                )
                if not standby:
                    out(
                        f"{name}: nothing left to claim, {slots} standby worker(s) stay; leaving"
                    )
                    break
                out(
                    f"{name}: nothing left to claim; standing by until every task is final"
                )
            time.sleep(poll)
            continue
        task, epoch = got
        tid = mp.plain(task["task_id"])
        beat = mp.Heartbeat(
            log, task["task_id"], epoch, name, policy["heartbeat_seconds"]
        )
        beat.start()
        t0 = time.time()
        try:
            resp = executor.measure(task["task_id"], task["expected"])
        finally:
            beat.stop()
        busy += time.time() - t0
        if resp.get("error"):
            log.write_once(
                f"failed/{tid}/{mp.epoch_name(epoch)}",
                {
                    "kind": "failed",
                    "task_id": task["task_id"],
                    "epoch": epoch,
                    "worker": name,
                    "error": resp["error"],
                },
            )
            out(f"{name}: task {tid[:12]} epoch {epoch} FAILED: {resp['error'][:200]}")
            continue
        log.write_once(
            f"results/{tid}/{mp.epoch_name(epoch)}",
            {
                "kind": "result",
                "plan_digest": ts["plan_digest"],
                "task_id": task["task_id"],
                "epoch": epoch,
                "input_merkle_hash": task["input_merkle_hash"],
                "worker": name,
                "seconds": round(time.time() - t0, 3),
                "mutants": [
                    {
                        "id": v["id"],
                        "status": v["status"],
                        "duration_ms": v.get("duration_ms", 0),
                        **({"retimed": True} if v.get("retimed") else {}),
                        **({"attempts": v["attempts"]} if v.get("attempts") else {}),
                    }
                    for v in resp["mutants"]
                ],
            },
        )
        log.write_once(
            f"cleanup/{tid}/{mp.epoch_name(epoch)}",
            {
                "kind": "cleanup",
                "task_id": task["task_id"],
                "epoch": epoch,
                "worker": name,
                "ok": True,
                "problems": [],
            },
        )
        done += 1
        out(
            f"{name}: task {tid[:12]} ({len(task['expected'])} mutants, {len(task['objects'])} objects) in {time.time() - t0:.1f}s"
        )
    return {"worker": name, "tasks": done, "busy_seconds": round(busy, 1)}


def batch_worker(
    log: GitRefLog,
    ts: dict,
    policy: dict,
    name: str,
    executor: Executor,
    seconds: dict[str, float] | None = None,
    poll: float = 5.0,
    out=print,
    shared: GitRefLog | None = None,
    share_wait: float = 600.0,
) -> dict:
    """worker() with weighted, batched claims (claim_batch): the heaviest tasks first, small ones claimed together.

    The log is read once per batch, not once per task; the tasks of a batch are measured one after the other, each
    with its own result and cleanup (created in one atomic push), and BatchHeartbeat keeps every unfinished task of the
    batch alive. Standby and leaving are worker()'s. Records, epochs, fencing and finalize are unchanged.
    """
    check_taskset(ts)
    session_ids = sorted(m["id"] for m in executor.prepared["mutants"])
    if session_ids != ts["catalogue_ids"]:
        raise mp.PoolError(
            "CATALOGUE_DRIFT",
            f"the prepared session holds {len(session_ids)} mutants, the task set {len(ts['catalogue_ids'])}",
        )
    jobs = int(policy.get("jobs", 4))
    weights = {t["task_id"]: task_weight(t, seconds, jobs) for t in ts["tasks"]}
    t_setup = time.time()
    taken = shared_setup(shared, executor, name, share_wait, out) if shared else None
    if not executor.ready:
        executor.setup(taken)
    setup_s = time.time() - t_setup
    log.refresh()
    log.write_once(
        f"workers/{name}.json",
        {
            "kind": "worker",
            "worker": name,
            "batch": {
                "size": int(policy.get("batch_size", 1)),
                "weight_seconds": float(policy.get("batch_weight_seconds", 0.0)),
                "weighted_by_measured_seconds": bool(seconds),
            },
            "ready": {
                k: v
                for k, v in executor.ready.items()
                if k not in ("mutants", "shared")
            },
        },
    )
    done = batches = 0
    measure_s = push_s = claim_s = 0.0
    standby = False
    beat = BatchHeartbeat(log, name, policy["heartbeat_seconds"])
    beat.start()
    try:
        while True:
            t0 = time.time()
            log.refresh()
            states = mp.fold(log, ts, policy, log.clock())
            if mp.all_final(states):
                break
            got = claim_batch(log, ts, policy, name, weights, states)
            claim_s += time.time() - t0
            if not got:
                if not standby and not any(
                    st["state"] == "READY" for st in states.values()
                ):
                    slots = int(policy.get("standby_workers", 1))
                    standby = any(
                        log.write_once(
                            f"standby/{k}.json",
                            {"kind": "standby", "worker": name, "slot": k},
                        )
                        for k in range(1, slots + 1)
                    )
                    if not standby:
                        out(
                            f"{name}: nothing left to claim, {slots} standby worker(s) stay; leaving"
                        )
                        break
                    out(
                        f"{name}: nothing left to claim; standing by until every task is final"
                    )
                time.sleep(poll)
                continue
            batches += 1
            for task, epoch in got:
                beat.add(task["task_id"], epoch)
            for task, epoch in got:
                tid = mp.plain(task["task_id"])
                t1 = time.time()
                resp = executor.measure(task["task_id"], task["expected"])
                secs = time.time() - t1
                measure_s += secs
                if resp.get("error"):
                    recs = [
                        (
                            f"failed/{tid}/{mp.epoch_name(epoch)}",
                            {
                                "kind": "failed",
                                "task_id": task["task_id"],
                                "epoch": epoch,
                                "worker": name,
                                "error": resp["error"],
                            },
                        )
                    ]
                    out(
                        f"{name}: task {tid[:12]} epoch {epoch} FAILED: {resp['error'][:200]}"
                    )
                else:
                    recs = [
                        (
                            f"results/{tid}/{mp.epoch_name(epoch)}",
                            {
                                "kind": "result",
                                "plan_digest": ts["plan_digest"],
                                "task_id": task["task_id"],
                                "epoch": epoch,
                                "input_merkle_hash": task["input_merkle_hash"],
                                "worker": name,
                                "seconds": round(secs, 3),
                                "mutants": [
                                    {
                                        "id": v["id"],
                                        "status": v["status"],
                                        "duration_ms": v.get("duration_ms", 0),
                                        **(
                                            {"retimed": True}
                                            if v.get("retimed")
                                            else {}
                                        ),
                                        **(
                                            {"attempts": v["attempts"]}
                                            if v.get("attempts")
                                            else {}
                                        ),
                                    }
                                    for v in resp["mutants"]
                                ],
                            },
                        ),
                        (
                            f"cleanup/{tid}/{mp.epoch_name(epoch)}",
                            {
                                "kind": "cleanup",
                                "task_id": task["task_id"],
                                "epoch": epoch,
                                "worker": name,
                                "ok": True,
                                "problems": [],
                            },
                        ),
                    ]
                t2 = time.time()
                written = log.write_many(recs)
                push_s += time.time() - t2
                beat.done(task["task_id"], epoch)
                if not written:
                    # a newer epoch fenced this one (its lease ran out): the records of this epoch are not accepted
                    out(
                        f"{name}: task {tid[:12]} epoch {epoch}: records exist already, fenced"
                    )
                    continue
                if not resp.get("error"):
                    done += 1
                out(
                    f"{name}: task {tid[:12]} ({len(task['expected'])} mutants, weight "
                    f"{weights[task['task_id']]:.0f}s, batch of {len(got)}) in {secs:.1f}s"
                )
    finally:
        beat.stop()
    return {
        "worker": name,
        "tasks": done,
        "batches": batches,
        "setup_seconds": round(setup_s, 1),
        "measure_seconds": round(measure_s, 1),
        "record_push_seconds": round(push_s, 1),
        "claim_seconds": round(claim_s, 1),
    }


# --------------------------------------------------------------------------- static assignment (CIR-01 P3)


def static_assignment(ts: dict, count: int) -> list[list[dict]]:
    """The tasks of the task set in `count` fixed shares, decided before any worker starts: longest processing time
    first (dearest task to the least loaded share; ties by task id, then by share number), so every worker computes
    the same shares from the task set alone. The tasks, their ids and their content are the task set's, unchanged.
    """
    if count < 1:
        raise mp.PoolError("STATIC", f"{count} shares")
    shares: list[list[dict]] = [[] for _ in range(count)]
    load = [0.0] * count
    for t in sorted(ts["tasks"], key=lambda t: (-t["cost"], t["task_id"])):
        k = min(range(count), key=lambda i: (load[i], i))
        shares[k].append(t)
        load[k] += t["cost"]
    return shares


def static_worker(
    log: GitRefLog,
    ts: dict,
    policy: dict,
    name: str,
    executor: Executor,
    index: int,
    count: int,
    out=print,
    shared: GitRefLog | None = None,
    share_wait: float = 600.0,
) -> dict:
    """Measure share `index` (1-based) of static_assignment(ts, count), with the queue's records but without its
    coordination: no refresh of the log between tasks and no race for a claim.

    The records are the dynamic worker's, unchanged (claim, heartbeat, result, cleanup, failed; epoch 1), so finalize,
    the fencing of epochs and the exactly-once acceptance are the same. Only their writing differs: the result and the
    cleanup of a task and the claim of the next one are created in one atomic push. A claim that already exists means
    that someone else holds the task: refused (STATIC_CONFLICT), never measured twice. A failed task is recorded and
    not retried: like a static shard, the run then has a task that is not DONE and finalize refuses it.
    """
    check_taskset(ts)
    if not 1 <= index <= count:
        raise mp.PoolError("STATIC", f"share {index} of {count}")
    session_ids = sorted(m["id"] for m in executor.prepared["mutants"])
    if session_ids != ts["catalogue_ids"]:
        raise mp.PoolError(
            "CATALOGUE_DRIFT",
            f"the prepared session holds {len(session_ids)} mutants, the task set {len(ts['catalogue_ids'])}",
        )
    t_setup = time.time()
    taken = shared_setup(shared, executor, name, share_wait, out) if shared else None
    if not executor.ready:
        executor.setup(taken)
    setup_s = time.time() - t_setup
    mine = static_assignment(ts, count)[index - 1]
    out(
        f"{name}: static share {index}/{count}: {len(mine)} tasks, {sum(t['cost'] for t in mine):.0f} s predicted"
    )
    log.write_once(
        f"workers/{name}.json",
        {
            "kind": "worker",
            "worker": name,
            "static": {"index": index, "count": count, "tasks": len(mine)},
            "ready": {
                k: v
                for k, v in executor.ready.items()
                if k not in ("mutants", "shared")
            },
        },
    )

    def claim_body(t: dict) -> tuple[str, dict]:
        return (
            f"claims/{mp.plain(t['task_id'])}/{mp.epoch_name(1)}",
            {
                "kind": "claim",
                "task_id": t["task_id"],
                "epoch": 1,
                "worker": name,
                "lease_seconds": policy["lease_seconds"],
            },
        )

    push_s = measure_s = 0.0
    done = failed = 0
    t0 = time.time()
    if mine and not log.write_many([claim_body(mine[0])]):
        raise mp.PoolError(
            "STATIC_CONFLICT", f"{mine[0]['task_id'][:20]} is claimed already"
        )
    push_s += time.time() - t0
    for i, task in enumerate(mine):
        tid = mp.plain(task["task_id"])
        beat = mp.Heartbeat(log, task["task_id"], 1, name, policy["heartbeat_seconds"])
        beat.start()
        t0 = time.time()
        try:
            resp = executor.measure(task["task_id"], task["expected"])
        finally:
            beat.stop()
        seconds = time.time() - t0
        measure_s += seconds
        nxt = [claim_body(mine[i + 1])] if i + 1 < len(mine) else []
        if resp.get("error"):
            recs = [
                (
                    f"failed/{tid}/{mp.epoch_name(1)}",
                    {
                        "kind": "failed",
                        "task_id": task["task_id"],
                        "epoch": 1,
                        "worker": name,
                        "error": resp["error"],
                    },
                )
            ]
            failed += 1
            out(f"{name}: task {tid[:12]} FAILED (not retried): {resp['error'][:200]}")
        else:
            recs = [
                (
                    f"results/{tid}/{mp.epoch_name(1)}",
                    {
                        "kind": "result",
                        "plan_digest": ts["plan_digest"],
                        "task_id": task["task_id"],
                        "epoch": 1,
                        "input_merkle_hash": task["input_merkle_hash"],
                        "worker": name,
                        "seconds": round(seconds, 3),
                        "mutants": [
                            {
                                "id": v["id"],
                                "status": v["status"],
                                "duration_ms": v.get("duration_ms", 0),
                                **({"retimed": True} if v.get("retimed") else {}),
                                **(
                                    {"attempts": v["attempts"]}
                                    if v.get("attempts")
                                    else {}
                                ),
                            }
                            for v in resp["mutants"]
                        ],
                    },
                ),
                (
                    f"cleanup/{tid}/{mp.epoch_name(1)}",
                    {
                        "kind": "cleanup",
                        "task_id": task["task_id"],
                        "epoch": 1,
                        "worker": name,
                        "ok": True,
                        "problems": [],
                    },
                ),
            ]
            done += 1
        t1 = time.time()
        if not log.write_many(recs + nxt):
            raise mp.PoolError(
                "STATIC_CONFLICT",
                f"a record of {tid[:20]} or the claim of the next task exists already",
            )
        push_s += time.time() - t1
        out(
            f"{name}: task {tid[:12]} ({len(task['expected'])} mutants) in {seconds:.1f}s"
        )
    return {
        "worker": name,
        "static": f"{index}/{count}",
        "tasks": done,
        "failed": failed,
        "setup_seconds": round(setup_s, 1),
        "measure_seconds": round(measure_s, 1),
        "record_push_seconds": round(push_s, 1),
    }


# --------------------------------------------------------------------------- finalize


def finalize(log: GitRefLog, ts: dict, policy: dict, catalogue: dict) -> dict:
    """Every task DONE, its accepted result the planned mutants exactly once; the merged mutants for the report."""
    check_taskset(ts)
    if om.digest(catalogue["mutants"]) != ts["catalogue_digest"]:
        raise mp.PoolError("CATALOGUE", "not the catalogue of the task set")
    log.refresh()
    if getattr(log, "duplicates", None):
        raise mp.PoolError("DUPLICATE", f"records in two places: {log.duplicates[:5]}")
    states = mp.fold(log, ts, policy, log.clock())
    bad = Counter(s["state"] for s in states.values() if s["state"] != "DONE")
    if bad:
        reasons = sorted(
            {
                s.get("reason", s["state"])
                for s in states.values()
                if s["state"] != "DONE"
            }
        )
        raise mp.PoolError("NOT_DONE", f"{dict(bad)}: {reasons[:5]}")
    by_id = {m["id"]: m for m in catalogue["mutants"]}
    seen: dict[str, dict] = {}
    epochs: Counter = Counter()
    for t in ts["tasks"]:
        st = states[t["task_id"]]
        problem = mp.result_problem(st["result"], t, ts["plan_digest"], st["epoch"])
        if problem:
            raise mp.PoolError("RESULT", f"{t['task_id'][:20]}: {problem}")
        epochs[st["epoch"]] += 1
        for v in st["result"]["mutants"]:
            if v["id"] in seen:
                raise mp.PoolError("DUPLICATE", v["id"])
            m = by_id[v["id"]]
            seen[v["id"]] = {
                "id": v["id"],
                "path": m["path"],
                "line": m.get("line"),
                "column": m.get("column"),
                "start_byte": m["start_byte"],
                "end_byte": m["end_byte"],
                "rule": m.get("rule"),
                "status": v["status"],
                "outcome": STATUS_OUTCOME[v["status"]],
                "uncovered": v["status"] == "NOT COVERED",
                "duration_ms": v.get("duration_ms", 0),
                "retimed": bool(v.get("retimed")),
                # the raw runs of a retimed execution (objmutexec Attempt), the timed-out one first
                **({"attempts": v["attempts"]} if v.get("attempts") else {}),
                "worker": st["result"]["worker"],
            }
    if sorted(seen) != planned_ids(ts):
        raise mp.PoolError(
            "MUTANT_MISSING",
            f"{len(planned_ids(ts)) - len(seen)} mutants without a result",
        )
    workers = log.records("workers")
    return {
        "schema": FINAL_SCHEMA,
        "plan_digest": ts["plan_digest"],
        "tasks": len(ts["tasks"]),
        "epochs": {str(k): v for k, v in sorted(epochs.items())},
        "statuses": dict(Counter(m["status"] for m in seen.values())),
        # a timed-out execution is run once more with a longer timeout (objmutexec exec): the status after it
        "retimed": dict(Counter(m["status"] for m in seen.values() if m["retimed"])),
        "workers": {k[:-5]: v.get("ready") for k, v in workers.items()},
        "corrupt_records": len(log.corrupt),
        "mutants": [seen[i] for i in sorted(seen)],
    }


def save_log(log: GitRefLog, path: str) -> None:
    """Every record of the namespace, as evidence, before the refs are deleted."""
    log.refresh()
    om.write(
        path,
        {"schema": "object-queue-log/1", "namespace": log.ns, "records": log.snapshot},
    )


# --------------------------------------------------------------------------- command line


def main(argv: list[str] | None = None) -> int:
    """Command line entry; a refusal exits 2."""
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("tasks")
    for n in ("catalogue", "inventory", "module", "root", "costs", "tools", "out"):
        p.add_argument(f"--{n}", required=True)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--min-task-seconds", type=float, default=30.0)
    p.add_argument("--max-task-seconds", type=float, default=float("inf"))
    p.add_argument("--selection", help="diff mode: an object-diff-selection/1")
    p.add_argument(
        "--covering", help="the covering map of the session (`covering --out`)"
    )
    p.add_argument(
        "--worker-seconds",
        type=float,
        default=0.0,
        help="with --github-output: one worker per this many seconds of tasks (1..--max-workers)",
    )
    p.add_argument("--max-workers", type=int, default=16)
    p.add_argument(
        "--decision",
        help="the plan measures too (`covering --decision`): write `work` here when one worker is enough, so no "
        "worker job starts (workers=[]); else `leave`",
    )
    p.add_argument("--github-output", default=os.environ.get("GITHUB_OUTPUT"))
    c = sub.add_parser(
        "covering",
        help="prepare a session, compute its covering map, share it (the workers take it) and write it",
    )
    c.add_argument("--repo", default=".")
    c.add_argument("--remote", default="origin")
    c.add_argument("--namespace", required=True)
    c.add_argument("--out", required=True)
    c.add_argument(
        "--decision",
        help="after the map: wait for this file; `work` measures the queue in this session (as worker `plan`), "
        "anything else leaves",
    )
    c.add_argument("--policy", help="with --decision: the queue policy")
    c.add_argument("--wait-decision", type=float, default=900.0)
    c.add_argument("--executor", nargs=argparse.REMAINDER, required=True)
    for name in ("worker", "wanted", "finalize", "publish", "cleanup"):
        q = sub.add_parser(name)
        q.add_argument("--repo", default=".")
        q.add_argument("--remote", default="origin")
        q.add_argument("--namespace", required=True)
        if name in ("worker", "wanted", "finalize"):
            q.add_argument("--policy", required=True)
        if name == "publish":
            q.add_argument("--taskset", required=True)
    w = sub.choices["worker"]
    w.add_argument("--name", required=True)
    w.add_argument("--executor", nargs=argparse.REMAINDER, required=True)
    w.add_argument("--wait-taskset", type=float, default=900.0)
    w.add_argument(
        "--seconds",
        help="measured seconds per mutant (objqueue-mutant-seconds/1): with a policy batch_size, the weight of a task",
    )
    w.add_argument(
        "--planned-workers",
        type=int,
        default=0,
        help="with a policy steal: the number of planned workers w1..wN the task set is dealt over",
    )
    w.add_argument(
        "--static",
        metavar="K/N",
        help="measure share K of N fixed shares of the task set (static_assignment), without the queue's coordination",
    )
    wq = sub.choices["wanted"]
    wq.add_argument("--wait-taskset", type=float, default=900.0)
    wq.add_argument(
        "--github-output",
        default=os.environ.get("GITHUB_OUTPUT"),
        help="where to write wanted=true|false (default: $GITHUB_OUTPUT)",
    )
    f = sub.choices["finalize"]
    f.add_argument("--catalogue", required=True)
    f.add_argument("--out", required=True)
    f.add_argument("--log-out", required=True)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "tasks":
            ts = make_tasks(
                om.read(a.catalogue, "catalogue"),
                om.read(a.inventory, "inventory"),
                a.module,
                a.root,
                om.read(a.costs, "costs"),
                tree_of(a.root),
                om.read(a.tools, "tools"),
                a.jobs,
                a.min_task_seconds,
                a.max_task_seconds,
                om.read(a.selection, "selection") if a.selection else None,
                om.read(a.covering, "covering map") if a.covering else None,
            )
            om.write(a.out, ts)
            if a.github_output:
                total = sum(t["cost"] for t in ts["tasks"])
                n = (
                    min(a.max_workers, max(1, math.ceil(total / a.worker_seconds)))
                    if a.worker_seconds > 0
                    else a.max_workers
                )
                solo = bool(a.decision) and n == 1 and bool(ts["tasks"])
                if a.decision:
                    Path(a.decision).write_text("work\n" if solo else "leave\n")
                with open(a.github_output, "a", encoding="utf-8") as fh:
                    fh.write(f"measure={'true' if ts['tasks'] else 'false'}\n")
                    fh.write(f"solo={'true' if solo else 'false'}\n")
                    workers = [] if solo else list(range(1, n + 1))
                    fh.write(f"workers={json.dumps(workers)}\n")
            print(
                f"{len(ts['tasks'])} tasks, {len(ts['catalogue_ids'])} mutants, plan {ts['plan_digest']}"
            )
            return 0
        log = GitRefLog(a.repo, a.remote, a.namespace)
        if a.cmd == "covering":
            ex = Executor(a.executor)
            shared_log = GitRefLog(
                a.repo, a.remote, a.namespace.rstrip("/") + "-shared"
            )
            taken = shared_setup(shared_log, ex, "plan", 600.0)
            if not ex.ready:
                ex.setup(taken)
            om.write(a.out, taken or ex.ready["shared"])
            if a.decision:
                # the plan already holds a prepared session: when one worker is enough it measures here, and the
                # worker job does not start at all (no second runner, no second preparation)
                said = wait_file(a.decision, a.wait_decision)
                if said == "work":
                    policy = json.loads(Path(a.policy).read_text())
                    ts = wait_taskset(log, a.wait_decision)
                    acct = worker(log, ts, policy, "plan", ex, shared=shared_log)
                    print(json.dumps(acct))
                else:
                    print(
                        f"plan: leaving the queue to the workers ({said or 'no decision'})"
                    )
            ex.close()
            return 0
        if a.cmd == "publish":
            ts = om.read(a.taskset, "task set")
            check_taskset(ts)
            if not log.write_once("taskset.json", {"kind": "taskset", "taskset": ts}):
                raise mp.PoolError(
                    "TASKSET", "a task set is already published in this namespace"
                )
            return 0
        shared = GitRefLog(a.repo, a.remote, a.namespace.rstrip("/") + "-shared")
        if a.cmd == "cleanup":
            print(
                f"deleted {log.delete_all()} refs of {log.ns}, {shared.delete_all()} of {shared.ns}"
            )
            return 0
        policy = json.loads(Path(a.policy).read_text())
        if a.cmd == "wanted":
            why = work_for(log, wait_taskset(log, a.wait_taskset), policy)
            print(
                f"wanted: {why}"
                if why
                else "not wanted: every task is claimed and every standby slot taken"
            )
            if a.github_output:
                with open(a.github_output, "a", encoding="utf-8") as fh:
                    fh.write(f"wanted={'true' if why else 'false'}\n")
            return 0
        if a.cmd == "worker":
            ts = wait_taskset(log, a.wait_taskset)
            if tree_of(a.repo) != ts["tree"]:
                raise mp.PoolError(
                    "TREE", "this checkout is not the tree of the task set"
                )
            if a.static:
                share, shares = (int(x) for x in a.static.split("/"))
                ex = Executor(a.executor)
                print(
                    f"{a.name}: session prepared {json.dumps({key: v for key, v in ex.prepared.items() if key != 'mutants'})}"
                )
                acct = static_worker(
                    log, ts, policy, a.name, ex, share, shares, shared=shared
                )
                ex.close()
                print(json.dumps(acct))
                return 0 if not acct["failed"] else 2
            why = work_for(log, ts, policy)
            if not why:
                print(
                    "nothing to do: every task is claimed and every standby slot taken; leaving before preparing"
                )
                return 0
            print(f"{why}; preparing")
            ex = Executor(a.executor)
            print(
                f"{a.name}: session prepared {json.dumps({k: v for k, v in ex.prepared.items() if k != 'mutants'})}"
            )
            if policy.get("steal"):
                import object_steal  # noqa: PLC0415  (it imports this module)

                if a.planned_workers < 1:
                    raise mp.PoolError(
                        "STEAL", "--planned-workers is required with a steal policy"
                    )
                acct = object_steal.main_worker(a, log, ts, policy, ex, shared)
                ex.close()
                return 0
            if "batch_size" in policy:
                secs = (
                    om.read(a.seconds, "mutant seconds")["seconds"]
                    if a.seconds
                    else None
                )
                acct = batch_worker(log, ts, policy, a.name, ex, secs, shared=shared)
            else:
                acct = worker(log, ts, policy, a.name, ex, shared=shared)
            ex.close()
            print(json.dumps(acct))
            return 0
        log.refresh()
        rec = log.one("taskset.json")
        if not rec:
            raise mp.PoolError("TASKSET", "no task set was published")
        save_log(log, a.log_out)
        om.write(
            a.out,
            finalize(log, rec["taskset"], policy, om.read(a.catalogue, "catalogue")),
        )
        print("final: every task DONE, every mutant measured once")
        return 0
    except (mp.PoolError, om.Refused) as exc:
        print(f"REFUSED {exc.code}: {exc.detail}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
