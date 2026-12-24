"""Lists built without ORDER BY, and columns the comparison leaves out, are not reported as real differences."""
import unittest

from fixwitness.compare import CompareOptions
from fixwitness.explain import explain_case
from fixwitness.listorder import sort_lists


class TestSortLists(unittest.TestCase):
    def test_orders_by_the_argument(self):
        self.assertEqual(sort_lists("select string_agg(distinct t.name, ', ') as tags from t"),
                         "select string_agg(distinct t.name, ', ' order by t.name) as tags from t")
        self.assertEqual(sort_lists("select array_agg(coalesce(a, ')')) from t"),
                         "select array_agg(coalesce(a, ')') order by coalesce(a, ')')) from t")

    def test_left_alone(self):
        for sql in ("select string_agg(a, ',' order by b) from t",
                    "select listagg(a, ',') within group (order by b) from t",
                    "select array_agg(a) over (partition by b) from t",
                    "select 'string_agg(a)' as s, price_list (a) from t",
                    "-- string_agg(a)\nselect 1"):
            self.assertEqual(sort_lists(sql), sql)


class Run:
    ok, error, timed_out, stderr = True, None, False, ""

    def __init__(self, text):
        self.output = text.encode()


class Case:
    category, column, value, content = "file-structure", None, "<tables as given>", b"a\n1\n"


class TestHeadlineSkipsIgnoredColumns(unittest.TestCase):
    def test_clock_column_is_not_quoted(self):
        opts = CompareOptions(ignore_columns={"age"})
        got = explain_case(Case(), Run("id,age,n\n1,10,5\n"), Run("id,age,n\n1,11,6\n"), "csv", "csv", False, 1e-9, opts)
        self.assertIn("`n`", got["sentence"])
        self.assertNotIn("age", got["sentence"])


if __name__ == "__main__":
    unittest.main()
