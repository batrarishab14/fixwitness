"""Compare a changed function on the arguments the repository's own tests pass to it.

Generated inputs cannot build a domain object (an estimator, a table builder, a fitted transform). The tests already
do. The tests that name the function run once with a shim that records every real call's arguments. The calls are
then replayed twice: in the tree at the base revision and in the edited tree, each in its own process, so each side
runs with its own helpers. Each process reduces the result, and the arguments after the call, to plain values, and
those are compared.

Recorded calls can show that two versions differ. They never show that they are the same, so this never answers `SAME`.

This module is the driver (`check`), the pytest plugin that records (`pytest_configure`) and the replayer (`__main__`).
"""
from __future__ import annotations

import ast
import functools
import itertools
import difflib
import importlib
import importlib.util
import inspect
import io
import json
import os
import pickle
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types
import weakref
from pathlib import Path

ENV = "FIXWITNESS_RECORD"
MIN_CALLS = 3
_CALL_CAP = 200   # distinct calls recorded per run
_ITEM_CAP = 100_000
_RERUNS = 4   # extra runs of each side before a difference is believed: row order can change from process to process


# --- a value as plain data -------------------------------------------------------------------------------------------

class Incomparable(Exception):
    pass


_BOOKKEEPING = (weakref.finalize, weakref.ref, type(threading.Lock()), type(threading.RLock()))


def _drained(value):
    """A one-pass result as the items it yields, so that two of them can be compared."""
    if isinstance(value, (zip, map, filter, enumerate, reversed)):
        items = list(itertools.islice(value, _ITEM_CAP + 1))
        if len(items) > _ITEM_CAP:
            raise Incomparable(f"the result yields more than {_ITEM_CAP} items")
        return _Drained(type(value).__name__, items)
    return value


class _Drained(tuple):
    def __new__(cls, kind, items):
        return super().__new__(cls, (kind, *items))


def canon(v, path: tuple = ()):
    """v as nested tuples of primitives, type included: two values are the same exactly when these are equal."""
    if v is None or type(v) in (bool, int, str, bytes):
        return (type(v).__name__, v)
    if type(v) in (float, complex):
        return (type(v).__name__, repr(v))
    if id(v) in path:
        return ("cycle", path.index(id(v)))
    if len(path) > 100:   # expression trees are deep; cycles are caught above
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
        if isinstance(v, (np.bool_, np.integer, np.str_)):
            return rec(v.item())   # np.False_ and False are the same answer
        if isinstance(v, np.generic):
            return (name, str(v.dtype), rec(v.item()) if v.dtype.kind not in "Mm" else str(v))
        if isinstance(v, np.dtype):
            return (name, str(v))
    if mod == "numpy":   # a generator is its state: the same draws follow from the same one
        import numpy as np
        if isinstance(v, np.random.RandomState):
            return (name, rec(v.get_state()))
        if isinstance(v, np.random.Generator):
            return (name, rec(v.bit_generator.state))
    if mod == "pandas":
        import pandas as pd
        if isinstance(v, pd.DataFrame):
            return (name, rec(v.columns), rec(v.index), tuple(rec(v.iloc[:, i]) for i in range(v.shape[1])), rec(dict(v.attrs)))
        if isinstance(v, pd.MultiIndex):   # it has no single backing array
            return (name, tuple(rec(x) for x in v.tolist()), tuple(rec(x) for x in v.names),
                    tuple(rec(level.dtype) for level in v.levels))
        if isinstance(v, (pd.Series, pd.Index)):
            values = tuple(rec(x) for x in v.array.tolist()) if hasattr(v.array, "tolist") else tuple(rec(x) for x in v)
            labels = (rec(v.index), rec(v.name)) if isinstance(v, pd.Series) else tuple(rec(x) for x in v.names)
            return (name, rec(v.dtype), values, labels)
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
    if isinstance(v, _BOOKKEEPING):   # holds no data
        return (name,)
    if isinstance(v, BaseException):
        return (name, str(v))
    if isinstance(v, functools.partial):
        return (name, rec(v.func), rec(v.args), rec(v.keywords))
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
    if mod == "pandas":
        state.pop("_cache", None)   # filled on first use: two equal dtypes need not hold the same
    if state:
        return (name, rec(state))
    if getattr(v, "__dict__", None) == {} and type(v).__repr__ is object.__repr__:
        return (name,)   # an object of a Python class that holds nothing: its class is all there is to compare
    shown = repr(v)
    if " at 0x" in shown or " object at " in shown:
        raise Incomparable(f"cannot compare two {type(v).__name__} values")
    return (name, shown)


def _has_program(c) -> bool:
    """True when a canon value holds a query expression or a function: two that differ may still compute the same."""
    return isinstance(c, tuple) and (c[:1] == ("program",) or any(_has_program(x) for x in c))


def _rows_reordered(a, b) -> bool:
    """Two Polars frames with the same columns and the same rows in another order. Polars does not promise an order after
    a group-by or a join, and it can change with the load on the machine, so this alone is not a difference."""
    frame = "polars.dataframe.frame.DataFrame"
    if not (a[:1] == b[:1] == (frame,) and a[1] == b[1]):
        return False
    rows = [sorted(map(repr, zip(*(column[1] for column in side[2])))) for side in (a, b)]
    return rows[0] == rows[1]


def _code(code: types.CodeType):
    return (code.co_code, tuple(_code(c) if isinstance(c, types.CodeType) else repr(c) for c in code.co_consts), code.co_names)


# --- finding the function ----------------------------------------------------------------------------------------------

def _inner(obj, name: str):
    """The function called `name` behind any decorators. One that does not say what it wraps (no functools.wraps)
    still holds it in its closure; only a single match is trusted."""
    obj = inspect.unwrap(obj)
    seen, todo, found = set(), [obj], []
    while todo and len(seen) < 50:
        fn = todo.pop(0)
        if not isinstance(fn, types.FunctionType) or fn in seen:
            continue
        seen.add(fn)
        if fn.__code__.co_name == name:
            found.append(fn)
            continue
        for cell in fn.__closure__ or ():
            try:
                todo.append(inspect.unwrap(cell.cell_contents) if callable(cell.cell_contents) else None)
            except ValueError:   # an empty cell
                pass
    return found[0] if len(found) == 1 else obj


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
    target = _inner(raw.__func__ if isinstance(raw, (staticmethod, classmethod)) else raw, parts[-1])
    if not isinstance(target, types.FunctionType) or target.__code__.co_name != parts[-1]:
        raise RuntimeError(f"{function} is not a plain function or method (a decorator replaced it)")
    return owner, target


def _dead_ref():
    class Gone:
        pass

    return weakref.ref(Gone())


def _restore(obj, state):
    obj.__dict__.update(state)


def _dumps(obj) -> bytes:
    try:
        import cloudpickle
        base = cloudpickle.Pickler
    except ImportError:
        base = pickle.Pickler

    class Saver(base):
        def reducer_override(self, o):
            cls = type(o)
            if cls is weakref.ReferenceType:
                return (_dead_ref, ())
            if isinstance(o, types.ModuleType) and base is pickle.Pickler:
                return (importlib.import_module, (o.__name__,))
            # pickle looks up __setstate__ on the empty new object, which a __getattr__ class can recurse on
            if (not isinstance(o, type) and "__getattr__" in dir(cls) and not hasattr(cls, "__setstate__")
                    and isinstance(getattr(o, "__dict__", None), dict) and cls.__reduce__ is object.__reduce__
                    and not isinstance(o, (dict, list, set, tuple))):
                return (object.__new__, (cls,), dict(o.__dict__), None, None, _restore)
            parent = getattr(super(), "reducer_override", None)
            return parent(o) if parent else NotImplemented

    out = io.BytesIO()
    Saver(out).dump(obj)
    return out.getvalue()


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


_recorder: _Recorder | None = None


def _install(cfg: dict) -> None:
    owner, target = _resolve(cfg["module"], cfg["function"], Path(cfg["tree"]))
    original = types.FunctionType(target.__code__, target.__globals__, target.__name__, target.__defaults__, target.__closure__)
    original.__kwdefaults__ = target.__kwdefaults__
    global _recorder
    if _recorder is None:
        _recorder = _Recorder(cfg["out"], original)
    _recorder.original = original
    target.__globals__["__fixwitness_record__"] = _recorder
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


def pytest_runtest_setup(item):
    """Wrap again when a test has removed or reloaded the module, which leaves a new, unwrapped function."""
    cfg = json.loads(os.environ.get(ENV) or "null")
    module = sys.modules.get(cfg["module"]) if cfg else None
    if module is None or _recorder is None:
        return
    target = module
    for part in cfg["function"].split("."):
        target = getattr(target, part, None)
    target = _inner(getattr(target, "__func__", target), cfg["function"].split(".")[-1]) if callable(target) else None
    if isinstance(target, types.FunctionType) and "__fixwitness_record__" not in target.__code__.co_names:
        try:
            _install(cfg)
        except Exception:
            pass   # the calls already recorded still count


def pytest_configure(config):
    cfg = json.loads(os.environ[ENV])
    try:
        _install(cfg)
    except Exception as exc:
        Path(cfg["out"]).write_bytes(pickle.dumps({"setup_error": f"{type(exc).__name__}: {exc}"}))
        import pytest
        pytest.exit("fixwitness: could not wrap the function", returncode=3)


# --- edge values on the tests' own calls -------------------------------------------------------------------------------

_VARIED_CALLS = 20   # recorded calls that edge values are put into


def _edges(value) -> list:
    """Smaller copies of a collection, and copies with a missing value in it: what tests tend not to pass."""
    kind = type(value).__module__.split(".")[0]
    if type(value) is list:
        return [[], value[:1], [None, *value[1:]]] if value else []
    if kind == "numpy":
        import numpy as np
        if type(value) is not np.ndarray or not value.ndim or not value.size:
            return []
        out = [value[:0], value[:1]]
        missing = [float("nan")] if value.dtype.kind in "fO" else []
        if value.dtype.kind == "O" and "pandas" in sys.modules:
            missing.append(sys.modules["pandas"].NA)
        for hole in missing:
            copy = value.copy()
            copy.flat[0] = hole
            out.append(copy)
        return out
    if kind == "pandas" and type(value).__name__ in ("Series", "DataFrame"):
        if not len(value):
            return []
        holed = value.copy()
        holed.iloc[0] = None
        return [value.iloc[:0], value.iloc[:1], holed]
    if kind == "pyarrow" and type(value).__name__ in ("ChunkedArray", "Table") or kind == "pyarrow" and hasattr(value, "slice"):
        return [value.slice(0, 0), value.slice(0, 1)] if len(value) > 1 else []
    if kind == "polars" and type(value).__name__ in ("Series", "DataFrame"):
        return [value.head(0), value.head(1)] if len(value) > 1 else []
    return []


def _varied(blob: bytes, tree: str):
    """The calls made from one recorded call by changing one argument, or one attribute of a repository object among
    the arguments. Each is loaded afresh, and both sides list them in the same order."""
    root = str(Path(tree).resolve()) + os.sep

    def places(args, kwargs):
        for holder, keys in ((args, range(len(args))), (kwargs, sorted(kwargs))):
            for key in keys:
                value = holder[key]
                yield holder, key, value
                module = sys.modules.get(type(value).__module__)
                if str(getattr(module, "__file__", "") or "").startswith(root):
                    for name in sorted(getattr(value, "__dict__", {})):
                        yield value.__dict__, name, value.__dict__[name]

    def load():
        args, kwargs = pickle.loads(blob)
        return list(args), kwargs

    args, kwargs = load()
    for place, (_, _, value) in enumerate(places(args, kwargs)):
        try:
            count = len(_edges(value))
        except Exception:
            continue
        for pick in range(count):
            args, kwargs = load()
            holder, key, value = list(places(args, kwargs))[place]
            try:
                holder[key] = _edges(value)[pick]
            except Exception:
                continue
            yield args, kwargs


# --- replaying (one process per side) --------------------------------------------------------------------------------

def _identifiers(tree: str) -> set[str]:
    out: set[str] = set()
    for folder, dirs, files in os.walk(tree):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("venv", "node_modules", "site-packages")]
        for f in files:
            if f.endswith(".py"):
                out.update(re.findall(r"[A-Za-z_]\w*", Path(folder, f).read_text(encoding="utf-8", errors="ignore")))
    return out


def _foreign_state(values: tuple, tree: str, added: set[str]) -> str | None:
    """An attribute only the new code names, on an object of one of the repository's classes.

    The tests run the new code, so an object they build carries what the new code sets; the old code could not have
    made it, and what it does with it says nothing about the edit."""
    root = str(Path(tree).resolve())
    for v in values:
        module = sys.modules.get(type(v).__module__)
        if not str(getattr(module, "__file__", "") or "").startswith(root + os.sep):
            continue
        for name in getattr(v, "__dict__", {}):
            if name in added:
                return f"{type(v).__name__}.{name}"
    return None


def _replay(cfg: dict) -> None:
    _, fn = _resolve(cfg["module"], cfg["function"], Path(cfg["tree"]))
    if cfg.get("other"):
        blobs = pickle.loads(Path(cfg["calls"]).read_bytes())
        Path(cfg["out"]).write_bytes(pickle.dumps(_blind(fn, cfg["function"], cfg["other"], blobs)))
        return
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

    added = _identifiers(cfg["newer"]) - _identifiers(cfg["tree"]) if cfg["newer"] != cfg["tree"] else set()
    results = []
    blobs = pickle.loads(Path(cfg["calls"]).read_bytes())

    def calls():
        if not cfg.get("vary"):
            for blob in blobs:
                yield lambda blob=blob: pickle.loads(blob)
            return
        for blob in blobs[:_VARIED_CALLS]:
            try:
                for n, _ in enumerate(_varied(blob, cfg["tree"])):
                    yield lambda blob=blob, n=n: next(itertools.islice(_varied(blob, cfg["tree"]), n, None))
            except Exception:
                continue

    for load in calls():
        entry: dict = {}
        try:
            args, kwargs = load()
            before = canon((args, kwargs))
            foreign = _foreign_state((*args, *kwargs.values()), cfg["tree"], added)
            if foreign:
                raise Incomparable(f"a recorded object has state this version of the code does not have: {foreign}")
            try:
                inspect.signature(fn).bind(*args, **kwargs)
            except TypeError:
                entry = {"skip": "signature"}
            else:
                ran.clear()
                sys.settrace(trace)
                try:
                    value = _drained(fn(*args, **kwargs))
                    outcome = None
                except Incomparable:
                    raise
                except Exception as exc:
                    outcome = ("raised", type(exc).__name__)
                finally:
                    sys.settrace(None)
                lines = sorted(ran)
                entry = {"raised": outcome is not None, "lines": lines,
                         "result": outcome or canon(value), "after": _changed_to(before, canon((args, kwargs))),
                         "shown": _short(value) if outcome is None else f"raised {outcome[1]}",
                         "call": _show(*load())}
        except Exception as exc:
            entry = {"skip": "not_comparable", "why": f"{type(exc).__name__}: {exc}"[:300]}
        results.append(entry)
        Path(cfg["out"]).write_bytes(pickle.dumps(results))


def _blind(fn, function: str, other_file: str, blobs: list) -> list[str]:
    """Changed parts of `fn` that no recorded call can see: broken on purpose, every call still gives the same
    result and leaves its arguments the same. A broken version that raises on every call says nothing either way."""
    from . import hardsame
    parsed = hardsame._parsed(fn)
    other = _find_node(ast.parse(Path(other_file).read_text(encoding="utf-8")), function.split("."))
    if parsed is None or other is None:
        return ["the changed code could not be read back"]

    def run(blob):
        args, kwargs = pickle.loads(blob)
        value = _drained(fn(*args, **kwargs))
        return canon(value), canon((args, kwargs))

    base = []
    for blob in blobs:
        try:
            base.append((blob, run(blob)))
        except Exception:
            pass
    blind, original, started = hardsame.moved(parsed[1], other), fn.__code__, time.monotonic()
    for label, index, make in hardsame._mutations(parsed[1], other, True)[:hardsame.MUTANTS]:
        code = hardsame._mutant_code(parsed, fn, index, make)
        if code is None:
            continue
        if time.monotonic() - started > hardsame.BUDGET:
            blind.append(f"{label} (not tested within the time limit)")
            break
        fn.__code__ = code
        ran = raised = False
        try:
            for blob, expected in base:
                try:
                    got = run(blob)
                except Exception:
                    raised = True
                    continue
                ran = True
                if got != expected:
                    break
            else:
                if ran and not raised:
                    blind.append(label)
        finally:
            fn.__code__ = original
    return blind


def _changed_to(before, after):
    """What a call turned its arguments into, or None when it left them alone. The two sides can load one recorded
    argument differently (an object that holds functions has each side's own), which is not something the call did."""
    return None if after == before else after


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
    """The definition that runs under a name: the last one, not an `@overload` stub or a property's setter."""
    body, node = tree.body, None
    for part in parts:
        found = [n for n in body if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name == part]
        main = [n for n in found if not any(ast.unparse(d).split(".")[-1] in ("overload", "setter", "deleter")
                                            for d in n.decorator_list)]
        if not found:
            return None
        node = (main or found)[-1]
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
                    if len(parts) > 1:
                        yield from find(k, parts[1:])
                    else:
                        yield k
        found = list(find(code, function.split(".")))
        # the code object that starts where the chosen definition does; an earlier overload has the same name
        return start, lines, executable(next((c for c in found if c.co_firstlineno == start), found[-1]))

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


def _all_test_files(root: Path) -> list[str]:
    return [f for f in _git(root, "ls-files", "*.py").splitlines() if _is_test_file(f) and Path(f).name != "conftest.py" and (root / f).is_file()]


def _test_dirs(files: list[str], target: str) -> list[str]:
    """The test folders of the project the target file belongs to; test files outside any such folder as they are.
    Folders, not the whole configured suite: `--doctest-modules` there would also import and run every source module."""
    out = []
    for f in files:
        parts = Path(f).parts
        i = next((i for i, part in enumerate(parts[:-1]) if part in ("test", "tests")), None)
        out.append(f if i is None else Path(*parts[:i + 1]).as_posix())
    out = list(dict.fromkeys(out))
    # beside a top-level tests folder, another top-level directory is a separate project with its own conftest options
    package = Path(target).parts[1 if Path(target).parts[0] == "src" else 0]
    own = [d for d in out if d in ("test", "tests") or package in Path(d).parts]
    return own if any(d in ("test", "tests") for d in own) else out


def _test_files(root: Path, function: str, module: str) -> list[str]:
    tracked = _all_test_files(root)
    words = [function.split(".")[-1], module.split(".")[-1]]
    if len(function.split(".")) == 2:
        words = [function.split(".")[0], *words]
    for word in words:
        hit = [f for f in tracked if word in (root / f).read_text(encoding="utf-8", errors="ignore")]
        if hit:
            return hit
    return tracked


def _tree_with_base_tests(root: Path, base: str, out: Path) -> Path:
    """The tree to record in so that only tests from `base` run: `root` itself when no test path changed, otherwise a
    copy of it with the changed tests put back and the added ones left out."""
    diff = _git(root, "diff", "--name-status", "--no-renames", "-z", base, "--").split("\0")
    changed = {name: status for status, name in zip(diff[::2], diff[1::2])}
    for name in _git(root, "ls-files", "--others", "--exclude-standard", "-z").split("\0"):
        if name:
            changed[name] = "A"
    changed = {name: status for name, status in changed.items() if _is_test_file(name)}
    if not changed:
        return root
    for name in _git(root, "ls-files", "-co", "--exclude-standard", "-z").split("\0"):
        source = root / name
        if name and source.is_file() and changed.get(name) != "A":
            (out / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, out / name)
    for name, status in changed.items():
        if status != "A":
            (out / name).parent.mkdir(parents=True, exist_ok=True)
            (out / name).write_bytes(subprocess.run(["git", "-C", str(root), "show", f"{base}:{name}"],
                                                    capture_output=True, check=True).stdout)
    _git(out, "init", "-q")
    _git(out, "add", "-A")
    return out


def _on_edge_values(side, old_root: Path, root: Path, old_lines: list, new_lines: list) -> dict | None:
    """A difference on a varied call. Only calls both versions answer count: a varied call may be one the function was
    never meant to take, so an error from it says little."""
    def run(tag):
        pair = (side(old_root, old_lines, f"old_{tag}", True)[0] or [], side(root, new_lines, f"new_{tag}", True)[0] or [])
        answered = [not (a.get("skip") or b.get("skip") or a["raised"] or b["raised"]) for a, b in zip(*pair)]
        return tuple([entry if ok else {"skip": "not_comparable"} for entry, ok in zip(entries, answered)]
                     for entries in pair)

    old, new = run("edge")
    if not compare(old, new)["differ"]:
        return None
    again = [run(f"edge{k}") for k in range(_RERUNS)]
    differ = compare(old, new, again)["differ"]
    return differ[0] if differ else None


def check(target: str, base: str = "HEAD", tests: str | None = None, timeout: float = 300.0,
          budget: float = 600.0, base_tests: bool = False) -> dict:
    """status SAME, DIFFERS or UNVERIFIED for `file.py:function`, from the calls the repository's tests make.

    With no `tests` given, the test files that name the function run first. When their calls do not reach a verdict,
    the whole test suite runs: a helper is often called only through the public functions that other tests use.
    Every run stops at `timeout` seconds and all of them together at `budget`. With `base_tests`, tests the edit added
    or changed do not run."""
    deadline = time.monotonic() + budget
    got = _check(target, base, tests, timeout, deadline, base_tests=base_tests)
    if tests is None and got.pop("narrow", False) and got["status"] == "UNVERIFIED" and time.monotonic() < deadline:
        wide = _check(target, base, None, timeout, deadline, whole=True, base_tests=base_tests)
        wide.pop("narrow", None)
        # say why the run that got furthest fell short: the narrow one, unless it never got the function called
        reached = got["reason"].startswith("no test called") and not wide["reason"].startswith("the tests did not start")
        got = wide if wide["status"] != "UNVERIFIED" or reached else got
    got.pop("narrow", None)
    return got


def _check(target: str, base: str, tests: str | None, timeout: float, deadline: float, whole: bool = False,
           base_tests: bool = False) -> dict:
    def left() -> float:
        return max(1.0, min(timeout, deadline - time.monotonic()))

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
        tree = root
        if base_tests:
            try:
                (Path(tmp) / "record").mkdir()
                tree = _tree_with_base_tests(root, base, Path(tmp) / "record")
            except (subprocess.CalledProcessError, OSError) as exc:
                return _unverified(f"could not set up the tests from {base}: {exc}"[:300])
        named = _test_files(tree, function, module)
        every = _all_test_files(tree)
        files = [tests] if tests else _test_dirs(every, rel) if whole else named
        if not every and not tests:
            return _unverified("the repository has no Python test files")
        here = str(Path(__file__).resolve().parents[2])

        def env_for(tree: Path) -> dict:
            paths = [str(p) for p in (tree / "src", tree) if p.is_dir()] + [here, os.environ.get("PYTHONPATH", "")]
            return {**os.environ, "PYTHONPATH": os.pathsep.join(p for p in paths if p), "PYTHONHASHSEED": "0"}

        recorded = Path(tmp, "calls.pkl")
        cfg = {"module": module, "function": function, "tree": str(tree), "out": str(recorded)}
        cmd = [sys.executable, "-m", "pytest", "-p", "fixwitness.equiv.fromtests", "-p", "no:cacheprovider", "-q",
               "--continue-on-collection-errors", *files]
        if importlib.util.find_spec("xdist"):
            cmd += ["-n", "0"]   # one process: workers would overwrite each other's record of the calls
        timed_out, log, code = False, "", 0
        try:
            run = subprocess.run(cmd, cwd=tree, env={**env_for(tree), ENV: json.dumps(cfg)}, capture_output=True,
                                 text=True, timeout=left())
            log, code = run.stdout + run.stderr, run.returncode
        except subprocess.TimeoutExpired:
            timed_out = True
        try:
            record = pickle.loads(recorded.read_bytes())
        except (OSError, pickle.PickleError, EOFError):
            return _unverified("the tests did not start: " + " | ".join(log.strip().splitlines()[-3:])[-300:])
        narrow = not whole and not tests and set(named) != set(every)
        if "setup_error" in record:
            return _unverified(record["setup_error"])
        if not record["calls"] and not timed_out and code in (2, 3, 4):   # pytest itself failed, not a test
            return _unverified("the tests did not start: " + " | ".join(log.strip().splitlines()[-3:])[-300:])
        if not record["blobs"]:
            why = f" (arguments could not be saved: {record['why']})" if record["not_copyable"] else ""
            return _unverified("no test called the function" + (" before the time limit" if timed_out else "") + why
                               if not record["calls"] else f"no call could be recorded{why}", narrow=narrow)
        calls = Path(tmp, "blobs.pkl")
        calls.write_bytes(pickle.dumps(record["blobs"]))

        def side(tree: Path, lines: list[int], tag: str, vary: bool = False):
            out = Path(tmp, f"{tag}.pkl")
            job = {"module": module, "function": function, "tree": str(tree), "newer": str(root), "calls": str(calls), "lines": lines, "out": str(out), "vary": vary}
            try:
                run = subprocess.run([sys.executable, "-m", "fixwitness.equiv.fromtests", json.dumps(job)], cwd=tree,
                                     env=env_for(tree), capture_output=True, text=True, timeout=left())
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
        cut = len(record["blobs"]) - min(len(old), len(new))
        stats = compare(old, new)
        if stats["differ"]:   # do the two sides each agree with themselves? Clocks, random ids and hash order do not
            again = [(side(old_root, old_lines, f"old{k}")[0] or [], side(root, new_lines, f"new{k}")[0] or [])
                     for k in range(_RERUNS)]
            stats = compare(old, new, again)
        if cut:   # a call that was not replayed could be the one that differs
            stats["not_comparable"] += cut
            stats["why"] = f"the replay hit the time limit with {cut} calls left"
        stats.update(changed=len(old_lines) + len(new_lines), not_copyable=record["not_copyable"], why=record["why"] or stats["why"])
        out = verdict(stats, timed_out)
        if out["status"] != "DIFFERS":
            found = _on_edge_values(side, old_root, root, old_lines, new_lines)
            if found:
                return {**verdict({**stats, "differ": [found]}, timed_out),
                        "reason": "old and new give different results when an edge value is put into a call your tests make"}
        if out["status"] == "SAME":   # the changed lines ran; could these calls have shown a difference?
            blind = []
            for tree, other, tag in ((root, old_root / rel, "new"), (old_root, root / rel, "old")):
                result = Path(tmp, f"blind_{tag}.pkl")
                job = {"module": module, "function": function, "tree": str(tree), "newer": str(root), "calls": str(calls),
                       "other": str(other), "out": str(result)}
                try:
                    subprocess.run([sys.executable, "-m", "fixwitness.equiv.fromtests", json.dumps(job)], cwd=tree,
                                   env=env_for(tree), capture_output=True, text=True, timeout=left())
                    blind += [f"{label} ({tag} code)" for label in pickle.loads(result.read_bytes())]
                except (subprocess.TimeoutExpired, OSError, pickle.PickleError, EOFError):
                    blind.append(f"the {tag} code could not be tested within the time limit")
            if blind:
                out = _unverified(f"no difference on {out['calls']} calls your tests make, but they cannot tell: breaking "
                                  f"{'; '.join(blind[:3])}{' and more' if len(blind) > 3 else ''} changes no result",
                                  blind=blind)
            else:   # tests show what they pass: an edit for other values looks exactly like no edit
                return _unverified(f"no difference on {out['calls']} calls your tests make, and every changed line ran; that does not "
                                   "show the versions are the same, since your tests may never pass a value they treat differently",
                                   calls=out["calls"])
    if out["status"] == "UNVERIFIED":
        out["narrow"] = narrow
    return out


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
            if a["after"] == b["after"] and _rows_reordered(a["result"], b["result"]):
                stats["not_comparable"] += 1
                stats["why"] = "the same rows in another order, which Polars does not promise either way"
                continue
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
        why = (f"{missed} changed lines never ran on any call your tests make" if stats["changed"] else
               "the function's own code did not change, so no changed line shows what these calls exercised")
        return _unverified(f"{why}: {detail}")
    if stats["not_copyable"] or stats["not_comparable"] or stats["unstable"]:
        return _unverified(f"some calls could not be compared: {detail}")
    return {"status": "SAME", "calls": n, "reason": f"no difference on {n} calls your tests make; every changed line ran"}


if __name__ == "__main__":
    _replay(json.loads(sys.argv[1]))
