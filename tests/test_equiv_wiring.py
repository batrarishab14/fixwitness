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
