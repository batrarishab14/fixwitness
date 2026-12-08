"""Migration mode: a query written for engine A and its port for engine B, each run on a real engine.

`sql-equiv` translates both queries to DuckDB with sqlglot, so it can only see differences sqlglot's
translation shows. Migration mode runs each query as written, on the engine it was written for, when that
engine is installed here:

  executed   duckdb, sqlite (Python standard library) and postgres (a throwaway local server, or the server in
             FIXWITNESS_PG_DSN) run the SQL text unchanged, on the same generated inputs;
  simulated  any other dialect (snowflake, bigquery, spark, mysql, tsql ...) is translated by sqlglot and run on
             DuckDB. That is NOT the vendor engine: a verdict that involves a simulated side says so, and the
             differences the vendor's engine would show are not measured.

The verdict is `equivalent` (no difference on N generated inputs), `different` (the smallest input found, the
category of the difference: error, division, rounding, NULL ordering ... and what it means), or `error`.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from fixwitness import sqlequiv
from fixwitness.equiv import Table, compare_tables
from fixwitness.sql import SqlError

FORMAT = "fixwitness.migrate/1"
NATIVE = ("duckdb", "sqlite", "postgres")
_ALIASES = {"postgresql": "postgres", "pg": "postgres", "sqlite3": "sqlite"}

_COLTYPE = {  # kind -> column type on each engine
    "duckdb": {"integer": "BIGINT", "number": "DOUBLE", "text": "VARCHAR", "date": "DATE", "timestamp": "TIMESTAMP", "boolean": "BOOLEAN"},
    "postgres": {"integer": "BIGINT", "number": "DOUBLE PRECISION", "text": "TEXT", "date": "DATE", "timestamp": "TIMESTAMP", "boolean": "BOOLEAN"},
    "sqlite": {"integer": "INTEGER", "number": "REAL", "text": "TEXT", "date": "TEXT", "timestamp": "TEXT", "boolean": "INTEGER"},
}

# extra edge values a migration meets that the general generator has no reason to include
EXTRA_INTEGERS = [9223372036854775807, 2147483648, -9223372036854775807]
EXTRA_NUMBERS = [0.5, 1.5, -0.5, 1e18, 0.125]
EXTRA_TEXT = ["É", "é", "ß", "B", "Z", "10", "9", "a_b", "50%"]


def canon_engine(name: str | None) -> str | None:
    n = (name or "").strip().lower() or None
    return _ALIASES.get(n, n)


def is_native(name: str | None) -> bool:
    return canon_engine(name) in NATIVE


# ---------------------------------------------------------------- postgres (a throwaway local server)

class PostgresUnavailable(RuntimeError):
    pass


_PG: dict = {}


def _pg_bin() -> Path | None:
    for d in sorted(Path("/usr/lib/postgresql").glob("*/bin"), reverse=True):
        if (d / "initdb").exists():
            return d
    found = shutil.which("initdb")
    return Path(found).parent if found else None


def postgres_dsn() -> str:
    """DSN of the server used for `postgres`: FIXWITNESS_PG_DSN, else a throwaway cluster started once per process."""
    if os.environ.get("FIXWITNESS_PG_DSN"):
        return os.environ["FIXWITNESS_PG_DSN"]
    if "dsn" in _PG:
        return _PG["dsn"]
    try:
        import psycopg  # noqa: F401
    except ImportError as exc:
        raise PostgresUnavailable("postgres needs psycopg (pip install 'psycopg[binary]')") from exc
    b = _pg_bin()
    if b is None:
        raise PostgresUnavailable("no PostgreSQL server found (initdb); install it or set FIXWITNESS_PG_DSN")
    root = Path(tempfile.mkdtemp(prefix="fixwitness-pg-"))
    port = _free_port()
    as_root = hasattr(os, "geteuid") and os.geteuid() == 0
    prefix = []
    if as_root:  # postgres refuses to run as root
        import pwd
        try:
            pw = pwd.getpwnam("postgres")
        except KeyError as exc:
            raise PostgresUnavailable("running as root and no 'postgres' user to run the server as") from exc
        os.chown(root, pw.pw_uid, pw.pw_gid)
        prefix = ["su", "postgres", "-s", "/bin/sh", "-c"]

    def sh(cmd: str):
        argv = prefix + [cmd] if prefix else ["/bin/sh", "-c", cmd]
        return subprocess.run(argv, capture_output=True, text=True, timeout=120)
    r = sh(f"'{b}/initdb' -D '{root}/data' -A trust -U postgres --locale=C -E UTF8")
    if r.returncode:
        raise PostgresUnavailable("initdb failed: " + (r.stderr or r.stdout)[-300:])
    r = sh(f"'{b}/pg_ctl' -D '{root}/data' -o \"-p {port} -c listen_addresses=127.0.0.1 -k {root} -c fsync=off\" -l '{root}/log' -w start")
    if r.returncode:
        raise PostgresUnavailable("pg_ctl start failed: " + (r.stderr or r.stdout)[-300:])
    _PG.update(dsn=f"host=127.0.0.1 port={port} user=postgres dbname=postgres", root=root, bin=b, sh=sh)
    import atexit
    atexit.register(stop_postgres)
    return _PG["dsn"]


def _free_port() -> int:
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def stop_postgres() -> None:
    if "root" in _PG:
        try:
            _PG["sh"](f"'{_PG['bin']}/pg_ctl' -D '{_PG['root']}/data' -m immediate stop")
        finally:
            shutil.rmtree(_PG.pop("root"), ignore_errors=True)
            _PG.clear()


def postgres_available() -> bool:
    try:
        postgres_dsn()
        return True
    except (PostgresUnavailable, Exception):
        return False


# ---------------------------------------------------------------- native engines

def _py(v, kind: str, engine: str):
    if v is None:
        return None
    if kind == "boolean" and engine == "sqlite":
        return 1 if v else 0
    if engine != "sqlite" and kind == "date":
        return date.fromisoformat(v)
    if engine != "sqlite" and kind == "timestamp":
        return datetime.fromisoformat(v)
    return v


def _norm(v):
    """Representation differences that are not results: dates as text, booleans as 0/1, decimals as numbers."""
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d %H:%M:%S") if v.microsecond == 0 else v.isoformat(sep=" ")
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral_value() and v.as_tuple().exponent >= 0 else float(v)
    if isinstance(v, memoryview):
        return bytes(v)
    return v


class Native:
    """One engine, one input at a time: load the tables, run the SQL text unchanged, return a Table."""

    def __init__(self, engine: str):
        self.engine = canon_engine(engine)
        self.con = None

    def version(self) -> str:
        if self.engine == "duckdb":
            import duckdb
            return "duckdb " + duckdb.__version__
        if self.engine == "sqlite":
            return "sqlite " + sqlite3.sqlite_version
        import psycopg
        with psycopg.connect(postgres_dsn(), autocommit=True) as c:
            return c.execute("select version()").fetchone()[0].split(" on ")[0]

    def load(self, schema, tables) -> None:
        self.close()
        e = self.engine
        if e == "duckdb":
            import duckdb
            self.con = duckdb.connect(":memory:")
        elif e == "sqlite":
            self.con = sqlite3.connect(":memory:")
        else:
            import psycopg
            self.con = psycopg.connect(postgres_dsn(), autocommit=True)
        for t, cols in schema.items():
            ddl = ", ".join(f'"{c}" {_COLTYPE[e][k]}' for c, k in cols.items())
            self._exec(f'CREATE {"TEMP " if e == "postgres" else ""}TABLE "{t}" ({ddl})')
            rows = [tuple(_py(r[c], k, e) for c, k in cols.items()) for r in tables.get(t, [])]
            if rows:
                ph = ", ".join(["%s" if e == "postgres" else "?"] * len(cols))
                self._exec(f'INSERT INTO "{t}" VALUES ({ph})', rows, many=True)

    def _exec(self, sql, params=None, many=False):
        if self.engine == "postgres":
            with self.con.cursor() as cur:
                if many:
                    cur.executemany(sql, params)
                else:
                    cur.execute(sql)
            return None
        if many:
            return self.con.executemany(sql, params)
        return self.con.execute(sql)

    def run(self, sql: str) -> Table:
        sql = sql.strip().rstrip(";")
        if self.engine == "postgres":
            with self.con.cursor() as cur:
                cur.execute(sql)
                cols = [d.name.lower() for d in (cur.description or [])]
                rows = cur.fetchall()
        else:
            cur = self.con.execute(sql)
            cols = [d[0].lower() for d in (cur.description or [])]
            rows = cur.fetchall()
        return Table(cols, [tuple(_norm(v) for v in r) for r in rows])

    def close(self) -> None:
        if self.con is not None:
            try:
                self.con.close()
            finally:
                self.con = None


# ---------------------------------------------------------------- one run of one side

class Side:
    """A query and where it runs: `engine` natively when installed, else simulated (sqlglot -> DuckDB)."""

    def __init__(self, sql: str, engine: str):
        self.sql, self.name = sql, canon_engine(engine) or "duckdb"
        self.native = self.name in NATIVE
        self.runner = Native(self.name) if self.native else None

    @property
    def mode(self) -> str:
        return "executed" if self.native else "simulated"

    def run(self, schema, tables):
        """('ok', Table) | ('error', text) | ('unreadable', text)"""
        if not self.native:
            return sqlequiv._run(self.sql, self.name, schema, tables)
        try:
            self.runner.load(schema, tables)
            return "ok", self.runner.run(self.sql)
        except PostgresUnavailable as exc:
            raise SqlError(str(exc)) from exc
        except Exception as exc:
            return "error", f"{type(exc).__name__}: {exc}"[:300].replace("\n", " ")


# ---------------------------------------------------------------- classifying a difference

_ERR_KINDS = [
    (r"division by zero|divide by zero|Division by zero", "division by zero"),
    (r"out of range|overflow|too large|OverflowError", "integer overflow / out of range"),
    (r"invalid input syntax|Conversion Error|Could not convert|cannot cast|Cannot cast|invalid .*value", "cast / conversion error"),
    (r"does not exist|No such function|no such function|Catalog Error|undefined function|no such column|Binder Error", "function or column not available"),
    (r"syntax error|Parser Error|near \"", "syntax not accepted"),
    (r"operator does not exist|No function matches|cannot be applied|argument types|datatype mismatch", "type mismatch (no implicit conversion)"),
]
HELP = {
    "division by zero": "one engine raises an error on /0, the other returns NULL or Infinity: decide the intended result and write it explicitly (NULLIF / CASE).",
    "integer overflow / out of range": "integer width or overflow behaviour differs: one engine errors or widens where the other wraps or errors.",
    "cast / conversion error": "a cast is strict on one engine and lenient on the other (SQLite and MySQL coerce; Postgres and DuckDB error): use an explicit safe cast.",
    "function or column not available": "the function or syntax does not exist on the target engine: port it by hand (sqlglot did not).",
    "syntax not accepted": "the target engine does not accept this syntax.",
    "type mismatch (no implicit conversion)": "the target engine does not convert the types implicitly: add an explicit CAST.",
    "integer vs decimal division": "`/` on two integers is integer division on one engine (Postgres, SQLite) and decimal division on the other (DuckDB, BigQuery): cast one side, or use the engine's integer-division operator.",
    "rounding": "ROUND / CAST rounds ties differently (half away from zero vs half to even) or on a different numeric type.",
    "NULL handling": "a value is NULL on one engine and not on the other (empty string, NULL concatenation, NULL in a comparison).",
    "NULL ordering": "ORDER BY puts NULLs first on one engine and last on the other: write NULLS FIRST / NULLS LAST.",
    "row order": "the same rows come back in a different order (collation, NULL placement or ties): add a total ORDER BY.",
    "row set": "different rows are returned: a filter, join, comparison or DISTINCT behaves differently (case sensitivity, NULL equality, collation, type coercion).",
    "text": "a string function returns different text (case folding, padding, trimming, indexing from 0 or 1).",
    "number": "a numeric result differs beyond rounding.",
    "columns": "the output columns differ (names, case folding or count).",
    "date/time": "a date or time function differs (week start, boundary counting, truncation, formatting).",
    "type": "the same cell has a different kind (number vs text).",
}


def classify(o, n, ordered: bool) -> tuple[str, str]:
    """(category, short reason) for two runs whose comparison found a difference."""
    if o[0] == "error" or n[0] == "error":
        side, r = ("old", o) if o[0] == "error" else ("new", n)
        for pat, cat in _ERR_KINDS:
            if re.search(pat, r[1]):
                return cat, f"the {side} query fails ({cat}) and the other does not"
        return "error on one engine", f"the {side} query fails and the other does not: {r[1][:120]}"
    to, tn = o[1], n[1]
    if to.columns != tn.columns:
        return "columns", f"columns {to.columns} vs {tn.columns}"
    if len(to.rows) != len(tn.rows):
        return "row set", f"{len(to.rows)} rows vs {len(tn.rows)} rows"
    if ordered and not compare_tables(to, tn, False):
        has_null = any(c is None for r in to.rows for c in r)
        return ("NULL ordering" if has_null else "row order"), "same rows in a different order"
    diffs = compare_tables(to, tn, ordered)
    if not diffs:
        return "row order", "same rows in a different order"
    d = diffs[0]
    a, b = d.before, d.after
    if a is None or b is None:
        return "NULL handling", f"{d.column}: {a!r} vs {b!r}"
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        if (isinstance(a, int) != isinstance(b, int)) or (abs(float(a) - float(b)) < 1 and float(a) != float(b)):
            if isinstance(a, int) != isinstance(b, int) or float(a).is_integer() != float(b).is_integer():
                return "integer vs decimal division", f"{d.column}: {a!r} vs {b!r}"
        if abs(float(a) - float(b)) <= 1:
            return "rounding", f"{d.column}: {a!r} vs {b!r}"
        return "number", f"{d.column}: {a!r} vs {b!r}"
    if isinstance(a, str) and isinstance(b, str):
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", a) and re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", b):
            return "date/time", f"{d.column}: {a!r} vs {b!r}"
        return "text", f"{d.column}: {a!r} vs {b!r}"
    return "type", f"{d.column}: {a!r} vs {b!r}"


# ---------------------------------------------------------------- advisory pitfalls found in the SQL text

def pitfall_hints(old_sql: str, old_engine: str | None, new_sql: str, new_engine: str | None) -> list[str]:
    """Constructs in the old query known to behave differently across engines. Advisory (found by syntax, not by
    running): the verdict never depends on them."""
    try:
        import sqlglot
        from sqlglot import exp
        tree = sqlglot.parse_one(old_sql.strip().rstrip(";"), read=old_engine if old_engine in NATIVE else old_engine)
    except Exception:
        return []
    out: list[str] = []

    def add(msg):
        if msg not in out:
            out.append(msg)
    if any(True for _ in tree.find_all(exp.Div)):
        add("division: integer / integer is integer division on Postgres and SQLite and decimal division on DuckDB; /0 is an error on Postgres and DuckDB, NULL on SQLite")
    if any(True for _ in tree.find_all(exp.Round)):
        add("ROUND: ties round half away from zero on Postgres numeric and SQLite, half to even on DuckDB/Postgres double precision")
    for o in tree.find_all(exp.Ordered):
        if o.args.get("nulls_first") is None:
            add("ORDER BY without NULLS FIRST/LAST: NULLs sort first on SQLite, last on Postgres and DuckDB (ascending)")
            break
    if any(True for _ in tree.find_all(exp.DPipe)):
        add("||: concatenating a NULL gives NULL on Postgres, DuckDB and SQLite, but not in Oracle/MySQL-style CONCAT; check CONCAT semantics on the target")
    if any(True for _ in tree.find_all(exp.Like)):
        add("LIKE: case-sensitive on Postgres and DuckDB, case-insensitive (ASCII) on SQLite")
    if any(True for _ in tree.find_all(exp.Cast)):
        add("CAST: SQLite coerces leniently, Postgres and DuckDB raise on invalid input; float to integer rounds on DuckDB and Postgres, truncates on SQLite")
    if any(True for _ in tree.find_all((exp.Substring,))):
        add("SUBSTR: a 0 or negative start position is treated differently across engines")
    if any(True for _ in tree.find_all((exp.GroupConcat, exp.ArrayAgg))):
        add("string aggregation: the separator and the order of the concatenated values are not defined without an ORDER BY inside the aggregate")
    return out


# ---------------------------------------------------------------- the check

def _extra_inputs(schema, base: dict[str, list[dict]]) -> list[sqlequiv.Input]:
    out = []
    for t, cols in schema.items():
        if not base.get(t):
            continue
        for c, k in cols.items():
            vals = {"integer": EXTRA_INTEGERS, "number": EXTRA_NUMBERS, "text": EXTRA_TEXT}.get(k, [])
            for v in vals:
                out.append(sqlequiv.Input(f"{t}.{c} = {v!r} in one row", {**base, t: [{**base[t][0], c: v}] + base[t][1:]}))
    return out


def check_migration(old_sql: str, new_sql: str, schema: dict, old_engine: str, new_engine: str,
                    max_inputs: int = 200, seed: int = 1337, ordered: bool = False,
                    sample_rows: dict | None = None) -> dict:
    """Run the old query on `old_engine` and the new one on `new_engine`; see the module docstring."""
    oe, ne = canon_engine(old_engine) or "duckdb", canon_engine(new_engine) or "duckdb"
    old, new = Side(old_sql, oe), Side(new_sql, ne)
    record = {"format": FORMAT, "old": {"sql": old_sql, "engine": oe, "mode": old.mode, "sha256": sqlequiv._sha(old_sql)},
              "new": {"sql": new_sql, "engine": ne, "mode": new.mode, "sha256": sqlequiv._sha(new_sql)},
              "schema": schema, "seed": seed, "max_inputs": max_inputs, "ordered": ordered}
    both = old.native and new.native
    record["verification"] = ("executed on both engines" if both else
                              "SIMULATED: a side whose engine is not installed here is translated by sqlglot and run on DuckDB, "
                              "not on the vendor engine; differences only that engine shows are not measured")
    versions = {}
    for s in (old, new):
        if s.native and s.name not in versions:
            try:
                versions[s.name] = s.runner.version()
            except Exception as exc:
                record.update(verdict="error", detail=f"engine {s.name} is not available: {exc}")
                return record
    record["engines"] = versions
    if sample_rows:
        sample_rows = sqlequiv.coerce_sample_rows(sample_rows, schema)
        record["sample_rows"] = sample_rows
    dial = None if old.native else oe
    keys = sqlequiv.join_key_classes(schema, old_sql, new_sql, dialect=dial if dial else None)
    inputs = sqlequiv.generate_inputs(schema, seed, max_inputs, sqlequiv.harvest_dates(old_sql, new_sql),
                                      sqlequiv.harvest_strings(old_sql, new_sql) + EXTRA_TEXT, keys, sample_rows)
    base = inputs[0].tables if inputs else {}
    typical = next((i.tables for i in inputs if i.label == "typical rows"), base)
    inputs = inputs + _extra_inputs(schema, typical)
    record["inputs_digest"] = sqlequiv._sha(json.dumps([[i.label, i.tables] for i in inputs], sort_keys=True, default=str))
    record["hints"] = pitfall_hints(old_sql, oe, new_sql, ne)
    notes: list[str] = []
    if not both:
        from fixwitness.transfer import transfer_notes
        for s in (old, new):
            if not s.native:
                notes.extend(n for n in transfer_notes([s.sql], s.name) if n not in notes)
    record["notes"] = notes
    ran = both_failed = 0
    try:
        for inp in inputs:
            o, n = old.run(schema, inp.tables), new.run(schema, inp.tables)
            for side, r in (("old", o), ("new", n)):
                if r[0] == "unreadable":
                    record.update(verdict="error", detail=f"the {side} query could not be read or translated: {r[1]}")
                    return record
            if ran == 0 and o[0] == "error" and n[0] != "error":  # the source query itself is broken: nothing to migrate
                record.update(verdict="error", inputs_run=1, detail=f"the old query fails on ordinary rows: {o[1]}")
                return record
            # unlike sql-equiv, a NEW query that fails on the target engine where the old one runs IS the finding
            # (missing function, strict cast, overflow, syntax the target does not accept)
            ran += 1
            if o[0] == "error" and n[0] == "error":
                both_failed += 1
            why = sqlequiv.compare(o, n, ordered)
            if why:
                small = _shrink(old, new, schema, inp.tables, ordered)
                so, sn = old.run(schema, small), new.run(schema, small)
                why = sqlequiv.compare(so, sn, ordered) or why
                cat, reason = classify(so, sn, ordered)
                record.update(verdict="different", inputs_run=ran, detail=why, category=cat, category_help=HELP.get(cat, ""),
                              counterexample={"label": inp.label,
                                              "tables": {t: sqlequiv._csv(schema[t], r).decode() for t, r in small.items()},
                                              "old_result": so[1] if isinstance(so[1], str) else sqlequiv._table_csv(so[1]),
                                              "new_result": sn[1] if isinstance(sn[1], str) else sqlequiv._table_csv(sn[1]),
                                              "why": why, "reason": reason})
                return record
    finally:
        for s in (old, new):
            if s.runner:
                s.runner.close()
    if both_failed == ran:
        record.update(verdict="error", inputs_run=ran, detail="both queries failed on every generated input")
    else:
        record.update(verdict="equivalent", inputs_run=ran, inputs_both_failed=both_failed,
                      detail=f"no difference on {ran} generated inputs")
    return record


def _shrink(old: Side, new: Side, schema, tables, ordered, budget: int = 60):
    tables = {t: list(r) for t, r in tables.items()}

    def differs(tb) -> bool:
        return sqlequiv.compare(old.run(schema, tb), new.run(schema, tb), ordered) is not None
    changed = True
    while changed and budget > 0:
        changed = False
        for t in tables:
            i = 0
            while i < len(tables[t]) and budget > 0:
                budget -= 1
                cand = {**tables, t: tables[t][:i] + tables[t][i + 1:]}
                if differs(cand):
                    tables, changed = cand, True
                else:
                    i += 1
    return tables


def replay(record: dict) -> tuple[bool, str]:
    if record.get("format") != FORMAT:
        return False, f"not a {FORMAT} record"
    again = check_migration(record["old"]["sql"], record["new"]["sql"], record["schema"], record["old"]["engine"],
                            record["new"]["engine"], record["max_inputs"], record["seed"], record["ordered"],
                            record.get("sample_rows"))
    if again["verdict"] != record["verdict"]:
        return False, f"verdict changed: was {record['verdict']}, now {again['verdict']}"
    if record["verdict"] == "different" and again["counterexample"] != record["counterexample"]:
        return False, "same verdict, but the counterexample differs (an engine version may differ)"
    return True, f"reproduces: {record['verdict']} ({record.get('detail', '')})"


def render(record: dict) -> str:
    v = record["verdict"]
    o, n = record["old"], record["new"]
    lines = [f"fixwitness migrate: {v.upper()} - {record.get('detail', '')}",
             f"old on {o['engine']} ({o['mode']}), new on {n['engine']} ({n['mode']}): {record.get('verification', '')}"]
    if record.get("engines"):
        lines.append("engines: " + "; ".join(record["engines"].values()))
    if v == "different":
        ce = record["counterexample"]
        lines.append(f"category: {record['category']}: {record.get('category_help', '')}")
        lines.append(f"smallest input found ({ce['label']}):")
        for t, text in ce["tables"].items():
            lines.append(f"  table {t}:\n" + "\n".join("    " + x for x in text.strip().splitlines()))
        lines.append("  old result:\n" + "\n".join("    " + x for x in ce["old_result"].strip().splitlines()))
        lines.append("  new result:\n" + "\n".join("    " + x for x in ce["new_result"].strip().splitlines()))
    elif v == "equivalent":
        lines.append("Evidence on generated inputs, not a proof. Silence on a construct is not verification; see the hints below.")
    lines += ["hint: " + h for h in record.get("hints", [])]
    lines += ["note: " + x[len("dialect transfer: "):] for x in record.get("notes", []) if x.startswith("dialect transfer: ")]
    return "\n".join(lines)
