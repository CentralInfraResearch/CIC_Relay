#!/usr/bin/env python3
"""CIR-01 P1B.1 (research fork): the declared object model (companion YAML) against the observed one (typeddeps).

The companion YAML is the primary source of the declared semantic object model, and in the long run of the declared
relations too; typeddeps is the source of the observed objects and relations, and their checker. This is a REPORT: it
validates and compares, it repairs nothing, and it keeps no registry (both sides are read afresh on every run).

  N6  every companion of the given directories parsed and validated against go.meta.schema.yaml
  N7  every object of those directories, declared or observed, classified:
        MATCH                  one declaration and one observed node of a compatible kind
        DECLARED_NOT_OBSERVED  declared, not in the source (stale companion, or a wrong name/receiver/kind)
        OBSERVED_NOT_DECLARED  in the source, not declared
        AMBIGUOUS              more than one candidate on either side (the generator merges by name only)
      and, for a MATCH, the declared relations (calls, references) against the observed edges:
        DECLARED_EDGE_NOT_OBSERVED  a declared relation the source does not show (a wrong declaration)
        OBSERVED_EDGE_NOT_DECLARED  counted (the companions record exported cross-package callees only)

A function, method or init also gets its object-id/1 (scripts/object_model.go_object_id): the identity the mutants
are attributed to. The object keys (P1B.3) carry a classification only for a MATCH object; anything else is UNVERIFIABLE.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

import jsonschema
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import object_model  # noqa: E402  (object-id/1)

REPORT_SCHEMA = "object-correspondence/1"
SCHEMA_FILE = "go.meta.schema.yaml"
# the declared kind against the typeddeps kind
KIND = {
    "struct": "type",
    "interface": "type",
    "type": "type",
    "func": "func",
    "method": "method",
    "var": "var",
    "const": "const",
}
BUILD = re.compile(r"^//go:build\s+(.+)$")


def build_line(src: str) -> str:
    """The //go:build constraint before the package clause, '' if none (objinventory's rule)."""
    for ln in src.splitlines():
        s = ln.strip()
        if s.startswith("package "):
            break
        m = BUILD.match(s)
        if m:
            return m.group(1).strip()
    return ""


def validate_companions(root: Path, dirs: list[str], schema: dict) -> dict[str, dict]:
    """{companion path: {status: OK | PARSE_ERROR | SCHEMA_ERROR | MISSING, errors}} for every .go file of dirs."""
    out: dict[str, dict] = {}
    for d in dirs:
        for go in sorted((root / d).glob("*.go")):
            rel = str(go.relative_to(root))
            y = go.with_suffix(".yaml")
            yrel = str(y.relative_to(root))
            if not y.exists():
                out[yrel] = {"source": rel, "status": "MISSING", "errors": []}
                continue
            try:
                doc = yaml.safe_load(y.read_text(encoding="utf-8"))
            except yaml.YAMLError as e:
                out[yrel] = {
                    "source": rel,
                    "status": "PARSE_ERROR",
                    "errors": [str(e).splitlines()[0]],
                }
                continue
            errs = sorted(
                ("/".join(str(p) for p in e.absolute_path) or "document")
                + ": "
                + e.message
                for e in jsonschema.Draft202012Validator(schema).iter_errors(doc)
            )
            out[yrel] = {
                "source": rel,
                "status": "SCHEMA_ERROR" if errs else "OK",
                "errors": errs,
                "doc": doc,
            }
    return out


def observed_name(node: dict) -> tuple[str, str]:
    """(receiver, name) of a typeddeps node: method ids are <pkg>.<Recv>.<Name>, init ids <pkg>.init@<file>:<line>."""
    nid = node["id"]
    pkg_end = nid.rfind("/") + 1
    tail = nid[pkg_end:].split(".", 1)[1] if "." in nid[pkg_end:] else nid
    if node["kind"] == "method":
        recv, name = tail.split(".", 1)
        return recv, name
    if tail.startswith("init@"):
        return "", "init"
    return "", tail


GOPKG = re.compile(r"^([A-Za-z0-9_-]+)\.v\d+\.(.+)$")
MAJOR_ELEM = re.compile(r"^v\d+\.(.+)$")


def short(dep: str, pkg: str) -> str:
    """A dependency id as a companion writes a relation: Name in the same package, else <package name>.Name, the
    package name being the last import path element, without the gopkg.in major-version suffix (gopkg.in/yaml.v3 is
    package yaml), and the element before a /vN major-version element (example.com/x/v2 is package x).
    """
    if dep.startswith(pkg + "."):
        return dep[len(pkg) + 1 :]
    cut = dep.rfind("/") + 1
    head, tail = dep[: cut - 1], dep[cut:]
    m = GOPKG.match(tail)
    if m:
        return f"{m.group(1)}.{m.group(2)}"
    m = MAJOR_ELEM.match(tail)
    if m and head:
        return head.rsplit("/", 1)[-1] + "." + m.group(1)
    return tail


def declared_seen(declared: str, seen: set[str]) -> bool:
    """A declared relation is observed: the same <pkg>.<Name>, or, for the bare selector name the generator writes for
    a method call (`calls: [Validate]`, the receiver type not recorded), an observed edge ending in that name.
    """
    if declared in seen:
        return True
    return "." not in declared and any(o.rsplit(".", 1)[-1] == declared for o in seen)


def observed_said(observed: str, declared: str) -> bool:
    """The converse of declared_seen for one pair."""
    return observed == declared or (
        "." not in declared and observed.rsplit(".", 1)[-1] == declared
    )


def correspond(root: Path, dirs: list[str], graph: dict, module: str) -> dict:
    """The N6 validation and the N7 classification of every object of the given directories."""
    schema = yaml.safe_load((root / SCHEMA_FILE).read_text(encoding="utf-8"))
    comps = validate_companions(root, dirs, schema)
    in_dirs = {str(Path(d)) for d in dirs}
    nodes = [
        n
        for n in graph["nodes"]
        if str(Path(n["file"]).parent) in in_dirs and n["kind"] != "constgroup"
    ]

    observed: dict[tuple[str, str, str], list[dict]] = defaultdict(list)
    init_ord: dict[str, int] = defaultdict(int)
    for n in sorted(nodes, key=lambda n: (n["file"], n["line"])):
        recv, name = observed_name(n)
        observed[(n["file"], recv, name)].append(n)
    declared: dict[tuple[str, str, str], list[dict]] = defaultdict(list)
    for yrel, c in comps.items():
        if c["status"] not in ("OK", "SCHEMA_ERROR"):
            continue
        for o in (c["doc"] or {}).get("objects") or []:
            if isinstance(o, dict) and "name" in o:
                declared[(c["source"], o.get("receiver") or "", o["name"])].append(o)

    rows = []
    for key in sorted(set(observed) | set(declared)):
        file, recv, name = key
        obs, dec = observed.get(key, []), declared.get(key, [])
        row: dict = {"file": file, "receiver": recv, "name": name}
        if obs:
            row["node_id"] = [n["id"] for n in obs] if len(obs) > 1 else obs[0]["id"]
        if len(obs) > 1 or len(dec) > 1:
            row["status"] = "AMBIGUOUS"
        elif obs and not dec:
            row["status"] = "OBSERVED_NOT_DECLARED"
        elif dec and not obs:
            row["status"] = "DECLARED_NOT_OBSERVED"
        elif KIND.get(str(dec[0].get("kind") or dec[0].get("type"))) != obs[0]["kind"]:
            row["status"] = "AMBIGUOUS"
            row["why"] = (
                f"declared kind {dec[0].get('kind') or dec[0].get('type')!r}, observed {obs[0]['kind']!r}"
            )
        else:
            row["status"] = "MATCH"
            pkg = (
                obs[0]["id"][: obs[0]["id"].rfind("/") + 1]
                + obs[0]["id"][obs[0]["id"].rfind("/") + 1 :].split(".", 1)[0]
            )
            seen = {short(d, pkg) for d in obs[0]["deps"]}
            said = set(dec[0].get("calls") or []) | set(dec[0].get("references") or [])
            row["declared_edge_not_observed"] = sorted(
                d for d in said if not declared_seen(d, seen)
            )
            row["observed_edge_not_declared"] = sum(
                1 for o in seen if not any(observed_said(o, d) for d in said)
            )
        if len(obs) == 1 and obs[0]["kind"] in ("func", "method"):
            src = (root / file).read_text(encoding="utf-8")
            kind = "init" if name == "init" and not recv else obs[0]["kind"]
            fn = {"kind": kind, "name": name, "recv": recv}
            if kind == "init":
                init_ord[file] += 1
                fn["ord"] = init_ord[file]
            row["object_id"] = object_model.go_object_id(
                module, file, fn, build_line(src)
            )
        rows.append(row)

    count: dict[str, int] = defaultdict(int)
    for r in rows:
        count[r["status"]] += 1
    edges_bad = sum(len(r.get("declared_edge_not_observed", [])) for r in rows)
    return {
        "schema": REPORT_SCHEMA,
        "note": "report only; the observed relations come from typeddeps, a transitional prototype of the declared ones",
        "directories": sorted(in_dirs),
        "companions": {
            k: {kk: vv for kk, vv in v.items() if kk != "doc"}
            for k, v in sorted(comps.items())
        },
        "companion_status": dict(
            sorted(_count(c["status"] for c in comps.values()).items())
        ),
        "objects": rows,
        "object_status": dict(sorted(count.items())),
        "relations": {
            "declared_edge_not_observed": edges_bad,
            "observed_edge_not_declared": sum(
                r.get("observed_edge_not_declared", 0) for r in rows
            ),
        },
    }


def _count(items) -> dict[str, int]:
    """How often each item occurs."""
    out: dict[str, int] = defaultdict(int)
    for i in items:
        out[i] += 1
    return out


def main(argv: list[str] | None = None) -> int:
    """Write the correspondence report of the given directories."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--root", default=".")
    p.add_argument(
        "--graph", required=True, help="typeddeps -tests output (cic-lab/typeddeps/v2)"
    )
    p.add_argument("--module", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("dirs", nargs="+")
    a = p.parse_args(argv)
    graph = json.loads(Path(a.graph).read_text(encoding="utf-8"))
    if graph.get("schema") != "cic-lab/typeddeps/v2":
        print(
            f"REFUSED not a typeddeps v2 graph: {graph.get('schema')!r}",
            file=sys.stderr,
        )
        return 1
    rep = correspond(Path(a.root), a.dirs, graph, a.module)
    Path(a.out).write_text(json.dumps(rep, indent=1) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "companions": rep["companion_status"],
                "objects": rep["object_status"],
                "relations": rep["relations"],
            }
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
