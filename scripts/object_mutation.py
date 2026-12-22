#!/usr/bin/env python3
"""CIR-01 (research fork): go-mutants results per object.

The object (object-id/1, the key of scripts/object_model.py, from tools/objinventory) is the unit of the result: every
mutant is attributed to the object whose span contains it, by object_model's attribution rule; a mutant that cuts an
object or lies in several is not attributed, and the object's mutation field is then UNVERIFIABLE, never estimated.
The work queue that measures the objects is scripts/object_queue.py.

  costs   --run RUN.json... --out COSTS.json
          seconds per mutant per file, from go-mutants run reports (run-report-v1: duration_ms of every measured mutant)
  objects --merged MERGED.json --inventory INV.json --module MOD --root DIR --out OBJ.json [--markdown]
          per object: mutants, killed, timed out, survived, uncovered, efficacy

Efficacy here is (killed + timed out) / (killed + timed out + survived): an uncovered mutant is apart, as gremlins'
NOT COVERED is. Refusals print `REFUSED <CODE>: detail` and exit 2.
"""

import argparse
import hashlib
import json
import os
import sys
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import object_model  # noqa: E402  (unchanged: go_object_id, _attribute)

COSTS_SCHEMA = "object-mutation-costs/1"
MERGED_SCHEMA = "object-mutation-merged/1"
OBJECTS_SCHEMA = "object-mutation-objects/1"
DONE = ("killed", "timed-out", "survived")


class Refused(Exception):
    """A refusal with a stable code."""

    def __init__(self, code: str, detail: str):
        super().__init__(f"{code}: {detail}")
        self.code, self.detail = code, detail


def digest(obj: object) -> str:
    """sha256 of the canonical JSON form."""
    return (
        "sha256:"
        + hashlib.sha256(
            json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
    )


def read(path: str | Path, what: str) -> dict:
    """A JSON object, or a refusal naming what it should have been."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Refused("INPUT", f"{what} {path}: {exc}") from exc
    if not isinstance(doc, dict):
        raise Refused("INPUT", f"{what} {path}: not a JSON object")
    return doc


def write(path: str, doc: dict) -> None:
    """Write a JSON document deterministically."""
    Path(path).write_text(
        json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )


def catalogue_mutants(cat: dict) -> list[dict]:
    """The mutants of a catalog-v1 document, checked for shape and unique ids."""
    if cat.get("document_type") != "go-mutants/catalog":
        raise Refused(
            "CATALOGUE",
            f"not a go-mutants catalogue: document_type {cat.get('document_type')!r}",
        )
    ms = cat.get("mutants")
    if not isinstance(ms, list) or not ms:
        raise Refused("CATALOGUE", "no mutants")
    ids = [m.get("id") for m in ms]
    if len(set(ids)) != len(ids) or not all(
        isinstance(i, str) and len(i) == 64 for i in ids
    ):
        raise Refused("CATALOGUE", "mutant ids are not unique 64-hex strings")
    return ms


def costs(runs: list[dict]) -> dict:
    """Seconds per mutant per file from measured mutants (duration_ms), and the mean over all of them."""
    total: Counter = Counter()
    count: Counter = Counter()
    for run in runs:
        for m in run.get("mutants", []):
            if m.get("outcome") in DONE and isinstance(
                m.get("duration_ms"), (int, float)
            ):
                total[m["path"]] += m["duration_ms"] / 1000
                count[m["path"]] += 1
    if not count:
        raise Refused("COSTS", "no measured mutant with a duration")
    files = {
        p: {"mutants": count[p], "seconds_per_mutant": round(total[p] / count[p], 4)}
        for p in sorted(count)
    }
    return {
        "schema": COSTS_SCHEMA,
        "files": files,
        "default_seconds_per_mutant": round(
            sum(total.values()) / sum(count.values()), 4
        ),
    }


def line_col(text: bytes, offset: int) -> tuple[int, int]:
    """1-based line and column (in bytes, as go/token counts) of a byte offset."""
    before = text[:offset]
    line = before.count(b"\n") + 1
    return line, offset - (before.rfind(b"\n") + 1) + 1


def spans(mutants: list[dict], root: str) -> dict[str, list[tuple]]:
    """Per file, (path, line, col, end line, end col, mutant) of every mutant, from its byte span in the source."""
    out: dict[str, list[tuple]] = {}
    sources: dict[str, bytes] = {}
    for m in mutants:
        p = m["path"]
        if p not in sources:
            sources[p] = (Path(root) / p).read_bytes()
        (sl, sc), (el, ec) = line_col(sources[p], m["start_byte"]), line_col(
            sources[p], m["end_byte"]
        )
        out.setdefault(p, []).append((p, sl, sc, el, ec, m))
    return out


def file_objects(fdump: dict, module: str) -> list[tuple]:
    """(object-id/1, start, end) of the functions of one inventory file."""
    if fdump.get("error"):
        raise Refused("INVENTORY", f"{fdump['file']}: {fdump['error']}")
    rel = fdump["file"]
    return [
        (
            object_model.go_object_id(module, rel, fn, fdump.get("build", "")),
            (fn["start"]["line"], fn["start"]["col"]),
            (fn["end"]["line"], fn["end"]["col"]),
        )
        for fn in fdump["funcs"]
    ]


def attribute(
    mutants: list[dict], inventory: dict, module: str, root: str
) -> dict[str, str | None]:
    """{mutant id: its object-id/1}, None for a mutant that lies in no single object (object_model's rule)."""
    by_file = spans(mutants, root)
    out: dict[str, str | None] = {m["id"]: None for m in mutants}
    for fdump in inventory.get("files", []):
        res, _ = object_model._attribute(
            by_file.get(fdump["file"], []), file_objects(fdump, module)
        )
        for oid, blocks in res["blocks"].items():
            for b in blocks:
                out[b[5]["id"]] = oid
    return out


def objects(merged: dict, inventory: dict, module: str, root: str) -> dict:
    """Per object: the attributed mutants by outcome; UNVERIFIABLE when a mutant cuts it."""
    blocks_by_file = {
        p: [
            (*b[:5], "uncovered" if b[5].get("uncovered") else b[5]["outcome"])
            for b in bs
        ]
        for p, bs in spans(merged["mutants"], root).items()
    }
    rows: list[dict] = []
    stats: Counter = Counter()
    for fdump in inventory.get("files", []):
        rel = fdump["file"]
        funcs = file_objects(fdump, module)
        res, st = object_model._attribute(blocks_by_file.get(rel, []), funcs)
        stats.update(st)
        for oid, _, _ in funcs:
            c = Counter(b[5] for b in res["blocks"][oid])
            k = c["killed"] + c["timed-out"]
            row: dict[str, Any] = {
                "object": oid,
                "file": rel,
                "mutants": sum(c.values()),
                **{o: c[o] for o in (*DONE, "uncovered")},
            }
            if res["partial"][oid]:
                row["mutation"] = object_model.unverifiable(
                    "MUTANT_SPAN_CUTS_OBJECT", partial=res["partial"][oid]
                )
            elif not row["mutants"]:
                row["mutation"] = object_model.not_applicable("NO_MUTANT")
            else:
                row["mutation"] = object_model.field(
                    "MEASURED",
                    efficacy=(
                        round(100 * k / (k + c["survived"]), 2)
                        if k + c["survived"]
                        else None
                    ),
                )
            rows.append(row)
    inv_files = {f["file"] for f in inventory.get("files", [])}
    stats["mutants_in_files_not_in_inventory"] = sum(
        len(v) for p, v in blocks_by_file.items() if p not in inv_files
    )
    body = {
        "schema": OBJECTS_SCHEMA,
        "merged_plan_digest": merged.get("plan_digest"),
        "objects": rows,
        "attribution": dict(stats),
    }
    return {**body, "digest": digest(body)}


def markdown(doc: dict, limit: int = 40) -> str:
    """The weakest measured objects first, as a table."""
    measured = [
        r
        for r in doc["objects"]
        if r["mutation"].get("state") == "MEASURED"
        and r["mutation"].get("efficacy") is not None
    ]
    measured.sort(
        key=lambda r: (r["mutation"]["efficacy"], -r["survived"], r["object"])
    )
    out = [
        "| object | mutants | survived | uncovered | efficacy |",
        "|---|---|---|---|---|",
    ]
    for r in measured[:limit]:
        out.append(
            f"| `{r['object']}` | {r['mutants']} | {r['survived']} | {r['uncovered']} | {r['mutation']['efficacy']:.2f}% |"
        )
    a = doc["attribution"]
    unv = sum(1 for r in doc["objects"] if r["mutation"].get("state") == "UNVERIFIABLE")
    out.append("")
    out.append(
        f"objects {len(doc['objects'])}, measured {len(measured)}, UNVERIFIABLE {unv}; attribution {json.dumps(a, sort_keys=True)}"
    )
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    """Command line entry; a refusal exits 2."""
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("costs")
    p.add_argument("--run", nargs="+", required=True)
    p.add_argument("--out", required=True)
    p = sub.add_parser("objects")
    for n in ("merged", "inventory", "module", "root", "out"):
        p.add_argument(f"--{n}", required=True)
    p.add_argument("--markdown", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "costs":
            write(a.out, costs([read(r, "run report") for r in a.run]))
        else:
            doc = objects(
                read(a.merged, "merged"),
                read(a.inventory, "inventory"),
                a.module,
                a.root,
            )
            write(a.out, doc)
            if a.markdown:
                print(markdown(doc))
    except Refused as exc:
        print(f"REFUSED {exc.code}: {exc.detail}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
