"""CIR-01 P1B.5: mutation-expect/2, the selective evaluation and the audited carry step (synthetic documents)."""

import copy
import hashlib
import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location(
    "mutation_expect", SCRIPTS / "mutation_expect.py"
)
assert spec and spec.loader
me = importlib.util.module_from_spec(spec)
spec.loader.exec_module(me)

M = "centralrelay"
TREE = "a" * 40
H = lambda c: c * 64  # noqa: E731


def _graph():
    return {
        "nodes": [
            {
                "id": f"{M}/p.f",
                "file": "p/x.go",
                "line": 3,
                "end_line": 9,
                "src_sha256": H("1"),
                "deps": [f"{M}/p.g"],
            },
            {
                "id": f"{M}/p.g",
                "file": "p/x.go",
                "line": 11,
                "end_line": 14,
                "src_sha256": H("2"),
                "deps": [],
            },
            {
                "id": f"{M}/p.c",
                "file": "p/y.go",
                "line": 1,
                "end_line": 5,
                "src_sha256": H("3"),
                "deps": [f"{M}/p.f"],
            },
            {
                "id": f"{M}/p.T",
                "file": "p/x_test.go",
                "line": 1,
                "end_line": 4,
                "src_sha256": H("4"),
                "deps": [f"{M}/p.c"],
                "test": True,
            },
        ]
    }


def _keys(tree=TREE):
    def obj(n, f, own, inn):
        return {
            "node": n,
            "file": f,
            "own": own,
            "in": inn,
            "status": "COMPLETE",
            "reasons": [],
            "test": False,
        }

    return {
        "schema": "object-keys/1",
        "provenance": {"tree": tree, "mode": "MEASURED"},
        "env": {
            "status": "COMPLETE",
            "key": H("e"),
            "components": {"tools": {"x": 1}, "go_env": {"GOOS": "linux"}},
        },
        "objects": {
            f"go:{M}/p.f": obj(f"{M}/p.f", "p/x.go", H("1"), H("5")),
            f"go:{M}/p.g": obj(f"{M}/p.g", "p/x.go", H("2"), H("6")),
            f"go:{M}/p.c": obj(f"{M}/p.c", "p/y.go", H("3"), H("7")),
        },
        "packages": {
            f"{M}/p": {"status": "COMPLETE", "test_set": H("8"), "runtime": H("9")}
        },
        "test_binaries": {f"{M}/p": [f"{M}/p"]},
    }


LOC = {
    "object_id": f"go:{M}/p.f",
    "object_src_sha256": H("1"),
    "rule": "r",
    "rule_version": 1,
    "rel_start": 1,
    "rel_end": 2,
    "original": H("a"),
    "replacement": H("b"),
    "ordinal": 1,
}


def _table(mid="1" * 64, loc=LOC):
    return {
        "mutants": {
            mid: {
                "status": "ATTRIBUTED",
                "locator": dict(loc),
                "path": "p/x.go",
                "rule": "r",
            }
        }
    }


@pytest.fixture
def ev(tmp_path):
    f = tmp_path / "ev.txt"
    f.write_text("111111111111\n")
    return tmp_path, {
        "path": "ev.txt",
        "sha256": hashlib.sha256(f.read_bytes()).hexdigest(),
    }


def _entry(evd, reason="r", **kw):
    e = {
        "mutant_id": "1" * 64,
        "object_id": f"go:{M}/p.f",
        "rule": "r",
        "input": {
            "scope": "run",
            "input_merkle_hash": "sha256:" + "0" * 64,
            "tree": TREE,
        },
        "tool": {"go-mutants": "x", "objmutexec_go_sum": "0" * 64},
        "category": "EQUIVALENT",
        "review": "PROPOSED",
        "reason": reason,
        "evidence": [evd],
    }
    e.update(kw)
    return e


def _sel(e, keys, root, graph=None, table=None, old_keys=None):
    b = me.bind(e, old_keys or _keys(), _graph(), _table())
    doc = {"schema": "mutation-expect/1", "entries": [e]}
    return me.select(
        doc,
        {"inputs": {e["mutant_id"]: b}},
        keys,
        graph or _graph(),
        table or _table(),
        root,
        keys["provenance"]["tree"],
    )["rows"][0]


def test_unchanged_is_carried(ev):
    root, evd = ev
    r = _sel(_entry(evd), _keys(), root)
    assert r["verdict"] == "CARRIED" and r["new_mutant_id"] == "1" * 64


def test_first_violated_condition_is_the_code_and_all_are_listed(ev):
    root, evd = ev
    k = _keys()
    k["env"] = dict(
        k["env"],
        key=H("f"),
        components={"tools": {"x": 2}, "go_env": {"GOOS": "linux"}},
    )
    k["objects"][f"go:{M}/p.f"]["own"] = H("0")
    r = _sel(_entry(evd), k, root)
    assert r["verdict"] == "TOOL_CHANGED"
    assert [v["code"] for v in r["violations"]][:2] == ["TOOL_CHANGED", "CODE_CHANGED"]


def test_env_change_outside_tools(ev):
    root, evd = ev
    k = _keys()
    k["env"] = dict(
        k["env"],
        key=H("f"),
        components={"tools": {"x": 1}, "go_env": {"GOOS": "plan9"}},
    )
    assert _sel(_entry(evd), k, root)["verdict"] == "ENV_CHANGED"


@pytest.mark.parametrize(
    "field,code", [("own", "CODE_CHANGED"), ("in", "DEPENDENCY_CHANGED")]
)
def test_object_keys(ev, field, code):
    root, evd = ev
    k = _keys()
    k["objects"][f"go:{M}/p.f"][field] = H("0")
    assert _sel(_entry(evd), k, root)["verdict"] == code


def test_gone_and_unverifiable(ev):
    root, evd = ev
    k = _keys()
    del k["objects"][f"go:{M}/p.f"]
    assert _sel(_entry(evd), k, root)["verdict"] == "OBJECT_GONE"
    k = _keys()
    k["objects"][f"go:{M}/p.f"].update(
        status="UNVERIFIABLE", reasons=["x: opaque: go:embed in the file"]
    )
    assert _sel(_entry(evd), k, root)["verdict"] == "UNVERIFIABLE_CLOSURE"


def test_tests_runtime_and_reaching_packages(ev):
    root, evd = ev
    k = _keys()
    k["packages"][f"{M}/p"]["test_set"] = H("0")
    assert _sel(_entry(evd), k, root)["verdict"] == "TEST_SET_CHANGED"
    k = _keys()
    k["packages"][f"{M}/p"]["runtime"] = H("0")
    assert _sel(_entry(evd), k, root)["verdict"] == "RUNTIME_INPUT_CHANGED"
    k = _keys()  # A1: another package's tests now hold p
    k["test_binaries"][f"{M}/q"] = [f"{M}/p"]
    k["packages"][f"{M}/q"] = {
        "status": "COMPLETE",
        "test_set": H("c"),
        "runtime": H("d"),
    }
    assert _sel(_entry(evd), k, root)["verdict"] == "TEST_SET_CHANGED"
    k["packages"][f"{M}/q"]["status"] = "UNVERIFIABLE"
    r = _sel(_entry(evd), k, root)
    assert "TEST_SET_UNKEYED" in [v["code"] for v in r["violations"]]


def test_a_new_caller_invalidates(ev):
    root, evd = ev
    g = _graph()
    g["nodes"].append(
        {
            "id": f"{M}/p.new",
            "file": "p/z.go",
            "line": 1,
            "end_line": 2,
            "src_sha256": H("d"),
            "deps": [f"{M}/p.f"],
        }
    )
    assert _sel(_entry(evd), _keys(), root, graph=g)["verdict"] == "CALLERS_CHANGED"
    g = (
        _graph()
    )  # a new test reaching f is not a caller here (its effect is the test condition)
    g["nodes"].append(
        {
            "id": f"{M}/p.T2",
            "file": "p/z_test.go",
            "line": 1,
            "end_line": 2,
            "src_sha256": H("d"),
            "deps": [f"{M}/p.f"],
            "test": True,
        }
    )
    assert _sel(_entry(evd), _keys(), root, graph=g)["verdict"] == "CARRIED"


def test_locator(ev):
    root, evd = ev
    t = _table()
    t["mutants"]["2" * 64] = copy.deepcopy(t["mutants"]["1" * 64])
    assert _sel(_entry(evd), _keys(), root, table=t)["verdict"] == "MUTANT_AMBIGUOUS"
    t = _table(loc=dict(LOC, rel_start=7))
    assert _sel(_entry(evd), _keys(), root, table=t)["verdict"] == "MUTANT_NOT_FOUND"


def test_conditions_and_citations(ev):
    root, evd = ev
    e = _entry(evd, validity={"environment": "x", "conditions": ["untyped"]})
    assert _sel(e, _keys(), root)["verdict"] == "CONDITION_UNTYPED"
    e = _entry(evd, reason="see y.go:2")  # cites p.c
    assert _sel(e, _keys(), root)["verdict"] == "CARRIED"
    k = _keys()
    k["objects"][f"go:{M}/p.c"]["in"] = H("0")
    r = _sel(e, k, root)
    assert r["verdict"] == "CONDITION_CHANGED"
    e = _entry(evd, reason="see x.go:10")  # between f and g: in no object
    assert _sel(e, _keys(), root)["verdict"] == "CITATION_UNRESOLVED"


def test_evidence(ev):
    root, evd = ev
    (root / "ev.txt").write_text("changed 111111111111\n")
    assert _sel(_entry(evd), _keys(), root)["verdict"] == "EVIDENCE"


def test_keys_of_another_tree_are_refused(ev):
    root, evd = ev
    with pytest.raises(me.ExpectError) as e:
        me.bind(_entry(evd), _keys("b" * 40), _graph(), _table())
    assert e.value.code == "KEYS"


def test_unbound_entry_is_reported_not_skipped(ev):
    root, evd = ev
    doc = {"schema": "mutation-expect/1", "entries": [_entry(evd)]}
    s = me.select(doc, {"inputs": {}}, _keys(), _graph(), _table(), root, TREE)
    assert s["entries"] == 1 and s["rows"][0]["verdict"] == "UNVERIFIABLE_OBJECT"


def test_carry_writes_a_new_document_and_keeps_the_review(ev):
    root, evd = ev
    e = _entry(evd)
    b = {"inputs": {e["mutant_id"]: me.bind(e, _keys(), _graph(), _table())}}
    doc = {"schema": "mutation-expect/1", "entries": [e]}
    s = me.select(doc, b, _keys(), _graph(), _table(), root, TREE)
    new_doc, audit = me.carry(doc, s, b, b, "tester", H("0"))
    me.validate(new_doc, root)
    n = new_doc["entries"][0]
    assert new_doc["schema"] == "mutation-expect/2" and n["input"]["scope"] == "object"
    assert (
        n["carried_from"]["mutant_id"] == e["mutant_id"] and n["review"] == "PROPOSED"
    )
    assert audit["carried"] and doc["entries"][0]["input"]["scope"] == "run"
    with pytest.raises(me.ExpectError):
        me.carry(doc, s, {"inputs": {}}, b, "tester", H("0"))


def test_run_level_report_reuses_no_object_scope_entry(ev):
    root, evd = ev
    e = _entry(evd)
    b = {"inputs": {e["mutant_id"]: me.bind(e, _keys(), _graph(), _table())}}
    doc = {"schema": "mutation-expect/1", "entries": [e]}
    new_doc, _ = me.carry(
        doc,
        me.select(doc, b, _keys(), _graph(), _table(), root, TREE),
        b,
        b,
        "t",
        H("0"),
    )
    final = {"mutants": [{"id": e["mutant_id"], "status": "LIVED", "path": "p/x.go"}]}
    ts = {
        "catalogue_ids": [e["mutant_id"]],
        "tree": TREE,
        "tools": e["tool"],
        "tasks": [{"input_merkle_hash": "sha256:" + "0" * 64}],
    }
    rep = me.report(new_doc, final, ts, {e["mutant_id"]: e["object_id"]})
    assert (
        rep["survivors"][0]["verdict"] == "STALE"
        and rep["evaluated"]["excluded_lived"] == 0
    )


def test_v1_document_refuses_object_scope(ev):
    root, evd = ev
    e = _entry(evd)
    e["input"] = me.bind(e, _keys(), _graph(), _table())
    with pytest.raises(me.ExpectError):
        me.validate({"schema": "mutation-expect/1", "entries": [e]}, root)
    me.validate({"schema": "mutation-expect/2", "entries": [e]}, root)


def test_cli_bind_select_carry(ev, tmp_path):
    import json

    root, evd = ev
    e = _entry(evd)
    files = {
        "expect.json": {"schema": "mutation-expect/1", "entries": [e]},
        "keys.json": _keys(),
        "graph.json": _graph(),
        "table.json": _table(),
    }
    for n, d in files.items():
        (tmp_path / n).write_text(json.dumps(d))
    common = ["--expect", str(tmp_path / "expect.json"), "--evidence-root", str(root)]
    src = [
        "--keys",
        str(tmp_path / "keys.json"),
        "--graph",
        str(tmp_path / "graph.json"),
        "--table",
        str(tmp_path / "table.json"),
        "--tree",
        TREE,
    ]
    assert me.main(["bind", *common, *src, "--out", str(tmp_path / "bound.json")]) == 0
    assert (
        me.main(
            [
                "select",
                *common,
                *src,
                "--bound",
                str(tmp_path / "bound.json"),
                "--out",
                str(tmp_path / "sel.json"),
            ]
        )
        == 0
    )
    carry = [
        "carry",
        *common,
        "--select",
        str(tmp_path / "sel.json"),
        "--bound",
        str(tmp_path / "bound.json"),
        "--new-bound",
        str(tmp_path / "bound.json"),
        "--by",
        "t",
        "--audit",
        str(tmp_path / "audit.json"),
    ]
    assert (
        me.main([*carry, "--out", str(tmp_path / "expect.json")]) == 1
    )  # never the list it reads
    assert me.main([*carry, "--out", str(tmp_path / "new.json")]) == 0
    new = json.loads((tmp_path / "new.json").read_text())
    assert (
        new["schema"] == "mutation-expect/2"
        and new["entries"][0]["carried_from"]["by"] == "t"
    )
