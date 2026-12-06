"""Tests for targeted input generation and the equiv/1 proof format. unittest, as CI runs them."""

import copy
import unittest
from datetime import datetime

from fixwitness.equiv import Table, compare_tables
from fixwitness.equiv.generate import generate_inputs
from fixwitness.equiv.proof import build_proof, replay_matches, verify_digest

SCHEMA = {"id": "int", "amount": "decimal", "ts": "timestamp", "note": "str"}


def _pair():
    inputs = generate_inputs({"id": "int", "v": "float"}, None, n=1)
    before = [Table(t.columns, list(t.rows)) for t in inputs]
    after = copy.deepcopy(before)
    return inputs, before, after


class GeneratorTests(unittest.TestCase):
    def test_generator_is_deterministic_and_starts_with_an_empty_table(self):
        self.assertEqual(generate_inputs(SCHEMA, None, n=2), generate_inputs(SCHEMA, None, n=2))
        first = generate_inputs(SCHEMA, None, n=2)
        self.assertEqual(first[0].rows, [])
        self.assertEqual(first[0].columns, list(SCHEMA))

    def test_generator_covers_nulls_duplicates_and_timezones(self):
        tables = generate_inputs(SCHEMA, None, n=2)
        cells = [c for t in tables for row in t.rows for c in row]
        self.assertIn(None, cells)
        self.assertIn("", cells)
        self.assertTrue(any(isinstance(c, datetime) and c.tzinfo is not None for c in cells))
        populated = tables[1].rows
        self.assertEqual(populated[-1], populated[0])

    def test_generator_includes_ordered_distinct_time_values(self):
        schema = {"k": "int", "ts": "timestamp", "d": "date"}
        tables = generate_inputs(schema, None, n=1)
        ordered = tables[-2]
        stamps = [r[1] for r in ordered.rows]
        self.assertEqual(len(stamps), len(set(stamps)))
        self.assertEqual(stamps, sorted(stamps))
        dates = [r[2] for r in ordered.rows]
        self.assertEqual(dates, sorted(dates))
        self.assertEqual(len(dates), len(set(dates)))

    def test_generator_includes_a_repeated_key(self):
        tables = generate_inputs({"k": "int", "v": "str"}, None, n=1)
        keys = [r[0] for r in tables[-1].rows]
        self.assertTrue(any(keys.count(k) > 1 for k in set(keys)))

    def test_generator_uses_sample_values_it_is_given(self):
        tables = generate_inputs({"id": "int"}, Table(["id"], [(424242,)]), n=1)
        self.assertTrue(any(row == (424242,) for t in tables for row in t.rows))

    def test_generator_rejects_unknown_kinds_and_empty_schemas(self):
        with self.assertRaises(ValueError):
            generate_inputs({"x": "blob"})
        with self.assertRaises(ValueError):
            generate_inputs({})


class ProofTests(unittest.TestCase):
    def test_passing_proof_verifies_and_replays(self):
        inputs, before, after = _pair()
        diffs = [compare_tables(b, a) for b, a in zip(before, after)]
        proof = build_proof("sql", 1, inputs, before, after, diffs)
        self.assertEqual(proof["verdict"], "pass")
        self.assertTrue(verify_digest(proof))
        self.assertTrue(replay_matches(proof, inputs, before, after))

    def test_failing_proof_records_the_difference_and_detects_edits(self):
        inputs, before, after = _pair()
        after[1] = Table(after[1].columns, [(r[0], 0.0 if r[1] is None else r[1]) for r in after[1].rows])
        diffs = [compare_tables(b, a) for b, a in zip(before, after)]
        proof = build_proof("sql", 1, inputs, before, after, diffs)
        self.assertEqual(proof["verdict"], "fail")
        self.assertTrue(verify_digest(proof))
        proof["verdict"] = "pass"
        self.assertFalse(verify_digest(proof))

    def test_replay_fails_when_results_change(self):
        inputs, before, after = _pair()
        proof = build_proof("sql", 1, inputs, before, after, [[]] * len(inputs))
        changed = [before[0], Table(before[1].columns, [(9, 9.0)] * len(before[1].rows))] + before[2:]
        self.assertFalse(replay_matches(proof, inputs, changed, after))


if __name__ == "__main__":
    unittest.main()


class BoundaryTests(unittest.TestCase):
    def _int_cells(self, **kw):
        tables = generate_inputs({"x": "int"}, None, n=2, **kw)
        return {row[0] for t in tables for row in t.rows}

    def test_code_literal_and_its_neighbours_are_generated(self):
        cells = self._int_cells(literals=[2**40])
        self.assertTrue({2**40 - 1, 2**40, 2**40 + 1} <= cells)

    def test_a_threshold_change_just_above_a_literal_is_reachable(self):
        cells = self._int_cells(literals=[2**40])
        self.assertTrue(any(c > 2**40 for c in cells if c is not None))
        self.assertTrue(any(c <= 2**40 for c in cells if c is not None))

    def test_float_literal_gets_adjacent_floats(self):
        tables = generate_inputs({"v": "float"}, None, n=1, literals=[0.1])
        cells = {row[0] for t in tables for row in t.rows}
        self.assertIn(0.1, cells)
        self.assertTrue(any(c != 0.1 and abs(c - 0.1) < 1e-15 for c in cells if c is not None))

    def test_literals_are_ignored_for_string_columns(self):
        tables = generate_inputs({"s": "str"}, None, n=1, literals=[2**40])
        cells = {row[0] for t in tables for row in t.rows}
        self.assertNotIn(2**40, cells)


class ProofRowOrderTests(unittest.TestCase):
    def test_digest_ignores_row_order_unless_ordered(self):
        from fixwitness.equiv.adapter import Table
        from fixwitness.equiv.proof import table_digest
        a, b = Table(["x"], [(1,), (2,)]), Table(["x"], [(2,), (1,)])
        self.assertEqual(table_digest(a), table_digest(b))
        self.assertNotEqual(table_digest(a, True), table_digest(b, True))


def test_fractional_literal_not_put_in_int_column():
    from fixwitness.equiv.generate import generate_inputs
    S = {"id": "int", "amount": "float"}
    ts = generate_inputs(S, None, 3, literals=(2.5, 13))
    assert any(r[1] == 2.5 for t in ts for r in t.rows)
    assert all(isinstance(r[0], int) or r[0] is None for t in ts for r in t.rows)


def test_every_string_column_is_tried_as_repeated_key():
    from fixwitness.equiv.generate import generate_inputs
    S = {"id": "int", "cust": "str", "qty": "int"}
    ts = generate_inputs(S, None, 3)
    assert any(len(t.rows) > len({r[1] for r in t.rows}) and len({r[2] for r in t.rows}) > 1 for t in ts)
