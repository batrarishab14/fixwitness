import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from fixwitness import cli, upgradecheck
from fixwitness.guard import translation_drops

try:
    import duckdb  # noqa: F401
    import sqlglot  # noqa: F401
    HAVE_SQL = True
except ImportError:
    HAVE_SQL = False

try:
    import psycopg  # noqa: F401
    HAVE_PSYCOPG = True
except ImportError:
    HAVE_PSYCOPG = False

BENCH = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "upgrade_release_notes"
NETWORK = bool(os.environ.get("FIXWITNESS_NETWORK_TESTS"))


def _pg_bin():
    for d in sorted(Path("/usr/lib/postgresql").glob("*/bin"), reverse=True):
        if (d / "initdb").exists() and (d / "pg_ctl").exists():
            return str(d)
    return None


@unittest.skipUnless(HAVE_SQL, "sqlglot and duckdb needed")
class GuardTests(unittest.TestCase):
    def test_dropped_constructs_are_reported(self):
        self.assertTrue(translation_drops("select a from t for update", "postgres"))
        self.assertTrue(translation_drops("select array_agg(a ignore nulls) from t", "bigquery"))

    def test_ordinary_queries_are_not_flagged(self):
        for sql, d in [("select a from t where b>1 order by a limit 5", "postgres"),
                       ("select a, rank() over (partition by b order by c) r from t qualify r=1", "snowflake"),
                       ("select a::int, ceil(x/100) from t where y ilike 'a%'", "postgres"),
                       ("select count(*) filter (where b>1) from t", "postgres"),
                       ("select sum(x) over (order by d range between interval 6 day preceding and current row) from t", "postgres"),
                       ("select a from t union all select b from u", "postgres")]:
            self.assertEqual(translation_drops(sql, d), [], sql)

    def test_no_translation_no_report(self):
        self.assertEqual(translation_drops("select a from t for update", None), [])
        self.assertEqual(translation_drops("select a from t for update", "duckdb"), [])

    def test_sql_equiv_never_says_equivalent_when_a_construct_was_dropped(self):
        from fixwitness import sqlequiv
        schema = {"t": {"a": "integer"}}
        rec = sqlequiv.check_equivalence("select a from t for update", "select a from t", schema, "postgres", "postgres", 20)
        self.assertEqual(rec["verdict"], "unverified")
        self.assertIn("NOT evidence", rec["detail"])
        self.assertTrue(rec["translation_dropped"])
        # the same pair without the dropped construct stays equivalent
        rec = sqlequiv.check_equivalence("select a from t", "select a  from t", schema, "postgres", "postgres", 20)
        self.assertEqual(rec["verdict"], "equivalent")


class UpgradeResultTests(unittest.TestCase):
    def test_exit_codes(self):
        self.assertEqual(upgradecheck.EXIT, {"pass": 0, "fail": 1, "unverified": 2, "error": 2, "warn": 3})

    def test_render_each_verdict(self):
        base = {"kind": "duckdb", "versions": {"before": "duckdb 0.7.1", "after": "duckdb 1.1.3"}, "detail": "d"}
        self.assertIn("PASS", upgradecheck.render({**base, "verdict": "pass", "detail": "no difference on 5 generated inputs"}))
        self.assertIn("UNVERIFIED", upgradecheck.render({**base, "verdict": "unverified"}))
        self.assertIn("ERROR", upgradecheck.render({**base, "verdict": "error"}))
        out = upgradecheck.render({**base, "verdict": "fail", "counterexample": {
            "tables": {"t": "id\n1\n"}, "before_result": "h\n0\n", "after_result": "h\n0.5\n"}})
        self.assertIn("FAIL", out)
        self.assertIn("input table t", out)

    def test_unknown_stack_and_missing_file_are_results_not_tracebacks(self):
        self.assertEqual(upgradecheck.run_upgrade("oracle", "x.sql", before="1", after="2")["verdict"], "error")
        res = upgradecheck.run_upgrade("pandas", "/nonexistent/m.py:f", before="1.5.3", after="2.2.3")
        self.assertEqual(res["verdict"], "error")
        self.assertIn("not a file", res["detail"])

    def test_sql_without_schema_is_an_error(self):
        with tempfile.TemporaryDirectory() as d:
            q = Path(d) / "q.sql"
            q.write_text("select 1")
            res = upgradecheck.run_upgrade("duckdb", str(q), before="1.1.3", after="1.5.6")
            self.assertEqual(res["verdict"], "error")
            self.assertIn("--schema", res["detail"])

    def test_postgres_needs_real_bin_folders(self):
        with tempfile.TemporaryDirectory() as d:
            q, s = Path(d) / "q.sql", Path(d) / "s.sql"
            q.write_text("select a from t")
            s.write_text("create table t (a integer);")
            res = upgradecheck.run_upgrade("postgres", str(q), before=d, after=d, schema=str(s))
            self.assertEqual(res["verdict"], "error")   # no sqlglot, no psycopg or no initdb: always a result, never a traceback

    def test_order_by_makes_the_comparison_ordered(self):
        if not HAVE_SQL:
            self.skipTest("sqlglot needed")
        self.assertTrue(upgradecheck._has_top_level_order("select a from t order by a", None))
        self.assertFalse(upgradecheck._has_top_level_order("select a from t", None))
        self.assertFalse(upgradecheck._has_top_level_order("select a from (select a from t order by a) x", None))


class UpgradeCliTests(unittest.TestCase):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                code = cli.main(list(argv))
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def test_missing_versions_say_what_to_give(self):
        code, _, err = self.run_cli("upgrade", "pandas", "m.py:f")
        self.assertEqual(code, 2)
        self.assertIn("--from and --to", err)
        code, _, err = self.run_cli("upgrade", "postgres", "q.sql")
        self.assertEqual(code, 2)
        self.assertIn("--from-bin", err)

    def test_error_result_exits_2_with_json(self):
        code, out, _ = self.run_cli("upgrade", "polars", "/nonexistent/m.py:f", "--from", "0.20.25", "--to", "1.9.0", "--json")
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(out)["verdict"], "error")

    def test_unknown_stack_is_rejected_by_the_parser(self):
        code, _, _ = self.run_cli("upgrade", "oracle", "q.sql")
        self.assertEqual(code, 2)


class UpgradeMcpTests(unittest.TestCase):
    def test_tool_listed_and_returns_error_result_for_bad_input(self):
        from fixwitness import mcp_server
        self.assertIn("check_upgrade", [t["name"] for t in mcp_server.TOOLS])
        res = mcp_server.HANDLERS["check_upgrade"]({"stack": "pandas", "path": "/nonexistent/m.py:f",
                                                    "from_version": "1.5.3", "to_version": "2.2.3"})
        self.assertTrue(res["isError"])
        self.assertEqual(res["structuredContent"]["verdict"], "error")


@unittest.skipUnless(HAVE_SQL and HAVE_PSYCOPG and _pg_bin(), "needs duckdb, sqlglot, psycopg and a local PostgreSQL install")
class PostgresControlTests(unittest.TestCase):
    def test_same_install_both_sides_is_not_a_success(self):
        with tempfile.TemporaryDirectory() as d:
            q, s = Path(d) / "q.sql", Path(d) / "s.sql"
            q.write_text("select g, sum(x) as s, count(*) as n from t group by g")
            s.write_text("create table t (g text, x double precision);")
            res = upgradecheck.run_upgrade("postgres", str(q), before=_pg_bin(), after=_pg_bin(), schema=str(s), max_cases=15)
            self.assertEqual(res["verdict"], "unverified", res)
            self.assertIn("could not confirm", res["detail"])
            self.assertEqual(res["proof_stage"], "off")
            self.assertEqual(res["versions"]["before"], res["versions"]["after"])


@unittest.skipUnless(NETWORK and HAVE_SQL, "set FIXWITNESS_NETWORK_TESTS=1 (installs old library versions from a package index)")
class ReleaseNoteTests(unittest.TestCase):
    def duck(self, name, ordered=False):
        return upgradecheck.run_upgrade("duckdb", str(BENCH / name), before="0.7.1", after="1.1.3", python="3.11",
                                        schema=str(BENCH / "schema_sql.sql"), max_cases=30)

    def test_duckdb_integer_division_change_is_caught(self):
        self.assertEqual(self.duck("d01_int_division.sql")["verdict"], "fail")

    def test_duckdb_control_passes(self):
        self.assertEqual(self.duck("d05_control_filter.sql")["verdict"], "pass")

    def test_polars_cumsum_removal_is_caught(self):
        res = upgradecheck.run_upgrade("polars", str(BENCH / "cases" / "l02_cumsum_removed.py") + ":f",
                                       before="0.20.25", after="1.9.0")
        self.assertEqual(res["verdict"], "fail")


if __name__ == "__main__":
    unittest.main()
