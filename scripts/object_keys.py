#!/usr/bin/env python3
"""CIR-01 P1B.3 (research fork): the object key document, object-keys/1. Computed, not a register.

For every object of the measured packages, from the pinned Forms tools (scripts/forms_tools.lock.json):

  own   the object's own source: typeddeps' src_sha256, extended by R1 (the //go: directives above the declaration, the file's
        build constraint and a grouped constant's group) where there are any
  in    the merkle.py key of the object over the augmented graph: its own source and every key it depends on
  env   the environment key, one for the document: toolchain, build context, module pins, the measurement tool pins, the
        extractor and the observer, the rules; a missing or unknown component makes it UNVERIFIABLE (KN6)

and for every measured package the test set key (R3: the whole package's tests, its TestMain and test inits, the binary's
package initialisation and the observed runtime inputs). merkle.py is not changed; the rules work on its input graph:

  R1  own += directives above the declaration, the file's //go:build, a const group's group_sha256 (typeddeps gives it,
      merkle.py does not read it)
  R2  every package-level var depends on the inits of its package; a synthetic <pkg>#binary-init node depends on every var
      and init of every module package in the test binary (go list -deps -test), so a changed initialiser of an imported
      package moves the test set
  R3  a synthetic <pkg>#tests node depends on every test entry point of the package (internal and external test package),
      its TestMain and <pkg>#binary-init and <pkg>#runtime: its key is the package's test set key
  R4  <pkg>#runtime carries the digest of the observed runtime inputs (scripts/runtime_trace.py, runtime-inputs/1); an
      UNVERIFIABLE observation makes it opaque
  R5  (P1B.5) the mutation executor's own source (tools/objmutexec/*.go, not its tests) is part of env: it decides which
      tests a mutant runs against; and the document lists the test binary of EVERY module package with tests
      (test_binaries), so a reader can name every package whose tests can reach an object's package, keyed or not

An object or a test set is UNVERIFIABLE when its closure holds an opaque or INCOMPLETE node, its package's runtime is not
OBSERVED, or its correspondence is not MATCH. What is NOT read (E8): the expect list, its report, the scheduler and its
policy, documentation, the companion YAML's descriptive fields, measurement results. The provenance says whether the
document was computed on the tree it describes (MEASURED) or for an old tree afterwards (RECONSTRUCTED, K2).
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import subprocess  # nosec B404 - go list and go version in the measurement environment
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

SCHEMA = "object-keys/1"
RULES = "cir01-object-keys-rules/2 R1 R2 R3 R4 R5"
EXECUTOR_DIR = "tools/objmutexec"
DIRECTIVE = re.compile(r"^//(go:[a-z]+|export |line )")
ENV_FILES = (
    "go.mod",
    "go.sum",
    ".measurement-tools.json",
    "tools/objmutexec/go.mod",
    "tools/objmutexec/go.sum",
)
GO_ENV = (
    "GOOS",
    "GOARCH",
    "GOAMD64",
    "CGO_ENABLED",
    "GOFLAGS",
    "GOEXPERIMENT",
    "GOTOOLCHAIN",
    "GOVERSION",
)
RUN_ONLY_ENV = ("TMPDIR", "GOTMPDIR")  # set by the observer per run


def sha(b: bytes | str) -> str:
    """Hex sha256."""
    return hashlib.sha256(b.encode() if isinstance(b, str) else b).hexdigest()


def load_merkle(forms: Path):
    """The pinned Forms merkle.py module (verified by the caller)."""
    spec = importlib.util.spec_from_file_location(
        "forms_merkle", forms / "tools/proof-plan/merkle.py"
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("merkle.py cannot be loaded")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def package_of(node_id: str, packages: list[str]) -> str:
    """The import path of the package a typeddeps id belongs to (the longest package prefix)."""
    best = ""
    for p in packages:
        if node_id.startswith(p + ".") and len(p) > len(best):
            best = p
    return best


def base_package(p: str) -> str:
    """An external test package belongs to the test binary of the package it tests."""
    return p[: -len("_test")] if p.endswith("_test") else p


def directives(lines: list[str], line: int) -> list[str]:
    """The //go: (and //export, //line) lines of the comment group directly above 1-based `line`."""
    out, i = [], min(line - 2, len(lines) - 1)
    while i >= 0 and lines[i].lstrip().startswith("//"):
        s = lines[i].strip()
        if DIRECTIVE.match(s):
            out.append(s)
        i -= 1
    return sorted(out)


def build_constraint(lines: list[str]) -> list[str]:
    """The //go:build and // +build lines of the file header."""
    out = []
    for s in lines:
        t = s.strip()
        if t.startswith("package "):
            break
        if t.startswith("//go:build") or t.startswith("// +build"):
            out.append(" ".join(t.split()))
    return out


def augment(
    graph: dict, root: Path, closures: dict[str, list[str]], runtime: dict[str, Any]
) -> tuple[dict, dict]:
    """(the augmented graph for merkle.py, {node id: what R1 added}) following R1-R4."""
    packages = graph["packages"]
    nodes = [dict(n, deps=list(n["deps"])) for n in graph["nodes"]]
    by_pkg: dict[str, list[dict]] = defaultdict(list)
    for n in nodes:
        by_pkg[base_package(package_of(n["id"], packages))].append(n)
    lines_of: dict[str, list[str]] = {}
    added: dict[str, dict] = {}
    for n in nodes:  # R1
        if n["file"] not in lines_of:
            p = root / n["file"]
            lines_of[n["file"]] = (
                p.read_text(encoding="utf-8").splitlines() if p.is_file() else []
            )
        lines = lines_of[n["file"]]
        extra = {
            "directives": directives(lines, n["line"]),
            "build": build_constraint(lines),
            "group": n.get("group_sha256") or "",
        }
        if extra["directives"] or extra["build"] or extra["group"]:
            n["src_sha256"] = sha(
                "CICOWNv1\0%s\0%s\0%s\0%s"
                % (
                    n["src_sha256"],
                    "\n".join(extra["directives"]),
                    "\n".join(extra["build"]),
                    extra["group"],
                )
            )
            added[n["id"]] = extra
    inits = {
        p: sorted(n["id"] for n in ns if ".init@" in n["id"])
        for p, ns in by_pkg.items()
    }
    for p, ns in by_pkg.items():  # R2: a var depends on its package's inits
        for n in ns:
            if n["kind"] == "var":
                n["deps"] = sorted(set(n["deps"]) | set(inits[p]))
    synth = []
    for p in sorted(closures):
        init_deps = sorted(
            n["id"]
            for q in closures[p]
            for n in by_pkg.get(q, ())
            if n["kind"] == "var" or ".init@" in n["id"]
        )
        synth.append(
            {
                "id": p + "#binary-init",
                "kind": "synthetic",
                "file": "",
                "line": 0,
                "test": True,
                "src_sha256": sha("CICBININITv1"),
                "deps": init_deps,
                "analysis": {"status": "COMPLETE"},
            }
        )
        rt = runtime.get(p) or {"status": "MISSING", "digest": None}
        ok = rt.get("status") == "OBSERVED" and rt.get("digest")
        synth.append(
            {
                "id": p + "#runtime",
                "kind": "synthetic",
                "file": "",
                "line": 0,
                "test": True,
                "src_sha256": rt["digest"] if ok else sha("CICRUNTIMEv1 UNVERIFIABLE"),
                "deps": [],
                "analysis": {"status": "COMPLETE"},
                **({} if ok else {"opaque": ["runtime inputs %s" % rt.get("status")]}),
            }
        )
        entries = sorted(
            n["id"]
            for n in by_pkg.get(p, ())
            if n.get("entry") or n["id"].endswith(".TestMain")
        )
        synth.append(
            {
                "id": p + "#tests",
                "kind": "synthetic",
                "file": "",
                "line": 0,
                "test": True,
                "src_sha256": sha("CICTESTSv1"),
                "deps": entries
                + [p + "#binary-init", p + "#runtime"]
                + inits.get(p, []),
                "analysis": {"status": "COMPLETE"},
            }
        )
    return dict(graph, nodes=nodes + synth), added


def unverifiable(graph: dict) -> dict[str, list[str]]:
    """{node id: reasons} for every node whose closure holds an opaque or not COMPLETE node (reachability, not keys)."""
    nodes = {n["id"]: n for n in graph["nodes"]}
    bad_self = {
        i: (["opaque: " + "; ".join(n["opaque"])] if n.get("opaque") else [])
        + ([] if n.get("analysis", {}).get("status") == "COMPLETE" else ["INCOMPLETE"])
        for i, n in nodes.items()
    }
    memo: dict[str, list[str]] = {}
    for start in sorted(nodes):
        if start in memo:
            continue
        seen, stack, reasons = set(), [start], set()
        while stack:
            x = stack.pop()
            if x in seen or x not in nodes:
                continue
            seen.add(x)
            for r in bad_self[x]:
                reasons.add("%s: %s" % (x, r))
            stack.extend(nodes[x]["deps"])
        memo[start] = sorted(reasons)
    return {k: v for k, v in memo.items() if v}


def executor_files(root: Path) -> tuple[str, ...]:
    """R5: the mutation executor's non-test Go files; none is a missing component (main.go is named, so it counts)."""
    d = root / EXECUTOR_DIR
    found = sorted(
        EXECUTOR_DIR + "/" + f.name
        for f in d.glob("*.go")
        if f.is_file() and not f.name.endswith("_test.go")
    )
    return tuple(found) or (EXECUTOR_DIR + "/main.go",)


def module_test_packages(root: Path, envfile: str) -> list[str]:
    """R5: every module package with test files, as directories relative to the module root."""
    r = subprocess.run(
        [
            "env",
            "-i",
            "HOME=" + os.environ.get("HOME", "/"),
            "bash",
            "-c",  # nosec B603 B607
            '. "$0" && exec go list -f "{{.Dir}} {{len .TestGoFiles}} {{len .XTestGoFiles}}" ./...',
            envfile,
        ],
        capture_output=True,
        text=True,
        check=True,
        cwd=root,
    )
    out = []
    for line in r.stdout.splitlines():
        d, n, x = line.rsplit(" ", 2)
        if int(n) + int(x):
            out.append(os.path.relpath(d, root.resolve()))
    return sorted(out)


def env_key(root: Path, envfile: str, tools: dict) -> dict:
    """The environment components and their key; a missing component is null and makes the key UNVERIFIABLE."""

    def run(cmd: str) -> str | None:
        r = subprocess.run(
            [
                "env",
                "-i",
                "HOME=" + os.environ.get("HOME", "/"),
                "bash",
                "-c",
                '. "$0" && ' + cmd,
                envfile,
            ],
            capture_output=True,
            text=True,
            check=False,
            cwd=root,
        )  # nosec B603 B607
        return r.stdout if r.returncode == 0 else None

    ge = run("exec go env -json")
    gev = json.loads(ge) if ge else {}
    envdump = run("exec env -0")
    proc_env = None
    if envdump is not None:
        pairs = sorted(
            x
            for x in envdump.split("\0")
            if "=" in x
            and x.split("=", 1)[0] not in ("PWD", "SHLVL", "_", "OLDPWD") + RUN_ONLY_ENV
        )
        proc_env = sha("\n".join(pairs))
    comp: dict[str, Any] = {
        "go_env": {k: gev.get(k) for k in GO_ENV} if gev else None,
        "build_tags": [],
        "test_process_environment": proc_env,
        "files": {
            f: (sha((root / f).read_bytes()) if (root / f).is_file() else None)
            for f in ENV_FILES + executor_files(root)
        },
        "tools": tools,
        "rules": RULES,
    }
    missing = [k for k, v in comp.items() if v is None]
    missing += ["files." + f for f, v in comp["files"].items() if v is None]
    missing += ["go_env." + k for k, v in (comp["go_env"] or {}).items() if v is None]
    missing += ["tools." + k for k, v in tools.items() if not v]
    return {
        "components": comp,
        "status": "UNVERIFIABLE" if missing else "COMPLETE",
        "missing": missing,
        "key": None if missing else sha(json.dumps(comp, sort_keys=True)),
    }


def test_closures(
    root: Path, envfile: str, pkgs: list[str], module: str
) -> dict[str, list[str]]:
    """{package import path: the module packages of its test binary}, from go list -deps -test."""
    out = {}
    for p in pkgs:
        r = subprocess.run(
            [
                "env",
                "-i",
                "HOME=" + os.environ.get("HOME", "/"),
                "bash",
                "-c",  # nosec B603 B607
                '. "$0" && exec go list -deps -test -f "{{.ImportPath}}" "./$1"',
                envfile,
                p,
            ],
            capture_output=True,
            text=True,
            check=True,
            cwd=root,
        )
        names = {re.sub(r" \[.*\]$", "", x) for x in r.stdout.split()}
        out[module + "/" + p] = sorted(
            base_package(x)
            for x in names
            if (x == module or x.startswith(module + "/")) and not x.endswith(".test")
        )
    return out


def module_of(rel: str, closures: dict) -> str | None:
    """The import path in closures whose directory is rel (pkg/hostsign -> centralrelay/pkg/hostsign)."""
    for p in closures:
        if p.split("/", 1)[-1] == rel:
            return p
    return None


def build(
    root: Path,
    graph: dict,
    merkle,
    closures: dict,
    runtime_doc: dict,
    corr: dict,
    env: dict,
    provenance: dict,
    typed: dict | None = None,
    test_binaries: dict | None = None,
) -> dict:
    """The object-keys/1 document. `typed`: an EXPERIMENTAL go-list-output/1 document (D18b, report only); its package
    gets an extra `experimental_typed` entry beside, never instead of, the primary file-level keys.
    """
    module_pkgs = {p: rt for p, rt in runtime_doc.get("packages", {}).items()}
    runtime: dict[str, Any] = {}
    for p in closures:
        rel = p.split("/", 1)[1] if "/" in p else p
        runtime[p] = module_pkgs.get(rel)
    aug, added = augment(graph, root, closures, runtime)
    keys, comp = merkle.keys(aug)
    bad = unverifiable(aug)
    nodes = {n["id"]: n for n in aug["nodes"]}
    objects = {}
    for row in corr["objects"]:
        oid, nid = row.get("object_id"), row.get("node_id")
        if not oid or not isinstance(nid, str) or nid not in nodes:
            continue
        reasons = list(bad.get(nid, []))
        if row["status"] != "MATCH":
            reasons.append("correspondence " + row["status"])
        objects[oid] = {
            "node": nid,
            "file": row["file"],
            "own": nodes[nid]["src_sha256"],
            "in": keys[nid],
            "scc": comp[nid],
            "test": bool(nodes[nid].get("test")),
            "status": "UNVERIFIABLE" if reasons else "COMPLETE",
            "reasons": reasons,
            **({"own_extended": added[nid]} if nid in added else {}),
        }
    packages = {}
    for p in sorted(closures):
        t = p + "#tests"
        reasons = list(bad.get(t, []))
        reasons += [
            "package %s of the test binary is not in the graph" % q
            for q in closures[p]
            if q not in graph["packages"]
        ]
        entries = [d for d in nodes[t]["deps"] if not d.startswith(p + "#")]
        packages[p] = {
            "test_set": keys[t],
            "status": "UNVERIFIABLE" if reasons else "COMPLETE",
            "reasons": reasons,
            "tests": {e: keys[e] for e in entries},
            "binary_init": keys[p + "#binary-init"],
            "binary_closure": closures[p],
            "runtime": (runtime[p] or {}).get("digest"),
            "runtime_status": (runtime[p] or {}).get("status", "MISSING"),
        }
    if typed is not None:
        tp = module_of(typed.get("package", ""), closures)
        tr = typed.get("typed_runtime") or {}
        ok = (
            typed.get("status") == "OBSERVED"
            and tr.get("status") == "OBSERVED"
            and tp in packages
        )
        alt = dict(runtime)
        if tp:
            alt[tp] = (
                {"status": "OBSERVED", "digest": tr.get("digest")}
                if ok
                else {"status": "UNVERIFIABLE"}
            )
        aug2, _ = augment(graph, root, closures, alt)
        keys2, _ = merkle.keys(aug2)
        bad2 = unverifiable(aug2)
        if tp is not None and tp in packages:
            packages[tp]["experimental_typed"] = {
                "note": "D18b, experimental, report only: the go list children as typed state; the primary key above is "
                "the file-level trace, which stays the audit evidence",
                "context": typed.get("context"),
                "status": (
                    "COMPLETE" if ok and not bad2.get(tp + "#tests") else "UNVERIFIABLE"
                ),
                "reasons": (typed.get("reasons") or []) + (tr.get("reasons") or []),
                "test_set": keys2[tp + "#tests"] if ok else None,
                "runtime": tr.get("digest") if ok else None,
                "states": len(typed.get("states") or []),
            }
    return {
        "schema": SCHEMA,
        "provenance": provenance,
        "env": env,
        "objects": dict(sorted(objects.items())),
        "packages": packages,
        "test_binaries": dict(sorted((test_binaries or closures).items())),
        "largest_cycle": max(comp.values()) if comp else 0,
        "counts": {
            "objects": len(objects),
            "unverifiable": sum(
                1 for o in objects.values() if o["status"] != "COMPLETE"
            ),
            "extended_own": len(added),
        },
    }


class KeysError(Exception):
    """An object key document that cannot be used."""


def for_tree(doc: dict, tree: str) -> dict:
    """The document if it describes `tree` (KN8); a document for another tree, or not object-keys/1, is refused: FULL."""
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        raise KeysError("not an object-keys/1 document")
    if (doc.get("provenance") or {}).get("tree") != tree:
        raise KeysError(
            "the document describes %r, not %r"
            % ((doc.get("provenance") or {}).get("tree"), tree)
        )
    return doc


def main(argv: list[str] | None = None) -> int:
    """Compute object-keys/1 for the tree at --root."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--root", required=True)
    p.add_argument(
        "--graph",
        required=True,
        help="typeddeps -tests output for the closure packages",
    )
    p.add_argument(
        "--correspondence",
        required=True,
        help="object-correspondence/1 of the same tree",
    )
    p.add_argument("--runtime", required=True, help="runtime-inputs/1 of the same tree")
    p.add_argument(
        "--typed",
        help="EXPERIMENTAL (D18b): go-list-output/1 of the same tree, reported beside the keys",
    )
    p.add_argument("--identity", required=True, help="cir01-extractor-identity/1")
    p.add_argument("--forms", required=True)
    p.add_argument("--env", required=True, help="the measurement environment file")
    p.add_argument("--module", default="centralrelay")
    p.add_argument("--tree", required=True, help="the commit the tree is")
    p.add_argument("--mode", choices=("MEASURED", "RECONSTRUCTED"), default="MEASURED")
    p.add_argument("--out", required=True)
    p.add_argument("packages", nargs="+")
    a = p.parse_args(argv)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import forms_tools  # noqa: E402  pylint: disable=import-outside-toplevel

    forms = Path(a.forms)
    forms_tools.verify(forms)
    root = Path(a.root).resolve()
    ident = json.loads(Path(a.identity).read_text())
    rt = json.loads(Path(a.runtime).read_text())
    lock = forms_tools.lock()
    tools = {
        "typeddeps": ident.get("typeddeps_sha256"),
        "extractor_go": ident.get("go"),
        "merkle.py": lock["files"]["tools/proof-plan/merkle.py"],
        "trace.py": lock["files"]["tools/proof-plan/trace.py"],
        "strace": (rt.get("observer") or {}).get("strace"),
        "observer_calls": (rt.get("observer") or {}).get("calls"),
        "object_keys.py": sha(Path(__file__).read_bytes()),
        "runtime_trace.py": sha(
            (Path(__file__).parent / "runtime_trace.py").read_bytes()
        ),
    }
    env = env_key(root, a.env, tools)
    closures = test_closures(root, a.env, a.packages, a.module)
    doc = build(
        root,
        json.loads(Path(a.graph).read_text()),
        load_merkle(forms),
        closures,
        rt,
        json.loads(Path(a.correspondence).read_text()),
        env,
        {
            "tree": a.tree,
            "mode": a.mode,
            "forms_commit": lock["commit"],
            "declared_side": (
                "companions of the tree itself"
                if a.mode == "MEASURED"
                else "companions generated after the tree (K2): the declared side is RECONSTRUCTED"
            ),
        },
        json.loads(Path(a.typed).read_text()) if a.typed else None,
        test_closures(root, a.env, module_test_packages(root, a.env), a.module),
    )
    Path(a.out).write_text(
        json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "env": env["status"],
                **doc["counts"],
                "largest_cycle": doc["largest_cycle"],
                "packages": {k: v["status"] for k, v in doc["packages"].items()},
            }
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
