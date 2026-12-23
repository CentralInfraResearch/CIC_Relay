#!/usr/bin/env python3
"""CIR-01 P1B.3 (research fork, decision D16): the runtime inputs of a package's tests, observed under strace.

The Forms trace.py is taken over pinned (scripts/forms_tools.lock.json) as an OBSERVER: what it reports is observed evidence,
never proof that the dependency model is complete. Only its parse() is used, unchanged, for the paths inside the repository.
This script runs strace itself, with the syscalls of trace.py and the ones its owner-found limits call for:

  execve           the programs a test starts (a child process: go list)               trace.py does not see them
  chdir, fchdir    the working directory of each process, so a relative path of a      trace.py resolves every relative
  clone*, fork     child that changed it is resolved against its own directory         path against the first directory
  connect, sendto  the network: loopback is allowed, anything else is UNVERIFIABLE     trace.py does not see it
  open flags,      a write into the repository is UNVERIFIABLE (a test changing the    trace.py counts a write as an input
  unlink, rename,  tree changes what the next one reads)
  mkdir
  outside paths    classified; anything not toolchain, module cache, the run's own     trace.py only counts them
                   directory or a fixed runtime list is pinned by its observed state
                   (content, listing, absence); one that cannot be is UNVERIFIABLE

Each package's test binary runs as a whole (R3: the relevant tests are the whole package) TWICE, each time with a fresh
empty directory as its TMPDIR and GOTMPDIR. The result is OBSERVED only when both runs pass, both traces are complete and both
observe the same thing; anything else is UNVERIFIABLE with its reasons. A path a test did not touch in the observed runs is
not known to be irrelevant to other paths through the code: that is the proof boundary of an observer.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import stat
import subprocess  # nosec B404 - strace, go and the test binary, fixed arguments
import sys
import tempfile
from pathlib import Path
from typing import Any

SCHEMA = "runtime-inputs/1"
STRACE_FILE_CALLS = "openat,open,newfstatat,statx,faccessat,faccessat2,access,readlinkat,readlink,stat,lstat"
STRACE_EXTRA_CALLS = "execve,chdir,fchdir,clone,clone3,fork,vfork,connect,sendto,unlinkat,unlink,renameat2,renameat,rename,mkdirat,mkdir"
STRACE_FLAGS = ["-f", "-qq", "-y"]

LINE = re.compile(r"^(\d+)\s+(.*)$")
CALL = re.compile(r"^([a-z0-9_]+)\((.*)$")
RESUMED = re.compile(r"^<\.\.\. ([a-z0-9_]+) resumed>(.*)$")
RET = re.compile(r"\)\s+=\s+(-?\d+)")
PATH_ARG = re.compile(r'"((?:[^"\\]|\\.)*)"')
DIRFD = re.compile(r"^\d+<([^>]*)>, ")
FD_PATH = re.compile(r"^\d+<([^>]*)>")
WRITE_FLAGS = ("O_WRONLY", "O_RDWR", "O_CREAT", "O_TRUNC", "O_APPEND")
DIRFD_CALLS = (
    "openat",
    "newfstatat",
    "statx",
    "faccessat",
    "faccessat2",
    "readlinkat",
    "unlinkat",
    "mkdirat",
)
PATH_CALLS = set(STRACE_FILE_CALLS.split(",")) | {
    "unlinkat",
    "unlink",
    "mkdirat",
    "mkdir",
    "rename",
    "renameat",
    "renameat2",
}
MUTATING = {"unlinkat", "unlink", "mkdirat", "mkdir", "rename", "renameat", "renameat2"}
# what the Go runtime and the test binary read of the process itself and of the machine; fixed, documented, not inputs of a test
RUNTIME_PREFIXES = (
    "/proc/self/",
    "/proc/thread-self/",
    "/sys/kernel/mm/transparent_hugepage/",
    "/sys/fs/cgroup/",
    "/sys/devices/system/cpu/",
)
RUNTIME_FILES = (
    "/dev/null",
    "/dev/urandom",
    "/dev/random",
    "/proc/self",
    "/proc/cpuinfo",
    "/proc/stat",
    "/sys/devices/system/cpu",
)
PROC_PID = re.compile(r"^/proc/\d+(/|$)")


class TraceError(Exception):
    """The observer could not run at all."""


def load_trace(forms: Path):
    """The pinned Forms trace.py module (the caller verifies the lock first)."""
    spec = importlib.util.spec_from_file_location(
        "forms_trace", forms / "tools/proof-plan/trace.py"
    )
    if spec is None or spec.loader is None:
        raise TraceError("trace.py cannot be loaded")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def strace_version() -> str:
    """The first line of `strace -V`."""
    res = subprocess.run(
        ["strace", "-V"], capture_output=True, text=True, check=False
    )  # nosec B603 B607
    if res.returncode != 0:
        raise TraceError("strace is not available")
    return res.stdout.splitlines()[0].strip()


def _unescape(s: str) -> str:
    """An strace string with its backslash escapes decoded."""
    return s.encode().decode("unicode_escape")


class Walk:
    """One pass over an `strace -f -y` file: per process working directory, and the facts trace.py does not report."""

    def __init__(
        self, cwd: str, parents: dict[str, tuple[str, bool]] | None = None
    ) -> None:
        self.cwd0 = os.path.normpath(cwd)
        self.parents = (
            parents or {}
        )  # child pid -> (parent pid, shares the working directory), from a first pass
        self.fs: dict[str, int] = (
            {}
        )  # pid -> fs group (CLONE_FS shares a working directory)
        self.fs_cwd: dict[int, str | None] = {}
        self.pending: dict[str, tuple[str, str]] = (
            {}
        )  # pid -> (call, args) of an unfinished call
        self.first_pid: str | None = None
        self.paths: list[tuple[str, str, str]] = (
            []
        )  # (call, full path, args) of every path call
        self.execs: list[str] = []
        self.network: list[dict] = []
        self.unknown_cwd = 0
        self.killed = False
        self.rewritten: list[str] = []

    def cwd_of(self, pid: str) -> str | None:
        """The working directory of a process; the first process seen starts in the test's directory."""
        if pid not in self.fs:
            if self.first_pid is None:
                self.first_pid = pid
            if pid in self.parents and self.parents[pid][0] in self.fs:
                # strace -f may print a child before the parent's clone returns: the first pass knows the parent
                self._child(self.parents[pid][0], pid, self.parents[pid][1])
                return self.fs_cwd[self.fs[pid]]
            g = len(self.fs_cwd)
            self.fs[pid] = g
            self.fs_cwd[g] = self.cwd0 if pid == self.first_pid else None
        return self.fs_cwd[self.fs[pid]]

    def _child(self, parent: str, child: str, shares_fs: bool) -> None:
        """A new process: it shares its parent's directory state or starts with a copy."""
        pcwd = self.cwd_of(parent)
        if shares_fs:
            self.fs[child] = self.fs[parent]
        else:
            g = len(self.fs_cwd)
            self.fs[child] = g
            self.fs_cwd[g] = pcwd

    def _resolve(self, pid: str, call: str, rest: str) -> tuple[str | None, str | None]:
        """(full path, the raw path argument) of a path call; full is None when it cannot be resolved."""
        m = PATH_ARG.search(rest)
        if not m:
            return None, None
        raw = _unescape(m.group(1))
        if raw.startswith("/"):
            return os.path.normpath(raw), raw
        if call in DIRFD_CALLS and not rest.startswith("AT_FDCWD"):
            d = DIRFD.match(rest)
            return (os.path.normpath(os.path.join(d.group(1), raw)) if d else None), raw
        base = self.cwd_of(pid)
        if base is None:
            self.unknown_cwd += 1
            return None, raw
        return os.path.normpath(os.path.join(base, raw)), raw

    def feed(self, line: str) -> None:
        """One strace line: keep it, follow directory changes, record execs, network and kills."""
        self.rewritten.append(line)
        m = LINE.match(line)
        if not m:
            if line.startswith("+++ killed by"):
                self.killed = True
            return
        pid, body = m.group(1), m.group(2)
        self.cwd_of(pid)
        if body.startswith("+++ killed by"):
            self.killed = True
            return
        r = RESUMED.match(body)
        if r:
            call, args0 = self.pending.pop(pid, (r.group(1), ""))
            self._done(pid, call, args0 + r.group(2))
            return
        c = CALL.match(body)
        if not c:
            return
        call, rest = c.group(1), c.group(2)
        if rest.endswith("<unfinished ...>"):
            self.pending[pid] = (call, rest[: -len("<unfinished ...>")])
        else:
            self._done(pid, call, rest)
        if call in PATH_CALLS:
            full, raw = self._resolve(pid, call, rest)
            if full is not None:
                self.paths.append((call, full, rest))
                base = self.cwd_of(pid)
                if (
                    raw is not None
                    and not raw.startswith("/")
                    and base != self.cwd0
                    and (call not in DIRFD_CALLS or rest.startswith("AT_FDCWD"))
                ):
                    # a child that changed its directory: give trace.parse the path it really opened
                    q = PATH_ARG.search(rest)
                    if q:
                        self.rewritten[-1] = line.replace(
                            '"%s"' % q.group(1), '"%s"' % full, 1
                        )
            elif raw is not None:
                self.paths.append((call, "<unresolved>", rest))

    def _done(self, pid: str, call: str, args: str) -> None:
        """A finished call: apply its effect when it succeeded."""
        ret = RET.search(args)
        rv = ret.group(1) if ret else ""
        ok = bool(rv) and not rv.startswith("-")
        if call in ("clone", "clone3", "fork", "vfork") and ok and rv not in self.fs:
            self._child(pid, rv, call in ("clone", "clone3") and "CLONE_FS" in args)
        elif call == "chdir" and ok:
            full, _ = self._resolve(pid, "chdir", args)
            self.fs_cwd[self.fs[pid]] = full
            if full is None:
                self.unknown_cwd += 1
        elif call == "fchdir" and ok:
            f = FD_PATH.match(args)
            self.fs_cwd[self.fs[pid]] = os.path.normpath(f.group(1)) if f else None
            if not f:
                self.unknown_cwd += 1
        elif call == "execve" and ok:
            p = PATH_ARG.search(args)
            if p:
                full, _ = self._resolve(pid, "execve", args)
                self.execs.append(full or "<unresolved>")
        elif call in ("connect", "sendto"):
            fam = re.search(r"sa_family=(AF_[A-Z0-9]+)", args)
            if fam:
                addr = re.search(r'inet_(?:addr|pton)\((?:AF_INET6, )?"([^"]+)"', args)
                path = re.search(r'sun_path="([^"]*)"', args)
                self.network.append(
                    {
                        "family": fam.group(1),
                        "addr": addr.group(1) if addr else None,
                        "path": path.group(1) if path else None,
                    }
                )


def classify_outside(path: str, roots: dict[str, str]) -> str:
    """The class of a path outside the repository; EXTERNAL is an input pinned only by its observed state."""
    tele = roots.get("TOOL_STATE")
    if tele and (path == tele or path.startswith(tele + os.sep)):
        return "TOOL_STATE"  # the go command's own telemetry counters: written by every go run, read by none of the tests
    for name, root in roots.items():
        if root and (path == root or path.startswith(root + os.sep)):
            return name
    if (
        path in RUNTIME_FILES
        or path.startswith(RUNTIME_PREFIXES)
        or PROC_PID.match(path)
    ):
        return "RUNTIME"
    return "EXTERNAL"


def network_class(n: dict, run_dir: str) -> str:
    """LOOPBACK, LOCAL_SOCKET (in the run's own directory) or EXTERNAL."""
    if n["family"] == "AF_INET" and (n["addr"] or "").startswith("127."):
        return "LOOPBACK"
    if n["family"] == "AF_INET6" and n["addr"] in ("::1", "::ffff:127.0.0.1"):
        return "LOOPBACK"
    if (
        n["family"] == "AF_UNIX"
        and n["path"]
        and os.path.normpath(n["path"]).startswith(run_dir + os.sep)
    ):
        return "LOCAL_SOCKET"
    if n["family"] == "AF_UNSPEC":
        return "LOOPBACK"  # a disconnect, no peer
    return "EXTERNAL"


def parents_of(strace_out: Path) -> dict[str, tuple[str, bool]]:
    """{child pid: (parent pid, shares the working directory)} from the clone/fork returns of a trace."""
    pending: dict[str, str] = {}
    out: dict[str, tuple[str, bool]] = {}
    with open(strace_out, errors="replace") as f:
        for line in f:
            m = LINE.match(line.rstrip("\n"))
            if not m:
                continue
            pid, body = m.group(1), m.group(2)
            r = RESUMED.match(body)
            if r:
                call, args = r.group(1), pending.pop(pid, "") + r.group(2)
            else:
                c = CALL.match(body)
                if not c:
                    continue
                call, args = c.group(1), c.group(2)
                if args.endswith("<unfinished ...>"):
                    pending[pid] = args
                    continue
            if call in ("clone", "clone3", "fork", "vfork"):
                ret = RET.search(args)
                if ret and not ret.group(1).startswith("-"):
                    out[ret.group(1)] = (
                        pid,
                        call in ("clone", "clone3") and "CLONE_FS" in args,
                    )
    return out


def observe(
    trace_mod, strace_out: Path, cwd: str, repo: str, roots: dict[str, str]
) -> dict:
    """What one strace file shows: the repository paths (trace.parse), and the facts and failures it does not report."""
    w = Walk(cwd, parents_of(strace_out))
    with open(strace_out, errors="replace") as f:
        for line in f:
            w.feed(line.rstrip("\n"))
    fixed = strace_out.with_suffix(".resolved")
    fixed.write_text("\n".join(w.rewritten) + "\n")
    deps, _ = trace_mod.parse(str(fixed), w.cwd0, repo, {})
    reasons = []
    if w.killed:
        reasons.append("a process was killed")
    if w.pending:
        reasons.append("unfinished calls at the end of the trace (%d)" % len(w.pending))
    if w.unknown_cwd:
        reasons.append(
            "a relative path in a process whose directory is not known (%d)"
            % w.unknown_cwd
        )
    if trace_mod.UNRESOLVED in deps:
        reasons.append(
            "a path relative to a directory fd that strace -y did not resolve"
        )
    if not w.execs:
        reasons.append("no execve: the trace does not show the test binary starting")
    outside: dict[str, int] = {}
    external, writes = set(), set()
    repo_n = os.path.normpath(repo)
    for call, full, rest in w.paths:
        if full == "<unresolved>":
            continue
        inside = full == repo_n or full.startswith(repo_n + os.sep)
        is_write = call in MUTATING or (
            call in ("openat", "open") and any(x in rest for x in WRITE_FLAGS)
        )
        if inside:
            rel = os.path.relpath(full, repo_n)
            if is_write and not rel.startswith(".git"):
                writes.add(rel)
            continue
        cls = classify_outside(full, roots)
        if cls == "EXTERNAL":
            external.add(
                (
                    full,
                    (
                        "dir"
                        if call in ("openat", "open") and "O_DIRECTORY" in rest
                        else "path"
                    ),
                )
            )
        outside[cls] = outside.get(cls, 0) + 1
    execs = sorted({classify_outside(e, roots) + " " + e for e in w.execs})
    for e in w.execs:
        if classify_outside(e, roots) not in ("TOOLCHAIN", "BINARY"):
            reasons.append("a program outside the toolchain was started: %s" % e)
    net: dict[str, int] = {}
    for n in w.network:
        c = network_class(n, roots.get("RUN", ""))
        net[c] = net.get(c, 0) + 1
        if c == "EXTERNAL":
            reasons.append(
                "network outside loopback: %s %s"
                % (n["family"], n["addr"] or n["path"])
            )
    if writes:
        reasons.append("the tests write into the repository (%d paths)" % len(writes))
    return {
        "repo_inputs": dict(
            sorted((k, v) for k, v in deps.items() if k != trace_mod.UNRESOLVED)
        ),
        "outside": dict(sorted(outside.items())),
        "external": dict(sorted(external)),
        "repo_writes": sorted(writes),
        "exec": execs,
        "network": dict(sorted(net.items())),
        "reasons": sorted(set(reasons)),
    }


def input_digest(repo: Path, rel: str, kind: str) -> str:
    """The state of one observed repository path in the tree: file content, a directory's listing, a link, or absence."""
    p = repo / rel
    try:
        st = os.lstat(p)
    except (FileNotFoundError, NotADirectoryError):
        return "absent"
    if stat.S_ISLNK(st.st_mode):
        target = os.readlink(p)
        real = os.path.realpath(p)
        inside = real == str(repo.resolve()) or real.startswith(
            str(repo.resolve()) + os.sep
        )
        if not inside:
            return "link-outside " + target
        return "link %s -> %s" % (
            target,
            input_digest(repo, os.path.relpath(real, repo.resolve()), kind),
        )
    if stat.S_ISDIR(st.st_mode):
        if kind == "dir":
            names = sorted(
                ("%s/" % e.name) if e.is_dir(follow_symlinks=False) else e.name
                for e in os.scandir(p)
            )
            return "dir " + hashlib.sha256("\n".join(names).encode()).hexdigest()
        return "isdir"
    if stat.S_ISREG(st.st_mode):
        return "file " + hashlib.sha256(p.read_bytes()).hexdigest()
    return "special"


def external_state(path: str, kind: str) -> str | None:
    """The state of a path outside the repository that is not toolchain, module cache or the run's own: its content (a
    link followed, the link recorded), its listing, or its absence. None: it cannot be pinned by its state.
    """
    try:
        st = os.lstat(path)
    except (FileNotFoundError, NotADirectoryError):
        return "absent"
    except OSError:
        return None
    link = ""
    if stat.S_ISLNK(st.st_mode):
        link = "link %s; " % os.readlink(path)
        try:
            st = os.stat(path)
        except OSError:
            return link + "dangling"
    try:
        if stat.S_ISDIR(st.st_mode):
            if kind != "dir":
                return link + "isdir"
            names = sorted(os.listdir(path))
            return link + "dir " + hashlib.sha256("\n".join(names).encode()).hexdigest()
        if stat.S_ISREG(st.st_mode):
            return link + "file " + hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return None
    return None


def runtime_digest(
    repo: Path, inputs: dict[str, str], external: dict[str, str]
) -> tuple[str, dict[str, str], dict[str, str | None], list[str]]:
    """(digest, {repo path: state}, {outside path: state}, reasons). An outside input is pinned by its observed state (a
    changed system file changes the digest); one whose state cannot be read, or a repository link leading out of the
    repository, is not pinned and makes the package UNVERIFIABLE."""
    states = {
        rel: input_digest(repo, rel, kind) for rel, kind in sorted(inputs.items())
    }
    ext = {p: external_state(p, k) for p, k in sorted(external.items())}
    reasons = [
        "a link out of the repository: %s" % r
        for r, s in states.items()
        if s.startswith("link-outside")
    ]
    reasons += [
        "an input outside the repository whose state cannot be pinned: %s" % p
        for p, s in ext.items()
        if s is None
    ]
    h = hashlib.sha256()
    for rel, s in states.items():
        h.update(("repo %s %s %s\n" % (rel, inputs[rel], s)).encode())
    for path, s2 in ext.items():
        h.update(("outside %s %s %s\n" % (path, external[path], s2)).encode())
    return h.hexdigest(), states, ext, reasons


def run_package(
    trace_mod,
    repo: Path,
    pkg: str,
    binary: Path,
    env: dict[str, str],
    roots: dict[str, str],
    runs: int = 2,
) -> dict:
    """Trace the package's whole test binary `runs` times, each in a fresh run directory; compare and conclude."""
    obs, codes = [], []
    before: dict | None = None
    for i in range(runs):
        run_dir = Path(tempfile.mkdtemp(prefix="cir01-trace-"))
        try:
            (run_dir / "tmp").mkdir()
            # the tests' temporary directories (t.TempDir follows GOTMPDIR in the measurement toolchain); HOME stays: the
            # go list child finds its module cache and go env file there, and what it reads of it is observed
            e = dict(env, TMPDIR=str(run_dir / "tmp"), GOTMPDIR=str(run_dir / "tmp"))
            out = run_dir / "trace.strace"
            res = subprocess.run(  # nosec B603 B607 - strace over the package's own test binary
                [
                    "strace",
                    *STRACE_FLAGS,
                    "-o",
                    str(out),
                    "-e",
                    "trace=%s,%s" % (STRACE_FILE_CALLS, STRACE_EXTRA_CALLS),
                    str(binary),
                    "-test.count=1",
                    "-test.timeout=20m",
                ],
                cwd=repo / pkg,
                env=e,
                capture_output=True,
                text=True,
                check=False,
            )
            codes.append(res.returncode)
            o = observe(
                trace_mod,
                out,
                str(repo / pkg),
                str(repo),
                dict(roots, RUN=str(run_dir)),
            )
            if res.returncode != 0:
                o["reasons"].append(
                    "the tests failed under the trace (exit %d): %s"
                    % (res.returncode, res.stdout[-300:].strip())
                )
            obs.append(o)
            if before is None:
                # the observed inputs as they were before any run: re-read once all runs are over, they must be the same
                before = {
                    "repo": {
                        r: input_digest(repo, r, k) for r, k in o["repo_inputs"].items()
                    },
                    "outside": {
                        x: external_state(x, k) for x, k in o["external"].items()
                    },
                }
        finally:
            shutil.rmtree(run_dir, ignore_errors=True)
    reasons = sorted({r for o in obs for r in o["reasons"]})
    first = obs[0]
    same = all(
        {k: o[k] for k in ("repo_inputs", "external", "repo_writes", "exec")}
        == {k: first[k] for k in ("repo_inputs", "external", "repo_writes", "exec")}
        for o in obs
    )
    if not same:
        reasons.append("the %d runs observed different inputs" % runs)
    digest, states, ext, more = runtime_digest(
        repo, first["repo_inputs"], first["external"]
    )
    reasons += more
    if before is not None and (before["repo"] != states or before["outside"] != ext):
        changed = sorted(
            {k for k in states if before["repo"].get(k) != states[k]}
            | {k for k in ext if before["outside"].get(k) != ext[k]}
        )
        reasons.append(
            "observed inputs changed while the tests ran: %s" % ", ".join(changed[:5])
        )
    return {
        "package": pkg,
        "status": "UNVERIFIABLE" if reasons else "OBSERVED",
        "reasons": reasons,
        "runs": runs,
        "exit_codes": codes,
        "digest": None if reasons else digest,
        "inputs": states,
        "outside": first["outside"],
        "external": ext,
        "repo_writes": first["repo_writes"],
        "exec": [x.replace(str(binary), "<test binary>") for x in first["exec"]],
        "network": first["network"],
    }


def go_env(envfile: str, keys: list[str]) -> dict[str, str]:
    """`go env` of the measurement environment, loaded on its own."""
    res = subprocess.run(  # nosec B603 B607 - the environment file and go env
        [
            "env",
            "-i",
            "HOME=" + os.environ.get("HOME", "/"),
            "bash",
            "-c",
            '. "$0" && exec go env -json',
            envfile,
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    d = json.loads(res.stdout)
    return {k: d.get(k, "") for k in keys}


def measurement_env(envfile: str) -> dict[str, str]:
    """The environment the tests get: the measurement environment file loaded under env -i."""
    res = subprocess.run(  # nosec B603 B607
        [
            "env",
            "-i",
            "HOME=" + os.environ.get("HOME", "/"),
            "bash",
            "-c",
            '. "$0" && exec env -0',
            envfile,
        ],
        capture_output=True,
        check=True,
    )
    pairs = [x.split("=", 1) for x in res.stdout.decode().split("\0") if "=" in x]
    return {k: v for k, v in pairs if k not in ("PWD", "SHLVL", "_", "OLDPWD")}


def main(argv: list[str] | None = None) -> int:
    """Observe the runtime inputs of the named packages' tests; write runtime-inputs/1."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--repo", required=True)
    p.add_argument("--forms", required=True, help="the fetched, verified Forms files")
    p.add_argument("--env", required=True, help="the measurement environment file")
    p.add_argument("--out", required=True)
    p.add_argument("--runs", type=int, default=2)
    p.add_argument(
        "packages", nargs="+", help="package directories, relative to the repository"
    )
    a = p.parse_args(argv)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import forms_tools  # noqa: E402  pylint: disable=import-outside-toplevel

    forms_tools.verify(Path(a.forms))
    trace_mod = load_trace(Path(a.forms))
    repo = Path(a.repo).resolve()
    env = measurement_env(a.env)
    ge = go_env(
        a.env, ["GOROOT", "GOMODCACHE", "GOCACHE", "GOTMPDIR", "GOTELEMETRYDIR"]
    )
    bindir = Path(tempfile.mkdtemp(prefix="cir01-bin-"))
    roots = {
        "TOOLCHAIN": ge["GOROOT"],
        "MODCACHE": ge["GOMODCACHE"],
        "BUILDCACHE": ge["GOCACHE"],
        "BINARY": str(bindir),
        "TOOL_STATE": ge["GOTELEMETRYDIR"] or "/nonexistent",
    }
    out: dict[str, Any] = {
        "schema": SCHEMA,
        "observer": {
            "strace": strace_version(),
            "flags": STRACE_FLAGS,
            "calls": STRACE_FILE_CALLS + "," + STRACE_EXTRA_CALLS,
            "trace_py": forms_tools.lock()["files"]["tools/proof-plan/trace.py"],
        },
        "note": "observed evidence (D16), not proof that the dependency model is complete",
        "packages": {},
    }
    try:
        for pkg in a.packages:
            binary = bindir / (pkg.replace("/", "_") + ".test")
            b = subprocess.run(  # nosec B603 B607
                [
                    "env",
                    "-i",
                    "HOME=" + os.environ.get("HOME", "/"),
                    "bash",
                    "-c",
                    '. "$0" && exec go test -c -o "$1" "./$2"',
                    a.env,
                    str(binary),
                    pkg,
                ],
                cwd=repo,
                capture_output=True,
                text=True,
                check=False,
            )
            if b.returncode != 0:
                out["packages"][pkg] = {
                    "package": pkg,
                    "status": "UNVERIFIABLE",
                    "digest": None,
                    "reasons": ["the test binary did not build: " + b.stderr[-300:]],
                }
                continue
            out["packages"][pkg] = run_package(
                trace_mod, repo, pkg, binary, env, roots, a.runs
            )
    finally:
        shutil.rmtree(bindir, ignore_errors=True)
    Path(a.out).write_text(
        json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps({k: v["status"] for k, v in out["packages"].items()}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
