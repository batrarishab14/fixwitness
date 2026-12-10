# Plan: numpy adapter and pandas-3 copy-on-write patterns in `fixwitness upgrade` (9 Dec 2026)

Milestone served: milestone 1, dependency/engine upgrade check (locked scope, project rule 9).
Labelling: all work here is a TUNED dev-set fix. Gate 1 set 1 (`upgrade-plan/gate1/`) is frozen and is not edited or re-scored.

## Problem
1. `fixwitness upgrade` has no numpy stack, so the numpy change cases C18 and C19 (numpy 1.26 to 2.x scalar and
   array promotion) cannot run. The frozen files for them do not exist.
2. The pandas-3 chained-assignment case C05 writes to a copy in both versions (`d[mask]["x"] = v`). The documented
   change is the view pattern `df["x"][mask] = v`, which works on pandas 2.2 and silently stops on pandas 3 (CoW).

## Design
- numpy stack = new adapter `src/fixwitness/equiv/numpy_adapter.py` (same worker protocol as pandas/polars).
  - Input: the function receives a dict `{column: 1-D ndarray}` built from the generated table with the schema kinds
    (int -> int64, float -> float64, str -> object, bool -> bool, date/timestamp -> datetime64[us]).
  - Output: ndarray, numpy scalar or Python scalar. Each output element becomes a row with two columns: `value` and
    `dtype`. Recording the dtype is needed: C19 (float32 array + float64 scalar) returns the same values in both
    versions and only the dtype changes. A dtype change in what the code returns is a finding.
  - Dicts of equal-length 1-D arrays are also accepted (one value and dtype column pair per key).
- CLI: `fixwitness upgrade numpy FILE.py:func --from 1.26.4 --to 2.2.6` (added to `STACKS` and the argparse choices).
  Routed through the existing `_frame_upgrade` path, so no new worker code is needed beyond the adapter.
- C05 pattern: no harness change is expected. The generator already produces rows where the mask is true; the
  function alone decides. Work: write a dev case `benchmark/upgrade_dev/cp05_view_pattern.py` using `df["x"][mask] = v`,
  verify on pandas 2.2.3 vs 3.0.0 that the outputs differ, and confirm the harness reports FAIL. If the harness does not
  see it, the cause is recorded and fixed.

## Cases (dev set, written by the fixwitness author; same-author caveat)
- C18d / C19d numpy dev cases in `benchmark/upgrade_dev/` (not the frozen set). Expectations copied from the frozen
  table (change expected). Controls K07/K08 (numpy 1.26.3 -> 1.26.4) run as-is.

## Risks and checks
- numpy 1.26 has no Python 3.13 wheels: the numpy 1.26 side needs `python=3.11` (uv). Tests must pass on 3.11, 3.12, 3.13.
- Dtype recording must not flag ordinary runs: the controls K07/K08 must stay clean.
- Keep the numpy adapter inside the upgrade check (no new product line).
- Unit tests for: dtype capture, dict and scalar outputs, unsupported return type raises Unrepresentable (not a crash).

## Self-review (Haiku; Opus review per owner policy still to be requested for this plan)
- Scope fits milestone 1. No public repo touched. No PyPI. Frozen set 1 untouched.
- Weak point: a numpy 1.26 vs 2.x comparison may need `--python 3.11`; if uv is missing, the check returns ERROR, not a pass.
- Approved to build.
