"""Run an adapter's before/after on generated inputs; shrink and prove. Stack-neutral."""

from __future__ import annotations

from .adapter import ADAPTER_API_VERSION, Table
from .proof import build_proof
from .types import compare_tables


def _run(adapter, artifact, table: Table) -> Table:
    try:
        return adapter.run(artifact, [table])
    except Exception as exc:  # a crash is a result: the other side may have run fine
        return Table(["__error__"], [(type(exc).__name__,)])


def _diffs(adapter, before, after, table, ordered):
    return compare_tables(_run(adapter, before, table), _run(adapter, after, table), ordered=ordered)


def shrink(adapter, before, after, table: Table, ordered: bool = False) -> Table:
    """Fewest rows of `table` that still differ (greedy, one row at a time)."""
    rows = list(table.rows)
    changed = True
    while changed and len(rows) > 1:
        changed = False
        for i in range(len(rows)):
            cand = Table(table.columns, rows[:i] + rows[i + 1:])
            if _diffs(adapter, before, after, cand, ordered):
                rows, changed = list(cand.rows), True
                break
    return Table(table.columns, rows)


def check(adapter, before_path: str, after_path: str, schema: dict, sample: Table | None = None,
          n: int = 3, ordered: bool = False) -> dict:
    """{"proof", "counterexample"}: the proof always; the smallest differing input on a fail."""
    before, after = adapter.load(before_path, "before"), adapter.load(after_path, "after")
    inputs = adapter.make_inputs(schema, sample, n)
    outs_b = [_run(adapter, before, t) for t in inputs]
    outs_a = [_run(adapter, after, t) for t in inputs]
    diffs = [compare_tables(b, a, ordered=ordered) for b, a in zip(outs_b, outs_a)]
    proof = build_proof(adapter.name, ADAPTER_API_VERSION, inputs, outs_b, outs_a, diffs)
    # Both versions crash on every input: no difference is found, but nothing was compared either.
    all_error = bool(outs_b) and all(o.columns == ["__error__"] for o in outs_b + outs_a)
    error_text = str(outs_b[0].rows[0][0]) if all_error and outs_b and outs_b[0].rows else ""

    cx = None
    bad = [t for t, d in zip(inputs, diffs) if d]
    if bad:
        small = shrink(adapter, before, after, min(bad, key=lambda t: len(t.rows)), ordered)
        cx = {"columns": small.columns, "rows": [list(r) for r in small.rows],
              "before": _run(adapter, before, small).rows, "after": _run(adapter, after, small).rows}
    return {"proof": proof, "counterexample": cx, "all_error": all_error, "error": error_text}
