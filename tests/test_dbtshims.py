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
