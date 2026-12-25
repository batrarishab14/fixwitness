"""PySpark adapter for the equivalence core.

Artifacts are functions addressed as ``path/to/file.py:function`` taking one DataFrame (or the tables
as keyword arguments named after the parameters) and returning a DataFrame (or a scalar). A module may
define ``SCHEMA = {"col": "kind"}`` to say what to generate.

Inputs are real Spark DataFrames with explicit types on a local session (``local[1]``, UTC session time
zone, one shuffle partition, UI off), so nulls, NaN and timestamps behave as they do in Spark. The
session is created once per process; the first run costs a few seconds of JVM start-up, so keep ``--n``
small. Results go back into the core's plain ``Table`` so the shared rules compare every stack alike.

If PySpark or a Java runtime is missing, ``load`` raises StackUnavailable and the check ends as
INCONCLUSIVE ("UNVERIFIED: ..."): nothing is run and nothing is claimed.
"""

from __future__ import annotations

import ast
import importlib.util
import inspect
import os
import re
import shutil
import textwrap
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from .adapter import StackUnavailable, Table, Unrepresentable, register
from .generate import generate_inputs, source_literals
from .pandas_adapter import _pick, _split

_IMPORT = re.compile(r"^\s*(?:from|import)\s+pyspark\b", re.M)
_COL = re.compile(r"""(?:F|functions)\.col\(\s*["']([A-Za-z_]\w*)["']\s*\)|\[\s*["']([A-Za-z_]\w*)["']\s*\]"""
                  r"""|(?:groupBy|groupby|orderBy|sort|dropDuplicates|select|withColumn|join)\(\s*["']([A-Za-z_]\w*)["']""")
_TIME = re.compile(r"(date|time|_at$|^ts$|_ts$|timestamp)", re.I)
_KEYISH = re.compile(r"(^id$|_id$|name|group|key|type|status|code|city|country|category|label)", re.I)

_SESSION = None
# code that names no column (it reads df.schema / df.columns, or only passes frames on) gets a small mixed-type frame
_GENERIC = {"id": "int", "name": "str", "amount": "float", "created_at": "timestamp"}


def available() -> str | None:
    """None when a local Spark session can start, else the reason it cannot."""
    if importlib.util.find_spec("pyspark") is None:
        return "pyspark is not installed (pip install pyspark)"
    if not (shutil.which("java") or os.environ.get("JAVA_HOME")):
        return "no Java runtime found (PySpark needs Java 17 or 21; set JAVA_HOME)"
    return None


def _spark():
    global _SESSION
    if _SESSION is None:
        from pyspark.sql import SparkSession
        _SESSION = (SparkSession.builder.master("local[1]").appName("fixwitness-equiv")
                    .config("spark.ui.enabled", "false").config("spark.sql.shuffle.partitions", "1")
                    .config("spark.sql.session.timeZone", "UTC").config("spark.driver.bindAddress", "127.0.0.1")
                    .getOrCreate())
        _SESSION.sparkContext.setLogLevel("ERROR")
    return _SESSION


_COL_CALLS = {"groupBy", "groupby", "orderBy", "sort", "dropDuplicates", "select", "withColumn", "drop", "agg", "sum", "avg", "mean",
              "min", "max", "first", "last", "count", "countDistinct", "collect_list", "collect_set", "col", "isNull", "isNotNull"}
_FLOATY = re.compile(r"(total|amount|price|value|rate|ratio|score|cost|revenue)", re.I)


def _kind_of(name: str) -> str:
    return "timestamp" if _TIME.search(name) else "str" if _KEYISH.search(name) else "float" if _FLOATY.search(name) else "int"


def _literal_columns(source: str) -> list[str]:
    """Every string literal passed to a column-taking call (`groupBy("a", "b")`, `F.sum("x")`, `select("a", "b")`)."""
    try:
        tree = ast.parse(textwrap.dedent(source))
    except SyntaxError:
        return []
    out: list[str] = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Call):
            f = n.func
            attr = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""
            if attr in _COL_CALLS:
                out += [a.value for a in n.args if isinstance(a, ast.Constant) and isinstance(a.value, str)
                        and re.fullmatch(r"[A-Za-z_]\w*", a.value) and a.value not in out]
    return out


def guess_schema(source: str) -> dict:
    cols: dict[str, str] = {}
    for m in _COL.finditer(source):
        name = m.group(1) or m.group(2) or m.group(3)
        cols[name] = _kind_of(name)
    for name in _literal_columns(source):
        cols.setdefault(name, _kind_of(name))
    # code that names a nested type (StructType, MapType, ArrayType) or is called flatten_struct/..._map/..._array works on
    # nested columns, which no column literal shows: add one of each named kind next to an id column
    nested = [k for k, t in (("struct", "StructType"), ("map", "MapType"), ("array", "ArrayType")) if t in source]
    if not nested:
        head = re.search(r"def\s+(\w+)", source)
        nested = [k for k in ("struct", "map", "array") if head and re.search(rf"(^|_){k}($|_)", head.group(1))]
    if nested and not any(k in cols for k in (f"{n}_col" for n in nested)):
        cols.setdefault("id", "int")
        cols.update({f"{k}_col": k for k in nested})
    return cols


def _types():
    from pyspark.sql import types as T
    return {"int": T.LongType(), "float": T.DoubleType(), "str": T.StringType(), "bool": T.BooleanType(),
            "date": T.DateType(), "timestamp": T.TimestampType(), "decimal": T.DecimalType(38, 2),
            "struct": T.StructType([T.StructField("a", T.LongType()), T.StructField("b", T.StringType())]),
            "map": T.MapType(T.StringType(), T.LongType()), "array": T.ArrayType(T.LongType())}


def to_frame(table: Table, schema: dict | None):
    """A Spark DataFrame for one generated table (columns without a kind are strings).
    Raises Unrepresentable when Spark cannot hold a value (e.g. an int past 64 bits)."""
    from pyspark.sql import types as T
    schema = schema or {}
    kinds = _types()
    fields, cols = [], []
    for j, c in enumerate(table.columns):
        kind = schema.get(c, "str")
        fields.append(T.StructField(c, kinds[kind], True))
        vals = [r[j] for r in table.rows]
        if kind == "timestamp":  # naive values are read as UTC, as in the other adapters
            vals = [None if v is None else (v if v.tzinfo else v.replace(tzinfo=timezone.utc)) for v in vals]
        elif kind == "decimal":
            vals = [None if v is None else Decimal(str(v)) for v in vals]
        elif kind == "float":
            vals = [None if v is None else float(v) for v in vals]
        cols.append(vals)
    rows = list(zip(*cols)) if cols else []
    try:
        return _spark().createDataFrame(rows, schema=T.StructType(fields))
    except (OverflowError, ValueError, TypeError) as exc:
        raise Unrepresentable(f"{type(exc).__name__}: {str(exc)[:200]}") from exc


def _py(v):
    from pyspark.sql import Row
    if isinstance(v, datetime) and v.tzinfo is None:
        return v.replace(tzinfo=timezone.utc)  # session time zone is UTC
    if isinstance(v, Row):
        return str(tuple(_py(x) for x in v))
    if isinstance(v, (list, tuple)):
        return str([_py(x) for x in v])
    if isinstance(v, dict):
        return str({k: _py(x) for k, x in v.items()})
    return v


def to_table(result) -> Table:
    if hasattr(result, "collect") and hasattr(result, "columns"):
        return Table([str(c) for c in result.columns], [tuple(_py(v) for v in r) for r in result.collect()])
    return Table(["value"], [(_py(result),)])


@dataclass
class _Artifact:
    fn: object
    name: str = ""


class PySparkAdapter:
    name = "pyspark"

    def __init__(self):
        self.schema: dict = {}
        self._schema_hint = None

    def detect(self, path: str) -> bool:
        p = Path(path.split(":", 1)[0])
        return p.suffix == ".py" and p.exists() and bool(_IMPORT.search(p.read_text(encoding="utf-8")))

    def load(self, path: str, side: str) -> _Artifact:
        why = available()
        if why:
            raise StackUnavailable(f"{why}; this PySpark change was not run, so nothing is claimed about it")
        file, func = _split(path)
        self._literals = list(dict.fromkeys(list(getattr(self, "_literals", [])) + source_literals(file)))
        from .repoload import load_module
        mod = load_module(file, f"fw_pyspark_{side}_{abs(hash(file))}")
        self._schema_hint = getattr(mod, "SCHEMA", None)
        art = _Artifact(_pick(mod, func, file), f"{file}:{func}")
        try:   # both sides' source: a rewrite may name the columns in a list or in SQL text where the other side names them as literals
            self._sources = getattr(self, "_sources", []) + [inspect.getsource(art.fn)]
        except (OSError, TypeError):
            pass
        return art

    def infer_schema(self, artifact: _Artifact) -> dict:
        """Module ``SCHEMA`` if present, else a guess from ``F.col("x")`` / ``df["x"]`` / ``groupBy("x")`` literals
        (heuristic: time-like names -> timestamp, key-like names -> str, others int)."""
        if isinstance(self._schema_hint, dict) and self._schema_hint:
            return dict(self._schema_hint)
        try:
            try:
                own = [inspect.getsource(artifact.fn)]
            except (OSError, TypeError):
                own = []
            srcs = own + [x for x in getattr(self, "_sources", []) if x]
            merged: dict = {}
            for src in srcs:
                for k, v in guess_schema(src).items():
                    merged.setdefault(k, v)
            return merged or dict(_GENERIC)
        except (OSError, TypeError):
            return dict(_GENERIC)

    def make_inputs(self, schema: dict, sample: Table | None, n: int) -> list[Table]:
        self.schema = dict(schema)
        return generate_inputs(schema, sample, n, literals=tuple(getattr(self, "_literals", ())))

    def run(self, artifact: _Artifact, inputs: list[Table]) -> Table:
        """One run per input, plus runs on the same input under other argument values and column names (small inputs
        only, to bound the Spark cost). A run that raises is recorded as its error class, so old and new compare like
        for like: raising on one side and returning on the other is a difference, not a pass."""
        from .callargs import bind, combine
        fn = artifact.fn
        fp = _frame_params(fn)
        tables = _tables_for(fp, inputs)
        base_extra = _extra_args(fn, fp, self.schema)

        def once(extra: dict, style: str | None, tabs: list | None = None):
            frames = [to_frame(t, self.schema) for t in (tabs or tables)]
            kwargs = bind(fn, frames if fp else [], self.schema, extra)
            if style:
                keep = {v for v in kwargs.values() if isinstance(v, str)}
                frames[0] = _rename(frames[0], style, keep)
                if fp:
                    kwargs[fp[0]] = frames[0]
            res = fn(**kwargs)
            if callable(res) and not hasattr(res, "collect"):   # a factory (with_columns_renamed(fun)): apply it to the frame
                res = res(frames[0])
            return to_table(res)

        outs = [once({k: v[0] for k, v in base_extra.items()}, None)]
        if getattr(self, "default_only", False) or not inputs[0].rows or len(inputs[0].rows) > _VARIANT_ROWS:
            return outs[0]
        variants = [({k: v[0] for k, v in base_extra.items()}, st) for st in _NAME_STYLES]
        for k, vals in base_extra.items():
            variants += [({**{a: b[0] for a, b in base_extra.items()}, k: alt}, None) for alt in vals[1:]]
        variants = [(e, st, None) for e, st in variants]
        if fp and len(fp) > 1:   # several frames: the second empty, drawn independently, a column dropped (callargs.frame_variants)
            from .callargs import frame_variants
            variants += [(dict(variants[0][0]), None, v) for v in frame_variants(fn, tables, self.schema)[:_FRAME_VARIANTS]
                         if not any(t is None for t in v)]
        for extra, style, tabs in variants:
            try:
                outs.append(once(extra, style, tabs))
            except Unrepresentable:
                continue
            except Exception as exc:
                outs.append(Table(["__error__"], [(_error_class(exc),)]))
        return combine(outs)


_FRAME_VARIANTS = 4
_VARIANT_ROWS = 2   # variants run only on inputs this small
_NAME_STYLES = ("duplicate", "dotted", "quoted")   # column names Spark accepts but SQL text must quote: repeated, with a dot, with a backtick
_COLUMN_PARAM = re.compile(r"(^|_)(col|cols|column|columns|field)(_name)?$", re.I)
_PREDICATE_PARAM = re.compile(r"^(is_|has_|should|keep|filter|predicate|cond|change_|select|when)", re.I)


def _error_class(exc: Exception) -> str:
    """How a raised error is recorded. Spark's own errors (AnalysisException, ParseException, ...) are all just "error": two
    different refusals of the same input are the same behaviour. Any other class (ValueError, the code's own exceptions) is
    its type name, since callers catch those. An error on one side and a result on the other is always a difference."""
    try:
        from pyspark.errors import PySparkException
        if isinstance(exc, PySparkException):
            return "error"
    except ImportError:
        pass
    return type(exc).__name__


def _frame_params(fn) -> list[str]:
    """The DataFrame parameters: those annotated as frames; else the first parameter, unless that is a callable (then fn builds
    a transformation: with_columns_renamed(fun) returns a function of a DataFrame)."""
    ps = list(inspect.signature(fn).parameters.values())
    named = [p.name for p in ps if any(w in _ann(p) for w in ("dataframe", "frame"))]
    if named:
        return named
    return [] if not ps or "callable" in _ann(ps[0]) else [ps[0].name]


def _ann(p) -> str:
    a = p.annotation
    return "" if a is inspect.Parameter.empty else (a if isinstance(a, str) else getattr(a, "__name__", None) if isinstance(a, type) else str(a)).lower()


def _tables_for(fp: list, inputs: list[Table]) -> list[Table]:
    """One table per frame parameter; the ones the generator did not make are derived from the first (same columns,
    shifted keys, a duplicated key)."""
    from .callargs import _disjoint_key_table
    n = max(len(fp), 1)
    return list(inputs) + [_disjoint_key_table(inputs[0])] * (n - len(inputs)) if len(inputs) < n else list(inputs)


def _callables(p) -> list:
    """Values for a callable parameter, default first: a renaming function for `Callable[[str], str]`, a predicate for a
    parameter annotated `-> bool` or named like one. The variants rename every column to one name, or to a name that needs
    quoting, so code that builds SQL text from the result is exercised."""
    a = _ann(p)
    if re.search(r"\]\s*,\s*bool", a) or _PREDICATE_PARAM.match(p.name):
        return [lambda s: len(s) % 2 == 0, lambda s: True, lambda s: False]
    if re.search(r"\[\[\s*str\s*\]\s*,\s*str\s*\]", a):
        return [lambda s: s.upper(), lambda s: s + "`x", lambda s: "x", lambda s: s + ".x"]
    return []


def _choices(fn, name: str) -> list:
    """The string values the code compares a parameter with (`if order not in ["asc", "desc"]`, `mode == "x"`)."""
    try:
        tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
    except (OSError, TypeError, SyntaxError):
        return []
    out: list = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Compare) and isinstance(node.left, ast.Name) and node.left.id == name:
            for c in node.comparators:
                elts = c.elts if isinstance(c, (ast.List, ast.Tuple, ast.Set)) else [c]
                out += [e.value for e in elts if isinstance(e, ast.Constant) and isinstance(e.value, str) and e.value not in out]
    return out[:3]


def _extra_args(fn, fp: list, schema: dict) -> dict:
    """{parameter: [values, default first]} for the parameters callargs.bind cannot fill: callables, a string the code
    compares with constants, the name of a nested column (flatten_struct(df, col_name))."""
    out: dict = {}
    nested = [c for c, k in schema.items() if k in ("struct", "map", "array")]
    for p in inspect.signature(fn).parameters.values():
        if p.name in fp or p.default is not inspect.Parameter.empty or p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        if "callable" in _ann(p):
            vals = _callables(p)
        elif _COLUMN_PARAM.search(p.name) and nested and "str" in _ann(p):
            fname = getattr(fn, "__name__", "")
            vals = [next((c for c in nested if schema[c] in fname), nested[0])]
        elif "str" in _ann(p):
            vals = _choices(fn, p.name)
        else:
            vals = []
        if vals:
            out[p.name] = vals
    return out


def _rename(frame, style: str, keep: set):
    names = list(frame.columns)
    if style == "duplicate":
        new = [names[0] if i == 1 else n for i, n in enumerate(names)] if len(names) > 1 and names[1] not in keep else names
    else:
        suffix = ".x" if style == "dotted" else "`x"
        new = [n if n in keep else n + suffix for n in names]
    return frame.toDF(*new)


PysparkAdapter = PySparkAdapter  # `fixwitness upgrade pyspark` / version-diff look the class up as <stack>.capitalize() + "Adapter"

register(PySparkAdapter())
