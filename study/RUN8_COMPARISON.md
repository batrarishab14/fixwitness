# Study run 8 (28 Nov 2026): the fan-out generator, compared with run 7

Run 8 = GitHub run 46210670168 on 5a9342e (PR #9, merged), results on branch `study-results-run22`; run 7 = `study-results-run21`.
116 candidates. Computed from the two results.csv files, benchmark/realrepo/runs/run5/bug_inspections.csv and benchmark/realrepo/holdout.csv.

## Verified
- All 22 hand-confirmed catches are still FAIL. Refactor FAILs: the same 2 (fivetran_log@v2.4.0-a1, netsuite@v1.7.0): no new false alarm.
- Regression check: 13 of 13 as expected.
- Bug outcomes: FAIL 33 -> 34, PASS 28 -> 27, not checked 12 -> 12. Refactors unchanged (PASS 20, FAIL 2, not checked 21).
- The new two-row cases (`precondition-pair`) produced differences in 3 candidates: fivetran_log@v1.4.1 (already a confirmed catch),
  quickbooks@v0.5.3 (already FAIL, still read as unclear: the run summary shows only its first difference, "0 rows become 95"), and zendesk_source@v0.18.2.
- One outcome changed: **zendesk_source@v0.18.2 (held-out half) PASS -> FAIL.**

## Hand-read of the new FAIL
zendesk_source@v0.18.2. Release note: "Updated `actor_id` extraction in `stg_zendesk__ticket_chat_event` to handle edge cases where the value is
`agent:` with no ID or an empty string ... Now using a nullif condition to cast missing IDs as null, ensuring consistent typing and preventing
model compilation errors". Finding: two rows with the agent-style `actor_id` the SQL tests make the buggy version fail with `invalid input syntax for
type bigint: ""` while the fixed version runs. That is the bug the note describes. Reading: **matches (confirmed catch)**.

## Confirmed catches now
**23 of 63 checked** (37%; was 22). By half: **held-out 10 of 32** (was 9), tune 13 of 31 (unchanged). The new catch is in the held-out half,
which was not used to design the generator (it was designed from the quickbooks@v0.5.3 pattern, tune half). One catch is a small gain; it is
reported as measured.
