"""Tests of scripts/mutation_expect.py: the expect list is report only, and refuses or reports what does not hold."""

import copy
import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import mutation_expect as me  # noqa: E402


def mid(n: int) -> str:
    return f"{n:064x}"


H = "sha256:" + "a" * 64
TREE = "b" * 40
TOOLS = {"go-mutants": "gm@v1", "objmutexec_go_sum": "c" * 64}
OWNER = {mid(1): "go:m/p.F", mid(2): "go:m/p.G", mid(3): "go:m/p.H", mid(4): "go:m/p.I"}


def run() -> tuple[dict, dict]:
    final = {
        "plan_digest": "sha256:" + "d" * 64,
        "retimed": {"TIMED OUT": 1},
        "mutants": [
            {"id": mid(1), "status": "KILLED", "path": "p/a.go", "line": 1},
            {"id": mid(2), "status": "LIVED", "path": "p/a.go", "line": 2},
            {"id": mid(3), "status": "LIVED", "path": "p/a.go", "line": 3},
            {
                "id": mid(4),
                "status": "TIMED OUT",
                "path": "p/a.go",
                "line": 4,
                "attempts": [
                    {
                        "package": "m/p",
                        "timeout_ms": 10,
                        "outcome": "timed_out",
                        "duration_ms": 10,
                    },
                    {
                        "package": "m/p",
                        "timeout_ms": 20,
                        "outcome": "timed_out",
                        "duration_ms": 20,
                    },
                ],
            },
        ],
    }
    ts = {
        "tree": TREE,
        "tools": dict(TOOLS),
        "catalogue_ids": [mid(i) for i in range(1, 5)],
        "tasks": [{"input_merkle_hash": H}, {"input_merkle_hash": H}],
    }
    return final, ts


@pytest.fixture
def root(tmp_path):
    ev = tmp_path / "ev.json"
    ev.write_text(json.dumps([mid(i) for i in range(1, 6)]))
    return tmp_path


def entry(root: Path, n: int, category: str, review: str = "PROPOSED", **kw) -> dict:
    ev = root / "ev.json"
    e = {
        "mutant_id": mid(n),
        "object_id": OWNER.get(mid(n), "go:m/p.X"),
        "rule": "or-to-and",
        "input": {"scope": "run", "input_merkle_hash": H, "tree": TREE},
        "tool": dict(TOOLS),
        "category": category,
        "review": review,
        "reason": "traced",
        "evidence": [
            {"path": "ev.json", "sha256": hashlib.sha256(ev.read_bytes()).hexdigest()}
        ],
    }
    if review == "ACCEPTED":
        e["decided_by"] = "owner, 2026-12-23"
    e.update(kw)
    return e


def doc(*entries) -> dict:
    return {"schema": "mutation-expect/1", "entries": list(entries)}


def test_the_raw_result_stays_the_measurement_and_only_accepted_entries_count(root):
    final, ts = run()
    d = doc(
        entry(root, 2, "EQUIVALENT", "ACCEPTED"),
        entry(root, 3, "EQUIVALENT"),  # proposed: listed, not counted
        entry(root, 4, "NON_TERMINATING", "ACCEPTED"),
    )
    me.validate(d, root)
    before = copy.deepcopy(final)
    rep = me.report(d, final, ts, OWNER)
    assert final == before  # the measured verdicts are not touched
    assert rep["raw"]["statuses"] == {"KILLED": 1, "LIVED": 2, "TIMED OUT": 1}
    assert rep["raw"]["efficacy"] == 33.33
    assert (
        rep["evaluated"]["excluded_lived"] == 1 and rep["evaluated"]["efficacy"] == 50.0
    )
    # a reproducible hang stays TIMED OUT in both views, with both raw attempts
    assert rep["evaluated"]["timed_out"] == 1
    hang = next(r for r in rep["survivors"] if r["id"] == mid(4))
    assert hang["verdict"] == "NON_TERMINATING" and hang["status"] == "TIMED OUT"
    assert [a["outcome"] for a in hang["attempts"]] == ["timed_out", "timed_out"]
    assert rep["evaluated"]["verdicts"] == {
        "EQUIVALENT/ACCEPTED": 1,
        "EQUIVALENT/PROPOSED": 1,
        "NON_TERMINATING/ACCEPTED": 1,
    }
    assert "Raw result" in me.markdown(rep)


def test_an_unlisted_survivor_is_unresolved(root):
    final, ts = run()
    rep = me.report(doc(), final, ts, OWNER)
    assert {r["verdict"] for r in rep["survivors"]} == {"UNRESOLVED"}
    assert rep["evaluated"]["efficacy"] == rep["raw"]["efficacy"]


def test_a_changed_input_hash_makes_the_entry_stale(root):
    final, ts = run()
    ts["tasks"] = [{"input_merkle_hash": "sha256:" + "e" * 64}]
    rep = me.report(doc(entry(root, 2, "EQUIVALENT", "ACCEPTED")), final, ts, OWNER)
    row = next(r for r in rep["survivors"] if r["id"] == mid(2))
    assert row["verdict"] == "STALE" and rep["evaluated"]["excluded_lived"] == 0
    assert rep["evaluated"]["stale"] == 1 and "STALE: 1" in me.markdown(rep)


def test_the_validity_of_a_classification_is_reported_with_it(root):
    final, ts = run()
    v = {
        "environment": "linux/amd64 (64-bit int)",
        "conditions": ["sha256 is collision resistant"],
    }
    d = doc(entry(root, 2, "CONTRACT_EQUIVALENT", validity=v))
    me.validate(d, root)
    assert me.report(d, final, ts, OWNER)["survivors"][0]["validity"] == v


def test_another_tool_or_another_object_makes_the_entry_stale(root):
    final, ts = run()
    ts["tools"]["go-mutants"] = "gm@v2"
    rep = me.report(doc(entry(root, 2, "EQUIVALENT")), final, ts, OWNER)
    assert rep["survivors"][0]["verdict"] == "STALE"
    final, ts = run()
    moved = dict(OWNER, **{mid(2): "go:m/p.Other"})
    rep = me.report(doc(entry(root, 2, "EQUIVALENT")), final, ts, moved)
    assert (
        rep["survivors"][0]["verdict"] == "STALE"
        and "go:m/p.Other" in rep["survivors"][0]["why"]
    )


def test_an_entry_of_a_killed_mutant_is_reported_as_outdated(root):
    final, ts = run()
    rep = me.report(doc(entry(root, 1, "EQUIVALENT", "ACCEPTED")), final, ts, OWNER)
    assert rep["problems"] == [
        {"id": mid(1), "problem": "LISTED_NOT_SURVIVING", "status": "KILLED"}
    ]


def test_a_category_the_measurement_contradicts_is_a_mismatch(root):
    final, ts = run()
    d = doc(entry(root, 2, "NON_TERMINATING"), entry(root, 4, "EQUIVALENT", "ACCEPTED"))
    rep = me.report(d, final, ts, OWNER)
    assert {
        r["id"]: r["verdict"] for r in rep["survivors"] if r["id"] in (mid(2), mid(4))
    } == {
        mid(2): "MISMATCH",
        mid(4): "MISMATCH",
    }


def test_a_foreign_mutant_is_refused(root):
    final, ts = run()
    with pytest.raises(me.ExpectError) as e:
        me.report(doc(entry(root, 5, "EQUIVALENT")), final, ts, OWNER)
    assert e.value.code == "FOREIGN"


def test_a_duplicated_entry_is_refused(root):
    with pytest.raises(me.ExpectError) as e:
        me.validate(doc(entry(root, 2, "EQUIVALENT"), entry(root, 2, "UNSTABLE")), root)
    assert e.value.code == "DUPLICATE"


def test_broken_evidence_is_refused(root):
    for bad, why in (
        ({"path": "missing.json", "sha256": "0" * 64}, "does not exist"),
        ({"path": "ev.json", "sha256": "0" * 64}, "is not the file"),
    ):
        with pytest.raises(me.ExpectError) as e:
            me.validate(doc(entry(root, 2, "EQUIVALENT", evidence=[bad])), root)
        assert e.value.code == "EVIDENCE" and why in str(e.value)
    other = root / "other.json"
    other.write_text("nothing about the mutant")
    ok = {
        "path": "other.json",
        "sha256": hashlib.sha256(other.read_bytes()).hexdigest(),
    }
    with pytest.raises(me.ExpectError) as e:
        me.validate(doc(entry(root, 2, "EQUIVALENT", evidence=[ok])), root)
    assert "does not name the mutant" in str(e.value)


def test_the_schema_refuses_an_unknown_category_and_an_undecided_acceptance(root):
    for e in (
        entry(root, 2, "PROBABLY_FINE"),
        {
            k: v
            for k, v in entry(root, 2, "EQUIVALENT", "ACCEPTED").items()
            if k != "decided_by"
        },
        dict(
            entry(root, 2, "EQUIVALENT"),
            input={"scope": "object", "input_merkle_hash": H, "tree": TREE},
        ),
        entry(
            root, 2, "CONTRACT_EQUIVALENT"
        ),  # an equivalence by contract names the conditions it rests on
        entry(
            root,
            2,
            "EQUIVALENT",
            validity={"environment": "linux/amd64", "conditions": []},
        ),
    ):
        with pytest.raises(me.ExpectError) as x:
            me.validate(doc(e), root)
        assert x.value.code == "SCHEMA"


def test_the_cli_validates_and_refuses(root, capsys):
    p = root / "expect.json"
    p.write_text(json.dumps(doc(entry(root, 2, "EQUIVALENT"))))
    assert me.main(["validate", "--expect", str(p), "--evidence-root", str(root)]) == 0
    p.write_text(
        json.dumps(doc(entry(root, 2, "EQUIVALENT"), entry(root, 2, "EQUIVALENT")))
    )
    assert me.main(["validate", "--expect", str(p), "--evidence-root", str(root)]) == 1
    assert "REFUSED DUPLICATE" in capsys.readouterr().err


def test_a_not_covered_mutant_is_classified_and_kept_out_of_both_efficacies(root):
    final, ts = run()
    final["mutants"].append(
        {"id": mid(5), "status": "NOT COVERED", "path": "p/a.go", "line": 5}
    )
    ts["catalogue_ids"].append(mid(5))
    owner = dict(OWNER, **{mid(5): "go:m/p.X"})
    rep = me.report(doc(entry(root, 5, "EQUIVALENT", "ACCEPTED")), final, ts, owner)
    row = next(r for r in rep["survivors"] if r["id"] == mid(5))
    assert row["status"] == "NOT COVERED" and row["verdict"] == "EQUIVALENT"
    assert rep["raw"]["efficacy"] == rep["evaluated"]["efficacy"] == 33.33
