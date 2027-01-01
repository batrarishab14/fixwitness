"""dbt-impact --planner, alone and together with --warehouse-rules, in one command.

Before this, --planner existed only on `sql-equiv` and --warehouse-rules only on dbt-impact, so a user could not turn
both on for the same check. These tests pin: each flag works alone, both work together, the planner reaches the input
generator, flag off is byte-identical to before, and `fixwitness dbt-impact` is a real subcommand."""

import pytest

pytest.importorskip("sqlglot")

import contextlib
import io
import json
import unittest
from unittest import mock

try:
    import duckdb  # noqa: F401
    import sqlglot  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

from fixwitness import dbtimpact, sqlequiv

from tests.test_dbtimpact import M, _manifest

EV = {"events": {"relation_name": '"db"."sch"."events"'}}
# BigQuery raises on a zero divisor: without --warehouse-rules this declines (DIALECT); with it, the edit that turns the
# error into NULL is a real difference.
BQ_OLD = 'select user_id, amount / qty as r from "db"."sch"."events"'
BQ_NEW = 'select user_id, amount / nullif(qty, 0) as r from "db"."sch"."events"'
BQ_SAME = 'select user_id, (amount) / qty as r from "db"."sch"."events"'
DUCK_OLD = 'select user_id, amount from "main"."events" where amount > 0'
DUCK_NEW = 'select user_id, amount from "main"."events" where amount >= 0'


def _bq(sql):
    return _manifest({"stg": M(sql, ["events"])}, EV, adapter="bigquery")


def _duck(sql):
    return _manifest({"stg": M(sql, ["events"])}, {"events": {}})


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class TestOneCommand(unittest.TestCase):
    def spy(self):
        """Wrap check_equivalence and record the planner argument of every call."""
        seen: list[bool] = []
        real = sqlequiv.check_equivalence

        def wrapped(*a, **k):
            seen.append(bool(k.get("planner", False)))
            return real(*a, **k)
        return seen, mock.patch.object(sqlequiv, "check_equivalence", wrapped)

    def test_planner_alone_reaches_the_input_generator(self):
        seen, patch = self.spy()
        with patch:
            res = dbtimpact.dbt_impact(_duck(DUCK_OLD), _duck(DUCK_NEW), planner=True)
        self.assertEqual(res["models"][0]["status"], "DIFFERS")
        self.assertTrue(seen and all(seen))

    def test_flag_off_does_not_use_planner_and_is_unchanged(self):
        seen, patch = self.spy()
        with patch:
            off = dbtimpact.dbt_impact(_duck(DUCK_OLD), _duck(DUCK_NEW))
        self.assertTrue(seen and not any(seen))
        self.assertEqual(off, dbtimpact.dbt_impact(_duck(DUCK_OLD), _duck(DUCK_NEW), planner=False))
        self.assertNotIn("planner", json.dumps(off))

    def test_warehouse_rules_alone_still_works(self):
        plain = dbtimpact.dbt_impact(_bq(BQ_OLD), _bq(BQ_NEW))
        self.assertEqual(plain["models"][0]["reason_code"], "DIALECT")
        wh = dbtimpact.dbt_impact(_bq(BQ_OLD), _bq(BQ_NEW), warehouse_rules=True)
        self.assertEqual(wh["models"][0]["status"], "DIFFERS")
        self.assertIn("warehouse_rules", wh["models"][0])

    def test_both_together(self):
        seen, patch = self.spy()
        with patch:
            both = dbtimpact.dbt_impact(_bq(BQ_OLD), _bq(BQ_NEW), warehouse_rules=True, planner=True)
        row = both["models"][0]
        self.assertEqual(row["status"], "DIFFERS")
        self.assertIn("bigquery rules emulated", row["warehouse_rules"])
        self.assertTrue(seen and all(seen))   # every run, including the reversed-ties run, used the planner

    def test_both_together_same_edit_stays_same(self):
        both = dbtimpact.dbt_impact(_bq(BQ_OLD), _bq(BQ_SAME),
                                    warehouse_rules=True, planner=True)
        self.assertEqual(both["models"][0]["status"], "SAME")

    def test_planner_reads_extended_constraints_from_schema(self):
        from fixwitness import constraints
        seen: list[bool] = []
        real = constraints.parse_constraints

        def wrapped(text, dialect=None, extended=False):
            seen.append(extended)
            return real(text, dialect, extended)
        ddl = "CREATE TABLE events (user_id INTEGER PRIMARY KEY, amount INTEGER CHECK (amount >= 0));"
        with mock.patch.object(constraints, "parse_constraints", wrapped):
            dbtimpact.dbt_impact(_duck(DUCK_OLD), _duck(DUCK_NEW), schema_text=ddl, planner=True)
            dbtimpact.dbt_impact(_duck(DUCK_OLD), _duck(DUCK_NEW), schema_text=ddl)
        self.assertEqual(seen, [True, False])

    def test_cli_both_flags_in_one_command(self):
        import tempfile
        from pathlib import Path
        d = Path(tempfile.mkdtemp())
        (d / "old.json").write_text(json.dumps(_bq(BQ_OLD)))
        (d / "new.json").write_text(json.dumps(_bq(BQ_NEW)))
        from fixwitness import cli
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.main(["dbt-impact", "--base-manifest", str(d / "old.json"), "--manifest", str(d / "new.json"),
                      "--planner", "--warehouse-rules", "--json"])
        res = json.loads(out.getvalue())
        self.assertEqual(res["models"][0]["status"], "DIFFERS")
        self.assertIn("warehouse_rules", res["models"][0])

    def test_projects_entry_point_passes_planner(self):
        from fixwitness import dbtproject
        got = {}

        def fake(*a, **k):
            got.update(k)
            return {"status": "SAME", "models": []}
        with mock.patch.object(dbtimpact, "dbt_impact", fake), \
                mock.patch.object(dbtproject, "detect_project_adapter", lambda *a: "duckdb"), \
                mock.patch.object(dbtproject, "_render_manifest_models", lambda *a: ({}, {}, [])):
            dbtproject.dbt_impact_projects(old_manifest={"nodes": {}}, new_manifest={"nodes": {}},
                                           warehouse_rules=True, planner=True)
        self.assertEqual((got.get("planner"), got.get("warehouse_rules")), (True, True))


if __name__ == "__main__":
    unittest.main()
