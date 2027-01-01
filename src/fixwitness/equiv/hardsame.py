"""A Python "same" has to be earned. Running the changed lines is not enough: the data must be able to tell.

Two steps run when the generated inputs showed no difference between two Python functions:

1. Richer tables: many small random frames with repeated keys, empty values, a column the code never names and
   unusual column names. Fitted methods are also given fewer columns than they were fitted on. A difference found
   here is an ordinary difference.
2. Broken-line check: each changed part of the code is broken on purpose. When a broken version gives the same
   results as the unbroken one on every input, the inputs cannot see that part, so "no difference" says nothing
   about it and the answer is not "same".
"""
from __future__ import annotations

import ast
import copy
import datetime
import decimal
import difflib
import inspect
import random
import time
import types

from .adapter import Table
from .types import compare_tables

FRAMES = 200        # random frames with all columns
ODD_FRAMES = 30     # frames with unusual column names
MUTANTS = 16        # broken versions per side
BUDGET = 60.0       # seconds for the broken-line check

_DAYS = [datetime.date(2024, 1, 1), datetime.date(2024, 1, 31), datetime.date(2024, 2, 29), datetime.date(2023, 12, 31)]
_POOLS = {
    "str": ["a", "b", " a", "A", "10", "", None],
    "int": [0, 1, 2, 3, 7, -1],
    "float": [0.0, 0.4, 0.5, 1.5, 2.0, 2.5, 12.0, -1.0, 1.005, 2.675, None],   # the last two show rounding
    "bool": [True, False],
    "date": [None, *_DAYS],
    "timestamp": [None, *(datetime.datetime(d.year, d.month, d.day, 12, 30) for d in _DAYS)],
    "decimal": [decimal.Decimal(x) for x in ("0", "0.5", "1.005", "2.675", "-1")] + [None],
}
_TIDY = {
    "str": ["a", "b", "C1", "MSKU1"], "int": [1, 2, 3, 7], "float": [0.5, 1.5, 2.0, 12.0], "bool": [True, False],
    "date": _DAYS[:3], "timestamp": _POOLS["timestamp"][1:4], "decimal": _POOLS["decimal"][1:4],
}


def _pools(sch: dict, literals, str_literals) -> dict | None:
    numbers = [x for x in literals if isinstance(x, (int, float)) and not isinstance(x, bool)][:6]
    out = {}
    for col, kind in sch.items():
        if kind not in _POOLS:
            return None   # nested columns are not built here
        pool = list(_POOLS[kind])
        if kind == "str":
            pool += list(str_literals)[:8]
        elif kind == "int":
            pool += [v for x in numbers if isinstance(x, int) for v in (x - 1, x, x + 1)]
        elif kind == "float":
            pool += [float(v) for x in numbers for v in (x - 1, x, x + 1)]
        out[col] = pool
    return out


def rich_tables(sch: dict, literals=(), str_literals=(), unnamed: bool = False) -> list[Table]:
    """`unnamed`: the columns were guessed from the code, so the real table may carry others."""
    pools = _pools(sch, literals, str_literals)
    if not pools:
        return []
    r = random.Random(5)
    cols = list(sch)
    extra = "record_no"   # real tables carry columns the code never names; which row is kept shows up in them

    def frame(names, labels):
        rows = r.choice([1, 2, 3, 5, 8, 12])
        data = []
        for col in names:
            pool = pools[col]
            if r.random() < 0.6:
                pool = [x for x in pool if x is not None]
            if r.random() < 0.6 and sch[col] != "float":
                start = r.randrange(len(pool))
                pool = (pool + pool)[start:start + r.choice([1, 2, 3])]   # few distinct values, so keys repeat
            data.append([r.choice(pool) for _ in range(rows)])
        labels = list(labels)
        if unnamed and extra not in sch:
            labels.append(extra)
            data.append(list(range(100, 100 + rows)))
        return Table(labels, [tuple(c[i] for c in data) for i in range(rows)])

    out = [frame(cols, cols) for _ in range(FRAMES)]
    odd = (lambda i, c: ("group", c), lambda i, c: datetime.datetime(2024, 1, 1 + i))   # two-level and date column names
    for i in range(ODD_FRAMES):
        out.append(frame(cols, [odd[i % 2](j, c) for j, c in enumerate(cols[:28])][: len(cols)]) if len(cols) <= 28 else frame(cols, cols))
    return out


def tidy_tables(sch: dict, unnamed: bool = False) -> list[Table]:
    """Frames with nothing unusual: no empty, zero or negative value, and in the second half a unique first column."""
    if any(kind not in _TIDY for kind in sch.values()):
        return []
    r = random.Random(3)
    out = []
    for i in range(120):
        rows = r.choice([2, 3, 5, 8])
        data = []
        for j, (col, kind) in enumerate(sch.items()):
            if i >= 60 and j == 0 and kind in ("str", "int"):
                data.append([f"k{n}" for n in range(rows)] if kind == "str" else list(range(1, rows + 1)))
            else:
                data.append([r.choice(_TIDY[kind]) for _ in range(rows)])
        names = list(sch)
        if unnamed and "record_no" not in sch:
            names.append("record_no")
            data.append(list(range(100, 100 + rows)))
        out.append(Table(names, [tuple(c[k] for c in data) for k in range(rows)]))
    return out


# ---- broken-line check -------------------------------------------------------------------------------------------

# option strings that have an opposite: swapping them is a broken version that still runs
_OPPOSITE = {"first": "last", "last": "first", "left": "inner", "inner": "left", "right": "inner", "outer": "inner",
             "any": "all", "all": "any", "mean": "median", "median": "mean", "min": "max", "max": "min",
             "sum": "count", "count": "sum", "both": "neither", "forward": "backward", "backward": "forward"}
_ORDER_ONLY = {"sort", "sort_values", "sort_index"}   # unobservable when row order is not compared
# leaving these out changes speed, aliasing or the container, not the values that are compared
_NO_EFFECT = {"lazy", "collect", "copy", "to_numpy", "to_list", "tolist"}

# built-ins that wrap a value: passing the value through unwrapped is a broken version
_WRAPPERS = {"abs", "bool", "int", "list", "max", "min", "round", "set", "sorted", "str", "tuple"}   # float(3) compares as 3
_QUIET_CALLS = {"warn", "print", "debug", "info", "warning", "error", "exception", "log"}


def _target(fn):
    return inspect.unwrap(getattr(fn, "__fw_lines__", fn))


def _find_def(tree: ast.Module, fn) -> ast.AST | None:
    code = fn.__code__
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == code.co_name:
            first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
            if first == code.co_firstlineno:
                return node
    return None


def _parsed(fn):
    """(module tree, the function's node, filename) or None when the source cannot be read."""
    try:
        with open(fn.__code__.co_filename, encoding="utf-8") as handle:
            tree = ast.parse(handle.read())
    except (OSError, SyntaxError, AttributeError, UnicodeDecodeError, ValueError):
        return None
    node = _find_def(tree, fn)
    return (tree, node, fn.__code__.co_filename) if node is not None else None


def _body(node) -> list:
    first = node.body[0] if node.body else None
    if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
        return node.body[1:]
    return node.body


def _quiet(body) -> set[int]:
    """Nodes that only build a message: breaking them says nothing about the data."""
    out = set()
    for stmt in body:
        for node in ast.walk(stmt):
            name = getattr(getattr(node, "func", None), "attr", getattr(getattr(node, "func", None), "id", None))
            if isinstance(node, ast.Raise) or (isinstance(node, ast.Call) and name in _QUIET_CALLS):
                out |= {id(x) for x in ast.walk(node)}
    return out


_DEFAULTS = {"descending": False, "reverse": False, "nulls_last": False, "ascending": True, "inplace": False}
_GROUPBY_DEFAULTS = {"sort": True, "as_index": True, "dropna": True, "group_keys": True}   # `merge` and `concat` differ
_AGGREGATES = {"agg", "aggregate", "sum", "mean", "median", "min", "max", "count", "nunique", "size", "first", "last",
               "prod", "std", "var"}
# steps and keywords that often restate what the data already is: see `_restates`
_ORDER_STEPS = {"sort_values", "sort_index", "sort", "reset_index"}
_TYPE_STEPS = {"astype", "cast"}
_RESTATE_CALLS = 20   # calls on two or more rows that must show a step changes nothing before it is excused


def _is_default(k: ast.keyword, method: str | None = None) -> bool:
    """A keyword that only spells out the default (or a list of it): leaving it out cannot change anything."""
    defaults = {**_DEFAULTS, **(_GROUPBY_DEFAULTS if method == "groupby" else {})}
    if k.arg not in defaults:
        return False
    values = k.value.elts if isinstance(k.value, (ast.List, ast.Tuple)) else [k.value]
    return all(isinstance(v, ast.Constant) and v.value is defaults[k.arg] for v in values)


def _unseen_as_index(nodes) -> set[int]:
    """`as_index=` of a grouping whose totals are returned as they are: whether the keys come back as columns or as
    the index, the comparison reads them as columns, so no input can tell (the mirror of `_resets_group_keys`)."""
    out = set()
    outer = nodes[0] if nodes else None
    nested = {id(x) for n in nodes if n is not outer and isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
              for x in ast.walk(n)}   # what a helper defined inside returns is not what the function returns
    for n in nodes:
        if id(n) in nested or not (isinstance(n, ast.Return) and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Attribute)
                and n.value.func.attr in _AGGREGATES):
            continue
        grouped = n.value.func.value
        if isinstance(grouped, ast.Subscript):
            grouped = grouped.value
        if isinstance(grouped, ast.Call) and isinstance(grouped.func, ast.Attribute) and grouped.func.attr == "groupby":
            out |= {id(x) for k in grouped.keywords if k.arg == "as_index" for x in (k, k.value)}
    return out


def _resets_group_keys(n: ast.Call) -> bool:
    """`x.groupby(..)...reset_index()`: the comparison turns group keys into columns itself, so no input can tell."""
    if n.func.attr != "reset_index" or n.args or n.keywords:
        return False
    inner = [c for c in ast.walk(n.func.value) if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute)]
    return any(c.func.attr == "groupby" for c in inner) and not any(k.arg == "as_index" for c in inner for k in c.keywords)


def _drops_index(n) -> bool:
    return (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "reset_index"
            and [(k.arg, getattr(k.value, "value", None)) for k in n.keywords] == [("drop", True)] and not n.args)


_GROUP_STEPS = {"groupBy", "groupby", "group_by"}
_REDUCERS = {"sum", "avg", "mean", "max", "min"}
_COLUMN_AGGREGATES = _REDUCERS | {"count", "countDistinct", "count_distinct", "first", "last", "stddev", "variance"}


def _text(n) -> str | None:
    return n.value if isinstance(n, ast.Constant) and isinstance(n.value, str) else None


def _one_column(n) -> str | None:
    """The column of `F.sum("c")`, `F.sum(F.col("c"))` or `F.sum("c").alias("x")`; None for anything else."""
    if isinstance(n, ast.Call) and getattr(n.func, "attr", None) == "alias":
        n = n.func.value
    if not (isinstance(n, ast.Call) and len(n.args) == 1 and not n.keywords
            and getattr(n.func, "attr", getattr(n.func, "id", None)) in _COLUMN_AGGREGATES):
        return None
    arg = n.args[0]
    if isinstance(arg, ast.Call) and len(arg.args) == 1 and getattr(arg.func, "attr", getattr(arg.func, "id", None)) == "col":
        arg = arg.args[0]
    return _text(arg)


def _unused_projections(nodes) -> set[int]:
    """`x.select("k", "v").groupBy("k").sum("v")`: the grouping returns only its keys and the named aggregates, so a
    select that holds all of them cannot change the result, whatever other columns the data has."""
    out = set()
    for n in nodes:
        if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and not n.keywords and n.args):
            continue
        grouped = n.func.value
        if not (isinstance(grouped, ast.Call) and getattr(grouped.func, "attr", None) in _GROUP_STEPS):
            continue
        select = grouped.func.value
        if not (isinstance(select, ast.Call) and getattr(select.func, "attr", None) == "select" and not select.keywords):
            continue
        kept = {_text(a) for a in select.args}
        if n.func.attr in _REDUCERS:
            used = [_text(a) for a in n.args]   # without names they take every column
        elif n.func.attr == "agg":
            used = [_one_column(a) for a in n.args]
        else:
            continue
        keys = [_text(a) for a in grouped.args]
        if None not in kept and "*" not in kept and keys and all(c is not None and c in kept for c in keys + used):
            out.add(id(select))
    return out


def _mutations(node, other, ordered: bool, cross: bool = False) -> list[tuple[str, int, object]]:
    """[(label, index of the node in ast.walk order, replacement maker)] for the parts of `node` not in `other`."""
    seen = {ast.dump(n) for stmt in _body(other) for n in ast.walk(stmt)}
    body = _body(node)
    quiet = _quiet(body)
    nodes = list(ast.walk(node))
    # x.fillna(0).sum(): a sum skips empty values anyway, so leaving fillna(0) out cannot change it
    summed = {id(n.func.value) for n in nodes if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
              and n.func.attr in ("sum", "cumsum") and isinstance(n.func.value, ast.Call)
              and ast.unparse(n.func.value).endswith((".fillna(0)", ".fillna(0.0)", ".fill_null(0)"))}
    inside = {id(n) for stmt in body for n in ast.walk(stmt)}
    for n in nodes:   # the branch a constant test never takes cannot be told apart by any input
        if isinstance(n, (ast.If, ast.IfExp)) and isinstance(n.test, ast.Constant):
            dead = n.orelse if n.test.value else n.body
            inside -= {id(x) for part in (dead if isinstance(dead, list) else [dead]) for x in ast.walk(part)}
    tests, loops = set(), set()
    for n in nodes:
        if isinstance(n, (ast.If, ast.IfExp)):
            tests.add(id(n.test))
        elif isinstance(n, ast.While):
            loops.add(id(n.test))   # forcing a loop test to True would never end
        elif isinstance(n, ast.comprehension):
            tests |= {id(t) for t in n.ifs}
    unseen = _unseen_as_index(nodes)
    quiet |= unseen
    projections = _unused_projections(nodes)
    given = {(k.arg, ast.dump(k.value)) for stmt in _body(other) for n in ast.walk(stmt) if isinstance(n, ast.Call)
             for k in n.keywords}
    if cross:   # across libraries the index is not compared, so resetting it on the returned value cannot be seen
        quiet |= {id(n.value) for n in nodes if isinstance(n, ast.Return) and _drops_index(n.value)}
    out = []

    def add(label, i, make, restates=None):
        make.restates = restates   # "order", "type" or "name": a step that may only restate what is already so
        out.append((label, i, make))

    for i, n in enumerate(nodes):
        if id(n) not in inside or id(n) in quiet or ast.dump(n) in seen or not hasattr(n, "lineno"):
            continue
        text = ast.unparse(n)[:60]
        if isinstance(n, ast.Constant) and id(n) in tests:
            continue
        if isinstance(n, ast.Call):   # an argument the other version does not pass: leave it out again
            method = getattr(n.func, "attr", None)
            for k in n.keywords if method not in ("to_numpy", "to_list", "tolist") else ():
                if k.arg and id(k) not in unseen and (k.arg, ast.dump(k.value)) not in given and not _is_default(k, method):
                    add(f"`{k.arg}=` left out", i, lambda t, arg=k.arg: ast.Call(
                        t.func, t.args, [x for x in t.keywords if x.arg != arg]),
                        {"sort": "order", "dtype": "type"}.get(k.arg))
        if id(n) in tests or id(n) in loops:
            if id(n) in tests:
                add(f"`{text}` always true", i, lambda t: ast.Constant(True))
            add(f"`{text}` always false", i, lambda t: ast.Constant(False))
        elif isinstance(n, ast.Constant):
            v = n.value
            if isinstance(v, bool):
                add(f"{v} changed to {not v}", i, lambda t, v=v: ast.Constant(not v))
            elif isinstance(v, (int, float)):
                add(f"{v} changed to {v + 1}", i, lambda t, v=v: ast.Constant(v + 1))
            elif isinstance(v, str) and v:
                add(f"{v!r} changed", i, lambda t, v=v: ast.Constant(_OPPOSITE.get(v, v + "x")))
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr not in _NO_EFFECT \
                and not (not ordered and n.func.attr in _ORDER_ONLY) and id(n) not in summed and not _resets_group_keys(n) \
                and id(n) not in projections:
            add(f"`{text}` skipped", i, lambda t: t.func.value, "order" if n.func.attr in _ORDER_STEPS else
                "type" if n.func.attr in _TYPE_STEPS else "name" if n.func.attr == "alias" else None)
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in _WRAPPERS and n.args \
                and not (not ordered and n.func.id == "sorted") and not isinstance(n.args[0], ast.Starred):
            add(f"`{text}` reduced to its first argument", i, lambda t: t.args[0])
        elif isinstance(n, ast.BinOp):
            # x + 0, x * 1: dropping the neutral side changes nothing by construction
            neutral = 0 if isinstance(n.op, (ast.Add, ast.Sub)) else 1 if isinstance(n.op, (ast.Mult, ast.Div)) else None
            if not (isinstance(n.right, ast.Constant) and n.right.value == neutral):
                add(f"`{text}` reduced to its left side", i, lambda t: t.left)
            add(f"`{text}` reduced to its right side", i, lambda t: t.right)
        elif isinstance(n, ast.Compare):
            add(f"`{text}` always true", i, lambda t: ast.Constant(True))
    return out


def moved(node, other) -> list[str]:
    """Statements both versions have, in another place. Nothing can be broken to test a move."""
    def statements(f):
        return [n for stmt in _body(f) for n in ast.walk(stmt) if isinstance(n, ast.stmt) and not hasattr(n, "body")]

    mine = statements(node)
    a, b = [ast.dump(n) for n in statements(other)], [ast.dump(n) for n in mine]
    removed, added = set(), {}
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag != "equal":
            removed.update(a[i1:i2])
            added.update((b[j], mine[j]) for j in range(j1, j2))
    return [f"`{ast.unparse(n)[:60]}` moved" for key, n in added.items() if key in removed]


def _find_code(code: types.CodeType, want: types.CodeType) -> types.CodeType | None:
    for c in code.co_consts:
        if isinstance(c, types.CodeType):
            if c.co_name == want.co_name and c.co_firstlineno == want.co_firstlineno:
                return c
            found = _find_code(c, want)
            if found is not None:
                return found
    return None


def _mutant_code(parsed, fn, index: int, make) -> types.CodeType | None:
    tree, node, filename = parsed
    clone = copy.deepcopy(tree)
    target = list(ast.walk(_find_def(clone, fn)))[index]
    replacement = make(target)

    class Swap(ast.NodeTransformer):
        def visit(self, n):
            return replacement if n is target else self.generic_visit(n)

    try:
        clone = ast.fix_missing_locations(Swap().visit(clone))
        found = _find_code(compile(clone, filename, "exec", dont_inherit=True), fn.__code__)
    except (SyntaxError, ValueError, TypeError, RecursionError):
        return None
    if found is None or found.co_freevars != fn.__code__.co_freevars:
        return None
    return found


def _pairs(old_fn, new_fn) -> list[tuple]:
    """(old function, new function) pairs whose code differs: the target and the helpers of its own file it calls."""
    out, todo, done = [], [(_target(old_fn), _target(new_fn))], set()
    while todo and len(done) < 12:
        old, new = todo.pop(0)
        if new.__code__ in done:
            continue
        done.add(new.__code__)
        po, pn = _parsed(old), _parsed(new)
        if po is None or pn is None:
            continue
        if ast.dump(ast.Module(_body(po[1]), [])) != ast.dump(ast.Module(_body(pn[1]), [])):
            out.append((old, new, po, pn))
        for name in new.__code__.co_names:
            a, b = old.__globals__.get(name), new.__globals__.get(name)
            if (inspect.isfunction(a) and inspect.isfunction(b)
                    and a.__code__.co_filename == old.__code__.co_filename
                    and b.__code__.co_filename == new.__code__.co_filename):
                todo.append((a, b))
    return out


def _perturbed(value):
    if isinstance(value, bool):
        return not value
    if isinstance(value, (int, float)):
        return value + 1
    if isinstance(value, str):
        return value + "x"
    if isinstance(value, (list, tuple)) and value:
        return type(value)(value[:-1])
    if isinstance(value, (set, frozenset)) and value:
        return type(value)(sorted(value, key=repr)[:-1])
    if isinstance(value, dict) and value:
        return dict(list(value.items())[:-1])
    return None


def _identical(a, b) -> bool:
    """The same values in the same order, with the same types and labels. False when it cannot be told."""
    if type(a) is not type(b):
        return False
    library = type(a).__module__.split(".")[0]
    try:
        if library == "pandas":
            import pandas as pd
            check = {pd.DataFrame: pd.testing.assert_frame_equal, pd.Series: pd.testing.assert_series_equal}.get(type(a))
            if check is None:
                return False
            check(a, b, check_exact=True)
            return True
        if library == "polars":
            schema = getattr(a, "schema", getattr(a, "dtype", None))
            return schema == getattr(b, "schema", getattr(b, "dtype", None)) and bool(a.equals(b))
        if library == "numpy":
            import numpy as np
            return a.dtype == b.dtype and a.shape == b.shape and bool(np.array_equal(a, b, equal_nan=a.dtype.kind in "fc"))
    except Exception:
        return False
    return False


def _same_name(a, b) -> bool:
    """Whether a Polars expression or column already had the name that `alias` gave it."""
    if type(a) is not type(b) or type(a).__module__.split(".")[0] != "polars":
        return False
    try:
        if type(a).__name__ == "Expr":
            return a.meta.output_name() == b.meta.output_name()
        return type(a).__name__ == "Series" and a.name == b.name
    except Exception:   # the name depends on the data it is applied to
        return False


def _restates(parsed, fn, index: int, make, run, inputs: int, deadline: float) -> bool:
    """Whether the step gave exactly what it was given, every time it ran on rows (`x.sort_values("k")` on totals that
    are already in that order, `.astype("float64")` on floats). Leaving such a step out then changes nothing for any
    input of this shape, so not seeing it is not a gap. The generated tables hold unsorted and empty values, so a step
    that does something does it on one of them."""
    seen = {"same": 0, "other": 0}

    def compare(with_step, without):
        if make.restates == "name":   # an expression has no rows: its name is all that `alias` sets
            seen["same" if _same_name(with_step, without) else "other"] += 1
            return with_step
        try:
            rows, rows_without = len(with_step), len(without)
        except TypeError:
            seen["other"] += 1
            return with_step
        if rows or rows_without:
            if not _identical(with_step, without):
                seen["other"] += 1
            elif rows > 1:
                seen["same"] += 1
        return with_step

    code = _mutant_code(parsed, fn, index, lambda t: ast.Call(ast.Name("__fw_same__", ast.Load()), [t, make(t)], []))
    if code is None:
        return False
    original, scope = fn.__code__, fn.__globals__
    scope["__fw_same__"], fn.__code__ = compare, code
    try:
        for i in range(inputs):
            if seen["other"] or time.monotonic() > deadline:
                return False
            try:
                run(i)
            except Exception:
                continue
    finally:
        fn.__code__ = original
        scope.pop("__fw_same__", None)
    return not seen["other"] and seen["same"] >= _RESTATE_CALLS


def blind_parts(old_fn, new_fn, run_old, run_new, old_results: list, new_results: list, ordered: bool,
                cross: bool = False, typed: bool = False) -> tuple[list[str], int]:
    """Break every changed part and re-run. `run_old` / `run_new` run a side on one input (index) and return its
    Table; the results lists hold the unbroken outputs. Returns (parts no input can see, broken versions tried)."""
    mutants = []   # (label, apply, undo, run, base, restated)
    seen_old_names = set()
    for old, new, po, pn in _pairs(old_fn, new_fn):
        for fn, parsed, other, run, base, side in ((new, pn, po, run_new, new_results, "new"),
                                                   (old, po, pn, run_old, old_results, "old")):
            made = 0
            for label, index, make in _mutations(parsed[1], other[1], ordered, cross):
                if made >= MUTANTS:
                    break
                code = _mutant_code(parsed, fn, index, make)
                if code is None:
                    continue
                made += 1
                original = fn.__code__
                kind = getattr(make, "restates", None)
                if kind == "type" and not typed:   # guessed column types may hide what a conversion does on real data
                    kind = None
                again = None if kind is None else (parsed, fn, index, make)
                mutants.append((f"{label} ({side} code)",
                                lambda fn=fn, code=code: setattr(fn, "__code__", code),
                                lambda fn=fn, original=original: setattr(fn, "__code__", original), run, base, again))
    # constants of the module that the change edited and the function reads
    old, new = _target(old_fn), _target(new_fn)
    for name in new.__code__.co_names:
        if name in seen_old_names or name not in new.__globals__ or name not in old.__globals__:
            continue
        seen_old_names.add(name)
        a, b = old.__globals__[name], new.__globals__[name]
        changed = _perturbed(b)
        if changed is None or type(a) is not type(b) or repr(a) == repr(b):
            continue
        mutants.append((f"the value of {name} changed",
                        lambda name=name, changed=changed: new.__globals__.__setitem__(name, changed),
                        lambda name=name, b=b: new.__globals__.__setitem__(name, b), run_new, new_results, None))

    # a broken version that raises on every input only shows that the line runs, so it is no evidence either way
    blind, started, tried = [], time.monotonic(), 0
    for label, apply, undo, run, base, again in mutants:
        if time.monotonic() - started > BUDGET:
            blind.append(f"{len(mutants) - tried} more changed parts were not tested within {int(BUDGET)} seconds")
            break
        tried += 1
        apply()
        ran = raised = False
        try:
            for i, expected in enumerate(base):
                if expected is None or time.monotonic() - started > BUDGET:
                    continue
                try:
                    got = run(i)
                except Exception:
                    raised = True
                    continue
                ran = True
                if compare_tables(expected, got, ordered):
                    break
            else:
                if ran and not raised:   # raising on some inputs only: the data does tell the two apart
                    undo()
                    if again is None or not _restates(*again, run, len(base), started + BUDGET):
                        blind.append(label)
        finally:
            undo()
    return blind, tried
