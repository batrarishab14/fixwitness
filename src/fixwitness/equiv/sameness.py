"""Edits that cannot change what a function does: only annotations, docstrings, comments or typing imports differ."""
from __future__ import annotations

import ast
import hashlib
import subprocess
from pathlib import Path


class _Strip(ast.NodeTransformer):
    """Drop what has no effect when the code runs. A decorator can read annotations, so decorated ones stay."""

    def _function(self, node):
        # no_type_check only marks the function for type checkers
        node.decorator_list = [d for d in node.decorator_list
                               if not (isinstance(d, (ast.Name, ast.Attribute))
                                       and getattr(d, "id", getattr(d, "attr", None)) == "no_type_check")]
        if not node.decorator_list:
            node.returns = None
            a = node.args
            for arg in [*a.posonlyargs, *a.args, *a.kwonlyargs, a.vararg, a.kwarg]:
                if arg is not None:
                    arg.annotation = None
        return self._body(node)

    def _body(self, node):
        first = node.body[0] if node.body else None
        if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
            node.body = node.body[1:] or [ast.Pass()]
        self.generic_visit(node)
        return node

    visit_FunctionDef = visit_AsyncFunctionDef = _function
    visit_Module = visit_ClassDef = _body

    def visit_ImportFrom(self, node):
        return None if node.module in ("typing", "__future__", "typing_extensions") else node


def _code(source: str) -> str | None:
    try:
        return ast.dump(_Strip().visit(ast.parse(source)))
    except (SyntaxError, ValueError, RecursionError):
        return None


def _only_python_change(after_file: Path, base: str) -> bool:
    """True when no other Python file outside the tests differs from the base: the function may call into it."""
    try:
        root = subprocess.run(["git", "-C", str(after_file.parent), "rev-parse", "--show-toplevel"],
                              capture_output=True, text=True, check=True).stdout.strip()
        changed = subprocess.run(["git", "-C", root, "diff", "--name-only", base, "--", "*.py", "*.pyx"],
                                 capture_output=True, text=True, check=True).stdout.split()
        rel = after_file.resolve().relative_to(Path(root).resolve()).as_posix()
    except (subprocess.CalledProcessError, ValueError, OSError):
        return False
    return all(p == rel or p.startswith("tests/") or "/tests/" in p for p in changed)


def unchanged_code(after_file: Path, old_source: str | None, base: str) -> dict | None:
    """A PASS result when the two versions of the file run the same code, else None."""
    if old_source is None or not _only_python_change(after_file, base):
        return None
    try:
        new_source = after_file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    old, new = _code(old_source), _code(new_source)
    if old is None or old != new:
        return None
    return {"verdict": "PASS", "status": "PASS", "inputs_checked": 0, "adapter": "source", "record": None,
            "limits": ["only annotations, docstrings, comments or typing imports differ, so nothing was run"],
            "proof": {"digest": hashlib.sha256(new.encode()).hexdigest()}}
