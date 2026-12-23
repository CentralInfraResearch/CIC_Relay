#!/usr/bin/env python3
"""CIR-01 D18b (research fork, EXPERIMENTAL, report only): the go list children of the hostsign tests as typed observed
state objects, go-list-output/1.

Scope: ONLY the commands identified in pkg/hostsign/arch_test.go (depsOf, lines 21-28), with their exact parameters and
working directory; no general command class. For each one the state object holds

    id, program (resolved path and sha256 of the go binary), argv (exact), cwd (relative to the repository),
    env_key (sha256 of the child's whole environment as execve received it), exit status,
    observable output: the bytes the child process tree wrote to the one pipe that exec.Cmd.CombinedOutput gives as both
    stdout and stderr, in the order the kernel received them (from the trace), and its sha256

The observation runs the package's test binary once under strace (-f -y -v -x -s), and the state is accepted only when
  - every go child the tests start is one of the identified commands (an unknown parameter is UNVERIFIABLE);
  - its environment is the test process's environment (any difference is UNVERIFIABLE);
  - its process tree writes nothing into the repository, starts no program outside the toolchain and has no network
    (runtime_trace's own checks, on that tree only; anything else is an unverified side effect: UNVERIFIABLE);
  - replaying the exact command twice in the keyed tree, with stdout and stderr on ONE descriptor as CombinedOutput does,
    gives exactly the observed bytes both times (otherwise nondeterministic or not reproduced: UNVERIFIABLE).
The context is CLEAN, or INSTRUMENTED when the tree is a go-mutants snapshot (it holds gomutants_rt): the two never stand
for each other, the tests see other output under instrumentation.

The full file-level trace (runtime_trace.py) stays the audit evidence and the primary key; this gives an experimental
digest beside it: the parent's own observed inputs plus the state objects.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess  # nosec B404 - go, strace and the test binary, fixed arguments
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import runtime_trace as rt  # noqa: E402

SCHEMA = "go-list-output/1"
PACKAGE = "pkg/hostsign"
SOURCE = "pkg/hostsign/arch_test.go:21-28 (depsOf)"
_BASE = ["go", "list", "-buildvcs=false", "-deps", "-f", "{{.ImportPath}}"]
IDENTIFIED = {
    "hostsign.arch.cmd-relay": {"argv": _BASE + ["./cmd/relay"], "cwd": "."},
    "hostsign.arch.core": {"argv": _BASE + ["./core/..."], "cwd": "."},
    "hostsign.arch.hostsign": {"argv": _BASE + ["./pkg/hostsign"], "cwd": "."},
    "hostsign.arch.ociprofile": {
        "argv": _BASE + ["./pkg/hostsign/ociprofile"],
        "cwd": ".",
    },
    # started only in a go-mutants snapshot, by isMutationRuntime (arch_test.go:37-51)
    "hostsign.arch.gomutants-rt": {"argv": _BASE + ["./gomutants_rt"], "cwd": "."},
}
CALLS = rt.STRACE_FILE_CALLS + "," + rt.STRACE_EXTRA_CALLS + ",write,writev"
EXECVE = re.compile(
    r'^(\d+)\s+execve\("((?:[^"\\]|\\.)*)", \[(.*?)\], \[(.*)\]\)\s+=\s+0$'
)
STRS = re.compile(r'"((?:[^"\\]|\\.)*)"')
WRITE = re.compile(
    r'^(\d+)\s+write\((\d+)<([^>]*)>, "((?:[^"\\]|\\.)*)", \d+\)\s+=\s+(\d+)'
)


def joined(lines: list[str]) -> list[str]:
    """The trace with every call split by strace -f (<unfinished ...> / <... resumed>) joined into one line."""
    pending: dict[str, str] = {}
    out = []
    for line in lines:
        m = rt.LINE.match(line)
        if not m:
            out.append(line)
            continue
        pid, body = m.group(1), m.group(2)
        if body.endswith("<unfinished ...>"):
            pending[pid] = body[: -len("<unfinished ...>")].rstrip()
            continue
        r = rt.RESUMED.match(body)
        if r and pid in pending:
            out.append("%s %s%s" % (pid, pending.pop(pid), r.group(2)))
            continue
        out.append(line)
    return out


def _bytes(s: str) -> bytes:
    """An strace string (C escapes, -x hex) as bytes."""
    return s.encode("latin-1").decode("unicode_escape").encode("latin-1")


def _str(s: str) -> str:
    """An strace string as text: the escapes decoded, invalid UTF-8 replaced."""
    return _bytes(s).decode("utf-8", "replace")


def identify(argv: list[str], cwd: str) -> str | None:
    """The id of an identified command with exactly these parameters and directory, else None."""
    for cid, c in IDENTIFIED.items():
        if c["argv"] == argv and c["cwd"] == cwd:
            return cid
    return None


# set per run by the observer (TMPDIR, GOTMPDIR), or by os/exec itself: with cmd.Dir set and cmd.Env nil the child gets
# PWD=<its directory>; PWD is checked against the child's resolved working directory instead
RUN_ONLY = ("TMPDIR", "GOTMPDIR", "PWD")


def env_key(env: dict[str, str]) -> str:
    """sha256 of an environment, sorted, the run-only directories set by the observer left out."""
    pairs = sorted("%s=%s" % kv for kv in env.items() if kv[0] not in RUN_ONLY)
    return hashlib.sha256("\n".join(pairs).encode()).hexdigest()


def children(trace: Path, root: Path, pkg_dir: Path) -> tuple[list[dict], set[str]]:
    """The go children of a trace: pid, argv, env, cwd, their whole process tree and the bytes it wrote to the pipe
    on its stdout; and the set of pids in any go child's tree."""
    parents = rt.parents_of(trace)
    kids: dict[str, set[str]] = {}
    for c, (p, _) in parents.items():
        kids.setdefault(p, set()).add(c)
    raw = trace.read_text(errors="replace").splitlines()
    found: list[dict[str, Any]] = []
    lines = joined(raw)
    first = None
    walk2 = rt.Walk(str(pkg_dir), parents)
    for line in lines:
        walk2.feed(line)
        m = EXECVE.match(line)
        if not m:
            continue
        pid = m.group(1)
        if first is None:
            first = pid
            continue
        prog = os.path.basename(_str(m.group(2)))
        if prog != "go":
            continue
        cwd = walk2.cwd_of(pid)
        tree, st = set(), [pid]
        while st:
            x = st.pop()
            if x not in tree:
                tree.add(x)
                st.extend(kids.get(x, ()))
        argv = [_str(x) for x in STRS.findall(m.group(3))]
        env = dict(
            _str(x).split("=", 1) for x in STRS.findall(m.group(4)) if "=" in _str(x)
        )
        found.append(
            {
                "pid": pid,
                "program": _str(m.group(2)),
                "argv": argv,
                "env": env,
                "cwd": os.path.relpath(cwd, root) if cwd else None,
                "tree": tree,
            }
        )
    for f in found:
        pipe = None
        out = b""
        for line in lines:
            w = WRITE.match(line)
            if not w or w.group(1) not in f["tree"] or w.group(2) not in ("1", "2"):
                continue
            pipe = pipe or w.group(3)
            if w.group(3) != pipe:
                f["second_descriptor"] = True
            out += _bytes(w.group(4))[: int(w.group(5))]
        f["observed"] = out
        f["pipe"] = pipe
    return found, set().union(*(f["tree"] for f in found)) if found else set()


def replay(
    root: Path, argv: list[str], cwd: str, env: dict[str, str]
) -> tuple[int, bytes]:
    """Run the command as CombinedOutput does: stdout and stderr on one descriptor."""
    r = subprocess.run(
        argv,
        cwd=root / cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )  # nosec B603 - an identified command, its exact argv
    return r.returncode, r.stdout


def observe(root: Path, envfile: str, forms: Path, roots: dict[str, str]) -> dict:
    """The typed states of the hostsign go children in the tree at root, or UNVERIFIABLE with the reasons."""
    trace_mod = rt.load_trace(forms)
    env = rt.measurement_env(envfile)
    context = "INSTRUMENTED" if (root / "gomutants_rt").is_dir() else "CLEAN"
    run = Path(tempfile.mkdtemp(prefix="cir01-golist-"))
    reasons: list[str] = []
    states: list[dict] = []
    try:
        (run / "tmp").mkdir()
        binary = run / "h.test"
        b = subprocess.run(
            [
                "env",
                "-i",
                "HOME=" + os.environ.get("HOME", "/"),
                "bash",
                "-c",  # nosec B603 B607
                '. "$0" && exec go test -vet=off -c -o "$1" "./$2"',
                envfile,
                str(binary),
                PACKAGE,
            ],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
        if b.returncode:
            return {
                "schema": SCHEMA,
                "context": context,
                "status": "UNVERIFIABLE",
                "reasons": ["the test binary did not build: " + b.stderr[-300:]],
                "states": [],
            }
        e = dict(env, TMPDIR=str(run / "tmp"), GOTMPDIR=str(run / "tmp"))
        tr = run / "t.strace"
        res = subprocess.run(
            [
                "strace",
                *rt.STRACE_FLAGS,
                "-v",
                "-x",
                "-s",
                "1048576",
                "-o",
                str(tr),  # nosec B603 B607
                "-e",
                "trace=" + CALLS,
                str(binary),
                "-test.count=1",
                "-test.timeout=20m",
            ],
            cwd=root / PACKAGE,
            env=e,
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode:
            reasons.append(
                "the tests failed under the trace (exit %d)" % res.returncode
            )
        found, _ = children(tr, root.resolve(), (root / PACKAGE).resolve())
        test_env_key = env_key(e)
        for f in found:
            cid = identify(f["argv"], f["cwd"] or "?")
            st: dict[str, Any] = {
                "id": cid,
                "argv": f["argv"],
                "cwd": f["cwd"],
                "program": f["program"],
            }
            if cid is None:
                reasons.append(
                    "an unknown go command or parameter: %s in %s"
                    % (" ".join(f["argv"]), f["cwd"])
                )
            if "PWD" in f["env"] and os.path.normpath(
                f["env"]["PWD"]
            ) != os.path.normpath(str(root / (f["cwd"] or "?"))):
                reasons.append("%s: PWD is not its working directory" % cid)
            if env_key(f["env"]) != test_env_key:
                diff = sorted(
                    k
                    for k in set(f["env"]) | set(e)
                    if k not in RUN_ONLY and f["env"].get(k) != e.get(k)
                )
                reasons.append(
                    "%s: its environment is not the test's (%s)"
                    % (cid or f["argv"], ", ".join(diff[:5]))
                )
            if f.get("second_descriptor"):
                reasons.append(
                    "%s: it wrote to more than one descriptor: not CombinedOutput" % cid
                )
            sub = run / ("sub-%s.strace" % f["pid"])
            sub.write_text(
                "\n".join(
                    x
                    for x in tr.read_text(errors="replace").splitlines()
                    if x.split(" ", 1)[0] in f["tree"]
                )
                + "\n"
            )
            o = rt.observe(
                trace_mod,
                sub,
                str((root / (f["cwd"] or ".")).resolve()),
                str(root.resolve()),
                dict(roots, RUN=str(run)),
            )
            side = [r for r in o["reasons"] if not r.startswith("no execve")]
            reasons += ["%s: %s" % (cid, r) for r in side]
            prog_sha = (
                hashlib.sha256(Path(f["program"]).read_bytes()).hexdigest()
                if Path(f["program"]).is_file()
                else None
            )
            runs = [
                replay(
                    root,
                    f["argv"],
                    f["cwd"] or ".",
                    dict(f["env"], TMPDIR=str(run / "tmp"), GOTMPDIR=str(run / "tmp")),
                )
                for _ in range(2)
            ]
            if runs[0] != runs[1]:
                reasons.append("%s: two replays differ (nondeterministic)" % cid)
            if runs[0][1] != f["observed"]:
                reasons.append(
                    "%s: the replay is not the output the test observed" % cid
                )
            st.update(
                program_sha256=prog_sha,
                env_key=env_key(f["env"]),
                exit=runs[0][0],
                output_sha256=hashlib.sha256(f["observed"]).hexdigest(),
                output_bytes=len(f["observed"]),
                file_inputs_of_its_tree=len(o["repo_inputs"]),
            )
            states.append(st)
        if not found:
            reasons.append("no go child observed")
    finally:
        shutil.rmtree(run, ignore_errors=True)
    states.sort(key=lambda s: (s["id"] or "", s["argv"]))
    digest = hashlib.sha256(json.dumps(states, sort_keys=True).encode()).hexdigest()
    return {
        "schema": SCHEMA,
        "context": context,
        "source": SOURCE,
        "package": PACKAGE,
        "status": "UNVERIFIABLE" if reasons else "OBSERVED",
        "reasons": sorted(set(reasons)),
        "states": states,
        "digest": None if reasons else digest,
        "note": "experimental (D18b), report only; the file-level trace stays the audit evidence and the primary key",
    }


def typed_runtime(
    root: Path,
    audit: dict,
    golist: dict,
    forms: Path,
    envfile: str,
    roots: dict[str, str],
) -> dict:
    """The experimental runtime digest of the package: the observed inputs of every process OUTSIDE the go children's
    trees (from a fresh full trace), and the state objects. UNVERIFIABLE when either part is.
    """
    if golist.get("status") != "OBSERVED":
        return {
            "status": "UNVERIFIABLE",
            "reasons": ["typed state: " + r for r in golist.get("reasons", [])]
            or ["typed state missing"],
            "digest": None,
        }
    if audit.get("status") != "OBSERVED":
        return {
            "status": "UNVERIFIABLE",
            "reasons": ["the audit trace is " + str(audit.get("status"))],
            "digest": None,
        }
    trace_mod = rt.load_trace(forms)
    env = rt.measurement_env(envfile)
    run = Path(tempfile.mkdtemp(prefix="cir01-typed-"))
    try:
        (run / "tmp").mkdir()
        binary = run / "p.test"
        subprocess.run(
            [
                "env",
                "-i",
                "HOME=" + os.environ.get("HOME", "/"),
                "bash",
                "-c",  # nosec B603 B607
                '. "$0" && exec go test -vet=off -c -o "$1" "./$2"',
                envfile,
                str(binary),
                PACKAGE,
            ],
            cwd=root,
            capture_output=True,
            check=True,
        )
        tr = run / "t.strace"
        e = dict(env, TMPDIR=str(run / "tmp"), GOTMPDIR=str(run / "tmp"))
        subprocess.run(
            [
                "strace",
                *rt.STRACE_FLAGS,
                "-v",
                "-x",
                "-s",
                "1048576",
                "-o",
                str(tr),  # nosec B603 B607
                "-e",
                "trace=" + CALLS,
                str(binary),
                "-test.count=1",
                "-test.timeout=20m",
            ],
            cwd=root / PACKAGE,
            env=e,
            capture_output=True,
            check=False,
        )
        found, kid_pids = children(tr, root.resolve(), (root / PACKAGE).resolve())
        parent = run / "parent.strace"
        parent.write_text(
            "\n".join(
                x
                for x in tr.read_text(errors="replace").splitlines()
                if x.split(" ", 1)[0] not in kid_pids
            )
            + "\n"
        )
        o = rt.observe(
            trace_mod,
            parent,
            str((root / PACKAGE).resolve()),
            str(root.resolve()),
            dict(roots, RUN=str(run), BINARY=str(run)),
        )
        ok_exec = [x for x in o["reasons"] if "outside the toolchain" not in x]
        digest, states, ext, more = rt.runtime_digest(
            root, o["repo_inputs"], o["external"]
        )
        reasons = ok_exec + more
    finally:
        shutil.rmtree(run, ignore_errors=True)
    h = hashlib.sha256(("%s\n%s" % (digest, golist["digest"])).encode()).hexdigest()
    return {
        "status": "UNVERIFIABLE" if reasons else "OBSERVED",
        "reasons": reasons,
        "digest": None if reasons else h,
        "parent_repo_inputs": len(states),
        "parent_outside_inputs": len(ext),
        "audit_repo_inputs": len(audit.get("inputs", {})),
    }


def main(argv: list[str] | None = None) -> int:
    """Observe the typed go list states of the hostsign tests in --root; with --audit also the typed runtime digest."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--root", required=True)
    p.add_argument("--forms", required=True)
    p.add_argument("--env", required=True)
    p.add_argument(
        "--audit", help="runtime-inputs/1 of the same tree (the file-level audit trace)"
    )
    p.add_argument("--out", required=True)
    a = p.parse_args(argv)
    import forms_tools  # noqa: E402  pylint: disable=import-outside-toplevel

    forms_tools.verify(Path(a.forms))
    root = Path(a.root).resolve()
    ge = rt.go_env(a.env, ["GOROOT", "GOMODCACHE", "GOCACHE", "GOTELEMETRYDIR"])
    roots = {
        "TOOLCHAIN": ge["GOROOT"],
        "MODCACHE": ge["GOMODCACHE"],
        "BUILDCACHE": ge["GOCACHE"],
        "TOOL_STATE": ge["GOTELEMETRYDIR"] or "/nonexistent",
    }
    doc = observe(root, a.env, Path(a.forms), roots)
    if a.audit:
        audit = json.loads(Path(a.audit).read_text())["packages"].get(PACKAGE, {})
        doc["typed_runtime"] = typed_runtime(
            root, audit, doc, Path(a.forms), a.env, roots
        )
    Path(a.out).write_text(
        json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "context": doc["context"],
                "status": doc["status"],
                "reasons": doc["reasons"][:4],
                "states": len(doc["states"]),
                "typed_runtime": (doc.get("typed_runtime") or {}).get("status"),
            }
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
