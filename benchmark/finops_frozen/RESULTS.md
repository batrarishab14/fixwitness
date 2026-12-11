# Results: one oracle run on the frozen set (untuned, cases written by Claude Sonnet 5.5)

DuckDB 2.0.1, run once after freeze (hashes in FROZEN.sha256, committed before the run). Raw output: `oracle_run1.txt`.

- 12 positives, 12 negatives = 24 cases. Real-incident or real-commit cases: **0 of 24** (shortfall vs "real where possible"; none filled in). All patterned on failure classes, same-author caveat.
- Oracle agrees with frozen labels: **23/24**. Negatives: 12/12 agree (0 flagged). Positives: 11/12 flagged.
- Disagreement P06 (join to order_items masked by COUNT(DISTINCT)): oracle metric "join output / largest input" is 1.0 because order_items (9000 rows) is the larger input. The labelled fan-out is real (orders amplified 3x) but this oracle rule cannot see it. Per freeze rule the label and oracle were NOT edited; a later oracle v2 would measure amplification against the preserved/probe side, which needs a new freeze.
- Spec case F01 from PR 133 (one-row scalar cross join) is a negative here (N02) because it emits 3,000 rows < 10,000. Deliberate disagreement with PR 133.
- Pass bar for the later implementation: flag 12/12 positives (or 11/12 if P06 relabelled by oracle v2 decision), 0/12 negatives flagged.
