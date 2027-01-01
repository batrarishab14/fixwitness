"""Regression tests."""
import unittest

import pytest


class ReproDecimalScale(unittest.TestCase):
    @pytest.mark.needs("duckdb")
    def test_diff_shows_rows_when_decimal_scale_differs(self):
        import duckdb
        from fixwitness.standalone import repro_sql
        con = duckdb.connect()
        # the underlying engine behaviour this guards against
        con.execute("CREATE VIEW a AS SELECT 22.98::DECIMAL(38,2) AS x")
        con.execute("CREATE VIEW b AS SELECT 23::DECIMAL(38,0) AS x")
        if con.execute("SELECT * FROM a EXCEPT ALL SELECT * FROM b").fetchall():
            self.skipTest("this DuckDB version no longer has the DECIMAL EXCEPT problem")
        rec = {"status": "FAIL_DIVERGENCE", "schema": {"t": {"id": "int"}},
               "counterexample": {"label": "x", "tables": {"t": "id\n1\n"}, "old_result": "x\n22.98\n", "new_result": "x\n23\n"},
               "old": {"sql": "SELECT CAST(22.98 AS DECIMAL(38,2)) AS x FROM t", "dialect": "duckdb"},
               "new": {"sql": "SELECT CAST(23 AS DECIMAL(38,0)) AS x FROM t", "dialect": "duckdb"}}
        script = repro_sql(rec)
        con2 = duckdb.connect()
        stmts = [x for x in script.split("\n") if x and not x.startswith("--")]
        for line in stmts:
            if line.startswith("SELECT 'rows only in old'"):
                diff = line.split("AS side; ", 1)[1].rstrip(";")
                self.assertTrue(con2.execute(diff).fetchall(), "the repro diff must show the changed row")
                break
            con2.execute(line.rstrip(";")) if line.upper().startswith(("CREATE", "INSERT")) else None
        else:
            self.fail("no 'rows only in old' diff emitted")


if __name__ == "__main__":
    unittest.main()
