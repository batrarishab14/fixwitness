"""Regression tests and controls for numeric expression thresholds, cast boundaries,
timestamp-vs-date comparisons, window order disagreement, rounding before aggregates, and schema inference."""
import unittest

try:
    import duckdb  # noqa: F401
    import sqlglot  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

if HAVE:
    from fixwitness import dbtimpact, sqlequiv, standalone


def _verdict(old: str, new: str, schema: dict) -> str:
    return sqlequiv.check_equivalence(old, new, schema)["verdict"]


def _manifest(models: dict, sources: dict | None = None, adapter: str = "duckdb") -> dict:
    nodes = {}
    for name, spec in models.items():
        deps = [f"model.proj.{d}" if d in models else f"source.proj.src.{d}" for d in spec.get("depends_on", [])]
        nodes[f"model.proj.{name}"] = {
            "resource_type": "model",
            "name": name,
            "language": "sql",
            "relation_name": f'"main"."{name}"',
            "original_file_path": f"models/{name}.sql",
            "config": {"materialized": "view"},
            "depends_on": {"nodes": deps},
            "compiled_code": spec["sql"],
        }
    src = {
        f"source.proj.src.{name}": {
            "source_name": "src",
            "name": name,
            "identifier": name,
            "relation_name": f'"main"."{name}"',
            "columns": spec.get("columns", {}),
        }
        for name, spec in (sources or {}).items()
    }
    return {"metadata": {"adapter_type": adapter, "project_name": "proj"}, "nodes": nodes, "sources": src}


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class SqlEquivAndInferenceGapsTests(unittest.TestCase):
    # UNTUNED
    def test_a_expr_threshold_and_control(self):
        schema = {"invoices": {"inv_id": "integer", "net_total": "number"}}
        old = "SELECT inv_id FROM invoices WHERE net_total > 40.0"
        new = "SELECT inv_id FROM invoices WHERE net_total * net_total > 1600.0"
        self.assertEqual(_verdict(old, new, schema), "different")

        ctrl_old = "SELECT inv_id FROM invoices WHERE ABS(net_total) > 40.0"
        ctrl_new = "SELECT inv_id FROM invoices WHERE net_total > 40.0 OR net_total < -40.0"
        self.assertEqual(_verdict(ctrl_old, ctrl_new, schema), "equivalent")

    # UNTUNED
    def test_b_cast_integer_boundary_and_control(self):
        schema = {"parcels": {"parcel_id": "integer", "mass_lb": "number"}}
        old = "SELECT parcel_id FROM parcels WHERE mass_lb > 12"
        new = "SELECT parcel_id FROM parcels WHERE CAST(mass_lb AS INT) > 12"
        self.assertEqual(_verdict(old, new, schema), "different")

        ctrl_old = "SELECT parcel_id FROM parcels WHERE FLOOR(mass_lb) >= 12"
        ctrl_new = "SELECT parcel_id FROM parcels WHERE mass_lb >= 12"
        self.assertEqual(_verdict(ctrl_old, ctrl_new, schema), "equivalent")

    # UNTUNED
    def test_c_timestamp_vs_date_and_control(self):
        schema = {"events_log": {"ev_id": "integer", "recorded_ts": "timestamp"}}
        old = "SELECT ev_id FROM events_log WHERE recorded_ts > TIMESTAMP '2025-09-10 00:00:00'"
        new = "SELECT ev_id FROM events_log WHERE CAST(recorded_ts AS DATE) > DATE '2025-09-10'"
        self.assertEqual(_verdict(old, new, schema), "different")

        ctrl_old = "SELECT ev_id FROM events_log WHERE recorded_ts >= TIMESTAMP '2025-09-10 00:00:00'"
        ctrl_new = "SELECT ev_id FROM events_log WHERE CAST(recorded_ts AS DATE) >= DATE '2025-09-10'"
        self.assertEqual(_verdict(ctrl_old, ctrl_new, schema), "equivalent")

    # UNTUNED
    def test_d1_window_dedupe_order_and_control(self):
        schema = {"subscriptions": {"sub_id": "integer", "org_key": "text", "plan_fee": "number", "activated_on": "date"}}
        old = (
            "SELECT org_key, plan_fee FROM ("
            "SELECT org_key, plan_fee, ROW_NUMBER() OVER (PARTITION BY org_key ORDER BY activated_on DESC, sub_id DESC) AS rnk "
            "FROM subscriptions) s WHERE rnk = 1"
        )
        new = (
            "SELECT org_key, plan_fee FROM ("
            "SELECT org_key, plan_fee, ROW_NUMBER() OVER (PARTITION BY org_key ORDER BY plan_fee DESC, sub_id DESC) AS rnk "
            "FROM subscriptions) s WHERE rnk = 1"
        )
        self.assertEqual(_verdict(old, new, schema), "different")

        ctrl_new = (
            "SELECT org_key, plan_fee FROM ("
            "SELECT org_key, plan_fee, ROW_NUMBER() OVER (PARTITION BY org_key ORDER BY activated_on DESC, sub_id DESC) AS rnk "
            "FROM subscriptions) s WHERE rnk <= 1"
        )
        self.assertEqual(_verdict(old, ctrl_new, schema), "equivalent")

    # UNTUNED
    def test_d2_round_before_aggregate_and_control(self):
        schema = {"meter_readings": {"reading_id": "integer", "hub_id": "integer", "kwh": "number", "tariff": "number"}}
        old = "SELECT hub_id, SUM(kwh * tariff) AS total_charge FROM meter_readings GROUP BY hub_id"
        new = "SELECT hub_id, SUM(ROUND(kwh * tariff, 2)) AS total_charge FROM meter_readings GROUP BY hub_id"
        self.assertEqual(_verdict(old, new, schema), "different")

        ctrl_old = "SELECT hub_id, ROUND(SUM(kwh * tariff), 2) AS total_charge FROM meter_readings GROUP BY hub_id"
        ctrl_new = "SELECT hub_id, ROUND(SUM(tariff * kwh), 2) AS total_charge FROM meter_readings GROUP BY hub_id"
        self.assertEqual(_verdict(ctrl_old, ctrl_new, schema), "equivalent")

    # UNTUNED
    def test_e_schema_inference_timestamp_and_window_alias(self):
        old_ts = "SELECT job_id, CAST(queued_ts AS DATE) AS run_day FROM job_runs"
        new_ts = (
            "SELECT job_id, CASE WHEN EXTRACT(HOUR FROM queued_ts) >= 20 "
            "THEN CAST(queued_ts AS DATE) + 1 ELSE CAST(queued_ts AS DATE) END AS run_day FROM job_runs"
        )
        inferred_ts, _ = standalone.infer_sql_schema(old_ts, new_ts)
        self.assertEqual(inferred_ts["job_runs"]["queued_ts"], "timestamp")
        self.assertEqual(_verdict(old_ts, new_ts, inferred_ts), "different")

        ctrl_ts = (
            "SELECT job_id, CASE WHEN EXTRACT(HOUR FROM queued_ts) >= 0 "
            "THEN CAST(queued_ts AS DATE) ELSE CAST(queued_ts AS DATE) END AS run_day FROM job_runs"
        )
        inferred_ctrl, _ = standalone.infer_sql_schema(old_ts, ctrl_ts)
        self.assertEqual(inferred_ctrl["job_runs"]["queued_ts"], "timestamp")
        self.assertEqual(_verdict(old_ts, ctrl_ts, inferred_ctrl), "equivalent")

        q1 = (
            "SELECT account_key, tier FROM ("
            "SELECT *, ROW_NUMBER() OVER (PARTITION BY account_key ORDER BY updated_on DESC, rec_id DESC) AS row_num "
            "FROM raw_accounts) sub WHERE row_num = 1"
        )
        q2 = (
            "SELECT account_key, tier FROM ("
            "SELECT *, ROW_NUMBER() OVER (PARTITION BY account_key ORDER BY tier DESC, rec_id DESC) AS row_num "
            "FROM raw_accounts) sub WHERE row_num = 1"
        )
        inferred_win, _ = standalone.infer_sql_schema(q1, q2)
        self.assertNotIn("row_num", inferred_win["raw_accounts"])
        self.assertEqual(_verdict(q1, q2, inferred_win), "different")

        q1_ctrl = (
            "SELECT account_key, tier FROM ("
            "SELECT *, ROW_NUMBER() OVER (PARTITION BY account_key ORDER BY updated_on DESC, rec_id DESC) AS row_num "
            "FROM raw_accounts) sub WHERE row_num <= 1"
        )
        self.assertEqual(_verdict(q1, q1_ctrl, inferred_win), "equivalent")

    # UNTUNED
    def test_dbt_impact_time_of_day_and_dedupe_order_with_controls(self):
        src_ts = {"raw_checkins": {}}
        stg0_ts = 'select checkin_id, gate_code, cast(checked_ts as date) as checkin_day from "main"."raw_checkins"'
        stg1_ts = (
            'select checkin_id, gate_code, case when extract(hour from checked_ts) >= 21 '
            'then cast(checked_ts as date) + 1 else cast(checked_ts as date) end as checkin_day from "main"."raw_checkins"'
        )
        stg_ctrl_ts = (
            'select checkin_id, gate_code, case when extract(hour from checked_ts) >= 0 '
            'then cast(checked_ts as date) else cast(checked_ts as date) end as checkin_day from "main"."raw_checkins"'
        )
        mart_ts = 'select gate_code, checkin_day, count(*) as n from "main"."stg_checkins" group by gate_code, checkin_day'

        res_ts = dbtimpact.dbt_impact(
            _manifest({"stg_checkins": {"sql": stg0_ts, "depends_on": ["raw_checkins"]}, "mart_gate_daily": {"sql": mart_ts, "depends_on": ["stg_checkins"]}}, src_ts),
            _manifest({"stg_checkins": {"sql": stg1_ts, "depends_on": ["raw_checkins"]}, "mart_gate_daily": {"sql": mart_ts, "depends_on": ["stg_checkins"]}}, src_ts),
        )
        self.assertEqual(res_ts["status"], "DIFFERS")
        self.assertEqual({r["model"]: r["status"] for r in res_ts["models"]}, {"stg_checkins": "DIFFERS", "mart_gate_daily": "DIFFERS"})

        res_ts_ctrl = dbtimpact.dbt_impact(
            _manifest({"stg_checkins": {"sql": stg0_ts, "depends_on": ["raw_checkins"]}, "mart_gate_daily": {"sql": mart_ts, "depends_on": ["stg_checkins"]}}, src_ts),
            _manifest({"stg_checkins": {"sql": stg_ctrl_ts, "depends_on": ["raw_checkins"]}, "mart_gate_daily": {"sql": mart_ts, "depends_on": ["stg_checkins"]}}, src_ts),
        )
        self.assertEqual(res_ts_ctrl["status"], "SAME")

        src_ord = {"raw_contracts": {}}
        stg0_ord = (
            'select contract_id, client_code, annual_val from ('
            'select *, row_number() over (partition by client_code order by signed_date desc, contract_id desc) as rn '
            'from "main"."raw_contracts") t where rn = 1'
        )
        stg1_ord = (
            'select contract_id, client_code, annual_val from ('
            'select *, row_number() over (partition by client_code order by annual_val desc, contract_id desc) as rn '
            'from "main"."raw_contracts") t where rn = 1'
        )
        stg_ctrl_ord = (
            'select contract_id, client_code, annual_val from ('
            'select *, row_number() over (partition by client_code order by signed_date desc, contract_id desc) as rn '
            'from "main"."raw_contracts") t where rn <= 1'
        )
        mart_ord = 'select client_code, sum(annual_val) as arr from "main"."stg_contracts" group by client_code'

        res_ord = dbtimpact.dbt_impact(
            _manifest({"stg_contracts": {"sql": stg0_ord, "depends_on": ["raw_contracts"]}, "mart_client_arr": {"sql": mart_ord, "depends_on": ["stg_contracts"]}}, src_ord),
            _manifest({"stg_contracts": {"sql": stg1_ord, "depends_on": ["raw_contracts"]}, "mart_client_arr": {"sql": mart_ord, "depends_on": ["stg_contracts"]}}, src_ord),
        )
        self.assertEqual(res_ord["status"], "DIFFERS")
        self.assertEqual({r["model"]: r["status"] for r in res_ord["models"]}, {"stg_contracts": "DIFFERS", "mart_client_arr": "DIFFERS"})

        res_ord_ctrl = dbtimpact.dbt_impact(
            _manifest({"stg_contracts": {"sql": stg0_ord, "depends_on": ["raw_contracts"]}, "mart_client_arr": {"sql": mart_ord, "depends_on": ["stg_contracts"]}}, src_ord),
            _manifest({"stg_contracts": {"sql": stg_ctrl_ord, "depends_on": ["raw_contracts"]}, "mart_client_arr": {"sql": mart_ord, "depends_on": ["stg_contracts"]}}, src_ord),
        )
        self.assertEqual(res_ord_ctrl["status"], "SAME")

    # UNTUNED
    def test_prefix_order_preserved_and_new_inputs_capped(self):
        schema = {"items": {"item_id": "integer", "price": "number"}}
        q_old = "SELECT item_id, price FROM items WHERE price > 10"
        q_new = "SELECT item_id, price FROM items WHERE price >= 10"
        hb = sqlequiv.harvest_bounds(q_old, q_new)
        base = sqlequiv.generate_inputs(schema, bounds=hb)
        plain = sqlequiv.generate_inputs(schema, bounds=list(hb))
        self.assertEqual([i.label for i in base], [i.label for i in plain])

        trig_q1 = "SELECT item_id, price FROM items WHERE price > 40 AND CAST(price AS INT) > 40"
        trig_q2 = "SELECT item_id, price FROM items WHERE price * price > 1600"
        hb2 = sqlequiv.harvest_bounds(trig_q1, trig_q2)
        extended = sqlequiv.generate_inputs(schema, bounds=hb2)
        plain2 = sqlequiv.generate_inputs(schema, bounds=list(hb2))
        self.assertEqual([i.label for i in extended][:len(plain2)], [i.label for i in plain2])
        plain = plain2
        self.assertLessEqual(len(extended) - len(plain), 40)


if __name__ == "__main__":
    unittest.main()
