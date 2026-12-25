"""No `equivalent` from inputs on which both queries fail because of their own text.

DuckDB raises a conversion error on a constant (`CAST('day' AS DATE)`) only when a row reaches it, so a query that can
never produce a row still "runs" on an empty table. Both sides failing was "no difference" as long as one input ran."""
import unittest

try:
    import duckdb  # noqa: F401
    import sqlglot  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

from fixwitness import sqlequiv

SCHEMA = {"jobs": {"id": "integer", "started": "timestamp", "ended": "timestamp", "day": "date", "code": "text", "n": "integer"}}


def _check(old, new, dialect=None, **kw):
    return sqlequiv.check_equivalence(old, new, SCHEMA, dialect, dialect, 80, **kw)


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class NeverRunsGate(unittest.TestCase):
    def assertHollow(self, rec):
        self.assertEqual(rec["verdict"], "unverified", rec["detail"])
        self.assertIn("comes from its own text", rec["detail"])
        self.assertGreater(rec["inputs_both_failed"], 0)
        self.assertLess(rec["inputs_both_failed"], rec["inputs_run"])   # some inputs did run: the old rule missed it

    def test_misread_date_function(self):
        self.assertHollow(_check("select id, date_diff('day', started, ended) as v from jobs",
                                 "select id, date_diff('day', ended, started) as v from jobs", "snowflake"))

    def test_constant_that_cannot_be_converted(self):
        self.assertHollow(_check("select id, cast('soon' as date) as v, n from jobs",
                                 "select id, cast('soon' as date) as v, n + 1 as n from jobs"))
        self.assertHollow(_check("select id from jobs where day > 'soon'", "select id from jobs where day < 'soon'"))

    def test_only_in_one_branch(self):
        # most inputs run, but every row that reaches the changed branch fails on both sides
        self.assertHollow(_check("select id, case when n > 3 then cast('soon' as date) end as v from jobs",
                                 "select id, case when n > 3 then cast('soon' as date) + 1 end as v from jobs"))

    def test_failure_on_a_value_of_the_rows_is_still_no_difference(self):
        for old, new in (
                ("select id, cast(code as int) as v from jobs", "select id, cast(code as int) + 0 as v from jobs"),
                ("select id, cast(trim(code) as int) as v from jobs where code <> 'n/a'",
                 "select id, cast(trim(code) as int) + 0 as v from jobs where code <> 'n/a'"),
                ("select id, cast(coalesce(code, 'n/a') as int) as v from jobs",
                 "select id, cast(coalesce(code, 'n/a') as int) + 0 as v from jobs"),
                ("select id, cast(coalesce(code, 'n/a') as int) as v from jobs where code = 'n/a' or n > 1",
                 "select id, cast(coalesce(code, 'n/a') as int) + 0 as v from jobs where code = 'n/a' or n > 1")):
            rec = _check(old, new)
            self.assertGreater(rec["inputs_both_failed"], 0, old)
            self.assertEqual(rec["verdict"], "equivalent", rec["detail"])
            self.assertNotIn("never_runs", rec)

    def test_a_difference_is_still_a_difference(self):
        rec = _check("select id, cast('soon' as date) as v from jobs", "select id, null as v from jobs")
        self.assertNotEqual(rec["verdict"], "equivalent")

    def test_error_kinds(self):
        def judge(error, sql="select 1 as x from jobs", rows=()):
            return sqlequiv._fails_whatever_the_data(error, sql, None, SCHEMA, {"jobs": list(rows)})
        self.assertTrue(judge("BinderException: Binder Error: No function matches"))
        self.assertTrue(judge("CatalogException: Catalog Error: Scalar Function with name x does not exist!"))
        self.assertFalse(judge("OutOfRangeException: Out of Range Error: Overflow in addition of INT32 (1 + 2)!"))
        part = "ConversionException: Conversion Error: extract specifier \"dya\" not recognized"
        self.assertTrue(judge(part, "select date_part('dya', started) from jobs"))
        self.assertIsNone(judge(part, "select date_part(code, started) from jobs", [{"code": "dya"}]))


if __name__ == "__main__":
    unittest.main()
