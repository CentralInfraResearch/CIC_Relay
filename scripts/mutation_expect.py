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
import gzip
import hashlib
import json
import re
import subprocess  # nosec B404 - git with fixed arguments
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import jsonschema

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mutant_locator as ml  # noqa: E402  (P1B.4, the object-bound locator)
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
        elif e["input"]["scope"] == "object":
            row["verdict"] = "STALE"
            row["why"] = (
                "object-scope input: selective validity is a report (P1B.5); a run-level report reuses no "
                "classification"
            )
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


# ---------------------------------------------------------------------------------------------------------------------
# P1B.5: mutation-expect/2, the object-scope input, the selective evaluation (report only) and the audited carry step.
#
# Nothing here is read by `report`: a run-level report reuses no classification (an object-scope entry is STALE there),
# no measurement is skipped (D10 HOLD) and the review status of an entry is never changed.

SELECT_SCHEMA = "mutation-expect-select/1"
BIND_SCHEMA = "mutation-expect-bind/1"
CARRY_SCHEMA = "mutation-expect-carry/1"
# 9.3 in order, then the additions A1-A4 (P1B-TERV 9.3a): the first violated condition is the code, all are listed
CONDITIONS = (
    (1, "ENV_CHANGED", "TOOL_CHANGED"),
    (2, "OBJECT_GONE", "UNVERIFIABLE_OBJECT"),
    (
        3,
        "UNVERIFIABLE_CLOSURE",
    ),
    (
        4,
        "CODE_CHANGED",
    ),
    (
        5,
        "DEPENDENCY_CHANGED",
    ),
    (6, "TEST_SET_CHANGED", "RUNTIME_INPUT_CHANGED", "TEST_SET_UNKEYED"),
    ("A3", "CALLERS_CHANGED", "CALLERS_UNKNOWN"),
    (7, "MUTANT_NOT_FOUND", "MUTANT_AMBIGUOUS", "MUTANT_UNLOCATED"),
    (
        8,
        "CONDITION_UNTYPED",
        "CONDITION_CHANGED",
        "CITATION_UNVERIFIABLE",
        "CITATION_UNRESOLVED",
    ),
    (
        9,
        "EVIDENCE",
    ),
)
ORDER = [c for row in CONDITIONS for c in row[1:]]
TOOL_COMPONENTS = ("tools", "files", "rules")
CITATION = re.compile(r"\b([\w./-]+\.go):(\d+(?:-\d+)?(?:,\s*\d+(?:-\d+)?)*)")


def _h(v: Any) -> str:
    """sha256 of the canonical JSON (sorted keys) of a value."""
    return hashlib.sha256(json.dumps(v, sort_keys=True).encode()).hexdigest()


def keys_for_tree(doc: dict, tree: str) -> dict:
    """KN8: the object-keys/1 document if it describes `tree`, else ExpectError (the evaluation then is FULL)."""
    if not isinstance(doc, dict) or doc.get("schema") != "object-keys/1":
        raise ExpectError("KEYS", "not an object-keys/1 document")
    if (doc.get("provenance") or {}).get("tree") != tree:
        raise ExpectError(
            "KEYS",
            f"the key document describes {(doc.get('provenance') or {}).get('tree')}, not {tree}",
        )
    return doc


def package_of(obj: dict, module: str) -> str:
    """The import path of an object's package, from its file."""
    d = str(Path(obj["file"]).parent)
    return module if d == "." else f"{module}/{d}"


def reaching_packages(keys: dict, pkg: str) -> list[str]:
    """A1: every module package whose test binary holds pkg (pkg itself included when it has tests)."""
    return sorted(p for p, clos in keys.get("test_binaries", {}).items() if pkg in clos)


def _callers(graph: dict, node: str) -> set[str] | None:
    """A3: the non-test nodes that reach node over the graph's edges, transitively; None if node is not in it."""
    nodes = {n["id"]: n for n in graph["nodes"]}
    if node not in nodes:
        return None
    rev: dict[str, set[str]] = {}
    for n in graph["nodes"]:
        for d in n.get("deps", []):
            rev.setdefault(d, set()).add(n["id"])
    seen: set[str] = set()
    stack = [node]
    while stack:
        x = stack.pop()
        for c in rev.get(x, ()):
            if c not in seen and not nodes[c].get("test"):
                seen.add(c)
                stack.append(c)
    seen.discard(node)
    return seen


def _closure(graph: dict, node: str) -> set[str]:
    """The nodes node depends on, transitively."""
    deps = {n["id"]: n.get("deps", []) for n in graph["nodes"]}
    seen: set[str] = set()
    stack = [node]
    while stack:
        for d in deps.get(stack.pop(), []):
            if d not in seen:
                seen.add(d)
                stack.append(d)
    return seen


def _caller_state(graph: dict, node: str) -> dict | None:
    """A3: {caller node: its own source hash}; None if the node is not in the graph."""
    cs = _callers(graph, node)
    if cs is None:
        return None
    src = {n["id"]: n.get("src_sha256") for n in graph["nodes"]}
    return {c: src[c] for c in sorted(cs)}


def _citations(entry: dict, graph: dict, home: str) -> tuple[list[str], list[str]]:
    """A4: the graph nodes whose span holds a line the entry's reason or validity cites, and the citations that resolve
    to no node or to an ambiguous file. A bare file name is looked up in the object's own directory first.
    """
    text = (
        entry.get("reason", "")
        + " "
        + " ".join((entry.get("validity") or {}).get("conditions", []))
    )
    files: dict[str, list[dict]] = {}
    for n in graph["nodes"]:
        files.setdefault(n["file"], []).append(n)
    found, bad = set(), []
    for name, ranges in CITATION.findall(text):
        cand = [f for f in files if f == name] or [
            f for f in files if f == f"{home}/{name}"
        ]
        cand = cand or [f for f in files if f.endswith("/" + name)]
        if len(cand) != 1:
            bad.append(
                f"{name}: {'no' if not cand else len(cand)} file(s) in the graph"
            )
            continue
        for r in ranges.split(","):
            lo, _, hi = r.strip().partition("-")
            a, b = int(lo), int(hi or lo)
            hit = [
                n["id"]
                for n in files[cand[0]]
                if n.get("line", 0) <= b and a <= n.get("end_line", -1)
            ]
            if not hit:
                bad.append(f"{cand[0]}:{r.strip()}: in no object")
            found.update(hit)
    return sorted(found), bad


def bind(
    entry: dict, keys: dict, graph: dict, table: dict, module: str = "centralrelay"
) -> dict:
    """The object-scope input (mutation-expect/2) of one entry, on the tree it was classified on.

    keys, graph and table must describe that tree (keys_for_tree). Nothing is decided here: an object that is not keyed,
    not COMPLETE or not the mutant's object here yields an input with `unbound` reasons, which select reports.
    """
    tree = entry["input"]["tree"]
    keys_for_tree(keys, tree)
    oid = entry["object_id"]
    unbound = []
    obj = keys["objects"].get(oid)
    rec = table["mutants"].get(entry["mutant_id"]) or {}
    loc = rec.get("locator") if rec.get("status") == "ATTRIBUTED" else None
    if obj is None:
        unbound.append("OBJECT_NOT_KEYED")
    elif obj["status"] != "COMPLETE":
        unbound.append("OBJECT_" + obj["status"])
    if loc is None:
        unbound.append("MUTANT_UNATTRIBUTED")
    elif loc["object_id"] != oid:
        unbound.append(f"ATTRIBUTED_TO {loc['object_id']}")
    if keys["env"]["status"] != "COMPLETE":
        unbound.append("ENV_" + keys["env"]["status"])
    inp: dict[str, Any] = {
        "scope": "object",
        "object_id": oid,
        "tree": tree,
        "keys_mode": keys["provenance"]["mode"],
        "env": keys["env"]["key"],
        "env_parts": {k: _h(v) for k, v in sorted(keys["env"]["components"].items())},
    }
    if obj is not None:
        pkg = package_of(obj, module)
        inp.update(own=obj["own"], **{"in": obj["in"]})
        tests, runtime = {}, {}
        for p in reaching_packages(keys, pkg):
            k = keys["packages"].get(p)
            ok = k is not None and k["status"] == "COMPLETE"
            tests[p] = k["test_set"] if ok else None
            runtime[p] = k.get("runtime") if ok else None
        inp.update(tests=tests, runtime=runtime)
        callers = _caller_state(graph, obj["node"])
        inp["callers"] = _h(callers) if callers is not None else None
        cited, bad = _citations(entry, graph, str(Path(obj["file"]).parent))
        closure = _closure(graph, obj["node"])
        caller_set = set(callers or {})
        cit: dict[str, Any] = {}
        for n in cited:
            o = keys["objects"].get(_oid_of(keys, n))
            if o is not None:
                cit[n] = o["in"]
            elif n in closure or n in caller_set:
                cit[n] = "COVERED"  # condition 5 (in) or A3 (callers) already holds it
            else:
                cit[n] = None
        inp["citations"] = cit
        if bad:
            inp["citations_unresolved"] = bad
    if loc is not None:
        inp["locator"] = loc
    if unbound:
        inp["unbound"] = unbound
    return inp


def _oid_of(keys: dict, node: str) -> str:
    """The object id of a graph node in a key document ('' when the node is not a keyed object)."""
    idx = keys.setdefault(
        "_node_index", {o["node"]: k for k, o in keys["objects"].items()}
    )
    return idx.get(node, "")


def evaluate(
    entry: dict,
    old: dict,
    new_keys: dict,
    new_graph: dict,
    new_table: dict,
    evidence_root: str | Path,
    module: str = "centralrelay",
) -> dict:
    """One entry against the new tree: CARRIED, or the first violated condition (9.3 + 9.3a) and all of them.

    `old` is the entry's bound input (bind, on the classification tree). Report only: CARRIED changes nothing.
    """
    v: list[tuple[str, str]] = []
    if old.get("unbound"):
        v.append(
            (
                "UNVERIFIABLE_OBJECT",
                "not bound on its own tree: " + ", ".join(old["unbound"]),
            )
        )
    ne = new_keys["env"]
    if ne["status"] != "COMPLETE":
        v.append(("ENV_CHANGED", "the new environment is " + ne["status"]))
    elif ne["key"] != old.get("env"):
        parts = {k: _h(x) for k, x in ne["components"].items()}
        moved = sorted(
            k
            for k in set(parts) | set(old.get("env_parts", {}))
            if parts.get(k) != old.get("env_parts", {}).get(k)
        )
        v.append(
            (
                (
                    "TOOL_CHANGED"
                    if moved and set(moved) <= set(TOOL_COMPONENTS)
                    else "ENV_CHANGED"
                ),
                "moved: " + ", ".join(moved),
            )
        )
    oid = old["object_id"]
    obj = new_keys["objects"].get(oid)
    new_tests: dict[str, Any] = {}
    if obj is None:
        v.append(("OBJECT_GONE", "not an object of the new tree"))
    else:
        if obj["status"] != "COMPLETE":
            corr = [r for r in obj.get("reasons", []) if r.startswith("correspondence")]
            v.append(
                (
                    "UNVERIFIABLE_OBJECT" if corr else "UNVERIFIABLE_CLOSURE",
                    "; ".join(obj.get("reasons", []))[:300],
                )
            )
        if obj["own"] != old.get("own"):
            v.append(("CODE_CHANGED", "own"))
        if obj["in"] != old.get("in"):
            v.append(("DEPENDENCY_CHANGED", "in"))
        pkg = package_of(obj, module)
        for p in reaching_packages(new_keys, pkg):
            k = new_keys["packages"].get(p)
            ok = k is not None and k["status"] == "COMPLETE"
            new_tests[p] = (
                k["test_set"] if ok else None,
                k.get("runtime") if ok else None,
            )
        ot = old.get("tests", {})
        if set(ot) != set(new_tests):
            v.append(
                (
                    "TEST_SET_CHANGED",
                    "reaching packages: +%s -%s"
                    % (
                        sorted(set(new_tests) - set(ot)),
                        sorted(set(ot) - set(new_tests)),
                    ),
                )
            )
        for p in sorted(set(ot) | set(new_tests)):
            ts, rd = new_tests.get(p, (None, None))
            if ot.get(p) is None or ts is None:
                v.append(("TEST_SET_UNKEYED", p))
            elif rd != old.get("runtime", {}).get(p):
                v.append(("RUNTIME_INPUT_CHANGED", p))
            elif ts != ot.get(p):
                v.append(("TEST_SET_CHANGED", p))
        callers = _caller_state(new_graph, obj["node"])
        if callers is None or old.get("callers") is None:
            v.append(("CALLERS_UNKNOWN", "the object is not in a graph"))
        elif _h(callers) != old["callers"]:
            v.append(
                (
                    "CALLERS_CHANGED",
                    "a caller (transitive, non-test) was added, removed or changed",
                )
            )
    loc = old.get("locator")
    new_id = None
    if loc is None:
        v.append(("MUTANT_UNLOCATED", "no locator"))
    else:
        hit = ml.locate([loc], new_table)[0]
        if hit["status"] == "FOUND":
            new_id = hit["mutant_id"]
        elif hit["status"] in ("MUTANT_NOT_FOUND", "MUTANT_AMBIGUOUS"):
            v.append((hit["status"], "%d candidates" % len(hit.get("candidates", []))))
        else:
            v.append(("MUTANT_NOT_FOUND", hit["status"]))
    validity = entry.get("validity")
    if validity and not validity.get("factors"):
        v.append(("CONDITION_UNTYPED", "validity conditions without typed factors"))
    for f in (validity or {}).get("factors", []):
        if f["kind"] == "object":
            o = new_keys["objects"].get(f["object_id"])
            if o is None or o["status"] != "COMPLETE" or o["in"] != f.get("in"):
                v.append(("CONDITION_CHANGED", f["object_id"]))
    for bad in old.get("citations_unresolved", []):
        v.append(("CITATION_UNRESOLVED", bad))
    new_idx = {o["node"]: o for o in new_keys["objects"].values()}
    for node, was in sorted(old.get("citations", {}).items()):
        o = new_idx.get(node)
        if was == "COVERED":
            continue
        if was is None:
            v.append(
                (
                    "CITATION_UNRESOLVED",
                    f"{node}: neither keyed nor in the closure or the callers",
                )
            )
        elif o is None or o["in"] != was:
            v.append(("CONDITION_CHANGED", f"cited {node}"))
        elif o["status"] != "COMPLETE":
            v.append(("CITATION_UNVERIFIABLE", f"cited {node}"))
    for ev in entry["evidence"]:
        f = Path(evidence_root) / ev["path"]
        if not f.is_file() or sha256_file(f) != ev["sha256"]:
            v.append(("EVIDENCE", ev["path"]))
    v.sort(key=lambda x: ORDER.index(x[0]))
    row: dict[str, Any] = {
        "mutant_id": entry["mutant_id"],
        "object_id": oid,
        "verdict": "CARRIED" if not v else v[0][0],
        "violations": [{"code": c, "detail": d} for c, d in v],
    }
    if new_id:
        row["new_mutant_id"] = new_id
    return row


def select(
    doc: dict,
    bound: dict,
    new_keys: dict,
    new_graph: dict,
    new_table: dict,
    evidence_root: str | Path,
    new_tree: str,
) -> dict:
    """The selective evaluation of every entry (mutation-expect-select/1), report only.

    bound is the bind report of the classification tree(s): the old graph's side (E5). Every entry gets exactly one
    verdict; an entry with no bound input is UNVERIFIABLE_OBJECT, never skipped.
    """
    keys_for_tree(new_keys, new_tree)
    by = bound.get("inputs", {})
    rows = []
    for e in doc["entries"]:
        old = e["input"] if e["input"]["scope"] == "object" else by.get(e["mutant_id"])
        if old is None:
            rows.append(
                {
                    "mutant_id": e["mutant_id"],
                    "object_id": e["object_id"],
                    "verdict": "UNVERIFIABLE_OBJECT",
                    "violations": [
                        {"code": "UNVERIFIABLE_OBJECT", "detail": "no bound input"}
                    ],
                }
            )
            continue
        rows.append(evaluate(e, old, new_keys, new_graph, new_table, evidence_root))
    verdicts = Counter(r["verdict"] for r in rows)
    first = Counter(r["violations"][0]["code"] for r in rows if r["violations"])
    return {
        "schema": SELECT_SCHEMA,
        "note": "report only: CARRIED measures nothing less and changes no review status; a carried entry still needs "
        "its measurement (D10 HOLD), and the run-level report reuses none of it",
        "new_tree": new_tree,
        "new_keys_mode": new_keys["provenance"]["mode"],
        "bound_sha256": _h(bound),
        "entries": len(rows),
        "carried": verdicts.get("CARRIED", 0),
        "invalidated": len(rows) - verdicts.get("CARRIED", 0),
        "verdicts": dict(sorted(verdicts.items())),
        "first_code": dict(sorted(first.items())),
        "any_code": dict(
            sorted(Counter(c["code"] for r in rows for c in r["violations"]).items())
        ),
        "rows": rows,
    }


def carry(
    doc: dict, sel: dict, bound: dict, new_bound: dict, by: str, sel_sha256: str
) -> tuple[dict, dict]:
    """The audited carry step (D14): a NEW expect document in which every CARRIED entry is rebound to the new tree, with
    carried_from naming its old mutant and input, the selection report and who carried it. Category, review, decided_by,
    reason and evidence are kept as they are; an entry that is not CARRIED is copied unchanged. Returns (doc, audit).

    The cited objects are kept as they were resolved on the classification tree (the reason's line numbers belong to
    that tree): CARRIED means each of them still has the same in key, which the new input records.
    """
    if sel.get("bound_sha256") != _h(bound):
        raise ExpectError(
            "CARRY", "the selection report was not made from this bind report"
        )
    rows = {r["mutant_id"]: r for r in sel["rows"]}
    out, audit = [], []
    for e in doc["entries"]:
        r = rows.get(e["mutant_id"])
        if r is None:
            raise ExpectError(
                "CARRY", f"mutant {e['mutant_id'][:12]} is not in the selection report"
            )
        if r["verdict"] != "CARRIED":
            out.append(e)
            continue
        old = (
            e["input"]
            if e["input"]["scope"] == "object"
            else bound["inputs"][e["mutant_id"]]
        )
        nid = r["new_mutant_id"]
        ni = new_bound["inputs"].get(nid)
        if ni is None or ni.get("unbound") or ni["object_id"] != e["object_id"]:
            raise ExpectError(
                "CARRY", f"mutant {nid[:12]} is not bound on the new tree"
            )
        ni = dict(ni, citations=old.get("citations", {}))
        ni.pop("citations_unresolved", None)
        n = dict(
            e,
            mutant_id=nid,
            input=ni,
            carried_from={
                "mutant_id": e["mutant_id"],
                "input": e["input"],
                "select_sha256": sel_sha256,
                "by": by,
            },
        )
        out.append(n)
        audit.append({"from": e["mutant_id"], "to": nid, "object_id": e["object_id"]})
    new_doc = dict(doc, schema="mutation-expect/2", entries=out)
    return new_doc, {
        "schema": CARRY_SCHEMA,
        "by": by,
        "select_sha256": sel_sha256,
        "carried": audit,
        "unchanged": len(out) - len(audit),
    }


def _read(path: str) -> Any:
    """A JSON document, gzip-compressed when the path ends in .gz."""
    raw = Path(path).read_bytes()
    return json.loads(gzip.decompress(raw) if path.endswith(".gz") else raw)


def _p1b5(a: argparse.Namespace, doc: dict) -> int:
    """bind / select / carry; every output is written whole or not at all."""
    out: dict
    if a.cmd == "bind":
        keys, graph, table = _read(a.keys), _read(a.graph), _read(a.table)
        keys_for_tree(keys, a.tree)
        ids = Path(a.ids).read_text().split() if a.ids else None
        entries = doc["entries"]
        if ids is not None:
            rows = {
                m: r
                for m, r in table["mutants"].items()
                if r.get("status") == "ATTRIBUTED"
            }
            entries = [
                dict(
                    mutant_id=m,
                    object_id=rows[m]["locator"]["object_id"],
                    reason="",
                    evidence=[],
                    input={"tree": a.tree},
                )
                for m in ids
                if m in rows
            ]
        inputs = {}
        for e in entries:
            src = dict(e, input=dict(e["input"], tree=a.tree))
            inputs[e["mutant_id"]] = bind(src, keys, graph, table)
        unbound = Counter(u for i in inputs.values() for u in i.get("unbound", []))
        out = {
            "schema": BIND_SCHEMA,
            "tree": a.tree,
            "keys_mode": keys["provenance"]["mode"],
            "inputs": inputs,
            "unbound": dict(sorted(unbound.items())),
        }
    elif a.cmd == "select":
        bound = _read(a.bound)
        out = select(
            doc,
            bound,
            _read(a.keys),
            _read(a.graph),
            _read(a.table),
            a.evidence_root,
            a.tree,
        )
    else:
        sel_raw = Path(a.select).read_bytes()
        sel = json.loads(sel_raw)
        if Path(a.out).resolve() == Path(a.expect).resolve():
            raise ExpectError(
                "CARRY", "the carry step writes a new document, never the list it reads"
            )
        new_doc, audit = carry(
            doc,
            sel,
            _read(a.bound),
            _read(a.new_bound),
            a.by,
            hashlib.sha256(sel_raw).hexdigest(),
        )
        validate(new_doc, a.evidence_root)
        Path(a.audit).write_text(
            json.dumps(audit, indent=1, sort_keys=True) + "\n", encoding="utf-8"
        )
        out = new_doc
    Path(a.out).write_text(
        json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    summary = {
        k: v
        for k, v in out.items()
        if k in ("entries", "carried", "invalidated", "first_code", "unbound")
    }
    print(json.dumps(summary or {"entries": len(out.get("entries", []))}))
    return 0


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
    b = sub.add_parser(
        "bind",
        help="P1B.5: the object-scope inputs of the entries, on one tree (a report)",
    )
    s = sub.add_parser(
        "select", help="P1B.5: the selective evaluation against a new tree (a report)"
    )
    c = sub.add_parser(
        "carry", help="P1B.5: the audited carry step, a new expect document"
    )
    for x in (b, s, c):
        x.add_argument("--expect", required=True)
        x.add_argument("--evidence-root", default=".")
        x.add_argument("--out", required=True)
    for x in (b,):
        x.add_argument("--keys", required=True)
        x.add_argument("--graph", required=True)
        x.add_argument("--table", required=True)
        x.add_argument("--tree", required=True, help="the git tree the keys describe")
        x.add_argument(
            "--ids",
            help="bind these mutants (one per line) instead of the entries' own",
        )
    s.add_argument(
        "--bound",
        required=True,
        help="the bind report of the classification tree (the old side)",
    )
    for x in (s,):
        x.add_argument("--keys", required=True)
        x.add_argument("--graph", required=True)
        x.add_argument("--table", required=True)
        x.add_argument("--tree", required=True)
    c.add_argument(
        "--bound",
        required=True,
        help="the bind report the selection was made from (the old side)",
    )
    c.add_argument("--select", required=True)
    c.add_argument(
        "--new-bound",
        required=True,
        help="the bind report of the new tree, of the located mutants",
    )
    c.add_argument("--by", required=True, help="who carries (recorded)")
    c.add_argument("--audit", required=True)
    a = p.parse_args(argv)
    try:
        doc = load(a.expect, a.evidence_root)
        if a.cmd == "validate":
            print(f"{len(doc['entries'])} classifications, schema and evidence hold")
            return 0
        if a.cmd in ("bind", "select", "carry"):
            return _p1b5(a, doc)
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
