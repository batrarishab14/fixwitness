"""check_edits: multi-file edits and what reads the edited models."""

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

from fixwitness import checkedits
from fixwitness.mcp_server import handle

SCHEMA = "CREATE TABLE raw_orders (id INT, customer_id INT, amount DOUBLE, status TEXT);\n"
STG = "select id, customer_id, amount from raw_orders where status = 'paid'"
MART = "select customer_id, sum(amount) as total from stg_orders group by customer_id"


def _repo(files):
    d = Path(tempfile.mkdtemp())
    for n, t in files.items():
        (d / n).write_text(t)
    for a in (["init", "-q"], ["add", "."], ["commit", "-qm", "b"]):
        subprocess.run(["git", "-C", str(d), "-c", "user.email=t@t", "-c", "user.name=t", *a], check=True, capture_output=True)
    return d


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class CheckEdits(unittest.TestCase):
    def setUp(self):
        self.d = _repo({"schema.sql": SCHEMA, "stg_orders.sql": STG, "mart.sql": MART})
        self.addCleanup(shutil.rmtree, self.d, True)

    def run_(self, **kw):
        return checkedits.check_edits(None, str(self.d), out_dir=None, **kw)

    def test_no_change(self):
        self.assertEqual(self.run_()["status"], "SAME")

    def test_change_reaches_reader(self):
        (self.d / "stg_orders.sql").write_text("select id, customer_id, amount from raw_orders where status <> 'x'")
        res = self.run_()
        got = {m["model"]: (m["status"], m["role"]) for m in res["models"]}
        self.assertEqual(res["status"], "DIFFERS")
        self.assertEqual(got["stg_orders"], ("DIFFERS", "edited"))
        self.assertEqual(got["mart"], ("DIFFERS", "downstream"))
        self.assertIn("reads an edited model", checkedits.render(res))

    def test_reader_absorbs_change(self):
        (self.d / "mart.sql").write_text("select distinct customer_id from stg_orders")
        subprocess.run(["git", "-C", str(self.d), "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam", "m"], check=True, capture_output=True)
        (self.d / "stg_orders.sql").write_text("select id, customer_id, amount * 100 as amount from raw_orders where status = 'paid'")
        got = {m["model"]: m["status"] for m in self.run_()["models"]}
        self.assertEqual(got, {"stg_orders": "DIFFERS", "mart": "SAME"})

    def test_two_files_edited_together_cancel(self):
        (self.d / "stg_orders.sql").write_text("select id, customer_id, amount as amt from raw_orders where status = 'paid'")
        (self.d / "mart.sql").write_text("select customer_id, sum(amt) as total from stg_orders group by customer_id")
        got = {m["model"]: m["status"] for m in self.run_()["models"]}
        self.assertEqual(got["mart"], "SAME")

    def test_deleted_model_still_read(self):
        (self.d / "stg_orders.sql").unlink()
        res = self.run_()
        self.assertEqual(res["status"], "DIFFERS")
        self.assertIn("still read by mart", res["models"][0]["reason"])

    def test_new_unused_model_is_not_a_finding(self):
        (self.d / "extra.sql").write_text("select id from raw_orders")
        self.assertEqual(self.run_()["status"], "SAME")

    def test_missing_schema_is_unverified_not_same(self):
        (self.d / "schema.sql").unlink()
        subprocess.run(["git", "-C", str(self.d), "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam", "m"], check=True, capture_output=True)
        (self.d / "stg_orders.sql").write_text("select id, customer_id, amount from raw_orders where status <> 'x'")
        res = self.run_()
        self.assertEqual(res["status"], "UNVERIFIED")

    def test_jinja_is_unverified(self):
        (self.d / "mart.sql").write_text("select * from {{ ref('stg_orders') }}")
        self.assertEqual(self.run_()["status"], "UNVERIFIED")

    def test_not_a_repo(self):
        t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, t, True)
        self.assertEqual(checkedits.check_edits(None, t)["status"], "UNVERIFIED")

    def test_mcp_tool(self):
        (self.d / "stg_orders.sql").write_text("select id, customer_id, amount from raw_orders where status <> 'x'")
        r = handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                    "params": {"name": "check_edits", "arguments": {"root": str(self.d), "proof_dir": str(self.d / "out")}}})
        self.assertEqual(r["result"]["structuredContent"]["status"], "DIFFERS")


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class CteShadowsModelName(unittest.TestCase):
    """dbt style: `with orders as (select * from orders)` reads the model, not itself."""

    def test_cte_named_like_the_model_it_reads(self):
        d = _repo({"schema.sql": SCHEMA, "stg_orders.sql": STG,
                   "mart.sql": "with stg_orders as (select * from stg_orders) select customer_id, sum(amount) t from stg_orders group by customer_id"})
        self.addCleanup(shutil.rmtree, d, True)
        (d / "stg_orders.sql").write_text("select id, customer_id, amount from raw_orders where status <> 'x'")
        res = checkedits.check_edits(None, str(d), out_dir=None)
        got = {m["model"]: m["status"] for m in res["models"]}
        self.assertEqual(got, {"stg_orders": "DIFFERS", "mart": "DIFFERS"})
