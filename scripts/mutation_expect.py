#!/usr/bin/env python3
"""CIR-01 (research fork): the mutation expect list, a REPORT beside a measured run of the object queue.

The expect list (mutation-expect/1, scripts/mutation_expect.schema.json) classifies surviving mutants: equivalent,
equivalent by contract, an accepted difference, unstable, a reproducible hang (NON_TERMINATING) or unresolved. It is
report only: it never skips a measurement, never changes a measured verdict and loosens no gate. The report shows the
raw result of the run (final.json, unchanged) and, apart from it, the result as the list evaluates it.

A classification names the input it was made on: the run's input_merkle_hash, its git tree and the tool pins. It
applies to a run of exactly that input and those tools, and to the object the mutant belongs to there (object-id/1,
the identity of the queue; no second registry). The queue's input_merkle_hash covers the whole run, not one object:
any change to the tree makes every classification STALE. Selective validity (a classification surviving a change
elsewhere) needs the per-object Merkle mechanism of P1B, which this prototype does not have.

Only an ACCEPTED classification changes the evaluated result, and only for a LIVED mutant of an equivalence-like
category; a PROPOSED one is listed, not counted. A NON_TERMINATING mutant stays TIMED OUT in both views: a hang is
reported as such, never as a kill.

Refused (ExpectError), so the list must be fixed before any report: a document the schema refuses (an unknown
category included), a duplicated mutant, an evidence file that is missing, has another digest or does not name the
mutant, a mutant the run's catalogue does not hold (a foreign mutant). Reported, not refused: an entry made on
another input (STALE), an entry whose object is not the mutant's object here (STALE), an entry of a mutant that did
not survive (LISTED_NOT_SURVIVING), a category the measured status contradicts (MISMATCH).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess  # nosec B404 - git with fixed arguments
import sys
from collections import Counter
from pathlib import Path

import jsonschema

sys.path.insert(0, str(Path(__file__).resolve().parent))
import object_mutation as om  # noqa: E402  (attribution to object-id/1)

SCHEMA_PATH = Path(__file__).resolve().parent / "mutation_expect.schema.json"
REPORT_SCHEMA = "mutation-expect-report/1"
# the statuses a classification is about: a mutant no test killed
SURVIVING = ("LIVED", "TIMED OUT", "NOT COVERED")
# the categories that, ACCEPTED, take a LIVED mutant out of the evaluated efficacy's denominator
EQUIVALENCE_LIKE = ("EQUIVALENT", "CONTRACT_EQUIVALENT", "ACCEPTED_DIFFERENCE")


class ExpectError(Exception):
    """A list that cannot be used: code is the reason class, the message says which entry."""

    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code


def sha256_file(path: Path) -> str:
    """The hex sha256 of a file's bytes."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path: str | Path, root: str | Path) -> dict:
    """The expect list at path, checked against its schema and its evidence under root."""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    validate(doc, root)
    return doc


def validate(doc: dict, root: str | Path) -> None:
    """Refuse a document the schema refuses, a duplicated mutant or evidence that does not hold."""
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    try:
        jsonschema.validate(doc, schema)
    except jsonschema.ValidationError as bad:
        where = "/".join(str(p) for p in bad.absolute_path)
        raise ExpectError("SCHEMA", f"{where or 'document'}: {bad.message}") from None
    seen: set[str] = set()
    for e in doc["entries"]:
        mid = e["mutant_id"]
        if mid in seen:
            raise ExpectError("DUPLICATE", f"mutant {mid[:12]} is classified twice")
        seen.add(mid)
        for ev in e["evidence"]:
            f = Path(root) / ev["path"]
            if not f.is_file():
                raise ExpectError(
                    "EVIDENCE", f"mutant {mid[:12]}: {ev['path']} does not exist"
                )
            if sha256_file(f) != ev["sha256"]:
                raise ExpectError(
                    "EVIDENCE",
                    f"mutant {mid[:12]}: {ev['path']} is not the file it names",
                )
            if mid[:12] not in f.read_text(encoding="utf-8", errors="replace"):
                raise ExpectError(
                    "EVIDENCE",
                    f"mutant {mid[:12]}: {ev['path']} does not name the mutant",
                )


def check_catalogue(doc: dict, catalogue_ids: set[str]) -> None:
    """Refuse a classification of a mutant the run's catalogue does not hold."""
    for e in doc["entries"]:
        if e["mutant_id"] not in catalogue_ids:
            raise ExpectError(
                "FOREIGN",
                f"mutant {e['mutant_id'][:12]} is not in the catalogue of the run",
            )


def efficacy(killed: int, lived: int) -> float | None:
    """KILLED / (KILLED + LIVED) in percent, None without either."""
    return round(100 * killed / (killed + lived), 2) if killed + lived else None


def report(doc: dict, final: dict, taskset: dict, owner: dict[str, str | None]) -> dict:
    """The raw result of the run and, apart from it, the result as the expect list evaluates it.

    owner is {mutant id: object-id/1} of the run (object_mutation.attribute); final and taskset are the run's.
    """
    check_catalogue(doc, set(taskset["catalogue_ids"]))
    hashes = {t["input_merkle_hash"] for t in taskset["tasks"]}
    if len(hashes) != 1:
        raise ExpectError(
            "INPUT", f"the task set has {len(hashes)} input hashes, not one"
        )
    run_input = {
        "scope": "run",
        "input_merkle_hash": hashes.pop(),
        "tree": taskset["tree"],
    }
    tools = {k: taskset["tools"][k] for k in ("go-mutants", "objmutexec_go_sum")}
    measured = {m["id"]: m for m in final["mutants"]}
    by_id = {e["mutant_id"]: e for e in doc["entries"]}

    rows = []
    for mid, m in sorted(measured.items()):
        if m["status"] not in SURVIVING:
            continue
        e = by_id.get(mid)
        row = {
            "id": mid,
            "status": m["status"],
            "object": owner.get(mid),
            "path": m["path"],
            "line": m.get("line"),
        }
        if m.get("attempts"):
            row["attempts"] = m["attempts"]
        if e is None:
            row["verdict"] = "UNRESOLVED"
            row["why"] = "no classification"
        elif e["input"] != run_input or e["tool"] != tools:
            row["verdict"] = "STALE"
            row["why"] = "classified on another input or tool"
        elif e["object_id"] != owner.get(mid):
            row["verdict"] = "STALE"
            row["why"] = f"classified in {e['object_id']}, here in {owner.get(mid)}"
        elif (e["category"] == "NON_TERMINATING") != (m["status"] == "TIMED OUT"):
            row["verdict"] = "MISMATCH"
            row["why"] = f"{e['category']} for a mutant measured {m['status']}"
        else:
            row["verdict"] = e["category"]
            row["review"] = e["review"]
            if "validity" in e:
                row["validity"] = e["validity"]
        rows.append(row)

    problems = [
        {
            "id": mid,
            "problem": "LISTED_NOT_SURVIVING",
            "status": measured[mid]["status"],
        }
        for mid in sorted(by_id)
        if mid in measured and measured[mid]["status"] not in SURVIVING
    ]
    stale = sum(1 for r in rows if r["verdict"] == "STALE")
    statuses = Counter(m["status"] for m in measured.values())
    killed, lived = statuses.get("KILLED", 0), statuses.get("LIVED", 0)
    excluded = sum(
        1
        for r in rows
        if r["status"] == "LIVED"
        and r["verdict"] in EQUIVALENCE_LIKE
        and r.get("review") == "ACCEPTED"
    )
    verdicts = Counter(
        r["verdict"] + (f"/{r['review']}" if "review" in r else "") for r in rows
    )
    return {
        "schema": REPORT_SCHEMA,
        "run": {
            "input": run_input,
            "tools": tools,
            "plan_digest": final.get("plan_digest"),
        },
        "raw": {
            "statuses": dict(sorted(statuses.items())),
            "efficacy": efficacy(killed, lived),
            "retimed": final.get("retimed", {}),
        },
        "evaluated": {
            "note": "only ACCEPTED classifications count; the raw result above is the measurement",
            "excluded_lived": excluded,
            "efficacy": efficacy(killed, lived - excluded),
            "timed_out": statuses.get("TIMED OUT", 0),
            "verdicts": dict(sorted(verdicts.items())),
            "stale": stale,
        },
        "problems": problems,
        "survivors": rows,
    }


def markdown(rep: dict) -> str:
    """The report as Markdown: the raw result first, then the evaluated one, then what needs attention."""
    raw, ev = rep["raw"], rep["evaluated"]
    lines = [
        "# Mutation expect report (CIR-01, report only)",
        "",
        f"Run input `{rep['run']['input']['input_merkle_hash']}` (run-level), tree `{rep['run']['input']['tree']}`.",
        "",
        "## Raw result (the measurement)",
        "",
        "| Status | Mutants |",
        "|---|---|",
        *(f"| {k} | {v} |" for k, v in raw["statuses"].items()),
        "",
        f"Raw efficacy (KILLED / (KILLED + LIVED)): **{raw['efficacy']}%**.",
        "",
        "## Evaluated by the expect list (separate; changes no verdict)",
        "",
        f"ACCEPTED classifications take {ev['excluded_lived']} LIVED mutants out: evaluated efficacy "
        f"**{ev['efficacy']}%**. TIMED OUT stays {ev['timed_out']}.",
        "",
        "| Survivor verdict | Mutants |",
        "|---|---|",
        *(f"| {k} | {v} |" for k, v in ev["verdicts"].items()),
        "",
        f"STALE: {ev['stale']} classifications made on another input; they are not carried over (a new "
        "input needs each reason re-checked, per object only with P1B).",
        "",
        f"Problems: {len(rep['problems'])} entries of mutants that did not survive.",
    ]
    return "\n".join(lines) + "\n"


def tree_of(root: str) -> str:
    """The git tree of HEAD at root."""
    return subprocess.run(  # nosec B603 B607 - fixed git arguments
        ["git", "-C", root, "rev-parse", "HEAD^{tree}"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def main(argv: list[str] | None = None) -> int:
    """validate: check an expect list; report: the raw and the evaluated result of a run."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser(
        "validate", help="check the list against its schema and evidence"
    )
    v.add_argument("--expect", required=True)
    v.add_argument(
        "--evidence-root", default=".", help="where the evidence paths resolve"
    )
    r = sub.add_parser("report", help="the raw and the evaluated result of one run")
    r.add_argument("--expect", required=True)
    r.add_argument(
        "--root", required=True, help="a checkout of the run's tree (attribution)"
    )
    r.add_argument(
        "--evidence-root", default=".", help="where the evidence paths resolve"
    )
    r.add_argument("--final", required=True)
    r.add_argument("--taskset", required=True)
    r.add_argument("--catalogue", required=True)
    r.add_argument("--inventory", required=True)
    r.add_argument("--module", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--markdown")
    a = p.parse_args(argv)
    try:
        doc = load(a.expect, a.evidence_root)
        if a.cmd == "validate":
            print(f"{len(doc['entries'])} classifications, schema and evidence hold")
            return 0
        ts = json.loads(Path(a.taskset).read_text(encoding="utf-8"))
        ts = ts.get("taskset", ts)
        if tree_of(a.root) != ts["tree"]:
            raise ExpectError(
                "TREE", f"{a.root} is not a checkout of the run's tree {ts['tree']}"
            )
        cat = json.loads(Path(a.catalogue).read_text(encoding="utf-8"))
        inv = json.loads(Path(a.inventory).read_text(encoding="utf-8"))
        owner = om.attribute(om.catalogue_mutants(cat), inv, a.module, a.root)
        final = json.loads(Path(a.final).read_text(encoding="utf-8"))
        rep = report(doc, final, ts, owner)
    except ExpectError as e:
        print(f"REFUSED {e}", file=sys.stderr)
        return 1
    Path(a.out).write_text(json.dumps(rep, indent=1) + "\n", encoding="utf-8")
    md = markdown(rep)
    if a.markdown:
        Path(a.markdown).write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
