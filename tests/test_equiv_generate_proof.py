"""Tests for targeted input generation and the equiv/1 proof format."""

from datetime import datetime, timezone
import copy

import pytest

from fixwitness.equiv import Table, compare_tables
from fixwitness.equiv.generate import generate_inputs
from fixwitness.equiv.proof import build_proof, replay_matches, verify_digest


SCHEMA = {"id": "int", "amount": "decimal", "ts": "timestamp", "note": "str"}


def test_generator_is_deterministic_and_starts_with_an_empty_table():
    first = generate_inputs(SCHEMA, None, n=2)
    second = generate_inputs(SCHEMA, None, n=2)
    assert first == second
    assert first[0].rows == []
    assert first[0].columns == list(SCHEMA)


def test_generator_covers_nulls_duplicates_and_timezones():
    tables = generate_inputs(SCHEMA, None, n=2)
    cells = [c for t in tables for row in t.rows for c in row]
    assert None in cells
    assert "" in cells
    assert any(isinstance(c, datetime) and c.tzinfo is not None for c in cells)
    populated = tables[1].rows
    assert populated[-1] == populated[0]  # the duplicate row


def test_generator_uses_sample_values_it_is_given():
    sample = Table(["id"], [(424242,)])
    tables = generate_inputs({"id": "int"}, sample, n=1)
    assert any(row == (424242,) for t in tables for row in t.rows)


def test_generator_rejects_unknown_kinds_and_empty_schemas():
    with pytest.raises(ValueError):
        generate_inputs({"x": "blob"})
    with pytest.raises(ValueError):
        generate_inputs({})


def _pair():
    inputs = generate_inputs({"id": "int", "v": "float"}, None, n=1)
    before = [Table(t.columns, list(t.rows)) for t in inputs]
    after = copy.deepcopy(before)
    return inputs, before, after


def test_passing_proof_verifies_and_replays():
    inputs, before, after = _pair()
    diffs = [compare_tables(b, a) for b, a in zip(before, after)]
    proof = build_proof("sql", 1, inputs, before, after, diffs)
    assert proof["verdict"] == "pass"
    assert verify_digest(proof)
    assert replay_matches(proof, inputs, before, after)


def test_failing_proof_records_the_difference_and_detects_edits():
    inputs, before, after = _pair()
    after[1] = Table(after[1].columns, [(r[0], 0.0 if r[1] is None else r[1]) for r in after[1].rows])
    diffs = [compare_tables(b, a) for b, a in zip(before, after)]
    proof = build_proof("sql", 1, inputs, before, after, diffs)
    assert proof["verdict"] == "fail"
    assert verify_digest(proof)
    proof["verdict"] = "pass"
    assert not verify_digest(proof)


def test_replay_fails_when_results_change():
    inputs, before, after = _pair()
    proof = build_proof("sql", 1, inputs, before, after, [[]] * len(inputs))
    changed = [before[0], Table(before[1].columns, [(9, 9.0)] * len(before[1].rows))] + before[2:]
    assert not replay_matches(proof, inputs, changed, after)
