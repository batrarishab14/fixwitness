"""PySpark adapter for the equivalence core. Needs pyspark and Java (skipped without them); the
UNVERIFIED path is tested with a patched availability check and needs neither."""
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

from fixwitness.equiv import adapters_for, driver
from fixwitness.equiv import pyspark_adapter as pa
from fixwitness.equiv.engine import verify_change
from fixwitness.equiv.proof import verify_digest

RUNNABLE = pa.available() is None
S = {"id": "str", "x": "int", "y": "float"}


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, name, body, suffix=":f"):
        p = Path(self.tmp.name) / name
        p.write_text("from pyspark.sql import functions as F\n" + textwrap.dedent(body))
        return str(p) + suffix


class UnavailableTests(_Base):
    def test_claimed_even_without_pyspark_and_reported_unverified(self):
        a = self.write("a.py", "def f(df):\n    return df\n", "")
        self.assertTrue(any(x.name == "pyspark" for x in adapters_for(a)))
        with mock.patch.object(pa, "available", return_value="no Java runtime found"):
            r = verify_change(a, "HEAD", a, "id=str,x=int")
        self.assertEqual(r["verdict"], "INCONCLUSIVE")
        self.assertTrue(r["reason"].startswith("UNVERIFIED:"), r["reason"])
        self.assertIn("nothing is claimed", r["reason"])

    def test_pandas_and_polars_leave_pyspark_files_alone(self):
        p = Path(self.tmp.name) / "m.py"
        p.write_text("import pandas as pd\nfrom pyspark.sql import functions as F\ndef f(df):\n    return df\n")
        self.assertEqual([x.name for x in adapters_for(str(p))], ["pyspark"])

    def test_upgrade_pyspark_without_java_is_unverified_not_pass(self):
        from fixwitness import upgradecheck
        from fixwitness.equiv.versiondiff import VersionDiffError
        f = Path(self.tmp.name) / "m.py"
        f.write_text("from pyspark.sql import functions as F\nSCHEMA = {'x': 'int'}\ndef f(df):\n    return df\n")
        self.assertIn("pyspark", upgradecheck.STACKS)
        err = VersionDiffError("before environment could not load m.py: StackUnavailable: no Java runtime found")
        with mock.patch("fixwitness.equiv.versiondiff.check_versions", side_effect=err):
            res = upgradecheck.run_upgrade("pyspark", f"{f}:f", before="4.0.0", after="4.0.1")
        self.assertEqual(res["verdict"], "unverified")
        self.assertEqual(upgradecheck.EXIT["unverified"], 2)


@unittest.skipUnless(RUNNABLE, "pyspark and Java needed")
class PySparkAdapterTests(_Base):
    def test_null_semantics_change_is_caught_with_minimal_input(self):
        a = self.write("a.py", 'def f(df):\n    return df.filter(F.col("x") != 1)\n')
        b = self.write("b.py", 'def f(df):\n    return df.filter(~F.col("x").eqNullSafe(1))\n')
        r = driver.check(pa.PySparkAdapter(), a, b, S, n=3)
        self.assertEqual(r["proof"]["verdict"], "fail")
        self.assertTrue(verify_digest(r["proof"]))
        self.assertEqual(len(r["counterexample"]["rows"]), 1)

    def test_equivalent_refactor_passes_and_order_matters_only_when_asked(self):
        a = self.write("a.py", 'def f(df):\n    return df.groupBy("id").agg(F.sum("x").alias("s"))\n')
        b = self.write("b.py", 'def f(df):\n    return df.groupBy("id").agg(F.sum("x").alias("s")).orderBy("s", "id")\n')
        ad = pa.PySparkAdapter()
        self.assertEqual(driver.check(ad, a, b, S, n=3)["proof"]["verdict"], "pass")

    def test_scalar_result_and_unrepresentable_int(self):
        a = self.write("a.py", 'def f(df):\n    return df.count()\n')
        b = self.write("b.py", 'def f(df):\n    return df.filter(F.col("x").isNotNull() | F.col("x").isNull()).count()\n')
        self.assertEqual(driver.check(pa.PySparkAdapter(), a, b, S, n=2)["proof"]["verdict"], "pass")
        from fixwitness.equiv.adapter import Table, Unrepresentable
        with self.assertRaises(Unrepresentable):
            pa.to_frame(Table(["x"], [(2 ** 70,)]), {"x": "int"})

    def test_end_to_end_verify_change_with_before_file(self):
        a = self.write("a.py", 'def f(df):\n    return df.filter(F.col("x") > 0)\n', "")
        b = self.write("b.py", 'def f(df):\n    return df.filter(F.col("x") >= 0)\n', "")
        r = verify_change(b, "HEAD", a, "id=str,x=int", n=3)
        self.assertEqual(r["adapter"], "pyspark")
        self.assertEqual(r["verdict"], "FAIL")


if __name__ == "__main__":
    unittest.main()
