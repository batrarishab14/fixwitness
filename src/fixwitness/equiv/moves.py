"""Inputs and result text for a check between two DataFrame libraries (pandas code moved to Polars).

The generator makes one table. A function being moved often takes something else: a list of records, an array, one
column, a single number or a point in time. The kind of each such parameter is read from the old function, and both
sides get the same value, built from the generated table.
"""
from __future__ import annotations

import ast
import contextvars
import inspect
import re
import textwrap
from datetime import timezone

_SHAPES: contextvars.ContextVar[dict] = contextvars.ContextVar("fixwitness_move_shapes", default={})

_SOURCE: contextvars.ContextVar = contextvars.ContextVar("fixwitness_move_source", default=None)

_SCALARS = {"int": "int", "float": "float", "str": "str", "bool": "bool"}
_FRAME_ATTRS = {"columns", "dtypes", "schema", "select", "with_columns", "groupby", "group_by", "merge", "join", "iterrows",
                "lazy", "collect", "filter", "assign", "loc", "iloc", "sort_values", "sort", "drop", "rename", "copy", "clone",
                "head", "empty", "is_empty", "shape", "set_index", "reset_index", "dropna", "fillna", "apply", "pipe",
                "to_dict", "to_dicts", "height", "width", "melt", "pivot", "agg", "describe", "values", "to_numpy"}


_RENAMED: contextvars.ContextVar[dict] = contextvars.ContextVar("fixwitness_move_renamed", default={})


def shapes() -> dict:
    return _SHAPES.get()


def set_shapes(found: dict, renamed: dict | None = None) -> None:
    _SHAPES.set(dict(found))
    _RENAMED.set(dict(renamed or {}))


def read_sides(old, new) -> tuple[dict, dict]:
    """(kinds by parameter name of either side, {new name: old name}). A parameter renamed in the new function is
    matched by its position and takes the old one's kind and value."""
    found = read_shapes(old)
    try:
        before, after = list(inspect.signature(old).parameters), list(inspect.signature(new).parameters)
    except (TypeError, ValueError):
        return found, {}
    renamed = {b: a for a, b in zip(before, after) if a != b and a in found and b not in before and a not in after}
    return {**found, **{b: found[a] for b, a in renamed.items()}}, renamed


def _annotation(p: inspect.Parameter) -> str:
    a = p.annotation
    if a is inspect.Parameter.empty:
        return ""
    return (a if isinstance(a, str) else a.__name__ if isinstance(a, type) else str(a)).lower().replace("typing.", "")


def _from_annotation(a: str) -> str | None:
    if re.match(r"^(list|sequence|iterable)\[\s*(dict|mapping)\b", a):
        return "records"
    if "frame" in a or re.search(r"\b(dict|mapping)\b", a):
        return None
    if "series" in a:
        return "series"
    if "ndarray" in a or "arraylike" in a or "npt." in a:
        return "array"
    if re.fullmatch(r"(?:\w+\.)*(timestamp|datetime)", a):
        return "timestamp"
    return _SCALARS.get(a)


def _from_use(tree, name: str) -> str | None:
    """The kind of an unannotated parameter, from how the code treats it."""
    def is_it(n):
        return isinstance(n, ast.Name) and n.id == name

    loop_vars, scalar_use, numbers = set(), False, _numeric_params(tree)
    for n in ast.walk(tree):
        if isinstance(n, ast.Attribute) and is_it(n.value) and n.attr in _FRAME_ATTRS:
            return None
        if isinstance(n, ast.Subscript) and is_it(n.value):
            return None
        if isinstance(n, (ast.For, ast.comprehension)) and is_it(n.iter) and isinstance(n.target, ast.Name):
            loop_vars.add(n.target.id)
        if isinstance(n, ast.Call):
            func = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
            if n.args and is_it(n.args[0]):
                if func in ("DataFrame", "from_records", "from_dicts", "json_normalize"):
                    return "records"
                if func in ("asarray", "array", "asanyarray"):
                    return "array"
                if func == "range":
                    return "int"
        operands = [n.left, *n.comparators] if isinstance(n, ast.Compare) else \
            [n.left, n.right] if isinstance(n, ast.BinOp) else []
        if any(is_it(x) for x in operands) and any(   # `x - 1`, or `x - lag` where `lag=0`
                (isinstance(x, ast.Constant) and type(x.value) in (int, float))
                or (isinstance(n, ast.BinOp) and isinstance(x, ast.Name) and x.id in numbers) for x in operands):
            scalar_use = True
    for n in ast.walk(tree):
        if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and n.value.id in loop_vars \
                and isinstance(n.slice, ast.Constant) and isinstance(n.slice.value, str):
            return "records"
    return "float" if scalar_use else None


_TAKES_COLUMNS = {"set_index", "get_column", "col", "groupby", "group_by", "sort_values", "drop_duplicates", "pivot"}


def _names_column(tree, name: str) -> bool:
    """True when the code uses the parameter as a column name: `df[name]`, `df.set_index(name)`, `pl.col(name)`."""
    def is_it(n):
        return isinstance(n, ast.Name) and n.id == name

    for n in ast.walk(tree):
        if isinstance(n, ast.Subscript) and is_it(n.slice):
            return True
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in _TAKES_COLUMNS \
                and any(is_it(a) for a in n.args):
            return True
    return False


def names_column(fn, name: str) -> bool:
    """`_names_column` for a function object."""
    try:
        tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
    except (OSError, TypeError, SyntaxError):
        return False
    return _names_column(tree, name)


def _numeric_params(tree) -> set[str]:
    """Parameters whose default is a number."""
    out = set()
    for f in ast.walk(tree):
        if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
            plain = f.args.posonlyargs + f.args.args
            pairs = list(zip(plain[len(plain) - len(f.args.defaults):], f.args.defaults)) \
                + list(zip(f.args.kwonlyargs, f.args.kw_defaults))
            out |= {a.arg for a, d in pairs if isinstance(d, ast.Constant) and type(d.value) in (int, float)}
    return out


def read_shapes(fn) -> dict:
    """{parameter: kind} for the required parameters of the old function that do not take a table."""
    try:
        params = list(inspect.signature(fn).parameters.values())
        tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
    except (OSError, TypeError, ValueError, SyntaxError):
        return {}
    given = getattr(fn, "__globals__", {}).get("FIXWITNESS_ARGS") or {}
    out = {}
    for p in params:
        if p.default is not inspect.Parameter.empty or p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD) \
                or p.name in given or p.name in ("self", "cls"):
            continue
        a = _annotation(p)
        kind = _from_annotation(a) if a else _from_use(tree, p.name)
        if kind == "str" and _names_column(tree, p.name):
            continue   # it takes a column name, which the plain binding chooses, not a value from the data
        if kind:
            out[p.name] = kind
    return out


def set_source(table) -> None:
    """The generated table behind the frames of the current run. Values are read from it, not from a library's frame,
    so both sides get exactly the same ones."""
    _SOURCE.set(table)


def _missing(v) -> bool:
    try:
        return v is None or bool(v != v)
    except (TypeError, ValueError):   # pd.NA has no truth value
        return type(v).__name__ == "NAType"


def _column(name, kind=None) -> list:
    table = _SOURCE.get()
    if table is None or name not in table.columns:
        return []
    j = list(table.columns).index(name)
    values = [None if _missing(r[j]) else r[j] for r in table.rows]
    if kind == "timestamp":   # naive values are read as UTC, as the frames are
        values = [v if v is None or v.tzinfo else v.replace(tzinfo=timezone.utc) for v in values]
    return values


def _exact(v):
    """A record has no column type: pandas reads integers beside a missing value as floats, which changes integers
    past 2**53. Records keep to integers both libraries hold exactly."""
    if isinstance(v, int) and abs(v) > 2**53:
        return 2**31 if v > 0 else -2**31
    return v


def _pick_column(schema: dict, kinds: tuple, index: int = 0):
    found = [c for c, k in schema.items() if k in kinds]
    return found[index % len(found)] if found else next(iter(schema), None)


def build(name: str, kind: str, frame, schema: dict):
    """The value of one shaped parameter. `frame` is this side's frame of the generated input."""
    renamed = _RENAMED.get()
    name = renamed.get(name, name)
    same_kind = [p for p, k in shapes().items() if k == kind and p not in renamed]
    index = same_kind.index(name) if name in same_kind else 0
    source = _SOURCE.get()
    present = [c for c in (source.columns if source is not None else []) if c in schema]
    schema = {c: schema[c] for c in present}
    if kind == "records":
        columns = {c: [_exact(v) for v in _column(c, schema[c])] for c in present}
        return [{c: columns[c][i] for c in present} for i in range(len(source.rows) if source is not None else 0)]
    column = name if name in schema else None
    if kind in ("series", "array"):
        column = column or _pick_column(schema, ("float", "int"), index)
        if kind == "series":
            return frame[column] if column is not None else None
        import numpy as np
        values = _column(column)
        try:
            return np.array([float("nan") if v is None else float(v) for v in values], dtype=float)
        except (TypeError, ValueError):
            return np.array(values, dtype=object)
    if kind == "timestamp":
        column = column or next((c for c, k in schema.items() if k in ("timestamp", "date")), None)
        found = next((v for v in _column(column, schema.get(column)) if v is not None), None) if column else None
        import pandas as pd
        return pd.Timestamp(found) if found is not None else pd.Timestamp("2024-01-01")
    if kind == "bool":
        return len(source.rows if source is not None else []) % 2 == 0
    if kind == "str":
        column = column or _pick_column(schema, ("str",), index)
        return next((str(v) for v in _column(column) if v is not None), "a")
    column = column or _pick_column(schema, ("float", "int"), index)
    found = next((v for v in _column(column) if isinstance(v, (int, float))), None)
    if kind == "int":
        return 2 if found is None or abs(found) == float("inf") else int(abs(found)) % 7 + 1
    return 1.5 if found is None else float(found)


def result_text(value) -> str:
    """One spelling for a dict, list or tuple result, whichever library filled it: a frame by its columns and rows,
    NaN as a missing value, and -0.0 as 0.0."""
    return repr(_plain(value, 0))


def _plain(v, depth: int, cell: bool = False):
    if depth > 6:
        return str(v)
    if isinstance(v, dict):
        out = {str(k): _plain(x, depth + 1, cell) for k, x in v.items()}
        # in a frame cell, Polars holds records as structs: one field order, and a missing key is a null
        return {k: out[k] for k in sorted(out) if out[k] is not None} if cell else out
    if isinstance(v, (list, tuple)):
        return [_plain(x, depth + 1, cell) for x in v]
    library = type(v).__module__.split(".")[0]
    if library in ("pandas", "polars") and type(v).__name__ in ("DataFrame", "LazyFrame", "Series"):
        if type(v).__name__ == "LazyFrame":
            v = v.collect()
        if type(v).__name__ == "Series":
            v = v.to_frame(name="value")
        if library == "polars":
            rows = v.rows()
        else:
            if all(n is not None and n not in v.columns for n in v.index.names):
                v = v.reset_index()   # a named index (group keys) is data
            rows = v.astype(object).values.tolist()
        return {"columns": [str(c) for c in v.columns], "rows": [_plain(list(r), depth + 1, True) for r in rows]}
    if type(v).__name__ in ("NAType", "NaTType"):
        return None
    if hasattr(v, "tolist") and not isinstance(v, (str, bytes)):
        return _plain(v.tolist(), depth + 1, cell)
    if isinstance(v, float):
        if v != v:
            return None
        # as in a table: pandas holds whole numbers beside a gap as floats, and sums may differ in the last digits
        v = float(f"{v:.12g}") + 0.0
        return int(v) if v.is_integer() and abs(v) < 2**53 else v
    if v is None or isinstance(v, (bool, int, str, bytes)):
        return v
    return str(v)
