"""dbt-impact with a dbt catalog: tables whose columns the catalog lists are pinned during schema inference, so
`SELECT *` over them keeps its columns (off without a catalog: unchanged)."""
import pytest

pytest.importorskip("sqlglot")

import unittest

try:
    import duckdb  # noqa: F401
    import sqlglot  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

from fixwitness import dbtimpact, depsfallback, standalone

LOG = {"event_type": "text", "id": "integer"}
CONN = {"id": "integer", "name": "text"}
Q_NOT_QUALIFIED = ('with log_cte as (select * from log), c as (select * from connection) '
                   'select event_type, name from log_cte join c on log_cte.id = c.id')
Q_DERIVED = 'with source as (select * from raw_orders) select id, store_id from source'


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class TestPinKnown(unittest.TestCase):
    def test_unqualified_over_star_ctes(self):
        ms = {"log": LOG, "connection": CONN}
        with self.assertRaises(standalone.InferenceError):
            dbtimpact._build_model_schema(Q_NOT_QUALIFIED, Q_NOT_QUALIFIED, {}, ms, "duckdb")
        schema, _, _ = dbtimpact._build_model_schema(Q_NOT_QUALIFIED, Q_NOT_QUALIFIED, {}, ms, "duckdb", pin_known=True)
        self.assertEqual(schema["log"]["event_type"], "text")

    def test_derived_star_keeps_columns(self):
        ms = {"raw_orders": {"id": "integer", "store_id": "integer"}}
        with self.assertRaises(standalone.InferenceError):
            dbtimpact._build_model_schema(Q_DERIVED, Q_DERIVED, {}, ms, "duckdb")
        schema, _, _ = dbtimpact._build_model_schema(Q_DERIVED, Q_DERIVED, {}, ms, "duckdb", pin_known=True)
        self.assertEqual(set(schema["raw_orders"]), {"id", "store_id"})

    def test_star_except_not_expanded(self):
        import sqlglot
        from sqlglot.optimizer.scope import build_scope
        tree = sqlglot.parse_one("select * exclude (a) from t", read="duckdb")
        scope = build_scope(tree)
        self.assertIsNone(standalone._known_projection(scope, {"t": {"a": "integer", "b": "integer"}}))

    def test_no_declared_is_unchanged(self):
        import sqlglot
        from sqlglot.optimizer.scope import build_scope
        scope = build_scope(sqlglot.parse_one("select * from t", read="duckdb"))
        self.assertIsNone(standalone._known_projection(scope))
        self.assertEqual(standalone._known_projection(scope, {"t": {"a": "integer"}}), {"a"})


class TestRepoAlias(unittest.TestCase):
    def test_ads_short_name_last(self):
        c = depsfallback._candidates("fivetran/twitter_ads")
        self.assertEqual(c[-1], "https://github.com/fivetran/dbt_twitter.git")
        self.assertEqual(c[0], "https://github.com/fivetran/twitter_ads.git")

    def test_other_names_unchanged(self):
        self.assertFalse(any("dbt_utils.git" == x.rsplit("/", 1)[-1] and x.count("dbt_utils") > 1
                             for x in depsfallback._candidates("dbt-labs/dbt_utils")))
        self.assertEqual(len(depsfallback._candidates("fivetran/google")), 3)  # no _ads suffix: nothing added


if __name__ == "__main__":
    unittest.main()
