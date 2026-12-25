import os
import tempfile
import unittest
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

from fixwitness.equiv import Table
from fixwitness.equiv import versiondiff as vd

try:
    import pandas  # noqa: F401
except ImportError:
    pandas = None

CASES = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "version_diff" / "cases"


class CodecTests(unittest.TestCase):
    def test_round_trip(self):
        t = Table(["a", "b", "c", "d", "e", "f"], [
            (1, 1.5, "x", None, float("nan"), float("-inf")),
            (date(2024, 2, 29), datetime(2024, 3, 31, 1, 30, tzinfo=timezone.utc), Decimal("-0.01"), b"\x00\xff", True, 2**63 - 1),
        ])
        back = vd.table_from_json(vd.table_to_json(t))
        self.assertEqual(repr(back.rows), repr(t.rows))

    def test_spec_parsing(self):
        self.assertEqual(vd.parse_env_spec("python=3.11 pandas==1.5.3 numpy<2"), ("3.11", ["pandas==1.5.3", "numpy<2"]))
        self.assertEqual(vd.parse_env_spec("pandas"), (None, ["pandas"]))


@unittest.skipUnless(pandas, "pandas needed")
class SameInterpreterTests(unittest.TestCase):
    def test_identical_environments_pass(self):
        r = vd.check_versions(str(CASES / "c01_groupby_sum.py") + ":f", None, "current", "current")
        self.assertIsNone(r["counterexample"])
        self.assertEqual(r["versions"]["before"], r["versions"]["after"])

    def test_missing_schema_is_an_error(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "m.py"
            f.write_text("import pandas as pd\n\n\ndef f(df):\n    return df\n")
            with self.assertRaises(vd.VersionDiffError):
                vd.check_versions(str(f) + ":f", None, "current", "current")


@unittest.skipUnless(pandas and os.environ.get("FIXWITNESS_NETWORK_TESTS"), "set FIXWITNESS_NETWORK_TESTS=1 (builds virtualenvs from a package index)")
class RealUpgradeTests(unittest.TestCase):
    def test_pandas_33200_is_caught_across_1_0_3_and_1_5_3(self):
        r = vd.check_versions(str(CASES / "m19_quantile_nan_keys.py") + ":f", None,
                              "python=3.8 pandas==1.0.3 numpy<1.24", "python=3.11 pandas==1.5.3 numpy<2")
        self.assertIsNotNone(r["counterexample"])


if __name__ == "__main__":
    unittest.main()


def test_shaped_string_tables_hold_parseable_text_per_family():
    from fixwitness.equiv.adapter import Table
    from fixwitness.equiv.versiondiff import _SHAPED_FAMILIES, _shaped_string_tables
    base = [Table(["d", "n"], [("a", 1)])]
    out = _shaped_string_tables(base, {"d": "str", "n": "int"})
    assert len(out) == len(_SHAPED_FAMILIES)
    assert all(r[1] == 1 for t in out for r in t.rows)           # non-str columns keep a pool value
    assert {r[0] for r in out[0].rows} <= set(_SHAPED_FAMILIES[0])  # one family per table, all parseable
    assert _shaped_string_tables(base, {"n": "int"}) == []         # no str column, nothing added


def test_missing_column_is_read_from_the_worker_keyerror():
    from fixwitness.equiv.versiondiff import _missing_column
    assert _missing_column("KeyError: 'date'") == "date"
    assert _missing_column('KeyError: "a b"') == "a b"
    assert _missing_column("TypeError: bad") is None
    assert _missing_column("") is None
