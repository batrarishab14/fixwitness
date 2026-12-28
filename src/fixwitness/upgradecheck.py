"""`fixwitness upgrade`: the same code, an old and a new version of the thing under it, any output difference is a finding.

    fixwitness upgrade pandas  FILE.py:func --from 1.5.3 --to 2.2.3
    fixwitness upgrade polars  FILE.py:func --from 0.20.25 --to 1.9.0
    fixwitness upgrade numpy   FILE.py:func --from 1.26.4 --to 2.2.6
    fixwitness upgrade duckdb  QUERY.sql --schema S --from 1.1.3 --to 1.5.6
    fixwitness upgrade pandas  FILE.py:run --from 2.0.3 --to 2.1.0     (zero-argument mode: run() takes no parameters and builds its own data)
    fixwitness upgrade duckdb  FILE.py:run --from 0.9.2 --to 1.0.0     (Python code that calls duckdb, same zero-argument mode)
    fixwitness upgrade postgres QUERY.sql --schema S --from-bin /usr/lib/postgresql/15/bin --to-bin /usr/lib/postgresql/16/bin

The code is never edited; only the library or engine changes. The result is one of
  PASS       no difference on N generated inputs (evidence, not a proof)
  FAIL       the upgrade changes the output; the smallest input that shows it is printed
  UNVERIFIED nothing differed, but the check cannot vouch for it (a construct was dropped when the SQL was read)
  ERROR      the check could not run (install failed, no schema, the code fails on ordinary rows)
There is no proof stage here: it would reason about the SQL text, and the text does not change in an upgrade.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

FORMAT = "fixwitness.upgrade/1"
STACKS = ("pandas", "polars", "pyspark", "numpy", "duckdb", "postgres")
EXIT = {"pass": 0, "fail": 1, "unverified": 2, "error": 2, "warn": 3}

_STRICT_WARN_CATS = (
    "FutureWarning:",
    "DeprecationWarning:",
    "PendingDeprecationWarning:",
)


class UpgradeCheckError(Exception):
    pass


# ---------------------------------------------------------------- DuckDB: one virtualenv per version

_DUCK_WORKER = r'''
import sys, json, os
proto = os.fdopen(os.dup(1), "w", buffering=1)
sys.stdout = sys.stderr
from fixwitness import sqlequiv
from fixwitness.equiv import versiondiff as vd
import duckdb
proto.write(json.dumps({"ready": True, "version": duckdb.__version__}) + "\n")
for line in sys.stdin:
    m = json.loads(line)
    status, out = sqlequiv._run(m["sql"], m["dialect"], m["schema"], m["tables"])
    if status == "ok":
        res = {"status": "ok", "table": vd.table_to_json(out)}
    else:
        res = {"status": status, "error": out}
    proto.write(json.dumps(res) + "\n")
'''


class _DuckSide:
    def __init__(self, version: str, py: str | None = None):
        from fixwitness.equiv.versiondiff import VersionDiffError, ensure_env
        try:
            python = ensure_env(f"{'python=' + py + ' ' if py else ''}duckdb=={version} sqlglot")
        except VersionDiffError as exc:
            raise UpgradeCheckError(str(exc)) from exc
        from fixwitness.equiv.versiondiff import worker_pythonpath
        env = dict(os.environ)
        # only the fixwitness package: its parent folder is site-packages for an installed copy, whose duckdb would
        # shadow the pinned one on BOTH sides
        env["PYTHONPATH"] = worker_pythonpath() + os.pathsep + env.get("PYTHONPATH", "")
        self.proc = subprocess.Popen([python, "-c", _DUCK_WORKER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, text=True, env=env)
        line = self.proc.stdout.readline()
        if not line:
            raise UpgradeCheckError(f"duckdb {version} could not start: {self.proc.stderr.read()[-300:]}")
        got = json.loads(line)["version"]
        if got != version:
            self.close()
            raise UpgradeCheckError(f"duckdb {got} was imported, but the environment pins duckdb=={version}: the check "
                                    "would not compare the two versions")
        self.version = "duckdb " + got

    def run(self, sql, dialect, schema, tables):
        from fixwitness.equiv.versiondiff import table_from_json
        self.proc.stdin.write(json.dumps({"sql": sql, "dialect": dialect, "schema": schema, "tables": tables},
                                         default=str) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        if not line:
            raise UpgradeCheckError("the duckdb worker died: " + self.proc.stderr.read()[-300:])
        res = json.loads(line)
        if res["status"] == "ok":
            return "ok", table_from_json(res["table"])
        return res["status"], res["error"]

    def close(self):
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=10)
        except Exception:
            self.proc.kill()


# ---------------------------------------------------------------- PostgreSQL: a throwaway server per install

_COLTYPE = {"integer": "BIGINT", "number": "DOUBLE PRECISION", "text": "TEXT", "date": "DATE",
            "timestamp": "TIMESTAMP", "boolean": "BOOLEAN"}


class _PostgresSide:
    """A temporary cluster started from one PostgreSQL install (a directory holding initdb and pg_ctl)."""

    def __init__(self, bin_dir: str):
        b = Path(bin_dir)
        if not (b / "initdb").exists() or not (b / "pg_ctl").exists():
            raise UpgradeCheckError(f"{bin_dir} holds no initdb/pg_ctl (give the bin folder of a PostgreSQL install, "
                                    f"for example /usr/lib/postgresql/16/bin)")
        try:
            import psycopg
        except ImportError as exc:
            raise UpgradeCheckError("postgres upgrades need psycopg (pip install 'psycopg[binary]')") from exc
        self._psycopg = psycopg
        self.bin = b
        self.root = Path(tempfile.mkdtemp(prefix="fixwitness-pg-"))
        self.prefix: list[str] = []
        if hasattr(os, "geteuid") and os.geteuid() == 0:   # postgres refuses to run as root
            import pwd
            try:
                pw = pwd.getpwnam("postgres")
            except KeyError as exc:
                raise UpgradeCheckError("running as root and there is no 'postgres' user to run the server as") from exc
            os.chown(self.root, pw.pw_uid, pw.pw_gid)
            os.chmod(self.root, 0o755)
            self.prefix = ["su", "postgres", "-s", "/bin/sh", "-c"]
        import socket
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        r = self._sh(f"'{b}/initdb' -D '{self.root}/data' -A trust -U postgres --locale=C -E UTF8")
        if r.returncode:
            self.close()
            raise UpgradeCheckError("initdb failed: " + (r.stderr or r.stdout)[-300:])
        r = self._sh(f"'{b}/pg_ctl' -D '{self.root}/data' -o \"-p {self.port} -c listen_addresses=127.0.0.1 "
                     f"-k {self.root} -c fsync=off\" -l '{self.root}/log' -w start")
        if r.returncode:
            self.close()
            raise UpgradeCheckError("pg_ctl start failed: " + (r.stderr or r.stdout)[-300:])
        self.dsn = f"host=127.0.0.1 port={self.port} user=postgres dbname=postgres"
        with psycopg.connect(self.dsn, autocommit=True) as c:
            self.version = c.execute("select version()").fetchone()[0].split(" on ")[0]

    def _sh(self, cmd: str):
        argv = self.prefix + [cmd] if self.prefix else ["/bin/sh", "-c", cmd]
        return subprocess.run(argv, capture_output=True, text=True, timeout=120)

    def run(self, sql, dialect, schema, tables):
        from fixwitness.equiv import Table
        from datetime import date, datetime
        try:
            with self._psycopg.connect(self.dsn, autocommit=True) as con:
                for t, cols in schema.items():
                    con.execute(f'CREATE TEMP TABLE "{t}" (' + ", ".join(f'"{c}" {_COLTYPE[k]}' for c, k in cols.items()) + ")")
                    rows = []
                    for r in tables.get(t, []):
                        rows.append(tuple(date.fromisoformat(r[c]) if k == "date" and isinstance(r[c], str)
                                          else datetime.fromisoformat(r[c]) if k == "timestamp" and isinstance(r[c], str)
                                          else r[c] for c, k in cols.items()))
                    if rows:
                        with con.cursor() as cur:
                            cur.executemany(f'INSERT INTO "{t}" VALUES (' + ",".join(["%s"] * len(cols)) + ")", rows)
                cur = con.execute(sql.strip().rstrip(";"))
                names = [d.name.lower() for d in (cur.description or [])]
                return "ok", Table(names, [tuple(r) for r in cur.fetchall()])
        except self._psycopg.errors.Error as exc:
            return "error", f"{type(exc).__name__}: {exc}"[:300]

    def close(self):
        if (self.root / "data").exists():
            self._sh(f"'{self.bin}/pg_ctl' -D '{self.root}/data' -m immediate stop")
        shutil.rmtree(self.root, ignore_errors=True)


# ---------------------------------------------------------------- the check

def _sql_upgrade(kind: str, path: str, schema_path: str | None, before: str, after: str, n: int, seed: int,
                 ordered: bool, dialect: str | None, sample_rows=None, py: str | None = None) -> dict:
    from fixwitness import sqlequiv
    from fixwitness.equiv import compare_tables  # noqa: F401  (compare_tables is used through sqlequiv.compare)
    from fixwitness.guard import translation_drops
    from fixwitness.sqlequiv import (generate_inputs, harvest_bounds, harvest_dates, harvest_strings, join_key_classes, parse_schema)
    if not schema_path:
        raise UpgradeCheckError("give --schema (CREATE TABLE statements, or JSON {table: {column: type}})")
    sql = Path(path).read_text(encoding="utf-8")
    if not ordered and _has_top_level_order(sql, dialect or ("postgres" if kind == "postgres" else None)):
        ordered = True   # the query promises an order, so an order change is a change in what it returns
    if kind == "postgres" and dialect is None:
        dialect = "postgres"
    schema = parse_schema(Path(schema_path).read_text(encoding="utf-8"), dialect)
    record = {"format": FORMAT, "kind": kind, "path": path, "from": before, "to": after, "seed": seed,
              "proof_stage": "off", "schema": schema, "ordered": ordered}
    keys = join_key_classes(schema, sql, sql, dialect=dialect)
    inputs = generate_inputs(schema, seed, n, harvest_dates(sql, sql), harvest_strings(sql, sql, dialect=dialect), keys,
                             sample_rows, harvest_bounds(sql, sql, dialect=dialect))
    cast_cols = numeric_cast_columns(sql, dialect or ("postgres" if kind == "postgres" else "duckdb"))
    if cast_cols:
        for inp in inputs:
            inp.tables = _numeric_text(inp.tables, schema, cast_cols)
        record["numeric_text_columns"] = sorted(cast_cols)
    # Postgres runs the text as written on both sides; DuckDB goes through sqlglot when a dialect is named, and
    # then a dropped construct would be dropped on BOTH sides and could never show up as a difference.
    drops = translation_drops(sql, dialect, "duckdb") if kind == "duckdb" else []
    record["translation_dropped"] = drops
    sides = []
    try:
        mk = _DuckSide if kind == "duckdb" else _PostgresSide
        sides = [mk(before, py), mk(after, py)] if kind == "duckdb" else [mk(before), mk(after)]
        record["versions"] = {"before": sides[0].version, "after": sides[1].version}

        def run(side, tables):
            rows = {t: [{c: r.get(c) for c in schema[t]} for r in tables.get(t, [])] for t in schema}
            return sides[side].run(sql, dialect, schema, rows if kind == "duckdb" else
                                   {t: [r for r in tables.get(t, [])] for t in schema})

        ran = both_failed = 0
        for inp in inputs:
            a, b = run(0, inp.tables), run(1, inp.tables)
            if ran == 0 and (a[0] == "error") != (b[0] == "error"):
                # one side fails on ordinary rows: still a finding for an upgrade (the new version rejects, or only
                # the old one did), reported as such
                pass
            if a[0] == "unreadable" or b[0] == "unreadable":
                record.update(verdict="error", detail=f"the query could not be read: {a[1] if a[0] == 'unreadable' else b[1]}")
                return record
            ran += 1
            both_failed += a[0] == "error" and b[0] == "error"
            why = sqlequiv.compare(a, b, ordered)
            if why:
                small = _shrink(inp.tables, schema, run, ordered)
                sa, sb = run(0, small), run(1, small)
                why = sqlequiv.compare(sa, sb, ordered) or why
                record.update(verdict="fail", inputs_run=ran, detail=why, counterexample={
                    "label": inp.label,
                    "tables": {t: sqlequiv._csv(schema[t], r).decode() for t, r in small.items()},
                    "before_result": sa[1] if isinstance(sa[1], str) else sqlequiv._table_csv(sa[1]),
                    "after_result": sb[1] if isinstance(sb[1], str) else sqlequiv._table_csv(sb[1])})
                return record
        record["inputs_both_failed"] = both_failed
        crashed = (f"; {both_failed} of {ran} inputs failed on both versions and were not compared" if both_failed else "")
        if both_failed == ran:
            record.update(verdict="error", inputs_run=ran, detail="the query failed on every generated input on both "
                          "versions (a table or column missing from the schema?)")
        elif _mostly_crashed(both_failed, ran):
            record.update(verdict="unverified", inputs_run=ran, detail=f"no difference, but {both_failed} of {ran} generated "
                          "inputs failed on both versions, so only " f"{ran - both_failed} were compared: NOT evidence the "
                          "upgrade is safe (give --sample rows the query accepts, or fix the schema)")
        elif drops:
            record.update(verdict="unverified", inputs_run=ran, detail=f"no difference on {ran} generated inputs, but sqlglot "
                          "may have dropped part of the query when reading it, so this is NOT evidence the upgrade is safe: "
                          + "; ".join(drops))
        else:
            record.update(verdict="pass", inputs_run=ran, detail=f"no difference on {ran - both_failed} generated inputs{crashed}")
        return record
    finally:
        for s in sides:
            s.close()


def _mostly_crashed(both: int, total: int) -> bool:
    """More than half the inputs crashed on BOTH versions: the few that were compared cannot carry a PASS."""
    return total > 0 and both * 2 > total


def _frame_schema(text: str | None) -> dict | None:
    """--schema for the pandas/Polars/NumPy path: `col=kind,...` or JSON {col: kind}. Anything else is an error.

    It used to go through engine.parse_schema alone, which turns text it cannot split on "=" (a JSON file, `col:int`, a
    mistyped path) into {} with no word, and the check then ran on a GUESSED schema and could say PASS."""
    from fixwitness.equiv.engine import EquivError, parse_schema
    if text is None or not str(text).strip():
        return None
    t = str(text).strip()
    hint = "give col=kind,col=kind or a JSON file {\"col\": \"kind\"}"
    if t.startswith("{"):
        try:
            spec = json.loads(t)
        except ValueError as exc:
            raise UpgradeCheckError(f"could not read --schema as JSON ({exc}); {hint}") from exc
    else:
        bad = [p.strip() for p in t.split(",") if p.strip() and "=" not in p]
        if bad:
            raise UpgradeCheckError(f"could not read --schema: {bad[0]!r} is not col=kind (or the file does not exist); {hint}")
        spec = t
    try:
        schema = parse_schema(spec)
    except (EquivError, ValueError, TypeError, AttributeError) as exc:
        raise UpgradeCheckError(f"could not read --schema: {exc}") from exc
    if not schema:
        raise UpgradeCheckError(f"--schema names no column; {hint}")
    return schema


def numeric_cast_columns(sql: str, dialect: str | None) -> set:
    """Text columns the query casts to a number (CAST(x AS INT), x::INTEGER, also through REGEXP_REPLACE/TRIM...).
    TRY_CAST is left out: it does not fail on text that is not a number."""
    try:
        import sqlglot
        from sqlglot import exp
        tree = sqlglot.parse_one(sql.strip().rstrip(";"), read=dialect)
    except Exception:
        return set()
    out = set()
    for c in tree.find_all(exp.Cast):
        if isinstance(c, exp.TryCast) or c.args.get("safe"):
            continue
        to = c.args.get("to")
        if to is not None and to.is_type(*exp.DataType.INTEGER_TYPES, *exp.DataType.REAL_TYPES, exp.DataType.Type.DECIMAL):
            out.update(col.name for col in c.this.find_all(exp.Column))
    return out


def _numeric_text(tables: dict, schema: dict, cols: set) -> dict:
    """Keep inputs runnable when the query casts a text column to a number: a value with no digit becomes its length
    as text (deterministic), other values keep their digits' meaning. NULL stays NULL."""
    if not cols:
        return tables
    out = {}
    for t, rows in tables.items():
        tc = [c for c in schema.get(t, {}) if c in cols and schema[t][c] == "text"]
        if not tc:
            out[t] = rows
            continue
        new = []
        for r in rows:
            r = dict(r)
            for c in tc:
                v = r.get(c)
                if isinstance(v, str) and not v.strip().lstrip("-").isdigit():
                    r[c] = str(len(v))
            new.append(r)
        out[t] = new
    return out


def _has_top_level_order(sql: str, dialect: str | None) -> bool:
    try:
        import sqlglot
        from sqlglot import exp
        tree = sqlglot.parse_one(sql.strip().rstrip(";"), read=dialect)
        return isinstance(tree, exp.Query) and tree.args.get("order") is not None
    except Exception:
        return "order by" in sql.lower()


def _shrink(tables, schema, run, ordered, budget: int = 40):
    from fixwitness import sqlequiv
    tables = {t: list(r) for t, r in tables.items()}

    def differs(tb):
        return sqlequiv.compare(run(0, tb), run(1, tb), ordered) is not None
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


def _frame_upgrade(stack: str, path: str, schema_text: str | None, before: str, after: str, n: int, ordered: bool,
                   extra_before: str, extra_after: str, python: str | None) -> dict:
    from fixwitness.equiv.versiondiff import VersionDiffError, check_versions
    py = f"python={python} " if python else ""
    spec_b = f"{py}{stack}=={before} {extra_before}".strip()
    spec_a = f"{py}{stack}=={after} {extra_after}".strip()
    schema = _frame_schema(schema_text)
    try:
        res = check_versions(path, schema, spec_b, spec_a, stack=stack,
                             packages=[stack], n=n, ordered=ordered)
    except (VersionDiffError, OSError) as exc:
        raise UpgradeCheckError(str(exc)) from exc
    cx = res["counterexample"]
    v = res["versions"]
    total, both = res.get("inputs_run", 0), res.get("both_error_inputs", 0)
    counts = {"inputs_run": total, "inputs_both_crashed": both}
    if not cx and res.get("returns_none") and not res.get("all_error"):
        return {"format": FORMAT, "kind": stack, "path": path, "from": before, "to": after, "proof_stage": "off",
                "versions": {s: f"{stack} {v[s].get(stack)} (python {v[s]['python']})" for s in ("before", "after")},
                "verdict": "unverified", "counterexample": None, **counts,
                "detail": "the function returns None on every input, so there was no output to compare (changes it makes "
                          "to its argument, prints or files it writes are not compared): NOT evidence the upgrade is safe. "
                          "Return the result, or check a function that does"}
    if not cx and not res.get("loud_inputs") and not res.get("all_error") and _mostly_crashed(both, total):
        # Most inputs crash on BOTH versions (no difference is possible there), so "no difference" rests on the few left.
        return {"format": FORMAT, "kind": stack, "path": path, "from": before, "to": after, "proof_stage": "off",
                "versions": {s: f"{stack} {v[s].get(stack)} (python {v[s]['python']})" for s in ("before", "after")},
                "verdict": "unverified", "counterexample": None, **counts,
                "detail": f"no difference, but {both} of {total} generated inputs crash on both versions "
                          f"({res.get('last_error') or 'error'}), so only {total - both} were compared: NOT evidence the "
                          "upgrade is safe (give a schema or --sample rows the code accepts)"}
    if not cx and res.get("loud_inputs"):
        # The upgrade makes the code crash on one side only: loud, not a silent wrong result. Not a PASS.
        return {"format": FORMAT, "kind": stack, "path": path, "from": before, "to": after, "proof_stage": "off",
                "versions": {s: f"{stack} {v[s].get(stack)} (python {v[s]['python']})" for s in ("before", "after")},
                "verdict": "unverified", "counterexample": None, **counts,
                "detail": f"{res['loud_inputs']} generated input(s) crash on one side only: a loud change, not a silent one"}
    if cx:
        # Noise guard: a difference counts only if the SAME version, run twice in fresh processes, agrees with itself.
        # Otherwise the output holds random ids, timings, hash-seeded numbering or an unstable row order, and the
        # difference cannot be put on the upgrade: report "can't tell" (unverified), never PASS.
        try:
            self_res = _run_frame_pair(stack, path, schema_text, before, before, n, ordered, extra_before, extra_before, python)
        except (VersionDiffError, OSError) as exc:
            raise UpgradeCheckError(str(exc)) from exc
        if self_res["counterexample"]:
            order_only = ordered and _same_rows_other_order(cx)
            return {"format": FORMAT, "kind": stack, "path": path, "from": before, "to": after, "proof_stage": "off",
                    "versions": {s: f"{stack} {v[s].get(stack)} (python {v[s]['python']})" for s in ("before", "after")},
                    "verdict": "unverified", "counterexample": None, **counts,
                    "detail": ("row order differs, but the same version disagrees with itself on the same inputs: "
                               "the engine's output order is unstable, not an upgrade change (noise guard)") if order_only
                    else ("the output differs, but the same version run twice also gives different output on the same "
                          "inputs (random ids, timings or unstable numbering): can't tell whether the upgrade changed "
                          "anything (noise guard)")}
    crashed = f"; {both} of {total} inputs crash on both versions and were not compared" if both else ""
    return {"format": FORMAT, "kind": stack, "path": path, "from": before, "to": after, "proof_stage": "off",
            "versions": {s: f"{stack} {v[s].get(stack)} (python {v[s]['python']})" for s in ("before", "after")},
            "verdict": "fail" if cx else ("error" if res.get("all_error") else "pass"), "counterexample": cx, **counts,
            "detail": "the same code returns different output" if cx else (
                "the code fails on every generated input on both versions (" + (res.get("error") or "error")
                + "), so nothing was compared" if res.get("all_error") else f"no difference on the generated inputs{crashed}")}


# ---------------------------------------------------------------- zero-argument mode: code that builds its own data
# `FILE.py:func` where func takes NO parameters. It is called once per side, each side in its own environment, and the
# returned value is turned into a table for the existing comparer (compare_tables). No new comparer.

_ZERO_WORKER = r"""
import sys, json, os, importlib.util, warnings, math
from datetime import date, datetime, time
from decimal import Decimal
file, func, out = sys.argv[1], sys.argv[2], sys.argv[3]
sys.stdout = sys.stderr   # user code that prints must not matter

def enc(v):
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return {"$": "float", "v": repr(v)}
    if isinstance(v, bool) or v is None or isinstance(v, (int, float, str)):
        return v
    if isinstance(v, datetime):
        return {"$": "dt", "v": v.isoformat()}
    if isinstance(v, date):
        return {"$": "date", "v": v.isoformat()}
    if isinstance(v, time):
        return {"$": "time", "v": v.isoformat()}
    if isinstance(v, Decimal):
        return {"$": "dec", "v": str(v)}
    if isinstance(v, bytes):
        return {"$": "bytes", "v": v.hex()}
    if isinstance(v, (list, tuple)):
        return {"$": "list", "v": [enc(x) for x in v]}
    return {"$": "repr", "v": repr(v)}

def cell(v):
    t = type(v)
    if t.__name__ in ("NaTType", "NAType"):
        return None
    if hasattr(v, "to_pydatetime"):
        try:
            return v.to_pydatetime()
        except Exception:
            return repr(v)
    if t.__module__ == "numpy" and hasattr(v, "item"):
        v = v.item()
        return cell(v) if not isinstance(v, (int, float, str, bool, bytes, type(None))) else v
    if isinstance(v, dict):
        return repr(v)
    return v

def _framelike(v):
    m, n = type(v).__module__.split(".")[0], type(v).__name__
    return (m in ("pandas", "polars") and (n in ("DataFrame", "Series") or n.endswith("Index"))) or (m == "numpy" and n == "ndarray")

def parts(res):
    # A tuple/list/dict holding frames: each part becomes its own table, kept whole (a repr would be truncated).
    items = list(res.items()) if isinstance(res, dict) else list(enumerate(res))
    cols, rows, dts = ["__part__", "__row__", "__cells__"], [], []
    for key, v in items:
        DTYPES[:] = []
        pc, pr = table(v)
        rows.append((str(key), -1, json.dumps({"columns": pc, "dtypes": list(DTYPES)})))
        rows += [(str(key), i, json.dumps([enc(c) for c in r], default=repr)) for i, r in enumerate(pr)]
    DTYPES[:] = []
    return cols, rows

def table(res):
    mod, name = type(res).__module__.split(".")[0], type(res).__name__
    if isinstance(res, (dict, list, tuple)) and any(_framelike(v) for v in (res.values() if isinstance(res, dict) else res)):
        return parts(res)
    if mod == "pandas" and name == "DataFrame":
        df = res
        cols = [str(c) for c in df.columns]
        rows = [tuple(cell(x) for x in r) for r in df.itertuples(index=False, name=None)]
        DTYPES[:] = [str(d) for d in df.dtypes]
        if type(df.index).__name__ != "RangeIndex":
            cols = ["__index__"] + cols
            rows = [(cell(i),) + r for i, r in zip(df.index, rows)]
            DTYPES[:] = [str(df.index.dtype)] + DTYPES
        return cols, rows
    if mod == "pandas" and name == "Series":
        cols = ["__index__", str(res.name) if res.name is not None else "value"]
        DTYPES[:] = [str(res.index.dtype), str(res.dtype)]
        return cols, [(cell(i), cell(v)) for i, v in zip(res.index, res.tolist())]
    if mod == "pandas" and name.endswith("Index"):
        return ["value"], [(cell(v),) for v in res.tolist()]
    if mod == "polars" and name == "DataFrame":
        return [str(c) for c in res.columns], [tuple(cell(x) for x in r) for r in res.rows()]
    if mod == "polars" and name == "Series":
        return [res.name or "value"], [(cell(v),) for v in res.to_list()]
    if mod == "numpy" and name == "ndarray":
        res = res.tolist()
    if isinstance(res, dict):
        return ["key", "value"], [(cell(k), cell(v)) for k, v in res.items()]
    if isinstance(res, (list, tuple)):
        if res and all(isinstance(r, (list, tuple)) for r in res) and len({len(r) for r in res}) == 1:
            w = len(res[0])
            return [f"c{i}" for i in range(w)], [tuple(cell(x) for x in r) for r in res]
        return ["value"], [(cell(v),) for v in res]
    return ["value"], [(cell(res),)]

result = {}
DTYPES = []   # pandas column dtypes of the returned value: int64 -> float64 with equal values is still a change
try:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        spec = importlib.util.spec_from_file_location("fw_zero_mod", file)
        mod = importlib.util.module_from_spec(spec)
        sys.path.insert(0, os.path.dirname(os.path.abspath(file)))
        spec.loader.exec_module(mod)
        value = getattr(mod, func)()
        cols, rows = table(value)
    result = {"ok": True, "table": {"columns": cols, "rows": [[enc(c) for c in r] for r in rows]}}
    if DTYPES and len(DTYPES) == len(cols):
        result["table"]["dtypes"] = ["pandas", DTYPES]
except BaseException as e:
    caught = caught if "caught" in dir() else []
    result = {"ok": False, "kind": type(e).__name__, "error": str(e)[:300]}
result["warnings"] = sorted({f"{w.category.__name__}: {str(w.message)[:160]}" for w in caught})
result["versions"] = {"python": sys.version.split()[0]}
for p in sys.argv[4:]:
    try:
        from importlib import metadata
        result["versions"][p] = metadata.version(p)
    except Exception:
        result["versions"][p] = None
with open(out, "w") as f:
    json.dump(result, f)
"""


def is_zero_arg(path: str) -> bool:
    """True when FILE.py:func names a module-level function that takes no parameters."""
    import ast
    if ":" not in path:
        return False
    file, func = path.rsplit(":", 1)
    try:
        tree = ast.parse(Path(file).read_text(encoding="utf-8"))
    except (OSError, SyntaxError, ValueError):
        return False
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == func:
            a = node.args
            return not (a.posonlyargs or a.args or a.kwonlyargs)
    return False


def _run_zero_side(spec: str, file: str, func: str, packages: list[str], timeout: int = 600) -> dict:
    from fixwitness.equiv.versiondiff import VersionDiffError, ensure_env
    try:
        exe = ensure_env(spec)
    except VersionDiffError as exc:
        raise UpgradeCheckError(str(exc)) from exc
    file = os.path.abspath(file)   # the worker runs in a temporary folder: a relative path would not be found there
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "out.json")
        try:
            proc = subprocess.run([exe, "-c", _ZERO_WORKER, file, func, out, *packages], capture_output=True,
                                  text=True, timeout=timeout, cwd=td)
        except subprocess.TimeoutExpired as exc:
            raise UpgradeCheckError(f"{spec}: timed out after {timeout}s") from exc
        if not os.path.exists(out):
            raise UpgradeCheckError(f"{spec}: worker died without a result: {(proc.stderr or '').strip()[-300:]}")
        return json.loads(Path(out).read_text(encoding="utf-8"))


def _warn_note(wb: list[str], wa: list[str]) -> str:
    only_a, only_b = [w for w in wa if w not in wb], [w for w in wb if w not in wa]
    bits = []
    if only_a:
        bits.append("warnings only after the upgrade: " + "; ".join(only_a))
    if only_b:
        bits.append("warnings only before the upgrade: " + "; ".join(only_b))
    return " | ".join(bits)


def _new_strict_warnings(warnings_obj: object) -> list[str]:
    if not isinstance(warnings_obj, dict):
        return []
    wb = warnings_obj.get("before") or []
    wa = warnings_obj.get("after") or []
    if not isinstance(wb, list) or not isinstance(wa, list):
        return []
    set_b = set(wb)
    return [w for w in wa if w not in set_b and isinstance(w, str) and w.startswith(_STRICT_WARN_CATS)]


def _zero_arg_upgrade(stack: str, path: str, before: str, after: str, extra_before: str, extra_after: str,
                      python: str | None, replay: str | None = None, strict_warnings: bool = False) -> dict:
    from fixwitness.equiv.types import compare_tables
    from fixwitness.equiv.versiondiff import table_from_json
    file, func = path.rsplit(":", 1)
    py = f"python={python} " if python else ""
    spec_b = f"{py}{stack}=={before} {extra_before}".strip()
    spec_a = f"{py}{stack}=={after} {extra_after}".strip()
    from fixwitness.equiv.versiondiff import pinned_versions, version_mismatch
    rb = _run_zero_side(spec_b, file, func, [stack])
    ra = _run_zero_side(spec_a, file, func, [stack])
    vb, va = rb.get("versions", {}), ra.get("versions", {})
    for side, spec, got in (("before", spec_b, vb), ("after", spec_a, va)):
        bad = version_mismatch(pinned_versions(spec), {k.lower(): x for k, x in got.items() if x})
        if bad:
            raise UpgradeCheckError(f"{side} environment: {bad}")
    rec = {"format": FORMAT, "kind": stack, "mode": "zero-arg", "path": path, "from": before, "to": after,
           "proof_stage": "off",
           "versions": {"before": f"{stack} {vb.get(stack)} (python {vb.get('python')})",
                        "after": f"{stack} {va.get(stack)} (python {va.get('python')})"},
           "warnings": {"before": rb.get("warnings", []), "after": ra.get("warnings", [])},
           "counterexample": None}
    wn = _warn_note(rb.get("warnings", []), ra.get("warnings", []))
    if not rb["ok"] and not ra["ok"]:
        rec.update(verdict="error", detail=f"the code raises on both versions (before: {rb['kind']}: {rb['error']}; "
                                           f"after: {ra['kind']}: {ra['error']}), so nothing was compared")
    elif rb["ok"] != ra["ok"]:
        side, bad = ("after", ra) if not ra["ok"] else ("before", rb)
        what = "after the upgrade" if side == "after" else "on the old version only"
        rec.update(verdict="fail", detail=f"raises {bad['kind']} {what}: {bad['error']}",
                   counterexample={"zero_arg": True, "before": "ok" if side == "after" else f"raises {bad['kind']}: {bad['error']}",
                                   "after": f"raises {bad['kind']}: {bad['error']}" if side == "after" else "ok",
                                   "error_side": side})
    else:
        tb, ta = table_from_json(rb["table"]), table_from_json(ra["table"])
        diffs = compare_tables(tb, ta, ordered=True)
        none_b = tb.columns == ["value"] and tb.rows == [(None,)]
        if not diffs and none_b and ta.columns == ["value"] and ta.rows == [(None,)]:
            rec.update(verdict="unverified", detail="the function returns None on both versions, so there was no output to "
                       "compare (what it prints or writes to files is not compared): NOT evidence the upgrade is safe")
        elif diffs:
            rec.update(verdict="fail", detail="the same code returns different output: " + "; ".join(
                f"{d.kind}: {d.detail}" + (f" (row {d.row}, {d.column}: {d.before!r} -> {d.after!r})" if d.kind == "cell" else "")
                for d in diffs[:3]),
                counterexample={"zero_arg": True, "columns_before": tb.columns, "columns_after": ta.columns,
                                "before": [list(r) for r in tb.rows], "after": [list(r) for r in ta.rows]})
        else:
            rec.update(verdict="pass", detail="the function returns the same output on both versions (one call per side, no generated inputs)")
    if wn:
        rec["detail"] += f" [{wn}]"
    if replay:
        rec["replay"] = replay
    if strict_warnings and rec.get("verdict") == "pass":
        new_warns = _new_strict_warnings(rec.get("warnings"))
        if new_warns:
            rec["verdict"] = "warn"
            rec["strict_warnings"] = new_warns
    return rec


def _same_rows_other_order(cx: dict) -> bool:
    """True when before and after hold the same rows in a different order (a row-order-only difference)."""
    b, a = cx.get("before"), cx.get("after")
    if b is None or a is None or b == a:
        return False
    def canon(x):   # -0.0 and 0.0 are the same value here; tuples and lists are the same row shape
        if isinstance(x, float) and x == 0.0:
            return 0.0
        if isinstance(x, (list, tuple)):
            return [canon(y) for y in x]
        return x
    return sorted(json.dumps(canon(r), sort_keys=True, default=repr) for r in b) == \
        sorted(json.dumps(canon(r), sort_keys=True, default=repr) for r in a)


def _run_frame_pair(stack, path, schema_text, before, after, n, ordered, extra_before, extra_after, python):
    from fixwitness.equiv.versiondiff import check_versions
    py = f"python={python} " if python else ""
    spec_b = f"{py}{stack}=={before} {extra_before}".strip()
    spec_a = f"{py}{stack}=={after} {extra_after}".strip()
    return check_versions(path, _frame_schema(schema_text), spec_b, spec_a, stack=stack,
                          packages=[stack], n=n, ordered=ordered)


def run_upgrade(kind: str, path: str, *, before: str, after: str, schema: str | None = None, n: int = 3,
                ordered: bool = False, dialect: str | None = None, seed: int = 1337, max_cases: int = 100,
                extra_before: str = "", extra_after: str = "", python: str | None = None,
                strict_warnings: bool = False) -> dict:
    """Run one upgrade check. Never raises for a check that could not run: returns verdict "error" with the reason."""
    if kind not in STACKS:
        return {"format": FORMAT, "kind": kind, "verdict": "error", "detail": f"unknown stack {kind!r}; choose {', '.join(STACKS)}"}
    if not Path(path.split(":")[0]).is_file():
        return {"format": FORMAT, "kind": kind, "verdict": "error", "detail": f"{path.split(':')[0]} is not a file"}
    try:
        if ":" in path and (kind == "duckdb" or kind in ("pandas", "polars", "pyspark", "numpy")) \
                and path.rsplit(":", 1)[0].endswith(".py") and is_zero_arg(path):
            # zero-argument mode: the code builds its own data; called once per side (duckdb: Python code calling duckdb)
            replay = (f"fixwitness upgrade {kind} {path} --from {before} --to {after}"
                      + (f" --python {python}" if python else "")
                      + (f" --with-before '{extra_before}'" if extra_before else "")
                      + (f" --with-after '{extra_after}'" if extra_after else ""))
            return _zero_arg_upgrade(kind, path, before, after, extra_before, extra_after, python, replay,
                                     strict_warnings=strict_warnings)
        if kind in ("pandas", "polars", "pyspark", "numpy"):
            schema_text = Path(schema).read_text(encoding="utf-8") if schema and Path(schema).is_file() else schema
            return _frame_upgrade(kind, path, schema_text, before, after, n, ordered, extra_before, extra_after, python)
        res = _sql_upgrade(kind, path, schema, before, after, max_cases, seed, ordered, dialect, py=python)
        if kind == "postgres" and res.get("verdict") == "pass":
            # not a success: the value that behaves differently may not have been generated
            res.update(verdict="unverified", detail=f"could not confirm: {res['detail']}. This does not show the upgrade is safe")
        return res
    except UpgradeCheckError as exc:
        if "StackUnavailable" in str(exc):   # e.g. PySpark without Java: nothing ran, so nothing is claimed
            return {"format": FORMAT, "kind": kind, "path": path, "from": before, "to": after, "proof_stage": "off",
                    "verdict": "unverified", "detail": str(exc)[:400]}
        return {"format": FORMAT, "kind": kind, "path": path, "from": before, "to": after, "proof_stage": "off",
                "verdict": "error", "detail": str(exc)}
    except Exception as exc:   # a worker or parse failure must come back as a result, not a traceback
        return {"format": FORMAT, "kind": kind, "path": path, "from": before, "to": after, "proof_stage": "off",
                "verdict": "error", "detail": f"{type(exc).__name__}: {exc}"[:400]}


def render(rec: dict) -> str:
    v = rec["verdict"]
    head = {"pass": "PASS", "fail": "FAIL", "unverified": "UNVERIFIED", "error": "ERROR", "warn": "WARN"}[v]
    vers = rec.get("versions")
    lines = [f"fixwitness upgrade {rec.get('kind')}: {head}"]
    if vers:
        lines.append(f"  {vers['before']}  ->  {vers['after']}")
    if v == "pass":
        lines.append(f"  {rec['detail']}.")
        if rec.get("mode") == "zero-arg":
            lines.append("  Zero-argument mode: the function was called once per version; nothing was generated.")
        lines.append("  This is evidence on generated inputs, not a proof. Inputs it cannot generate are not covered.")
    elif v == "warn":
        new_warns = _new_strict_warnings(rec.get("warnings"))
        if not new_warns and isinstance(rec.get("strict_warnings"), list):
            new_warns = [w for w in rec["strict_warnings"] if isinstance(w, str)]
        for w in new_warns:
            lines.append(f"  {w[:160]}")
        lines.append("  The output is identical on the generated inputs today; the new version warns that this code stops working in a later release.")
    elif v == "fail" and rec.get("mode") == "auto":
        cx = rec["counterexample"] or {}
        fx = rec.get("fix") or {}
        lines.append(f"  {rec['package']}  {rec['path']}   pandas {rec['from']} -> {rec['to']}")
        lines.append(f"  The upgrade changes what this code returns on {rec['inputs_differ']} of {rec['inputs_compared']} "
                     f"generated inputs ({rec['inputs']}).")
        lines.append(f"  input:  {cx.get('input')}")
        lines.append(f"  before: {cx.get('before')}\n  after:  {cx.get('after')}")
        if fx.get("fixed_after_equals_before"):
            lines.append(f"  Proven: the rewrite below on pandas {rec['to']} gives back the {rec['from']} output"
                         + (", and leaves the old version unchanged." if fx.get("fixed_before_unchanged") else "."))
            if fx.get("diff"):
                lines.append("\n".join("    " + l for l in fx["diff"].splitlines()[:30]))
        else:
            lines.append("  Not explained by the generic rewrite: check by hand.")
    elif v == "fail":
        cx = rec["counterexample"] or {}
        lines.append("  The upgrade changes what this code returns.")
        if cx.get("zero_arg"):
            lines.append(f"  {rec['detail']}")
            lines.append(f"  before: {cx['before']}\n  after:  {cx['after']}")
            if rec.get("replay"):
                lines.append(f"  replay: {rec['replay']}")
        elif "columns" in cx:   # pandas / polars
            lines.append(f"  smallest input: columns {cx['columns']}, rows {cx['rows']}")
            lines.append(f"  before: {cx['before']}\n  after:  {cx['after']}")
        else:
            for t, text in cx.get("tables", {}).items():
                lines.append(f"  input table {t}:\n" + "\n".join("    " + l for l in text.strip().splitlines()))
            lines.append("  before:\n" + "\n".join("    " + l for l in str(cx.get("before_result", "")).strip().splitlines()))
            lines.append("  after:\n" + "\n".join("    " + l for l in str(cx.get("after_result", "")).strip().splitlines()))
            lines.append(f"  difference: {rec['detail']}")
    else:
        lines.append(f"  {rec['detail']}")
    return "\n".join(lines)
