"""Tests for dbt_impact: downstream impact from compiled manifests with generated inputs."""

import pytest

pytest.importorskip("sqlglot")

import json
import shutil
import tempfile
import unittest
from pathlib import Path

try:
    import duckdb  # noqa: F401
    import sqlglot  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

from fixwitness import dbtimpact


def _manifest(models, sources=None, seeds=None, adapter="duckdb"):
    nodes = {}
    for name, spec in (seeds or {}).items():
        nodes[f"seed.proj.{name}"] = {"resource_type": "seed", "name": name,
                                      "relation_name": spec.get("relation_name", f'"main"."{name}"'),
                                      "original_file_path": f"seeds/{name}.csv", "columns": spec.get("columns", {})}
    for name, spec in models.items():
        deps = []
        for d in spec.get("depends_on", []):
            deps.append(f"model.proj.{d}" if d in models else f"source.proj.src.{d}")
        node = {"resource_type": "model", "name": name, "language": spec.get("language", "sql"),
                "relation_name": f'"main"."{name}"', "original_file_path": f"models/{name}.sql",
                "config": {"materialized": "view"}, "depends_on": {"nodes": deps}}
        if "sql" in spec:
            node["compiled_code"] = spec["sql"]
        nodes[f"model.proj.{name}"] = node
    src = {}
    for name, spec in (sources or {}).items():
        src[f"source.proj.src.{name}"] = {"source_name": "src", "name": name, "identifier": name,
                                          "relation_name": spec.get("relation_name", f'"main"."{name}"'),
                                          "columns": spec.get("columns", {})}
    return {"metadata": {"adapter_type": adapter, "project_name": "proj"}, "nodes": nodes, "sources": src}


def M(sql, deps):
    return {"sql": sql, "depends_on": deps}


EV = {"events": {}}
STG0 = 'select distinct user_id, amount from "main"."events"'
STG1 = 'select user_id, amount from "main"."events"'
MART = 'select count(*) as n, sum(amount) as total from "main"."stg_events"'


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class TestDbtImpact(unittest.TestCase):
    def by_model(self, res):
        return {r["model"]: r for r in res["models"]}

    def test_break_one_hop_no_schema(self):
        m0 = _manifest({"stg_events": M(STG0, ["events"]), "fct": M(MART, ["stg_events"])}, EV)
        m1 = _manifest({"stg_events": M(STG1, ["events"]), "fct": M(MART, ["stg_events"])}, EV)
        res = dbtimpact.dbt_impact(m0, m1)
        self.assertEqual(res["status"], "DIFFERS")
        b = self.by_model(res)
        self.assertEqual((b["stg_events"]["status"], b["stg_events"]["role"]), ("DIFFERS", "edited"))
        self.assertEqual((b["fct"]["status"], b["fct"]["role"]), ("DIFFERS", "downstream"))
        self.assertEqual(b["fct"]["inputs_source"], "inferred")
        self.assertIn("INFERRED", b["fct"]["reason"])

    def test_counterexample_replays(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        m0 = _manifest({"stg_events": M(STG0, ["events"])}, EV)
        m1 = _manifest({"stg_events": M(STG1, ["events"])}, EV)
        res = dbtimpact.dbt_impact(m0, m1, out_dir=str(d))
        rp = res["models"][0]["record_path"]
        from fixwitness import sqlequiv
        ok, _ = sqlequiv.replay_proof(json.loads(Path(rp).read_text()))
        self.assertTrue(ok)

    def test_safe_reformat_control(self):
        a = 'select user_id, amount from "main"."events" where amount > 0'
        b = 'SELECT\n  user_id,\n  amount\nFROM "main"."events"\nWHERE amount > 0'
        r = 'select user_id, sum(amount) as s from "main"."stg_events" group by user_id'
        res = dbtimpact.dbt_impact(_manifest({"stg_events": M(a, ["events"]), "fct": M(r, ["stg_events"])}, EV),
                                   _manifest({"stg_events": M(b, ["events"]), "fct": M(r, ["stg_events"])}, EV))
        self.assertEqual(res["status"], "SAME")
        for row in res["models"]:
            self.assertEqual(row["status"], "SAME")
            self.assertNotIn("reason_code", row)

    def test_added_unused_column_mart_same(self):
        r = 'select user_id, sum(amount) as s from "main"."stg_events" group by user_id'
        res = dbtimpact.dbt_impact(
            _manifest({"stg_events": M(STG1, ["events"]), "fct": M(r, ["stg_events"])}, EV),
            _manifest({"stg_events": M('select user_id, amount, amount * 2 as d from "main"."events"', ["events"]),
                       "fct": M(r, ["stg_events"])}, EV))
        b = self.by_model(res)
        self.assertEqual(b["stg_events"]["status"], "DIFFERS")
        self.assertEqual(b["fct"]["status"], "SAME")

    def test_select_star_undeclared_needs_schema(self):
        res = dbtimpact.dbt_impact(
            _manifest({"stg": M('select distinct * from "main"."events"', ["events"])}, EV),
            _manifest({"stg": M('select * from "main"."events"', ["events"])}, EV))
        self.assertEqual(res["status"], "UNVERIFIED")
        self.assertEqual(res["models"][0]["reason_code"], "NEEDS_SCHEMA")

    def test_select_star_declared_in_manifest_runs(self):
        src = {"events": {"columns": {"user_id": {"name": "user_id", "data_type": "integer"},
                                      "amount": {"name": "amount", "data_type": "double"}}}}
        res = dbtimpact.dbt_impact(
            _manifest({"stg": M('select * from "main"."events" where amount > 0', ["events"])}, src),
            _manifest({"stg": M('select * from "main"."events"', ["events"])}, src))
        self.assertEqual(res["status"], "DIFFERS")
        self.assertEqual(res["models"][0]["inputs_source"], "declared")

    def test_column_read_by_one_version_only(self):
        res = dbtimpact.dbt_impact(
            _manifest({"stg": M(STG1, ["events"])}, EV),
            _manifest({"stg": M(STG1 + " where status = 'ok'", ["events"])}, EV))
        self.assertEqual(res["status"], "DIFFERS")

    def test_two_hop_chain(self):
        def mk(stg):
            return _manifest({"stg": M(stg, ["events"]),
                              "int_paid": M('select user_id from "main"."stg" where status = \'PAID\'', ["stg"]),
                              "mart": M('select count(*) as c from "main"."int_paid"', ["int_paid"])}, EV)
        res = dbtimpact.dbt_impact(mk('select user_id, status from "main"."events"'),
                                   mk('select user_id, lower(status) as status from "main"."events"'))
        b = self.by_model(res)
        self.assertEqual({k: (v["role"], v["status"]) for k, v in b.items()},
                         {"stg": ("edited", "DIFFERS"), "int_paid": ("downstream", "DIFFERS"),
                          "mart": ("downstream", "DIFFERS")})

    def test_non_duckdb_dialect_not_same(self):
        def mk(sql):
            return _manifest({"stg": M(sql, ["events"])}, {"events": {"relation_name": '"db"."sch"."events"'}},
                             adapter="snowflake")
        res = dbtimpact.dbt_impact(mk('select user_id, amount from "db"."sch"."events" qualify row_number() over (partition by user_id order by amount) = 1'),
                                   mk('select user_id, amount from "db"."sch"."events"'))
        self.assertNotEqual(res["models"][0]["status"], "SAME")
        self.assertEqual(res["models"][0]["reason_code"], "DIALECT")

    def test_unknown_dialect_never_same(self):
        res = dbtimpact.dbt_impact(_manifest({"stg": M(STG0, ["events"])}, EV, adapter="clickhouse"),
                                   _manifest({"stg": M(STG1, ["events"])}, EV, adapter="clickhouse"))
        self.assertNotEqual(res["status"], "SAME")

    def test_python_model_in_not_checked(self):
        py = {"language": "python", "sql": "def model(dbt, session): pass", "depends_on": ["stg"]}
        res = dbtimpact.dbt_impact(_manifest({"stg": M(STG0, ["events"]), "py_score": py}, EV),
                                   _manifest({"stg": M(STG1, ["events"]), "py_score": py}, EV))
        self.assertTrue(any("py_score" in n for n in res["not_checked"]))

    def test_determinism(self):
        m0 = _manifest({"stg": M(STG0, ["events"])}, EV)
        m1 = _manifest({"stg": M(STG1, ["events"])}, EV)
        self.assertEqual(dbtimpact.dbt_impact(m0, m1, seed=42), dbtimpact.dbt_impact(m0, m1, seed=42))

    def test_bad_manifest_does_not_raise(self):
        m = _manifest({"stg": {"depends_on": []}})
        res = dbtimpact.dbt_impact(m, m)
        self.assertEqual(res["status"], "UNVERIFIED")
        self.assertIn("compiled SQL", res["reason"])
        self.assertEqual(dbtimpact.dbt_impact("/nonexistent.json", "/nonexistent.json")["status"], "UNVERIFIED")

    def test_user_schema_beats_manifest(self):
        src = {"events": {"columns": {"amount": {"name": "amount", "data_type": "text"}}}}
        res = dbtimpact.dbt_impact(
            _manifest({"stg": M('select amount from "main"."events" where amount > 0', ["events"])}, src),
            _manifest({"stg": M('select amount from "main"."events"', ["events"])}, src),
            schema_text="CREATE TABLE events (amount DOUBLE);")
        self.assertEqual(res["models"][0]["status"], "DIFFERS")

    def test_cli_exit_codes(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        p0, p1 = d / "old.json", d / "new.json"
        p0.write_text(json.dumps(_manifest({"stg": M(STG0, ["events"])}, EV)))
        p1.write_text(json.dumps(_manifest({"stg": M(STG1, ["events"])}, EV)))
        self.assertEqual(dbtimpact.main(["--base-manifest", str(p0), "--manifest", str(p1)]), 1)
        self.assertEqual(dbtimpact.main(["--base-manifest", str(p0), "--manifest", str(p0)]), 0)


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class TestCastToText(unittest.TestCase):
    OLD = 'select id, merged_ids from "main"."contacts"'
    NEW = 'select id, cast(merged_ids as varchar) as merged_ids from "main"."contacts"'

    def check(self, columns=None):
        sources = {"contacts": {"columns": columns or {}}}
        m0 = _manifest({"stg": M(self.OLD, ["contacts"])}, sources)
        m1 = _manifest({"stg": M(self.NEW, ["contacts"])}, sources)
        return dbtimpact.dbt_impact(m0, m1)["models"][0]

    def test_unstated_type_is_not_same(self):
        row = self.check()
        self.assertEqual(row["status"], "UNVERIFIED", row)
        self.assertEqual(row["reason_code"], "UNSTATED_TYPE", row)
        self.assertIn("contacts.merged_ids", row["reason"])

    def test_stated_text_type_stays_same(self):
        row = self.check({"id": {"name": "id", "data_type": "integer"},
                          "merged_ids": {"name": "merged_ids", "data_type": "varchar"}})
        self.assertEqual(row["status"], "SAME", row)

    def test_column_used_as_text_stays_same(self):
        sources = {"contacts": {"columns": {}}}
        old = 'select id, name from "main"."contacts" where name like \'a%\''
        new = 'select id, cast(name as varchar) as name from "main"."contacts" where name like \'a%\''
        res = dbtimpact.dbt_impact(_manifest({"stg": M(old, ["contacts"])}, sources),
                                   _manifest({"stg": M(new, ["contacts"])}, sources))
        self.assertEqual(res["models"][0]["status"], "SAME", res)
