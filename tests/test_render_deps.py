"""Tests for missing dbt render dependencies and dbt executable lookup."""
import builtins
import contextlib
import importlib.util
import os
import shlex
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    import yaml  # noqa: F401
    HAVE_YAML = True
except ImportError:
    HAVE_YAML = False

from fixwitness import doctor
from fixwitness.dbtrender import Project, RenderError, _make_env, run_dbt_parse
from fixwitness.standalone import verify_sql


@contextlib.contextmanager
def _block_imports(*names: str):
    """Make importing any of `names` (or their submodules) raise ImportError."""
    real_import = builtins.__import__
    real_find_spec = importlib.util.find_spec

    def _matches(mod_name: str) -> bool:
        return any(mod_name == n or mod_name.startswith(n + ".") for n in names)

    saved = {k: sys.modules.pop(k) for k in list(sys.modules) if _matches(k)}

    def fake_import(name, *args, **kwargs):
        if _matches(name):
            raise ImportError(f"blocked import: {name}")
        return real_import(name, *args, **kwargs)

    def fake_find_spec(name, *args, **kwargs):
        if _matches(name):
            return None
        return real_find_spec(name, *args, **kwargs)

    with mock.patch("builtins.__import__", fake_import), \
         mock.patch("importlib.util.find_spec", fake_find_spec):
        try:
            yield
        finally:
            for k in list(sys.modules):
                if _matches(k):
                    sys.modules.pop(k, None)
            sys.modules.update(saved)


class RenderDepsTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / "dbt_project.yml").write_text("name: shop\nvars:\n  min_qty: 1\n", encoding="utf-8")

    def test_project_load_missing_yaml(self):
        with _block_imports("yaml"):
            with self.assertRaises(RenderError) as ctx:
                Project(self.root)
        msg = str(ctx.exception)
        self.assertIn("pip install 'fixwitness-data[dbt-render]'", msg)
        self.assertIn("pyyaml", msg)
        self.assertNotIn("cannot be read", msg)

    def test_make_env_missing_jinja2(self):
        proj = Project(None)
        with _block_imports("jinja2"):
            with self.assertRaises(RenderError) as ctx:
                _make_env(proj)
        msg = str(ctx.exception)
        self.assertIn("pip install 'fixwitness-data[dbt-render]'", msg)
        self.assertIn("jinja2", msg)
        self.assertNotIn("cannot be read", msg)

    @unittest.skipUnless(HAVE_YAML, "needs pyyaml")
    def test_broken_dbt_project_yml_still_says_cannot_be_read(self):
        (self.root / "dbt_project.yml").write_text("name: shop\n\tvars:\n\t\tmin_qty: 1\n", encoding="utf-8")
        with self.assertRaises(RenderError) as ctx:
            Project(self.root)
        msg = str(ctx.exception)
        self.assertIn("cannot be read", msg)
        self.assertNotIn("pip install", msg)

    def test_verify_sql_missing_yaml_reports_missing_dependency(self):
        old_sql = "select {{ my_unknown_macro(a) }} from {{ ref('orders') }} where a > 0"
        new_sql = "select {{ my_unknown_macro(a) }} from {{ ref('orders') }} where a >= 1"
        with _block_imports("yaml"):
            res = verify_sql(old_sql, new_sql, project_old=str(self.root), model_name="orders")
        self.assertEqual(res["verdict"], "unverified")
        self.assertEqual(res["status"], "UNSURE")
        self.assertTrue(res["detail"].startswith("nothing was run:"))
        self.assertIn("pip install 'fixwitness-data[dbt-render]'", res["detail"])
        render_blockers = [b for b in res["blockers"] if b.get("stage") == "render"]
        self.assertEqual(len(render_blockers), 1)
        self.assertEqual(render_blockers[0].get("kind"), "missing_dependency")
        self.assertTrue(render_blockers[0].get("fix", "").startswith("pip install"))

    def test_run_dbt_parse_missing_dbt(self):
        empty_dir = self.root / "empty_bin"
        empty_dir.mkdir()
        fake_py = str(empty_dir / "python")
        with mock.patch.object(sys, "executable", fake_py), \
             mock.patch.dict(os.environ, {"PATH": ""}):
            with self.assertRaises(RenderError) as ctx:
                run_dbt_parse(self.root)
        msg = str(ctx.exception)
        self.assertIn("pip install 'fixwitness-data[dbt]'", msg)
        self.assertNotIn("not on PATH", msg)

    @unittest.skipIf(os.name == "nt", "POSIX executable script test")
    def test_run_dbt_parse_prefers_dbt_next_to_sys_executable(self):
        real_py = sys.executable
        bin_dir = self.root / "venv_bin"
        bin_dir.mkdir()
        other_dir = self.root / "other_bin"
        other_dir.mkdir()
        stamp = self.root / "venv_ran.txt"
        other_stamp = self.root / "other_ran.txt"
        fake_dbt = bin_dir / "dbt"
        fake_dbt.write_text(
            "#!/bin/sh\n"
            f"exec {shlex.quote(real_py)} - \"$@\" <<'PYEOF'\n"
            "import json, pathlib, sys\n"
            "args = sys.argv[1:]\n"
            "target = pathlib.Path(args[args.index('--target-path') + 1])\n"
            "data = {'nodes': {}, 'sources': {}, 'exposures': {}, 'metrics': {}, "
            "'groups': {}, 'semantic_models': {}, 'saved_queries': {}, 'macros': {}, "
            "'metadata': {'dbt_schema_version': 'https://schemas.getdbt.com/dbt/manifest/v12.json'}}\n"
            "(target / 'manifest.json').write_text(json.dumps(data), encoding='utf-8')\n"
            f"pathlib.Path({str(stamp)!r}).write_text(' '.join(args), encoding='utf-8')\n"
            "PYEOF\n",
            encoding="utf-8",
        )
        fake_dbt.chmod(0o755)
        decoy_dbt = other_dir / "dbt"
        decoy_dbt.write_text(
            f"#!/bin/sh\necho wrong > {shlex.quote(str(other_stamp))}\nexit 1\n",
            encoding="utf-8",
        )
        decoy_dbt.chmod(0o755)
        with mock.patch.object(sys, "executable", str(bin_dir / "python")), \
             mock.patch.dict(os.environ, {"PATH": str(other_dir)}):
            graph = run_dbt_parse(self.root)
        self.assertIsInstance(graph, dict)
        self.assertTrue(stamp.is_file())
        self.assertFalse(other_stamp.exists())
        self.assertIn("--target-path", stamp.read_text(encoding="utf-8"))

    def test_doctor_flags_missing_yaml_in_dbt_repo(self):
        with _block_imports("yaml"):
            items = doctor.checks(self.root)
        matches = [it for it in items if "dbt render step (jinja2, pyyaml, dbt)" in it["what"]]
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["status"], doctor.MISSING)
        self.assertEqual(matches[0]["fix"], "pip install 'fixwitness-data[dbt-render]'")
        plain = self.root / "not_dbt"
        plain.mkdir()
        with _block_imports("yaml"):
            plain_items = doctor.checks(plain)
        self.assertFalse(any("dbt render step" in it["what"] for it in plain_items))


if __name__ == "__main__":
    unittest.main()
