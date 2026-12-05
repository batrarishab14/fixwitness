"""fixwitness equiv: SQL old vs new on inputs generated from a schema alone."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fixwitness import sqlequiv as q  # noqa: E402

try:
    import sqlglot  # noqa: F401
    import duckdb  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

SCHEMA = """CREATE TABLE orders (id INT, customer_id INT, status VARCHAR, amount DECIMAL(10,2));
CREATE TABLE customers (id INT, name VARCHAR);"""
OLD = ("SELECT c.name, COUNT(*) AS n, SUM(o.amount) AS total FROM orders o LEFT JOIN customers c "
       "ON o.customer_id = c.id WHERE o.status <> 'x' GROUP BY c.name")


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class EquivTests(unittest.TestCase):
    def setUp(self):
        self.schema = q.parse_schema(SCHEMA)

    def test_schema_ddl_and_json(self):
        self.assertEqual(self.schema["orders"], {"id": "integer", "customer_id": "integer", "status": "text", "amount": "number"})
        js = q.parse_schema('{"t": {"a": "bigint", "b": "timestamp_ntz", "c": "boolean"}}')
        self.assertEqual(js["t"], {"a": "integer", "b": "timestamp", "c": "boolean"})
        with self.assertRaises(q.EquivError):
            q.parse_schema("SELECT 1")

    def test_equivalent_rewrite_passes(self):
        new = ("SELECT c.name, COUNT(*) AS n, SUM(o.amount) AS total FROM customers c RIGHT JOIN orders o "
               "ON c.id = o.customer_id WHERE NOT (o.status = 'x') GROUP BY 1")
        r = q.check_equivalence(OLD, new, self.schema, max_inputs=60)
        self.assertEqual(r["verdict"], "equivalent", r)

    def test_null_handling_bug_is_found_and_shrunk(self):
        new = OLD.replace("<> 'x'", "<> 'x' OR o.status IS NULL")
        r = q.check_equivalence(OLD, new, self.schema, max_inputs=60)
        self.assertEqual(r["verdict"], "different")
        rows = sum(len(t.strip().splitlines()) - 1 for t in r["counterexample"]["tables"].values())
        self.assertLessEqual(rows, 2)

    def test_cross_dialect(self):
        a = "SELECT customer_id, IFF(amount > 0, 'pos', 'neg') AS s, ZEROIFNULL(amount) AS a FROM orders"
        b = "SELECT customer_id, IF(amount > 0, 'pos', 'neg') AS s, IFNULL(amount, 0) AS a FROM orders"
        self.assertEqual(q.check_equivalence(a, b, self.schema, "snowflake", "bigquery", 60)["verdict"], "equivalent")
        bad = b.replace("IFNULL(amount, 0)", "amount")
        self.assertEqual(q.check_equivalence(a, bad, self.schema, "snowflake", "bigquery", 60)["verdict"], "different")

    def test_broken_query_is_error_not_pass(self):
        r = q.check_equivalence(OLD, "SELEC nonsense", self.schema, max_inputs=10)
        self.assertEqual(r["verdict"], "error")
        r = q.check_equivalence("SELECT x FROM missing_table", "SELECT x FROM missing_table", self.schema, max_inputs=10)
        self.assertEqual(r["verdict"], "error")

    def test_replay_roundtrip_and_tamper(self):
        for new in (OLD, OLD.replace("<>", "=")):
            rec = json.loads(json.dumps(q.check_equivalence(OLD, new, self.schema, max_inputs=40)))
            self.assertTrue(q.replay_proof(rec)[0])
            rec["new"]["sql"] += " "
            self.assertFalse(q.replay_proof(rec)[0])

    def test_deterministic(self):
        a = q.check_equivalence(OLD, OLD, self.schema, max_inputs=40)
        b = q.check_equivalence(OLD, OLD, self.schema, max_inputs=40)
        self.assertEqual(a["inputs_digest"], b["inputs_digest"])



@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class AdapterTests(unittest.TestCase):
    def test_adapter_protocol_and_single_table(self):
        import tempfile
        from fixwitness.equiv import Adapter, compare_tables
        from fixwitness.equiv.sql_adapter import SqlAdapter
        a = SqlAdapter({"t": {"k": "int", "v": "float"}})
        self.assertIsInstance(a, Adapter)
        with tempfile.TemporaryDirectory() as d:
            old, new = Path(d, "o.sql"), Path(d, "n.sql")
            old.write_text("SELECT k, SUM(v) AS s FROM t GROUP BY k")
            new.write_text("SELECT k, SUM(v) AS s FROM t WHERE v IS NOT NULL GROUP BY k")
            self.assertTrue(a.detect(str(old)))
            ins = a.make_inputs({"k": "int", "v": "float"}, None, 20)
            ob, nb = a.load(str(old), "before"), a.load(str(new), "after")
            diffs = [compare_tables(a.run(ob, [t]), a.run(nb, [t])) for t in ins]
            self.assertTrue(any(diffs))  # a group whose v is all NULL disappears in the new query


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class RegistrationTests(unittest.TestCase):
    def test_infer_schema_single_table(self):
        import tempfile
        from fixwitness.equiv.sql_adapter import SqlAdapter
        with tempfile.TemporaryDirectory() as d:
            f = Path(d, "q.sql")
            f.write_text("SELECT region, SUM(amount) AS total FROM orders WHERE amount > 0 AND day >= '2024-01-01' GROUP BY region")
            a = SqlAdapter()
            self.assertEqual(a.infer_schema(a.load(str(f), "after")), {"region": "str", "amount": "float", "day": "date"})
            f.write_text("SELECT * FROM a JOIN b ON a.k = b.k")
            self.assertEqual(a.infer_schema(a.load(str(f), "after")), {})

    def test_registered_for_engine(self):
        import importlib
        from fixwitness.equiv import adapters_for
        importlib.import_module("fixwitness.equiv.adapters")
        self.assertIn("sql", [a.name for a in adapters_for("models/x.sql")])
