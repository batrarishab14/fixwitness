"""unique / not_null tests declared on a dbt source are rules on the inputs, like tests on a seed."""

import pytest

pytest.importorskip("sqlglot")

import unittest

try:
    import duckdb  # noqa: F401
    import sqlglot  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

from fixwitness import dbtimpact
from test_dbtimpact import EV, M, STG0, STG1, _manifest


def _with_tests(manifest, *tests):
    for test, column in tests:
        manifest["nodes"][f"test.proj.source_{test}_events_{column}"] = {
            "resource_type": "test", "name": f"source_{test}_src_events_{column}", "column_name": column,
            "attached_node": None, "config": {}, "depends_on": {"nodes": ["source.proj.src.events"]},
            "test_metadata": {"name": test, "kwargs": {"column_name": column}},
        }
    return manifest


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class TestSourceKeyTests(unittest.TestCase):
    def run_pair(self, *tests):
        old = _with_tests(_manifest({"stg_events": M(STG0, ["events"])}, EV), *tests)
        new = _with_tests(_manifest({"stg_events": M(STG1, ["events"])}, EV), *tests)
        return dbtimpact.dbt_impact(old, new)["models"][0]

    def test_without_a_test_a_dropped_distinct_differs(self):
        self.assertEqual(self.run_pair()["status"], "DIFFERS")

    def test_a_unique_source_column_makes_the_distinct_redundant(self):
        row = self.run_pair(("unique", "user_id"), ("not_null", "user_id"))
        self.assertEqual(row["status"], "SAME", row)


if __name__ == "__main__":
    unittest.main()
