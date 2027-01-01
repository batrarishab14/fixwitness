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

from . import moves, parseable
from . import objects
from .adapter import Table, Unrepresentable

FRAMES_DERIVED_LIMIT = "frames after the first are derived from the first (shifted and duplicated keys), not independent data"
FRAMES_INFERRED_LIMIT = "frames after the first have their own inferred schema (columns read from your code), not one derived from the first"
_FRAME_WORDS = ("dataframe", "series", "frame")
_MAX_EXTRA_VARIANTS = 20


def _ann(p: inspect.Parameter) -> str:
    a = p.annotation
    if a is inspect.Parameter.empty:
        return ""
    # a plain class by name; anything generic (Optional[pd.DataFrame], list[str], X | None) by its full text,
    # since `Optional[...]` has __name__ "Optional" and would hide the frame type inside it
    return (a if isinstance(a, str) else a.__name__ if isinstance(a, type) else str(a)).lower()


_SERIES_NAMES = {"returns", "prices", "series"}   # an unannotated parameter with such a name holds numbers in a row
_SERIES_ATTRS = {"dtype", "str", "dt", "cat", "cast"}
_FRAME_ATTRS = {"columns", "dtypes", "schema", "select", "with_columns", "groupby", "group_by", "merge", "join", "iterrows",
                "withColumn", "sparkSession", "lazy", "collect"}


def series_params(fn) -> list[str]:
    """Required parameters that hold one column (a Series), not a table: annotated as a Series, or unannotated and used
    only the way a Series is (`p.dtype`, `p.str`, `p.cast`), never subscripted by a column name or asked for columns."""
    try:
        params = list(inspect.signature(fn).parameters.values())
        tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
    except (OSError, TypeError, ValueError, SyntaxError):
        return []
    attrs: dict[str, set] = {}
    by_name: set = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name):
            attrs.setdefault(n.value.id, set()).add(n.attr)
        elif isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and isinstance(n.slice, (ast.Constant, ast.List)):
            key = n.slice.value if isinstance(n.slice, ast.Constant) else ""
            if isinstance(key, str):
                by_name.add(n.value.id)
    out = []
    for p in params:
        a = _ann(p)
        if p.default is not inspect.Parameter.empty or p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD) or "frame" in a:
            if "frame" in a:
                return []   # a table parameter beside it: the Series would not be one of its columns
            continue
        if "series" in a:
            out.append(p.name)
        elif not a and p.name not in ("df", "data", "frame", "self", "cls", "ldf", "lf") and p.name not in by_name:
            used = attrs.get(p.name, set())
            if (used & _SERIES_ATTRS or p.name in _SERIES_NAMES) and not used & _FRAME_ATTRS:
                out.append(p.name)
    return out


def _categorical_param(fn, names: list[str]) -> str | None:
    """The first column parameter whose dtype is tested for being categorical (`isinstance(p.dtype, CategoricalDtype)`)."""
    try:
        source = inspect.getsource(fn)
    except (OSError, TypeError):
        return None
    for name in names:
        if re.search(rf"isinstance\(\s*{re.escape(name)}\.dtype\s*,\s*(?:\w+\.)?CategoricalDtype", source):
            return name
    return None


def series_schema(fn_old, fn_new) -> dict:
    """{parameter: column kind} for functions that take columns, the kind read from how either version uses them."""
    names = series_params(fn_new)
    if not names or series_params(fn_old) != names:
        return {}
    source = ""
    for fn in (fn_old, fn_new):
        source += inspect.getsource(fn)
    if re.search(r"\.str\b|\bString\b|\bUtf8\b|Categorical", source):
        kind = "str"
    elif re.search(r"\.dt\b", source):
        kind = "date" if re.search(r"\bDate\b", source) else "timestamp"
    else:
        kind = "float"
    return {name: kind for name in names}


def frame_params(fn) -> list[str]:
    ps = [p for p in inspect.signature(fn).parameters.values() if p.name not in moves.shapes()]
    named = [p.name for p in ps if any(w in _ann(p) for w in _FRAME_WORDS)]
    if not named:   # an object of the code's own class is not the table
        ps = [p for p in ps if objects.buildable(fn, p.name) is None]
    if not named and moves.shapes():   # the table is already built as records or arrays: a plain value is not a second one
        ps = [p for p in ps if not re.search(r"\b(str|int|float|bool)\b", _ann(p), re.I)]
    return named or ([ps[0].name] if ps else [])


def _shift_key_val(val, offset: int):
    if val is None:  # a null key cannot be shifted; the caller borrows a non-null value of the same column
        return None
    if isinstance(val, bool):
        return not val
    if isinstance(val, int):
        return val + 100 + offset
    if isinstance(val, float):
        return val + 100.0 + offset
    if isinstance(val, str):
        return f"{val}_r{offset}"
    return val


def _disjoint_key_table(base: Table) -> Table:
    """A deterministic second frame with overlapping keys, left-only keys, right-only keys and a duplicate key,
    so inner/left/outer joins and key collisions diverge."""
    cols = list(base.columns)
    if not cols or not base.rows:
        return Table(cols, [])
    key_indices = [idx for idx, c in enumerate(cols) if _is_key_name(c)] or [0]
    rows = list(base.rows)
    first = rows[0]
    last = list(rows[-1])

    def shifted(idx: int, row, offset: int):
        # keep the column's kind: a null key borrows the first non-null value of that column (never a string in an int column)
        ref = row[idx] if row[idx] is not None else next((r[idx] for r in rows if r[idx] is not None), None)
        return _shift_key_val(ref, offset)

    for idx in key_indices:
        last[idx] = shifted(idx, last, 1)
    out = [first, first, tuple(last)]
    if len(rows) >= 3:
        mid = list(rows[1])
        for idx in key_indices:
            mid[idx] = shifted(idx, mid, 2)
        out.append(tuple(mid))
    return Table(cols, out)


def tables_for(fn, inputs: list[Table]) -> list[Table]:
    """One table per frame parameter; each missing one has its own key overlap and non-overlap and a duplicate
    key, so joins and key-driven logic see unmatched and colliding keys."""
    n = len(frame_params(fn))
    if len(inputs) >= n:
        return list(inputs)
    base = inputs[0]
    extra = _disjoint_key_table(base)
    return list(inputs) + [extra] * (n - len(inputs))


# Dict arguments are inferred from one side's code only (the first function bound) and then reused for the other
# side, so old and new always receive the same argument even when they index the dict differently.
_DICT_ARGS: dict = {}

# Argument variants (planner only): while set, bind() gives these parameters these values on BOTH sides, after the user's own
# FIXWITNESS_ARGS and before its own defaults. Cleared by the engine in a finally, so a failed check never leaks it.
_ARG_OVERRIDE: dict = {}


def set_arg_override(values: dict | None) -> None:
    _ARG_OVERRIDE.clear()
    if values:
        _ARG_OVERRIDE.update(copy.deepcopy(values))


# The planner's extra argument handling (scalar dict leaves, mapping dicts, argument variants) is on only inside a
# verify_change(planner=True) call; with it off every generated input and verdict is the same as before.
_PLANNER: list = [False]


def set_planner(on: bool) -> None:
    _PLANNER[0] = bool(on)


OPTIONAL_AS_NONE: list[str] = []   # optional parameters of an unknown type that were left as None in this check


BUILT: list[str] = []   # arguments that are objects of the checked code's classes, built in this check (objects)
GUESSED_BY_NAME: list[str] = []   # unannotated parameters filled from what their name says they hold


def _by_name(name: str, table, cols: list, numeric: list) -> tuple | None:
    """(value,) for an unannotated parameter whose name says what it holds, else None. Both sides get the same value,
    and a wrong guess makes the old code raise, which is reported, never read as "same"."""
    low = name.lower()
    words = set(low.split("_"))
    if words & {"columns", "cols", "features", "variables"}:
        return ((numeric or cols)[:2],)
    if words & {"column", "col", "on", "by", "key"}:
        pool = cols if _is_key_name(name) or not numeric else numeric
        return (pool[0],) if pool else None
    if words & {"window", "period", "periods", "lag", "degree", "n", "k", "size", "bins", "horizon", "span"} \
            or words & {"quantile", "quantiles"}:
        return (2,)
    if words & {"limit", "threshold", "alpha", "fraction", "ratio"}:
        return (0.5,)
    if words & {"ratios", "values", "returns", "weights", "prices", "series"} and numeric and table is not None:
        if numeric[0] in getattr(table, "columns", ()):
            return (table[numeric[0]],)
    if words & {"positions", "transactions", "factors", "trades"} and table is not None:
        return (table,)
    return None


def reset_dict_args() -> None:
    GUESSED_BY_NAME.clear()
    _DICT_ARGS.clear()
    OPTIONAL_AS_NONE.clear()
    BUILT.clear()
    objects.reset()


def _is_dict_ann(ann: str) -> bool:
    return bool(re.search(r"(^|\b)(dict|mapping|mutablemapping)\b", ann))


def _infer_dict_arg(fn, param_name: str, ann: str, schema: dict):
    """A nested dict argument when its keys and value kinds can be read from `fn`'s AST (constant subscripts and
    `.get("k")` on the parameter, `for k, v in param[...].items()` with constant subscripts on `v`). None when the shape
    cannot be proven, so the caller raises Unrepresentable."""
    try:
        src = textwrap.dedent(inspect.getsource(fn))
        tree = ast.parse(src)
    except (OSError, TypeError, SyntaxError):
        return None

    cols = list(schema)
    val_type_m = re.search(r"(?:dict|mapping)\s*\[\s*str\s*,\s*([a-zA-Z0-9_.\[\]]+)\s*\]", ann)
    ann_val_type = val_type_m.group(1).strip() if val_type_m else ""

    top_keys: list[str] = []
    sub_aliases: dict[str, str | None] = {}
    nested_keys: dict[str | None, list[str]] = {}
    iterated_direct = False
    used_with_prefix = False
    used_as_quantiles = False

    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            parts = node.values
            if len(parts) == 2 and all(isinstance(p, ast.FormattedValue) for p in parts):
                p0 = parts[0].value
                if isinstance(p0, ast.Name) and p0.id == "prefix":
                    used_with_prefix = True
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr in ("searchsorted", "quantile", "percentile"):
                used_as_quantiles = True

    def _const_str(n) -> str | None:
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            return n.value
        return None

    def _extract_subscript_or_get(n, target_var: str) -> tuple[bool, str | None]:
        if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and n.value.id == target_var:
            return True, _const_str(n.slice)
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                and isinstance(n.func.value, ast.Name) and n.func.value.id == target_var
                and n.func.attr == "get" and n.args):
            return True, _const_str(n.args[0])
        return False, None

    for node in ast.walk(tree):
        matched, key = _extract_subscript_or_get(node, param_name)
        if matched and key is not None and key not in top_keys:
            top_keys.append(key)
        if isinstance(node, ast.For) and isinstance(node.target, ast.Tuple) and len(node.target.elts) == 2:
            _, v_elt = node.target.elts
            if isinstance(v_elt, ast.Name) and isinstance(node.iter, ast.Call):
                func = node.iter.func
                if isinstance(func, ast.Attribute) and func.attr == "items":
                    recv = func.value
                    if isinstance(recv, ast.Name) and recv.id == param_name:
                        iterated_direct = True
                        sub_aliases[v_elt.id] = None
                    else:
                        m_sub, tkey = _extract_subscript_or_get(recv, param_name)
                        if m_sub and tkey is not None:
                            if tkey not in top_keys:
                                top_keys.append(tkey)
                            sub_aliases[v_elt.id] = tkey

    for node in ast.walk(tree):
        for alias, tkey in sub_aliases.items():
            matched, nkey = _extract_subscript_or_get(node, alias)
            if matched and nkey is not None:
                nested_keys.setdefault(tkey, [])
                if nkey not in nested_keys[tkey]:
                    nested_keys[tkey].append(nkey)

    # column names iterated from the dict are the schema's columns, minus a `prefix` such as NORM_ when f"{prefix}{col}" is used
    base_cols = [c[5:] if c.startswith("NORM_") else c for c in cols] if used_with_prefix else list(cols)
    base_cols = list(dict.fromkeys(base_cols))

    def _leaf_value(key_hint: str | None, idx: int, nested: bool = False):
        if used_as_quantiles or "list" in ann_val_type:
            return [float(i) for i in range(-80, 81)]
        if nested and key_hint:
            # a named numeric field of a per-column spec: a location-like field stays 1.0; every other field is 0.0 on the
            # first column (so a zero-guard on a divisor or weight is exercised) and 2.0 on the rest
            if re.search(r"(mean|mu|offset|bias|min|max|shift|center|loc|base|lo$|hi$)", key_hint, re.I):
                return 1.0
            return 0.0 if idx == 0 else 2.0
        if ann_val_type == "int":
            return idx + 1
        if ann_val_type in ("float", "int | float", "float | int"):
            return 1.5 if idx == 0 else -0.5
        if ann_val_type == "str":
            return f"v{idx}"
        if ann_val_type == "bool":
            return idx % 2 == 0
        return 1.5

    if _PLANNER[0]:
        parents = {id(c): n for n in ast.walk(tree) for c in ast.iter_child_nodes(n)}
        scalar_keys = []
        for node in ast.walk(tree):
            matched, key = _extract_subscript_or_get(node, param_name)
            if not matched or key is None or key in scalar_keys:
                continue
            use = node.func if isinstance(node, ast.Call) else node
            par = parents.get(id(node))
            nested = (isinstance(par, ast.Subscript) and par.value is node) or (isinstance(par, ast.Attribute) and par.value is node)
            if not nested and key not in nested_keys and not any(a == key for a in sub_aliases.values()):
                scalar_keys.append(key)
        if scalar_keys and not iterated_direct and all(k in scalar_keys for k in top_keys):
            # `limits["hi"]` compared with a column: each key is one number (distinct per key), not a per-column spec
            return {k: [1.5, 3.5, 0.5, 2.5][i % 4] for i, k in enumerate(top_keys)}
    if top_keys:
        if not base_cols:
            return None
        out: dict = {}
        for tkey in top_keys:
            nkeys = nested_keys.get(tkey) or nested_keys.get(None) or []
            inner: dict = {}
            for idx, c in enumerate(base_cols[:3]):
                inner[c] = {nk: _leaf_value(nk, idx, True) for nk in nkeys} if nkeys else _leaf_value(tkey, idx)
            out[tkey] = inner
        return out

    if iterated_direct and base_cols and (ann_val_type or nested_keys.get(None)):
        nkeys = nested_keys.get(None) or []
        out = {}
        for idx, c in enumerate(base_cols[:3]):
            out[c] = {nk: _leaf_value(nk, idx, True) for nk in nkeys} if nkeys else _leaf_value(c, idx)
        return out

    if _PLANNER[0]:
        return _mapping_arg(tree, param_name, schema)
    return None


_MAP_METHODS = ("map", "replace", "replace_strict", "replace_all", "apply", "map_elements", "map_dict")
_MAP_KEYS = {"int": [1, 2], "float": [0.5, 1.5], "str": ["a", "b"], "bool": [True, False]}


def _mapping_arg(tree, param: str, schema: dict):
    """A dict used as a lookup (`df["cur"].map(rates)`, `.replace_strict(rates, ...)`, `rates.get(c)`): keys of the kind of
    the column it looks up, a number for each. A column's own values rarely all hit it, so missing keys are exercised."""
    col = None
    used = False
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in _MAP_METHODS:
            args = list(node.args) + [k.value for k in node.keywords]
            if any(isinstance(n, ast.Name) and n.id == param for a in args for n in ast.walk(a)):
                used = True
                for n in ast.walk(node.func.value):
                    if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value in schema:
                        col = col or n.value
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get" \
                and isinstance(node.func.value, ast.Name) and node.func.value.id == param and node.args \
                and not isinstance(node.args[0], ast.Constant):
            used = True
        if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name) and node.value.id == param \
                and not isinstance(node.slice, ast.Constant):
            used = True
    if not used:
        return None
    kind = schema.get(col) if col else next((k for k in schema.values() if k in _MAP_KEYS), None)
    keys = _MAP_KEYS.get(kind or "str")
    if not keys:
        return None
    return {k: [1.5, 2.0][i] for i, k in enumerate(keys)}


def invoke(fn, kwargs: dict):
    """Call fn(**kwargs); a functools.singledispatch function dispatches on its first positional argument, so pass that one by position."""
    if hasattr(fn, "dispatch") and hasattr(fn, "registry") and kwargs:
        first = next(iter(inspect.signature(fn).parameters), None)
        if first in kwargs:
            kw = dict(kwargs)
            head = kw.pop(first)
            return fn(head, **kw)
    return fn(**kwargs)


def _dated(series):
    """One day per row, since returns and prices are read by date. Such code usually takes one asset or several, so
    every second input is a table of two."""
    import pandas as pd
    out = series.copy()
    out.index = pd.date_range("2024-01-01", periods=len(out))
    if len(out) % 2:
        other = out * 2 if len(out) % 4 == 1 else out[::-1].to_numpy()   # moving together, or not
        out = pd.DataFrame({"a": out, "b": other}, index=out.index)
    return out


_FREQUENCY_NAMES = {"freq", "frequency"}


def bind(fn, frames: list, schema: dict, extra: dict | None = None) -> dict:
    """Keyword arguments for fn: the frames, then a value for every other parameter without a default.
    `extra` (an adapter's own values, e.g. callables) is used for a parameter after the user's FIXWITNESS_ARGS."""
    fp = frame_params(fn)
    kwargs = dict(zip(fp, frames))
    cols = list(schema)
    table = frames[0] if frames else None
    series = series_params(fn)
    if table is not None and series and all(name in getattr(table, "columns", ()) for name in series):
        fp = []   # every column parameter gets its own column of the one generated table
        kwargs = {name: table[name] for name in series}
        for name in kwargs:
            if name in ("returns", "prices") and hasattr(kwargs[name], "index"):
                kwargs[name] = _dated(kwargs[name])
        chosen = _categorical_param(fn, series)
        if chosen is not None and hasattr(kwargs[chosen], "astype"):
            kwargs[chosen] = kwargs[chosen].astype("category")   # the code branches on it: a plain column never gets in
    numeric = [x for x in cols if schema[x] in ("int", "float") and not re.search(r"(^id$|_id$|key)", x, re.I)]
    given = getattr(fn, "__globals__", {}).get("FIXWITNESS_ARGS") or {}  # module-level {"param": value}: the user's own values
    for p in inspect.signature(fn).parameters.values():
        if p.name in kwargs:
            continue
        if p.name in given:
            kwargs[p.name] = copy.deepcopy(given[p.name])
            continue
        if p.default is inspect.Parameter.empty and p.kind not in (p.VAR_POSITIONAL, p.VAR_KEYWORD) \
                and (cls := objects.buildable(fn, p.name)) is not None:
            choice = _ARG_OVERRIDE.get(p.name)
            try:
                kwargs[p.name] = objects.build(cls, choice if isinstance(choice, objects.Pick) else 0)
            except Exception:   # it cannot be built from its annotations: as for any other type
                pass
            else:
                if f"{p.name} ({cls.__name__})" not in BUILT:
                    BUILT.append(f"{p.name} ({cls.__name__})")
                continue
        if p.kind is p.VAR_KEYWORD and ("**" + p.name) in _ARG_OVERRIDE:   # a variant for **kwargs: its entries become keyword arguments
            kwargs.update(copy.deepcopy(_ARG_OVERRIDE["**" + p.name]))
            continue
        if p.name in _ARG_OVERRIDE:
            kwargs[p.name] = copy.deepcopy(_ARG_OVERRIDE[p.name])
            continue
        if extra and p.name in extra:
            kwargs[p.name] = extra[p.name]
            continue
        if p.default is not inspect.Parameter.empty:
            continue
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        if p.name in moves.shapes():
            kwargs[p.name] = moves.build(p.name, moves.shapes()[p.name], table, schema)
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
        elif p.name.lower() in _FREQUENCY_NAMES and (not a or "str" in a):
            kwargs[p.name] = "D"   # a pandas frequency string: a column name here only makes the call raise
        elif "str" in a or "hashable" in a:  # a column name: a value column unless the parameter is a key/id/by
            pool = cols if _is_key_name(p.name) or not numeric else numeric
            # two column-name parameters (group and item, key and value) get different columns: the same column twice is an
            # input no caller would pass, and it made old/new differ only in how they handle that
            taken = {v for v in kwargs.values() if isinstance(v, str)}
            kwargs[p.name] = next((c for c in pool if c not in taken), pool[0])
        elif "date" in a:
            kwargs[p.name] = date(2024, 1, 1)
        elif not a and moves.names_column(fn, p.name) and cols:   # `df[name]`, `pl.col(name)`: a column of the table
            taken = {v for v in kwargs.values() if isinstance(v, str)}
            pool = cols if _is_key_name(p.name) or not numeric else numeric
            kwargs[p.name] = next((c for c in pool if c not in taken), pool[0])
        elif not a and parseable.is_format_param(p.name):
            kwargs[p.name] = parseable.format_of(list(frames) if frames else [])
        elif _is_dict_ann(a):
            ckey = (p.name, tuple(schema.items()))
            if ckey not in _DICT_ARGS:
                _DICT_ARGS[ckey] = _infer_dict_arg(fn, p.name, a, schema)
            inferred = copy.deepcopy(_DICT_ARGS[ckey])
            if inferred is None:
                raise Unrepresentable(
                    f"parameter {p.name!r} ({a}) is a dict whose structure could not be inferred from code: "
                    f"add FIXWITNESS_ARGS = {{{p.name!r}: ...}} to the module"
                )
            kwargs[p.name] = inferred
        elif re.search(r"\bnone\b|optional", a):   # `X | None` / Optional[X] of a type the generator cannot build: the None path
            kwargs[p.name] = None
            if p.name not in OPTIONAL_AS_NONE:
                OPTIONAL_AS_NONE.append(p.name)
        elif not a and (guess := _by_name(p.name, table, cols, numeric)) is not None:
            kwargs[p.name] = guess[0]
            if p.name not in GUESSED_BY_NAME:
                GUESSED_BY_NAME.append(p.name)
        else:
            raise Unrepresentable(f"parameter {p.name!r} ({a or 'no annotation'}) needs a value the generator cannot invent: "
                                  f"add FIXWITNESS_ARGS = {{{p.name!r}: ...}} to the module")
    series_col = _ARG_OVERRIDE.get("__series__")
    if series_col is not None and fp and fp[0] in kwargs and series_col in getattr(kwargs[fp[0]], "columns", ()):
        kwargs[fp[0]] = kwargs[fp[0]][series_col]   # real callers pass a Series (or array) where the parameter is unannotated
    return kwargs


def uses_name(fn, name: str) -> bool:
    try:
        tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
    except (OSError, TypeError, SyntaxError):
        return True
    return any(isinstance(n, ast.Name) and n.id == name for n in ast.walk(tree))


def shape_variants(fn, schema: dict, table) -> list[dict]:
    """Extra argument shapes that real callers use and the plain binding never builds (run in every check, not only the planner):
    - **kwargs: column-name keys with {value: replacement} mappings, replacing by None and by a number (find_replace(**mappings));
    - the one unannotated, non-frame-named parameter as a Series of the first numeric column (tsfresh calculators take x)."""
    out: list[dict] = []
    given = getattr(fn, "__globals__", {}).get("FIXWITNESS_ARGS") or {}
    params = list(inspect.signature(fn).parameters.values())
    cols = [c for c in schema if schema[c] in ("int", "float", "str")]
    for p in params:
        if p.kind is p.VAR_KEYWORD and p.name not in given and uses_name(fn, p.name) and table is not None:
            for c in cols[:2]:
                i = list(table.columns).index(c) if c in table.columns else None
                vals = [r[i] for r in table.rows if i is not None and r[i] is not None and r[i] == r[i]]
                vals = list(dict.fromkeys(vals))[:2]
                if not vals:
                    continue
                repl = {"int": 20, "float": 20.5, "str": "Y"}[schema[c]]
                out.append({"**" + p.name: {c: {vals[0]: None, **({vals[1]: repl} if len(vals) > 1 else {})}}})
                out.append({"**" + p.name: {c: {vals[0]: repl}}})
    for p in params:
        if p.default is inspect.Parameter.empty and p.name not in given and objects.buildable(fn, p.name) is not None:
            out += [{p.name: objects.Pick(k)} for k in range(1, objects.PICKS)]
    fp = frame_params(fn)
    if len(fp) == 1:
        p0 = next((p for p in params if p.name == fp[0]), None)
        num = next((c for c in schema if schema[c] in ("int", "float")), None)
        if (p0 is not None and p0.annotation is inspect.Parameter.empty and num
                and p0.name not in ("df", "data", "frame", "dataframe", "self", "cls")):
            out.append({"__series__": num})
    return out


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
    variadic = [("**" if p.kind is p.VAR_KEYWORD else "*") + p.name for p in ps
                if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD) and p.name not in given and uses_name(fn, p.name)]
    if variadic:   # never filled: the check ran the empty path only (pyjanitor find_replace(**mappings) hid a real change this way)
        out.append("variadic parameters were left empty, so what they feed was not exercised: " + ", ".join(variadic))
    if len(fp) > 1:
        out.append(FRAMES_DERIVED_LIMIT)
    if cross:
        out.append("pandas index is not compared, NaN is treated as null, a Series name is ignored, a timestamp at midnight equals the date (pandas to Polars)")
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
    """The extra frame sets (see `_frame_variants`). When a declared schema is active (equiv.declared.set_filter) each one
    is first made legal (NULLs in not_null columns, repeated keys, values under min ...) or dropped: a variant that breaks a
    declared constraint is not an input the data can hold. The illegal track turns the filter off."""
    from .declared import filter_variants
    return filter_variants(_frame_variants(fn, tables, schema, force_col_check))


def _frame_variants(fn, tables: list[Table], schema: dict | None = None, force_col_check: bool = False) -> list[list]:
    """Extra frame sets to run besides the default one:
      - empty / None second frames and independently drawn second frames (when there are several frame params),
      - empty-all, empty-first, and single-column-dropped variants (when `.columns` or `.get(` is present)."""
    ps = {p.name: p for p in inspect.signature(fn).parameters.values()}
    fp = frame_params(fn)
    k = len(fp)
    out = []
    if not k:   # no parameter takes a table
        return out
    if k > 1:
        out.append([tables[0]] + [Table(tables[0].columns, []) for _ in fp[1:]])
        if all("optional" in _ann(ps[n]) or "none" in _ann(ps[n]) or ps[n].default is None for n in fp[1:] if n in ps):
            out.append([tables[0]] + [None for _ in fp[1:]])
        out.append([tables[0]] + [_independent_frame(tables[0], schema, 1 + idx, keep_keys=True) for idx in range(k - 1)])
        out.append([tables[0]] + [_independent_frame(tables[0], schema, 4 + idx, keep_keys=False) for idx in range(k - 1)])
    # zero and NaN/null numeric variants, so a divisor of 0 or an isna() check is exercised
    sch = schema or {}
    num_indices = [j for j, c in enumerate(tables[0].columns) if sch.get(c) in ("int", "float")]
    if num_indices and tables[0].rows:
        cols0 = list(tables[0].columns)
        zero_rows, nan_rows = [], []
        for r_idx, r in enumerate(tables[0].rows[:4]):
            zr, nr = list(r), list(r)
            for j in num_indices:
                kind = sch.get(cols0[j])
                zr[j] = 0 if kind == "int" else 0.0
                nr[j] = None if kind == "int" else (float("nan") if r_idx % 2 == 0 else None)
            zero_rows.append(tuple(zr))
            nan_rows.append(tuple(nr))
        zero_t, nan_t = Table(cols0, zero_rows), Table(cols0, nan_rows)
        if k > 1:
            out.append([zero_t] * k)
            out.append([zero_t] + [_disjoint_key_table(zero_t)] * (k - 1))
            out.append([nan_t] + [_disjoint_key_table(nan_t)] * (k - 1))
        else:
            out.append([zero_t])
            out.append([nan_t])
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


def _canon_cell(v):
    """A cell in a form whose repr compares by value: NaN/NaT -> None, signed zero -> 0.0 (0.0 == -0.0 in every engine)."""
    from .types import normalize_cell
    if not (v is None or isinstance(v, (bool, int, float, str, bytes))):
        # a container or library object (awkward Array, a tuple holding a StringArray): its data, not its printed text,
        # with every NULL spelling as one null
        from .versiondiff import _struct_text
        if isinstance(v, (list, tuple)):
            try:
                return tuple(_canon_cell(x) for x in v)
            except RecursionError:
                pass
        s = _struct_text(v)
        if s is not None:
            return s
    n = normalize_cell(v)
    if isinstance(n, float) and n == 0:
        return 0.0
    return n


def _canon_row(r) -> str:
    return repr(tuple(_canon_cell(v) for v in r))


def _shape(t: Table) -> str:
    """The column names with their dtype classes, so a dtype change is not lost when runs are packed as text. A column
    with no value has no dtype worth comparing."""
    from .types import _dtype_class, _is_null
    if not t.dtypes or len(t.dtypes[1]) != len(t.columns):
        return repr(t.columns)
    kinds = [_dtype_class(d) if any(not _is_null(r[j]) for r in t.rows) else "" for j, d in enumerate(t.dtypes[1])]
    return f"{t.columns!r} dtypes {kinds!r}"


def combine(outs: list) -> Table:
    """One Table from several runs of the same input (default first); rows are tagged with the run number.
    A run that raised is represented by its exception type and message, so old/new compare like for like."""
    if len(outs) == 1:
        return outs[0]
    parts = tuple((label if i == 0 else f"{label} (variant {i})", t)
                  for i, o in enumerate(outs) if isinstance(o, Table) for label, t in o.parts or ())
    cols0 = outs[0].columns
    if all(isinstance(o, Table) and o.columns == cols0 for o in outs):
        dts = None
        if all(o.dtypes and o.dtypes[0] == outs[0].dtypes[0] and len(o.dtypes[1]) == len(cols0) for o in outs if o.dtypes) \
                and all(o.dtypes for o in outs):
            # one dtype signature per column: the dtype in every run, joined (a run with a NaN may legitimately be float)
            dts = (outs[0].dtypes[0], ["int64"] + ["|".join(str(o.dtypes[1][j]) for o in outs) for j in range(len(cols0))])
        return Table(["__variant"] + list(cols0), [(i,) + tuple(r) for i, o in enumerate(outs) for r in o.rows], dtypes=dts,
                     parts=parts or None)
    # mixed shapes (a variant raised, or returned other columns): keep every run's rows so the data is still compared,
    # not just the column lists (an erroring variant must not hide a wrong value in the default run)
    rows = []
    for i, o in enumerate(outs):
        if not isinstance(o, Table):
            rows.append((i, repr(o), ""))
        elif not o.rows:
            rows.append((i, repr(o.columns), ""))
        else:
            shape = _shape(o)
            rows.extend((i, shape, _canon_row(r)) for r in o.rows)
    return Table(["__variant", "__columns", "__row"], rows, parts=parts or None)


_KEYED_METHODS = {"isin", "intersection", "difference", "union", "get_indexer", "get_loc", "intersection", "equals"}


def keyed_frame_params(fn) -> list[str]:
    """Frame parameters the function treats as already indexed by the key: it calls an Index set-operation on
    `param.index` (`param.index.isin(...)`), or the parameter is called `indexed`. A frame without that index
    makes the old code compare nothing, so the check would invent a difference."""
    import ast
    import textwrap
    try:
        tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
    except (OSError, TypeError, SyntaxError):
        return []
    frames = set(frame_params(fn))
    out = []
    for n in ast.walk(tree):
        if (isinstance(n, ast.Attribute) and n.attr in _KEYED_METHODS and isinstance(n.value, ast.Attribute)
                and n.value.attr == "index" and isinstance(n.value.value, ast.Name) and n.value.value.id in frames):
            out.append(n.value.value.id)
    out += [p for p in frames if "indexed" in p.lower()]
    # a parameter the function re-indexes itself (`p = p.set_index(...)`) is not expected to arrive indexed
    for n in ast.walk(tree):
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Attribute) \
                and n.value.func.attr == "set_index":
            for t in n.targets:
                if isinstance(t, ast.Name) and t.id in out:
                    out = [x for x in out if x != t.id]
    return list(dict.fromkeys(out))


def key_for(fn, kwargs: dict, schema: dict):
    """The key column name: the value given to a key-like string parameter (`key`, `on`, ...), else the first id/key column."""
    for name, val in kwargs.items():
        if isinstance(val, str) and _is_key_name(name) and val in schema:
            return val
    for c in schema:
        if _is_key_name(c) or re.search(r"(^id$|_id$)", c, re.I):
            return c
    return None


# --- ARGS part 1: one schema per frame parameter ------------------------------------------------------------------------

_JOIN_METHODS = ("merge", "join")
_CHAIN_COL_METHODS = ("select", "filter", "with_columns", "sort", "group_by", "groupby", "agg", "drop", "rename", "unique")


def _const_strs(node) -> list[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, (ast.List, ast.Tuple)):
        return [e.value for e in node.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
    return []


def _guess_kind(col: str) -> str:
    if re.search(r"(^id$|_id$|^id_|key$|^cid$)", col, re.I):
        return "int"
    return "float" if re.search(r"(amt|amount|price|qty|quantity|score|total|value|weight|rate|cost|count|num|sum|x$|y$)", col, re.I) else "str"


def _chain(call):
    """(root name or None, [Call nodes from the root outward]) of `p.a(...).b(...)`."""
    calls, node = [], call
    while True:
        if isinstance(node, ast.Call):
            calls.append(node)
            node = node.func
        elif isinstance(node, ast.Attribute):
            node = node.value
        elif isinstance(node, ast.Subscript):
            node = node.value
        else:
            break
    return (node.id if isinstance(node, ast.Name) else None), calls[::-1]


def _probe_table(cols: dict) -> Table:
    pools = {"int": [1, 2, 3], "float": [1.5, 2.5, 3.5], "str": ["a", "b", "c"], "bool": [True, False, True]}
    names = list(cols)
    vals = {c: pools.get(k) or _ALT_POOLS.get(k, _ALT_POOLS["str"])[:3] for c, k in cols.items()}
    return Table(names, [tuple(vals[c][i % len(vals[c])] for c in names) for i in range(3)])


def infer_frame_schemas(fn, flat: dict, probe=None) -> dict | None:
    """{frame parameter: {column: kind}} for a function with 2 or more frame parameters given only a FLAT schema.
    A column belongs to the frame that reads it directly (`p["c"]`, `p[["a","b"]]`, `p.c`, `pl.col("c")` in a chain that starts at
    p, `groupby("k")`, the keys of merge/join). A column read only after the merge (`m[m["w"] > 5]`) goes to the first frame
    that lets `probe(per_frame_schemas)` (the OLD code, run once on a tiny table) succeed; with no probe, to the first frame.
    A flat column that no frame reads is dropped. None when nothing can be proven."""
    fp = frame_params(fn)
    if len(fp) < 2:
        return None
    try:
        tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
    except (OSError, TypeError, SyntaxError):
        return None
    owned: dict[str, list[str]] = {p: [] for p in fp}

    def add(p: str, c: str) -> None:
        if p in owned and c not in owned[p]:
            owned[p].append(c)

    def other_frame(call) -> str | None:
        cand = [a for a in call.args if isinstance(a, ast.Name) and a.id in fp] + \
               [k.value for k in call.keywords if k.arg in ("right", "other") and isinstance(k.value, ast.Name) and k.value.id in fp]
        return cand[0].id if cand else None

    for node in ast.walk(tree):
        if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name) and node.value.id in fp:
            for c in _const_strs(node.slice):
                add(node.value.id, c)
        elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in fp and node.attr in flat:
            add(node.value.id, node.attr)
        elif isinstance(node, ast.Call):
            root, calls = _chain(node)
            f = node.func
            if isinstance(f, ast.Attribute) and f.attr in _JOIN_METHODS:
                left, right = (root if root in fp else None), other_frame(node)
                if left is None and isinstance(f.value, ast.Name) and f.value.id not in fp:   # pd.merge(a, b, on=...)
                    fr = [a.id for a in node.args if isinstance(a, ast.Name) and a.id in fp]
                    left, right = (fr + [None, None])[:2]
                kw = {k.arg: _const_strs(k.value) for k in node.keywords if k.arg}
                for c in kw.get("on", []):
                    add(left, c) if left else None
                    add(right, c) if right else None
                for c in kw.get("left_on", []):
                    add(left, c) if left else None
                for c in kw.get("right_on", []):
                    add(right, c) if right else None
            if root in fp and node is calls[-1] if calls else False:
                for call in calls:   # `p.filter(pl.col("c") > 1).select(...)`: columns named before any join belong to p
                    if isinstance(call.func, ast.Attribute) and call.func.attr in _JOIN_METHODS:
                        break
                    if isinstance(call.func, ast.Attribute) and call.func.attr in _CHAIN_COL_METHODS:
                        for sub in ast.walk(call):
                            if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute) and sub.func.attr == "col" and sub.args:
                                for c in _const_strs(sub.args[0]):
                                    add(root, c)
                        if call.func.attr in ("group_by", "groupby"):
                            for a in call.args:
                                for c in _const_strs(a):
                                    add(root, c)
    mentioned = {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
    attributed = {c for cs in owned.values() for c in cs}
    # column-like strings the flat schema may have missed: subscripts, groupby/sort/col() arguments, agg(x=("col", "sum"))
    named: list[str] = []
    for node in ast.walk(tree):
        found: list[str] = []
        if isinstance(node, ast.Subscript):
            found = _const_strs(node.slice)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr in ("groupby", "group_by", "sort_values", "sort", "col", "drop", "nlargest", "nsmallest", "sum", "mean"):
                found = [c for a in node.args for c in _const_strs(a)]
            for k in node.keywords:
                if isinstance(k.value, ast.Tuple) and k.value.elts:
                    found += _const_strs(k.value.elts[0])
        named += [c for c in found if c not in named]
    loose = [c for c in dict.fromkeys(list(flat) + named) if (c in flat and c in mentioned or c in named) and c not in attributed]

    def build(assign: dict) -> dict:
        out = {p: {c: flat.get(c) or _guess_kind(c) for c in owned[p]} for p in fp}
        for c, p in assign.items():
            out[p][c] = flat.get(c) or _guess_kind(c)
        return out

    import itertools
    result = None
    if not loose or probe is None:
        result = build({c: fp[0] for c in loose})
    else:
        for combo in itertools.islice(itertools.product(fp, repeat=len(loose)), 81):
            cand = build(dict(zip(loose, combo)))
            if not all(cand.values()):
                continue
            try:
                probe(cand)
            except Exception:
                continue
            result = cand
            break
    if result is None or not all(result.values()):
        return None
    return result


# --- ARGS part 2: argument variants -------------------------------------------------------------------------------------

_MAX_VARIANTS = 8
_LITERAL_CALLS = ("clip", "head", "tail", "nlargest", "nsmallest", "between", "round", "shift", "limit", "top_k", "bottom_k")


def _literals(fn) -> list:
    """Numbers, strings and ISO dates that the function compares with or combines with, in source order."""
    try:
        tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
    except (OSError, TypeError, SyntaxError):
        return []
    out: list = []

    def take(n) -> None:
        for sub in ast.walk(n):
            if isinstance(sub, ast.Constant) and not isinstance(sub.value, bool) and isinstance(sub.value, (int, float, str)):
                if sub.value not in out:
                    out.append(sub.value)

    for node in ast.walk(tree):
        if isinstance(node, ast.Compare):
            for side in [node.left] + list(node.comparators):
                if isinstance(side, ast.Constant):
                    take(side)
        elif isinstance(node, ast.BinOp):
            for side in (node.left, node.right):
                if isinstance(side, ast.Constant):
                    take(side)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in _LITERAL_CALLS:
            for a in list(node.args) + [k.value for k in node.keywords]:
                if isinstance(a, ast.Constant):
                    take(a)
    return out


def _around(v) -> list:
    if isinstance(v, bool):
        return []
    if isinstance(v, (int, float)):
        return [v, v + 1, v - 1, 0]
    if isinstance(v, str):
        try:
            d = date.fromisoformat(v)
        except ValueError:
            return [v]
        from datetime import timedelta
        return [v, (d - timedelta(days=1)).isoformat(), (d + timedelta(days=1)).isoformat()]
    return []


def _numeric_leaves(d, path=()):
    if isinstance(d, dict):
        for k, v in d.items():
            yield from _numeric_leaves(v, path + (k,))
    elif isinstance(d, (int, float)) and not isinstance(d, bool):
        yield path


def _set_path(d: dict, path: tuple, value) -> dict:
    out = copy.deepcopy(d)
    cur = out
    for k in path[:-1]:
        cur = cur[k]
    cur[path[-1]] = value
    return out


def _data_values(table, schema: dict) -> list:
    """Up to 3 distinct numbers read from the generated input's numeric columns: a threshold equal to a real value is how a
    `>=` versus `>` edit is exercised."""
    if table is None or not getattr(table, "rows", None):
        return []
    vals: list = []
    for j, c in enumerate(table.columns):
        if schema.get(c) not in ("int", "float"):
            continue
        for r in table.rows[:3]:
            v = r[j]
            if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and v not in vals:
                vals.append(v)
    return vals[:3]


def arg_variants(fn_old, fn_new, schema: dict, table=None) -> list[dict]:
    """At most 8 {param: value} overrides, one parameter at a time, for parameters that have no default and no FIXWITNESS_ARGS value:
    scalars from the literals in the two function bodies (the literal, +1, -1, 0; the day before and after for a date string) and
    from values of the generated input; dicts from the base dict (keys reversed, one key removed, each number set to 0 and to a
    negative, each number set to a value of the input)."""
    per_param: dict[str, list] = {}
    lits = []
    for fn in (fn_old, fn_new):
        for v in _literals(fn):
            if v not in lits:
                lits.append(v)
    given = set()
    for fn in (fn_old, fn_new):
        given |= set((getattr(fn, "__globals__", {}).get("FIXWITNESS_ARGS") or {}))
    fp = set(frame_params(fn_old))
    data = _data_values(table, schema)
    for p in inspect.signature(fn_old).parameters.values():
        if p.name in fp or p.name in given or p.default is not inspect.Parameter.empty or p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        a = _ann(p)
        cands: list = []
        if _is_dict_ann(a):
            base = None
            for fn in (fn_old, fn_new):
                base = _infer_dict_arg(fn, p.name, a, schema)
                if base is not None:
                    break
            if not isinstance(base, dict) or not base:
                continue
            if len(base) > 1:
                cands.append(dict(reversed(list(base.items()))))
                cands.append({k: v for k, v in list(base.items())[1:]})
            leaves = list(_numeric_leaves(base))
            for leaf in leaves[:4]:
                cands += [_set_path(base, leaf, 0), _set_path(base, leaf, -1.5)]
                for dv in data[:2]:
                    cands.append(_set_path(base, leaf, dv))
        elif "bool" in a or "list" in a or "tuple" in a or "date" in a and not lits:
            continue
        elif p.name in schema and schema[p.name] in ("int", "float", "str") and not any(w in a for w in ("int", "float")):
            continue   # bind gives it the same-named column's kind; no literal speaks for it
        elif p.name.lower() in _FREQUENCY_NAMES and (not a or "str" in a):
            cands += ["h", "MS", "W"]
        elif ("str" in a or "hashable" in a) and p.name not in schema:
            cols = list(schema)
            cands += [c for c in cols if c not in cands]
            for v in lits:
                if isinstance(v, str):
                    cands += _around(v)
        else:
            nums = [v for v in lits if isinstance(v, (int, float))]
            if "int" in a:
                nums = [v for v in nums if isinstance(v, int)] or nums
            if not nums and not data:
                continue
            for v in nums:
                cands += _around(v)
            cands += data
            for v in lits:
                if isinstance(v, str) and ("str" in a or not a):
                    cands += _around(v)
            if "int" in a:
                cands = [int(v) if isinstance(v, float) and v == int(v) else v for v in cands]
        seen, uniq = [], []
        for v in cands:
            if v not in seen:
                seen.append(v)
                uniq.append(v)
        if uniq:
            per_param[p.name] = uniq
    out: list[dict] = []
    i = 0
    while len(out) < _MAX_VARIANTS and any(i < len(v) for v in per_param.values()):
        for name, vals in per_param.items():
            if i < len(vals) and len(out) < _MAX_VARIANTS:
                out.append({name: vals[i]})
        i += 1
    return out
