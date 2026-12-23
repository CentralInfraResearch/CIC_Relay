"""Tests of the P1B inputs: the pinned Forms tools, the toolchain comparison and the declared/observed correspondence."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import extractor_check as xc  # noqa: E402
import forms_tools as ft  # noqa: E402
import object_correspondence as oc  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


# --- forms_tools: the lock ----------------------------------------------------------------------------------------


def _forms_repo(tmp_path: Path) -> tuple[str, dict]:
    repo = tmp_path / "forms"
    (repo / "tools").mkdir(parents=True)
    (repo / "tools" / "a.py").write_text("print(1)\n")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@t",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-q",
            "--no-verify",
            "-m",
            "x",
        ],
        check=True,
    )
    commit = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    doc = {
        "commit": commit,
        "files": {"tools/a.py": hashlib.sha256(b"print(1)\n").hexdigest()},
        "build": {"env": {}, "flags": []},
    }
    return str(repo), doc


def test_the_locked_files_come_from_the_commit_not_the_working_tree(tmp_path):
    repo, doc = _forms_repo(tmp_path)
    (Path(repo) / "tools" / "a.py").write_text(
        "print(2)\n"
    )  # a dirty working tree is not read
    ft.fetch(repo, tmp_path / "out", doc)
    assert (tmp_path / "out" / "tools" / "a.py").read_text() == "print(1)\n"


def test_an_altered_or_missing_locked_file_is_refused(tmp_path):
    repo, doc = _forms_repo(tmp_path)
    ft.fetch(repo, tmp_path / "out", doc)
    (tmp_path / "out" / "tools" / "a.py").write_text("print(3)\n")
    with pytest.raises(ft.ToolsError, match="not the locked bytes"):
        ft.verify(tmp_path / "out", doc)
    (tmp_path / "out" / "tools" / "a.py").unlink()
    with pytest.raises(ft.ToolsError, match="missing"):
        ft.verify(tmp_path / "out", doc)
    with pytest.raises(ft.ToolsError, match="not in"):
        ft.fetch(repo, tmp_path / "o2", dict(doc, files={"tools/none.py": "0" * 64}))


def test_a_build_that_is_not_reproducible_is_refused(tmp_path):
    root = tmp_path / "forms"
    (root / ft.TYPEDDEPS).mkdir(parents=True)
    (root / "x").write_text("x")
    doc = {
        "commit": "c",
        "files": {
            "x": hashlib.sha256(b"x").hexdigest(),
            "tools/proof-plan/merkle.py": "0" * 64,
        },
        "build": {"env": {}, "flags": []},
    }
    doc["files"].pop("tools/proof-plan/merkle.py")
    fake = tmp_path / "go"
    # a "go build" whose output differs on every call (the time in nanoseconds)
    fake.write_text(
        '#!/bin/sh\nif [ "$1" = build ]; then date +%s%N > "$3"; else echo go version fake; fi\n'
    )
    fake.chmod(0o755)
    with pytest.raises(ft.ToolsError, match="not reproducible"):
        ft.build(root, str(fake), {"PATH": "/usr/bin:/bin"}, doc)


def test_the_lock_names_the_forms_commit_and_the_extractor_toolchain():
    doc = ft.lock()
    assert doc["commit"] == "3656153ca44cfeb902a5b3b73a6104e7ba325efe"
    assert set(doc["files"]) >= {
        "tools/proof-plan/merkle.py",
        "tools/proof-plan/extractor/typeddeps/main.go",
    }
    assert doc["extractor_toolchain"]["module"].endswith("go1.27.2.linux-amd64")


# --- extractor_check: the two toolchains select the same ------------------------------------------------------------


def _snap(**pkg):
    base = {
        "dir": "pkg/a",
        "module": "m",
        "version": None,
        **{f: [] for f in xc.FIELDS},
    }
    base.update(pkg)
    return {
        "context": {"GOOS": "linux"},
        "build_tags": "[]",
        "packages": {"m/pkg/a": base},
        "standard": ["fmt"],
    }


def test_equal_selections_compare_equal_and_cache_paths_are_relative():
    roots = {"GOCACHE": "/x/cache", "GOMODCACHE": "/x/mod"}
    assert xc.relative(["/x/cache/8b/abc-d"], roots) == ["$GOCACHE/8b/abc-d"]
    assert xc.relative("/x/mod/github.com/a@v1", roots) == "$GOMODCACHE/github.com/a@v1"
    assert (
        xc.relative("/x/cachey/f", roots) == "/x/cachey/f"
    )  # a prefix is not a parent
    assert xc.compare(_snap(), _snap()) == []


def test_a_different_file_import_context_or_package_is_a_difference():
    assert (
        xc.compare(_snap(GoFiles=["a.go"]), _snap(GoFiles=["a.go", "a_go127.go"]))[0][
            "what"
        ]
        == "GoFiles"
    )
    assert (
        xc.compare(_snap(Imports=["fmt"]), _snap(Imports=["fmt", "os"]))[0]["what"]
        == "Imports"
    )
    b = _snap()
    b["context"] = {"GOOS": "darwin"}
    assert xc.compare(_snap(), b)[0]["what"] == "context"
    b = _snap()
    b["build_tags"] = "[cic_test_seams]"
    assert xc.compare(_snap(), b)[0]["what"] == "build_tags"
    b = _snap()
    b["packages"]["m/pkg/b"] = b["packages"]["m/pkg/a"]
    assert xc.compare(_snap(), b)[0] == {
        "what": "package",
        "package": "m/pkg/b",
        "measure": False,
        "extract": True,
    }


def test_the_standard_closure_is_reported_apart():
    b = _snap()
    b["standard"] = ["fmt", "encoding/json/v2"]
    assert xc.compare(_snap(), b) == []
    assert xc.standard_difference(_snap(), b) == {
        "only_measure": [],
        "only_extract": ["encoding/json/v2"],
    }


def test_a_go_list_stream_is_decoded():
    assert xc.decode_stream('{"a": 1}\n{"b": 2}\n') == [{"a": 1}, {"b": 2}]


# --- object_correspondence: the declared model against the observed one ---------------------------------------------


def _pkg(tmp_path: Path, yaml_text: str | None, go_text: str) -> Path:
    root = tmp_path / "r"
    (root / "p").mkdir(parents=True)
    (root / "go.meta.schema.yaml").write_text(
        (ROOT / "go.meta.schema.yaml").read_text()
    )
    (root / "p" / "a.go").write_text(go_text)
    if yaml_text is not None:
        (root / "p" / "a.yaml").write_text(yaml_text)
    return root


HEAD = "package: p\ndescription: ''\ntags: []\ncategory: []\nused_in: []\nentrypoint: false\nrelated_nodes: []\n"


def _node(nid, kind, line=3, deps=()):
    return {"id": nid, "kind": kind, "file": "p/a.go", "line": line, "deps": list(deps)}


def test_declared_and_observed_objects_are_classified(tmp_path):
    y = HEAD + (
        "objects:\n"
        "- {name: F, kind: func, description: '', calls: [G, approvalid.ValidDigest, Gone]}\n"
        "- {name: Old, kind: func, description: ''}\n"
        "- {name: M, kind: method, receiver: T, description: ''}\n"
        "- {name: T, kind: struct, description: ''}\n"
    )
    root = _pkg(tmp_path, y, "package p\n")
    graph = {
        "nodes": [
            _node(
                "m/p.F",
                "func",
                deps=["m/p.G", "m/pkg/approvalid.ValidDigest", "m/p.T.M"],
            ),
            _node("m/p.T.M", "method"),
            _node("m/p.T", "type"),
            _node("m/p.New", "func"),
        ]
    }
    rep = oc.correspond(root, ["p"], graph, "m")
    st = {(o["receiver"], o["name"]): o for o in rep["objects"]}
    assert (
        st[("", "F")]["status"] == "MATCH" and st[("", "F")]["object_id"] == "go:m/p.F"
    )
    assert st[("", "F")]["declared_edge_not_observed"] == ["Gone"]
    assert st[("", "F")]["observed_edge_not_declared"] == 1  # T.M
    assert (
        st[("T", "M")]["status"] == "MATCH"
        and st[("T", "M")]["object_id"] == "go:m/p.T.M"
    )
    assert st[("", "T")]["status"] == "MATCH" and "object_id" not in st[("", "T")]
    assert st[("", "Old")]["status"] == "DECLARED_NOT_OBSERVED"
    assert st[("", "New")]["status"] == "OBSERVED_NOT_DECLARED"
    assert rep["companion_status"] == {"OK": 1}


def test_a_kind_mismatch_and_a_double_declaration_are_ambiguous(tmp_path):
    y = HEAD + (
        "objects:\n"
        "- {name: F, kind: var, description: ''}\n"
        "- {name: G, kind: func, description: ''}\n"
        "- {name: G, kind: func, description: ''}\n"
    )
    root = _pkg(tmp_path, y, "package p\n")
    graph = {"nodes": [_node("m/p.F", "func"), _node("m/p.G", "func", line=5)]}
    st = {o["name"]: o for o in oc.correspond(root, ["p"], graph, "m")["objects"]}
    assert st["F"]["status"] == "AMBIGUOUS" and "declared kind" in st["F"]["why"]
    assert st["G"]["status"] == "AMBIGUOUS"


def test_a_missing_unparsable_or_invalid_companion_is_reported(tmp_path):
    root = _pkg(tmp_path, None, "package p\n")
    graph = {"nodes": [_node("m/p.F", "func")]}
    rep = oc.correspond(root, ["p"], graph, "m")
    assert rep["companion_status"] == {"MISSING": 1}
    assert rep["objects"][0]["status"] == "OBSERVED_NOT_DECLARED"
    (root / "p" / "a.yaml").write_text("package: [unclosed\n")
    assert oc.correspond(root, ["p"], graph, "m")["companion_status"] == {
        "PARSE_ERROR": 1
    }
    (root / "p" / "a.yaml").write_text(
        HEAD.replace("tags: []", "tags: [not-a-tag]") + "objects: []\n"
    )
    rep = oc.correspond(root, ["p"], graph, "m")
    assert rep["companion_status"] == {"SCHEMA_ERROR": 1}
    assert any("tags" in e for e in rep["companions"]["p/a.yaml"]["errors"])


def test_an_init_and_a_build_constraint_get_their_object_id(tmp_path):
    y = HEAD + "objects:\n- {name: init, kind: func, description: ''}\n"
    root = _pkg(tmp_path, y, "//go:build linux\n\npackage p\n\nfunc init() {}\n")
    graph = {"nodes": [_node("m/p.init@a.go:5", "func", line=5)]}
    o = oc.correspond(root, ["p"], graph, "m")["objects"][0]
    assert (
        o["status"] == "MATCH" and o["object_id"] == "go:m/p.init#a.go#1@build(linux)"
    )


def test_relations_are_named_as_a_companion_names_them():
    assert oc.short("gopkg.in/yaml.v3.Unmarshal", "m/p") == "yaml.Unmarshal"
    assert oc.short("example.com/x/v2.Do", "m/p") == "x.Do"
    assert oc.short("m/p.parse", "m/p") == "parse"
    assert oc.short("m/pkg/approvalid.ValidDigest", "m/p") == "approvalid.ValidDigest"
    assert oc.declared_seen("Validate", {"hostsign.Policy.Validate"})
    assert not oc.declared_seen("Validat", {"hostsign.Policy.Validate"})
    assert not oc.declared_seen("x.Validate", {"hostsign.Policy.Validate"})


def test_the_cli_refuses_a_graph_that_is_not_typeddeps(tmp_path, capsys):
    g = tmp_path / "g.json"
    g.write_text(json.dumps({"schema": "other", "nodes": []}))
    assert (
        oc.main(
            ["--graph", str(g), "--module", "m", "--out", str(tmp_path / "o.json"), "p"]
        )
        == 1
    )
    assert "REFUSED" in capsys.readouterr().err


def _cmc():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "cmc", Path(__file__).resolve().parents[2] / "scripts/companion_merge_check.py"
    )
    assert spec and spec.loader
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_merge_check_refuses_a_changed_manual_field_and_a_name_collision():
    cmc = _cmc()
    old = {
        "tags": ["a"],
        "objects": [{"name": "S", "kind": "struct", "implements": ["io.Reader"]}],
    }
    assert {
        r["code"]
        for r in cmc.compare(old, {"tags": ["b"], "objects": old["objects"]})["refused"]
    } == {"MANUAL_FIELD_CHANGED"}
    new = {
        "tags": ["a"],
        "objects": [{"name": "S", "kind": "struct", "implements": []}],
    }
    assert cmc.compare(old, new)["refused"][0]["field"] == "implements"
    two = {
        "objects": [
            {"name": "Read", "receiver": "a"},
            {"name": "Read", "receiver": "b"},
        ]
    }
    assert [r["code"] for r in cmc.compare(two, two)["refused"]] == ["NAME_COLLISION"]


def test_merge_check_reports_every_dropped_declaration_and_relation():
    cmc = _cmc()
    old = {
        "objects": [
            {"name": "Gone", "kind": "func"},
            {"name": "F", "kind": "func", "description": "x", "calls": ["A", "B"]},
        ]
    }
    new = {
        "objects": [
            {"name": "F", "kind": "func", "description": "y", "calls": ["A"]},
            {"name": "New", "kind": "func"},
        ]
    }
    c = cmc.compare(old, new)
    assert c["refused"] == []
    assert sorted(r["code"] for r in c["reported"]) == [
        "ADDED_OBJECT",
        "DESCRIPTION_REPLACED",
        "RELATION_REMOVED",
        "STALE_DECLARATION",
    ]
    assert [r["removed"] for r in c["reported"] if r["code"] == "RELATION_REMOVED"] == [
        ["B"]
    ]
