"""Load a DataFrame function together with the repository it lives in.

A changed function often calls helpers from other modules of the same repo (`from .utils import clean`,
`from mypkg.io import load`). Loading the file on its own fails on those imports, and the old version, written
to a lone temp file, has no neighbours at all. Here:

* `base_tree` unpacks the whole base commit (git archive) so the old side sees the old helpers, and
* `load_module` imports the file by its dotted name with the repo root (and `src/`) on sys.path.

Only files that really import something from their own repo take this route; every other file is loaded exactly
as before. Limit: modules are cached by name, so one side's helpers are dropped from sys.modules before the other
side loads; a function that imports a repo module lazily, inside its body, resolves it against the side loaded last.
"""
from __future__ import annotations

import ast
import importlib
import importlib.util
import io
import subprocess
import sys
import tarfile
from pathlib import Path
from types import ModuleType

_MAX_TREE_BYTES = 150 * 1024 * 1024
_ROOTS: list[Path] = []      # every repo / base-tree root a module was loaded from, for purging sys.modules


def git_root(path: Path) -> Path | None:
    try:
        out = subprocess.run(["git", "-C", str(path.parent), "rev-parse", "--show-toplevel"],
                             capture_output=True, text=True, check=True).stdout.strip()
    except (subprocess.CalledProcessError, OSError):
        return None
    return Path(out).resolve() if out else None


def _search_roots(root: Path) -> list[Path]:
    return [p for p in (root / "src", root) if p.is_dir()]


def uses_local_imports(source: str, root: Path) -> bool:
    """True when the source imports a module that lives in its own repository (relative or absolute)."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return False
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level > 0:
            return True
        names = ([node.module] if isinstance(node, ast.ImportFrom) and node.module and not node.level
                 else [a.name for a in node.names] if isinstance(node, ast.Import) else [])
        for name in names:
            top = name.split(".", 1)[0]
            for base in _search_roots(root):
                if (base / top).is_dir() or (base / f"{top}.py").is_file():
                    return True
    return False


def needs_repo(file: Path) -> Path | None:
    """The repo root when `file` imports from its own repo, else None (load it the old way)."""
    root = git_root(file) or _walk_up_for_marker(file)
    if root is None:
        return None
    try:
        src = file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    return root if uses_local_imports(src, root) else None


def _walk_up_for_marker(file: Path) -> Path | None:
    """The base tree has no .git: its root is the folder holding the marker `_fixwitness_root` (see base_tree)."""
    for parent in file.resolve().parents:
        if (parent / "_fixwitness_root").exists():
            return parent
    return None


def base_tree(after_file: Path, base: str, dest: Path) -> Path | None:
    """Unpack the repo at `base` into dest; return the path of after_file inside it, or None."""
    root = git_root(after_file)
    if root is None:
        return None
    try:
        rel = after_file.resolve().relative_to(root).as_posix()
        size = sum(int(line.split()[3]) for line in subprocess.run(
            ["git", "-C", str(root), "ls-tree", "-r", "-l", base], capture_output=True, text=True,
            check=True).stdout.splitlines() if line.split()[3].isdigit())
        if size > _MAX_TREE_BYTES:
            return None
        data = subprocess.run(["git", "-C", str(root), "archive", "--format=tar", base],
                              capture_output=True, check=True).stdout
        with tarfile.open(fileobj=io.BytesIO(data)) as tar:
            tar.extractall(dest, filter="data")
    except (subprocess.CalledProcessError, ValueError, OSError, tarfile.TarError, IndexError):
        return None
    _copy_generated(root, dest, base)
    (dest / "_fixwitness_root").write_text("", encoding="utf-8")
    out = dest / rel
    return out if out.is_file() else None


_COMPILED_SOURCES = (".pyx", ".pxd", ".pxi", ".c", ".h", ".cpp", ".cc", ".hpp", ".rs", ".f", ".f90")


def _copy_generated(root: Path, dest: Path, base: str, limit: int = 200) -> None:
    """Git-ignored .py files of the working tree (a setuptools-scm `_version.py`, say) also belong to the old tree, and
    so do its built extension modules, unless the edit changes a source they could be built from."""
    def git(*args: str) -> list[str] | None:
        try:
            return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True).stdout.splitlines()
        except (subprocess.CalledProcessError, OSError):
            return None

    ignored = git("ls-files", "--others", "--ignored", "--exclude-standard") or []
    wanted = [(n, 1_000_000) for n in ignored if n.endswith(".py")][:limit]
    built = [(n, 50_000_000) for n in git("ls-files", "--others") or [] if n.endswith((".so", ".pyd"))]
    if built:
        changed = git("diff", "--name-only", base)
        if changed is not None and not any(c.endswith(_COMPILED_SOURCES) for c in changed):
            wanted += built[:limit]
    for rel, most in wanted:
        src, dst = root / rel, dest / rel
        if src.is_file() and not dst.exists() and src.stat().st_size < most:
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(src.read_bytes())


def _purge() -> None:
    for name, mod in list(sys.modules.items()):
        f = getattr(mod, "__file__", None)
        if not f:
            continue
        p = Path(f)
        if any(r in p.parents for r in _ROOTS):
            del sys.modules[name]
            _forget_validators(name)


def _forget_validators(module: str) -> None:
    """pydantic v1 refuses a validator it has seen before ("duplicate validator function"): the other side's copy of the
    module defines the same ones, so drop the purged module's entries from its registry."""
    for reg in ("pydantic.class_validators", "pydantic.v1.class_validators"):
        funcs = getattr(sys.modules.get(reg), "_FUNCS", None)
        if isinstance(funcs, set):
            for entry in [f for f in funcs if f.startswith(module + ".")]:
                funcs.discard(entry)


def load_module(file: str | Path, name: str, target: str | None = None) -> ModuleType:
    """Import `file`. Inside a repo with local imports: by dotted name, repo on sys.path. Else by path, as before.
    With `target`, a file that does not load as a whole is loaded for that name and what it uses (partload)."""
    from . import partload
    file = Path(file).resolve()
    root = needs_repo(file)
    only = bool(target) and file in partload.ONLY
    cause = ImportError(f"{file.name} reads files or calls out while it loads")
    if root is None:
        if only:
            return partload.load(file, name, target, cause, only=True)
        spec = importlib.util.spec_from_file_location(name, file)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod      # dataclasses, pickle and typing look the module up by name while it runs
        try:
            spec.loader.exec_module(mod)
        except BaseException as exc:
            sys.modules.pop(name, None)
            if target and isinstance(exc, Exception):
                return partload.load(file, name, target, exc)
            raise
        return mod
    entries = _search_roots(root)
    entry = next((e for e in entries if e in file.parents), root)
    parts = list(file.relative_to(entry).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    if root not in _ROOTS:
        _ROOTS.append(root)
    _purge()
    for e in reversed(entries):
        sys.path.insert(0, str(e))
    dotted = ".".join(parts)
    try:
        if only:
            raise cause
        try:
            mod = importlib.import_module(dotted)
        except ModuleNotFoundError as exc:
            if exc.name and exc.name.split(".")[0] != parts[0] and not (entry / exc.name.split(".")[0]).exists():
                raise ImportError(f"{file.name} needs {exc.name!r}, which is neither in the repo nor installed "
                                  f"(pip install it): {exc}") from exc
            raise
    except Exception as exc:
        if not target:
            raise
        mod = partload.load(file, dotted, target, exc, only=only)
        for loaded, other in list(sys.modules.items()):   # a neighbour taken from an installed copy is not this side's
            where = getattr(other, "__file__", None)
            if loaded.split(".")[0] == parts[0] and where and root not in Path(where).resolve().parents:
                raise exc
    # A package of the same name that is already imported (installed in site-packages) wins over sys.path: both sides
    # would then run the installed code, not the two versions under comparison, and always agree.
    got = getattr(mod, "__file__", None)
    if not got or Path(got).resolve() != file:
        raise ImportError(f"importing {dotted!r} gave {got or 'a module without a file'}, not {file}: an already "
                          "imported package of the same name hides this repository's copy")
    return mod
