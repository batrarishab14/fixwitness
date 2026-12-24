"""Regression tests."""
import json
import tempfile
import unittest
from pathlib import Path

try:
    import duckdb  # noqa: F401
    import sqlglot  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

from fixwitness import constraints, planner, sqlequiv, standalone

HASH_OLD = ("SELECT CAST(CASE WHEN HASH(src.code, src.id) > 9223372036854775807 "
            "THEN -1 * (HASH(src.code, src.id) - 9223372036854775807) ELSE HASH(src.code, src.id) END AS BIGINT) AS k, "
            "src.id AS id FROM src")
HASH_NEW = HASH_OLD.replace("src.id AS id FROM src", "src.id AS id FROM src WHERE src.id IS NOT NULL OR src.id IS NULL")
HASH_SCHEMA = "CREATE TABLE src (id BIGINT NOT NULL UNIQUE, code VARCHAR);"


class Int64Limits(unittest.TestCase):
    def test_bump_stays_in_64_bits(self):
        for step in (1, 2, 5):
            self.assertLess(constraints._bump(2 ** 63 - 1, "integer", step), 2 ** 63)

    def test_planted_value_must_fit_64_bits(self):
        self.assertFalse(planner._fits_kind("integer", 2 ** 63))
        self.assertTrue(planner._fits_kind("integer", 2 ** 63 - 1))
        self.assertTrue(planner._fits_kind("integer", -(2 ** 63)))

    @unittest.skipUnless(HAVE, "requires duckdb and sqlglot")
    def test_hash_threshold_is_not_planted_in_a_bigint_column(self):
        schema = sqlequiv.parse_schema(HASH_SCHEMA, "duckdb")
        bounds = sqlequiv.harvest_bounds(HASH_OLD, HASH_NEW, dialect="duckdb")
        for inp in sqlequiv.generate_inputs(schema, 1337, 100, [], [], [], None, bounds):
            for rows in inp.tables.values():
                for row in rows:
                    for v in row.values():
                        if isinstance(v, int) and not isinstance(v, bool):
                            self.assertTrue(-(2 ** 63) <= v < 2 ** 63, (inp.label, v))

    @unittest.skipUnless(HAVE, "requires duckdb and sqlglot")
    def test_hash_model_gets_a_verdict(self):
        rec = standalone.verify_sql(HASH_OLD, HASH_NEW, HASH_SCHEMA, "duckdb", max_cases=60)
        self.assertEqual(rec["status"], "PASS", rec.get("detail"))


@unittest.skipUnless(HAVE, "requires duckdb and sqlglot")
class NoUpstreamTables(unittest.TestCase):
    OLD = "SELECT m // 60 AS h, m % 60 AS mi FROM (SELECT unnest(generate_series(0, 1439)) AS m) ORDER BY 1, 2"
    NEW = "SELECT m // 60 AS h, m % 60 AS mi FROM (SELECT unnest(generate_series(0, 1439)) AS m) ORDER BY h, mi"

    def test_blank_schema_file_for_a_model_with_no_ref(self):
        rec = standalone.verify_sql("SELECT 1 AS x", "SELECT 1 AS x", "\n", "duckdb")
        self.assertEqual(rec["status"], "PASS", rec.get("detail"))

    def test_duckdb_array_functions_are_not_a_gate_reason_on_duckdb(self):
        rec = standalone.verify_sql(self.OLD, self.NEW, None, "duckdb", max_cases=20)
        self.assertEqual(rec["status"], "PASS", rec.get("detail"))


def _project(tmp: Path, adapter: str = "duckdb", catalog: dict | None = None) -> str:
    (tmp / "dbt_project.yml").write_text("name: p\nprofile: p\nversion: '1.0'\n", encoding="utf-8")
    (tmp / "profiles.yml").write_text(
        f"p:\n  target: dev\n  outputs:\n    dev:\n      type: {adapter}\n      path: x.duckdb\n", encoding="utf-8")
    if catalog is not None:
        (tmp / "target").mkdir()
        (tmp / "target" / "catalog.json").write_text(json.dumps(catalog), encoding="utf-8")
    return str(tmp)


def _catalog() -> dict:
    def node(name, cols):
        return {"metadata": {"schema": "main_silver", "name": name, "database": "d"},
                "columns": {c: {"type": t, "index": i, "name": c} for i, (c, t) in enumerate(cols, 1)}}
    return {"nodes": {"model.p.a": node("a", [("id", "BIGINT"), ("biografi", "VARCHAR")]),
                      "model.p.b": node("b", [("id", "BIGINT"), ("navn", "VARCHAR")])}, "sources": {}}


@unittest.skipUnless(HAVE, "requires duckdb and sqlglot")
class ProjectDialectAndCatalog(unittest.TestCase):
    # `//` is DuckDB integer division: sqlglot's default dialect cannot read it
    DIV_OLD = "SELECT id // 60 AS h FROM main_silver.a"
    DIV_NEW = "SELECT CAST(FLOOR(id / 60) AS BIGINT) AS h FROM main_silver.a"
    # unqualified columns over two tables: inference alone cannot place them
    JOIN_OLD = "SELECT biografi, navn FROM main_silver.a JOIN main_silver.b ON a.id = b.id"
    JOIN_NEW = "SELECT biografi, navn FROM main_silver.b JOIN main_silver.a ON a.id = b.id"

    def test_duckdb_project_reads_sql_as_duckdb(self):
        with tempfile.TemporaryDirectory() as t:
            proj = _project(Path(t), catalog=_catalog())
            rec = standalone.verify_sql(self.DIV_OLD, self.DIV_OLD, project_old=proj, project_new=proj, max_cases=20)
        self.assertEqual(rec["status"], "PASS", rec.get("detail"))
        self.assertTrue(any("adapter is duckdb" in n for n in rec["notes"]), rec["notes"])

    def test_other_adapters_are_not_forced_to_duckdb(self):
        with tempfile.TemporaryDirectory() as t:
            proj = _project(Path(t), adapter="snowflake")
            self.assertIsNone(standalone._project_duckdb_dialect(proj, proj, None, None, False))

    def test_schema_is_read_from_catalog_json(self):
        with tempfile.TemporaryDirectory() as t:
            proj = _project(Path(t), catalog=_catalog())
            rec = standalone.verify_sql(self.JOIN_OLD, self.JOIN_NEW, project_old=proj, project_new=proj, max_cases=30)
        self.assertEqual(rec["status"], "PASS", rec.get("detail"))
        self.assertTrue(any("catalog.json" in n for n in rec["notes"]), rec["notes"])

    def test_without_a_catalog_the_answer_says_how_to_get_one(self):
        with tempfile.TemporaryDirectory() as t:
            proj = _project(Path(t))
            rec = standalone.verify_sql(self.JOIN_OLD, self.JOIN_NEW, project_old=proj, project_new=proj, max_cases=30)
        self.assertEqual(rec["status"], "NEEDS_SCHEMA")
        self.assertIn("dbt docs generate", rec["detail"])

    def test_a_table_missing_from_the_catalog_falls_back_to_inference(self):
        cat = _catalog()
        del cat["nodes"]["model.p.b"]
        with tempfile.TemporaryDirectory() as t:
            proj = _project(Path(t), catalog=cat)
            rec = standalone.verify_sql(self.JOIN_OLD, self.JOIN_NEW, project_old=proj, project_new=proj, max_cases=30)
        self.assertEqual(rec["status"], "NEEDS_SCHEMA")


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(HAVE, "requires duckdb and sqlglot")
class TimeBudget(unittest.TestCase):
    SLOW_OLD = "SELECT count(*) AS c FROM range(400000) a, range(400000) b"
    SLOW_NEW = "SELECT count(*) AS c FROM range(400000) b, range(400000) a"

    def test_a_check_that_runs_out_of_time_says_so_instead_of_hanging(self):
        import time
        start = time.monotonic()
        rec = standalone.verify_sql(self.SLOW_OLD, self.SLOW_NEW, "CREATE TABLE t (id BIGINT);", "duckdb", max_cases=20,
                                    prove=False, time_budget_seconds=2)
        self.assertLess(time.monotonic() - start, 60)
        self.assertEqual(rec["status"], "UNSURE", rec.get("detail"))
        self.assertIn("time budget", rec["detail"])
        self.assertIn("NOT evidence", rec["detail"])

    def test_no_budget_is_the_library_default(self):
        rec = standalone.verify_sql("SELECT 1 AS x", "SELECT 1 AS x")
        self.assertEqual(rec["status"], "PASS")
