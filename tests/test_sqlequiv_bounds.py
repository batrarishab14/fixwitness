import unittest

try:
    import duckdb  # noqa: F401
    import sqlglot  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

if HAVE:
    from fixwitness import sqlequiv


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class BoundsTests(unittest.TestCase):
    def test_harvest(self):
        b = sqlequiv.harvest_bounds("select * from t where amount > 137 and qty between 7 and 9 and k in (3, 4) and 50 <= z")
        for col, v in [("amount", 136), ("amount", 137), ("amount", 138), ("qty", 6), ("qty", 10), ("k", 5), ("z", 49), ("z", 51)]:
            self.assertIn((col, v), b)
        self.assertIn(("amount", 0), b)

    def test_harvest_ignores_strings_and_bad_sql(self):
        self.assertEqual(sqlequiv.harvest_bounds("select * from t where s = 'x'", "not sql ((("), [])

    def test_off_by_one_threshold_is_found(self):
        schema = {"t": {"id": "integer", "amount": "integer"}}
        r = sqlequiv.check_equivalence("select id from t where amount > 137", "select id from t where amount >= 137", schema)
        self.assertEqual(r["verdict"], "different")

    def test_neighbour_input_generated(self):
        schema = {"t": {"id": "integer", "amount": "integer"}}
        ins = sqlequiv.generate_inputs(schema, bounds=sqlequiv.harvest_bounds("select 1 from t where amount > 137"))
        self.assertTrue(any(i.tables["t"] and i.tables["t"][0]["amount"] == 138 for i in ins))

    def test_earlier_inputs_unchanged(self):
        schema = {"t": {"id": "integer", "amount": "integer"}}
        a = [i.label for i in sqlequiv.generate_inputs(schema)]
        b = [i.label for i in sqlequiv.generate_inputs(schema, bounds=[("amount", 137)])]
        self.assertEqual([x for x in b if x in set(a)], a)   # same inputs, same order; new ones only added
        self.assertGreater(len(b), len(a))


if __name__ == "__main__":
    unittest.main()
