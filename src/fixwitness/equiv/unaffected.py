"""Says SAME for a function when an edit changes neither its code nor anything in the repository it can reach by name.

The check is static and errs towards "could be affected": every definition sharing a name with something the function
refers to counts as reachable, and module-level code, special methods, registering decorators and by-name lookups
(getattr with a computed name, eval, import_module) end the attempt.
"""
from __future__ import annotations

import ast
import subprocess
from pathlib import Path

_FUNCS = (ast.FunctionDef, ast.AsyncFunctionDef)
_DOCS = (".md", ".rst")
_PLAIN_DECORATORS = {"property", "staticmethod", "classmethod", "abstractmethod", "cached_property", "cache",
                     "lru_cache", "wraps", "overload", "setter"}
_TYPING = {"typing", "typing_extensions", "collections.abc", "__future__"}
_DYNAMIC = {"eval", "exec", "globals", "locals", "vars", "import_module", "__import__", "__dict__",
            "__subclasses__", "entry_points"}
_DOC_READERS = {"__doc__", "getdoc"}


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True).stdout


def _is_test_file(path: str) -> bool:
    parts = Path(path).parts
    return (any(p in ("tests", "test") for p in parts[:-1]) or parts[-1].startswith("test_")
            or parts[-1] == "conftest.py")


def _strip(tree: ast.AST) -> ast.AST:
    """Without docstrings, and without annotations where no decorator could read them."""
    for node in ast.walk(tree):
        if isinstance(node, (*_FUNCS, ast.ClassDef, ast.Module)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                node.body = node.body[1:] or [ast.Pass()]
        if isinstance(node, _FUNCS) and not node.decorator_list:
            node.returns = None
            for arg in ast.walk(node.args):
                if isinstance(arg, ast.arg):
                    arg.annotation = None
    return tree


def _decorator_name(node: ast.expr) -> str:
    if isinstance(node, ast.Call):
        node = node.func
    return node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else ""


def _units(source: str) -> dict[str, list[ast.AST]]:
    """Qualified name to definition; a class is listed without its methods; "<module>" is every other statement."""
    units: dict[str, list[ast.AST]] = {}

    def walk(body: list[ast.stmt], prefix: str) -> list[ast.stmt]:
        rest = []
        for node in body:
            if isinstance(node, _FUNCS):
                units.setdefault(prefix + node.name, []).append(node)
            elif isinstance(node, ast.ClassDef):
                inner = walk(node.body, prefix + node.name + ".")
                header = ast.ClassDef(name=node.name, bases=node.bases, keywords=node.keywords, body=inner or [ast.Pass()],
                                      decorator_list=node.decorator_list)
                units.setdefault(prefix + node.name, []).append(header)
            else:
                rest.append(node)
        return rest

    units["<module>"] = walk(_strip(ast.parse(source)).body, "")
    return units


def _dump(nodes: list[ast.AST]) -> list[str]:
    return [ast.dump(n) for n in nodes]


def _bound(statement: ast.stmt) -> set[str] | None:
    """The names a module-level statement binds, or None when running it may do more than bind them."""
    if isinstance(statement, (ast.Import, ast.ImportFrom)):
        origins = {statement.module} if isinstance(statement, ast.ImportFrom) else {a.name for a in statement.names}
        return {(a.asname or a.name).split(".")[0] for a in statement.names} if origins <= _TYPING else None
    targets = (statement.targets if isinstance(statement, ast.Assign)
               else [statement.target] if isinstance(statement, ast.AnnAssign) else None)
    if targets is None or not all(isinstance(t, ast.Name) for t in targets):
        return None
    value = statement.value
    if value is not None and any(isinstance(n, (ast.Call, ast.Await, ast.NamedExpr)) for n in ast.walk(value)):
        return None
    return {t.id for t in targets}


def _changed_names(old: str, new: str) -> set[str] | None:
    """Names whose definition differs between two versions of a file, or None when the change may reach anything."""
    a, b = _units(old), _units(new)
    names: set[str] = set()
    before, after = _dump(a.pop("<module>", [])), _dump(b.pop("<module>", []))
    if before != after:
        for source, other in ((old, after), (new, before)):
            for statement in _units(source)["<module>"]:
                if ast.dump(statement) not in other:
                    bound = _bound(statement)
                    if bound is None:
                        return None
                    names |= bound
        if not names:
            return None   # only the order of module-level statements changed
    for unit in set(a) | set(b):
        if _dump(a.get(unit, [])) == _dump(b.get(unit, [])):
            continue
        name = unit.split(".")[-1]
        if name.startswith("__") and name.endswith("__"):
            return None
        for node in [*a.get(unit, []), *b.get(unit, [])]:
            if any(_decorator_name(d) not in _PLAIN_DECORATORS for d in node.decorator_list):
                return None
        names.add(name)
    return names


def _references(node: ast.AST) -> set[str] | None:
    """Every name a definition mentions, or None when it looks something up by a computed name."""
    out: set[str] = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Name):
            out.add(n.id)
        elif isinstance(n, ast.Attribute):
            out.add(n.attr)
        elif isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value.isidentifier():
            out.add(n.value)
        elif isinstance(n, ast.Call) and _decorator_name(n.func) in ("getattr", "methodcaller", "attrgetter"):
            wanted = n.args[1:2] if _decorator_name(n.func) == "getattr" else n.args[:1]
            if not all(isinstance(w, ast.Constant) for w in wanted):
                return None
    return None if out & _DYNAMIC else out


def _index(sources: list[str]) -> dict[str, list[ast.AST]]:
    """Name to everything in the repository that running or reading that name may run or read."""
    index: dict[str, list[ast.AST]] = {}
    for source in sources:
        try:
            tree = _strip(ast.parse(source))
        except (SyntaxError, ValueError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, _FUNCS):
                index.setdefault(node.name, []).append(node)
            elif isinstance(node, ast.ClassDef):
                special = [m for m in node.body if isinstance(m, _FUNCS) and m.name.startswith("__")]
                rest = [s for s in node.body if not isinstance(s, (*_FUNCS, ast.ClassDef))]
                index.setdefault(node.name, []).extend([*node.bases, *node.decorator_list, *rest, *special])
            elif isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    if alias.asname:
                        index.setdefault(alias.asname, []).append(ast.Name(id=alias.name))
        for statement in tree.body:
            targets = (statement.targets if isinstance(statement, ast.Assign)
                       else [statement.target] if isinstance(statement, ast.AnnAssign) else [])
            for target in targets:
                if isinstance(target, ast.Name) and statement.value is not None:
                    index.setdefault(target.id, []).append(statement.value)
    return index


def _find(tree: ast.AST, parts: list[str]) -> list[ast.AST]:
    """Every definition of the name: overloads and a property's setter share it with the implementation."""
    found = [n for n in tree.body if isinstance(n, (*_FUNCS, ast.ClassDef)) and n.name == parts[0]]
    if len(parts) == 1:
        return found
    return [inner for node in found if isinstance(node, ast.ClassDef) for inner in _find(node, parts[1:])]


def changed_definitions(old: str, new: str) -> tuple[list[str], bool]:
    """The functions and methods present in both versions whose code differs, and whether that is all that differs."""
    a, b = _units(old), _units(new)
    changed = [u for u in a if u in b and u != "<module>" and _dump(a[u]) != _dump(b[u])]
    functions = [u for u in changed if all(isinstance(n, _FUNCS) for n in a[u] + b[u])]
    only = (functions == changed and set(a) == set(b) and _dump(a["<module>"]) == _dump(b["<module>"]))
    return functions, only


def check(target: str, base: str = "HEAD") -> str | None:
    """Why `file.py:function` cannot behave differently from `base`, or None when it might."""
    path, _, function = target.partition(":")
    file = Path(path).resolve()
    try:
        root = Path(_git(file.parent, "rev-parse", "--show-toplevel").strip()).resolve()
        rel = file.relative_to(root).as_posix()
        changed = _git(root, "diff", "--name-only", "--no-renames", base).splitlines()
        changed += _git(root, "ls-files", "--others", "--exclude-standard").splitlines()
        relevant = [f for f in changed if not f.endswith(_DOCS) and (f == rel or not _is_test_file(f))]
        if any(not f.endswith((".py", ".pyi")) for f in relevant):
            return None

        def old_text(f: str) -> str:
            try:
                return _git(root, "show", f"{base}:{f}")
            except subprocess.CalledProcessError:
                return ""

        def new_text(f: str) -> str:
            return (root / f).read_text(encoding="utf-8") if (root / f).is_file() else ""

        parts = function.split(".")
        old_fn = _find(_strip(ast.parse(old_text(rel))), parts)
        new_fn = _find(_strip(ast.parse(new_text(rel))), parts)
        if not old_fn or not new_fn or _dump(old_fn) != _dump(new_fn):
            return None
        names: set[str] = set()
        for f in relevant:
            if f.endswith(".py"):
                got = _changed_names(old_text(f), new_text(f))
                if got is None:
                    return None
                names |= got
        tracked = [f for f in _git(root, "ls-files", "*.py").splitlines() if f == rel or not _is_test_file(f)]
        index = _index([new_text(f) for f in tracked] + [old_text(f) for f in relevant if f.endswith(".py")])
    except (subprocess.CalledProcessError, OSError, SyntaxError, ValueError):
        return None

    seen: set[str] = set()
    queue = list(new_fn)
    while queue:
        refs = _references(queue.pop())
        if refs is None or (names and refs & _DOC_READERS):
            return None
        for name in refs - seen:
            seen.add(name)
            queue.extend(index.get(name, []))
    if (seen | set(parts)) & names:
        return None
    what = f"the changed definitions ({', '.join(sorted(names)[:5])}) are not reachable from it" if names else \
        "the edit changes no code outside comments, docstrings and annotations"
    return f"{function} is unchanged and {what}"
