"""One-command run on dbt repos: dbt next to the venv's Python, models left out of a compile, no-input wording."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fixwitness import dbtmode


class DbtExeTests(unittest.TestCase):
    def _python(self, tmp, with_dbt):
        py = Path(tmp) / "bin" / "python"
        py.parent.mkdir()
        py.write_text("")
        if with_dbt:
            (py.parent / "dbt").write_text("#!/bin/sh\n")
        return py

    def test_found_next_to_python_when_not_on_path(self):
        with tempfile.TemporaryDirectory() as t:
            py = self._python(t, True)
            with mock.patch.object(sys, "executable", str(py)), mock.patch.dict(os.environ, {"PATH": str(Path(t) / "none")}):
                self.assertEqual(dbtmode.dbt_exe(), str(py.parent / "dbt"))

    def test_none_when_missing(self):
        with tempfile.TemporaryDirectory() as t:
            py = self._python(t, False)
            with mock.patch.object(sys, "executable", str(py)), mock.patch.dict(os.environ, {"PATH": str(Path(t) / "none")}):
                self.assertIsNone(dbtmode.dbt_exe())


class ManifestTests(unittest.TestCase):
    def _manifest(self, tmp, compiled):
        nodes = {f"model.p.{n}": {"resource_type": "model", "name": n, "compiled_code": c,
                                  "config": {"materialized": "table"}, "original_file_path": f"models/{n}.sql",
                                  "depends_on": {"nodes": []}, "package_name": "p"} for n, c in compiled.items()}
        path = Path(tmp) / "manifest.json"
        path.write_text(json.dumps({"nodes": nodes, "sources": {}, "metadata": {"project_name": "p", "adapter_type": "duckdb"}}))
        return path

    def test_model_left_out_of_compile_is_skipped_not_fatal(self):
        with tempfile.TemporaryDirectory() as t:
            g = dbtmode.read_manifest(self._manifest(t, {"a": "select 1 as x", "b": None}), None)
            self.assertIn("a", g.models)
            self.assertNotIn("b", g.models)
            self.assertTrue(any(s.startswith("b ") for s in g.skipped))

    def test_parse_only_manifest_still_raises(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaises(dbtmode.DbtError):
                dbtmode.read_manifest(self._manifest(t, {"a": None}), None)


if __name__ == "__main__":
    unittest.main()


class CommandDependentTests(unittest.TestCase):
    def test_change_to_flags_which_is_not_checked(self):
        from types import SimpleNamespace
        from fixwitness import plan
        with tempfile.TemporaryDirectory() as t:
            for side, text in (("a", "{% if execute %}x{% endif %}"), ("b", "{% if execute and flags.WHICH in ('run',) %}x{% endif %}")):
                (Path(t) / side / "models").mkdir(parents=True)
                (Path(t) / side / "models" / "m.sql").write_text(text)
            g = SimpleNamespace(paths={"m": "models/m.sql"})
            with self.assertRaises(plan.PlanError) as cm:
                plan._refuse_command_dependent(g, g, (Path(t) / "a", Path(t) / "b"), ["m"])
            self.assertIn("flags.WHICH", str(cm.exception))
            plan._refuse_command_dependent(g, g, (Path(t) / "a", Path(t) / "a"), ["m"])  # unchanged: fine
