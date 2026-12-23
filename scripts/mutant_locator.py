#!/usr/bin/env python3
"""CIR-01 P1B.4 (research fork): the object-bound mutant locator, mutant-locator/1.

A go-mutants id hashes the whole file's digest: any change in a file gives every mutant of that file a new id. The locator
names a mutant by the object it lies in instead:

    (object_id, object_src_sha256, rule, rule_version, rel_start, rel_end, sha256(original), sha256(replacement), ordinal)

rel_* are byte offsets from the start of the object's declaration as objinventory gives it, which is byte for byte the span
whose sha256 typeddeps reports as src_sha256 (checked here for every object: OBJECT_SPAN_MISMATCH otherwise). A locator is
therefore meaningful only while that hash is unchanged; `locate` never tries to find a mutant of a changed object.

Every catalogued mutant is accounted for (K6): ATTRIBUTED, or UNVERIFIABLE_UNATTRIBUTED with one reason:

    OUTSIDE_OBJECTS    its span starts in no object (package-level code the catalogue still lists)
    SPAN_CUTS_OBJECT   it starts in an object and ends outside it
    AMBIGUOUS_OBJECT   more than one object contains it
    OBJECT_SPAN_MISMATCH  its object's bytes are not typeddeps' declaration (the locator could not be checked)

and the locator is a bijection with the go-mutants ids over the attributed mutants of one catalogue (checked, refused
otherwise). Report only: nothing is skipped or carried here.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import object_model  # noqa: E402  (object-id/1)

SCHEMA = "mutant-locator/1"
LOCATE_SCHEMA = "mutant-locate/1"
REASONS = (
    "OUTSIDE_OBJECTS",
    "SPAN_CUTS_OBJECT",
    "AMBIGUOUS_OBJECT",
    "OBJECT_SPAN_MISMATCH",
)


class LocatorError(Exception):
    """The catalogue and inventory cannot give a locator table."""


def sha(b: bytes | str) -> str:
    """Hex sha256."""
    return hashlib.sha256(b.encode() if isinstance(b, str) else b).hexdigest()


def offset(text: bytes, line: int, col: int) -> int:
    """Byte offset of a 1-based (line, byte column) position."""
    if line < 1 or col < 1:
        raise LocatorError("position %d:%d" % (line, col))
    starts = [0]
    for i, c in enumerate(text):
        if c == 0x0A:
            starts.append(i + 1)
    if line > len(starts):
        raise LocatorError("line %d past the end" % line)
    return starts[line - 1] + col - 1


def objects_of(
    root: Path,
    inventory: dict,
    module: str,
    node_sha: dict[tuple[str, int], str] | None,
) -> dict:
    """{file: [(object_id, start byte, end byte, src sha256, span check)]} from an objinventory document."""
    out: dict[str, list[tuple]] = {}
    for f in inventory.get("files", []):
        if f.get("error"):
            raise LocatorError("%s: %s" % (f["file"], f["error"]))
        text = (root / f["file"]).read_bytes()
        rows = []
        inits: Counter = Counter()
        for fn in f["funcs"]:
            fn = dict(fn)
            if fn.get("kind") == "init":
                inits[f["file"]] += 1
                fn.setdefault("ord", inits[f["file"]])
            oid = object_model.go_object_id(module, f["file"], fn, f.get("build", ""))
            s = offset(text, fn["start"]["line"], fn["start"]["col"])
            e = offset(text, fn["end"]["line"], fn["end"]["col"])
            h = sha(text[s:e])
            want = (
                None
                if node_sha is None
                else node_sha.get((f["file"], fn["start"]["line"]))
            )
            check = (
                "UNCHECKED" if node_sha is None else ("OK" if want == h else "MISMATCH")
            )
            rows.append((oid, s, e, h, check))
        out[f["file"]] = rows
    return out


def table(
    root: Path,
    catalogue: dict,
    inventory: dict,
    module: str,
    node_sha: dict[tuple[str, int], str] | None = None,
) -> dict:
    """The locator of every catalogued mutant, the accounting and the bijection check."""
    if catalogue.get("document_type") != "go-mutants/catalog":
        raise LocatorError("not a go-mutants catalogue")
    objs = objects_of(root, inventory, module, node_sha)
    mutants: dict[str, dict] = {}
    for m in catalogue["mutants"]:
        cands = [o for o in objs.get(m["path"], []) if o[1] <= m["start_byte"] < o[2]]
        inside = [o for o in cands if m["end_byte"] <= o[2]]
        rec: dict[str, Any] = {"path": m["path"], "rule": m["rule"]}
        if not cands:
            rec.update(status="UNVERIFIABLE_UNATTRIBUTED", reason="OUTSIDE_OBJECTS")
        elif len(cands) > 1:
            rec.update(status="UNVERIFIABLE_UNATTRIBUTED", reason="AMBIGUOUS_OBJECT")
        elif not inside:
            rec.update(
                status="UNVERIFIABLE_UNATTRIBUTED",
                reason="SPAN_CUTS_OBJECT",
                object_id=cands[0][0],
            )
        elif inside[0][4] == "MISMATCH":
            rec.update(
                status="UNVERIFIABLE_UNATTRIBUTED",
                reason="OBJECT_SPAN_MISMATCH",
                object_id=inside[0][0],
            )
        else:
            oid, s, _, h, _ = inside[0]
            rec.update(
                status="ATTRIBUTED",
                locator={
                    "object_id": oid,
                    "object_src_sha256": h,
                    "rule": m["rule"],
                    "rule_version": m["rule_version"],
                    "rel_start": m["start_byte"] - s,
                    "rel_end": m["end_byte"] - s,
                    "original": sha(m["original"]),
                    "replacement": sha(m["replacement"]),
                    "ordinal": 0,
                },
            )
        mutants[m["id"]] = rec
    # the ordinal: 1-based among attributed mutants whose locator is otherwise the same, in catalogue byte order
    groups: dict[str, list[str]] = defaultdict(list)
    for mid, rec in mutants.items():
        if rec["status"] == "ATTRIBUTED":
            groups[locator_key(rec["locator"], with_ordinal=False)].append(mid)
    by_id = {m["id"]: m for m in catalogue["mutants"]}
    for ids in groups.values():
        for n, mid in enumerate(
            sorted(ids, key=lambda i: (by_id[i]["start_byte"], i)), start=1
        ):
            mutants[mid]["locator"]["ordinal"] = n
    keys = [
        locator_key(r["locator"])
        for r in mutants.values()
        if r["status"] == "ATTRIBUTED"
    ]
    attributed = len(keys)
    reasons = Counter(
        r["reason"] for r in mutants.values() if r["status"] != "ATTRIBUTED"
    )
    bijective = len(set(keys)) == attributed
    if not bijective:
        raise LocatorError(
            "the locator is not a bijection with the mutant ids (%d locators for %d mutants)"
            % (len(set(keys)), attributed)
        )
    span_checks = Counter(o[4] for rows in objs.values() for o in rows)
    return {
        "schema": SCHEMA,
        "tool_version": catalogue.get("tool_version"),
        "module": module,
        "accounting": {
            "catalogue": len(catalogue["mutants"]),
            "attributed": attributed,
            "unattributed": dict(sorted(reasons.items())),
            "complete": attributed + sum(reasons.values()) == len(catalogue["mutants"]),
        },
        "bijection": {
            "locators": len(set(keys)),
            "attributed": attributed,
            "holds": bijective,
            "with_ordinal_above_1": sum(
                1
                for r in mutants.values()
                if r.get("locator", {}).get("ordinal", 1) > 1
            ),
        },
        "object_span_check": dict(sorted(span_checks.items())),
        "mutants": dict(sorted(mutants.items())),
    }


def locator_key(loc: dict, with_ordinal: bool = True) -> str:
    """The locator as one canonical string."""
    fields = [
        "object_id",
        "object_src_sha256",
        "rule",
        "rule_version",
        "rel_start",
        "rel_end",
        "original",
        "replacement",
    ]
    if with_ordinal:
        fields.append("ordinal")
    return json.dumps([loc[f] for f in fields])


def locate(locators: list[dict], new: dict) -> list[dict]:
    """Find each old locator in a new locator table: FOUND with the new id, or why not.

    OBJECT_GONE: the object is not in the new table; OBJECT_CHANGED: its source hash differs (the locator is not tried);
    MUTANT_NOT_FOUND / MUTANT_AMBIGUOUS: zero or several new mutants carry the locator.
    """
    index: dict[str, list[str]] = defaultdict(list)
    src: dict[str, set[str]] = defaultdict(set)
    for mid, rec in new["mutants"].items():
        if rec["status"] == "ATTRIBUTED":
            index[locator_key(rec["locator"])].append(mid)
            src[rec["locator"]["object_id"]].add(rec["locator"]["object_src_sha256"])
        elif rec.get("object_id"):
            src[rec["object_id"]].add("<unattributed>")
    out = []
    for loc in locators:
        oid = loc["object_id"]
        res: dict[str, Any]
        if oid not in src:
            res = {"status": "OBJECT_GONE"}
        elif loc["object_src_sha256"] not in src[oid]:
            res = {"status": "OBJECT_CHANGED"}
        else:
            hits = index.get(locator_key(loc), [])
            res = (
                {"status": "FOUND", "mutant_id": hits[0]}
                if len(hits) == 1
                else {
                    "status": "MUTANT_NOT_FOUND" if not hits else "MUTANT_AMBIGUOUS",
                    "candidates": sorted(hits),
                }
            )
        out.append(dict(res, locator=loc))
    return out


def node_hashes(graph: dict) -> dict[tuple[str, int], str]:
    """{(file, line): src_sha256} of the func and method nodes of a typeddeps graph."""
    return {
        (n["file"], n["line"]): n["src_sha256"]
        for n in graph["nodes"]
        if n["kind"] in ("func", "method")
    }


def main(argv: list[str] | None = None) -> int:
    """table: the locator table of a tree; locate: old locators in a new table."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("table")
    t.add_argument("--root", required=True)
    t.add_argument("--catalogue", required=True)
    t.add_argument("--inventory", required=True)
    t.add_argument(
        "--graph",
        help="typeddeps graph of the same tree: checks every object span against src_sha256",
    )
    t.add_argument("--module", default="centralrelay")
    t.add_argument("--out", required=True)
    lo = sub.add_parser("locate")
    lo.add_argument("--old", required=True, help="the old locator table")
    lo.add_argument("--new", required=True, help="the new locator table")
    lo.add_argument(
        "--ids",
        help="file with the old mutant ids to locate, one per line (default: all attributed)",
    )
    lo.add_argument("--out", required=True)
    a = p.parse_args(argv)
    if a.cmd == "table":
        graph = json.loads(Path(a.graph).read_text()) if a.graph else None
        doc = table(
            Path(a.root),
            json.loads(Path(a.catalogue).read_text()),
            json.loads(Path(a.inventory).read_text()),
            a.module,
            node_hashes(graph) if graph else None,
        )
        Path(a.out).write_text(
            json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8"
        )
        print(
            json.dumps(
                {k: doc[k] for k in ("accounting", "bijection", "object_span_check")}
            )
        )
        return 0
    old = json.loads(Path(a.old).read_text())
    new = json.loads(Path(a.new).read_text())
    want = (
        Path(a.ids).read_text().split()
        if a.ids
        else [m for m, r in old["mutants"].items() if r["status"] == "ATTRIBUTED"]
    )
    rows = []
    for mid in want:
        rec = old["mutants"].get(mid)
        if rec is None or rec["status"] != "ATTRIBUTED":
            rows.append(
                {
                    "old_id": mid,
                    "status": "UNVERIFIABLE_UNATTRIBUTED",
                    "reason": (rec or {}).get("reason", "NOT_IN_OLD_CATALOGUE"),
                }
            )
            continue
        r = locate([rec["locator"]], new)[0]
        rows.append(dict(r, old_id=mid, same_id=r.get("mutant_id") == mid))
    doc = {
        "schema": LOCATE_SCHEMA,
        "rows": rows,
        "counts": dict(sorted(Counter(r["status"] for r in rows).items())),
        "found_with_a_new_id": sum(
            1 for r in rows if r["status"] == "FOUND" and not r["same_id"]
        ),
    }
    Path(a.out).write_text(
        json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps({k: doc[k] for k in ("counts", "found_with_a_new_id")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
