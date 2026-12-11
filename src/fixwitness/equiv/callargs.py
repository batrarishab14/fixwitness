"""Fill in the arguments of a DataFrame function that takes more than one parameter.

The input generator makes one table. Real functions also take a second frame (old/new), a column name,
a list of column names, an int, a date. Both sides of a comparison get the same filled-in values, so a
filled value can only reduce coverage, never create a verdict. A parameter this module cannot invent a
value for (a dict, a callable, an unknown class) raises Unrepresentable, which the engine reports as UNSURE.
"""

from __future__ import annotations

import copy
import inspect
from datetime import date

from .adapter import Table, Unrepresentable

_FRAME_WORDS = ("dataframe", "series", "frame")


def _ann(p: inspect.Parameter) -> str:
    a = p.annotation
    return "" if a is inspect.Parameter.empty else (a if isinstance(a, str) else getattr(a, "__name__", str(a))).lower()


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
            kwargs[p.name] = cols[:2]
        elif "bool" in a:
            kwargs[p.name] = True
        elif "int" in a:
            kwargs[p.name] = 2
        elif "float" in a:
            kwargs[p.name] = 0.5
        elif "str" in a:
            kwargs[p.name] = cols[0]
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
