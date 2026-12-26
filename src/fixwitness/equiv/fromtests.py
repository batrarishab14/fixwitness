"""Compare a changed function on the arguments the repository's own tests pass to it.

Generated inputs cannot build a domain object (an estimator, a table builder, a fitted transform). The tests already
do. The tests that name the function run once with a shim that records every real call's arguments. The calls are
then replayed twice: in the tree at the base revision and in the edited tree, each in its own process, so each side
runs with its own helpers. Each process reduces the result, and the arguments after the call, to plain values, and
those are compared.

A `SAME` here needs every changed line to have run on a compared call, and no call skipped as uncomparable.

This module is the driver (`check`), the pytest plugin that records (`pytest_configure`) and the replayer (`__main__`).
"""
from __future__ import annotations

import ast
import difflib
import importlib
import inspect
import json
import os
import pickle
import subprocess
import sys
import tempfile
import threading
import types
from pathlib import Path

ENV = "FIXWITNESS_RECORD"
MIN_CALLS = 3
_CALL_CAP = 200   # distinct calls recorded per run
_RERUNS = 4   # extra runs of each side before a difference is believed: row order can change from process to process


# --- a value as plain data -------------------------------------------------------------------------------------------

class Incomparable(Exception):
    pass


def canon(v, path: tuple = ()):
    """v as nested tuples of primitives, type included: two values are the same exactly when these are equal."""
    if v is None or type(v) in (bool, int, str, bytes):
        return (type(v).__name__, v)
    if type(v) in (float, complex):
        return (type(v).__name__, repr(v))
    if id(v) in path:
        return ("cycle", path.index(id(v)))
    if len(path) > 20:
        raise Incomparable("nested too deeply")
    path = (*path, id(v))

    def rec(x):
        return canon(x, path)

    name = f"{type(v).__module__}.{type(v).__qualname__}"
    mod = name.split(".")[0]
    if mod == "numpy":
        import numpy as np
        if isinstance(v, np.ndarray):
            return (name, str(v.dtype), v.shape, rec(v.tolist()))
        if isinstance(v, np.generic):
            return (name, str(v.dtype), rec(v.item()) if v.dtype.kind not in "Mm" else str(v))
        if isinstance(v, np.dtype):
            return (name, str(v))
    if mod == "pandas":
        import pandas as pd
        if isinstance(v, pd.DataFrame):
            return (name, rec(v.columns), rec(v.index), tuple(rec(v.iloc[:, i]) for i in range(v.shape[1])), rec(dict(v.attrs)))
        if isinstance(v, (pd.Series, pd.Index)):
            values = tuple(rec(x) for x in v.array.tolist()) if hasattr(v.array, "tolist") else tuple(rec(x) for x in v)
            labels = (rec(v.index), rec(v.name)) if isinstance(v, pd.Series) else tuple(rec(x) for x in v.names)
            return (name, str(v.dtype), values, labels)
    if mod == "polars":
        import polars as pl
        if isinstance(v, pl.LazyFrame):
            return (name, rec(v.collect()))
        if isinstance(v, pl.DataFrame):
            return (name, str(v.schema), tuple(rec(v.to_series(i).to_list()) for i in range(v.width)))
        if isinstance(v, pl.Series):
            return (name, v.name, str(v.dtype), rec(v.to_list()))
        if isinstance(v, pl.Expr):
            return ("program", name, v.meta.serialize())
    if mod == "pyarrow" and hasattr(v, "to_pylist"):
        return (name, str(getattr(v, "schema", getattr(v, "type", ""))), rec(v.to_pylist()))
    if isinstance(v, (list, tuple)):
        return (name, tuple(rec(x) for x in v))
    if isinstance(v, dict):
        return (name, tuple((rec(k), rec(x)) for k, x in v.items()))
    if isinstance(v, (set, frozenset)):
        return (name, tuple(sorted((rec(x) for x in v), key=repr)))
    if isinstance(v, BaseException):
        return (name, str(v))
    if isinstance(v, type):
        return ("class", v.__module__, v.__qualname__)
    if isinstance(v, types.ModuleType):
        return ("module", v.__name__)
    if isinstance(v, types.FunctionType):
        return ("program", "function", v.__qualname__, _code(v.__code__), rec(v.__defaults__),
                tuple(rec(c.cell_contents) for c in v.__closure__ or ()))
    if isinstance(v, types.MethodType):
        return ("method", rec(v.__func__), rec(v.__self__))
    if isinstance(v, (types.GeneratorType, types.CoroutineType)):
        raise Incomparable("a generator or coroutine result is not run")
    state = dict(getattr(v, "__dict__", {}) or {})
    for cls in type(v).__mro__:
        slots = getattr(cls, "__slots__", ()) or ()
        for slot in (slots,) if isinstance(slots, str) else slots:
            if slot not in ("__dict__", "__weakref__") and hasattr(v, slot):
                state[slot] = getattr(v, slot)
    if state:
        return (name, rec(state))
    shown = repr(v)
    if " at 0x" in shown or " object at " in shown:
        raise Incomparable(f"cannot compare two {type(v).__name__} values")
    return (name, shown)


def _has_program(c) -> bool:
    """True when a canon value holds a query expression or a function: two that differ may still compute the same."""
    return isinstance(c, tuple) and (c[:1] == ("program",) or any(_has_program(x) for x in c))


def _code(code: types.CodeType):
    return (code.co_code, tuple(_code(c) if isinstance(c, types.CodeType) else repr(c) for c in code.co_consts), code.co_names)


# --- finding the function ----------------------------------------------------------------------------------------------

def _resolve(module: str, function: str, tree: Path):
    """(owner, the plain function) for module:function, loaded from `tree`."""
    mod = importlib.import_module(module)
    got = Path(getattr(mod, "__file__", "") or "").resolve()
    if tree.resolve() not in got.parents:
        raise RuntimeError(f"importing {module} gave {got}, not the copy under comparison")
    owner = mod
    parts = function.split(".")
    for part in parts[:-1]:
        owner = getattr(owner, part)
    raw = inspect.getattr_static(owner, parts[-1])
    target = inspect.unwrap(raw.__func__ if isinstance(raw, (staticmethod, classmethod)) else raw)
    if not isinstance(target, types.FunctionType) or target.__code__.co_name != parts[-1]:
        raise RuntimeError(f"{function} is not a plain function or method (a decorator replaced it)")
    return owner, target


def _dumps(obj) -> bytes:
    try:
        import cloudpickle
    except ImportError:
        return pickle.dumps(obj)
    return cloudpickle.dumps(obj)


# --- recording (runs inside pytest) ----------------------------------------------------------------------------------

def _trampoline(*args, **kwargs):
    return __fixwitness_record__(*args, **kwargs)   # noqa: F821  (put into the target module's globals)


class _Recorder:
    def __init__(self, out: str, original):
        self.out, self.original = out, original
        self.local = threading.local()
        self.stats = {"calls": 0, "not_copyable": 0, "why": None}
        self.blobs: dict = {}
        self.write()

    def write(self):
        tmp = self.out + ".tmp"
        Path(tmp).write_bytes(pickle.dumps({**self.stats, "blobs": list(self.blobs)}))
        os.replace(tmp, self.out)

    def __call__(self, *args, **kwargs):
        if getattr(self.local, "busy", False) or len(self.blobs) >= _CALL_CAP:
            return self.original(*args, **kwargs)   # recursion, or enough recorded
        self.local.busy = True
        try:
            self.stats["calls"] += 1
            try:
                _register_test_modules()
                self.blobs[_dumps((args, kwargs))] = True
            except Exception as exc:
                self.stats["not_copyable"] += 1
                self.stats["why"] = f"{type(exc).__name__}: {exc}"[:300]
            self.write()
            return self.original(*args, **kwargs)
        finally:
            self.local.busy = False


def _register_test_modules() -> None:
    """Helpers and classes defined in test files travel by value: the replaying process does not import the tests."""
    try:
        import cloudpickle
    except ImportError:
        return
    here = os.getcwd()
    for mod in list(sys.modules.values()):
        f = getattr(mod, "__file__", None)
        if f and f.startswith(here) and _is_test_file(os.path.relpath(f, here)):
            try:
                cloudpickle.register_pickle_by_value(mod)
            except Exception:
                pass


def _install(cfg: dict) -> None:
    owner, target = _resolve(cfg["module"], cfg["function"], Path(cfg["tree"]))
    original = types.FunctionType(target.__code__, target.__globals__, target.__name__, target.__defaults__, target.__closure__)
    original.__kwdefaults__ = target.__kwdefaults__
    target.__globals__["__fixwitness_record__"] = _Recorder(cfg["out"], original)
    free = target.__code__.co_freevars
    code = _trampoline.__code__
    if free == ("__class__",):   # a method using super(): the replacement code needs the same free variable
        space: dict = {}
        exec("def outer():\n    __class__ = None\n    def _t(*args, **kwargs):\n        __class__\n"
             "        return __fixwitness_record__(*args, **kwargs)\n    return _t", space)
        code = space["outer"]().__code__
    elif free:
        raise RuntimeError("the function closes over variables")
    target.__code__ = code.replace(co_name=target.__name__, co_filename=target.__code__.co_filename,
                                   co_firstlineno=target.__code__.co_firstlineno)
    target.__defaults__ = None
    target.__kwdefaults__ = None


def pytest_configure(config):
    cfg = json.loads(os.environ[ENV])
    try:
        _install(cfg)
    except Exception as exc:
        Path(cfg["out"]).write_bytes(pickle.dumps({"setup_error": f"{type(exc).__name__}: {exc}"}))
        import pytest
        pytest.exit("fixwitness: could not wrap the function", returncode=3)


# --- replaying (one process per side) --------------------------------------------------------------------------------

def _replay(cfg: dict) -> None:
    _, fn = _resolve(cfg["module"], cfg["function"], Path(cfg["tree"]))
    file = fn.__code__.co_filename
    watch, ran = set(cfg["lines"]), set()

    def local(frame, event, arg):
        if event == "line" and frame.f_lineno in watch:
            ran.add(frame.f_lineno)
        return local

    def trace(frame, event, arg):
        if frame.f_code.co_filename != file:
            return None
        if frame.f_code.co_firstlineno in watch:
            ran.add(frame.f_code.co_firstlineno)   # a changed def line runs when the function is called
        return local

    results = []
    for blob in pickle.loads(Path(cfg["calls"]).read_bytes()):
        entry: dict = {}
        try:
            args, kwargs = pickle.loads(blob)
            canon((args, kwargs))
            try:
                inspect.signature(fn).bind(*args, **kwargs)
            except TypeError:
                entry = {"skip": "signature"}
            else:
                ran.clear()
                sys.settrace(trace)
                try:
                    value = fn(*args, **kwargs)
                    outcome = None
                except Exception as exc:
                    outcome = ("raised", type(exc).__name__)
                finally:
                    sys.settrace(None)
                lines = sorted(ran)
                entry = {"raised": outcome is not None, "lines": lines,
                         "result": outcome or canon(value), "after": canon((args, kwargs)),
                         "shown": _short(value) if outcome is None else f"raised {outcome[1]}",
                         "call": _show(*pickle.loads(blob))}
        except Exception as exc:
            entry = {"skip": "not_comparable", "why": f"{type(exc).__name__}: {exc}"[:300]}
        results.append(entry)
        Path(cfg["out"]).write_bytes(pickle.dumps(results))


def _short(value) -> str:
    try:
        return repr(value)[:400]
    except Exception:
        return f"<{type(value).__name__}>"


def _show(args, kwargs) -> str:
    return ", ".join([_short(a) for a in args] + [f"{k}={_short(v)}" for k, v in kwargs.items()])[:600]


# --- the driver ------------------------------------------------------------------------------------------------------
def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True).stdout


def _is_test_file(rel: str) -> bool:
    p = Path(rel)
    return p.name.startswith("test_") or p.stem.endswith("_test") or p.name == "conftest.py" or bool({"tests", "test"} & set(p.parts))


def _find_node(tree: ast.Module, parts: list[str]):
    body, node = tree.body, None
    for part in parts:
        node = next((n for n in body if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name == part), None)
        if node is None:
            return None
        body = node.body
    return node if isinstance(node, ast.FunctionDef) else None


def changed_lines(old_source: str, new_source: str, function: str) -> tuple[list[int], list[int]]:
    """The executable lines of the old function a diff removes or replaces, and those the new one adds or replaces."""
    def span(source):
        node = _find_node(ast.parse(source), function.split("."))
        start = min([node.lineno, *[d.lineno for d in node.decorator_list]])
        lines = [x.strip() for x in source.splitlines()[start - 1:node.end_lineno]]
        code = compile(source, "<side>", "exec")

        def executable(c):
            out = {n for _, _, n in c.co_lines() if n}
            for k in c.co_consts:
                if isinstance(k, types.CodeType):
                    out |= executable(k)
            return out

        def find(c, parts):
            for k in c.co_consts:
                if isinstance(k, types.CodeType) and k.co_name == parts[0]:
                    return k if len(parts) == 1 else find(k, parts[1:])
        return start, lines, executable(find(code, function.split(".")))

    (so, lo, eo), (sn, ln, en) = span(old_source), span(new_source)
    old, new = set(), set()
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, lo, ln, autojunk=False).get_opcodes():
        if tag in ("replace", "delete"):
            old |= set(range(so + i1, so + i2))
        if tag in ("replace", "insert"):
            new |= set(range(sn + j1, sn + j2))
    return sorted(old & eo), sorted(new & en)


def _unverified(reason: str, **extra) -> dict:
    return {"status": "UNVERIFIED", "reason": reason, **extra}


def _test_files(root: Path, function: str, module: str) -> list[str]:
    tracked = [f for f in _git(root, "ls-files", "*.py").splitlines() if _is_test_file(f) and Path(f).name != "conftest.py"]
    words = [function.split(".")[-1], module.split(".")[-1]]
    if len(function.split(".")) == 2:
        words = [function.split(".")[0], *words]
    for word in words:
        hit = [f for f in tracked if word in (root / f).read_text(encoding="utf-8", errors="ignore")]
        if hit:
            return hit
    return tracked


def check(target: str, base: str = "HEAD", tests: str | None = None, timeout: float = 300.0) -> dict:
    """status SAME, DIFFERS or UNVERIFIED for `file.py:function`, from the calls the repository's tests make."""
    from .repoload import base_tree
    path, _, function = target.partition(":")
    file = Path(path).resolve()
    if not function:
        return _unverified("name the function: file.py:function")
    with tempfile.TemporaryDirectory(prefix="fw_record_") as tmp:
        try:
            root = Path(_git(file.parent, "rev-parse", "--show-toplevel").strip()).resolve()
            rel = file.relative_to(root).as_posix()
            old_source = _git(root, "show", f"{base}:{rel}")
            new_source = file.read_text(encoding="utf-8")
            parts = function.split(".")
            if _find_node(ast.parse(old_source), parts) is None or _find_node(ast.parse(new_source), parts) is None:
                return _unverified(f"{function} is not defined in both versions of {rel}")
            old_lines, new_lines = changed_lines(old_source, new_source, function)
        except (subprocess.CalledProcessError, OSError, SyntaxError, ValueError) as exc:
            return _unverified(f"could not read the two versions: {exc}")
        old_root = Path(tmp, "base")
        old_root.mkdir()
        if base_tree(file, base, old_root) is None:
            return _unverified("could not unpack the base revision")
        entry = root / "src" if (root / "src") in file.parents else root
        dotted = list(file.relative_to(entry).with_suffix("").parts)
        module = ".".join(dotted[:-1] if dotted[-1] == "__init__" else dotted)
        files = [tests] if tests else _test_files(root, function, module)
        if not files:
            return _unverified("the repository has no Python test files")
        here = str(Path(__file__).resolve().parents[2])

        def env_for(tree: Path) -> dict:
            paths = [str(p) for p in (tree / "src", tree) if p.is_dir()] + [here, os.environ.get("PYTHONPATH", "")]
            return {**os.environ, "PYTHONPATH": os.pathsep.join(p for p in paths if p), "PYTHONHASHSEED": "0"}

        recorded = Path(tmp, "calls.pkl")
        cfg = {"module": module, "function": function, "tree": str(root), "out": str(recorded)}
        cmd = [sys.executable, "-m", "pytest", "-p", "fixwitness.equiv.fromtests", "-p", "no:cacheprovider", "-q", *files]
        timed_out, log = False, ""
        try:
            run = subprocess.run(cmd, cwd=root, env={**env_for(root), ENV: json.dumps(cfg)}, capture_output=True,
                                 text=True, timeout=timeout)
            log = run.stdout + run.stderr
        except subprocess.TimeoutExpired:
            timed_out = True
        try:
            record = pickle.loads(recorded.read_bytes())
        except (OSError, pickle.PickleError, EOFError):
            return _unverified("the tests did not start: " + " | ".join(log.strip().splitlines()[-3:])[-300:])
        if "setup_error" in record:
            return _unverified(record["setup_error"])
        if not record["blobs"]:
            why = f" (arguments could not be saved: {record['why']})" if record["not_copyable"] else ""
            return _unverified("no test called the function" + (" before the time limit" if timed_out else "") + why
                               if not record["calls"] else f"no call could be recorded{why}")
        calls = Path(tmp, "blobs.pkl")
        calls.write_bytes(pickle.dumps(record["blobs"]))

        def side(tree: Path, lines: list[int], tag: str):
            out = Path(tmp, f"{tag}.pkl")
            job = {"module": module, "function": function, "tree": str(tree), "calls": str(calls), "lines": lines, "out": str(out)}
            try:
                run = subprocess.run([sys.executable, "-m", "fixwitness.equiv.fromtests", json.dumps(job)], cwd=tree,
                                     env=env_for(tree), capture_output=True, text=True, timeout=timeout)
                err = run.stderr
            except subprocess.TimeoutExpired:
                err = "time limit"
            try:
                return pickle.loads(out.read_bytes()), err
            except (OSError, pickle.PickleError, EOFError):
                return None, err

        old, old_err = side(old_root, old_lines, "old")
        new, new_err = side(root, new_lines, "new")
        if old is None or new is None:
            return _unverified("a replay did not run: " + (old_err if old is None else new_err).strip()[-300:])
        stats = compare(old, new)
        if stats["differ"]:   # do the two sides each agree with themselves? Clocks, random ids and hash order do not
            again = [(side(old_root, old_lines, f"old{k}")[0] or [], side(root, new_lines, f"new{k}")[0] or [])
                     for k in range(_RERUNS)]
            stats = compare(old, new, again)
        stats.update(changed=len(old_lines) + len(new_lines), not_copyable=record["not_copyable"], why=record["why"] or stats["why"])
    return verdict(stats, timed_out)


def compare(old: list, new: list, again: list | None = None) -> dict:
    stats = {"calls": len(old), "compared": 0, "differ": [], "not_comparable": 0, "unstable": 0, "new_signature_only": 0,
             "why": None, "ran_old": set(), "ran_new": set()}
    for i, (a, b) in enumerate(zip(old, new)):
        skip = a.get("skip") or b.get("skip")
        if skip:
            stats["new_signature_only" if skip == "signature" else "not_comparable"] += 1
            stats["why"] = a.get("why") or b.get("why") or stats["why"]
            continue
        if (a["result"], a["after"]) != (b["result"], b["after"]):
            if _has_program(a["result"]) or _has_program(b["result"]):
                stats["not_comparable"] += 1
                stats["why"] = "the calls return query expressions or functions that are written differently"
                continue
            if any((x[i].get("result"), x[i].get("after")) != (y["result"], y["after"]) if i < len(x) else True
                   for old_again, new_again in again or [] for x, y in ((old_again, a), (new_again, b))):
                stats["unstable"] += 1
                continue
            stats["differ"].append({"arguments": a["call"], "old": a["shown"], "new": b["shown"],
                                    **({"note": "the results match; what the call did to its arguments does not"}
                                       if a["result"] == b["result"] else {})})
        elif a["raised"]:
            continue   # both raising is no evidence about what the code returns
        stats["compared"] += 1
        stats["ran_old"] |= set(a["lines"])
        stats["ran_new"] |= set(b["lines"])
    return stats


def verdict(stats: dict, timed_out: bool = False) -> dict:
    n = stats["compared"]
    if stats["differ"]:
        d = min(stats["differ"], key=lambda x: len(x["arguments"]))
        return {"status": "DIFFERS", "calls": n, "reason": d.get("note") or
                "old and new give different results on a call your tests make", **d}
    skipped = {k: stats[k] for k in ("not_copyable", "not_comparable", "unstable", "new_signature_only") if stats[k]}
    detail = f"{n} calls compared, {stats['calls']} recorded" + (f"; skipped {skipped}" if skipped else "")
    if stats.get("why"):
        detail += f" ({stats['why']})"
    if timed_out:
        detail += "; the tests hit the time limit"
    missed = stats["changed"] - len(stats["ran_old"]) - len(stats["ran_new"])
    if n < MIN_CALLS:
        return _unverified(f"too few comparable calls: {detail}")
    if not stats["changed"] or missed:
        return _unverified(f"{missed} changed lines never ran on any call your tests make: {detail}")
    if stats["not_copyable"] or stats["not_comparable"] or stats["unstable"]:
        return _unverified(f"some calls could not be compared: {detail}")
    return {"status": "SAME", "calls": n, "reason": f"no difference on {n} calls your tests make; every changed line ran"}


if __name__ == "__main__":
    _replay(json.loads(sys.argv[1]))
