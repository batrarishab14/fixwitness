"""Dev-set regression tests (13 Dec, tuned): misses found on the Gemini S/S2/T2 sets. Each mutation must be caught and
its twin control must stay equivalent."""
import tempfile
import textwrap
import unittest
from pathlib import Path

try:
    import duckdb  # noqa: F401
    import sqlglot  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

from fixwitness.equiv.repro import check_purity

if HAVE:
    from fixwitness import sqlequiv


def _v(old, new, schema):
    return sqlequiv.check_equivalence(old, new, schema)["verdict"]


@unittest.skipUnless(HAVE, "duckdb/sqlglot not installed")
class SqlThresholdMisses(unittest.TestCase):
    S = {"t": {"id": "integer", "a": "integer", "b": "integer", "x": "number", "g": "integer", "ts": "timestamp"},
         "u": {"id": "integer", "x": "number"}}

    def test_sign_threshold(self):  # N2-M17: x*x > 25 is also true below -5
        self.assertEqual(_v("SELECT id FROM u WHERE x > 5.0", "SELECT id FROM u WHERE x * x > 25.0", self.S), "different")

    def test_abs_threshold_control(self):
        self.assertEqual(_v("SELECT id FROM u WHERE x > 5.0 OR x < -5.0", "SELECT id FROM u WHERE ABS(x) > 5.0", self.S), "equivalent")

    def test_sum_threshold_in_one_group(self):  # N2-M14
        old = "SELECT g, SUM(a) FROM t GROUP BY g HAVING SUM(a) > 100"
        self.assertEqual(_v(old, old.replace("> 100", ">= 100"), self.S), "different")

    def test_round_in_having(self):  # N2-M15
        old = "SELECT g FROM t GROUP BY g HAVING ROUND(AVG(x), 1) >= 5.0"
        self.assertEqual(_v(old, old.replace("ROUND(AVG(x), 1)", "AVG(x)"), self.S), "different")

    def test_cast_date_vs_timestamp(self):  # N2-M18, with a join-free query on unrelated tables present
        self.assertEqual(_v("SELECT id FROM t WHERE CAST(ts AS DATE) > DATE '2026-05-01'",
                            "SELECT id FROM t WHERE ts > TIMESTAMP '2026-05-01 00:00:00'", self.S), "different")

    def test_product_threshold(self):  # N2-M24
        self.assertEqual(_v("SELECT id FROM t WHERE a * b >= 1000", "SELECT id FROM t WHERE a * b > 1000", self.S), "different")

    def test_product_threshold_control(self):
        q = "SELECT id FROM t WHERE a * b >= 1000"
        self.assertEqual(_v(q, "SELECT id FROM t WHERE b * a >= 1000", self.S), "equivalent")


class PurityParameterNamedLikeModule(unittest.TestCase):
    def test_parameter_named_requests_is_data(self):  # O2-M25
        self.assertIsNone(check_purity("def f(requests):\n    return requests.sort('a')\n", "f"))

    def test_real_module_still_impure(self):
        self.assertIsNotNone(check_purity("import requests\ndef f(x):\n    return requests.get(x)\n", "f"))
        self.assertIsNotNone(check_purity("def f(df):\n    import requests\n    return requests.get(1)\n", "f"))


class StringArgumentSeedsGenerator(unittest.TestCase):
    def test_padded_key_argument(self):  # O2-M15 / O2-M16
        try:
            import pandas  # noqa: F401
            from fixwitness.equiv.engine import verify_change
        except ImportError:
            self.skipTest("pandas missing")
        head = "import pandas as pd\nFIXWITNESS_ARGS = {'code': 'SEED-042'}\nSCHEMA = {'seed_code': 'str', 'v': 'int'}\n"
        before = head + "def f(df, code):\n    return df[df['seed_code'] == code].reset_index(drop=True)\n"
        after = head + "def f(df, code):\n    return df[df['seed_code'].str.strip() == code].reset_index(drop=True)\n"
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "b.py").write_text(before)
            (Path(d) / "a.py").write_text(after)
            r = verify_change(f"{d}/a.py:f", None, f"{d}/b.py:f", None, None, 3, False, None)
        self.assertEqual(r["verdict"], "FAIL")


if __name__ == "__main__":
    unittest.main()
