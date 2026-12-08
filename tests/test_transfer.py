import json
import unittest
from pathlib import Path

try:
    import duckdb  # noqa: F401
    import sqlglot  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

BENCH = Path(__file__).resolve().parent.parent / "benchmark" / "transfer"

KNOWN = [
    ("bigquery", "select a / b from t", "division"),
    ("snowflake", "select a / b from t", "division"),
    ("bigquery", "select round(x * 1.005, 2) from t", "decimal literal"),
    ("bigquery", "select substr(s, 0, 2) from t", "SUBSTR"),
    ("bigquery", "select sum(n) from t", "SUM of integers"),
    ("bigquery", "select arr[offset(5)] from t", "OFFSET"),
    ("snowflake", "select cast(n as int) from t", "CAST AS INT"),
    ("snowflake", "select 9223372036854775807 + 1", "large integer"),
]


@unittest.skipUnless(HAVE, "needs sqlglot and duckdb")
class TransferNotes(unittest.TestCase):
    def test_other_dialects_get_no_notes(self):
        from fixwitness.transfer import transfer_notes
        self.assertEqual(transfer_notes(["select 1/0"], "postgres"), [])
        self.assertEqual(transfer_notes(["select 1/0"], None), [])

    def test_clean_sql_says_it_is_emulated_only(self):
        from fixwitness.transfer import transfer_notes
        notes = transfer_notes(["select a from t order by a"], "snowflake")
        self.assertTrue(len(notes) == 1 and "not run on snowflake" in notes[0] and "no construct known to differ" in notes[0])

    def test_known_difference_is_flagged(self):
        from fixwitness.transfer import transfer_notes
        for dialect, sql, word in KNOWN:
            with self.subTest(sql=sql, dialect=dialect):
                self.assertTrue(any(word in n for n in transfer_notes([sql], dialect)), transfer_notes([sql], dialect))

    def test_safe_forms_not_flagged(self):
        from fixwitness.transfer import transfer_notes
        self.assertFalse(any("OFFSET" in n for n in transfer_notes(["select arr[safe_offset(5)] from t"], "bigquery")))
        self.assertFalse(any("division" in n for n in transfer_notes(["select safe_divide(a, b) from t"], "bigquery")))

    def test_sql_equiv_record_and_text_carry_the_note(self):
        from fixwitness.sqlequiv import check_equivalence, render
        schema = {"t": {"a": "integer", "b": "integer"}}
        rec = check_equivalence("select a / b as r from t", "select a / b as r from t", schema, "bigquery", "bigquery", max_inputs=5)
        self.assertTrue(any(n.startswith("dialect transfer:") for n in rec["notes"]))
        self.assertIn("note: this verdict is from bigquery SQL", render(rec))

    def test_probe_results_are_committed_and_consistent(self):
        import csv
        from fixwitness import transfer
        res = json.loads((BENCH / "results.json").read_text())
        cls = {r["id"]: r["class"] for r in res}
        with open(BENCH.parent / "dialect_docs" / "results_untuned.csv", newline="") as f:
            cls.update({r["id"]: r["class"] for r in csv.DictReader(f)})  # doc-sourced cases (benchmark/dialect_docs)
        cited = set()
        for d in transfer.WAREHOUSES:
            for rule in transfer._rules(d):
                cited.update(rule[4])
        self.assertLessEqual(cited, set(cls), cited - set(cls))
        self.assertTrue(all(cls[p] != "match" for p in cited), {p: cls[p] for p in cited})

    def test_doc_sourced_gaps_are_flagged(self):
        from fixwitness.transfer import transfer_notes
        for sql in ("select instr(a, 'x', 1, 2) from t", "select mod(a, b) from t", "select div(a, b) from t",
                    "select extract(week from d) from t", "select extract(week(monday) from d) from t"):
            with self.subTest(sql=sql):
                self.assertGreater(len(transfer_notes([sql], "bigquery")), 1, sql)
        self.assertEqual(len(transfer_notes(["select instr(a, 'x') from t"], "bigquery")), 1)


if __name__ == "__main__":
    unittest.main()
