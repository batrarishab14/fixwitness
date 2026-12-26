"""dbt-shaped SQL the check used to give no answer or a wrong answer on: models composed into one query, and inputs
that line rows up across tables."""
import unittest

try:
    import duckdb
    import sqlglot  # noqa: F401
except ImportError:  # pragma: no cover
    duckdb = None


@unittest.skipIf(duckdb is None, "needs duckdb and sqlglot")
class ComposedModels(unittest.TestCase):
    def test_cte_named_like_a_source_the_inlined_model_reads(self):
        from fixwitness.checkedits import _inline
        models = {"stg_carriers": "select carrier_id, upper(mode) as transport_mode from carriers",
                  "mart": "with carriers as (select * from stg_carriers), other as (select carriers.transport_mode "
                          "from carriers), again as (select transport_mode from stg_carriers) select * from again"}
        sql = _inline(models["mart"], models, "duckdb", ("mart",))
        con = duckdb.connect()
        con.execute("create table carriers (carrier_id integer, mode varchar)")
        con.execute("insert into carriers values (1, 'ltl')")
        self.assertEqual(con.execute(sql).fetchall(), [("LTL",)])

    def test_a_whole_number_added_to_a_date(self):
        from fixwitness.equiv.sql_adapter import execute
        schema = {"t": {"d": "date", "days": "integer"}}
        got = execute("select d + days as due from t", "duckdb", schema, {"t": [("2024-01-01", 30)]})
        self.assertEqual(str(got.rows[0][0]), "2024-01-31")

    def test_group_by_the_alias_of_a_computed_column(self):
        from fixwitness.standalone import infer_sql_schema
        sql = ("select date_trunc('week', price_date) as week_start, count(*) as n "
               "from (select price_date from fuel_prices) as p group by week_start")
        self.assertEqual(list(infer_sql_schema(sql, sql, dialect="duckdb")[0]), ["fuel_prices"])

    def test_scalar_subquery_column_inside_a_computed_column(self):
        from fixwitness.standalone import infer_sql_schema
        sql = ("with p as (select * from orders), as_of as (select max(d) as as_of_date from p), "
               "aged as (select date_diff('day', o.d, (select as_of_date from as_of)) as n from p as o "
               "left join s on o.k = s.k) select sum(case when n > 30 then 1 else 0 end) from aged")
        self.assertEqual(sorted(infer_sql_schema(sql, sql, dialect="duckdb")[0]), ["orders", "s"])

    def test_columns_a_model_can_never_return_null_in(self):
        from fixwitness.dbtimpact import _never_null
        sql = ("with renamed as (select id, coalesce(lower(kind), 'none') as kind, coalesce(a, b) as c, "
               "case when x then 1 else 0 end as flag, case when x then 1 end as maybe from t) select * from renamed")
        self.assertEqual(_never_null(sql, "duckdb"), {"kind", "flag"})
        joined = "with a as (select coalesce(v, 0) as v from t) select a.v from u left join a on u.k = a.k"
        self.assertEqual(_never_null(joined, "duckdb"), set())


@unittest.skipIf(duckdb is None, "needs duckdb and sqlglot")
class AlignedInputs(unittest.TestCase):
    SCHEMA = {"orders": {"order_id": "integer", "status": "text"},
              "refunds": {"refund_id": "integer", "order_id": "integer", "amount": "integer"}}

    def differs(self, old, new, schema=None):
        from fixwitness.sqlequiv import check_equivalence
        rec = check_equivalence(old, new, schema or self.SCHEMA, "duckdb", "duckdb")
        self.assertEqual(rec["verdict"], "different")

    def test_rows_that_tell_apart_common_edits(self):
        from fixwitness.sqlequiv import _aligned_inputs
        sql = ("select o.order_id from orders o left join refunds r on o.order_id = r.order_id "
               "where o.status <> 'void' or r.amount > 0")
        made = {i.label: i.tables for i in _aligned_inputs(self.SCHEMA, (sql, sql))}
        lone = made["aligned rows (orders.status = 'void' in one row with nothing attached)"]
        self.assertEqual([r["status"] for r in lone["orders"]][2], "void")
        self.assertNotIn(3, [r["order_id"] for r in lone["refunds"]])
        self.assertIsNone(made["aligned rows (refunds.amount NULL in one row)"]["refunds"][1]["amount"])

    def test_left_join_made_inner(self):
        old = ("select o.order_id from orders o left join refunds r on o.order_id = r.order_id "
               "where o.status <> 'void' or r.amount > 0")
        self.differs(old, old.replace("left join", "join"))

    def test_rank_made_dense_rank(self):
        schema = {"scores": {"score_id": "integer", "team": "text", "points": "integer"}}
        old = "select score_id, rank() over (partition by team order by points desc) as r from scores"
        self.differs(old, old.replace("rank()", "dense_rank()"), schema)

    def test_case_dropped_from_a_ratio(self):
        schema = {"trips": {"trip_id": "integer", "lane": "text", "miles": "integer", "revenue": "number"}}
        old = ("select lane, sum(case when miles is not null then revenue end) / nullif(sum(miles), 0) as per_mile "
               "from trips group by lane")
        self.differs(old, old.replace("case when miles is not null then revenue end", "revenue"), schema)


if __name__ == "__main__":
    unittest.main()
