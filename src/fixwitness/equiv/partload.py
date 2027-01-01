"""Load one function and what it uses, when its file does not load as a whole.

A file often fails to load for something the function under check never touches: an optional package imported at the
top, a line that reads a file or calls a service. Its statements are then run one at a time. One that fails is left out,
unless it names something the function uses, directly or through other definitions: then the file's own error stands.

A file that reads files or calls a service as it loads is refused as a whole. When the function and what it uses do
not, only those statements are run.
"""
from __future__ import annotations

import __future__ as future
import ast
import importlib
import importlib.util
import sys
from pathlib import Path
from types import ModuleType

_DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
_IMPORTS = (ast.Import, ast.ImportFrom)
ONLY: set = set()   # files to load as the function's statements only, for the running check


def _root_name(node):
    while isinstance(node, (ast.Attribute, ast.Subscript, ast.Call, ast.Starred)):
        node = node.func if isinstance(node, ast.Call) else node.value
    return node.id if isinstance(node, ast.Name) else None


def _binds(stmt) -> set[str]:
    """Names the statement defines or may change."""
    if isinstance(stmt, _DEFINITIONS):
        return {stmt.name}
    out: set = set()
    for node in ast.walk(stmt):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            out |= {(a.asname or a.name).split(".", 1)[0] for a in node.names}
        elif isinstance(node, _DEFINITIONS):
            out.add(node.name)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            out.add(node.id)
        elif isinstance(node, (ast.Attribute, ast.Subscript)) and isinstance(node.ctx, (ast.Store, ast.Del)):
            out.add(_root_name(node))
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):   # CONFIG.update(..), register(fn)
            out |= {_root_name(x) for x in (node.value.func, *node.value.args)}
    return out - {None}


def _names(stmt) -> set[str]:
    return {node.id for node in ast.walk(stmt) if isinstance(node, ast.Name)}


def _reached(names: set, definitions: dict) -> set:
    """`names` plus every name used by a definition of the file that they lead to."""
    out, todo = set(names), list(names)
    while todo:
        for stmt in definitions.get(todo.pop(), ()):
            new = _names(stmt) - out
            out |= new
            todo += new
    return out


def _touches(stmt, needed: set, imported: set, definitions: dict) -> bool:
    """Whether the function's behaviour may depend on the statement having run."""
    if _binds(stmt) & needed or "*" in _binds(stmt):
        return True
    if isinstance(stmt, _IMPORTS):
        return False
    if isinstance(stmt, _DEFINITIONS):   # a registering decorator, or a subclass of a class that is used
        outer = [*stmt.decorator_list, *getattr(stmt, "bases", [])]
        names = set().union(*(_names(x) for x in outer)) if outer else set()
        return bool(names & needed & set(definitions)) or bool((_reached(names, definitions) - names) & (needed - imported))
    names = _names(stmt)   # `init()`, where init() fills a table the function reads
    return bool((_reached(names, definitions) - names) & (needed - imported))


def _survey(body: list, target: str) -> tuple[set, set, dict, list]:
    """(names the function depends on, names that are imports, the file's definitions, statements that matter)."""
    definitions: dict = {}
    imported: set = set()
    for stmt in body:
        if isinstance(stmt, _DEFINITIONS):
            definitions.setdefault(stmt.name, []).append(stmt)
        imported |= {(a.asname or a.name).split(".", 1)[0] for node in ast.walk(stmt) if isinstance(node, _IMPORTS)
                     for a in node.names}
    used = set().union(*(_names(stmt) for stmt in body)) if body else set()
    unused = [s for s in body if isinstance(s, _IMPORTS) and not _binds(s) & used]   # imported for what it does
    needed, before = {target}, None
    while needed != before:
        before = set(needed)
        kept = [stmt for stmt in body if _touches(stmt, needed, imported, definitions)]
        for stmt in kept:
            needed |= _names(stmt)
    future_lines = [s for s in body if isinstance(s, ast.ImportFrom) and s.module == "__future__"]
    order = {id(s): i for i, s in enumerate(body)}
    first = future_lines + [s for s in kept if s not in future_lines]
    first += [s for s in unused if s not in first]
    return needed, imported, definitions, sorted(first, key=lambda s: order[id(s)])


def sliced(source: str, target: str) -> str | None:
    """The source of `target` and what it uses, or None when the file does not define it."""
    try:
        body = ast.parse(source).body
    except SyntaxError:
        return None
    if not any(target in _binds(stmt) for stmt in body):
        return None
    return ast.unparse(ast.Module(_survey(body, target)[3], []))


def _parents(name: str, file: Path) -> None:
    """The packages around `name`. One whose own code fails is stood in for by an empty package, so that the function's
    imports of its neighbours still work; an import of something that code defines then fails, and is reported."""
    parts = name.split(".")[:-1]
    for k in range(1, len(parts) + 1):
        parent = ".".join(parts[:k])
        try:
            importlib.import_module(parent)
        except Exception:
            folder = file.parents[len(parts) - k]
            module = ModuleType(parent)
            module.__path__ = [str(folder)]
            module.__file__ = str(folder / "__init__.py")   # so that repoload drops it before the other side loads
            sys.modules[parent] = module


def load(file: Path, name: str, target: str, cause: BaseException, only: bool = False) -> ModuleType:
    """A module holding `target` and what it uses. Raises `cause`, the file's own error, when that cannot be had."""
    try:
        source = file.read_text(encoding="utf-8")
        body = ast.parse(source).body
    except (OSError, UnicodeDecodeError, SyntaxError):
        raise cause
    if not any(target in _binds(stmt) for stmt in body):
        raise cause
    needed, imported, definitions, kept = _survey(body, target)
    flags = future.annotations.compiler_flag if any(
        isinstance(s, ast.ImportFrom) and s.module == "__future__" and any(a.name == "annotations" for a in s.names)
        for s in body) else 0
    _parents(name, file)
    spec = importlib.util.spec_from_file_location(name, file)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    skipped: list = []
    failed: list = []
    try:
        for stmt in kept if only else body:
            try:
                code = compile(ast.Module([stmt], []), str(file), "exec", flags=flags, dont_inherit=True)
                exec(code, module.__dict__)   # the same code a normal import runs, one statement at a time
            except Exception as exc:
                if _touches(stmt, needed, imported, definitions):
                    raise exc if only else cause
                failed.append(stmt)
                skipped.append(f"line {stmt.lineno}: {type(exc).__name__}: {exc}"[:200])
        if target not in module.__dict__:
            raise cause
    except BaseException:
        sys.modules.pop(name, None)
        raise
    module.__fw_partial__ = (str(cause) if only else f"{type(cause).__name__}: {cause}")[:200]
    module.__fw_skipped__ = skipped
    # the module-level lines that did not run: when the two versions differ in them, "same" would not cover them
    module.__fw_left_out__ = sorted(ast.dump(s) for s in body if not isinstance(s, (*_DEFINITIONS, *_IMPORTS))
                                    and (s in failed or (only and s not in kept)))
    return module
