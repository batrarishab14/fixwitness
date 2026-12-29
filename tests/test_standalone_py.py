import argparse
import builtins
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

from fixwitness.equiv.adapter import Unrepresentable
from fixwitness.equiv.engine import dump_record, verify_change
from fixwitness.equiv.repro import check_purity, repro_py
from fixwitness.standalone import verify_command

try:
    import pandas  # noqa: F401
    from fixwitness.equiv import pandas_adapter as pa
except ImportError:
    pandas = None
    pa = None

try:
    import polars  # noqa: F401
    from fixwitness.equiv import polars_adapter as pla
except ImportError:
    polars = None
    pla = None


def _args(old: Path, new: Path, *, schema=None, ordered=False, proof=None, emit_repro=None, json_out=False):
    return argparse.Namespace(
        old=str(old),
        new=str(new),
        schema=schema,
        dialect=None,
        max_cases=None,
        seed=None,
        ordered=ordered,
        no_prove=False,
        proof=str(proof) if proof else None,
        emit_repro=str(emit_repro) if emit_repro else None,
        json=json_out,
    )


def _run_cli(args) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = verify_command(args)
    return rc, out.getvalue(), err.getvalue()


class PurityAndMissingLibraryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, name: str, body: str) -> Path:
        p = Path(self.tmp.name) / name
        p.write_text(textwrap.dedent(body), encoding="utf-8")
        return p

    def test_purity_scan_covers_io_time_random_env_network(self):
        cases = [
            "def f(df):\n    open('a.txt', 'w').write('x')\n    return df\n",
            "import datetime\ndef f(df):\n    return df.assign(t=datetime.datetime.now())\n",
            "import time\ndef f(df):\n    return df.assign(t=time.time())\n",
            "import random\ndef f(df):\n    return df.assign(r=random.random())\n",
            "import os\ndef f(df):\n    return df.assign(e=os.environ.get('KEY'))\n",
            "import requests\ndef f(df):\n    return requests.get('https://example.com')\n",
            "def f(df):\n    return df.sample(n=2)\n",
        ]
        for src in cases:
            with self.subTest(src=src):
                self.assertIsNotNone(check_purity(src, "f"))

        pure_src = textwrap.dedent("""
            from datetime import date, timedelta
            import pandas as pd
            def f(df):
                cutoff = pd.Timestamp(date(2024, 1, 1)) - timedelta(days=7)
                return df[df["created_at"] > cutoff].sample(n=1, random_state=42)
        """)
        self.assertIsNone(check_purity(pure_src, "f"))

    def test_purity_scan_sees_modules_reached_through_other_modules(self):
        cases = [
            "import re\ndef f(x):\n    return re.enum.sys.modules['os'].getcwd()\n",
            "import re as r\ndef f(x):\n    s = r.enum.sys\n    return s.modules['os']\n",
            "from re import enum\ndef f(x):\n    return enum.sys.modules['os']\n",
            "from re import enum\ndef f(x):\n    return enum.bltns.__dict__['open']('a')\n",
            "from enum import sys\ndef f(x):\n    return sys.path\n",
            "from sys import modules\ndef f(x):\n    return modules['os']\n",
            "import sys\ndef f(x):\n    return sys.modules['os']\n",
            "import re\ndef f(x):\n    return getattr(re, x)\n",
            "import re\ndef f(x):\n    return vars(re)['enum']\n",
            "def f(x):\n    return ().__class__.__base__.__subclasses__()\n",
            "import re\ndef f(x):\n    m = re\n    return m.enum.sys.modules['os']\n",
            "import re\nm = re\ndef f(x):\n    e = m.enum\n    return e.sys.modules['os']\n",
            "import importlib\ndef f(x):\n    return importlib.import_module('os')\n",
        ]
        for src in cases:
            with self.subTest(src=src):
                self.assertIsNotNone(check_purity(src, "f"))
        for src in [
            "import re\ndef f(x):\n    return re.sub('a', 'b', x, flags=re.IGNORECASE)\n",
            "def f(df):\n    return df.os.str.lower()\n",
            "import math\ndef f(x):\n    pi = math.pi\n    return pi * x\n",
            "import numpy as np\ndef f(x):\n    return getattr(np, 'floor')(x)\n",
        ]:
            with self.subTest(src=src):
                self.assertIsNone(check_purity(src, "f"))

    def test_missing_pandas_returns_unsure(self):
        old = self.write("old.py", "import pandas as pd\ndef f(df):\n    return df['x']\n")
        new = self.write("new.py", "import pandas as pd\ndef f(df):\n    return df['x']\n")
        real_import = builtins.__import__

        def fake_import(name, *a, **kw):
            if name == "pandas" or name.startswith("pandas."):
                raise ImportError("No module named 'pandas'")
            return real_import(name, *a, **kw)

        with mock.patch("fixwitness.equiv.pandas_adapter._has_module", return_value=False), \
             mock.patch.object(builtins, "__import__", side_effect=fake_import):
            res = verify_change(str(new), None, str(old))
            rc, out, _ = _run_cli(_args(old, new))
        self.assertEqual(res["verdict"], "INCONCLUSIVE")
        self.assertEqual(res["status"], "UNSURE")
        self.assertEqual(rc, 2)
        self.assertIn("[UNSURE]", out)

    def test_missing_polars_returns_unsure(self):
        old = self.write("old.py", "import polars as pl\ndef f(df):\n    return df.select(pl.col('x'))\n")
        new = self.write("new.py", "import polars as pl\ndef f(df):\n    return df.select(pl.col('x'))\n")
        real_import = builtins.__import__

        def fake_import(name, *a, **kw):
            if name == "polars" or name.startswith("polars."):
                raise ImportError("No module named 'polars'")
            return real_import(name, *a, **kw)

        with mock.patch("fixwitness.equiv.polars_adapter._has_module", return_value=False), \
             mock.patch.object(builtins, "__import__", side_effect=fake_import):
            res = verify_change(str(new), None, str(old))
            rc, out, _ = _run_cli(_args(old, new))
        self.assertEqual(res["verdict"], "INCONCLUSIVE")
        self.assertEqual(res["status"], "UNSURE")
        self.assertEqual(rc, 2)
        self.assertIn("[UNSURE]", out)


@unittest.skipUnless(pandas, "pandas needed")
class StandalonePandasTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, name: str, body: str) -> Path:
        p = Path(self.tmp.name) / name
        p.write_text("import pandas as pd\n" + textwrap.dedent(body), encoding="utf-8")
        return p

    def test_pass_on_rename_refactor(self):
        old = self.write("old.py", """
            def total_by_group(df):
                res = df.groupby("group")["value"].sum().reset_index()
                return res
        """)
        new = self.write("new.py", """
            def total_by_group(df):
                grouped_sum = df.groupby("group")["value"].sum().reset_index()
                return grouped_sum
        """)
        res = verify_change(str(new), None, str(old))
        self.assertEqual(res["verdict"], "PASS")
        self.assertEqual(res["status"], "PASS")
        self.assertGreaterEqual(res["inputs_checked"], 1)
        rc, out, _ = _run_cli(_args(old, new))
        self.assertEqual(rc, 0)
        self.assertIn("[PASS]", out)

    def test_fail_on_index_reset_removal(self):
        old = self.write("old.py", """
            def positive_rows(df):
                return df[df["value"] > 0].reset_index(drop=True)
        """)
        new = self.write("new.py", """
            def positive_rows(df):
                return df[df["value"] > 0]
        """)
        res = verify_change(str(new), None, str(old))
        self.assertEqual(res["verdict"], "FAIL")
        self.assertEqual(res["status"], "FAIL_DIVERGENCE")
        rc, out, _ = _run_cli(_args(old, new))
        self.assertEqual(rc, 1)
        self.assertIn("[FAIL_DIVERGENCE]", out)

    def test_fail_repro_py_runs_in_plain_python_and_prints_divergent(self):
        old = self.write("old.py", """
            def agg_metric(df):
                return df.groupby("group")["value"].sum().reset_index()
        """)
        new = self.write("new.py", """
            def agg_metric(df):
                return df.groupby("group")["value"].mean().reset_index()
        """)
        repro_path = Path(self.tmp.name) / "repro.py"
        proof_path = Path(self.tmp.name) / "proof.json"
        rc, out, _ = _run_cli(_args(old, new, proof=proof_path, emit_repro=repro_path))
        self.assertEqual(rc, 1)
        self.assertTrue(proof_path.is_file())
        self.assertEqual(json.loads(proof_path.read_text(encoding="utf-8"))["status"], "FAIL_DIVERGENCE")
        script = repro_path.read_text(encoding="utf-8")
        self.assertIn("def old_agg_metric(df):", script)
        self.assertIn("def new_agg_metric(df):", script)
        self.assertIn("DataFrame(", script)
        env = {**os.environ, "PYTHONPATH": ""}
        proc = subprocess.run([sys.executable, str(repro_path)], cwd=self.tmp.name, env=env,
                              capture_output=True, text=True, check=True)
        self.assertEqual(proc.stdout.strip().splitlines()[-1], "DIVERGENT")

    def test_index_reset_repro_py_runs_and_prints_divergent(self):
        old = self.write("old.py", 'def keep_pos(df):\n    return df[df["value"] > 0].reset_index(drop=True)\n')
        new = self.write("new.py", 'def keep_pos(df):\n    return df[df["value"] > 0]\n')
        repro_path = Path(self.tmp.name) / "repro_idx.py"
        rc, _, _ = _run_cli(_args(old, new, emit_repro=repro_path))
        self.assertEqual(rc, 1)
        env = {**os.environ, "PYTHONPATH": ""}
        proc = subprocess.run([sys.executable, str(repro_path)], cwd=self.tmp.name, env=env,
                              capture_output=True, text=True, check=True)
        self.assertEqual(proc.stdout.strip().splitlines()[-1], "DIVERGENT")

    def test_impure_function_returns_unsure(self):
        old = self.write("old.py", """
            import random
            def noisy(df):
                return df[df["value"] > random.random()]
        """)
        new = self.write("new.py", """
            def noisy(df):
                return df[df["value"] > 0]
        """)
        res = verify_change(str(new), None, str(old))
        self.assertEqual(res["verdict"], "INCONCLUSIVE")
        self.assertEqual(res["status"], "UNSURE")
        self.assertIn("random", res["reason"])

    def test_no_inferable_schema_returns_needs_schema(self):
        old = self.write("old.py", "def passthrough(df):\n    return df\n")
        new = self.write("new.py", "def passthrough(df):\n    return df.copy()\n")
        res = verify_change(str(new), None, str(old))
        self.assertEqual(res["verdict"], "INCONCLUSIVE")
        self.assertEqual(res["status"], "NEEDS_SCHEMA")
        rc, out, _ = _run_cli(_args(old, new))
        self.assertEqual(rc, 2)
        self.assertIn("[NEEDS_SCHEMA]", out)

    def test_return_type_series_vs_ndarray_normalised(self):
        old = self.write("old.py", "def doubled(df):\n    return pd.Series(df['value'].to_numpy() * 2)\n")
        new = self.write("new.py", "def doubled(df):\n    return df['value'].to_numpy() * 2\n")
        res = verify_change(str(new), None, str(old))
        self.assertEqual(res["verdict"], "PASS")
        self.assertEqual(res["status"], "PASS")

    def test_all_old_crashes_or_unrepresentable_returns_unsure(self):
        old = self.write("old.py", "def f(df):\n    raise RuntimeError('always fails')\n    return df['value']\n")
        new = self.write("new.py", "def f(df):\n    return df['value']\n")
        res = verify_change(str(new), None, str(old))
        self.assertEqual(res["verdict"], "FAIL")   # an error that became a result is a change
        same = self.write("same.py", "def f(df):\n    raise RuntimeError('always fails')\n    return df['value'] + 0\n")
        res = verify_change(str(same), None, str(old))
        self.assertEqual(res["verdict"], "INCONCLUSIVE")
        self.assertEqual(res["status"], "UNSURE")

        ok = self.write("ok.py", "def f(df):\n    return df['value']\n")
        with mock.patch.object(pa.PandasAdapter, "run", side_effect=Unrepresentable("nope")):
            res2 = verify_change(str(ok), None, str(ok))
        self.assertEqual(res2["verdict"], "INCONCLUSIVE")
        self.assertEqual(res2["status"], "UNSURE")

    def test_dump_record_accepts_directory_or_json_file(self):
        old = self.write("old.py", "def f(df):\n    return df['value']\n")
        res = verify_change(str(old), None, str(old))
        d_path = Path(self.tmp.name) / "proof_dir"
        written_dir = Path(dump_record(res, str(d_path)))
        self.assertEqual(written_dir, d_path / "equiv-record.json")
        self.assertTrue(written_dir.is_file())
        f_path = Path(self.tmp.name) / "single-proof.json"
        written_file = Path(dump_record(res, str(f_path)))
        self.assertEqual(written_file, f_path)
        self.assertTrue(written_file.is_file())


@unittest.skipUnless(polars, "polars needed")
class StandalonePolarsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, name: str, body: str) -> Path:
        p = Path(self.tmp.name) / name
        p.write_text("import polars as pl\n" + textwrap.dedent(body), encoding="utf-8")
        return p

    def test_polars_fail_emits_working_repro_py(self):
        old = self.write("old.py", 'def f(df):\n    return df.filter(pl.col("x") != 1)\n')
        new = self.write("new.py", 'def f(df):\n    return df.filter(pl.col("x").ne_missing(1))\n')
        repro_path = Path(self.tmp.name) / "repro_pl.py"
        rc, _, _ = _run_cli(_args(old, new, emit_repro=repro_path))
        self.assertEqual(rc, 1)
        env = {**os.environ, "PYTHONPATH": ""}
        proc = subprocess.run([sys.executable, str(repro_path)], cwd=self.tmp.name, env=env,
                              capture_output=True, text=True, check=True)
        self.assertEqual(proc.stdout.strip().splitlines()[-1], "DIVERGENT")


@unittest.skipUnless(pandas and polars, "pandas and polars needed")
class CrossFrameworkMigrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, name: str, body: str) -> Path:
        p = Path(self.tmp.name) / name
        p.write_text(textwrap.dedent(body), encoding="utf-8")
        return p

    def test_pandas_to_polars_pass_and_fail_repro(self):
        # truly diverges (and with dropna=False the pandas adapter turns a null key into the string 'nan').
        old = self.write("old.py", """
            import pandas as pd
            def f(df):
                return df.assign(total=df["value"] * 2)
        """)
        new_ok = self.write("new_ok.py", """
            import polars as pl
            def f(df):
                return df.with_columns((pl.col("value") * 2).alias("total"))
        """)
        new_bad = self.write("new_bad.py", """
            import polars as pl
            def f(df):
                return df.with_columns((pl.col("value") * 3).alias("total"))
        """)
        res_ok = verify_change(str(new_ok), None, str(old))
        self.assertEqual(res_ok["status"], "PASS")
        self.assertEqual(res_ok["adapter"], "pandas->polars")

        repro_path = Path(self.tmp.name) / "repro_cross.py"
        rc, _, _ = _run_cli(_args(old, new_bad, emit_repro=repro_path))
        self.assertEqual(rc, 1)
        env = {**os.environ, "PYTHONPATH": ""}
        proc = subprocess.run([sys.executable, str(repro_path)], cwd=self.tmp.name, env=env,
                              capture_output=True, text=True, check=True)
        self.assertEqual(proc.stdout.strip().splitlines()[-1], "DIVERGENT")


if __name__ == "__main__":
    unittest.main()
