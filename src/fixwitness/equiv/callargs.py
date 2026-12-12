"""Fill in the arguments of a DataFrame function that takes more than one parameter.

The input generator makes one table. Real functions also take a second frame (old/new), a column name,
a list of column names, an int, a date. Both sides of a comparison get the same filled-in values, so a
filled value can only reduce coverage, never create a verdict. A parameter this module cannot invent a
value for (a dict, a callable, an unknown class) raises Unrepresentable, which the engine reports as UNSURE.
"""

from __future__ import annotations

import ast
import copy
import inspect
import re
import textwrap
from datetime import date, datetime, timezone
from decimal import Decimal

from .adapter import Table, Unrepresentable

_FRAME_WORDS = ("dataframe", "series", "frame")
_MAX_EXTRA_VARIANTS = 20


def _ann(p: inspect.Parameter) -> str:
    a = p.annotation
    if a is inspect.Parameter.empty:
        return ""
    # a plain class by name; anything generic (Optional[pd.DataFrame], list[str], X | None) by its full text,
    # since `Optional[...]` has __name__ "Optional" and would hide the frame type inside it
    return (a if isinstance(a, str) else a.__name__ if isinstance(a, type) else str(a)).lower()


def frame_params(fn) -> list[str]:
    ps = list(inspect.signature(fn).parameters.values())
    named = [p.name for p in ps if any(w in _ann(p) for w in _FRAME_WORDS)]
    return named or ([ps[0].name] if ps else [])


def tables_for(fn, inputs: list[Table]) -> list[Table]:
    """One table per frame parameter; each missing one is the first table reversed, minus its last row when
    there are two or more, so the frames differ in key sets (outer/left joins and key-driven logic show up)."""
    n = len(frame_params(fn))
    if len(inputs) >= n:
        return list(inputs)
    base = inputs[0]
    rev = list(reversed(base.rows))
    extra = Table(base.columns, rev[:-1] if len(rev) >= 2 else rev)
    return list(inputs) + [extra] * (n - len(inputs))


def bind(fn, frames: list, schema: dict) -> dict:
    """Keyword arguments for fn: the frames, then a value for every other parameter without a default."""
    fp = frame_params(fn)
    kwargs = dict(zip(fp, frames))
    cols = list(schema)
    numeric = [x for x in cols if schema[x] in ("int", "float") and not re.search(r"(^id$|_id$|key)", x, re.I)]
    given = getattr(fn, "__globals__", {}).get("FIXWITNESS_ARGS") or {}  # module-level {"param": value}: the user's own values
    for p in inspect.signature(fn).parameters.values():
        if p.name in kwargs:
            continue
        if p.name in given:
            kwargs[p.name] = copy.deepcopy(given[p.name])
            continue
        if p.default is not inspect.Parameter.empty:
            continue
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        a = _ann(p)
        if p.name in schema and schema[p.name] in ("int", "float", "str"):  # a value of the same-named column's kind
            kwargs[p.name] = {"int": 2, "float": 0.5, "str": "a"}[schema[p.name]]
        elif "list" in a or "sequence" in a or "tuple" in a or "set" in a:
            kwargs[p.name] = (cols if _is_key_name(p.name) else numeric or cols)[:2]
        elif "bool" in a:
            kwargs[p.name] = True
        elif "int" in a:
            kwargs[p.name] = 2
        elif "float" in a:
            kwargs[p.name] = 0.5
        elif "str" in a:  # a column name: a value column unless the parameter is a key/id/by
            kwargs[p.name] = cols[0] if _is_key_name(p.name) or not numeric else numeric[0]
        elif "date" in a:
            kwargs[p.name] = date(2024, 1, 1)
        else:
            raise Unrepresentable(f"parameter {p.name!r} ({a or 'no annotation'}) needs a value the generator cannot invent: "
                                  f"add FIXWITNESS_ARGS = {{{p.name!r}: ...}} to the module")
    return kwargs


def limits(fn, schema: dict, cross: bool) -> list[str]:
    """Plain-words limits of a .py check: what fixwitness had to invent, so a PASS is not read as more than it is."""
    out = []
    ps = list(inspect.signature(fn).parameters.values())
    fp = frame_params(fn)
    given = getattr(fn, "__globals__", {}).get("FIXWITNESS_ARGS") or {}
    filled = [p.name for p in ps if p.name not in fp and p.name not in given and p.default is inspect.Parameter.empty
              and p.kind not in (p.VAR_POSITIONAL, p.VAR_KEYWORD)]
    if filled:
        out.append("arguments chosen by fixwitness (not from your code): " + ", ".join(filled))
    if len(fp) > 1:
        out.append("frames after the first are derived from the first (reversed, last row dropped), not independent data")
    if cross:
        out.append("pandas index is not compared, NaN is treated as null, a Series name is ignored (pandas to Polars)")
    return out


def _is_key_name(name: str) -> bool:
    return bool(re.search(r"(key|^id$|_id$|^by$|^on$|subset|index)", name, re.I))


def has_column_check(fn) -> bool:
    """True when `fn` inspects `.columns` or calls `.get(...)` (missing-column handling)."""
    try:
        src = textwrap.dedent(inspect.getsource(fn))
    except (OSError, TypeError):
        return False
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return bool(re.search(r"\.columns\b|\.get\s*\(", src))
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr == "columns":
            return True
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get":
            return True
    return False


_ALT_POOLS = {
    "int": [7, 0, -1, 42, 13, 100],
    "float": [2.5, 0.0, -1.25, 10.5, 0.25, 99.0],
    "str": ["x_alt", "y_alt", "z_alt", "b", "c", ""],
    "bool": [False, True],
    "date": [date(2023, 6, 15), date(2025, 1, 10), date(2020, 5, 1)],
    "timestamp": [datetime(2023, 6, 15, 12, 0, tzinfo=timezone.utc), datetime(2025, 1, 10, 8, 30, tzinfo=timezone.utc)],
    "decimal": [Decimal("12.34"), Decimal("0"), Decimal("-5.50")],
}


def _independent_frame(base: Table, schema: dict | None, seed: int, keep_keys: bool) -> Table:
    """A frame of the same schema with independently drawn values (optionally keeping the join keys)."""
    cols = list(base.columns)
    sch = schema or {}
    key_cols = {c for idx, c in enumerate(cols) if sch.get(c, "int") in ("int", "str") and (_is_key_name(c) or idx == 0)}
    nrows = len(base.rows) if base.rows else 2
    rows = []
    for i in range(nrows):
        row = []
        for j, c in enumerate(cols):
            orig = base.rows[i][j] if base.rows else None
            if keep_keys and c in key_cols and base.rows:
                row.append(orig)
                continue
            kind = sch.get(c, "str" if isinstance(orig, str) else "float" if isinstance(orig, float) else "int")
            pool = _ALT_POOLS.get(kind, _ALT_POOLS["str"])
            pos = (i * 3 + j + seed) % len(pool)
            val = pool[pos]
            if val == orig and len(pool) > 1:
                val = pool[(pos + 1) % len(pool)]
            row.append(val)
        rows.append(tuple(row))
    return Table(cols, rows)


def frame_variants(fn, tables: list[Table], schema: dict | None = None, force_col_check: bool = False) -> list[list]:
    """Extra frame sets to run besides the default one:
      - empty / None second frames and independently drawn second frames (when there are several frame params),
      - empty-all, empty-first, and single-column-dropped variants (when `.columns` or `.get(` is present)."""
    ps = {p.name: p for p in inspect.signature(fn).parameters.values()}
    fp = frame_params(fn)
    k = len(fp)
    out = []
    if k > 1:
        out.append([tables[0]] + [Table(tables[0].columns, []) for _ in fp[1:]])
        if all("optional" in _ann(ps[n]) or "none" in _ann(ps[n]) or ps[n].default is None for n in fp[1:] if n in ps):
            out.append([tables[0]] + [None for _ in fp[1:]])
        out.append([tables[0]] + [_independent_frame(tables[0], schema, 1 + idx, keep_keys=True) for idx in range(k - 1)])
        out.append([tables[0]] + [_independent_frame(tables[0], schema, 4 + idx, keep_keys=False) for idx in range(k - 1)])
    if force_col_check or has_column_check(fn):
        empty_all = [Table(t.columns, []) for t in tables[:k]]
        if not any(all(v is not None and v.columns == e.columns and len(v.rows) == len(e.rows) for v, e in zip(existing, empty_all))
                   for existing in out):
            out.append(empty_all)
        if k > 1 and tables[0].rows:
            out.append([Table(tables[0].columns, [])] + list(tables[1:k]))
        for fi in range(k):
            t = tables[fi]
            for ci in range(min(len(t.columns), 8) if len(t.columns) > 1 else 0):  # never a zero-column frame: pandas and Polars disagree on its row count
                dropped_cols = [c for j, c in enumerate(t.columns) if j != ci]
                dropped_rows = [tuple(v for j, v in enumerate(r) if j != ci) for r in t.rows]
                variant = list(tables[:k])
                variant[fi] = Table(dropped_cols, dropped_rows)
                out.append(variant)
                if len(out) >= _MAX_EXTRA_VARIANTS:
                    return out[:_MAX_EXTRA_VARIANTS]
    return out[:_MAX_EXTRA_VARIANTS]


def combine(outs: list) -> Table:
    """One Table from several runs of the same input (default first); rows are tagged with the run number.
    A run that raised is represented by its exception type and message, so old/new compare like for like."""
    if len(outs) == 1:
        return outs[0]
    cols0 = outs[0].columns
    if all(isinstance(o, Table) and o.columns == cols0 for o in outs):
        return Table(["__variant"] + list(cols0), [(i,) + tuple(r) for i, o in enumerate(outs) for r in o.rows])
    # mixed shapes (a variant raised, or returned other columns): keep every run's rows so the data is still compared,
    # not just the column lists (an erroring variant must not hide a wrong value in the default run)
    rows = []
    for i, o in enumerate(outs):
        if not isinstance(o, Table):
            rows.append((i, repr(o), ""))
        elif not o.rows:
            rows.append((i, repr(o.columns), ""))
        else:
            rows.extend((i, repr(o.columns), repr(tuple(r))) for r in o.rows)
    return Table(["__variant", "__columns", "__row"], rows)
