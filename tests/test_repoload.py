"""A changed DataFrame function that imports helpers from other modules of its repo can be checked (pandas and Polars)."""
import os
import subprocess
import tempfile
import textwrap
import unittest
from unittest import mock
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


try:
    import pydantic.v1 as _pv1
except ImportError:
    _pv1 = None


@unittest.skipUnless(pandas and _pv1, "pandas and pydantic.v1 needed")
class ValidatorTests(unittest.TestCase):
    def test_two_sides_with_the_same_pydantic_validator(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _git(root, "init", "-q")
            (root / "pk").mkdir()
            (root / "pk/__init__.py").write_text("")
            (root / "pk/conf.py").write_text(
                "from pydantic.v1 import BaseModel, validator\n\nclass Style(BaseModel):\n    theme: str = 'a'\n\n"
                "    @validator('theme')\n    def _chk(cls, v):\n        return v\n\nLIMIT = 0\n")
            f = root / "pk/job.py"
            f.write_text("import pandas as pd\nfrom .conf import Style, LIMIT\n\n"
                         "def job(df):\n    return df[df['a'] > LIMIT]\n")
            _git(root, "add", "-A")
            _git(root, "commit", "-qm", "b")
            f.write_text(f.read_text().replace("> LIMIT", ">= LIMIT"))
            res = verify_change(str(f), schema="a=int")
            self.assertEqual(res["verdict"], "FAIL", res)


@unittest.skipUnless(pandas, "pandas needed")
class GenericSchemaTests(unittest.TestCase):
    def _repo(self, body_old, body_new, name="f"):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        _git(root, "init", "-q")
        f = root / "m.py"
        f.write_text("import pandas as pd\n\n" + body_old)
        _git(root, "add", "-A")
        _git(root, "commit", "-qm", "b")
        f.write_text("import pandas as pd\n\n" + body_new)
        return f

    def test_function_that_names_no_column_gets_generic_columns(self):
        f = self._repo("def drop_const(df):\n    return df.loc[:, df.nunique() > 1]\n",
                       "def drop_const(df):\n    return df.loc[:, df.nunique() > 2]\n")
        self.assertEqual(verify_change(str(f))["status"], "NEEDS_SCHEMA")   # off by default: the standalone contract
        with mock.patch.dict(os.environ, {"FIXWITNESS_GENERIC_COLUMNS": "1"}):
            res = verify_change(str(f))
        self.assertEqual(res["verdict"], "FAIL", res)
        self.assertTrue(any("generic columns" in l for l in res.get("limits", [])) or res["verdict"] == "FAIL")

    def test_function_that_is_not_about_a_frame_stays_unverified(self):
        f = self._repo("def parse(version):\n    return str(version)\n", "def parse(version):\n    return str(version) + ''\n")
        with mock.patch.dict(os.environ, {"FIXWITNESS_GENERIC_COLUMNS": "1"}):
            self.assertEqual(verify_change(str(f))["verdict"], "INCONCLUSIVE")


@unittest.skipUnless(pandas, "pandas needed")
class ObjectInsideResultTests(unittest.TestCase):
    def test_result_holding_an_object_is_not_compared_by_address(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "mk.py"
            f.write_text("import pandas as pd\n\nclass T:\n    pass\n\ndef mk(df):\n    return [df.shape[0], T()]\n")
            _git(tmp, "init", "-q")
            _git(tmp, "add", "-A")
            _git(tmp, "commit", "-qm", "b")
            f.write_text(f.read_text().replace("df.shape[0]", "len(df)"))
            res = verify_change(str(f), schema="a=int")
            self.assertNotEqual(res["verdict"], "FAIL", res)


@unittest.skipUnless(pandas, "pandas needed")
class OptionalArgTests(unittest.TestCase):
    def test_optional_parameter_of_unknown_type_runs_the_none_path_and_says_so(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "o.py"
            f.write_text("from __future__ import annotations\nimport pandas as pd\n\ndef g(df, y: Mystery | None):\n"
                         "    return df[df['a'] > 0]\n")
            _git(tmp, "init", "-q")
            _git(tmp, "add", "-A")
            _git(tmp, "commit", "-qm", "b")
            f.write_text(f.read_text().replace("> 0", ">= 0"))
            res = verify_change(str(f), schema="a=int")
            self.assertEqual(res["verdict"], "FAIL", res)
            f.write_text(f.read_text().replace("df[df['a'] >= 0]", "df.loc[df['a'] > 0]"))
            res = verify_change(str(f), schema="a=int")
            self.assertEqual(res["verdict"], "INCONCLUSIVE", res)   # only the None path ran: not a SAME
            self.assertIn("None path", res["reason"])
            self.assertTrue(any("passed as None" in l for l in res["limits"]), res["limits"])


@unittest.skipUnless(pandas, "pandas needed")
class SingleDispatchTests(unittest.TestCase):
    def test_singledispatch_function_is_called_by_position(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "sd.py"
            f.write_text("import pandas as pd\nfrom functools import singledispatch\n\n@singledispatch\n"
                         "def n_rows(df: pd.DataFrame):\n    return len(df)\n")
            _git(tmp, "init", "-q")
            _git(tmp, "add", "-A")
            _git(tmp, "commit", "-qm", "b")
            f.write_text(f.read_text().replace("len(df)", "len(df) + 1"))
            res = verify_change(str(f), schema="a=int")
            self.assertEqual(res["verdict"], "FAIL", res)


@unittest.skipUnless(pandas, "pandas needed")
class VariadicLimitTests(unittest.TestCase):
    def _repo(self, old_body, new_body):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        _git(root, "init", "-q")
        f = root / "v.py"
        f.write_text(old_body)
        _git(root, "add", "-A")
        _git(root, "commit", "-qm", "b")
        f.write_text(new_body)
        return f

    BODY = ("import pandas as pd\n\ndef rep(df, **maps):\n    for k, m in maps.items():\n"
            "        df[k] = df[k].apply(lambda x: m.get(x, x))\n    return df\n")

    def test_kwargs_mappings_are_built_and_a_difference_is_found(self):
        f = self._repo(self.BODY, self.BODY.replace("m.get(x, x)", "m.get(x)"))
        res = verify_change(str(f), schema="a=int")
        self.assertEqual(res["verdict"], "FAIL", str(res)[:300])

    def test_identical_behaviour_with_variadic_stays_pass(self):
        f = self._repo(self.BODY, self.BODY.replace("m.get(x, x)", "m.get(x, x) if True else 0"))
        res = verify_change(str(f), schema="a=int")
        self.assertEqual(res["verdict"], "PASS", str(res)[:300])

    def test_star_args_cannot_be_built_so_pass_becomes_unsure(self):
        body = "import pandas as pd\n\ndef f(df, *cols):\n    return df[list(cols)] if cols else df\n"
        f = self._repo(body, body.replace("if cols else df", "if len(cols) else df"))
        res = verify_change(str(f), schema="a=int")
        self.assertEqual(res["verdict"], "INCONCLUSIVE", str(res)[:300])
        self.assertIn("*cols", res["reason"])


@unittest.skipUnless(pandas, "pandas needed")
class NonTableFirstParamTests(unittest.TestCase):
    def test_first_parameter_annotated_as_something_else_is_unsure(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "t.py"
            body = "import pandas as pd\n\ndef conv(y: list | None, n: int = 1):\n    return len(y) + %d if y is not None else %d\n"
            f.write_text(body % (0, 0))
            _git(tmp, "init", "-q")
            _git(tmp, "add", "-A")
            _git(tmp, "commit", "-qm", "b")
            f.write_text((body % (0, 0)).replace("len(y) + 0", "len(y)"))
            res = verify_change(str(f), schema="a=int")
            self.assertNotEqual(res["verdict"], "PASS", str(res)[:300])
