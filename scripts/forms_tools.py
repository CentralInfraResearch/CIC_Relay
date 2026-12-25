#!/usr/bin/env python3
"""CIR-01 P1B (research fork): the Forms tools (typeddeps, merkle.py), taken over pinned and unchanged.

  fetch   copy the locked files out of a clone of cic-primitive-forms at the locked commit (git objects only, never the
          working tree), each checked against its sha256 in scripts/forms_tools.lock.json
  verify  check a directory of fetched files against the lock (missing, extra-content or altered file: refused)
  build   build typeddeps twice, into two paths, with the extractor's own Go toolchain and the locked environment,
          and refuse unless the two binaries are byte for byte equal; print the extractor identity

The extractor toolchain (go1.27.2) is kept apart from the measurement toolchain (go1.26.12): the caller gives the go
binary, GOMODCACHE and GOCACHE of the extractor's own environment; nothing here reads the measurement's environment.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess  # nosec B404 - git and go with fixed argument lists
import sys
import tempfile
from pathlib import Path

LOCK = Path(__file__).resolve().parent / "forms_tools.lock.json"
TYPEDDEPS = "tools/proof-plan/extractor/typeddeps"


class ToolsError(Exception):
    """The tools cannot be had as locked."""


def lock() -> dict:
    """The lock document."""
    return json.loads(LOCK.read_text(encoding="utf-8"))


def sha256(b: bytes) -> str:
    """Hex sha256 of bytes."""
    return hashlib.sha256(b).hexdigest()


def verify(root: Path, doc: dict | None = None) -> None:
    """Refuse a directory whose locked files are missing or not the locked bytes."""
    doc = doc or lock()
    for rel, want in sorted(doc["files"].items()):
        f = root / rel
        if not f.is_file():
            raise ToolsError(f"{rel}: missing")
        if sha256(f.read_bytes()) != want:
            raise ToolsError(f"{rel}: not the locked bytes")


def fetch(repo: str, out: Path, doc: dict | None = None) -> None:
    """Write the locked files from the git objects of the locked commit (not the working tree), then verify."""
    doc = doc or lock()
    for rel in sorted(doc["files"]):
        res = subprocess.run(  # nosec B603 B607 - fixed git arguments
            ["git", "-C", repo, "show", f"{doc['commit']}:{rel}"],
            capture_output=True,
            check=False,
        )
        if res.returncode != 0:
            raise ToolsError(
                f"{rel}: not in {doc['commit'][:12]}: {res.stderr.decode().strip()}"
            )
        dst = out / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(res.stdout)
    verify(out, doc)


def build(root: Path, go: str, env: dict[str, str], doc: dict | None = None) -> dict:
    """Build typeddeps twice and return its identity; refuse a build that is not reproducible."""
    doc = doc or lock()
    verify(root, doc)
    benv = {**env, **doc["build"]["env"]}
    bins = []
    with tempfile.TemporaryDirectory(prefix="typeddeps-") as tmp:
        for k in ("a", "b"):
            out = Path(tmp) / k / "typeddeps"
            out.parent.mkdir(parents=True)
            res = subprocess.run(  # nosec B603 - the extractor's go, fixed flags
                [go, "build", *doc["build"]["flags"], "-o", str(out), "."],
                cwd=root / TYPEDDEPS,
                env=benv,
                capture_output=True,
                text=True,
                check=False,
            )
            if res.returncode != 0:
                raise ToolsError(
                    f"typeddeps does not build: {res.stderr.strip()[:2000]}"
                )
            bins.append(out.read_bytes())
        if bins[0] != bins[1]:
            raise ToolsError("typeddeps is not reproducible: the two builds differ")
        version = subprocess.run(  # nosec B603 - the extractor's go
            [go, "version"], env=benv, capture_output=True, text=True, check=True
        ).stdout.strip()
        dest = root / "bin" / "typeddeps"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(bins[0])
        dest.chmod(0o755)
    return {
        "schema": "cir01-extractor-identity/1",
        "forms_commit": doc["commit"],
        "typeddeps_sha256": sha256(bins[0]),
        "merkle_py_sha256": doc["files"]["tools/proof-plan/merkle.py"],
        "go": version,
        "build": doc["build"],
        "binary": str(dest),
    }


def main(argv: list[str] | None = None) -> int:
    """fetch | verify | build."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    f.add_argument(
        "--forms",
        required=True,
        help="a clone of cic-primitive-forms holding the locked commit",
    )
    f.add_argument("--out", required=True)
    v = sub.add_parser("verify")
    v.add_argument("--dir", required=True)
    b = sub.add_parser("build")
    b.add_argument("--dir", required=True)
    b.add_argument(
        "--go",
        required=True,
        help="the extractor's go binary (not the measurement toolchain)",
    )
    b.add_argument(
        "--identity", required=True, help="where to write the extractor identity"
    )
    a = p.parse_args(argv)
    try:
        if a.cmd == "fetch":
            fetch(a.forms, Path(a.out))
        elif a.cmd == "verify":
            verify(Path(a.dir))
        else:
            ident = build(Path(a.dir), a.go, dict(os.environ))
            Path(a.identity).write_text(
                json.dumps(ident, indent=1) + "\n", encoding="utf-8"
            )
            print(json.dumps(ident, indent=1))
    except ToolsError as e:
        print(f"REFUSED {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
