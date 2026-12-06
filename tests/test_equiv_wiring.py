"""CLI, MCP and engine wiring for the equivalence check, using a toy adapter (no stack needed)."""
import subprocess

import os
import tempfile
import unittest

from fixwitness.equiv import Table, register
from fixwitness.equiv import adapter as adapter_mod
from fixwitness.equiv.engine import replay_record, verify_change
from fixwitness import cli, mcp_server


class ToyAdapter:
    """A .toy file holds a Python expression over `x`; the table has one int column x."""
    name = "toy"

    def detect(self, path):
        return path.endswith(".toy")

    def load(self, path, side):
        return compile(open(path).read().strip(), path, "eval")

    def make_inputs(self, schema, sample, n):
        from fixwitness.equiv.generate import generate_inputs
        return generate_inputs(schema, sample, n)

    def run(self, artifact, inputs):
        t = inputs[0]
        return Table(["y"], [(None if r[0] is None else eval(artifact, {"x": r[0]}),) for r in t.rows])



class WiringTests(unittest.TestCase):
    def setUp(self):
        self.adapter = ToyAdapter()
        register(self.adapter)
        self.addCleanup(adapter_mod._REGISTRY.remove, self.adapter)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.old = os.getcwd()
        os.chdir(self.tmp.name)
        self.addCleanup(os.chdir, self.old)
        for cmd in (["init", "-q"], ["config", "user.email", "t@t"], ["config", "user.name", "t"]):
            subprocess.run(["git", *cmd], check=True)
        self.write("f.toy", "x + 1")
        subprocess.run(["git", "add", "."], check=True)
        subprocess.run(["git", "commit", "-qm", "a"], check=True)

    def write(self, name, text):
        with open(name, "w") as fh:
            fh.write(text)

    def test_pass_on_equivalent_refactor(self):
        self.write("f.toy", "1 + x")
        r = verify_change("f.toy", schema="x=int")
        self.assertEqual(r["verdict"], "PASS")
        self.assertEqual(r["proof"]["format"], "equiv/1")

    def test_fail_gives_minimal_counterexample(self):
        self.write("f.toy", "x + 1 if x != 7 else 0")
        r = verify_change("f.toy", schema="x=int")
        self.assertEqual(r["verdict"], "FAIL")
        self.assertEqual(r["counterexample"]["input"]["rows"], [[7]])

    def test_inconclusive_without_schema_or_adapter(self):
        self.assertEqual(verify_change("f.toy")["verdict"], "INCONCLUSIVE")
        self.write("g.txt", "hi")
        self.assertIn("no registered adapter", verify_change("g.txt", schema="x=int")["reason"])

    def test_replay_reproduces_and_detects_change(self):
        self.write("f.toy", "1 + x")
        rec = verify_change("f.toy", schema="x=int")["record"]
        self.assertTrue(replay_record(rec)["reproduced"])
        self.write("f.toy", "x + 2")
        self.assertFalse(replay_record(rec)["reproduced"])

    def test_cli_exit_codes_and_record(self):
        self.write("f.toy", "x + 2")
        self.assertEqual(cli.main(["equiv", "f.toy", "--schema", "x=int"]), 1)
        self.assertTrue(os.path.isfile(".fixwitness/equiv-record.json"))
        self.assertEqual(cli.main(["equiv", "f.toy"]), 3)
        self.assertEqual(cli.main(["equiv", "f.toy", "--schema", "x=int", "--before", "f.toy"]), 0)
        self.assertEqual(cli.main(["equiv", "--replay", ".fixwitness/equiv-record.json"]), 0)

    def test_mcp_verify_change(self):
        self.write("f.toy", "x + 2")
        listing = mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        self.assertIn("verify_change", [t["name"] for t in listing["result"]["tools"]])
        resp = mcp_server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                  "params": {"name": "verify_change",
                                             "arguments": {"path": "f.toy", "schema": {"x": "int"}}}})
        self.assertFalse(resp["result"]["isError"])
        self.assertEqual(resp["result"]["structuredContent"]["verdict"], "FAIL")


if __name__ == "__main__":
    unittest.main()


class FunctionPathTests(WiringTests):
    def test_file_colon_function_reaches_the_adapter(self):
        seen = []
        orig = self.adapter.load
        self.adapter.load = lambda path, side: (seen.append((path.rsplit("/", 1)[-1], side)), orig(path.split(":")[0], side))[1]
        self.write("f.toy", "x + 2")
        r = verify_change("f.toy:total", schema="x=int")
        self.assertEqual(r["verdict"], "FAIL")
        self.assertEqual(seen, [("f.toy:total", "before"), ("f.toy:total", "after")])

    def test_split_target(self):
        from fixwitness.equiv.engine import split_target
        self.assertEqual(split_target("a/b.py:fn"), ("a/b.py", ":fn"))
        self.assertEqual(split_target("a/b.py"), ("a/b.py", ""))
        self.assertEqual(split_target("C:\\x\\b.py"), ("C:\\x\\b.py", ""))
        self.assertEqual(split_target("C:/x/b.py"), ("C:/x/b.py", ""))

    def test_missing_file_with_function_suffix_is_an_error(self):
        from fixwitness.equiv.engine import EquivError
        with self.assertRaises(EquivError):
            verify_change("nope.py:fn", schema="x=int")


class PandasFunctionPathTests(unittest.TestCase):
    def test_pandas_file_function(self):
        try:
            import pandas  # noqa: F401
        except ImportError:
            self.skipTest("pandas needed")
        with tempfile.TemporaryDirectory() as tmp:
            old = os.getcwd()
            os.chdir(tmp)
            self.addCleanup(os.chdir, old)
            for cmd in (["init", "-q"], ["config", "user.email", "t@t"], ["config", "user.name", "t"]):
                subprocess.run(["git", *cmd], check=True)
            body = "import pandas as pd\n\ndef total(df):\n    return df.groupby('id', as_index=False)['amount'].%s()\n"
            open("t.py", "w").write(body % "sum")
            subprocess.run(["git", "add", "."], check=True)
            subprocess.run(["git", "commit", "-qm", "a"], check=True)
            open("t.py", "w").write(body % "mean")
            r = verify_change("t.py:total", schema="id=int,amount=float")
            self.assertEqual(r["verdict"], "FAIL", r)


class SchemaHintTests(WiringTests):
    """Reuses the WiringTests fixture (the inherited tests run again, which is harmless)."""
    def test_schema_comment_is_used(self):
        # a trailing comment on a code line is not a header hint: it must be on its own line
        self.write("f.toy", "x + 2  # schema: x=int")
        self.assertEqual(verify_change("f.toy")["verdict"], "INCONCLUSIVE")

    def test_inconclusive_message_says_how_to_fix(self):
        reason = verify_change("f.toy")["reason"]
        for needle in ('--schema "id=int,name=str"', "-- schema:", "--sample"):
            self.assertIn(needle, reason)

    def test_schema_from_comment_parser(self):
        from fixwitness.equiv.engine import schema_from_comment
        self.write("q.sql", "-- Schema: id=int, name=str\nselect 1\n")
        self.assertEqual(schema_from_comment("q.sql"), "id=int, name=str")
        self.write("r.py", "# schema: a=float\n")
        self.assertEqual(schema_from_comment("r.py"), "a=float")
        self.write("s.sql", "select 1 -- schema: a=int\n")
        self.assertIsNone(schema_from_comment("s.sql"))
        self.assertIsNone(schema_from_comment("missing.sql"))


class SqlSchemaCommentTests(unittest.TestCase):
    def test_sql_file_with_schema_comment(self):
        try:
            import duckdb, sqlglot  # noqa: F401
        except ImportError:
            self.skipTest("duckdb and sqlglot needed")
        with tempfile.TemporaryDirectory() as tmp:
            old = os.getcwd()
            os.chdir(tmp)
            self.addCleanup(os.chdir, old)
            for cmd in (["init", "-q"], ["config", "user.email", "t@t"], ["config", "user.name", "t"]):
                subprocess.run(["git", *cmd], check=True)
            open("q.sql", "w").write("-- schema: id=int,name=str\nselect id, upper(name) as n from t\n")
            subprocess.run(["git", "add", "."], check=True)
            subprocess.run(["git", "commit", "-qm", "a"], check=True)
            open("q.sql", "w").write("-- schema: id=int,name=str\nselect id, lower(name) as n from t\n")
            r = verify_change("q.sql")
            self.assertEqual(r["verdict"], "FAIL", r)
