#!/usr/bin/env python3
"""CIR-01 P1B.2a (research fork): the extractor toolchain selects what the measurement toolchain selects.

The extractor (typeddeps) is built and run with its own Go (go1.27.2), the measurement with go1.26.12 (decision D13a).
A graph is only usable when both toolchains, in their own environments, choose the same packages, the same source
files of each package (Go, cgo, test, external test, embedded, ignored) and the same imports, under the same build
context. This compares `go list -json -deps -test` of the measured packages under the two environments.

The standard library is not compared file by file: it is not part of the graph (typeddeps names a standard package by
its id only, merkle.py's `external`), and its files differ between Go versions by construction. The release tags
differ by construction too (go1.27 is a release tag of go1.27.2 only); a file whose selection depends on them shows up
as a file difference, which is what is compared.

Any difference refuses: the extractor's output is UNVERIFIABLE and the selection falls back to FULL.
"""

from __future__ import annotations

import argparse
import json
import subprocess  # nosec B404 - go list and go env through a fixed shell line
import sys
from pathlib import Path

REPORT_SCHEMA = "cir01-extractor-check/1"
FIELDS = (
    "GoFiles",
    "CgoFiles",
    "TestGoFiles",
    "XTestGoFiles",
    "EmbedFiles",
    "TestEmbedFiles",
    "XTestEmbedFiles",
    "IgnoredGoFiles",
    "IgnoredOtherFiles",
    "Imports",
    "TestImports",
    "XTestImports",
    "EmbedPatterns",
    "ForTest",
)
CONTEXT = (
    "GOOS",
    "GOARCH",
    "CGO_ENABLED",
    "GOFLAGS",
    "GOEXPERIMENT",
    "GOAMD64",
    "GO111MODULE",
)
# where each environment keeps its own caches: paths under them are compared relative to them (the content-addressed
# name of a generated test main is kept, so a different file is still a difference)
ROOTS = ("GOCACHE", "GOMODCACHE")


def run_in(envfile: str, cwd: str, args: list[str]) -> str:
    """The stdout of a command run in a clean shell with only the environment file sourced."""
    line = (
        ". " + json.dumps(envfile) + " && exec " + " ".join(json.dumps(a) for a in args)
    )
    res = subprocess.run(  # nosec B603 B607 - a fixed shell line, arguments quoted
        ["env", "-i", "HOME=" + str(Path.home()), "bash", "-c", line],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(
            f"{args[0]} failed under {envfile}: {res.stderr.strip()[:2000]}"
        )
    return res.stdout


def decode_stream(text: str) -> list[dict]:
    """The concatenated JSON objects of `go list -json`."""
    dec, i, out = json.JSONDecoder(), 0, []
    text = text.strip()
    while i < len(text):
        obj, j = dec.raw_decode(text, i)
        out.append(obj)
        i = j
        while i < len(text) and text[i].isspace():
            i += 1
    return out


def relative(v: object, roots: dict[str, str]) -> object:
    """A path (or a list of paths) under one of the environment's own cache roots, named relative to it."""
    if isinstance(v, list):
        return [relative(x, roots) for x in v]
    if isinstance(v, str):
        for name, r in roots.items():
            if r and v.startswith(r.rstrip("/") + "/"):
                return f"${name}/" + v[len(r.rstrip("/")) + 1 :]
    return v


def view(pkgs: list[dict], root: str, roots: dict[str, str]) -> tuple[dict, list[str]]:
    """({import path: the compared fields} for the non-standard packages, [standard import paths])."""
    out, std = {}, []
    for p in pkgs:
        if p.get("Standard"):
            std.append(p["ImportPath"])
            continue
        d = p.get("Dir", "")
        rel = (
            str(Path(d).relative_to(root))
            if d.startswith(root + "/") or d == root
            else relative(d, roots)
        )
        out[p["ImportPath"]] = {
            "dir": rel,
            "module": (p.get("Module") or {}).get("Path"),
            "version": (p.get("Module") or {}).get("Version"),
            **{f: relative(p.get(f), roots) for f in FIELDS},
        }
    return out, sorted(std)


def snapshot(envfile: str, root: str, patterns: list[str]) -> dict:
    """What one toolchain selects for the patterns, and its build context."""
    pkgs = decode_stream(
        run_in(envfile, root, ["go", "list", "-json", "-deps", "-test", *patterns])
    )
    ctx = json.loads(run_in(envfile, root, ["go", "env", "-json", *CONTEXT]))
    roots = json.loads(run_in(envfile, root, ["go", "env", "-json", *ROOTS]))
    tags = run_in(
        envfile, root, ["go", "list", "-f", "{{context.BuildTags}}", patterns[0]]
    ).strip()
    version = run_in(envfile, root, ["go", "version"]).strip()
    packages, std = view(pkgs, root, roots)
    return {
        "go": version,
        "context": ctx,
        "build_tags": tags,
        "packages": packages,
        "standard": std,
    }


def compare(a: dict, b: dict) -> list[dict]:
    """The differences that make the extractor's selection not the measurement's."""
    diffs = []
    for k in sorted(set(a["context"]) | set(b["context"])):
        if a["context"].get(k) != b["context"].get(k):
            diffs.append(
                {
                    "what": "context",
                    "key": k,
                    "measure": a["context"].get(k),
                    "extract": b["context"].get(k),
                }
            )
    if a["build_tags"] != b["build_tags"]:
        diffs.append(
            {
                "what": "build_tags",
                "measure": a["build_tags"],
                "extract": b["build_tags"],
            }
        )
    for ip in sorted(set(a["packages"]) | set(b["packages"])):
        pa, pb = a["packages"].get(ip), b["packages"].get(ip)
        if pa is None or pb is None:
            diffs.append(
                {
                    "what": "package",
                    "package": ip,
                    "measure": pa is not None,
                    "extract": pb is not None,
                }
            )
            continue
        for f in sorted(pa):
            if pa[f] != pb[f]:
                diffs.append(
                    {"what": f, "package": ip, "measure": pa[f], "extract": pb[f]}
                )
    return diffs


def standard_difference(a: dict, b: dict) -> dict:
    """The standard-library closure of the two toolchains, apart: it differs between Go versions by construction and
    is not part of the graph (a standard package enters a key by its id only). The standard packages the measured and
    the module packages import directly are compared above, in Imports / TestImports / XTestImports.
    """
    return {
        "only_measure": sorted(set(a["standard"]) - set(b["standard"])),
        "only_extract": sorted(set(b["standard"]) - set(a["standard"])),
    }


def main(argv: list[str] | None = None) -> int:
    """Compare the two toolchains on the given packages; exit 1 on any difference."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--root", required=True, help="the Relay checkout")
    p.add_argument(
        "--measure-env",
        required=True,
        help="shell file setting the measurement toolchain",
    )
    p.add_argument(
        "--extract-env",
        required=True,
        help="shell file setting the extractor toolchain",
    )
    p.add_argument("--out", required=True)
    p.add_argument("patterns", nargs="+")
    a = p.parse_args(argv)
    root = str(Path(a.root).resolve())
    m = snapshot(a.measure_env, root, a.patterns)
    x = snapshot(a.extract_env, root, a.patterns)
    diffs = compare(m, x)
    rep = {
        "schema": REPORT_SCHEMA,
        "patterns": a.patterns,
        "measure": {
            "go": m["go"],
            "context": m["context"],
            "build_tags": m["build_tags"],
        },
        "extract": {
            "go": x["go"],
            "context": x["context"],
            "build_tags": x["build_tags"],
        },
        "packages_compared": len(m["packages"]),
        "standard_packages": {
            "measure": len(m["standard"]),
            "extract": len(x["standard"]),
        },
        "differences": diffs,
        "standard_closure": {
            "equal": m["standard"] == x["standard"],
            **standard_difference(m, x),
            "note": "reported, not refused: the standard library is outside the graph; a proof limit",
        },
        "verdict": "EQUAL" if not diffs else "DIFFERENT",
    }
    Path(a.out).write_text(json.dumps(rep, indent=1) + "\n", encoding="utf-8")
    print(
        f"{rep['verdict']}: {rep['packages_compared']} packages, {len(diffs)} differences"
    )
    return 0 if not diffs else 1


if __name__ == "__main__":
    sys.exit(main())
