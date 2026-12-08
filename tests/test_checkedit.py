"""check_edit: SAME / DIFFERS / UNVERIFIED, from the CLI function, the MCP tool and the shipped example."""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

try:
    import duckdb  # noqa: F401
    import sqlglot  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

from fixwitness import checkedit
from fixwitness.mcp_server import handle

EX = Path(__file__).resolve().parent.parent / "examples" / "agent_edit"


def _repo(files: dict[str, str]) -> Path:
    d = Path(tempfile.mkdtemp())
    for name, text in files.items():
        (d / name).write_text(text, encoding="utf-8")
    git = ["git", "-C", str(d), "-c", "user.email=t@t", "-c", "user.name=t"]
    subprocess.run(["git", "-C", str(d), "init", "-q"], check=True)
    subprocess.run(git + ["add", "."], check=True)
    subprocess.run(git + ["commit", "-qm", "base"], check=True)
    return d


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class CheckEditSql(unittest.TestCase):
    def setUp(self):
        self.d = _repo({"q.sql": (EX / "old.sql").read_text(), "schema.sql": (EX / "schema.sql").read_text()})
        self.addCleanup(shutil.rmtree, self.d, True)

    def _edit(self, name):
        (self.d / "q.sql").write_text((EX / name).read_text())
        return checkedit.check_edit(str(self.d / "q.sql"), out_dir=str(self.d / "out"))

    def test_wrong_agent_edit_differs_with_smallest_input(self):
        r = self._edit("wrong_edit.sql")
        self.assertEqual(r["status"], "DIFFERS")
        self.assertIn("orders", r["input_tables"])
        self.assertIn("1 rows vs 0 rows", r["reason"])
        text = checkedit.render(r)
        self.assertIn("Smallest input", text)
        self.assertIn("Replay:", text)
        self.assertTrue(Path(r["record_path"]).is_file())

    def test_correct_edit_is_same_and_says_not_a_proof(self):
        r = self._edit("correct_edit.sql")
        self.assertEqual(r["status"], "SAME", r)
        self.assertIn("not a formal proof", checkedit.render(r) if not r["proved"] else "not a formal proof")

    def test_unchanged_file_is_same(self):
        r = checkedit.check_edit(str(self.d / "q.sql"), out_dir=str(self.d / "out"))
        self.assertEqual(r["status"], "SAME")

    def test_replay_record_reproduces(self):
        r = self._edit("wrong_edit.sql")
        from fixwitness import sqlequiv
        ok, _ = sqlequiv.replay_proof(json.loads(Path(r["record_path"]).read_text()))
        self.assertTrue(ok)

    def test_mcp_tool(self):
        (self.d / "q.sql").write_text((EX / "wrong_edit.sql").read_text())
        resp = handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": "check_edit", "arguments": {"path": str(self.d / "q.sql"),
                                                                       "proof_dir": str(self.d / "out")}}})
        res = resp["result"]
        self.assertEqual(res["structuredContent"]["status"], "DIFFERS")
        self.assertIn("DIFFERS", res["content"][0]["text"])

    def test_tool_is_listed(self):
        resp = handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        self.assertIn("check_edit", [t["name"] for t in resp["result"]["tools"]])


try:
    import pandas  # noqa: F401
    HAVE_PD = True
except ImportError:
    HAVE_PD = False


@unittest.skipUnless(HAVE_PD, "needs pandas")
class CheckEditPandas(unittest.TestCase):
    OLD = "import pandas as pd\n\ndef top(df):\n    return df.nlargest(3, 'v')\n"
    NEW = "import pandas as pd\n\ndef top(df):\n    return df.sort_values('v', ascending=False).head(3)\n"

    def test_pandas_function_is_checked(self):
        d = _repo({"t.py": self.OLD})
        self.addCleanup(shutil.rmtree, d, True)
        (d / "t.py").write_text(self.NEW)
        r = checkedit.check_edit(f"{d}/t.py:top", schema="k=str,v=float", out_dir=str(d / "out"))
        self.assertIn(r["status"], ("SAME", "DIFFERS"), r)
        self.assertIn("record_path", r)

    def test_pandas_without_schema_is_unverified_with_fix(self):
        d = _repo({"t.py": self.OLD})
        self.addCleanup(shutil.rmtree, d, True)
        (d / "t.py").write_text(self.NEW)
        r = checkedit.check_edit(f"{d}/t.py:top", out_dir=str(d / "out"))
        self.assertEqual(r["status"], "UNVERIFIED")


class CheckEditUnverified(unittest.TestCase):
    def test_no_schema_multi_table(self):
        d = _repo({"q.sql": "select a from t join u on t.id = u.id"})
        self.addCleanup(shutil.rmtree, d, True)
        (d / "q.sql").write_text("select a from t join u on t.id = u.id where a > 1")
        r = checkedit.check_edit(str(d / "q.sql"), out_dir=str(d / "out"))
        self.assertEqual(r["status"], "UNVERIFIED")
        self.assertIn("schema", r["fix"])
        self.assertIn("do not treat this as a pass", checkedit.render(r))

    def test_jinja_model_is_not_guessed(self):
        d = _repo({"m.sql": "select * from {{ ref('a') }}"})
        self.addCleanup(shutil.rmtree, d, True)
        (d / "m.sql").write_text("select id from {{ ref('a') }}")
        r = checkedit.check_edit(str(d / "m.sql"), out_dir=str(d / "out"))
        self.assertEqual(r["status"], "UNVERIFIED")
        self.assertIn("Jinja", r["reason"])

    def test_not_in_git(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        (d / "q.sql").write_text("select 1")
        self.assertEqual(checkedit.check_edit(str(d / "q.sql"))["status"], "UNVERIFIED")

    def test_missing_file_and_unsupported_type(self):
        self.assertEqual(checkedit.check_edit("/nonexistent/x.sql")["status"], "UNVERIFIED")
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        (d / "a.txt").write_text("x")
        self.assertEqual(checkedit.check_edit(str(d / "a.txt"))["status"], "UNVERIFIED")


if __name__ == "__main__":
    unittest.main()
