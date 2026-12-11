# FinOps warning case set: plan and review (written before any oracle run)

Milestone served: Wave 1 Step 4 (WARN_FINOPS), case set only. No flag is implemented here. Authored by Claude (Sonnet 5.5), 11 Dec 2026.

## Plan
1. 12 positive cases (4 per flag: CROSS_PRODUCT, FAN_OUT, DROPPED_PARTITION_FILTER) and 12 negatives (valid refactors, small calendar/dimension cross joins, CTE moves, pre-existing amplification).
2. Fixed synthetic data (`schema_data.sql`: orders 3000 rows, customers 100 unique, addresses 3 per customer, order_items 3 per order, status_map 3 per status, calendar 12).
3. Oracle (`oracle.py`) runs both queries in DuckDB with JSON profiling and judges from measured operator row counts: CROSS_PRODUCT emitting >= 10,000 rows; join output > 2x its largest input; rows emitted by the orders scan more than doubling when old scan was filtered. No regex or AST on SQL text.
4. Freeze: write cases + oracle + data, sha256 all files into FROZEN.sha256, commit, THEN run the oracle once and report agreement. Labels are design intent, not edited after the run.
5. Pass bar for the later implementation: 12/12 positives flagged, 0/10 (here 0/12) negatives flagged.

## Review (self-review, no Opus used; weaknesses)
- All 24 cases are Claude-written and patterned on failure classes, none mined from real commits or incidents: same-author caveat, and a shortfall against "real where possible". Reported, not filled.
- "Partition filter" is simulated on an unpartitioned in-memory table; the oracle measures rows emitted by the scan, a proxy for bytes billed.
- The 10,000-row cross-product threshold is mine. It makes spec case F01 (one-row scalar cross join, PR 133) a NEGATIVE (N02), a deliberate disagreement with PR 133.
- A DuckDB version may change plan shapes; oracle run records the version.
- Smoke check before freezing was only "every query executes"; one case (P08) was corrected after that smoke because its old side already fanned out by design analysis.
