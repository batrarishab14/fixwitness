"""`fixwitness upgrade`: the same code, an old and a new version of the thing under it, any output difference is a finding.

    fixwitness upgrade pandas  FILE.py:func --from 1.5.3 --to 2.2.3
    fixwitness upgrade polars  FILE.py:func --from 0.20.25 --to 1.9.0
    fixwitness upgrade numpy   FILE.py:func --from 1.26.4 --to 2.2.6
    fixwitness upgrade duckdb  QUERY.sql --schema S --from 1.1.3 --to 1.5.6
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
EXIT = {"pass": 0, "fail": 1, "unverified": 2, "error": 2}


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
        src_root = str(Path(__file__).resolve().parents[1])
        env = dict(os.environ)
        env["PYTHONPATH"] = src_root + os.pathsep + env.get("PYTHONPATH", "")
        self.proc = subprocess.Popen([python, "-c", _DUCK_WORKER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, text=True, env=env)
        line = self.proc.stdout.readline()
        if not line:
            raise UpgradeCheckError(f"duckdb {version} could not start: {self.proc.stderr.read()[-300:]}")
        self.version = "duckdb " + json.loads(line)["version"]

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
        if both_failed == ran:
            record.update(verdict="error", inputs_run=ran, detail="the query failed on every generated input on both "
                          "versions (a table or column missing from the schema?)")
        elif drops:
            record.update(verdict="unverified", inputs_run=ran, detail=f"no difference on {ran} generated inputs, but sqlglot "
                          "may have dropped part of the query when reading it, so this is NOT evidence the upgrade is safe: "
                          + "; ".join(drops))
        else:
            record.update(verdict="pass", inputs_run=ran, detail=f"no difference on {ran} generated inputs")
        return record
    finally:
        for s in sides:
            s.close()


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
    from fixwitness.equiv.engine import parse_schema
    from fixwitness.equiv.versiondiff import VersionDiffError, check_versions
    py = f"python={python} " if python else ""
    spec_b = f"{py}{stack}=={before} {extra_before}".strip()
    spec_a = f"{py}{stack}=={after} {extra_after}".strip()
    try:
        res = check_versions(path, parse_schema(schema_text) if schema_text else None, spec_b, spec_a, stack=stack,
                             packages=[stack], n=n, ordered=ordered)
    except (VersionDiffError, OSError) as exc:
        raise UpgradeCheckError(str(exc)) from exc
    cx = res["counterexample"]
    v = res["versions"]
    if not cx and res.get("loud_inputs"):
        # The upgrade makes the code crash on one side only: loud, not a silent wrong result. Not a PASS.
        return {"format": FORMAT, "kind": stack, "path": path, "from": before, "to": after, "proof_stage": "off",
                "versions": {s: f"{stack} {v[s].get(stack)} (python {v[s]['python']})" for s in ("before", "after")},
                "verdict": "unverified", "counterexample": None,
                "detail": f"{res['loud_inputs']} generated input(s) crash on one side only: a loud change, not a silent one"}
    if cx and ordered and _same_rows_other_order(cx):
        # Noise guard: an order-only difference counts only if the SAME version, run twice, agrees with itself.
        # Otherwise the engine's own output order is unstable and the difference is not an upgrade change.
        try:
            self_res = _run_frame_pair(stack, path, schema_text, before, before, n, ordered, extra_before, extra_after, python)
        except (VersionDiffError, OSError) as exc:
            raise UpgradeCheckError(str(exc)) from exc
        if self_res["counterexample"]:
            return {"format": FORMAT, "kind": stack, "path": path, "from": before, "to": after, "proof_stage": "off",
                    "versions": {s: f"{stack} {v[s].get(stack)} (python {v[s]['python']})" for s in ("before", "after")},
                    "verdict": "unverified", "counterexample": None,
                    "detail": "row order differs, but the same version disagrees with itself on the same inputs: "
                              "the engine's output order is unstable, not an upgrade change (noise guard)"}
    return {"format": FORMAT, "kind": stack, "path": path, "from": before, "to": after, "proof_stage": "off",
            "versions": {s: f"{stack} {v[s].get(stack)} (python {v[s]['python']})" for s in ("before", "after")},
            "verdict": "fail" if cx else ("error" if res.get("all_error") else "pass"), "counterexample": cx,
            "detail": "the same code returns different output" if cx else (
                "the code fails on every generated input on both versions (" + (res.get("error") or "error")
                + "), so nothing was compared" if res.get("all_error") else "no difference on the generated inputs")}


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
    from fixwitness.equiv.engine import parse_schema
    from fixwitness.equiv.versiondiff import check_versions
    py = f"python={python} " if python else ""
    spec_b = f"{py}{stack}=={before} {extra_before}".strip()
    spec_a = f"{py}{stack}=={after} {extra_after}".strip()
    return check_versions(path, parse_schema(schema_text) if schema_text else None, spec_b, spec_a, stack=stack,
                          packages=[stack], n=n, ordered=ordered)


def run_upgrade(kind: str, path: str, *, before: str, after: str, schema: str | None = None, n: int = 3,
                ordered: bool = False, dialect: str | None = None, seed: int = 1337, max_cases: int = 100,
                extra_before: str = "", extra_after: str = "", python: str | None = None) -> dict:
    """Run one upgrade check. Never raises for a check that could not run: returns verdict "error" with the reason."""
    if kind not in STACKS:
        return {"format": FORMAT, "kind": kind, "verdict": "error", "detail": f"unknown stack {kind!r}; choose {', '.join(STACKS)}"}
    if not Path(path.split(":")[0]).is_file():
        return {"format": FORMAT, "kind": kind, "verdict": "error", "detail": f"{path.split(':')[0]} is not a file"}
    try:
        if kind in ("pandas", "polars", "pyspark", "numpy"):
            schema_text = Path(schema).read_text(encoding="utf-8") if schema and Path(schema).is_file() else schema
            return _frame_upgrade(kind, path, schema_text, before, after, n, ordered, extra_before, extra_after, python)
        return _sql_upgrade(kind, path, schema, before, after, max_cases, seed, ordered, dialect, py=python)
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
    head = {"pass": "PASS", "fail": "FAIL", "unverified": "UNVERIFIED", "error": "ERROR"}[v]
    vers = rec.get("versions")
    lines = [f"fixwitness upgrade {rec.get('kind')}: {head}"]
    if vers:
        lines.append(f"  {vers['before']}  ->  {vers['after']}")
    if v == "pass":
        lines.append(f"  {rec['detail']}.")
        lines.append("  This is evidence on generated inputs, not a proof. Inputs it cannot generate are not covered.")
    elif v == "fail":
        cx = rec["counterexample"] or {}
        lines.append("  The upgrade changes what this code returns.")
        if "columns" in cx:   # pandas / polars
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
