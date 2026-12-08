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

import importlib.util
import inspect
import os
import re
import shutil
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


def guess_schema(source: str) -> dict:
    cols: dict[str, str] = {}
    for m in _COL.finditer(source):
        name = m.group(1) or m.group(2) or m.group(3)
        cols[name] = "timestamp" if _TIME.search(name) else "str" if _KEYISH.search(name) else "int"
    return cols


def _types():
    from pyspark.sql import types as T
    return {"int": T.LongType(), "float": T.DoubleType(), "str": T.StringType(), "bool": T.BooleanType(),
            "date": T.DateType(), "timestamp": T.TimestampType(), "decimal": T.DecimalType(38, 2)}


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
        spec = importlib.util.spec_from_file_location(f"fw_pyspark_{side}_{abs(hash(file))}", file)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self._schema_hint = getattr(mod, "SCHEMA", None)
        return _Artifact(_pick(mod, func, file), f"{file}:{func}")

    def infer_schema(self, artifact: _Artifact) -> dict:
        """Module ``SCHEMA`` if present, else a guess from ``F.col("x")`` / ``df["x"]`` / ``groupBy("x")`` literals
        (heuristic: time-like names -> timestamp, key-like names -> str, others int)."""
        if isinstance(self._schema_hint, dict) and self._schema_hint:
            return dict(self._schema_hint)
        try:
            return guess_schema(inspect.getsource(artifact.fn))
        except (OSError, TypeError):
            return {}

    def make_inputs(self, schema: dict, sample: Table | None, n: int) -> list[Table]:
        self.schema = dict(schema)
        return generate_inputs(schema, sample, n, literals=tuple(getattr(self, "_literals", ())))

    def run(self, artifact: _Artifact, inputs: list[Table]) -> Table:
        frames = [to_frame(t, self.schema) for t in inputs]
        if len(frames) == 1:
            return to_table(artifact.fn(frames[0]))
        names = list(inspect.signature(artifact.fn).parameters)[: len(frames)]
        return to_table(artifact.fn(**dict(zip(names, frames))))


PysparkAdapter = PySparkAdapter  # `fixwitness upgrade pyspark` / version-diff look the class up as <stack>.capitalize() + "Adapter"

register(PySparkAdapter())
