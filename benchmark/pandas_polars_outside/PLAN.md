# Step 2 case set: plan and review (written before freezing)

Milestone: Wave 1 Step 2 (.py pandas/Polars check, pandas -> Polars migration). This PR is cases + runner stub only. No new check features, no fixwitness run.

## Plan
1. Find outside-labelled pandas -> Polars migration pairs (maintainer's own migration, golden harness, revert or issue). 2. Extract by a mechanical rule. 3. Add mutation row (our labels, separate) and 10 controls. 4. Freeze rule + files by sha256 before any run. 5. Runner stub writes NOT_RUN rows only.

## Review of the plan (before building)
- Risk: label "equivalent claimed" is claim-level, one repo, machine-written. Mitigation: state it; a DIVERGENCE is adjudicated, never auto-scored as a miss; the outside row is therefore a false-alarm / reach test more than a recall test.
- Risk: cross-framework pairs (pandas before, Polars after) may not be runnable by the current adapters; return types differ. Mitigation: runner stub records `NOT_RUN`; the first real run decides runnable share, reported as reach.
- Risk: no maintainer-labelled divergence found. Mitigation: report shortfall, do not fill; recall must come from the mutation row, which is labelled by us and excluded from the outside scorecard.
- Risk: probes used to verify mutations could leak tuning. They are plain pandas probes, not fixwitness, and are not part of the frozen run.
- Kill rule from plan carried over: <80% recall on unseen outside cases or any BASELINE false alarm = fix or cut before the next step. Currently the outside row cannot measure recall (0 labelled divergences).

## Counts
Outside 16 (claimed equivalent, 0 labelled divergent), mutation 11 (all hand-probe divergent), controls 10. Target was ~20 outside + 10 controls: outside is short on labelled divergence, not on count.
