#!/usr/bin/env python3
"""CIR-01 (research fork): the companion YAML of a Python file of this fork, generated from its source.

    python scripts/py_companion.py FILE MODULE TAG ENTRYPOINT      (TAG: executor | test; ENTRYPOINT: true | false)

The module description is the first paragraph of the module docstring; every module-level assignment to an upper-case name is a const, every
function and class an object with its decorators, the first paragraph of its docstring and its attribute calls
(unique, in ast.walk order); a class also lists its methods. It writes FILE with .yaml next to it. `--check` writes
nothing and exits 1 when the existing companion differs from the generated one.
"""

from __future__ import annotations

import argparse
import ast
import sys
from pathlib import Path

import yaml


def _first(doc: str | None) -> str:
    """The first paragraph of a docstring, on one line."""
    return " ".join((doc or "").strip().split("\n\n")[0].split())


def _name(n: ast.AST) -> str | None:
    """The dotted name of an attribute chain, None if it does not end in a plain name."""
    parts = []
    while isinstance(n, ast.Attribute):
        parts.append(n.attr)
        n = n.value
    if isinstance(n, ast.Name) and parts:
        return ".".join([n.id, *reversed(parts)])
    return None


def _calls(node: ast.AST) -> list[str]:
    """The attribute calls in a node, in ast.walk order, each once."""
    out: list[str] = []
    for n in ast.walk(node):
        if isinstance(n, ast.Call):
            c = _name(n.func)
            if c and c not in out:
                out.append(c)
    return out


def _decorators(
    node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef,
) -> list[str]:
    """The decorators of a definition, as source."""
    return [ast.unparse(d) for d in node.decorator_list]


def companion(src: str, module: str, tag: str, entrypoint: bool) -> dict:
    """The companion document of a Python source."""
    tree = ast.parse(src)
    objects: list[dict] = []
    for st in tree.body:
        if isinstance(st, (ast.Assign, ast.AnnAssign)):
            targets = st.targets if isinstance(st, ast.Assign) else [st.target]
            for t in targets:
                if isinstance(t, ast.Name) and t.id.lstrip("_").isupper():
                    objects.append(
                        {
                            "name": t.id,
                            "kind": "const",
                            "description": "",
                            "references": [],
                        }
                    )
        elif isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef)):
            objects.append(
                {
                    "name": st.name,
                    "kind": "function",
                    "decorators": _decorators(st),
                    "description": _first(ast.get_docstring(st)),
                    "references": [],
                    "calls": _calls(st),
                }
            )
        elif isinstance(st, ast.ClassDef):
            methods = [
                {"name": m.name, "description": _first(ast.get_docstring(m))}
                for m in st.body
                if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
            ]
            objects.append(
                {
                    "name": st.name,
                    "kind": "class",
                    "decorators": _decorators(st),
                    "description": _first(ast.get_docstring(st)),
                    "references": [],
                    "calls": _calls(st),
                    "methods": methods,
                }
            )
    return {
        "module": module,
        "description": _first(ast.get_docstring(tree)),
        "tags": [tag],
        "category": [],
        "used_in": [],
        "entrypoint": entrypoint,
        "related_nodes": [],
        "objects": objects,
    }


def dump(doc: dict) -> str:
    """The YAML text, in the layout of the existing companions."""
    return "---\n" + yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=88)


def main(argv: list[str] | None = None) -> int:
    """Write, or with --check compare, the companion of one Python file."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("file")
    p.add_argument("module")
    p.add_argument("tag", choices=("executor", "test"))
    p.add_argument("entrypoint", choices=("true", "false"))
    p.add_argument("--check", action="store_true")
    a = p.parse_args(argv)
    f = Path(a.file)
    text = dump(
        companion(
            f.read_text(encoding="utf-8"), a.module, a.tag, a.entrypoint == "true"
        )
    )
    out = f.with_suffix(".yaml")
    if a.check:
        same = out.is_file() and out.read_text(encoding="utf-8") == text
        print(f"{out}: {'matches' if same else 'DIFFERS'}")
        return 0 if same else 1
    out.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
