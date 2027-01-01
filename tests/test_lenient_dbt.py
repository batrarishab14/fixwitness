"""--lenient-dbt: env_var placeholders, seed column types translated to DuckDB, identical compiled SQL as a PASS,
and sources with no sample compared on generated inputs. Off by default: errors and messages unchanged."""
import pytest

pytest.importorskip("sqlglot")

import argparse
import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

try:
    import duckdb  # noqa: F401
    import sqlglot  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

from fixwitness import dbtmode, lenient
from fixwitness.config import load_config
from fixwitness.plan import NoCompiledChange, NoSourceSample, PlanError

from test_dbtimpact import M, _manifest


class TestEnvPlaceholders(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, True)
        (self.d / "models").mkdir()
        (self.d / "dbt_project.yml").write_text("name: p\nvars:\n  db: \"{{ env_var('A') }}\"\n", encoding="utf-8")
        (self.d / "models" / "m.sql").write_text(
            "select '{{ env_var(\"B\") }}' as b, '{{ env_var('C', 'x') }}' as c, "
            "'{{ env_var('D', default='y') }}' as d, '{{ env_var('SET') }}' as e", encoding="utf-8")

    def test_only_unset_calls_without_default(self):
        got = dbtmode.env_placeholders(self.d, {"SET": "1"})
        self.assertEqual(got, {"A": dbtmode.LENIENT_PLACEHOLDER, "B": dbtmode.LENIENT_PLACEHOLDER})


@unittest.skipUnless(HAVE, "needs sqlglot")
class TestSeedTypes(unittest.TestCase):
    def test_duckdb_type(self):
        self.assertEqual(dbtmode.duckdb_type("timestamp_ntz"), "TIMESTAMP")
        self.assertEqual(dbtmode.duckdb_type("number(38,0)"), "DECIMAL(38, 0)")

    def test_translate_in_place(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        (d / "dbt_project.yml").write_text(
            "name: p\nseeds:\n  p:\n    s:\n      +column_types:\n        ts: timestamp_ntz  # load time\n"
            "        n: 'number(38,0)'\n        t: varchar\n", encoding="utf-8")
        done = dbtmode.translate_seed_types(d)
        self.assertIn("timestamp_ntz -> TIMESTAMP", done)
        self.assertIn("number(38,0) -> DECIMAL(38, 0)", done)
        text = (d / "dbt_project.yml").read_text(encoding="utf-8")
        self.assertIn("ts: TIMESTAMP  # load time", text)
        self.assertIn("n: 'DECIMAL(38, 0)'", text)
        self.assertIn("t: varchar", text)   # same type in DuckDB: left as written

    def test_nothing_to_translate(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        (d / "dbt_project.yml").write_text("name: p\n", encoding="utf-8")
        self.assertEqual(dbtmode.translate_seed_types(d), [])


class TestOffByDefault(unittest.TestCase):
    def test_config_default_and_override(self):
        self.assertFalse(load_config(None, {}).lenient_dbt)
        self.assertTrue(load_config(None, {"lenient_dbt": True}).lenient_dbt)

    def test_errors_keep_their_messages(self):
        e1 = NoCompiledChange("no dbt model's compiled SQL changed between the two versions", "duckdb")
        self.assertIsInstance(e1, PlanError)
        self.assertEqual(str(e1), "no dbt model's compiled SQL changed between the two versions")
        e2 = NoSourceSample("no sample for the dbt source(s) a.b: x", ({}, {}), ["a.b"])
        self.assertIsInstance(e2, PlanError)
        self.assertEqual(str(e2), "no sample for the dbt source(s) a.b: x")

    def test_cli_flag(self):
        from fixwitness.cli import build_parser
        args = build_parser().parse_args(["check", "x.sql"])
        self.assertFalse(args.lenient_dbt)
        self.assertTrue(build_parser().parse_args(["check", "x.sql", "--lenient-dbt"]).lenient_dbt)


class TestDirect(unittest.TestCase):
    def run_direct(self, exc, **cfg):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        args = argparse.Namespace(out_dir=str(d), json=True)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = lenient.direct(load_config(None, {"lenient_dbt": True, **cfg}), exc, args)
        return code, json.loads(buf.getvalue()) if code is not None else None

    def test_identical_is_pass_with_caveat(self):
        code, res = self.run_direct(NoCompiledChange("no dbt model's compiled SQL changed between the two versions",
                                                     "duckdb"))
        self.assertEqual((code, res["verdict"]), (0, "PASS"))
        self.assertIn("compiled SQL identical", res["reasons"][0])
        self.assertIn("another adapter", res["reasons"][0])

    def test_other_plan_errors_not_handled(self):
        code, _ = self.run_direct(PlanError("something else"))
        self.assertIsNone(code)

    @unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
    def test_generated_inputs_fail_and_pass(self):
        src = {"orders": {"columns": {"id": {"name": "id", "data_type": "integer"},
                                      "amount": {"name": "amount", "data_type": "integer"}}}}
        m0 = _manifest({"o": M('select id, amount * 2 as a from "main"."orders"', ["orders"])}, src)
        m1 = _manifest({"o": M('select id, amount * 3 as a from "main"."orders"', ["orders"])}, src)
        code, res = self.run_direct(NoSourceSample("no sample", (m0, m1), ["src.orders"]))
        self.assertEqual((code, res["verdict"], res["inputs_source"]), (1, "FAIL_DIVERGENCE", "generated"))
        self.assertTrue(any(m.get("replay") for m in res["models"]))
        code, res = self.run_direct(NoSourceSample("no sample", (m0, m0), ["src.orders"]))
        self.assertEqual(res["verdict"], "PASS")
        self.assertTrue(res["reasons"][0].startswith("PASS on generated source inputs (no sample for: src.orders)"))

    @unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
    def test_generated_inputs_inconclusive_keeps_reason_code(self):
        src = {"a": {}, "b": {}}
        q0 = 'select x from "main"."a" join "main"."b" on a.id = b.id'
        q1 = 'select x + 1 as x from "main"."a" join "main"."b" on a.id = b.id'
        m0 = _manifest({"o": M(q0, ["a", "b"])}, src)
        m1 = _manifest({"o": M(q1, ["a", "b"])}, src)
        code, res = self.run_direct(NoSourceSample("no sample", (m0, m1), ["src.a", "src.b"]))
        self.assertEqual((code, res["verdict"], res["reason_code"]), (2, "INCONCLUSIVE", "NEEDS_SCHEMA"))


if __name__ == "__main__":
    unittest.main()
