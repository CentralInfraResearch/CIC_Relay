"""CIR-01 P1B.3: the runtime observer's strace reading and the object key rules."""

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))


def _load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / (name + ".py"))
    assert spec and spec.loader
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


rt = _load("runtime_trace")
ok = _load("object_keys")


class FakeTrace:
    """trace.parse stand-in: the first quoted path of a call, relative ones against the first directory (as trace.py)."""

    UNRESOLVED = "<unresolved>"

    @staticmethod
    def parse(path, cwd, repo, upstream):
        import os
        import re

        deps = {}
        for line in open(path):
            m = re.search(r'"([^"]*)"', line)
            if not m or "execve" in line or "chdir" in line:
                continue
            full = os.path.normpath(os.path.join(cwd, m.group(1)))
            if full.startswith(repo + "/"):
                deps[full[len(repo) + 1 :]] = "path"
        return deps, 0


def _observe(tmp_path, lines, roots=None):
    f = tmp_path / "t.strace"
    f.write_text("\n".join(lines) + "\n")
    return rt.observe(
        FakeTrace,
        f,
        "/r/pkg/a",
        "/r",
        roots or {"TOOLCHAIN": "/go", "RUN": "/run", "BINARY": "/bin"},
    )


START = '100 execve("/bin/a.test", ["a.test"], 0x0 /* 3 vars */) = 0'


def test_a_child_that_changed_directory_has_its_relative_paths_resolved_there(tmp_path):
    o = _observe(
        tmp_path,
        [
            START,
            # strace -f prints the child before the parent's clone returns
            '101 chdir("../../data") = 0',
            '101 execve("/go/bin/go", ["go"], 0x0) = 0',
            '101 openat(AT_FDCWD, "rel.txt", O_RDONLY|O_CLOEXEC) = 3</r/data/rel.txt>',
            "100 clone(child_stack=NULL, flags=CLONE_VM|CLONE_VFORK|SIGCHLD) = 101",
            '100 openat(AT_FDCWD, "testdata/x", O_RDONLY) = 3</r/pkg/a/testdata/x>',
        ],
    )
    assert o["reasons"] == []
    assert set(o["repo_inputs"]) == {"data/rel.txt", "pkg/a/testdata/x"}


def test_a_shared_working_directory_follows_clone_fs(tmp_path):
    o = _observe(
        tmp_path,
        [
            START,
            "100 clone(child_stack=0x1, flags=CLONE_VM|CLONE_FS|CLONE_THREAD) = 102",
            '102 chdir("/r/sub") = 0',
            '100 openat(AT_FDCWD, "f", O_RDONLY) = 3',
        ],
    )
    assert "sub/f" in o["repo_inputs"]


def test_unknown_directory_kill_unfinished_external_program_network_and_writes_are_reasons(
    tmp_path,
):
    o = _observe(
        tmp_path,
        [
            START,
            "100 fchdir(7) = 0",
            '100 openat(AT_FDCWD, "f", O_RDONLY) = 3',
            '100 execve("/usr/bin/git", ["git"], 0x0) = 0',
            '100 connect(3<TCP:[1]>, {sa_family=AF_INET, sin_port=htons(53), sin_addr=inet_addr("8.8.8.8")}, 16) = 0',
            '100 connect(4<TCP:[2]>, {sa_family=AF_INET, sin_port=htons(80), sin_addr=inet_addr("127.0.0.1")}, 16) = 0',
            '100 openat(AT_FDCWD, "/r/pkg/a/out.txt", O_WRONLY|O_CREAT|O_TRUNC, 0644) = 5',
            '100 openat(AT_FDCWD, "/r/x", O_RDONLY <unfinished ...>',
            "103 +++ killed by SIGKILL +++",
        ],
    )
    text = " | ".join(o["reasons"])
    for want in (
        "directory is not known",
        "outside the toolchain",
        "network outside loopback",
        "write into the repository",
        "unfinished",
        "killed",
    ):
        assert want in text
    assert o["network"] == {"EXTERNAL": 1, "LOOPBACK": 1}


def test_no_execve_means_the_trace_does_not_show_the_test(tmp_path):
    assert any(
        "no execve" in r
        for r in _observe(tmp_path, ['100 openat(AT_FDCWD, "/r/x", O_RDONLY) = 3'])[
            "reasons"
        ]
    )


def test_outside_paths_are_classified_and_the_others_kept_for_their_state(tmp_path):
    o = _observe(
        tmp_path,
        [
            START,
            '100 openat(AT_FDCWD, "/go/src/x.go", O_RDONLY) = 3',
            '100 openat(AT_FDCWD, "/proc/self/maps", O_RDONLY) = 3',
            '100 openat(AT_FDCWD, "/run/tmp/x", O_RDONLY) = 3',
            '100 openat(AT_FDCWD, "/etc/localtime", O_RDONLY) = 3',
            '100 openat(AT_FDCWD, "/etc", O_RDONLY|O_DIRECTORY) = 3',
        ],
    )
    assert o["outside"] == {"EXTERNAL": 2, "RUN": 1, "RUNTIME": 1, "TOOLCHAIN": 1}
    assert o["external"] == {"/etc": "dir", "/etc/localtime": "path"}


def test_states_pin_content_listing_absence_links_and_refuse_what_cannot_be_pinned(
    tmp_path,
):
    repo = tmp_path / "repo"
    (repo / "d").mkdir(parents=True)
    (repo / "d/f").write_text("x")
    (repo / "d/in").symlink_to("f")
    outside = tmp_path / "o.txt"
    outside.write_text("o")
    (repo / "d/out").symlink_to(outside)
    inputs = {
        "d/f": "path",
        "d": "dir",
        "d/in": "path",
        "d/none": "path",
        "d/out": "path",
    }
    digest, states, ext, reasons = rt.runtime_digest(
        repo, inputs, {str(outside): "path", "/dev/zero": "path"}
    )
    assert (
        states["d/f"].startswith("file ")
        and states["d"].startswith("dir ")
        and states["d/none"] == "absent"
    )
    assert states["d/in"].startswith("link f -> file ")
    assert states["d/out"].startswith("link-outside")
    assert ext[str(outside)].startswith("file ") and ext["/dev/zero"] is None
    assert len(reasons) == 2
    before = rt.runtime_digest(repo, inputs, {})[0]
    (repo / "d/f").write_text("y")
    assert rt.runtime_digest(repo, inputs, {})[0] != before


def _graph(tmp_path, nodes, packages=("m/p",)):
    return {
        "packages": list(packages),
        "nodes": [
            dict(
                {
                    "deps": [],
                    "analysis": {"status": "COMPLETE"},
                    "test": False,
                    "kind": "func",
                    "line": 1,
                    "file": "p/x.go",
                },
                **n,
            )
            for n in nodes
        ],
    }


def test_r1_directives_build_constraints_and_groups_extend_the_own_hash(tmp_path):
    (tmp_path / "p").mkdir()
    (tmp_path / "p/x.go").write_text(
        "//go:build linux\n\npackage p\n\n// F is.\n//\n//go:noinline\nfunc F() {}\n"
    )
    g = _graph(
        tmp_path,
        [
            {"id": "m/p.F", "src_sha256": "a", "line": 8},
            {"id": "m/p.C", "src_sha256": "b", "group_sha256": "g", "line": 3},
        ],
    )
    aug, added = ok.augment(g, tmp_path, {}, {})
    assert added["m/p.F"] == {
        "directives": ["//go:noinline"],
        "build": ["//go:build linux"],
        "group": "",
    }
    assert {
        n["id"]: n["src_sha256"] != "a" and n["src_sha256"] != "b" for n in aug["nodes"]
    } == {"m/p.F": True, "m/p.C": True}


def test_r2_r3_r4_synthetic_nodes(tmp_path):
    (tmp_path / "p").mkdir()
    (tmp_path / "p/x.go").write_text("package p\n")
    g = _graph(
        tmp_path,
        [
            {"id": "m/p.V", "kind": "var", "src_sha256": "v"},
            {"id": "m/p.init@x.go:3", "src_sha256": "i"},
            {"id": "m/p.TestA", "src_sha256": "t", "entry": True, "test": True},
            {"id": "m/p_test.TestB", "src_sha256": "t2", "entry": True, "test": True},
            {"id": "m/q.W", "kind": "var", "src_sha256": "w"},
        ],
        packages=("m/p", "m/p_test", "m/q"),
    )
    aug, _ = ok.augment(
        g,
        tmp_path,
        {"m/p": ["m/p", "m/q"]},
        {"m/p": {"status": "OBSERVED", "digest": "d"}},
    )
    n = {x["id"]: x for x in aug["nodes"]}
    assert n["m/p.V"]["deps"] == ["m/p.init@x.go:3"]
    assert n["m/p#binary-init"]["deps"] == ["m/p.V", "m/p.init@x.go:3", "m/q.W"]
    assert set(n["m/p#tests"]["deps"]) == {
        "m/p.TestA",
        "m/p_test.TestB",
        "m/p#binary-init",
        "m/p#runtime",
        "m/p.init@x.go:3",
    }
    assert n["m/p#runtime"]["src_sha256"] == "d" and "opaque" not in n["m/p#runtime"]
    aug2, _ = ok.augment(
        g,
        tmp_path,
        {"m/p": ["m/p"]},
        {"m/p": {"status": "UNVERIFIABLE", "digest": None}},
    )
    bad = ok.unverifiable(aug2)
    assert "m/p#tests" in bad and "m/p.TestA" not in bad


def test_opaque_and_incomplete_propagate_to_every_node_reaching_them(tmp_path):
    g = _graph(
        tmp_path,
        [
            {"id": "a", "src_sha256": "1", "deps": ["b"]},
            {"id": "b", "src_sha256": "2", "deps": ["c"]},
            {"id": "c", "src_sha256": "3", "opaque": ["reflect"]},
            {"id": "d", "src_sha256": "4", "analysis": {"status": "INCOMPLETE"}},
            {"id": "e", "src_sha256": "5"},
        ],
    )
    bad = ok.unverifiable(g)
    assert set(bad) == {"a", "b", "c", "d"}


def test_kn8_a_document_for_another_tree_is_refused():
    doc = {"schema": ok.SCHEMA, "provenance": {"tree": "abc"}}
    assert ok.for_tree(doc, "abc") is doc
    with pytest.raises(ok.KeysError):
        ok.for_tree(doc, "def")
    with pytest.raises(ok.KeysError):
        ok.for_tree({"schema": "other"}, "abc")


def test_kn6_a_missing_environment_component_makes_the_env_unverifiable(tmp_path):
    env = tmp_path / "env.sh"
    env.write_text("export X=1\n")
    e = ok.env_key(tmp_path, str(env), {"typeddeps": "x", "strace": None})
    assert e["status"] == "UNVERIFIABLE" and e["key"] is None
    assert "files.go.sum" in e["missing"] and "tools.strace" in e["missing"]


def test_directives_of_a_line_past_the_file_are_none():
    assert ok.directives([], 8) == [] and ok.directives(["//go:noinline"], 9) == [
        "//go:noinline"
    ]
