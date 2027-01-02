"""Functions and properties that take plain values, not dataframes: compare what old and new return.

Used only when the source says so: every parameter of a top-level function is annotated with a plain type
(object, int, str, dict, ...), or the target is `Class.property` / `Class.method` taking only `self` on a class that
builds with its defaults. Values are made fresh for every call, so two NaNs are never the same object."""

from __future__ import annotations

import ast
import functools
import inspect
import itertools
import math
import random
import types

from . import fromtests

_NAN = lambda: float("nan")  # noqa: E731
_POOL = {
    "NoneType": [lambda: None],
    "bool": [lambda: True, lambda: False],
    "int": [lambda: 0, lambda: 1, lambda: -1, lambda: 7],
    "float": [lambda: 0.0, lambda: 2.5, lambda: -1.0, _NAN, lambda: float("inf")],
    "str": [lambda: "", lambda: "a", lambda: "A", lambda: " a ", lambda: "1"],
    "list": [lambda: [], lambda: [1], lambda: [1, _NAN()], lambda: [2, 1], lambda: [{"a": _NAN()}],
             # records: rows that agree on their keys, rows that do not, and the same keys in another order
             lambda: [{"a": 1}, {"a": 2}], lambda: [{"a": 1}, {"a": 2, "b": 3}], lambda: [{"a": 1, "b": 2}, {"a": 3}],
             lambda: [{"a": 1, "b": 2}, {"b": 4, "a": 3}]],
    "tuple": [lambda: (), lambda: (1, _NAN())],
    "dict": [lambda: {}, lambda: {"a": 1}, lambda: {"a": _NAN()}, lambda: {"a": 2}, lambda: {"b": 1},
             lambda: {"a": 1, "b": _NAN()}, lambda: {"a": {"b": _NAN()}}, lambda: {"a": [_NAN()]}],
}
def _row(**fields):
    from pyspark.sql import Row
    return Row(**fields)


# PySpark rows as they come out of collect(): arrays are lists, maps dicts, structs nested rows
_POOL["Row"] = [lambda: _row(a=1.0), lambda: _row(a=_NAN()), lambda: _row(a=2.0), lambda: _row(a=[_NAN()]),
                lambda: _row(a={"k": _NAN()}), lambda: _row(a=_row(b=_NAN())), lambda: _row(a=[1.0]),
                lambda: _row(a="x", b=1), lambda: _row(a=None)]
def _spark_types():
    """Spark data types that differ in one place at a time: element type, field name, nullability, metadata."""
    from pyspark.sql import types as t
    def struct(name="a", kind=None, nullable=True, metadata=None):
        return t.StructType([t.StructField(name, kind or t.IntegerType(), nullable, metadata or {})])
    plain = [t.IntegerType, t.StringType, t.DoubleType, lambda: t.DecimalType(10, 2), lambda: t.DecimalType(12, 2)]
    nested = [struct, lambda: struct(metadata={"m": 1}), lambda: struct(metadata={"m": 2}), lambda: struct(name="b"),
              lambda: struct(nullable=False), lambda: struct(kind=t.StringType())]
    wrapped = [lambda f=f: t.ArrayType(f()) for f in [t.IntegerType, t.StringType, *nested]]
    return plain + nested + wrapped + [lambda f=f: struct(kind=t.ArrayType(f())) for f in nested]


_ANY = ("NoneType", "bool", "int", "float", "str", "list", "tuple", "dict")
_PLAIN = {"object": _ANY, "Any": _ANY, "int": ("int",), "float": ("float", "int"), "str": ("str",), "bool": ("bool",),
          "dict": ("dict",), "Dict": ("dict",), "list": ("list",), "List": ("list",), "tuple": ("tuple",),
          "Tuple": ("tuple",), "None": ("NoneType",), "Row": ("Row",)}


def _kinds(node) -> tuple | None:
    """The value kinds an annotation allows, or None when it is not plainly a value."""
    if node is None:
        return None
    if isinstance(node, ast.Constant):
        if node.value is None:
            return ("NoneType",)
        if isinstance(node.value, str):
            try:
                return _kinds(ast.parse(node.value, mode="eval").body)
            except SyntaxError:
                return None
        return None
    if isinstance(node, (ast.Name, ast.Attribute)):
        return _PLAIN.get(node.id if isinstance(node, ast.Name) else node.attr)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        left, right = _kinds(node.left), _kinds(node.right)
        return None if left is None or right is None else tuple(dict.fromkeys(left + right))
    if isinstance(node, ast.Subscript):
        base = node.value.id if isinstance(node.value, ast.Name) else getattr(node.value, "attr", "")
        if base == "Optional":
            inner = _kinds(node.slice)
            return None if inner is None else tuple(dict.fromkeys(inner + ("NoneType",)))
        return _PLAIN.get(base) if base in ("dict", "Dict", "list", "List", "tuple", "Tuple") else None
    return None


def _is_data_type(fn, param: str) -> bool:
    """The body asks the parameter for its Spark type name, so it is a data type."""
    return any(isinstance(n, ast.Attribute) and n.attr == "typeName" and isinstance(n.value, ast.Name)
               and n.value.id == param for n in ast.walk(fn))


def target_of(source: str, name: str) -> list | None:
    """[kinds per parameter] when `name` is a plain-value target of this file, else None."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    if "." in name:
        cls_name, attr = name.split(".", 1)
        cls = next((n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls_name), None)
        fn = next((n for n in (cls.body if cls else []) if isinstance(n, ast.FunctionDef) and n.name == attr), None)
        if fn is None:
            return None
        a = fn.args
        if attr == "__init__":   # built with every default: what the object then holds can be compared
            required = len(a.posonlyargs + a.args) - len(a.defaults) - 1
            return [] if required == 0 and all(d is not None for d in a.kw_defaults) and a.defaults else None
        only_self = len(a.posonlyargs + a.args) == 1 and not (a.vararg or a.kwarg or a.kwonlyargs)
        return [] if only_self and not _fits(fn) else None
    fn = next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name), None)
    if fn is None or any(getattr(d, "attr", getattr(d, "id", "")) != "no_type_check" for d in fn.decorator_list):
        return None
    a = fn.args
    params = a.posonlyargs + a.args
    if not params or a.vararg or a.kwarg or any(d is None for d in a.kw_defaults):
        return None
    kinds = [("DataType",) if p.annotation is None and _is_data_type(fn, p.arg) else _kinds(p.annotation)
             for p in params]
    return None if any(k is None for k in kinds) else kinds


def _fits(fn) -> bool:
    return fn.name in ("fit", "fit_transform", "transform", "predict")


class _Held(tuple):
    """A library value in comparable form. `shown` is for messages and takes no part in the comparison."""
    shown = ""


def canon(value, seen: tuple = ()):
    """A comparable form of a result: NaN equals NaN, and objects are their type and attributes, never an address.

    Raises Incomparable when some part cannot be read. A part left out would let two different results compare equal."""
    library = type(value).__module__.split(".")[0]
    if library == "numpy" and type(value).__name__.startswith(("bool", "int", "uint", "str_")):
        value = value.item()   # np.False_ and False are the same answer
    if value is None or isinstance(value, (bool, int, str, bytes)):
        return (type(value).__name__, value)
    if isinstance(value, float):
        return ("float", "nan" if math.isnan(value) else value)
    if library in ("numpy", "pandas", "polars", "pyarrow") and not isinstance(value, type) and not callable(value):
        held = _Held((type(value).__name__, fromtests.canon(value)))
        held.shown = repr(value)[:400]
        return held
    if id(value) in seen:
        return ("cycle", seen.index(id(value)))
    if len(seen) > 100:
        raise fromtests.Incomparable("nested too deeply")
    seen = (*seen, id(value))
    if isinstance(value, (list, tuple)):
        return (type(value).__name__, tuple(canon(v, seen) for v in value))
    if isinstance(value, dict):
        return ("dict", tuple((repr(k), canon(v, seen)) for k, v in value.items()))
    if isinstance(value, (set, frozenset)):
        return ("set", tuple(sorted((canon(v, seen) for v in value), key=repr)))
    if isinstance(value, type):
        return ("callable", value.__qualname__)
    if isinstance(value, (types.FunctionType, types.MethodType)):
        return ("callable", value.__qualname__, fromtests.canon(value))
    if callable(value) and hasattr(value, "__qualname__"):
        return ("callable", value.__qualname__)
    state = dict(getattr(value, "__dict__", None) or {})
    for cls in type(value).__mro__:
        slots = cls.__dict__.get("__slots__", ())
        for slot in (slots,) if isinstance(slots, str) else slots:
            if slot not in ("__dict__", "__weakref__") and hasattr(value, slot):
                state[slot] = getattr(value, slot)
    if state:
        return (type(value).__name__, canon(dict(sorted(state.items())), seen))   # not the order they were set in
    if type(value).__repr__ is object.__repr__ and getattr(value, "__dict__", None) == {}:
        return (type(value).__name__, "")   # holds nothing: its class is all there is to compare
    text = repr(value)
    if " at 0x" in text or " object at " in text:
        raise fromtests.Incomparable(f"cannot compare two {type(value).__name__} values")
    return (type(value).__name__, text)


def _across(value, depth: int = 0):
    """A result of a pandas or a Polars function without the library in it: a frame or a column by its names and
    values, so the two can be compared."""
    if depth <= 4 and isinstance(value, (list, tuple)):
        return type(value)(_across(v, depth + 1) for v in value) if type(value) in (list, tuple) else value
    if depth <= 4 and isinstance(value, dict):
        return {k: _across(v, depth + 1) for k, v in value.items()}
    if type(value).__module__.split(".")[0] in ("pandas", "polars"):
        from .moves import _plain
        return _plain(value, 0)
    return value


def _outcome(fn, args, across: bool = False) -> tuple:
    try:
        result = fromtests._drained(fn(*args))
        if across:
            result = _across(result)
    except fromtests.Incomparable:
        raise
    except Exception as exc:
        # between two libraries the kind of error is each one's own: what counts is that the call fails
        return ("raises", "an error" if across else type(exc).__name__)
    if across:
        return ("returns", canon(result))
    return ("returns", canon(result), canon(args))   # what the call did to its arguments is behaviour too


def _show(outcome) -> str:
    def plain(c):
        if isinstance(c, _Held):
            return c.shown
        tag, body = c[0], c[1]
        if tag == "dict":
            return "{" + ", ".join(f"{k}: {plain(v)}" for k, v in body) + "}"
        if tag in ("list", "tuple"):
            return "[" + ", ".join(plain(v) for v in body) + "]"
        if isinstance(body, tuple) and len(body) == 2:
            return f"{tag}({plain(body)})"
        return str(body) if tag == "float" else repr(body)

    return f"raises {outcome[1]}" if outcome[0] == "raises" else plain(outcome[1])


def _written(*fns) -> dict:
    """The text and whole numbers the two versions name: as literals, or as module constants they read. Code that looks
    for "cargo" never gets past that line on made-up text alone."""
    found: list = []

    def walk(code, scope):
        for const in code.co_consts:
            if isinstance(const, types.CodeType):
                walk(const, scope)
            else:
                found.extend(const if isinstance(const, (tuple, frozenset)) else [const])
        for name in code.co_names:
            value = scope.get(name)
            found.extend(value if isinstance(value, (tuple, list, set, frozenset)) and len(value) <= 20 else [value])

    for fn in fns:
        if hasattr(fn, "__code__"):
            walk(fn.__code__, fn.__globals__)
    doc = {getattr(fn, "__doc__", None) for fn in fns}
    text = sorted({v for v in found if type(v) is str and 0 < len(v) <= 40 and v not in doc})[:16]
    whole = sorted({v for v in found if type(v) is int and abs(v) < 2**31})[:12]
    joined = [f"{a} x" for a in text] + [f"x {a}" for a in text] + [f"{a} {b}" for a in text[:6] for b in text[:6]]
    return {"str": [lambda v=v: v for v in text + joined],
            "int": [lambda v=v: v for v in sorted({w + d for w in whole for d in (-1, 0, 1)})]}


def calls(kinds: list, n: int, seed: int = 1337, written: dict | None = None) -> list:
    """Argument factories. First every value against an equal copy of itself, then a seeded mix."""
    if any("DataType" in ks for ks in kinds) and "DataType" not in _POOL:
        _POOL["DataType"] = _spark_types()
    pools = [[f for k in ks for f in _POOL[k] + (written or {}).get(k, [])] for ks in kinds]
    if not pools:
        return [()]
    out = [tuple(pools[i][j % len(pools[i])] if i else f for i in range(len(pools)))
           for j, f in enumerate(pools[0])]
    if len(pools) > 1 and all(p == pools[0] for p in pools):
        out = [tuple(f for _ in pools) for f in pools[0]]
    total = math.prod(len(p) for p in pools)
    if total <= n:
        out += list(itertools.product(*pools))
    else:
        rnd = random.Random(seed)
        for _ in range(n):
            picked: list = []
            for p in pools:
                twins = [picked[j] for j in range(len(picked)) if pools[j] == p]
                # half the time the same value as an earlier parameter of the same type: equal pairs are the edge
                picked.append(rnd.choice(twins) if twins and rnd.random() < 0.5 else rnd.choice(p))
            out.append(tuple(picked))
    return out[:n]


def _column_probes() -> list:
    """Columns to call a returned function with: text with the usual edge cases, then all missing, then numbers."""
    try:
        import pandas as pd
    except ImportError:
        return []
    return [lambda: pd.Series(["a@gmail.com", "b@example.org", "one two  three", " x ", ""]),
            lambda: pd.Series(["a@gmail.com", None, "plain text"]),
            lambda: pd.Series([None, None], dtype="object"),
            lambda: pd.Series([1.0, 2.5, None])]


def _probe_returned(old_fn, new_fn, factories, across: bool):
    """When both versions return a function of one argument, call the two on sample columns. Only a difference is
    evidence: equal results on these columns say nothing about the functions, so None keeps them incomparable."""
    returned = []
    for fn in (old_fn, new_fn):
        try:
            value = fn(*[f() for f in factories])
            params = inspect.signature(value).parameters.values()
        except Exception:
            return None
        if not inspect.isfunction(value) or len([p for p in params if p.default is p.empty]) != 1:
            return None
        returned.append(value)
    probes = _column_probes()
    for i, probe in enumerate(probes):
        try:
            old, new, again = (_outcome(fn, [probe()], across) for fn in (returned[0], returned[1], returned[0]))
        except fromtests.Incomparable:
            continue
        # the last column is numbers: a text function failing on them in one version only is not worth reporting
        enough = old[0] == new[0] == "returns" if i == len(probes) - 1 else "returns" in (old[0], new[0])
        if old == again and old != new and enough:
            return ([probe()], old, new)
    return None


def compare(old_fn, new_fn, kinds: list, n: int = 0, across: bool = False) -> dict:
    """The result dict `equiv` reports."""
    from . import linecov
    tracer, changed = None, None
    if hasattr(old_fn, "__code__") and hasattr(new_fn, "__code__"):
        changed = linecov.changed_lines(old_fn, new_fn)
        if changed is not None and (any(changed[0].values()) or any(changed[1].values())):
            tracer = linecov.Tracer(old_fn, new_fn)
    ran, returned = 0, 0
    found, through_returned = None, False
    written = _written(old_fn, new_fn)
    if tracer is not None:
        tracer.__enter__()
    try:
        for factories in calls(kinds, max(n, 600), written=written):   # values are cheap: rows-per-frame counts do not apply
            sides = []
            for side, fn in (("old", old_fn), ("new", new_fn), ("old", old_fn)):
                if tracer is not None:
                    tracer.side = side
                sides.append(_outcome(fn, [f() for f in factories], across))
            old, new, again = sides
            if old != again:
                return {"verdict": "INCONCLUSIVE", "status": "UNSURE",
                        "reason": "the old code gave two different results for the same arguments"}
            if old != new and (fromtests._has_program(old) or fromtests._has_program(new)):
                probed = _probe_returned(old_fn, new_fn, factories, across)
                if probed is None:
                    raise fromtests.Incomparable("the results hold functions that are written differently")
                if found is None:
                    found, through_returned = probed, True
            ran += 1
            returned += new[0] == "returns"
            if old != new and found is None:
                found = ([f() for f in factories], old, new)
    except fromtests.Incomparable as exc:
        return {"verdict": "INCONCLUSIVE", "status": "UNSURE", "reason": f"the results cannot be compared: {exc}",
                "inputs_checked": ran, "adapter": "plain values", "record": None, "limits": []}
    finally:
        if tracer is not None:
            tracer.side = None
            tracer.__exit__()
    base = {"inputs_checked": ran, "adapter": "plain values", "record": None, "limits": []}
    if found:
        args, old, new = found
        rows = [[repr(a.jsonValue() if hasattr(a, "jsonValue") else a) for a in args]]   # a type's repr hides metadata
        return {**base, "verdict": "FAIL", "status": "FAIL_DIVERGENCE", "counterexample": {
            "input": {"columns": [f"argument {i + 1}" for i in range(len(args))], "rows": rows},
            "difference": {"kind": "value", "column": None, "before": None, "after": None,
                           "detail": ("the returned function, called on this column: " if through_returned else "") + _describe(old, new)}}}
    if not returned:
        return {"verdict": "INCONCLUSIVE", "status": "UNSURE",
                "reason": "both versions raised on every generated argument, so nothing was compared"}
    if tracer is not None:
        report = linecov.report(tracer, changed)
        hit = report["old"]["ran"] + report["new"]["ran"]
        total = report["old"]["changed"] + report["new"]["changed"]
        if total and not hit:
            return {"verdict": "INCONCLUSIVE", "status": "UNSURE",
                    "reason": f"no generated argument ran any of the {total} changed lines"}
        if total and hit < total:   # part of the change was never exercised: equal results say nothing about it
            return {**base, "verdict": "INCONCLUSIVE", "status": "UNSURE",
                    "reason": f"{total - hit} of {total} changed lines never ran on any generated argument"}
    return {**base, "verdict": "PASS", "status": "PASS", "proof": {"digest": _digest(old_fn, kinds, ran)}}


def _describe(old, new) -> str:
    """Two dicts are told apart by the keys that differ; anything else is shown whole."""
    if old[0] == new[0] == "returns" and old[1][0] == new[1][0] == "dict":
        a, b = dict(old[1][1]), dict(new[1][1])
        parts = [f"new key {k}: {_show(('returns', b[k]))}" for k in b if k not in a]
        parts += [f"key {k} is gone (was {_show(('returns', a[k]))})" for k in a if k not in b]
        parts += [f"key {k}: {_show(('returns', a[k]))} -> {_show(('returns', b[k]))}" for k in a if k in b and a[k] != b[k]]
        if parts:
            return "the returned dict differs: " + "; ".join(parts[:5])
    if old[:2] == new[:2]:
        return f"the results match but the arguments are left different: {_show(('returns', old[2]))} -> {_show(('returns', new[2]))}"
    return f"the old code {_verb(old)}; the new code {_verb(new)}"


def _verb(outcome) -> str:
    return _show(outcome) if outcome[0] == "raises" else f"returns {_show(outcome)}"


def _digest(fn, kinds, ran) -> str:
    import hashlib
    return hashlib.sha256(f"{getattr(fn, '__qualname__', '')}|{kinds}|{ran}".encode()).hexdigest()


def describe(value, depth: int = 0, seen: tuple = ()) -> str | None:
    """Everything an object holds, as text with no address in it, or None when some part cannot be described.
    Stricter than canon: a part that was cut short would let two different objects read the same."""
    if value is None or isinstance(value, (bool, int, float, str, bytes, complex)):
        return repr(value)
    if isinstance(value, type(math)):   # a module is named, not walked: its contents are the whole library
        return f"module {value.__name__}"
    if depth > 25 or id(value) in seen:
        return None
    seen = (*seen, id(value))

    def each(items):
        out = [describe(v, depth + 1, seen) for v in items]
        return None if any(v is None for v in out) else out

    if isinstance(value, (list, tuple, set, frozenset)):
        parts = each(value)
        if parts is None:
            return None
        if isinstance(value, (set, frozenset)):
            parts = sorted(parts)
        return f"{type(value).__name__}[{', '.join(parts)}]"
    if isinstance(value, dict):
        keys, items = each(value.keys()), each(value.values())
        if keys is None or items is None:
            return None
        return "{" + ", ".join(f"{k}: {v}" for k, v in zip(keys, items)) + "}"
    if isinstance(value, functools.partial):
        parts = each([value.func, value.args, value.keywords])
        return None if parts is None else f"partial({', '.join(parts)})"
    if isinstance(value, type) or callable(value) and hasattr(value, "__qualname__"):
        cells = getattr(value, "__closure__", None) or ()
        parts = each([c.cell_contents for c in cells])
        bound = getattr(value, "__self__", None)
        on = "" if bound is None or isinstance(bound, type(math)) else describe(bound, depth + 1, seen)
        return None if parts is None or on is None else f"{value.__qualname__}({', '.join(parts)}){on}"
    state = getattr(value, "__dict__", None)
    if state and type(value).__module__.split(".")[0] == "pandas":
        state = {k: v for k, v in state.items() if k != "_cache"}
    if state:
        inner = describe(dict(sorted(state.items())), depth + 1, seen)   # not the order they were set in
        return None if inner is None else f"{type(value).__name__}{inner}"
    text = repr(value)
    return None if " at 0x" in text else text
