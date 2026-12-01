"""The REVIEW rule: which generated inputs the data already contains (unseen.py)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fixwitness.unseen import unseen_edge  # noqa: E402

T = {"t": b"id,name,amt\n1,Ann,5\n2,ann,6\n3,Bob,\n"}          # NULL amt; case variant Ann/ann; no repeated id
T2 = {"t": b"id,name,amt\n1,Ann,5\n2,Bob,6\n2,Bob,6\n"}         # a repeated row and a repeated id


class UnseenEdgeTests(unittest.TestCase):
    def test_empty_is_seen_when_the_column_has_a_null(self):
        self.assertIsNone(unseen_edge("empty", "t.amt", "", T, None))
        self.assertIsNone(unseen_edge("null-column", "t.amt", "<all NULL>", T, None))

    def test_empty_is_unseen_when_the_column_has_none(self):
        self.assertIn("NULL", unseen_edge("empty", "t.name", "", T, None))

    def test_duplicate_key(self):
        self.assertIn("repeated", unseen_edge("duplicate", "t.id", "1", T, None))
        self.assertIsNone(unseen_edge("duplicate", "t.id", "2", T2, None))

    def test_duplicate_row(self):
        self.assertIsNotNone(unseen_edge("duplicate-row", "t", "<first row repeated>", T, None))
        self.assertIsNone(unseen_edge("duplicate-row", "t", "<first row repeated>", T2, None))

    def test_case_variant(self):
        self.assertIsNone(unseen_edge("case", "t.name", "ANN", T, None))
        self.assertIsNotNone(unseen_edge("case", "t.name", "BOB", T2, None))

    def test_whitespace(self):
        self.assertIsNotNone(unseen_edge("whitespace", "t.name", " Ann", T, None))
        padded = {"t": b"id,name\n1,Ann \n2,Bob\n"}
        self.assertIsNone(unseen_edge("whitespace", "t.name", " Ann", padded, None))

    def test_pairs_need_a_key_the_data_does_not_repeat(self):
        self.assertIsNotNone(unseen_edge("pairs", "t.name", "Ann | ANN", T, None))
        self.assertIsNone(unseen_edge("pairs", "t.amt", "0.001 | 0.004", T, None))  # numbers: a precision edge
        allrep = {"t": b"a,b\nx,y\nx,y\n"}
        self.assertIsNone(unseen_edge("pairs", "t.a", "x | X", allrep, None))

    def test_other_categories_never_unseen(self):
        for cat in ("file-structure", "numeric-format", "unicode", "schema", "date-format", "time-edge"):
            self.assertIsNone(unseen_edge(cat, "t.name", "x", T, None), cat)

    def test_single_csv_sample(self):
        self.assertIsNotNone(unseen_edge("empty", "name", "", None, b"id,name\n1,a\n2,b\n"))
        self.assertIsNone(unseen_edge("empty", "name", "", None, b"id,name\n1,a\n2,\n"))


if __name__ == "__main__":
    unittest.main()
