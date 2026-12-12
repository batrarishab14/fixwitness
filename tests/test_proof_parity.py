"""The additive `envelope` on every proof, identical across CLI and MCP (and the Action, which runs the CLI),
and `fixwitness replay` for every proof format."""
import contextlib
import io
import json
import os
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

from fixwitness import cli, mcp_server
from fixwitness.proofenvelope import ENVELOPE_KEYS, ENVELOPE_VERSION, PARITY_KEYS, add, build, dispatch_replay, normalize_verdict


def _git(cwd, *a):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=cwd, check=True, capture_output=True)


def _cli(argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        rc = cli.main(argv)
    return rc, out.getvalue()


def _mcp(name, args):
    resp = mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                              "params": {"name": name, "arguments": args}})
    return resp["result"]


class EnvelopeUnitTest(unittest.TestCase):
    def test_add_changes_nothing_but_one_key(self):
        rec = {"verdict": "REVIEW", "status": "X", "digest": "d", "proof_id": "p" * 64, "reasons": ["a"]}
        out = add(rec)
        self.assertEqual({k: v for k, v in out.items() if k != "envelope"}, rec)
        self.assertEqual(set(out["envelope"]), set(ENVELOPE_KEYS))
        self.assertEqual(out["envelope"]["schema_version"], ENVELOPE_VERSION)
        self.assertEqual(out["envelope"]["verdict"], "REVIEW")
        self.assertEqual(out["envelope"]["digest"], "p" * 64)
        self.assertNotIn("envelope", rec)  # the input is not mutated

    def test_unknown_verdict_is_inconclusive_never_pass(self):
        for raw in (None, "", "UNVERIFIED", "ERROR", "unsure", "banana"):
            self.assertEqual(normalize_verdict(raw), "INCONCLUSIVE")
        self.assertEqual(normalize_verdict("equivalent"), "PASS")
        self.assertEqual(normalize_verdict("different"), "FAIL")
        self.assertEqual(build({"status": "ORDER_DIVERGENCE", "verdict": "equivalent"})["verdict"], "FAIL")

    def test_dispatch_rejects_a_non_proof(self):
        res = dispatch_replay({"hello": 1})
        self.assertFalse(res["reproduced"])


@unittest.skipUnless(HAVE, "duckdb and sqlglot needed")
class ParityTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cwd = os.getcwd()
        self.addCleanup(os.chdir, self.cwd)

    def _repo(self, new_sql):
        r = self.root / "repo"
        r.mkdir()
        (r / "schema.sql").write_text("CREATE TABLE orders (id INT, amount INT);\n", encoding="utf-8")
        (r / "orders.csv").write_text("id,amount\n1,10\n2,\n", encoding="utf-8")
        (r / "query.sql").write_text("SELECT id, COALESCE(amount, 0) AS total FROM orders\n", encoding="utf-8")
        _git(r, "init", "-q")
        _git(r, "add", ".")
        _git(r, "commit", "-qm", "base")
        (r / "query.sql").write_text(new_sql, encoding="utf-8")
        os.chdir(r)
        return r

    def test_equiv_cli_and_mcp_share_the_envelope_and_replay(self):
        r = self._repo("SELECT id, amount AS total FROM orders\n")
        rc, _ = _cli(["equiv", "query.sql", "--schema", "id=int,amount=int", "--out-dir", "eq_cli"])
        self.assertEqual(rc, 1)
        cli_rec = json.loads((r / "eq_cli" / "equiv-record.json").read_text())
        res = _mcp("verify_change", {"path": "query.sql", "schema": {"id": "int", "amount": "int"},
                                     "proof_dir": str(r / "eq_mcp")})
        mcp_rec = json.loads((r / "eq_mcp" / "equiv-record.json").read_text())
        self.assertEqual(res["structuredContent"]["envelope"], mcp_rec["envelope"])
        self.assertEqual(cli_rec["envelope"]["tool"], "cli")
        self.assertEqual(mcp_rec["envelope"]["tool"], "mcp")
        for k in PARITY_KEYS:
            if k in ("replay",):
                continue  # names the file it was written to
            self.assertEqual(cli_rec["envelope"][k], mcp_rec["envelope"][k], k)
        self.assertEqual(cli_rec["envelope"]["verdict"], "FAIL")
        self.assertEqual(cli_rec["envelope"]["status"], "FAIL_DIVERGENCE")
        # the tool's own keys are untouched
        self.assertEqual(cli_rec["verdict"], "FAIL")
        self.assertEqual(cli_rec["status"], "FAIL_DIVERGENCE")
        # replay through the CLI and the MCP tool
        rc, out = _cli(["replay", "eq_cli/equiv-record.json"])
        self.assertEqual(rc, 0, out)
        self.assertIn("REPRODUCED", out)
        rep = _mcp("replay_proof", {"proof_path": str(r / "eq_mcp" / "equiv-record.json")})
        self.assertTrue(rep["structuredContent"]["reproduced"])

    def test_check_cli_and_mcp_prove_fix_share_the_envelope(self):
        r = self._repo("SELECT id, IFNULL(amount, 0) AS total FROM orders\n")
        rc, _ = _cli(["check", "query.sql", "--table", "orders=orders.csv", "--out-dir", "out_cli", "--no-attacks"])
        cli_proof = json.loads((r / "out_cli" / "proof.json").read_text())
        res = _mcp("prove_fix", {"path": "query.sql", "tables": {"orders": str(r / "orders.csv")},
                                 "proof_dir": str(r / "out_mcp"), "attacks": False})
        mcp_proof = json.loads((r / "out_mcp" / "proof.json").read_text())
        for k in ("schema_version", "status", "verdict", "digest"):
            self.assertEqual(cli_proof["envelope"][k], mcp_proof["envelope"][k], k)
        self.assertEqual(cli_proof["envelope"]["digest"], cli_proof["proof_id"])
        self.assertEqual(res["structuredContent"]["envelope"], mcp_proof["envelope"])
        self.assertEqual(cli_proof["envelope"]["verdict"], cli_proof["verdict"])  # core verdict unchanged
        # core replay still works with the extra key present
        rc, out = _cli(["replay", "out_cli/proof.json"])
        self.assertEqual(rc, 0, out)

    def test_sql_equiv_proof_file_has_envelope_and_replays(self):
        r = self.root
        (r / "s.sql").write_text("CREATE TABLE t (id INT);\n", encoding="utf-8")
        (r / "a.sql").write_text("SELECT id FROM t\n", encoding="utf-8")
        (r / "b.sql").write_text("SELECT id FROM t\n", encoding="utf-8")
        rc, _ = _cli(["sql-equiv", str(r / "a.sql"), str(r / "b.sql"), "--schema", str(r / "s.sql"),
                      "--proof", str(r / "p.json")])
        self.assertEqual(rc, 0)
        rec = json.loads((r / "p.json").read_text())
        self.assertEqual(rec["envelope"]["verdict"], "PASS")
        self.assertEqual(rec["verdict"], "equivalent")  # original key unchanged
        rc, out = _cli(["replay", str(r / "p.json")])
        self.assertEqual(rc, 0, out)
        self.assertIn("REPRODUCED", out)
        rc, _ = _cli(["sql-equiv", "--replay", str(r / "p.json")])
        self.assertEqual(rc, 0)

    def test_check_edit_cli_and_mcp_agree(self):
        r = self._repo("SELECT id, amount AS total FROM orders\n")
        from fixwitness import checkedit
        a = checkedit.check_edit("query.sql", "HEAD", None, "schema.sql", None, False, 50, 1337, str(r / "ce1"))
        b = _mcp("check_edit", {"path": "query.sql", "schema": "schema.sql", "max_cases": 50,
                                "proof_dir": str(r / "ce2")})["structuredContent"]
        self.assertEqual(a["envelope"]["verdict"], "FAIL")
        for k in ("schema_version", "status", "verdict", "target", "digest"):
            self.assertEqual(a["envelope"][k], b["envelope"][k], k)
        saved = json.loads((r / "ce1" / "check-edit-sql-equiv.json").read_text())
        self.assertIn("envelope", saved)

    def test_whole_change_summary_has_envelope(self):
        r = self._repo("SELECT id, IFNULL(amount, 0) AS total FROM orders\n")
        (r / "other.sql").write_text("SELECT 1 AS x\n", encoding="utf-8")
        _cli(["check", "--table", "orders=orders.csv", "--out-dir", "w", "--no-attacks"])
        sj = r / "w" / "summary.json"
        if sj.is_file():
            data = json.loads(sj.read_text())
            self.assertIn("envelope", data)
            self.assertEqual(data["envelope"]["verdict"], normalize_verdict(data["verdict"]))


if __name__ == "__main__":
    unittest.main()
