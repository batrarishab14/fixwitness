"""A local Spark session as the engine of one check (see fixwitness.sparkverify and fixwitness.nativeengine).

One JVM and one root session per process. Each (worker, setting) pair has its own child session, so ANSI mode and the
time zone never leak between runs. Inputs are temp views whose columns have the declared types; the query runs as
written, except that a qualified table name (catalog.schema.table) is replaced by a temp view aliased to the short name.
"""
from __future__ import annotations

import importlib.util
import itertools
import logging
import math
import os
import queue
import re
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Context, Decimal

from fixwitness.equiv.adapter import Table

DIALECTS = ("databricks", "spark")
WORKERS = max(1, min(4, os.cpu_count() or 1))
_ROOT = None
_SESSIONS: dict = {}      # (worker slot, Mode) -> _Session
_CHECK_IDS = itertools.count(1)
_LOCK = threading.Lock()
_TAG = "fixwitness-sql"


class Unavailable(Exception):
    """No local Spark can be started here."""


class LoadError(Exception):
    """The generated input cannot be stored in the declared column types (it cannot exist in the real table)."""


class ResourceError(Exception):
    """The run stopped for a reason that says nothing about the query (time, memory, a lost JVM, an unknown failure)."""


class Captured(Exception):
    """Raised by Engine.expect while `capturing`: the inputs are known, and nothing has run yet."""


@dataclass(frozen=True)
class Mode:
    ansi: bool
    zone: str
    alt_types: bool = False

    def __str__(self) -> str:
        return f"ANSI mode {'on' if self.ansi else 'off'}, time zone {self.zone}" + (
            ", other guessed column types" if self.alt_types else "")


def unavailable_reason() -> str | None:
    if importlib.util.find_spec("pyspark") is None:
        return "pyspark is not installed (pip install pyspark)"
    from importlib import metadata
    try:   # it replaces pyspark with a client of a remote workspace, which this check must never contact
        metadata.version("databricks-connect")
        return "databricks-connect is installed in place of pyspark: it would contact a workspace, so nothing is run"
    except metadata.PackageNotFoundError:
        pass
    home = os.environ.get("JAVA_HOME")
    if not (shutil.which("java") or home and os.path.exists(os.path.join(home, "bin", "java"))):
        return "no Java runtime found (PySpark needs Java 17 or 21; set JAVA_HOME)"
    return None


def root():
    """The process's local Spark session. SPARK_REMOTE and friends are removed first, so it is never a remote one."""
    global _ROOT
    with _LOCK:
        if _ROOT is not None:
            return _ROOT
        why = unavailable_reason()
        if why:
            raise Unavailable(why)
        logging.getLogger("SQLQueryContextLogger").setLevel(logging.CRITICAL + 1)   # a failing query is an outcome, not a log line
        saved = {k: os.environ.pop(k) for k in ("SPARK_REMOTE", "SPARK_LOCAL_REMOTE", "SPARK_CONNECT_MODE_ENABLED", "SPARK_API_MODE")
                 if k in os.environ}
        try:
            from pyspark.sql import SparkSession
            spark = (SparkSession.builder.master(f"local[{WORKERS}]").appName("fixwitness")
                     .config("spark.ui.enabled", "false").config("spark.ui.showConsoleProgress", "false")
                     .config("spark.sql.shuffle.partitions", "1").config("spark.default.parallelism", "1")
                     .config("spark.sql.session.timeZone", "UTC").config("spark.sql.catalogImplementation", "in-memory")
                     .config("spark.driver.extraJavaOptions", "-XX:TieredStopAtLevel=1")   # many tiny queries: compile fast
                     .config("spark.driver.bindAddress", "127.0.0.1").config("spark.driver.host", "127.0.0.1").getOrCreate())
            if not str(spark.sparkContext.master).startswith("local"):
                raise Unavailable(f"the Spark session of this process is not local ({spark.sparkContext.master})")
            spark.sparkContext.setLogLevel("OFF")
        except Unavailable:
            raise
        except Exception as exc:
            raise Unavailable(f"a local Spark session could not start: {str(exc).splitlines()[0][:160]}") from exc
        finally:
            os.environ.update(saved)
        _ROOT = spark
        return spark


def _reset() -> None:
    """Forget a session whose JVM died, so the next check starts a new one."""
    global _ROOT
    with _LOCK:
        old, _ROOT = _ROOT, None
        _SESSIONS.clear()
    try:
        old.stop()
    except Exception:
        pass
    from pyspark import SparkContext
    SparkContext._gateway = SparkContext._jvm = SparkContext._active_spark_context = None


class _Session:
    def __init__(self, mode: Mode):
        self.spark = root().newSession()
        self.loaded = None       # key of the input whose rows are in the views now
        self.views: set = set()
        for k, v in {"spark.sql.ansi.enabled": str(mode.ansi).lower(), "spark.sql.session.timeZone": mode.zone,
                     "spark.sql.shuffle.partitions": "1", "spark.sql.leafNodeDefaultParallelism": "1",
                     "spark.sql.adaptive.enabled": "false", "spark.sql.autoBroadcastJoinThreshold": "-1",
                     "spark.sql.timestampType": "TIMESTAMP_LTZ", "spark.sql.caseSensitive": "false",
                     "spark.sql.variable.substitute": "false", "spark.sql.runSQLOnFiles": "false",
                     # keep generated rows out of constant folding: the operators run as they would on a real table
                     "spark.sql.optimizer.excludedRules": "org.apache.spark.sql.catalyst.optimizer.ConvertToLocalRelation",
                     }.items():
            self.spark.conf.set(k, v)


# ---------------------------------------------------------------- values in

_INT_RANGE = {"TINYINT": 7, "SMALLINT": 15, "INT": 31, "BIGINT": 63}
_WIDE = Context(prec=80, rounding=ROUND_HALF_UP)


def quote(name: str) -> str:
    return "`" + name.replace("`", "``") + "`"


def literal(value, ty: str) -> str:
    """`value` as a Spark literal of exactly the declared type, or LoadError when a column of that type cannot hold it."""
    cast_ty = "STRING" if ty.startswith("VARCHAR") else ty
    if value is None:
        return f"cast(null as {cast_ty})"
    try:
        if ty in _INT_RANGE:
            whole = int(value)
            top = 2 ** _INT_RANGE[ty]
            if isinstance(value, bool) or whole != value or not -top <= whole < top:
                raise LoadError(f"{value!r} does not fit {ty}")
            return f"cast('{whole}' as {ty})"
        if ty.startswith("DECIMAL"):
            p, s = map(int, re.findall(r"\d+", ty))
            d = Decimal(str(value))
            if not d.is_finite():
                raise LoadError(f"{value!r} does not fit {ty}")
            d = d.quantize(Decimal(1).scaleb(-s), context=_WIDE)   # stored the way a write to the table rounds it
            if len(d.as_tuple().digits) > p and d != 0:
                raise LoadError(f"{value!r} does not fit {ty}")
            return f"cast('{d:f}' as {ty})"
        if ty in ("DOUBLE", "FLOAT"):
            f = float(value)
            text = "NaN" if math.isnan(f) else ("Infinity" if f > 0 else "-Infinity") if math.isinf(f) else repr(f)
            return f"cast('{text}' as {ty})"
        if ty == "BOOLEAN":
            if not isinstance(value, bool):
                raise LoadError(f"{value!r} is not a boolean")
            return "true" if value else "false"
        if cast_ty == "STRING":
            if not isinstance(value, str) or ty != "STRING" and len(value) > int(re.findall(r"\d+", ty)[0]):
                raise LoadError(f"{value!r} does not fit {ty}")
            return f"cast(X'{value.encode('utf-8').hex()}' as string)"
        t = datetime.fromisoformat(str(value))
        if t.tzinfo is not None or ty == "DATE" and (t.hour, t.minute, t.second, t.microsecond) != (0, 0, 0, 0):
            raise LoadError(f"{value!r} does not fit {ty}")
        return f"cast('{t.date().isoformat()}' as date)" if ty == "DATE" else f"cast('{t.isoformat(sep=' ')}' as {ty})"
    except LoadError:
        raise
    except Exception as exc:
        raise LoadError(f"{value!r} does not fit {ty}: {exc}") from exc


def view_sql(cols: dict[str, str], rows: list) -> str:
    """Rows as a query. COALESCE(1) gives one partition, so no shuffle is needed and the row order is the given one."""
    names = ", ".join(quote(c) for c in cols)
    body = rows or [tuple(None for _ in cols)]
    values = ", ".join("(" + ", ".join(literal(v, ty) for v, ty in zip(r, cols.values())) + ")" for r in body)
    return f"SELECT /*+ COALESCE(1) */ * FROM VALUES {values} AS fw_rows({names})" + ("" if rows else " WHERE false")


# ---------------------------------------------------------------- values out

def type_text(dt) -> str:
    """A Spark type by name, without nullability; "" when its values cannot be compared exactly here."""
    from pyspark.sql import types as T
    if isinstance(dt, (T.ByteType, T.ShortType, T.IntegerType, T.LongType, T.DecimalType, T.BooleanType, T.DateType,
                       T.FloatType, T.DoubleType, T.TimestampType, T.TimestampNTZType, T.NullType)):
        return dt.simpleString()
    if type(dt) is T.StringType:
        return dt.simpleString()   # names a non-default collation
    if isinstance(dt, (T.ArrayType, T.StructType)):
        def inner(x):
            ok = isinstance(x, (T.ByteType, T.ShortType, T.IntegerType, T.LongType, T.DecimalType, T.BooleanType, T.DateType,
                                T.StringType, T.ArrayType, T.StructType))
            return type_text(x) if ok else ""
        if isinstance(dt, T.ArrayType):
            e = inner(dt.elementType)
            return f"array<{e}>" if e else ""
        parts = [(f.name, inner(f.dataType)) for f in dt.fields]
        return f"struct<{','.join(f'{quote(n)}:{t}' for n, t in parts)}>" if all(t for _, t in parts) else ""
    return ""


def _cell(v):
    """NaN is not NULL, and a decimal keeps every digit (the shared rules treat NaN as NULL and round at 28 digits)."""
    if isinstance(v, float) and math.isnan(v):
        return "NaN"
    if isinstance(v, Decimal):
        d = v.normalize(_WIDE)
        return d if len(d.as_tuple().digits) <= 28 else f"decimal {d:f}"
    if isinstance(v, dict) or hasattr(v, "asDict"):
        return "{" + ", ".join(f"{k!r}: {_cell_text(x)}" for k, x in zip(v.__fields__, tuple(v))) + "}"
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_cell_text(x) for x in v) + "]"
    return v


def _cell_text(v) -> str:
    c = _cell(v)
    if isinstance(v, (list, tuple)):
        return str(c)
    return f"{c.normalize(_WIDE):f}" if isinstance(c, Decimal) else repr(c)


def _instant(micros, zone: str):
    """An instant as text in the session's zone with its offset (two instants never give one text)."""
    if micros is None:
        return None
    from zoneinfo import ZoneInfo
    try:
        return (datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(microseconds=micros)).astimezone(ZoneInfo(zone)).isoformat(sep=" ")
    except (OverflowError, ValueError):
        return f"instant {micros} microseconds"


_STATE = re.compile(r"SQLSTATE: (\w{5})")


def _classify(exc: Exception) -> Exception:
    """A failure that Spark blames on the data or the query stays as it is; anything else is a ResourceError."""
    state = None
    get = getattr(exc, "getSqlState", None)
    if get is not None:
        try:
            state = get()
        except Exception:
            state = None
    if not state:
        found = _STATE.search(str(exc))
        state = found.group(1) if found else ""
    head = str(exc).strip().splitlines()[0][:200] if str(exc).strip() else ""
    named = re.search(r"\[[A-Z][A-Z0-9_.]+\][^\n]*", str(exc))
    if state[:2] in ("21", "22", "42", "0A"):
        return RuntimeError((named.group(0) if named else head)[:240])
    return ResourceError(f"{type(exc).__name__}: {named.group(0)[:200] if named else head}")


# ---------------------------------------------------------------- the engine

class Engine:
    """Runs SQL for one check. `types`: {table: {column: Spark type}}; `rewrite(sql)`: the text to run for a query."""

    def __init__(self, types: dict, alt_types: dict, views: dict, rewrite, pair: tuple, mode: Mode, budget_s: float):
        self.types, self.alt_types, self.views, self.rewrite, self.pair, self.mode = types, alt_types, views, rewrite, pair, mode
        self.deadline = time.monotonic() + budget_s
        self.id = next(_CHECK_IDS)
        self.cache: dict = {}
        self.shapes: dict = {}
        self.texts: dict = {}
        self.chunks: dict = {}
        self.expected: list = []     # [(Input, rows)] every generated input, in order
        self.positions: dict = {}
        self.capturing = False
        self.picked: dict = {}
        self.resource_error = ""
        self.queries = 0
        self.slots: queue.Queue = queue.Queue()
        root()
        for i in range(WORKERS):
            self.slots.put(i)
        self.pool = ThreadPoolExecutor(WORKERS, thread_name_prefix="fixwitness-spark")
        self.timer = threading.Timer(budget_s + 1, self._cancel)
        self.timer.daemon = True
        self.timer.start()

    def _cancel(self):
        self.resource_error = self.resource_error or "the time budget for this check ran out"
        try:
            root().sparkContext.cancelJobsWithTag(_TAG)
        except Exception:
            pass

    def close(self):
        self.timer.cancel()
        self.pool.shutdown(wait=True, cancel_futures=True)

    # ---- what nativeengine describes

    def owns(self, dialect) -> bool:
        return (dialect or "").lower() in DIALECTS

    def extra_inputs(self, inputs: list, schema) -> list:
        """Edge values the shared generator has none of (NaN, a clock change, an ISO year boundary, numeric text ...)."""
        from fixwitness.sqlequiv import Input
        base = next((i for i in inputs if all(i.tables.get(t) for t in schema)), None)
        if base is None:
            return []
        todo = [(n, t, c, v) for t in schema for c in schema[t] for n, v in enumerate(_edges(self.types[t.lower()][c]))]
        todo.sort(key=lambda x: x[0])   # one value of every column first
        out = []
        for _, t, c, v in todo[:60]:
            rows = [{**r, c: v} if i % 2 == 0 else dict(r) for i, r in enumerate(base.tables[t])]
            out.append(Input(f"{t}.{c} = {v}", {**base.tables, t: rows}))
        from fixwitness.mixinputs import mixed_inputs
        return out + mixed_inputs(inputs + out, schema, self.pair, "databricks", count=60)

    def expect(self, inputs: list, schema) -> None:
        # inputs aimed at the changed part first: a difference is then found after a few queries
        inputs = sorted(inputs, key=lambda i: i.mechanism == "legacy")
        self.expected = [(i, {t: [tuple(r[c] for c in schema[t]) for r in i.tables.get(t, [])] for t in schema}) for i in inputs]
        forward = [r for _, r in self.expected]
        backward = [{t: rs[::-1] for t, rs in r.items()} for r in forward]
        self.positions = {}
        for rows_list in (forward, backward):
            for n, r in enumerate(rows_list):
                self.positions.setdefault(repr(r), (rows_list, n))
        if self.capturing:
            raise Captured()

    def prefetch(self, batch: list) -> None:
        """Run both main queries on these inputs, in parallel, in the current setting."""
        list(self.pool.map(lambda r: self._run_input(self.pair, r, self.mode), batch))

    def run(self, sql: str, schema, rows: dict) -> Table:
        """One query on one input. A miss also runs the next inputs, in parallel: callers go through them in order."""
        key = (self.mode, sql, repr(rows))
        if key not in self.cache:
            batch = [rows]
            if key[2] in self.positions:
                source, at = self.positions[key[2]]
                size = self.chunks.get((self.mode, sql, id(source)), WORKERS)
                self.chunks[(self.mode, sql, id(source))] = min(size * 2, WORKERS * 16)
                batch = source[at:at + size]
            sqls = self.pair if sql in self.pair else (sql,)
            list(self.pool.map(lambda r: self._run_input(sqls, r, self.mode), batch))
        got = self.cache[key]
        if isinstance(got, Exception):
            raise got
        return got

    def strict_total_order(self, sql: str, table: Table) -> bool:
        """True when the top-level ORDER BY keys are all output columns and no two rows here share a key."""
        from fixwitness.sparkverify import order_positions
        pos = order_positions(sql)
        if not pos:
            return False
        keys = [tuple(r[i] for i in pos) for r in table.rows]
        if all(isinstance(v, bool) or v is None for k in keys for v in k):
            return False
        return len({repr(k) for k in keys}) == len(keys)

    def scratch(self):
        engine = self

        class Scratch:
            """Evaluates a changed predicate on candidate values, to pick inputs worth trying. Decides no verdict."""
            def execute(self, sql):
                import sqlglot
                text = sqlglot.transpile(sql, read="duckdb", write="databricks")[0]
                if text not in engine.picked:
                    engine.picked[text] = engine._with_session(
                        Mode(False, "UTC"), lambda s: [tuple(r) for r in s.spark.sql(text).collect()])
                self.rows = engine.picked[text]
                return self

            def fetchall(self):
                return self.rows

            def close(self):
                pass
        return Scratch()

    # ---- running

    def shape(self, sql: str, mode: Mode) -> list[tuple[str, str]]:
        """[(output column, Spark type)] by analysis alone, on empty tables. Raises when Spark rejects the query."""
        if (mode, sql) not in self.shapes:
            types = self.alt_types if mode.alt_types else self.types

            def analyse(s):
                self._load(s, {t: [] for t in types}, mode)
                fields = s.spark.sql(self._text(sql)).schema.fields
                return [(f.name, type_text(f.dataType) or f"!{f.dataType.simpleString()}") for f in fields]
            try:
                self.shapes[(mode, sql)] = self._with_session(mode, analyse)
            except Exception as exc:
                raise _classify(exc) from None
        return self.shapes[(mode, sql)]

    def _text(self, sql: str) -> str:
        if sql not in self.texts:
            self.texts[sql] = self.rewrite(sql)
        return self.texts[sql]

    def _with_session(self, mode: Mode, work):
        slot = self.slots.get()
        try:
            s = _SESSIONS.get((slot, mode))
            if s is None:
                s = _SESSIONS[(slot, mode)] = _Session(mode)
            s.spark.sparkContext.addJobTag(_TAG)
            return work(s)
        finally:
            self.slots.put(slot)

    def _load(self, s: _Session, rows: dict, mode: Mode):
        key = (self.id, repr(rows))
        if s.loaded == key:
            return
        types = self.alt_types if mode.alt_types else self.types
        s.loaded = None
        texts = {self.views[t]: view_sql(cols, rows.get(t, [])) for t, cols in types.items()}   # LoadError before anything changes
        for stale in s.views - set(texts):
            s.spark.catalog.dropTempView(stale)
        s.views = set(texts)
        for view, text in texts.items():
            s.spark.sql(text).createOrReplaceTempView(quote(view))
        s.loaded = key

    def _run_input(self, sqls: tuple, rows: dict, mode: Mode) -> None:
        todo = [q for q in dict.fromkeys(sqls) if (mode, q, repr(rows)) not in self.cache]
        if not todo:
            return

        def work(s):
            for q in todo:
                if self.resource_error:
                    raise ResourceError(self.resource_error)
                if time.monotonic() > self.deadline:
                    raise ResourceError("the time budget for this check ran out")
                self._load(s, rows, mode)
                self.cache[(mode, q, repr(rows))] = self._collect(s, q, mode)
        try:
            self._with_session(mode, work)
        except Exception as exc:
            if not isinstance(exc, (LoadError, ResourceError)):
                exc = ResourceError(f"{type(exc).__name__}: {str(exc).splitlines()[0][:160] if str(exc) else ''}")
            if isinstance(exc, ResourceError):
                self.resource_error = self.resource_error or str(exc)
            for q in todo:
                self.cache.setdefault((mode, q, repr(rows)), exc)

    def _collect(self, s: _Session, sql: str, mode: Mode):
        """The result, or the exception the query raised."""
        from pyspark.sql import types as T
        self.queries += 1
        try:
            text = self._text(sql)
        except Exception as exc:   # only a coverage probe can get here: the main queries were rewritten before any run
            return RuntimeError(str(exc)[:200])
        try:
            df = s.spark.sql(text)
            fields = df.schema.fields
            names, kinds = [f.name for f in fields], [type(f.dataType) for f in fields]
            if any(k in (T.TimestampType, T.TimestampNTZType, T.DateType) for k in kinds):
                # read as numbers or text: Python's own datetime loses an hour at a clock change and stops at year 9999
                inner = [f"c{i}" for i in range(len(names))]
                df = df.toDF(*inner).selectExpr(*(
                    f"unix_micros({c}) as {c}" if k is T.TimestampType else
                    f"cast({c} as string) as {c}" if k in (T.TimestampNTZType, T.DateType) else c for c, k in zip(inner, kinds)))
            rows = [tuple(_instant(v, mode.zone) if k is T.TimestampType else _cell(v) for v, k in zip(r, kinds))
                    for r in df.collect()]
            return Table(names, rows)
        except Exception as exc:
            err = _classify(exc)
            if isinstance(err, ResourceError):
                self.resource_error = self.resource_error or str(err)
                if "Py4JNetworkError" in str(err) or "ConnectionRefused" in str(err):
                    _reset()
            return err


def _edges(ty: str) -> list:
    if ty in _INT_RANGE:
        return [-7, 3, 2 ** _INT_RANGE[ty] - 1]
    if ty.startswith("DECIMAL"):
        scale = int(re.findall(r"\d+", ty)[1])
        return [-7, 3] if not scale else [-0.5, 10.0 ** -min(scale, 12), 2.5 if scale == 1 else 1.05,
                                               0.5 if scale == 1 else 0.25]
    if ty in ("DOUBLE", "FLOAT"):
        return [float("nan"), -0.5, float("inf"), 0.25, 1.005, 0.125]   # exact halves: rounding rules differ on them
    if ty == "STRING" or ty.startswith("VARCHAR"):
        return ["10", "-2.5", "Ab c", "2024-01-15", "\u00e9\u00df", " 7\t", "a,b"]
    if ty == "DATE":
        return ["2024-12-30", "1969-12-31", "2024-10-27"]
    if ty.startswith("TIMESTAMP"):
        return ["2024-10-27 02:30:00", "2024-03-31 03:30:00.123456", "2024-12-30 06:07:08", "1969-12-31 23:59:59.500000",
                "2024-03-30 23:30:00"]
    return []
