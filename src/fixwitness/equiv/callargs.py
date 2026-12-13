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


def reset_dict_args() -> None:
    _DICT_ARGS.clear()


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

    return None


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
        out.append("frames after the first are derived from the first (shifted and duplicated keys), not independent data")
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
    n = normalize_cell(v)
    if isinstance(n, float) and n == 0:
        return 0.0
    return n


def _canon_row(r) -> str:
    return repr(tuple(_canon_cell(v) for v in r))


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
            rows.extend((i, repr(o.columns), _canon_row(r)) for r in o.rows)
    return Table(["__variant", "__columns", "__row"], rows)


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
