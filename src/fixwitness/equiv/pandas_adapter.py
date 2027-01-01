"""pandas adapter for the equivalence core.

Artifacts are functions addressed as ``path/to/file.py:function`` taking one DataFrame (or the
tables as keyword arguments named after the parameters) and returning a DataFrame, Series or value.

Two uses, one adapter:

* before/after check: ``load(path, "before")`` and ``load(path_after, "after")`` are two versions.
* invariance check: ``PandasAdapter(perturb_after="reversed")`` runs the SAME function on the same
  rows, but with different index labels on the "after" side. A pandas function should not depend
  on index labels unless it says so; GH#59350 is a result that did.

Inputs are built as DataFrames so index labels and tz-aware timestamps are real, then results are
turned back into the core's plain ``Table`` so one rule set compares everything.
"""

from __future__ import annotations

import functools
import inspect

import importlib.util
import re
import textwrap
from dataclasses import dataclass, field
from pathlib import Path

from .adapter import Table, Unrepresentable, register
from .observe import _changed, reach_tables, snapshot, with_parts
from .generate import (
    _parse_iso_temporal,
    date_cutoff_tables,
    extract_date_cutoffs,
    big_int_tables,
    float_skew_tables,
    tie_and_dense_tables,
    generate_inputs,
    harvest_py_strings,
    source_literals,
    string_literal_tables,
)

INDEX_MODES = ("default", "reversed", "shuffled", "offset", "duplicate")
_IMPORT = re.compile(r"^\s*(?:from|import)\s+pandas\b", re.M)


_SPARK_IMPORT = re.compile(r"^\s*(?:from|import)\s+pyspark\b", re.M)


def _has_module(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _claims(text: str) -> bool:
    """Imports this library and not PySpark (a file that uses PySpark is the PySpark adapter's, as in `check`)."""
    return bool(_IMPORT.search(text)) and not _SPARK_IMPORT.search(text)


def _labels(mode: str, n: int) -> list:
    if mode == "default":
        return list(range(n))
    if mode == "reversed":
        return list(range(n - 1, -1, -1))
    if mode == "shuffled":  # deterministic rotation + swap, not random: proofs must replay
        idx = list(range(n))
        idx = idx[n // 2:] + idx[:n // 2]
        return idx[::-1] if n % 2 else idx
    if mode == "offset":
        return list(range(10, 10 + n))
    if mode == "duplicate":
        return [0] * n
    raise ValueError(f"unknown index mode {mode!r}; use one of {', '.join(INDEX_MODES)}")


@dataclass
class _Artifact:
    fn: object
    index_mode: str = "default"
    name: str = ""
    force_col_check: bool = False
    added: dict = field(default_factory=dict)   # this side's names on library classes (namespaces)


def to_frame(table: Table, schema: dict | None, index_mode: str = "default"):
    """A DataFrame for one generated table. Raises Unrepresentable when pandas cannot hold a value
    (a date past pandas' range, an int past 64 bits); the engine then skips that input."""
    import pandas as pd
    try:
        return _to_frame(table, schema, index_mode, pd)
    except (OverflowError, ValueError, TypeError) as exc:
        raise Unrepresentable(f"{type(exc).__name__}: {exc}") from exc


NULLABLE_INT_AS_FLOAT = False   # set only by the engine's Int64 check: build int columns holding nulls as float NaN


def _to_frame(table, schema, index_mode, pd):
    df = pd.DataFrame(list(table.rows), columns=[tuple(c) if isinstance(c, list) else c for c in table.columns])
    for c, kind in (schema or {}).items():
        if c not in df.columns:
            continue
        i = list(table.columns).index(c)
        col = [r[i] for r in table.rows]
        if kind == "timestamp":
            df[c] = pd.to_datetime(df[c], utc=True)  # naive values are read as UTC
        elif kind == "date":
            df[c] = pd.to_datetime(df[c])
        elif kind == "int":
            # build from the exact Python ints: going through float64 loses 64-bit values
            has_null = any(v is None for v in col)
            if has_null and NULLABLE_INT_AS_FLOAT:
                df[c] = pd.array([float("nan") if v is None else v for v in col], dtype="float64")
                continue
            arr = pd.array(col, dtype="Int64")
            df[c] = arr if has_null else arr.to_numpy(dtype="int64")
        elif kind == "float":
            df[c] = df[c].astype("float64")
    df.index = _labels(index_mode, len(df))
    return df


def _ndarray_to_table(arr) -> Table | None:
    if type(arr).__module__.startswith("numpy") and hasattr(arr, "ndim") and hasattr(arr, "tolist"):
        if arr.ndim == 0:
            return Table(["value"], [(_py(arr.item()),)])
        if arr.ndim == 1:
            return Table(["value"], [(_py(v),) for v in arr.tolist()])
        if arr.ndim == 2:
            cols = [str(i) for i in range(arr.shape[1])]
            return Table(cols, [tuple(_py(v) for v in row) for row in arr.tolist()])
    return None


_ADDRESS_REPR = __import__("re").compile(r" at 0x[0-9a-f]{6,}>")


def _dtype_name(dtype) -> str:
    """The dtype as text. An ordered categorical names its order, which decides sorting and comparisons."""
    if str(dtype) == "category":   # the categories and their order decide sorting, grouping and codes
        kind = "category ordered " if dtype.ordered else "category "
        return kind + repr(list(dtype.categories)).replace("|", "/")
    return str(dtype)


def to_table(result, cross_framework: bool = False) -> Table:
    arr_table = _ndarray_to_table(result)
    if arr_table is not None:
        return arr_table
    import pandas as pd
    if isinstance(result, pd.Index):
        result = result.to_series(index=range(len(result)))
    elif isinstance(result, pd.api.extensions.ExtensionArray):
        result = pd.Series(result)
    if type(result).__module__.startswith("polars"):
        from .polars_adapter import to_table as polars_table
        return polars_table(result, cross_framework)
    if isinstance(result, pd.Series):
        result = result.to_frame("value" if cross_framework or result.name is None else result.name)
    if isinstance(result, pd.DataFrame):
        df = result
        has_named_or_multi = isinstance(df.index, pd.MultiIndex) or any(n is not None for n in df.index.names)
        has_nondefault = not (
            isinstance(df.index, pd.RangeIndex)
            and df.index.start == 0
            and df.index.step == 1
            and df.index.name is None
        ) and not df.index.equals(pd.RangeIndex(len(df)))   # .equals: an Int64 index holding NA cannot be compared as a list
        if (has_named_or_multi or has_nondefault) and not cross_framework:  # polars has no index: it is not data there
            if "index" in df.columns and df.index.name is None and not isinstance(df.index, pd.MultiIndex):
                df = df.copy()
                df.index.name = "__index__"
            df = df.reset_index()
        if cross_framework and all(n is not None and n not in df.columns for n in df.index.names):
            df = df.reset_index()   # a named index (group keys) is data, and Polars has it as columns
        cols = ["/".join(map(str, c)) if isinstance(c, tuple) else str(c) for c in df.columns]
        rows = [tuple(_py(v) for v in r) for r in df.itertuples(index=False, name=None)]
        if cross_framework:  # a pandas NaN is a polars null
            rows = [tuple(None if isinstance(v, float) and v != v else midnight_as_date(v) for v in r) for r in rows]
        dtypes = None if cross_framework else ("pandas", [_dtype_name(d) for d in df.dtypes])
        return Table(cols, rows, dtypes=dtypes)
    if not (inspect.isroutine(result) or isinstance(result, (type, functools.partial))) and getattr(result, "__dict__", None):
        from .values import describe
        text = describe(result)
        if text is not None:
            return Table(["value"], [(text,)])
    if callable(result) or _ADDRESS_REPR.search(repr(result)[:200_000]):   # a closure or an object: its repr holds a memory address, not data
        raise Unrepresentable(f"the function returns {type(result).__name__}, which is not data to compare")
    if isinstance(result, (tuple, list, dict)):
        if cross_framework:
            from .moves import result_text
            return Table(["value"], [(result_text(result),)])
        return Table(["value"], [(str(_py(result)),)])   # the printed form; the values inside are in parts (observe.py)
    return Table(["value"], [(_py(result),)])


def midnight_as_date(v):
    """pandas has no date type: across libraries a naive timestamp at midnight is the date."""
    from datetime import datetime, time
    if isinstance(v, datetime) and v.tzinfo is None and v.time() == time() and not getattr(v, "nanosecond", 0):
        return v.date()
    return v


def _py(v):
    import pandas as pd
    if v is pd.NA or v is pd.NaT:
        return None
    if isinstance(v, pd.Timestamp):
        return v.to_pydatetime()
    if hasattr(v, "item") and not isinstance(v, (str, bytes)):
        try:
            return v.item()
        except (ValueError, TypeError):
            pass
    return v


def _split(path: str) -> tuple[str, str | None]:
    file, sep, func = path.rpartition(":")
    if sep and file and not (len(file) == 1 and func.startswith(("\\", "/"))):  # not a drive letter
        return file, func
    return path, None


def _pick(mod, func: str | None, file: str):
    if func:
        owner, *rest = func.split(".")
        got = getattr(mod, owner)
        for name in rest:
            if inspect.isfunction(inspect.getattr_static(got, name, None)) and inspect.isclass(got):
                if len(rest) == 1:
                    from .methods import method_target
                    return method_target(mod, func)
                raise ValueError(f"{func} is a method: generated inputs cannot build the object it runs on (use --from-tests)")
            got = getattr(got, name)
        return got
    fns = [f for n, f in vars(mod).items()
           if inspect.isfunction(f) and f.__module__ == mod.__name__ and not n.startswith("_")]
    if len(fns) != 1:
        names = ", ".join(f.__name__ for f in fns) or "none"
        raise ValueError(f"{file} defines {len(fns)} public functions ({names}); write FILE.py:FUNCTION")
    return fns[0]


_TIME = re.compile(r"(date|time|_at$|^ts$|_ts$|timestamp)", re.I)
_INSTANT = re.compile(r"(time|_at$|^ts$|_ts$|timestamp)", re.I)


def _kind_for(name: str, is_key: bool = False) -> str:
    """A *date* name (GAME_DATE) is a naive date column; an instant name (created_at, ts) is a UTC timestamp.
    Code that compares a date column with a naive pd.Timestamp crashes on tz-aware values, so the two are not the same kind."""
    if _INSTANT.search(name):
        return "timestamp"
    if _TIME.search(name):
        return "date"
    return "str" if (is_key or _KEYISH.search(name)) else "int"
_KEYISH = re.compile(r"(^id$|_id$|name|group|key|type|status|code|city|country|category|label)", re.I)
_LITERALS = [
    re.compile(r"\[\s*[\"']([A-Za-z_]\w*)[\"']\s*\]"),                 # df["x"]
    re.compile(r"\.get\(\s*[\"']([A-Za-z_]\w*)[\"']"),                 # df.get("x")
    re.compile(r"\[\s*\[([^\]]*)\]\s*\]"),                             # df[["x", "y"]]
    re.compile(r"(?:groupby|sort_values|drop_duplicates|merge|pivot_table)\(([^)]*)\)"),
    re.compile(r"\b(?:on|by|subset|columns|index|values|key)\s*=\s*(\[[^\]]*\]|[\"'][^\"']+[\"'])"),
    re.compile(r"\.(?:agg|aggregate)\(\s*\{([^}]*)\}"),
]
_STR = re.compile(r"[\"']([A-Za-z_]\w*)[\"']")
# keyword arguments whose string value names a column; every other keyword string (kind="mergesort", how="inner",
# keep="first", na_position="last") is an option value, not a column
_COLUMN_KWARGS = ("by", "on", "subset", "columns", "index", "values", "key", "left_on", "right_on", "id_vars", "value_vars")
_OPTION_KWARG = re.compile(r"\b(?!(?:%s)\s*=)[A-Za-z_]\w*\s*=\s*(?:\"[^\"]*\"|'[^']*')" % "|".join(_COLUMN_KWARGS))
_SUFFIXES = re.compile(r"\bsuffixes\s*=\s*\([^)]*\)?")  # suffixes=("_x", "_y"): the call regex stops at its first ")"


# name=("column", function): the function is a string, a lambda or a name
_NAMED_AGG = re.compile(r"\b([A-Za-z_]\w*)\s*=\s*\(\s*[\"']([A-Za-z_]\w*)[\"']\s*,\s*(?:[\"']([a-z]+)[\"']|lambda\b|[A-Za-z_][\w.]*\s*\))")


def guess_schema(source: str) -> dict:
    cols: dict[str, str] = {}
    keys = set()
    for rx in _LITERALS:
        for m in rx.finditer(source):
            chunk = _OPTION_KWARG.sub("", _SUFFIXES.sub("", m.group(1)))
            for name in _STR.findall(chunk) or ([chunk] if re.fullmatch(r"[A-Za-z_]\w*", chunk) else []):
                if name in ("sum", "mean", "max", "min", "count", "first", "last", "inner", "left", "right", "outer"):
                    continue
                cols.setdefault(name, "int")
                if rx.pattern.startswith("(?:groupby"):
                    keys.add(name)
    for c in cols:
        cols[c] = _kind_for(c, c in keys)
    # agg(total=("amount", "sum")): "amount" is read from the input, "total" is made by the code
    for out, col, fn in _NAMED_AGG.findall(source):
        if out in _COLUMN_KWARGS or out == "suffixes":
            continue
        cols.setdefault(col, _kind_for(col) if fn in ("first", "last", "nunique", "count", "size") else "float")
        if out != col and not re.search(r"\[\s*[\"']%s[\"']\s*\](?!\s*=)" % out, source):
            cols.pop(out, None)
    return cols


def module_constant_columns(module_source: str) -> dict:
    """Column-like string constants from module-level assignments (e.g. ``EFFICIENCY = {"E": ("FGM", "FGA")}``).

    Only used when the function body itself names no column; extra columns only widen the generated tables."""
    import ast
    try:
        tree = ast.parse(module_source)
    except SyntaxError:
        return {}
    out: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)) and node.value is not None:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(isinstance(t, ast.Name) and t.id.startswith("__") and t.id.endswith("__") for t in targets):
                continue   # __all__ lists the module's own functions, not columns
            keys_skipped = {id(k) for sub in ast.walk(node.value) if isinstance(sub, ast.Dict) for k in sub.keys if k is not None}
            for sub in ast.walk(node.value):
                if id(sub) in keys_skipped:  # a dict key such as {"EFF_FG": ("FGM", "FGA")} names an output, not an input
                    continue
                if isinstance(sub, ast.Constant) and isinstance(sub.value, str) and re.fullmatch(r"[A-Za-z_]\w*", sub.value):
                    out.setdefault(sub.value, _kind_for(sub.value))
    return out


def param_driven_schema(fn) -> dict:
    """A generic schema for functions whose columns arrive as parameters (``column: str``, ``cols: list[str]``)."""
    from .callargs import _ann
    ps = list(inspect.signature(fn).parameters.values())[1:]
    if any(p.default is inspect.Parameter.empty and any(w in _ann(p) for w in ("str", "list", "sequence")) for p in ps):
        return {"a": "int", "b": "float", "c": "str"}
    return {}


_AXIS_OPS = re.compile(r"\.(?:max|min|sum|mean|median|std|var|nlargest|nsmallest|idxmax|idxmin)\s*\(")
_FLOAT_OPS = re.compile(r"(?:\.astype\(\s*float|float\s*\(|\.isna\s*\(|\.notna\s*\(|\.round\s*\(|/\s*df\[)")


def _upgrade_numeric_kinds(cols: dict, source: str) -> dict:
    """Int columns become float when the code divides, casts to float or tests for NaN, so those paths are reachable."""
    if _FLOAT_OPS.search(source):
        return {c: ("float" if k == "int" else k) for c, k in cols.items()}
    return cols


def _referenced_module_columns(fn, src: str) -> dict:
    """Column-like strings in module-level list/tuple/set/dict constants that `fn` names (e.g. ERR_TARGETS)."""
    import ast
    globs = getattr(fn, "__globals__", {}) or {}
    try:
        tree = ast.parse(textwrap.dedent(src))
    except SyntaxError:
        return {}
    out: dict[str, str] = {}
    for name in {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}:
        val = globs.get(name)
        if isinstance(val, (list, tuple, set, frozenset)):
            for item in val:
                if isinstance(item, str) and re.fullmatch(r"[A-Za-z_]\w*", item):
                    out.setdefault(item, _kind_for(item))
        elif isinstance(val, dict):
            # {source column: new column}: the keys are read from the input
            renames = val and all(isinstance(v, str) for v in val.values())
            for v in [*val.values(), *(val if renames else ())]:
                for item in (v if isinstance(v, (list, tuple, set)) else (v,)):
                    if isinstance(item, str) and re.fullmatch(r"[A-Za-z_]\w*", item):
                        out.setdefault(item, _kind_for(item))
    return out


def infer_from_function(fn, guess=None) -> dict:
    """guess_schema on the function source, then referenced module constants, then module constants, then a
    parameter-driven default, then a generic wide table for frame-wide reductions."""
    try:
        src = inspect.getsource(fn)
    except (OSError, TypeError):
        return {}
    cols = (guess or guess_schema)(src)
    written = set(re.findall(r"\[\s*[\"']([A-Za-z_]\w*)[\"']\s*\]\s*=(?!=)", src)) | set(re.findall(r"\[\s*f[\"'](\w*)", src))
    # columns the code names directly stay (even when it also assigns them); columns found only through module-level
    # constants are inputs only if the code does not write them
    for c, k in _referenced_module_columns(fn, src).items():
        if c not in written:
            cols.setdefault(c, k)
    if not cols:
        try:
            cols = module_constant_columns(Path(inspect.getsourcefile(fn)).read_text(encoding="utf-8"))
        except (OSError, TypeError):
            cols = {}
        cols = {c: k for c, k in cols.items() if c not in written}
    if not cols:
        cols = param_driven_schema(fn)
    if not cols and _AXIS_OPS.search(src):
        cols = {"u1": "float", "u2": "float", "u3": "float"}
    return _upgrade_numeric_kinds(cols, src)




def with_unique_tables(tables: list[Table], schema: dict) -> list[Table]:
    """Add tables whose int/str columns hold distinct non-null values (a real key column is unique): code that
    expects one row per key (joins, set_index, loc lookups) crashes or is vacuous on repeated-key tables only."""
    cols = list(schema)
    out = list(tables)
    for rows in (3, 5):
        data = []
        for i in range(rows):
            row = []
            for c in cols:
                k = schema[c]
                row.append(i + 1 if k == "int" else f"k{i}" if k == "str" else float(i) + 0.5 if k == "float" else None)
            data.append(tuple(row))
        if any(v is not None for r in data for v in r):
            out.append(Table(cols, data))
    # same, with one NULL cell in the last row's non-key columns
    base = out[-1]
    if len(cols) > 1:
        out.append(Table(cols, [r if n < len(base.rows) - 1 else (r[0],) + (None,) * (len(r) - 1)
                                for n, r in enumerate(base.rows)]))
    return out


def _args_hints(given: object) -> tuple[list, list[str]]:
    """Extract date/timestamp values and dict string keys from module FIXWITNESS_ARGS."""
    from datetime import date, datetime
    temporals: list = []
    keys: list[str] = []
    if not isinstance(given, dict):
        return temporals, keys
    for val in given.values():
        if isinstance(val, (date, datetime)):
            temporals.append(val)
        elif isinstance(val, str):
            parsed = _parse_iso_temporal(val)
            if parsed is not None:
                temporals.append(parsed)
            elif val and len(val) <= 60 and "\n" not in val and val not in keys:
                keys.append(val)  # a plain string argument (target code, prefix): place it, and variants, in string columns
        elif isinstance(val, dict):
            for k in val:
                if isinstance(k, str) and k and len(k) <= 60 and k not in keys:
                    keys.append(k)
    return temporals, keys


class PandasAdapter:
    name = "pandas"

    def __init__(self, perturb_after: str | None = None):
        self._schema_hint = None
        self.perturb_after = perturb_after
        self._edited: set = set()   # arguments changed in place where that is not compared (pandas to Polars)
        self.schema: dict = {}
        self.cross_framework = False  # set by the engine for pandas<->polars pairs
        self.index_variant = True

    def detect(self, path: str) -> bool:
        if not _has_module("pandas"):
            return False
        p = Path(path.split(":", 1)[0])
        return p.suffix == ".py" and p.exists() and _claims(p.read_text(encoding="utf-8"))

    def load(self, path: str, side: str) -> _Artifact:
        file, func = _split(path)
        # the adapter is a process-wide singleton: start a new comparison from empty, or literals from earlier files leak into this one
        prev = [] if side == "before" else list(getattr(self, "_literals", []))
        self._literals = list(dict.fromkeys(prev + source_literals(file)))
        src_text = Path(file).read_text(encoding="utf-8")
        from . import namespaces
        from .repoload import load_module
        with namespaces.loading("pandas") as added:   # names this side puts on the library's classes
            mod = load_module(file, f"fw_pandas_{side}_{abs(hash(file))}", func.split(".")[0] if func else None)
        fn = _pick(mod, func, file)
        self._schema_hint = getattr(mod, "SCHEMA", None)
        arg_temps, arg_keys = _args_hints(getattr(mod, "FIXWITNESS_ARGS", None))
        d_new, ts_new = extract_date_cutoffs(src_text, extra_cutoffs=arg_temps)
        prev_d, prev_ts = ([], []) if side == "before" else getattr(self, "_date_cutoffs", ([], []))
        self._date_cutoffs = (list(dict.fromkeys(prev_d + d_new)), list(dict.fromkeys(prev_ts + ts_new)))
        s_new, col_s_new = harvest_py_strings(src_text)
        prev_s = [] if side == "before" else list(getattr(self, "_str_literals", []))
        self._str_literals = list(dict.fromkeys(prev_s + s_new + arg_keys))
        prev_col_s = {} if side == "before" else {k: list(v) for k, v in getattr(self, "_col_str_literals", {}).items()}
        for k, vs in col_s_new.items():
            prev_col_s[k] = list(dict.fromkeys(prev_col_s.get(k, []) + vs))
        self._col_str_literals = prev_col_s
        mode = self.perturb_after if side == "after" and self.perturb_after else "default"
        return _Artifact(fn, mode, f"{file}:{func}", added=added)

    def infer_schema(self, artifact: _Artifact) -> dict:
        """The module's own ``SCHEMA = {"col": "kind"}`` if it has one, else a guess from the code.

        The guess (heuristic, not a type check): columns are the string literals used as
        ``df["x"]``, ``groupby("x")``, ``on="x"``, ``agg({"x": ...})`` and similar; names that look
        like times become timestamp, grouping/join keys and id/name-like names become str,
        everything else int. Wrong guesses are fixed by passing a schema or adding SCHEMA.
        """
        hint = getattr(self, "_schema_hint", None)
        if isinstance(hint, dict) and hint:
            return dict(hint)
        built = getattr(artifact.fn, "__fw_schema__", None)
        if built:
            return dict(built)
        return infer_from_function(artifact.fn)

    def make_inputs(self, schema: dict, sample: Table | None, n: int) -> list[Table]:
        self.schema = dict(schema)
        literals = tuple(getattr(self, "_literals", ()))
        base = with_unique_tables(generate_inputs(schema, sample, n, literals=literals), schema) + reach_tables(schema, literals)
        d_cuts, ts_cuts = getattr(self, "_date_cutoffs", ([], []))
        extra = (
            float_skew_tables(schema)
            + string_literal_tables(schema, getattr(self, "_str_literals", []), getattr(self, "_col_str_literals", {}))
            + date_cutoff_tables(schema, d_cuts, ts_cuts)
        )
        return base + extra[:10] + tie_and_dense_tables(schema) + big_int_tables(schema)

    def run(self, artifact: _Artifact, inputs: list[Table]) -> Table:
        from . import moves, namespaces
        from .callargs import bind, combine, frame_variants, invoke, tables_for
        namespaces.use(artifact.added)
        tables = tables_for(artifact.fn, inputs)
        cons = getattr(self, "constraints", None)
        if cons:   # declared constraints: derived frames (shifted, duplicated keys) and every variant must be legal (pyconstraints)
            from .callargs import frame_params
            from .pyconstraints import repair_frames
            fp = frame_params(artifact.fn)
            tables = repair_frames(tables, fp, cons, self.schema) or tables

        def once(tabs, index_mode):
            moves.set_source(tabs[0] if tabs else None)
            frames = [None if t is None else to_frame(t, self.schema, index_mode) for t in tabs]
            kwargs = bind(artifact.fn, frames, self.schema)
            from .callargs import keyed_frame_params, key_for
            for pname in keyed_frame_params(artifact.fn):   # the function reads the key from the frame's index: give it one
                fr, col = kwargs.get(pname), key_for(artifact.fn, kwargs, self.schema)
                if fr is not None and col in getattr(fr, "columns", ()):
                    kwargs[pname] = fr.set_index(col, drop=False)
                    kwargs[pname].index.name = None
            # a side run with other index labels on purpose (perturb_after) would "change" its argument differently by design
            snaps = {} if self.perturb_after else snapshot(kwargs)
            result = invoke(artifact.fn, kwargs)
            out = to_table(result, self.cross_framework)
            if self.cross_framework and type(result).__name__ in ("DataFrame", "Series"):
                # Polars returns a new frame where pandas edited the caller's: the returned value carries the work
                self._edited.update(name for name, was in snaps.items() if _changed(was, kwargs[name]))
                snaps = {}
            return with_parts(out, result, kwargs, snaps, lambda v: to_table(v, self.cross_framework))

        outs = [once(tables, artifact.index_mode)]
        # the input each entry of outs ran on (entry 0 = the given inputs), so a counterexample can name the variant's input
        self._last_run_inputs = [tables]
        if getattr(self, "default_only", False):   # engine's Int64 check: the plain frames only, no variants
            return outs[0]
        variants = frame_variants(artifact.fn, tables, self.schema, getattr(artifact, "force_col_check", False))
        if cons:
            variants = [v for v in (repair_frames(v, fp, cons, self.schema) for v in variants) if v is not None]
        extra = [(t, artifact.index_mode) for t in variants]
        if not self.cross_framework and self.index_variant:
            # Same data, non-default index: code that resets, drops, aligns on or returns the index differs here.
            extra.append((tables, "shuffled"))
        for tabs, mode in extra:
            try:
                res = once(tabs, mode)
            except Unrepresentable:
                continue
            except Exception as exc:  # same exception text on both sides means no difference
                # an exception message is wording, not behaviour; between pandas and Polars even the type is the framework's own
                res = Table(["__error__"], [("error" if self.cross_framework else type(exc).__name__,)])
            outs.append(res)
            self._last_run_inputs.append(tabs)
        return combine(outs)


register(PandasAdapter())
