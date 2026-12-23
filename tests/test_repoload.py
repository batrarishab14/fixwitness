"""A changed DataFrame function that imports helpers from other modules of its repo can be checked (pandas and Polars)."""
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

from fixwitness.equiv.engine import verify_change

try:
    import pandas  # noqa: F401
except ImportError:
    pandas = None
try:
    import polars  # noqa: F401
except ImportError:
    polars = None


def _git(root, *args):
    subprocess.run(["git", "-C", str(root), "-c", "user.email=t@t", "-c", "user.name=t", *args], check=True,
                   capture_output=True)


class RepoLoadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def put(self, rel, body):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(body))
        return p

    def repo(self, layout):
        _git(self.root, "init", "-q")
        self.put(f"{layout}/__init__.py", "")
        self.put(f"{layout}/utils.py", "def clean(s):\n    return s.str.strip()\n")
        f = self.put(f"{layout}/revenue.py", """
            import pandas as pd  # noqa: F401
            from .utils import clean

            def revenue(orders):
                orders = orders.copy()
                orders["name"] = clean(orders["name"])
                return orders.groupby("name", as_index=False)["amount"].sum()
        """)
        _git(self.root, "add", "-A")
        _git(self.root, "commit", "-qm", "base")
        return f

    @unittest.skipUnless(pandas, "pandas needed")
    def test_relative_helper_import_flat_and_src_layout(self):
        for layout in ("etl", "src/etl"):
            with self.subTest(layout=layout):
                self.setUp()
                f = self.repo(layout)
                self.assertEqual(verify_change(str(f), schema="name=str,amount=int")["verdict"], "PASS")
                f.write_text(f.read_text().replace(".sum()", ".max()"))
                res = verify_change(str(f), schema="name=str,amount=int")
                self.assertEqual(res["verdict"], "FAIL", res)

    @unittest.skipUnless(pandas, "pandas needed")
    def test_old_side_uses_old_helpers(self):
        f = self.repo("etl")
        # the helper changes in the same working tree: the old side must still run the committed helper
        (self.root / "etl/utils.py").write_text("def clean(s):\n    return s.str.upper()\n")
        res = verify_change(str(f), schema="name=str,amount=int")
        self.assertEqual(res["verdict"], "FAIL", res)

    @unittest.skipUnless(pandas, "pandas needed")
    def test_self_contained_file_still_loads_as_before(self):
        _git(self.root, "init", "-q")
        f = self.put("solo.py", "import pandas as pd\ndef f(df):\n    return df[df['amount'] > 0]\n")
        _git(self.root, "add", "-A")
        _git(self.root, "commit", "-qm", "base")
        self.assertEqual(verify_change(str(f), schema="amount=int")["verdict"], "PASS")

    @unittest.skipUnless(polars, "polars needed")
    def test_polars_absolute_package_import(self):
        _git(self.root, "init", "-q")
        self.put("pkg/__init__.py", "")
        self.put("pkg/rules.py", "import polars as pl\n\ndef positive():\n    return pl.col('amount') > 0\n")
        f = self.put("pkg/job.py", """
            import polars as pl
            from pkg.rules import positive

            def job(df):
                return df.filter(positive())
        """)
        _git(self.root, "add", "-A")
        _git(self.root, "commit", "-qm", "base")
        f.write_text(f.read_text().replace("df.filter(positive())", "df.filter(positive() | (pl.col('amount') == 0))"))
        res = verify_change(str(f), schema="amount=int")
        self.assertEqual(res["verdict"], "FAIL", res)


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(pandas, "pandas needed")
class ReturnsCallableTests(unittest.TestCase):
    def test_function_returning_a_closure_is_not_compared(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "pal.py"
            f.write_text("import pandas as pd\n\ndef pal(n):\n    def p(x):\n        return x\n    return p\n")
            _git(tmp, "init", "-q")
            _git(tmp, "add", "-A")
            _git(tmp, "commit", "-qm", "b")
            f.write_text(f.read_text().replace("return x", "return x + 0"))
            res = verify_change(str(f), schema="n=int")
            self.assertNotEqual(res["verdict"], "FAIL", res)


@unittest.skipUnless(pandas, "pandas needed")
class GeneratedFileTests(unittest.TestCase):
    def test_ignored_generated_module_reaches_the_old_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _git(root, "init", "-q")
            (root / "pk").mkdir()
            (root / "pk/__init__.py").write_text("")
            (root / ".gitignore").write_text("_version.py\n")
            (root / "pk/_version.py").write_text("v = 1\n")
            f = root / "pk/job.py"
            f.write_text("import pandas as pd\nfrom ._version import v\n\ndef job(df):\n    return df[df['a'] > v]\n")
            _git(root, "add", "-A")
            _git(root, "commit", "-qm", "b")
            f.write_text(f.read_text().replace("> v", ">= v"))
            res = verify_change(str(f), schema="a=int")
            self.assertEqual(res["verdict"], "FAIL", res)


@unittest.skipUnless(pandas, "pandas needed")
class DataclassModuleTests(unittest.TestCase):
    def test_module_with_a_dataclass_loads(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "dc.py"
            f.write_text("from __future__ import annotations\nimport pandas as pd\nfrom dataclasses import dataclass\n\n"
                         "@dataclass\nclass T:\n    a: int = 1\n\ndef f(df):\n    return df[df['a'] > T().a]\n")
            _git(tmp, "init", "-q")
            _git(tmp, "add", "-A")
            _git(tmp, "commit", "-qm", "b")
            f.write_text(f.read_text().replace("> T().a", ">= T().a"))
            res = verify_change(str(f), schema="a=int")
            self.assertEqual(res["verdict"], "FAIL", res)
