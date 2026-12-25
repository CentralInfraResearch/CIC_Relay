"""CIR-01 D18b (experimental): the go list children of the hostsign tests as typed state."""

import importlib.util
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location(
    "golist_state", SCRIPTS / "golist_state.py"
)
assert spec and spec.loader
gs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gs)

ARGV = gs._BASE + ["./pkg/hostsign"]


def _q(xs):
    return ", ".join('"%s"' % x for x in xs)


def _trace(tmp_path, writes, extra_env=()):
    root = tmp_path / "r"
    pkg = root / "pkg/hostsign"
    pkg.mkdir(parents=True)
    env = ["HOME=/h", "PWD=%s" % root, *extra_env]
    lines = [
        '10 execve("/b/h.test", ["h.test"], ["HOME=/h"]) = 0',
        "10 clone3({flags=CLONE_VM|CLONE_VFORK, exit_signal=SIGCHLD} <unfinished ...>",
        '11 chdir("%s") = 0' % root,
        '11 execve("/go/bin/go", [%s], [%s])   = 0' % (_q(ARGV), _q(env)),
        "10 <... clone3 resumed>, 88) = 11",
        *writes,
    ]
    p = tmp_path / "t.strace"
    p.write_text("\n".join(lines) + "\n")
    return p, root, pkg


def test_identify_exact_argv_and_cwd_only():
    assert gs.identify(ARGV, ".") == "hostsign.arch.hostsign"
    assert (
        gs.identify(gs._BASE[:3] + ["-e"] + gs._BASE[3:] + ["./pkg/hostsign"], ".")
        is None
    )
    assert gs.identify(ARGV, "pkg") is None
    assert gs.identify(["go", "list", "./pkg/hostsign"], ".") is None


def test_env_key_ignores_only_run_dirs_and_pwd():
    a = {"HOME": "/h", "TMPDIR": "/x", "PWD": "/r"}
    assert gs.env_key(a) == gs.env_key({"HOME": "/h", "TMPDIR": "/y"})
    assert gs.env_key(a) != gs.env_key({"HOME": "/h", "CIR01": "1"})


def test_joined_merges_unfinished_calls():
    out = gs.joined(
        [
            '5 write(1<pipe:[1]>, "ab", 2 <unfinished ...>',
            "6 x",
            "5 <... write resumed>) = 2",
        ]
    )
    assert out == ["6 x", '5 write(1<pipe:[1]>, "ab", 2) = 2']


def test_children_collects_combined_output_in_kernel_order(tmp_path):
    w = [
        '11 write(1<pipe:[7]>, "a\\n", 2) = 2',
        '11 write(2<pipe:[7]>, "e\\n", 2) = 2',
        '11 write(1<pipe:[7]>, "b\\x0a", 2) = 2',
        '10 write(1<pipe:[9]>, "PASS\\n", 5) = 5',
    ]
    tr, root, pkg = _trace(tmp_path, w)
    found, pids = gs.children(tr, root, pkg)
    assert len(found) == 1 and pids == {"11"}
    f = found[0]
    assert f["argv"] == ARGV and f["cwd"] == "." and f["observed"] == b"a\ne\nb\n"
    assert not f.get("second_descriptor")


def test_children_flags_split_descriptors(tmp_path):
    tr, root, pkg = _trace(
        tmp_path,
        ['11 write(1<pipe:[7]>, "a", 1) = 1', '11 write(2<pipe:[8]>, "e", 1) = 1'],
    )
    assert gs.children(tr, root, pkg)[0][0]["second_descriptor"]


def test_children_counts_only_written_bytes(tmp_path):
    tr, root, pkg = _trace(tmp_path, ['11 write(1<pipe:[7]>, "abcd", 4) = 2'])
    assert gs.children(tr, root, pkg)[0][0]["observed"] == b"ab"


def test_replay_is_combined_output_not_concatenation(tmp_path):
    code, out = gs.replay(
        tmp_path,
        ["sh", "-c", "echo a; echo e >&2; echo b"],
        ".",
        {"PATH": "/usr/bin:/bin"},
    )
    assert code == 0 and out == b"a\ne\nb\n"


def test_module_of():
    ok = importlib.util.spec_from_file_location(
        "object_keys", SCRIPTS / "object_keys.py"
    )
    assert ok and ok.loader
    m = importlib.util.module_from_spec(ok)
    ok.loader.exec_module(m)
    assert (
        m.module_of("pkg/hostsign", {"centralrelay/pkg/hostsign": []})
        == "centralrelay/pkg/hostsign"
    )
    assert m.module_of("pkg/x", {"centralrelay/pkg/hostsign": []}) is None
