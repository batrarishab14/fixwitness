import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

try:
    import duckdb  # noqa: F401
    import sqlglot  # noqa: F401
    import yaml  # noqa: F401
    _HAVE_DEPS = True
except ImportError:
    _HAVE_DEPS = False


def _load_null_order_module():
    path = Path(__file__).with_name("test_null_order_runs.py")
    spec = importlib.util.spec_from_file_location("_test_null_order_runs_ref", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _null_order_schema(mod):
    schema = getattr(mod, "SCHEMA", None)
    if isinstance(schema, str):
        return schema
    for val in vars(mod).values():
        if isinstance(val, str) and "CREATE TABLE" in val.upper():
            return val
    return None


def _test_node(uid, name, kwargs):
    return {"unique_id": uid, "resource_type": "test", "name": uid.split(".")[-1],
            "attached_node": "model.t.stg_orders", "depends_on": {"nodes": ["model.t.stg_orders"]},
            "config": {}, "test_metadata": {"name": name, "kwargs": kwargs}}


def _sample_manifest():
    return {
        "nodes": {
            "seed.t.raw_payments": {
                "unique_id": "seed.t.raw_payments", "resource_type": "seed", "name": "raw_payments",
                "alias": "raw_payments", "original_file_path": "seeds/raw_payments.csv", "config": {}, "columns": {},
            },
            "model.t.stg_orders": {
                "unique_id": "model.t.stg_orders", "resource_type": "model", "name": "stg_orders",
                "alias": "stg_orders", "raw_code": "select 1", "config": {}, "columns": {},
            },
            "test.t.unique_stg_orders_order_id": _test_node("test.t.unique_stg_orders_order_id", "unique",
                                                            {"column_name": "order_id"}),
            # unique alone allows several NULL keys (as in dbt), so the key also carries not_null, as in jaffle-shop
            "test.t.not_null_stg_orders_order_id": _test_node("test.t.not_null_stg_orders_order_id", "not_null",
                                                              {"column_name": "order_id"}),
            "test.t.not_null_stg_orders_amount": _test_node("test.t.not_null_stg_orders_amount", "not_null",
                                                            {"column_name": "amount"}),
            "test.t.accepted_values_stg_orders_status": _test_node(
                "test.t.accepted_values_stg_orders_status", "accepted_values",
                {"column_name": "status", "values": ["placed", "shipped"]}),
        },
        "sources": {},
    }


@unittest.skipUnless(_HAVE_DEPS, "duckdb, sqlglot, and pyyaml are required")
class ProjectRulesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "dbt_project.yml").write_text("name: t\n", encoding="utf-8")
        seeds = root / "seeds"
        seeds.mkdir()
        (seeds / "raw_payments.csv").write_text("id,amount\n1,1234\n2,500\n3,0\n", encoding="utf-8")
        self.proj_dir = str(root)
        self.manifest = _sample_manifest()
        self.proj_kwargs = {"project_old": self.proj_dir, "project_new": self.proj_dir,
                            "manifest_old": self.manifest, "manifest_new": self.manifest}

    def _pair(self, old, new):
        from fixwitness import standalone
        plain = standalone.verify_sql(old, new, None, None, max_cases=200, seed=1337)
        proj = standalone.verify_sql(old, new, None, None, max_cases=200, seed=1337, **self.proj_kwargs)
        return plain, proj

    def test_a_unique(self):
        plain, proj = self._pair("select order_id, customer_id from stg_orders",
                                 "select distinct order_id, customer_id from stg_orders")
        self.assertEqual(plain["status"], "FAIL_DIVERGENCE")
        self.assertNotEqual(proj["status"], "FAIL_DIVERGENCE")
        self.assertTrue(any("dbt tests" in n for n in proj.get("notes", [])))

    def test_b_not_null(self):
        plain, proj = self._pair("select order_id, coalesce(amount, 0) as amount from stg_orders",
                                 "select order_id, amount from stg_orders")
        self.assertEqual(plain["status"], "FAIL_DIVERGENCE")
        self.assertNotEqual(proj["status"], "FAIL_DIVERGENCE")

    def test_c_accepted_values(self):
        plain, proj = self._pair("select order_id, case when status = 'returned' then 1 else 0 end as r from stg_orders",
                                 "select order_id, 0 as r from stg_orders")
        self.assertEqual(plain["status"], "FAIL_DIVERGENCE")
        self.assertNotEqual(proj["status"], "FAIL_DIVERGENCE")

    def test_d_no_lost_catch(self):
        _, proj = self._pair("select order_id, amount from stg_orders",
                             "select order_id, amount * 2 as amount from stg_orders")
        self.assertEqual(proj["status"], "FAIL_DIVERGENCE")

    def test_e_integer_seed(self):
        plain, proj = self._pair("select id, round(amount, 2) as a from raw_payments",
                                 "select id, amount as a from raw_payments")
        self.assertEqual(plain["status"], "FAIL_DIVERGENCE")
        self.assertEqual(proj["status"], "PASS")
        self.assertTrue(any("whole numbers" in n for n in proj.get("notes", [])))

    def test_f_breaks_and_repair(self):
        from fixwitness import constraints
        cons = {"t": {"not_null": [], "unique": [], "accepted": {"s": ["a", "b"]}}}
        bad = {"t": [{"s": "x"}]}
        self.assertTrue(constraints.breaks(bad, cons))
        fixed = constraints.repair(bad, {"t": {"s": "text"}}, cons)
        self.assertEqual(fixed["t"][0]["s"], "a")
        self.assertEqual(constraints.breaks({"t": [{"s": None}]}, cons), [])
        d_int = {"t": [{"n": 9}]}
        constraints._repair_extended(d_int, {"t": {"accepted": {"n": ["1", "2"]}}})
        self.assertEqual(d_int["t"][0]["n"], 1)
        d_bad = {"t": [{"n": 9}]}
        constraints._repair_extended(d_bad, {"t": {"accepted": {"n": ["abc", "def"]}}})
        self.assertEqual(d_bad["t"][0]["n"], 9)

    def test_g_window(self):
        from fixwitness import standalone
        schema = "CREATE TABLE t (g INTEGER, v INTEGER, w INTEGER, o TIMESTAMP);"
        old = "select g, v, row_number() over (partition by g order by o) as n from t"
        new = "select g, coalesce(v, 0) as v, row_number() over (partition by g order by o) as n from t"
        r_on = standalone.verify_sql(old, new, schema, None, max_cases=200, seed=1337, window_runs=True)
        r_def = standalone.verify_sql(old, new, schema, None, max_cases=200, seed=1337)
        self.assertEqual(r_on["status"], "FAIL_DIVERGENCE")
        self.assertEqual(r_def["status"], "UNSURE")
        nor = _load_null_order_module()
        r_eq = standalone.verify_sql(nor.OLD_EQ, nor.NEW_EQ, _null_order_schema(nor), None, max_cases=200, seed=1337,
                                     window_runs=True)
        self.assertEqual(r_eq["status"], "PASS")

    def test_h_qualify(self):
        from fixwitness import standalone
        schema = "CREATE TABLE t (g INTEGER, v INTEGER, w INTEGER, o TIMESTAMP);"
        old = "select g, v from t qualify row_number() over (partition by g order by v desc nulls last, w nulls last) = 1"
        new = ("select g, v from (select g, v, row_number() over "
               "(partition by g order by v desc nulls last, w nulls last) as rn from t) where rn = 1")
        r_on = standalone.verify_sql(old, new, schema, None, max_cases=200, seed=1337, window_runs=True)
        r_def = standalone.verify_sql(old, new, schema, None, max_cases=200, seed=1337)
        self.assertEqual(r_on["status"], "PASS")
        self.assertEqual(r_def["status"], "UNSURE")

    def test_i_ties_and_strict(self):
        from fixwitness import standalone, whrules
        fake_tie = lambda o, n: {"verdict": "different"} if whrules.rows_reversed() else {"verdict": "equivalent"}
        self.assertEqual(standalone._two_orders(fake_tie)("a", "b")["verdict"], "unverified")
        variants = [("nulls_are_small", "s1", "s1"), ("nulls_are_last", "s2", "s2")]

        def fake_strict(o, n):
            if o == "s1":
                return {"verdict": "different", "counterexample": {"t": []}}
            return {"verdict": "equivalent"}
        rec, _, _ = standalone._run_null_orders(variants, fake_strict, strict=True)
        self.assertEqual(rec["verdict"], "unverified")
        self.assertNotIn("counterexample", rec)

    def test_j_duckdb_division(self):
        from fixwitness import standalone
        schema = "CREATE TABLE t (a INTEGER, b INTEGER);"
        old = "select a / b as r from t"
        new = "select a / b as r from t where 1 = 1"
        r_duck = standalone.verify_sql(old, new, schema, "duckdb", max_cases=200, seed=1337)
        r_none = standalone.verify_sql(old, new, schema, None, max_cases=200, seed=1337)
        self.assertNotIn("integer division", r_duck.get("detail", ""))
        self.assertEqual(r_none["status"], "UNSURE")

    def test_k_flag_off(self):
        from fixwitness import standalone
        nor = _load_null_order_module()
        sch = _null_order_schema(nor)
        r_off = standalone.verify_sql(nor.OLD, nor.NEW, sch, None, max_cases=200, seed=1337, window_runs=False)
        r_def = standalone.verify_sql(nor.OLD, nor.NEW, sch, None, max_cases=200, seed=1337)
        self.assertEqual(r_off, r_def)


if __name__ == "__main__":
    unittest.main()
