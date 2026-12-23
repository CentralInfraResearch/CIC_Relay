#!/usr/bin/env python3
"""CIR-01 P1B (research fork, decision D12 supplement): refresh old companions with the generator's --merge, checked.

Runs `tools/go.meta.gen.py --merge` on the given Go files and compares every companion before and after:

  refused (the companion is restored to its previous bytes):
    MANUAL_FIELD_CHANGED   tags, category, used_in, related_nodes, or an object's implements changed
    NAME_COLLISION         the old companion holds two objects of one name (the generator merges by name only, so the
                           manual fields of one would land on the other)
    NOT_PARSABLE           the companion does not parse before or after
  reported (kept, never silent):
    STALE_DECLARATION      a declared object the generator dropped because the source no longer has it
    RELATION_REMOVED       a declared relation (calls, references) the generator dropped
    DESCRIPTION_REPLACED   a non-empty description replaced by the doc comment
    ADDED_OBJECT           an object the source has and the companion did not declare

Nothing else is changed; companions that are not named are not touched.
"""

from __future__ import annotations

import argparse
import json
import subprocess  # nosec B404 - the generator, fixed arguments
import sys
from pathlib import Path

import yaml

MANUAL_TOP = ("tags", "category", "used_in", "related_nodes")
REPORT_SCHEMA = "cir01-companion-merge/1"


def _key(o: dict) -> tuple[str, str]:
    """The (receiver, name) a companion object is matched by."""
    return (o.get("receiver") or "", o.get("name", ""))


def compare(old: dict, new: dict) -> dict:
    """The refusals and the reported changes between two versions of one companion."""
    refused, reported = [], []
    for f in MANUAL_TOP:
        if old.get(f, []) != new.get(f, []):
            refused.append(
                {
                    "code": "MANUAL_FIELD_CHANGED",
                    "field": f,
                    "old": old.get(f),
                    "new": new.get(f),
                }
            )
    names = [o.get("name") for o in old.get("objects") or []]
    for n in sorted({n for n in names if names.count(n) > 1}):
        refused.append({"code": "NAME_COLLISION", "name": n})
    ob = {_key(o): o for o in old.get("objects") or []}
    nb = {_key(o): o for o in new.get("objects") or []}
    for k in sorted(set(ob) - set(nb)):
        reported.append(
            {
                "code": "STALE_DECLARATION",
                "receiver": k[0],
                "name": k[1],
                "declared": ob[k],
            }
        )
    for k in sorted(set(nb) - set(ob)):
        reported.append({"code": "ADDED_OBJECT", "receiver": k[0], "name": k[1]})
    for k in sorted(set(ob) & set(nb)):
        o, n = ob[k], nb[k]
        if (o.get("implements") or []) != (n.get("implements") or []):
            refused.append(
                {
                    "code": "MANUAL_FIELD_CHANGED",
                    "field": "implements",
                    "receiver": k[0],
                    "name": k[1],
                    "old": o.get("implements"),
                    "new": n.get("implements"),
                }
            )
        if o.get("description") and o.get("description") != n.get("description"):
            reported.append(
                {
                    "code": "DESCRIPTION_REPLACED",
                    "receiver": k[0],
                    "name": k[1],
                    "old": o.get("description"),
                    "new": n.get("description"),
                }
            )
        for rel in ("calls", "references"):
            gone = sorted(set(o.get(rel) or []) - set(n.get(rel) or []))
            if gone:
                reported.append(
                    {
                        "code": "RELATION_REMOVED",
                        "receiver": k[0],
                        "name": k[1],
                        "field": rel,
                        "removed": gone,
                    }
                )
    return {"refused": refused, "reported": reported}


def run(root: Path, files: list[str], generator: list[str]) -> dict:
    """Merge each file's companion, keep it only when compare() refuses nothing; the full report."""
    out: dict = {"schema": REPORT_SCHEMA, "files": {}}
    for f in files:
        y = (root / f).with_suffix(".yaml")
        before = y.read_bytes()
        rec: dict = {"companion": str(y.relative_to(root))}
        try:
            old = yaml.safe_load(before)
        except yaml.YAMLError as e:
            rec.update(
                status="REFUSED",
                refused=[
                    {"code": "NOT_PARSABLE", "when": "before", "error": str(e)[:200]}
                ],
            )
            out["files"][f] = rec
            continue
        res = subprocess.run(  # nosec B603 - the repository's generator
            [*generator, "--merge", f],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode != 0:
            y.write_bytes(before)
            rec.update(
                status="REFUSED",
                refused=[{"code": "GENERATOR_FAILED", "error": res.stderr[-500:]}],
            )
            out["files"][f] = rec
            continue
        try:
            new = yaml.safe_load(y.read_bytes())
        except yaml.YAMLError as e:
            y.write_bytes(before)
            rec.update(
                status="REFUSED",
                refused=[
                    {"code": "NOT_PARSABLE", "when": "after", "error": str(e)[:200]}
                ],
            )
            out["files"][f] = rec
            continue
        c = compare(old or {}, new or {})
        if c["refused"]:
            y.write_bytes(before)
            rec["status"] = "REFUSED"
        else:
            rec["status"] = "MERGED" if y.read_bytes() != before else "UNCHANGED"
        rec.update(c)
        out["files"][f] = rec
    codes: dict[str, int] = {}
    for rec in out["files"].values():
        for r in rec.get("refused", []) + rec.get("reported", []):
            codes[r["code"]] = codes.get(r["code"], 0) + 1
    out["summary"] = {
        "files": {
            s: sum(1 for r in out["files"].values() if r["status"] == s)
            for s in ("MERGED", "UNCHANGED", "REFUSED")
        },
        "codes": dict(sorted(codes.items())),
    }
    return out


def main(argv: list[str] | None = None) -> int:
    """Merge the named files' companions, checked; exit 1 if any was refused."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--root", default=".")
    p.add_argument("--out", required=True)
    p.add_argument("files", nargs="+", help="Go files whose companion to merge")
    a = p.parse_args(argv)
    gen = [sys.executable, "tools/go.meta.gen.py", "--parser", "ast"]
    rep = run(Path(a.root), a.files, gen)
    Path(a.out).write_text(
        json.dumps(rep, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(rep["summary"]))
    return 1 if rep["summary"]["files"]["REFUSED"] else 0


if __name__ == "__main__":
    sys.exit(main())
