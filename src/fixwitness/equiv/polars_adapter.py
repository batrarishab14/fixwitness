"""Polars adapter for the equivalence core.

Artifacts are functions addressed as ``path/to/file.py:function`` taking one DataFrame (or the
tables as keyword arguments named after the parameters) and returning a DataFrame, LazyFrame,
Series or scalar. A module may define ``SCHEMA = {"col": "kind"}`` to say what to generate.

Inputs are real Polars frames with explicit dtypes, so nulls, NaN, tz-aware datetimes and empty
frames behave as they do in Polars. Results go back into the core's plain ``Table`` so the shared
rules (null == NaN == NaT, float tolerance, order ignored unless asked) compare every stack alike.
Polars is imported lazily; without it the adapter registers but ``detect`` returns False.
"""

from __future__ import annotations

import functools
import inspect

import importlib.util
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .adapter import Unrepresentable, Table, register
from .observe import reach_tables, snapshot, with_parts
from .generate import (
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
from .pandas_adapter import _args_hints, _kind_for, _has_module, _ndarray_to_table, _pick, _split, midnight_as_date

_IMPORT = re.compile(r"^\s*(?:from|import)\s+polars\b", re.M)
_COL = re.compile(r"""pl\.col\(\s*["']([A-Za-z_]\w*)["']\s*\)|\[\s*["']([A-Za-z_]\w*)["']\s*\]""")
_TIME = re.compile(r"(date|time|_at$|^ts$|_ts$|timestamp)", re.I)
_KEYISH = re.compile(r"(^id$|_id$|name|group|key|type|status|code|city|country|category|label)", re.I)


_SPARK_IMPORT = re.compile(r"^\s*(?:from|import)\s+pyspark\b", re.M)


def _claims(text: str) -> bool:
    """Imports this library and not PySpark (a file that uses PySpark is the PySpark adapter's, as in `check`)."""
    return bool(_IMPORT.search(text)) and not _SPARK_IMPORT.search(text)


_KEYCALL = re.compile(r"(?:group_by|sort|unique|join|partition_by)\(([^)]*)\)")
_STR = re.compile(r"[\"']([A-Za-z_]\w*)[\"']")


# option keywords (suffix="_right", validate="m:1") carry strings that are not columns
_OPTION_KWARG = re.compile(r"\b(?!(?:by|on|subset|left_on|right_on|index|columns|values)\s*=)[A-Za-z_]\w*\s*=\s*(?:\"[^\"]*\"|'[^']*')")


def guess_schema(source: str) -> dict:
    cols: dict[str, str] = {}
    for m in _KEYCALL.finditer(source):
        for name in _STR.findall(_OPTION_KWARG.sub("", m.group(1))):
            if name not in ("inner", "left", "right", "full", "outer", "first", "last", "any", "none"):
                cols[name] = _kind_for(name)
    for m in _COL.finditer(source):
        name = m.group(1) or m.group(2)
        cols[name] = _kind_for(name)
    return cols


@dataclass
class _Artifact:
    fn: object
    name: str = ""
    force_col_check: bool = False
    added: dict = field(default_factory=dict)   # this side's names on library classes (namespaces)


def _dtype(kind: str):
    import polars as pl
    return {"int": pl.Int64, "float": pl.Float64, "str": getattr(pl, "String", None) or pl.Utf8, "bool": pl.Boolean,
            "date": pl.Date, "timestamp": pl.Datetime("us", "UTC"), "decimal": pl.Decimal(38, 2)}[kind]


def to_frame(table: Table, schema: dict | None, nan_as_null: bool = False):
    import polars as pl
    schema = schema or {}
    data = {}
    for j, c in enumerate(table.columns):
        vals = [r[j] for r in table.rows]
        if nan_as_null:  # pl.from_pandas reads a pandas NaN as null; the pandas side of a migration sees the same value as missing
            vals = [None if isinstance(v, float) and v != v else v for v in vals]
        if schema.get(c) == "timestamp":  # naive values are read as UTC, as in the pandas adapter
            vals = [None if v is None else (v if v.tzinfo else v.replace(tzinfo=timezone.utc)) for v in vals]
        data[c] = pl.Series(c, vals, dtype=_dtype(schema[c]) if c in schema else None, strict=False)
    return pl.DataFrame(data)


_ADDRESS_REPR = __import__("re").compile(r" at 0x[0-9a-f]{6,}>")


def to_table(result, cross_framework: bool = False) -> Table:
    arr_table = _ndarray_to_table(result)
    if arr_table is not None:
        return arr_table
    import polars as pl
    if isinstance(result, pl.LazyFrame):
        result = result.collect()
    if isinstance(result, pl.Series):
        result = result.to_frame("value" if cross_framework else (result.name or "value"))
    if isinstance(result, pl.DataFrame):
        rows = [tuple(_nan(_py(v), cross_framework) for v in r) for r in result.rows()]
        dtypes = None if cross_framework else ("polars", [str(d).replace("|", "/") for d in result.dtypes])
        return Table([str(c) for c in result.columns], rows, dtypes=dtypes)
    if type(result).__module__.startswith("pandas"):
        from .pandas_adapter import to_table as pandas_table
        return pandas_table(result, cross_framework)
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
    return Table(["value"], [(_nan(_py(result), cross_framework),)])


def _nan(v, cross_framework: bool):
    if cross_framework:
        v = midnight_as_date(v)
    """In Polars NaN is a number and null is missing (NaN spreads through a sum, null is skipped), so the shared "every
    NULL is the same" rule does not fit two Polars runs: NaN keeps its own value. Against pandas, its NaN is a null."""
    if isinstance(v, float) and v != v:
        return None if cross_framework else "NaN"
    return v


def _py(v):
    if isinstance(v, (list, tuple)):
        return str([_py(x) for x in v])
    if isinstance(v, dict):
        return str({k: _py(x) for k, x in v.items()})
    if hasattr(v, "item") and not isinstance(v, (str, bytes)):
        try:
            return v.item()
        except (ValueError, TypeError):
            pass
    return v


class PolarsAdapter:
    name = "polars"

    def __init__(self):
        self.schema: dict = {}
        self.cross_framework = False  # set by the engine for pandas<->polars pairs
        self._schema_hint = None

    def detect(self, path: str) -> bool:
        if not _has_module("polars"):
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
        with namespaces.loading("polars") as added:   # names this side puts on the library's classes
            mod = load_module(file, f"fw_polars_{side}_{abs(hash(file))}", func.split(".")[0] if func else None)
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
        return _Artifact(_pick(mod, func, file), f"{file}:{func}", added=added)

    def infer_schema(self, artifact: _Artifact) -> dict:
        """Module ``SCHEMA`` if present, else a guess from ``pl.col("x")`` / ``df["x"]`` literals
        (heuristic: time-like names -> timestamp, key-like names -> str, others int)."""
        if isinstance(self._schema_hint, dict) and self._schema_hint:
            return dict(self._schema_hint)
        from .pandas_adapter import infer_from_function
        return infer_from_function(artifact.fn, guess_schema)

    def make_inputs(self, schema: dict, sample: Table | None, n: int) -> list[Table]:
        self.schema = dict(schema)
        from .pandas_adapter import with_unique_tables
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

        def once(tabs):
            moves.set_source(tabs[0] if tabs else None)
            frames = [None if t is None else to_frame(t, self.schema, self.cross_framework) for t in tabs]
            kwargs = bind(artifact.fn, frames, self.schema)
            snaps = snapshot(kwargs)
            result = invoke(artifact.fn, kwargs)
            out = to_table(result, self.cross_framework)
            return with_parts(out, result, kwargs, snaps, lambda v: to_table(v, self.cross_framework))

        outs = [once(tables)]
        # the input each entry of outs ran on (entry 0 = the given inputs), so a counterexample can name the variant's input
        self._last_run_inputs = [tables]
        if getattr(self, "default_only", False):   # engine's Int64 check: the plain frames only, no variants
            return outs[0]
        variants = frame_variants(artifact.fn, tables, self.schema, getattr(artifact, "force_col_check", False))
        if cons:
            variants = [v for v in (repair_frames(v, fp, cons, self.schema) for v in variants) if v is not None]
        for tabs in variants:
            try:
                res = once(tabs)
            except Exception as exc:
                # an exception message is wording, not behaviour; between pandas and Polars even the type is the framework's own
                res = Table(["__error__"], [("error" if self.cross_framework else type(exc).__name__,)])
            outs.append(res)
            self._last_run_inputs.append(tabs)
        return combine(outs)


register(PolarsAdapter())
