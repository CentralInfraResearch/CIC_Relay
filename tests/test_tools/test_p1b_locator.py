"""CIR-01 P1B.4: the object-bound mutant locator."""

import copy
import hashlib
import importlib.util
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
spec = importlib.util.spec_from_file_location(
    "mutant_locator", SCRIPTS / "mutant_locator.py"
)
assert spec and spec.loader
ml = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ml)

SRC = b"package p\n\nvar x = 1 + 2\n\nfunc F() int {\n\treturn 1 + 2\n}\n\nfunc G() int { return 3 }\n"


def _mutant(mid, start, end, rule="arith", orig="1 + 2", repl="1 - 2"):
    return {
        "id": mid * 64,
        "path": "p/x.go",
        "rule": rule,
        "rule_version": 1,
        "start_byte": start,
        "end_byte": end,
        "original": orig,
        "replacement": repl,
    }


def _setup(tmp_path, src=SRC):
    (tmp_path / "p").mkdir(exist_ok=True)
    (tmp_path / "p/x.go").write_bytes(src)
    f_start = src.index(b"func F")
    g_start = src.index(b"func G")
    inv = {
        "files": [
            {
                "file": "p/x.go",
                "package": "p",
                "funcs": [
                    {
                        "name": "F",
                        "kind": "func",
                        "start": {"line": 5, "col": 1},
                        "end": {"line": 7, "col": 2},
                    },
                    {
                        "name": "G",
                        "kind": "func",
                        "start": {"line": 9, "col": 1},
                        "end": {"line": 9, "col": 26},
                    },
                ],
            }
        ]
    }
    return inv, f_start, g_start


def _cat(mutants):
    return {
        "document_type": "go-mutants/catalog",
        "tool_version": "t",
        "mutants": mutants,
    }


def test_every_mutant_is_accounted_for_and_the_locator_is_relative_to_the_object(
    tmp_path,
):
    inv, f, g = _setup(tmp_path)
    i = SRC.index(b"1 + 2\n}")
    cat = _cat(
        [
            _mutant("a", i, i + 5),
            _mutant("b", SRC.index(b"1 + 2"), SRC.index(b"1 + 2") + 5),
            _mutant("c", f + 10, g + 3),
            _mutant("d", g + 22, g + 23, orig="3", repl="0"),
        ]
    )
    t = ml.table(tmp_path, cat, inv, "m")
    m = t["mutants"]
    assert (
        m["a" * 64]["locator"]["rel_start"] == i - f
        and m["a" * 64]["locator"]["object_id"] == "go:m/p.F"
    )
    assert m["b" * 64]["reason"] == "OUTSIDE_OBJECTS"
    assert m["c" * 64]["reason"] == "SPAN_CUTS_OBJECT"
    assert m["d" * 64]["locator"]["object_id"] == "go:m/p.G"
    assert t["accounting"] == {
        "catalogue": 4,
        "attributed": 2,
        "complete": True,
        "unattributed": {"OUTSIDE_OBJECTS": 1, "SPAN_CUTS_OBJECT": 1},
    }
    assert (
        m["a" * 64]["locator"]["object_src_sha256"]
        == hashlib.sha256(SRC[f : SRC.index(b"}\n", f) + 1]).hexdigest()
    )


def test_a_span_that_is_not_the_typeddeps_declaration_is_unverifiable(tmp_path):
    inv, f, _ = _setup(tmp_path)
    i = SRC.index(b"1 + 2\n}")
    t = ml.table(
        tmp_path,
        _cat([_mutant("a", i, i + 5)]),
        inv,
        "m",
        {("p/x.go", 5): "not-the-hash", ("p/x.go", 9): "x"},
    )
    assert t["mutants"]["a" * 64]["reason"] == "OBJECT_SPAN_MISMATCH"
    assert t["object_span_check"] == {"MISMATCH": 2}


def test_identical_mutants_get_ordinals_and_a_shift_outside_the_object_keeps_the_locator(
    tmp_path,
):
    inv, f, _ = _setup(tmp_path)
    i = SRC.index(b"1 + 2\n}")
    old = ml.table(
        tmp_path, _cat([_mutant("a", i, i + 5), _mutant("b", i, i + 5)]), inv, "m"
    )
    assert sorted(r["locator"]["ordinal"] for r in old["mutants"].values()) == [1, 2]
    shifted = b"// a comment that moves everything\n" + SRC
    inv2 = copy.deepcopy(inv)
    for fn in inv2["files"][0]["funcs"]:
        fn["start"]["line"] += 1
        fn["end"]["line"] += 1
    (tmp_path / "p/x.go").write_bytes(shifted)
    j = shifted.index(b"1 + 2\n}")
    new = ml.table(
        tmp_path, _cat([_mutant("x", j, j + 5), _mutant("y", j, j + 5)]), inv2, "m"
    )
    rows = ml.locate(
        [old["mutants"]["a" * 64]["locator"], old["mutants"]["b" * 64]["locator"]], new
    )
    assert [r["status"] for r in rows] == ["FOUND", "FOUND"]
    assert {r["mutant_id"] for r in rows} == {"x" * 64, "y" * 64}


def test_locate_refuses_a_changed_or_gone_object_and_reports_missing_and_ambiguous(
    tmp_path,
):
    inv, f, g = _setup(tmp_path)
    i = SRC.index(b"1 + 2\n}")
    old = ml.table(
        tmp_path,
        _cat(
            [_mutant("a", i, i + 5), _mutant("d", g + 22, g + 23, orig="3", repl="0")]
        ),
        inv,
        "m",
    )
    la, ld = old["mutants"]["a" * 64]["locator"], old["mutants"]["d" * 64]["locator"]
    assert ml.locate([la], old)[0]["status"] == "FOUND"
    assert (
        ml.locate([dict(la, object_id="go:m/p.H")], old)[0]["status"] == "OBJECT_GONE"
    )
    assert (
        ml.locate([dict(la, object_src_sha256="changed")], old)[0]["status"]
        == "OBJECT_CHANGED"
    )
    assert (
        ml.locate([dict(la, rel_start=la["rel_start"] + 1)], old)[0]["status"]
        == "MUTANT_NOT_FOUND"
    )
    # KN7: a table where one locator names two mutants (not produced by table(), which refuses it)
    dup = copy.deepcopy(old)
    dup["mutants"]["z" * 64] = copy.deepcopy(dup["mutants"]["a" * 64])
    r = ml.locate([la], dup)[0]
    assert r["status"] == "MUTANT_AMBIGUOUS" and r["candidates"] == ["a" * 64, "z" * 64]
    assert ml.locate([ld], old)[0]["status"] == "FOUND"


def test_a_non_bijective_table_and_a_foreign_document_are_refused(
    tmp_path, monkeypatch
):
    inv, _, _ = _setup(tmp_path)
    with pytest.raises(ml.LocatorError):
        ml.table(tmp_path, {"document_type": "other", "mutants": []}, inv, "m")
    monkeypatch.setattr(ml, "locator_key", lambda loc, with_ordinal=True: "same")
    i = SRC.index(b"1 + 2\n}")
    with pytest.raises(ml.LocatorError):
        ml.table(
            tmp_path,
            _cat([_mutant("a", i, i + 5), _mutant("b", i + 1, i + 5)]),
            inv,
            "m",
        )


def test_offsets_are_checked():
    assert ml.offset(b"ab\ncd", 2, 2) == 4
    with pytest.raises(ml.LocatorError):
        ml.offset(b"ab", 3, 1)
    with pytest.raises(ml.LocatorError):
        ml.offset(b"ab", 0, 1)
