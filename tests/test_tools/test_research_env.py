"""CIR-01: the research environment bootstrap and the Python companion generator."""

import importlib.util
import json
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))


def _load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


re_ = _load("research_env")
pc = _load("py_companion")


def _doc(tmp_path):
    doc = json.loads((SCRIPTS / "research_env.lock.json").read_text())
    doc["work"], doc["cache"] = str(tmp_path / "w"), str(tmp_path / "c")
    return doc


def test_lock_pins_every_tool_and_both_toolchains():
    doc = re_.lock()
    assert all(len(t["sha256"] or "") == 64 for t in doc["tools"].values())
    assert {doc["go"][k]["version"] for k in ("measurement", "extractor")} == {
        "go1.26.12",
        "go1.27.2",
    }
    assert doc["measurement_env"]["GOPROXY"] == "off"


def test_toolchain_environments_are_apart(tmp_path):
    doc = _doc(tmp_path)
    m, x = re_.go_env(doc, "measurement"), re_.go_env(doc, "extractor")
    assert (
        m["GOROOT"] != x["GOROOT"]
        and m["GOMODCACHE"] != x["GOMODCACHE"]
        and m["GOCACHE"] != x["GOCACHE"]
    )
    assert m["GOPROXY"] == x["GOPROXY"] == "off" and x["CGO_ENABLED"] == "0"
    assert "export GOROOT=" in re_.env_file(m)


def test_verify_refuses_an_empty_environment(tmp_path):
    bad = re_.verify(_doc(tmp_path))
    assert any("go measurement" in b for b in bad) and any(
        "typeddeps: missing" in b for b in bad
    )
    assert any(b.startswith("python:") for b in bad) and any(
        "menv.sh" in b for b in bad
    )


def test_verify_refuses_an_altered_tool(tmp_path):
    doc = _doc(tmp_path)
    p = re_.paths(doc)
    p["bin"].mkdir(parents=True)
    (p["bin"] / "objinventory").write_bytes(b"not the locked binary")
    assert "objinventory: not the locked sha256" in re_.verify(doc)


def test_pinned_requirements(tmp_path):
    f = tmp_path / "r.txt"
    f.write_text(
        "PyYAML==6.0.2 \\\n    --hash=sha256:00\nfoo_bar==1.0 ; python_version>'3'\n# x==1\n"
    )
    assert re_.pinned_requirements(f) == {"pyyaml": "6.0.2", "foo-bar": "1.0"}


def test_companion_of_a_source():
    src = '"""Mod doc.\n\nmore."""\nX = 1\n_Y = 2\nlow = 3\n\n\n@dec\ndef f(a):\n    """F doc."""\n    return a.b.c(1)\n\n\nclass K:\n    """K."""\n\n    def m(self):\n        self.g()\n'
    d = pc.companion(src, "m", "executor", True)
    assert d["description"] == "Mod doc." and [o["name"] for o in d["objects"]] == [
        "X",
        "_Y",
        "f",
        "K",
    ]
    f, k = d["objects"][2], d["objects"][3]
    assert (
        f["decorators"] == ["dec"]
        and f["calls"] == ["a.b.c"]
        and f["description"] == "F doc."
    )
    assert k["calls"] == ["self.g"] and k["methods"] == [
        {"name": "m", "description": ""}
    ]
    assert pc.dump(d).startswith("---\nmodule: m\n")


def test_companion_generator_reproduces_its_own_companion():
    src = (SCRIPTS / "py_companion.py").read_text()
    assert (
        pc.dump(pc.companion(src, "py_companion", "executor", True))
        == (SCRIPTS / "py_companion.yaml").read_text()
    )
