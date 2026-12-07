import unittest

from fixwitness import semantics, sqlequiv

try:
    import duckdb  # noqa: F401
    import sqlglot  # noqa: F401
except ImportError:
    raise unittest.SkipTest("needs sqlglot and duckdb")

ORD = {"orders": {"id": "integer", "cust": "text", "amount": "number"}}


def verdict(old, new, od, nd):
    return sqlequiv.check_equivalence(old, new, ORD, od, nd, max_inputs=60)


class IntegerDivisionTests(unittest.TestCase):
    def test_postgres_integer_division_differs_from_bigquery_float_division(self):
        r = verdict("select id / 2 as h from orders", "select id / 2 as h from orders", "postgres", "bigquery")
        self.assertEqual(r["verdict"], "different")
        self.assertTrue(any("integer division" in n for n in r["notes"]))

    def test_correct_port_is_equivalent(self):
        r = verdict("select id / 2 as h from orders", "select div(id, 2) as h from orders", "postgres", "bigquery")
        self.assertEqual(r["verdict"], "equivalent")

    def test_float_operand_is_not_rewritten(self):
        r = verdict("select amount / 2 as h from orders", "select amount / 2 as h from orders", "postgres", "bigquery")
        self.assertEqual(r["verdict"], "equivalent")
        self.assertEqual([n for n in r["notes"] if not n.startswith("dialect transfer:")], [])


class CollationTests(unittest.TestCase):
    def test_mysql_vs_bigquery_case_sensitivity_differs(self):
        r = verdict("select id from orders where cust = 'a'", "select id from orders where cust = 'a'", "mysql", "bigquery")
        self.assertEqual(r["verdict"], "different")
        self.assertIn("not", r["notes"][0])  # says what is not modelled

    def test_same_dialect_rewrite_is_equivalent(self):
        r = verdict("select id from orders where cust = 'a'", "select id from orders where lower(cust) = 'a'", "mysql", "mysql")
        self.assertEqual(r["verdict"], "equivalent")

    def test_switch_off_restores_translation_only(self):
        semantics.ENABLED = False
        try:
            r = verdict("select id from orders where cust = 'a'", "select id from orders where cust = 'a'", "mysql", "bigquery")
        finally:
            semantics.ENABLED = True
        self.assertEqual(r["verdict"], "equivalent")


if __name__ == "__main__":
    unittest.main()
