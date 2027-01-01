"""Regression tests."""

import pytest

pytest.importorskip("sqlglot")

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from test_dbtimpact import HAVE, EV, M, STG1, _manifest  # noqa: E402

from fixwitness import checkedits, dbtimpact  # noqa: E402


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class DeletedModelsNeverSame(unittest.TestCase):
    def test_dbt_impact_unread_deleted_models_differ(self):
        m0 = _manifest({f"rule_{i}": M(STG1, ["events"]) for i in range(48)}, EV)
        m1 = _manifest({}, EV)
        res = dbtimpact.dbt_impact(m0, m1)
        self.assertEqual(res["status"], "DIFFERS")
        self.assertEqual(len(res["models"]), 48)
        self.assertTrue(all(r["role"] == "deleted" and r["status"] == "DIFFERS" for r in res["models"]))
        self.assertIn("no longer built", res["models"][0]["reason"])

    def test_dbt_impact_one_deleted_beside_unchanged(self):
        m0 = _manifest({"keep": M(STG1, ["events"]), "old_mart": M(STG1, ["events"])}, EV)
        m1 = _manifest({"keep": M(STG1, ["events"])}, EV)
        res = dbtimpact.dbt_impact(m0, m1)
        self.assertEqual(res["status"], "DIFFERS")
        self.assertEqual([(r["model"], r["status"]) for r in res["models"]], [("old_mart", "DIFFERS")])

    def test_project_entry_point_unread_deleted_models_differ(self):
        # dbt_impact_projects (what the real-dbt reach harness calls) renders both manifests first; a deleted model must
        # still come back DIFFERS there, including one whose old SQL does not render (placeholder, never dropped)
        from fixwitness import dbtproject
        m0 = _manifest({"keep": M(STG1, ["events"]), "rule_0": M(STG1, ["events"]),
                        "gone": {**M(STG1, ["events"]), "raw_code": "{{ nope("}}, EV)
        m1 = _manifest({"keep": M(STG1, ["events"])}, EV)
        res = dbtproject.dbt_impact_projects(old_manifest=m0, new_manifest=m1, dialect="duckdb")
        self.assertEqual(res["status"], "DIFFERS")
        self.assertEqual(sorted(r["model"] for r in res["models"]), ["gone", "rule_0"])
        self.assertTrue(all(r["status"] == "DIFFERS" and r["role"] == "deleted" for r in res["models"]))

    def test_dbt_impact_added_model_is_listed(self):
        m0 = _manifest({"keep": M(STG1, ["events"])}, EV)
        m1 = _manifest({"keep": M(STG1, ["events"]), "new_mart": M(STG1, ["events"])}, EV)
        res = dbtimpact.dbt_impact(m0, m1)
        self.assertTrue(any("new_mart" in n for n in res["not_checked"]))

    def test_check_edits_unread_deleted_model_differs(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        (d / "schema.sql").write_text("CREATE TABLE raw_orders (id INT, amount DOUBLE);\n")
        (d / "stg_orders.sql").write_text("select id, amount from raw_orders")
        (d / "unused.sql").write_text("select id from raw_orders")
        for a in (["init", "-q"], ["add", "."], ["commit", "-qm", "b"]):
            subprocess.run(["git", "-C", str(d), "-c", "user.email=t@t", "-c", "user.name=t", *a], check=True, capture_output=True)
        (d / "unused.sql").unlink()
        res = checkedits.check_edits(None, str(d), out_dir=None)
        self.assertEqual(res["status"], "DIFFERS")
        self.assertEqual([(r["model"], r["role"], r["status"]) for r in res["models"]], [("unused", "deleted", "DIFFERS")])


if __name__ == "__main__":
    unittest.main()
