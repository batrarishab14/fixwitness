"""Regression tests: four ways `fixwitness upgrade` (pandas path) said PASS when it should not have.

No package index is needed. The "new version" side runs the same interpreter through a small wrapper that sets
FW_SIDE=after, and each case file reads that variable to imitate a library change. So the two sides really run in two
worker processes, exactly as in an upgrade, and only the simulated behaviour change differs.

1. numbers and strings written in the user's code never reached the inputs (versiondiff.py `_literals = path, ...`)
2. a --schema in another format (JSON file, `a:int`) was silently dropped and a guessed schema used instead
3. a column dtype change with equal values (int64 -> float64) was lost at the worker boundary
4. inputs that crash on both versions were not counted, so PASS could rest on a handful of compared inputs
"""
import pytest
import json
import os
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

try:
    import pandas  # noqa: F401
except ImportError:
    pandas = None

from fixwitness import upgradecheck
from fixwitness.equiv import Table
from fixwitness.equiv import versiondiff as vd


def _wrapper(d: Path) -> str:
    w = d / "py_after"
    w.write_text(f'#!/bin/sh\nFW_SIDE=after exec "{sys.executable}" "$@"\n', encoding="utf-8")
    w.chmod(0o755)
    return str(w)


@unittest.skipUnless(pandas and os.name == "posix", "pandas and a POSIX shell needed")
class UpgradeWrongPassTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        after = _wrapper(self.d)
        self._orig = vd.ensure_env
        # the token "fwside=after" marks the simulated new version; both sides pin the pandas installed here, so the
        # version guard (the worker must import the pinned version) holds
        vd.ensure_env = lambda spec: after if "fwside=after" in spec else sys.executable

    def tearDown(self):
        vd.ensure_env = self._orig
        self.tmp.cleanup()

    def _case(self, body: str, name: str = "m.py") -> str:
        f = self.d / name
        f.write_text("import os\nimport pandas as pd\nAFTER = os.environ.get('FW_SIDE') == 'after'\n\n"
                     + textwrap.dedent(body), encoding="utf-8")
        return str(f)

    def _run(self, path, schema=None, **kw):
        return upgradecheck.run_upgrade("pandas", path, before=pandas.__version__, after=pandas.__version__,
                                        extra_after="fwside=after", schema=schema, **kw)

    # ---- 1. values in user code
    def test_numeric_literal_boundary_is_tested(self):
        f = self._case("""
            SCHEMA = {"amount": "int"}

            def f(df):
                out = df.copy()
                out["big"] = (out["amount"] >= 1000) if AFTER else (out["amount"] > 1000)
                return out
            """)
        r = self._run(f + ":f")
        self.assertEqual(r["verdict"], "fail", r)
        self.assertIn(1000, [row[0] for row in r["counterexample"]["rows"]])

    def test_string_literal_in_code_is_tested(self):
        f = self._case("""
            SCHEMA = {"status": "str", "n": "int"}

            def f(df):
                if AFTER:
                    return df[df["status"].isin(["shipped"])]
                return df[df["status"].isin(["shipped", "returned"])]
            """)
        r = self._run(f + ":f")
        self.assertEqual(r["verdict"], "fail", r)

    def test_literals_reach_the_adapter_as_values_not_a_path_tuple(self):
        f = self._case("""
            SCHEMA = {"amount": "int"}

            def f(df):
                return df[df["amount"] > 1000]
            """)
        seen = {}
        from fixwitness.equiv import driver
        orig = driver.check

        def spy(ad, *a, **k):
            seen["literals"] = tuple(ad._literals)
            return orig(ad, *a, **k)
        driver.check = spy
        try:
            vd.check_versions(f + ":f", None, "current", "current")
        finally:
            driver.check = orig
        self.assertIn(1000, seen["literals"])
        self.assertNotIn(f + ":f", seen["literals"])

    # ---- 2. wrong-format schema
    def test_json_schema_file_is_read(self):
        f = self._case("""
            def f(df):
                out = df.copy()
                out["big"] = (out["qty"] >= 1000) if AFTER else (out["qty"] > 1000)
                return out
            """)
        s = self.d / "schema.json"
        s.write_text(json.dumps({"qty": "int"}), encoding="utf-8")
        r = self._run(f + ":f", schema=str(s))
        self.assertEqual(r["verdict"], "fail", r)

    def test_unreadable_schema_is_an_error_not_a_guess(self):
        f = self._case("""
            def f(df):
                return df[df["qty"] > 1]
            """)
        for bad in ("qty:int", "qty int", "qty=integer"):
            r = self._run(f + ":f", schema=bad)
            self.assertEqual(r["verdict"], "error", (bad, r))
            self.assertIn("schema", r["detail"].lower())

    # ---- 3. column type changes
    def test_dtype_change_with_equal_values_fails(self):
        f = self._case("""
            SCHEMA = {"k": "str", "amount": "int"}

            def f(df):
                out = df.dropna().copy()
                out["amount"] = out["amount"].clip(-100, 100).astype("float64" if AFTER else "int64")
                return out
            """)
        r = self._run(f + ":f")
        self.assertEqual(r["verdict"], "fail", r)

    def test_dtypes_survive_the_worker_boundary(self):
        t = Table(["a", "b"], [(1, "x")], dtypes=("pandas", ["int64", "object"]))
        back = vd.table_from_json(vd.table_to_json(t))
        self.assertEqual(back.dtypes, ("pandas", ["int64", "object"]))
        self.assertIsNone(vd.table_from_json(vd.table_to_json(Table(["a"], [(1,)]))).dtypes)

    def test_all_null_column_dtype_is_not_a_change(self):
        from fixwitness.equiv.types import compare_tables
        b = Table(["k", "x"], [(0, float("nan")), (1, float("nan"))], dtypes=("pandas", ["int64", "float64"]))
        a = Table(["k", "x"], [(0, None), (1, None)], dtypes=("pandas", ["int64", "object"]))
        self.assertEqual(compare_tables(b, a, ordered=True), [])
        a2 = Table(["k", "x"], [(0, 0), (1, None)], dtypes=("pandas", ["int64", "object"]))
        b2 = Table(["k", "x"], [(0, 0.0), (1, float("nan"))], dtypes=("pandas", ["int64", "float64"]))
        self.assertEqual([d.kind for d in compare_tables(b2, a2, ordered=True)], ["dtype"])

    def test_zero_arg_dtype_change_fails(self):
        f = self._case("""
            def run():
                df = pd.DataFrame({"a": [1, 2, 3]})
                return df.astype("float64") if AFTER else df
            """, "z.py")
        r = self._run(f + ":run")
        self.assertEqual(r["verdict"], "fail", r)
        self.assertIn("dtype", r["detail"])

    def test_zero_arg_same_dtype_passes(self):
        f = self._case("""
            def run():
                return pd.DataFrame({"a": [1, 2, 3], "b": ["x", "y", "z"]})
            """, "z2.py")
        self.assertEqual(self._run(f + ":run")["verdict"], "pass")

    # ---- 4. partial crashes
    def test_mostly_crashing_inputs_are_not_a_pass(self):
        f = self._case("""
            SCHEMA = {"amount": "int"}

            def f(df):
                if len(df) != 1:
                    raise ValueError("needs exactly one row")
                return df
            """)
        r = self._run(f + ":f")
        self.assertEqual(r["verdict"], "unverified", r)
        self.assertIn("crash on both", r["detail"])

    def test_few_crashes_still_pass_and_are_counted(self):
        f = self._case("""
            SCHEMA = {"amount": "int"}

            def f(df):
                if len(df) == 1:
                    raise ValueError("one row")
                return df
            """)
        r = self._run(f + ":f")
        self.assertEqual(r["verdict"], "pass", r)
        self.assertGreater(r["inputs_both_crashed"], 0)
        self.assertIn("crash on both", r["detail"])

    def test_clean_code_passes(self):
        f = self._case("""
            SCHEMA = {"k": "str", "amount": "int"}

            def f(df):
                return df.groupby("k", dropna=False)["amount"].sum().reset_index()
            """)
        r = self._run(f + ":f")
        self.assertEqual(r["verdict"], "pass", r)
        self.assertEqual(r["inputs_both_crashed"], 0)


    # ---- 5. the worker must run the pinned library, not the host's (non-editable install)
    def test_worker_that_imports_another_version_is_an_error(self):
        f = self._case("""
            SCHEMA = {"a": "int"}

            def f(df):
                return df
            """)
        r = upgradecheck.run_upgrade("pandas", f + ":f", before="0.0.1", after=pandas.__version__,
                                     extra_after="fwside=after")
        self.assertEqual(r["verdict"], "error", r)
        self.assertIn("pandas==0.0.1", r["detail"])
        z = self._case("""
            def run():
                return pd.DataFrame({"a": [1]})
            """, "zv.py")
        r = upgradecheck.run_upgrade("pandas", z + ":run", before="0.0.1", after=pandas.__version__,
                                     extra_after="fwside=after")
        self.assertEqual(r["verdict"], "error", r)

    # ---- 6. outputs that were not compared
    def test_function_returning_none_is_not_a_pass(self):
        f = self._case("""
            SCHEMA = {"v": "float"}

            def f(df):
                df["v"] = df["v"].fillna(0 if AFTER else 1)
            """)
        r = self._run(f + ":f")
        self.assertEqual(r["verdict"], "unverified", r)
        self.assertIn("returns None", r["detail"])

    def test_zero_arg_print_only_is_not_a_pass(self):
        z = self._case("""
            def run():
                print("after" if AFTER else "before")
            """, "zp.py")
        r = self._run(z + ":run")
        self.assertEqual(r["verdict"], "unverified", r)

    def test_zero_arg_tuple_of_frames_is_compared_whole(self):
        z = self._case("""
            def run():
                df = pd.DataFrame({"id": range(200), "v": [1.5] * 200})
                if AFTER:
                    df.loc[150, "v"] = 2.5
                return df, pd.DataFrame({"rows": [len(df)]})
            """, "zt.py")
        self.assertEqual(self._run(z + ":run")["verdict"], "fail")
        d = self._case("""
            def run():
                df = pd.DataFrame({"id": range(200), "v": [1.5] * 200})
                if AFTER:
                    df.loc[150, "v"] = 2.5
                return {"report": df}
            """, "zd.py")
        self.assertEqual(self._run(d + ":run")["verdict"], "fail")

    def test_zero_arg_relative_path_runs(self):
        self._case("""
            def run():
                return pd.DataFrame({"a": [1, 2]})
            """, "zr.py")
        cwd = os.getcwd()
        os.chdir(self.d)
        try:
            r = self._run("zr.py:run")
        finally:
            os.chdir(cwd)
        self.assertEqual(r["verdict"], "pass", r)


class WorkerPathTests(unittest.TestCase):
    """A normal `pip install` puts fixwitness in site-packages next to the user's pandas/duckdb. The worker's
    PYTHONPATH must hold the fixwitness package only, or the host's libraries shadow the pinned ones on both sides."""

    def test_worker_path_holds_only_fixwitness(self):
        p = Path(vd.worker_pythonpath())
        self.assertEqual(sorted(x.name for x in p.iterdir()), ["fixwitness"])
        self.assertTrue((p / "fixwitness" / "equiv" / "versiondiff.py").exists())

    def test_installed_copy_does_not_put_site_packages_on_the_worker_path(self):
        import shutil
        import subprocess
        with tempfile.TemporaryDirectory() as d:
            site = Path(d) / "site-packages"
            shutil.copytree(Path(vd.__file__).resolve().parents[1], site / "fixwitness",
                            ignore=shutil.ignore_patterns("__pycache__"))
            fake = site / "fwfakelib"            # a library that only the host's site-packages holds
            fake.mkdir()
            (fake / "__init__.py").write_text("HOST = True\n", encoding="utf-8")
            env = {**os.environ, "PYTHONPATH": str(site)}
            code = "from fixwitness.equiv import versiondiff as vd; print(vd.worker_pythonpath())"
            wp = subprocess.run([sys.executable, "-c", code], env=env, cwd=d, capture_output=True, text=True,
                                check=True).stdout.strip()
            probe = subprocess.run([sys.executable, "-c", "import fwfakelib"], env={**os.environ, "PYTHONPATH": wp},
                                   cwd=d, capture_output=True, text=True)
            self.assertNotEqual(probe.returncode, 0, "the host's site-packages leaked into the worker path")
            ok = subprocess.run([sys.executable, "-c", "import fixwitness.equiv.versiondiff"],
                                env={**os.environ, "PYTHONPATH": wp}, cwd=d, capture_output=True, text=True)
            self.assertEqual(ok.returncode, 0, ok.stderr)

    def test_pins_are_read_from_the_spec(self):
        self.assertEqual(vd.pinned_versions("python=3.11 pandas==2.2.3 numpy<2"), {"pandas": "2.2.3"})
        self.assertEqual(vd.pinned_versions("current"), {})
        self.assertIsNone(vd.version_mismatch({"pandas": "2.2.3"}, {"pandas": "2.2.3"}))
        self.assertIn("3.0.0", vd.version_mismatch({"pandas": "2.2.3"}, {"pandas": "3.0.0"}))


class NumpyShapeTests(unittest.TestCase):
    def test_shape_is_part_of_the_output(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("numpy needed")
        from fixwitness.equiv import numpy_adapter as na
        from fixwitness.equiv.types import compare_tables
        flat, square = na.to_table(np.array([0, 1, 1, 0])), na.to_table(np.array([[0, 1], [1, 0]]))
        self.assertTrue(compare_tables(flat, square, ordered=True))
        self.assertEqual(compare_tables(flat, na.to_table(np.array([0, 1, 1, 0])), ordered=True), [])


class SqlPartialCrashTests(unittest.TestCase):
    """The DuckDB/Postgres path had the same gap: PASS while most inputs failed on both versions."""

    def _with_fake_side(self, fail_when):
        class Fake:
            version = "fake"

            def __init__(self, *a, **k):
                pass

            def run(self, sql, dialect, schema, tables):
                rows = tables.get("t", [])
                if fail_when(rows):
                    return "error", "Conversion Error"
                return "ok", Table(["n"], [(len(rows),)])

            def close(self):
                pass
        orig = upgradecheck._DuckSide
        upgradecheck._DuckSide = Fake
        return orig

    def _run(self, fail_when):
        with tempfile.TemporaryDirectory() as d:
            q, s = Path(d) / "q.sql", Path(d) / "s.sql"
            q.write_text("SELECT count(*) AS n FROM t", encoding="utf-8")
            s.write_text("CREATE TABLE t (a INTEGER);", encoding="utf-8")
            orig = self._with_fake_side(fail_when)
            try:
                return upgradecheck.run_upgrade("duckdb", str(q), before="1", after="2", schema=str(s))
            finally:
                upgradecheck._DuckSide = orig

    @pytest.mark.needs("sqlglot")
    def test_mostly_failing_sql_inputs_are_not_a_pass(self):
        r = self._run(lambda rows: len(rows) != 1)
        self.assertEqual(r["verdict"], "unverified", r)

    @pytest.mark.needs("sqlglot")
    def test_sql_counts_both_failed_inputs(self):
        r = self._run(lambda rows: len(rows) == 1)
        self.assertEqual(r["verdict"], "pass", r)
        self.assertGreater(r["inputs_both_failed"], 0)
        self.assertIn("failed on both", r["detail"])


if __name__ == "__main__":
    unittest.main()
