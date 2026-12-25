"""Replayable proof of an equivalence check, format "equiv/1".

A proof records what was compared, not the data itself: hashes of the normalised
inputs and outputs, the verdict, and (on a difference) the smallest differing input.
Replaying a proof re-runs both sides and checks the same hashes come back.
"""

from __future__ import annotations

import hashlib
import json

from .adapter import Table
from .types import normalize_table

PROOF_FORMAT = "equiv/1"


def _digest(obj) -> str:
    payload = json.dumps(obj, sort_keys=True, default=repr).encode()
    return hashlib.sha256(payload).hexdigest()


def table_digest(table: Table, ordered: bool = False) -> str:
    """Hash of the normalised table. Unless row order matters, rows are sorted first: an engine returns
    the rows of a GROUP BY in a different order from run to run, and the proof must replay."""
    if getattr(table, "frames", None) is not None and len(table.frames) > 1:   # several frame parameters: every frame counts
        return _digest([table_digest(t if t is not None else Table([], []), True) for t in table.frames])
    norm = normalize_table(table)
    rows = [list(r) for r in norm.rows]
    if not ordered:
        rows.sort(key=lambda r: json.dumps(r, default=repr))
    body = {"columns": norm.columns, "rows": rows}
    if table.parts:
        body["parts"] = [[label, table_digest(t, True)] for label, t in table.parts]
    return _digest(body)


def build_proof(adapter_name: str, api_version: int, inputs: list[Table], before: list[Table],
                after: list[Table], differences: list | None = None, ordered: bool = False) -> dict:
    """Assemble the proof dict. `differences` is the list from types.compare_tables per input."""
    if not (len(inputs) == len(before) == len(after)):
        raise ValueError("inputs, before and after must have the same length")
    cases = []
    for i, (inp, b, a) in enumerate(zip(inputs, before, after)):
        diffs = (differences or [[]] * len(inputs))[i]
        cases.append({
            "input": table_digest(inp, True),
            "before": table_digest(b, ordered),
            "after": table_digest(a, ordered),
            "equivalent": not diffs,
            "differences": len(diffs),
        })
    verdict = "pass" if all(c["equivalent"] for c in cases) else "fail"
    proof = {"format": PROOF_FORMAT, "adapter": adapter_name, "adapter_api": api_version,
             "verdict": verdict, "ordered": ordered, "cases": cases}
    proof["digest"] = _digest({k: v for k, v in proof.items() if k != "digest"})
    return proof


def verify_digest(proof: dict) -> bool:
    """True when the proof was not edited after it was written."""
    body = {k: v for k, v in proof.items() if k != "digest"}
    return proof.get("digest") == _digest(body)


def replay_matches(proof: dict, inputs: list[Table], before: list[Table], after: list[Table]) -> bool:
    """Re-run results (already computed by the caller) must hash to the recorded values."""
    if len(proof["cases"]) != len(inputs):
        return False
    o = bool(proof.get("ordered", False))
    for case, inp, b, a in zip(proof["cases"], inputs, before, after):
        if (case["input"], case["before"], case["after"]) != (
            table_digest(inp, True), table_digest(b, o), table_digest(a, o)
        ):
            return False
    return True
