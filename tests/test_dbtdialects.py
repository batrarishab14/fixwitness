"""dbt's cross-database macros must be rendered in the dialect the model is read back in.

Before: the offline render wrote DuckDB SQL whatever the project's warehouse, so `{{ dbt.datediff(a, b, 'day') }}` in a
Snowflake or BigQuery project became `date_diff('day', a, b)`, was read there as "b minus a, unit = the third argument",
could not run on any row, and dbt-impact reported SAME for a wrong edit from the inputs without rows."""
import pytest

pytest.importorskip("sqlglot")

import unittest
from unittest import mock

try:
    import duckdb
    import jinja2  # noqa: F401
    import sqlglot
    import yaml  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

from fixwitness import dbtdialects, dbtproject, dbtrender, dbtshims

COLUMNS = {"id": "INTEGER", "opened_at": "TIMESTAMP", "closed_at": "TIMESTAMP", "label": "VARCHAR", "qty": "INTEGER"}
ROWS = """(1, timestamp '2024-01-06 23:10:00', timestamp '2024-01-07 01:05:30', 'a-b-c', 5),
          (2, timestamp '2024-03-31 08:00:00', timestamp '2023-12-20 09:30:00', 'it''s', 0),
          (3, timestamp '2024-02-29 12:00:00', timestamp '2024-02-29 12:00:00', '', -7),
          (4, null, timestamp '2024-05-01 00:00:00', null, null),
          (5, timestamp '2022-12-31 00:00:00', timestamp '2024-01-01 00:00:00', '42', 100)"""


def _manifest(sql, adapter):
    return {
        "metadata": {"adapter_type": adapter, "project_name": "tickets"},
        "nodes": {"model.tickets.durations": {
            "resource_type": "model", "name": "durations", "language": "sql", "relation_name": "db.marts.durations",
            "original_file_path": "models/durations.sql", "config": {"materialized": "view"},
            "depends_on": {"nodes": ["source.tickets.desk.tickets"]}, "raw_code": sql}},
        "sources": {"source.tickets.desk.tickets": {
            "source_name": "desk", "name": "tickets", "identifier": "tickets", "relation_name": "db.desk.tickets",
            "columns": {c: {"name": c, "data_type": t} for c, t in COLUMNS.items()}}},
        "macros": {},
    }


def _impact(old, new, dialect):
    src = " as v from {{ source('desk', 'tickets') }}"
    res = dbtproject.dbt_impact_projects(old_manifest=_manifest("select id, " + old + src, dialect),
                                         new_manifest=_manifest("select id, " + new + src, dialect),
                                         dialect=dialect, max_cases=60)
    return res["models"][0] if res["models"] else res


def _render(expr, dialect, force=True):
    return dbtrender.render_model("{{ " + expr + " }}", dbtrender.Project(None, sql_dialect=dialect), force_shims=force)


# (macro call, aggregate?) -- every shim and every built-in macro of the renderer that returns an expression
CALLS = [(f"dbt.datediff('opened_at', 'closed_at', '{p}')", False)
         for p in ("day", "month", "quarter", "year", "hour", "minute", "second")]
CALLS += [(f"dbt.date_trunc('{p}', 'opened_at')", False) for p in ("day", "month", "quarter", "year")]
CALLS += [(f"dbt.dateadd('{p}', 2, 'opened_at')", False) for p in ("day", "week", "month", "year", "hour")]
CALLS += [(c, False) for c in (
    "dbt.dateadd('day', 'qty', 'opened_at')",
    "dbt.last_day('opened_at', 'month')", "dbt.last_day('opened_at', 'quarter')",
    "dbt.hash('label')", "dbt.concat(['label', \"'x'\"])", "dbt.string_literal('plain')",
    "dbt_utils.generate_surrogate_key(['id', 'label'])",
    "dbt.safe_cast('id', dbt.type_string())", "dbt.cast_bool_to_text('qty > 1')",
    "dbt.split_part('label', \"'-'\", 1)", "dbt.position(\"'b'\", 'label')", "dbt.right('label', 2)",
    "dbt.length('label')", "dbt.array_construct([1, 2])",
    "dbt.replace('label', \"'a'\", \"'z'\")")]
CALLS += [(c, True) for c in ("dbt.any_value('id')", "dbt.bool_or('qty > 1')", "dbt.listagg('label', \"','\")")]


def _values(expr_sql, dialect, aggregate):
    """The expression read in `dialect`, translated to DuckDB as fixwitness does, and run on ROWS."""
    sql = f"select id, {expr_sql} as v from tickets" + (" group by id" if aggregate else "")
    con = duckdb.connect()
    con.execute("set timezone = 'UTC'")
    con.execute("create table tickets (" + ", ".join(f"{c} {t}" for c, t in COLUMNS.items()) + ")")
    con.execute(f"insert into tickets values {ROWS}")
    out = sqlglot.transpile(sql, read=dialect, write="duckdb")[0]
    kind = con.execute(f"select any_value(typeof(v)) from ({out})").fetchone()[0]
    plain = "cast(v at time zone 'UTC' as varchar)" if "TIME ZONE" in kind else \
        "cast(v as timestamp)::varchar" if kind in ("DATE", "TIMESTAMP") else \
        "cast(v as bigint)::varchar" if kind in ("DOUBLE", "INTEGER", "BIGINT") else "cast(v as varchar)"
    return con.execute(f"select id, {plain} from ({out}) order by id").fetchall()


@unittest.skipUnless(HAVE, "needs duckdb, jinja2, sqlglot, yaml")
class MacrosMeanTheSameInEveryDialect(unittest.TestCase):
    def test_every_macro_reads_back_as_itself(self):
        for call, aggregate in CALLS:
            want = _values(_render(call, "duckdb"), "duckdb", aggregate)
            self.assertEqual(len(want), 5)
            for dialect in dbtdialects.DIALECTS:
                if dialect == "bigquery" and "split_part" in call:
                    continue   # NULL, not '', where there is no such part: see below
                with self.subTest(call=call, dialect=dialect):
                    self.assertEqual(_values(_render(call, dialect), dialect, aggregate), want)

    def test_bigquery_split_part(self):
        for n, want in ((1, ["a", "it's", "", None, "42"]), (2, ["b", None, None, None, None]),
                        (-1, ["c", "it's", "", None, "42"])):
            sql = _render(f"dbt.split_part('label', \"'-'\", {n})", "bigquery")
            self.assertEqual([v for _, v in _values(sql, "bigquery", False)], want, sql)

    def test_date_constant(self):
        for dialect in dbtdialects.DIALECTS:
            got = _values(_render("dbt.date(2024, 1, 2)", dialect), dialect, False)
            self.assertEqual({v for _, v in got}, {"2024-01-02 00:00:00"}, dialect)

    def test_quotes_in_string_macros(self):
        for dialect in dbtdialects.DIALECTS + ("duckdb",):
            sql = "'" + _render('dbt.escape_single_quotes("it\'s")', dialect) + "'"
            self.assertEqual({v for _, v in _values(sql, dialect, False)}, {"it's"}, dialect)

    def test_date_spine_and_float_type(self):
        for dialect in dbtdialects.DIALECTS + ("duckdb",):
            spine = _render("dbt.date_spine('week', \"cast('2024-01-01' as date)\", \"cast('2024-01-29' as date)\")", dialect)
            sql = sqlglot.transpile(f"select count(*), min(cast(date_week as date)) from ({spine}) s", read=dialect,
                                    write="duckdb")[0]
            n, first = duckdb.connect().execute(sql).fetchone()
            self.assertEqual((n, str(first)), (4, "2024-01-01"), dialect)
            typ = _render("dbt.type_float()", dialect)
            self.assertIn("DOUBLE" if dialect != "databricks" else typ.upper(),
                          sqlglot.transpile(f"select cast(1 as {typ})", read=dialect, write="duckdb")[0])

    def test_week_difference_is_the_warehouses_own(self):
        # Snowflake counts Monday boundaries by default, so 6 -> 7 January 2024 (Saturday, Sunday) crosses none;
        # the DuckDB macro of dbt counts Sundays. Its text also holds `//`, a comment in Snowflake.
        sql = _render("dbt.datediff('opened_at', 'closed_at', 'week')", "snowflake")
        self.assertEqual(" ".join(sql.split()), "datediff(week, opened_at, closed_at)")
        self.assertEqual(_values(sql, "snowflake", False)[0], (1, "0"))

    def test_text_is_the_adapters_own(self):
        # compared with the macros of dbt-snowflake 1.12.6, dbt-bigquery 1.12.5, dbt-postgres 1.11.0, dbt-databricks 1.13.2
        for dialect, call, want in (
                ("snowflake", "dbt.datediff('a', 'b', 'day')", "datediff(day, a, b)"),
                ("bigquery", "dbt.datediff('a', 'b', 'day')",
                 "datetime_diff(cast(b as datetime), cast(a as datetime), day)"),
                ("bigquery", "dbt.date_trunc('month', 'a')", "timestamp_trunc(cast(a as timestamp), month)"),
                ("bigquery", "dbt.hash('a')", "to_hex(md5(cast(a as string)))"),
                ("bigquery", "dbt.string_literal(\"it's\")", "'''it's'''"),
                ("postgres", "dbt.datediff('a', 'b', 'day')", "((b)::date - (a)::date)"),
                ("postgres", "dbt.dateadd('day', 3, 'a')", "a + ((interval '1 day') * (3))"),
                ("redshift", "dbt.dateadd('day', 3, 'a')", "dateadd(day, 3, a)"),
                ("databricks", "dbt.datediff('a', 'b', 'day')",
                 "timestampdiff(day, date_trunc('day', a), date_trunc('day', b))")):
            self.assertEqual(_render(call, dialect), want)

    def test_duckdb_and_unlisted_dialects_keep_the_verified_text(self):
        for dialect in ("duckdb", "trino", None):
            self.assertEqual(dbtdialects.macros(dialect), {})
        self.assertIn("date_diff('day'", _render("dbt.datediff('a', 'b', 'day')", "duckdb"))

    def test_dispatch_and_unverified_shims(self):
        project = dbtrender.Project(None, adapter="snowflake")
        out = dbtrender.render_model("select {{ adapter.dispatch('datediff', 'dbt')('a', 'b', 'day') }}", project)
        self.assertEqual(out, "select datediff(day, a, b)")
        with mock.patch.object(dbtshims, "active", return_value=False), self.assertRaises(dbtrender.RenderError):
            dbtrender.render_model("select {{ dbt.datediff('a', 'b', 'day') }}", project)   # still opt-in by the oracle file

    def test_note_names_the_dialect(self):
        notes = []
        dbtrender.render_model("select {{ dbt.datediff('a', 'b', 'day') }}", dbtrender.Project(None, adapter="snowflake"),
                               notes=notes)
        self.assertIn("written as snowflake SQL", notes[0])


@unittest.skipUnless(HAVE, "needs duckdb, jinja2, sqlglot, yaml")
class PostgresRunsTheMacrosAsWritten(unittest.TestCase):
    """--postgres-url runs the rendered SQL on Postgres itself, so the text must be Postgres SQL, not only read back right."""

    def test_on_a_local_postgres(self):
        from fixwitness import pglocal
        try:
            pglocal.find_bin()
            import psycopg  # noqa: F401
        except (pglocal.Unavailable, ImportError) as exc:
            self.skipTest(str(exc))
        with pglocal.cluster() as con:
            con.execute("create temp table tickets (" + ", ".join(f"{c} {t}" for c, t in COLUMNS.items()) + ")")
            con.execute(f"insert into tickets values {ROWS}")
            for call, aggregate in CALLS + [("dbt.datediff('opened_at', 'closed_at', 'week')", False),
                                            ("dbt.safe_cast('qty', dbt.type_float())", False)]:
                sql = f"select id, {_render(call, 'postgres')} as v from tickets" + (" group by id" if aggregate else "")
                with self.subTest(call=call):
                    self.assertEqual(len(con.execute(sql).fetchall()), 5)
            days = con.execute(f"select id, {_render(CALLS[0][0], 'postgres')} from tickets order by id").fetchall()
            self.assertEqual(days, [(1, 1), (2, -102), (3, 0), (4, None), (5, 366)])
            spine = _render("dbt.date_spine('day', \"cast('2024-01-01' as date)\", \"cast('2024-01-05' as date)\")", "postgres")
            self.assertEqual(con.execute(f"select count(*) from ({spine}) s").fetchone(), (4,))


@unittest.skipUnless(HAVE, "needs duckdb, jinja2, sqlglot, yaml")
class DbtImpactVerdicts(unittest.TestCase):
    WRONG = [
        ("{{ dbt.datediff('opened_at', 'closed_at', 'day') }}", "{{ dbt.datediff('closed_at', 'opened_at', 'day') }}"),
        ("{{ dbt.datediff('opened_at', 'closed_at', 'day') }}", "{{ dbt.datediff('opened_at', 'closed_at', 'day') }} + 1"),
        ("{{ dbt.datediff('opened_at', 'closed_at', 'month') }}", "{{ dbt.datediff('opened_at', 'closed_at', 'year') }}"),
        ("{{ dbt.datediff('opened_at', 'closed_at', 'week') }}", "{{ dbt.datediff('closed_at', 'opened_at', 'week') }}"),
        ("{{ dbt.dateadd('day', 1, 'opened_at') }}", "{{ dbt.dateadd('day', 2, 'opened_at') }}"),
        ("{{ dbt.hash('label') }}", "{{ dbt.hash('id') }}"),
    ]

    def test_wrong_edits_differ(self):
        for dialect in ("snowflake", "bigquery", "duckdb"):
            for old, new in self.WRONG:
                with self.subTest(dialect=dialect, new=new):
                    self.assertEqual(_impact(old, new, dialect)["status"], "DIFFERS")

    def test_harmless_edits_do_not_differ(self):
        for dialect, raw in (("snowflake", "datediff(day, opened_at, closed_at)"),
                             ("bigquery", "datetime_diff(cast(closed_at as datetime), cast(opened_at as datetime), day)")):
            macro = "{{ dbt.datediff('opened_at', 'closed_at', 'day') }}"
            self.assertEqual(_impact(macro, raw, dialect)["status"], "SAME", dialect)   # macro replaced by what it emits
            self.assertEqual(_impact(macro, f"0 + {macro}", dialect)["status"], "SAME", dialect)

    def test_bigquery_date_trunc_is_never_same(self):
        got = _impact("{{ dbt.date_trunc('month', 'opened_at') }}", "{{ dbt.date_trunc('year', 'opened_at') }}", "bigquery")
        self.assertNotEqual(got["status"], "SAME")   # DIFFERS where DuckDB can return TIMESTAMPTZ (needs pytz)
        self.assertNotIn("Binder", got.get("reason", ""))


@unittest.skipUnless(HAVE, "needs duckdb, jinja2, sqlglot, yaml")
class VerifyWithProject(unittest.TestCase):
    def test_verify_reads_the_macro_in_the_given_dialect(self):
        import tempfile
        from pathlib import Path
        from fixwitness.standalone import verify_sql
        with tempfile.TemporaryDirectory() as d:
            Path(d, "dbt_project.yml").write_text("name: tickets\nversion: '1.0'\nprofile: x\n", encoding="utf-8")
            sql = "select id, {{ dbt.datediff('%s', '%s', 'day') }} as v from tickets"
            schema = "create table tickets (id integer, opened_at timestamp, closed_at timestamp);"
            rec = verify_sql(sql % ("opened_at", "closed_at"), sql % ("closed_at", "opened_at"), schema, dialect="snowflake",
                             project_old=d, project_new=d)
        self.assertEqual(rec["verdict"], "different", rec.get("detail"))


if __name__ == "__main__":
    unittest.main()
