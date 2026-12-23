"""Unit tests for offline dbt/dbt_utils macro shims."""
import json
import unittest
from pathlib import Path
from unittest import mock

try:
    import jinja2  # noqa: F401
    HAVE_JINJA = True
except ImportError:
    HAVE_JINJA = False

try:
    import duckdb
    HAVE_DUCKDB = True
except ImportError:
    HAVE_DUCKDB = False

from fixwitness import dbtshims
from fixwitness.dbtrender import Project, RenderError, render_model


@unittest.skipUnless(HAVE_JINJA, "needs jinja2")
class DbtShimsTests(unittest.TestCase):
    def test_oracle_json_valid_and_known_names(self):
        path = Path(dbtshims.__file__).with_name("dbtshims_oracle.json")
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertIsInstance(data, dict)
        for k in data:
            self.assertIn(k, dbtshims.SHIMS)

    def test_inactive_shim_leaves_model_unsure(self):
        with mock.patch.object(dbtshims, "active", return_value=False):
            with self.assertRaises(RenderError):
                render_model("select {{ dbt.date_trunc('day', 'opened_at') }} from t", Project(None))

    def test_active_shim_renders_date_trunc(self):
        with mock.patch.object(dbtshims, "active", return_value=True):
            out = render_model("select {{ dbt.date_trunc('day', 'opened_at') }} from t", Project(None))
        self.assertEqual(out, "select date_trunc('day', opened_at) from t")

    def test_date_spine_non_literal_raises(self):
        with mock.patch.object(dbtshims, "active", return_value=True):
            with self.assertRaisesRegex(RenderError, "non-literal date"):
                render_model("{{ dbt.date_spine('day', 'current_date', \"cast('2030-01-01' as date)\") }}",
                             Project(None))

    def test_generate_surrogate_key_sql(self):
        with mock.patch.object(dbtshims, "active", return_value=True):
            out = render_model("select {{ dbt_utils.generate_surrogate_key(['id', 'sku']) }}", Project(None))
        self.assertIn("md5(", out)
        self.assertIn("coalesce(cast(id as VARCHAR), 'dbt_utils_surrogate_key_null')", out)
        self.assertIn("coalesce(cast(sku as VARCHAR), 'dbt_utils_surrogate_key_null')", out)
        self.assertIn("'-'", out)

    @unittest.skipUnless(HAVE_DUCKDB, "needs duckdb")
    def test_date_spine_metricflow_on_duckdb(self):
        sql = (
            "with days as ({{ dbt.date_spine('day', \"cast('2000-01-01' as date)\", \"cast('2030-01-01' as date)\") }}) "
            "select count(*), min(cast(date_day as date)), max(cast(date_day as date)) from days"
        )
        with mock.patch.object(dbtshims, "active", return_value=True):
            rendered = render_model(sql, Project(None))
        self.assertIn("date_day", rendered)
        con = duckdb.connect()
        cnt, mn, mx = con.execute(rendered).fetchone()
        # dbt.date_spine excludes end_date: 2000-01-01 .. 2029-12-31 is 10958 days (2000..2029 incl. 8 leap years)
        self.assertEqual(cnt, 10958)
        self.assertEqual(str(mn), "2000-01-01")
        self.assertEqual(str(mx), "2029-12-31")

    @unittest.skipUnless(HAVE_DUCKDB, "needs duckdb")
    def test_surrogate_key_on_duckdb(self):
        with mock.patch.object(dbtshims, "active", return_value=True):
            sql = render_model(
                "select {{ dbt_utils.generate_surrogate_key(['id', 'sku']) }} "
                "from (values (1, 'A'), (null, 'A')) t(id, sku)",
                Project(None),
            )
        con = duckdb.connect()
        rows = [r[0] for r in con.execute(sql).fetchall()]
        exp = list(con.execute(
            "select md5('1-A'), md5('dbt_utils_surrogate_key_null-A')").fetchone())
        self.assertEqual(rows, list(exp))


if __name__ == "__main__":
    unittest.main()


# Outputs recorded from real dbt-core 1.12.8 + dbt-duckdb (dbt compile, whitespace normalised).
_REAL_DBT = [
    ("dbt.string_literal('abc')", "'abc'"),
    ('dbt.string_literal("it\'s")', "'it's'"),
    ("dbt.string_literal('')", "''"),
    ("dbt.array_construct([1,2,3])", "array[ 1 , 2 , 3 ]"),
    ("""dbt.array_construct(["'a'","'b'"])""", "array[ 'a' , 'b' ]"),
    ("dbt.array_construct([], 'integer')", "array[]::integer[]"),
    ("dbt.array_construct([])", "array[]::integer[]"),
    ('dbt.array_construct(["x"], "text")', "array[ x ]"),
    ("dbt.current_timestamp_backcompat()", "current_timestamp::timestamp"),
]


@unittest.skipUnless(HAVE_JINJA, "needs jinja2")
class DbtShimsRealDbtParityTests(unittest.TestCase):
    def test_matches_recorded_real_dbt_output(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            proj = Project(Path(d))
            for expr, want in _REAL_DBT:
                got = render_model("select {{ " + expr + " }}", proj, force_shims=True)
                self.assertEqual(" ".join(got.split()), "select " + want, expr)

    def test_new_shims_active_in_oracle(self):
        for n in ("dbt.string_literal", "dbt.array_construct", "dbt.current_timestamp_backcompat"):
            self.assertTrue(dbtshims.active(n), n)
