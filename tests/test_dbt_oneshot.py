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


class RunRenderedTests(unittest.TestCase):
    """A model that branches on flags.WHICH is checked on the SQL `dbt run` rendered, not refused."""

    def _sides(self, t):
        for side, text in (("a", "{% if execute %}x{% endif %}"),
                           ("b", "{% if execute and flags.WHICH in ('run',) %}x{% endif %}")):
            (Path(t) / side / "models").mkdir(parents=True)
            (Path(t) / side / "models" / "m.sql").write_text(text)
        return Path(t) / "a", Path(t) / "b"

    def test_run_rendered_side_is_comparable(self):
        from types import SimpleNamespace
        from fixwitness import plan
        with tempfile.TemporaryDirectory() as t:
            a, b = self._sides(t)
            g0 = SimpleNamespace(paths={"m": "models/m.sql"}, run_rendered=set())
            g1 = SimpleNamespace(paths={"m": "models/m.sql"}, run_rendered={"m"})
            plan._refuse_command_dependent(g0, g1, (a, b), ["m"])  # the flags.WHICH side has its run SQL: fine
            with self.assertRaises(plan.PlanError):  # the flags.WHICH side still has compile SQL: refused
                plan._refuse_command_dependent(g1, g0, (a, b), ["m"])

    def test_manifest_takes_the_run_sql_of_flags_which_models_only(self):
        import json
        from fixwitness import dbtmode
        def node(name, raw, code, mat="table"):
            return {"resource_type": "model", "name": name, "raw_code": raw, "compiled_code": code,
                    "config": {"materialized": mat}, "original_file_path": f"models/{name}.sql",
                    "depends_on": {"nodes": []}}
        with tempfile.TemporaryDirectory() as t:
            run = Path(t) / "run.json"
            run.write_text(json.dumps({"metadata": {"adapter_type": "duckdb"}, "nodes": {
                "model.p.w": node("w", "{% if flags.WHICH == 'run' %}1{% else %}2{% endif %}", "select 1"),
                "model.p.e": node("e", "{{ flags.WHICH }}", "select 'run'", mat="ephemeral"),
                "model.p.plain": node("plain", "select 3", "select 3 -- run")}}))
            got = dbtmode._command_dependent_sql(run)
            self.assertEqual(got, {"model.p.w": "select 1"})  # ephemeral and plain models are left as compiled
            comp = Path(t) / "manifest.json"
            comp.write_text(json.dumps({"metadata": {"adapter_type": "duckdb"}, "nodes": {
                "model.p.w": node("w", "{% if flags.WHICH == 'run' %}1{% else %}2{% endif %}", "select 2"),
                "model.p.plain": node("plain", "select 3", "select 3")}}))
            notes = []
            dbtmode._use_run_sql(comp, got, "p", notes)
            g = dbtmode.read_manifest(comp, None)
            self.assertEqual(g.models, {"w": "select 1", "plain": "select 3"})
            self.assertEqual(g.run_rendered, {"w"})
            self.assertTrue(any("flags.WHICH" in n for n in notes))
            self.assertEqual(dbtmode._command_dependent_sql(Path(t) / "missing.json"), {})
