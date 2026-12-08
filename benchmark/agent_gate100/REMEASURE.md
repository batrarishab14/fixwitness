# Re-measure after "skip inputs the old code crashes on" (8 Dec 2026)

Change: when the OLD code crashes on a generated input (usually NULLs), that input is left out and counted instead of making the whole check UNVERIFIED; a crash in the NEW code where the old one ran is a difference. `check_edit` text for DIFFERS now says not to ship unless the request asked for the change.

Re-measured only the 13 edits that were UNVERIFIED in `results_final_fresh_process.csv` (arm A 7, arm B 6), same harness, fresh process each, nothing else changed (`results_remeasure_after_crash_fix.csv`). Labels are the oracle's from the final run (not re-labelled).
- Arm A, wrong edits P_14 and P_28: UNVERIFIED -> DIFFERS (both correct). Arm A wrong caught 28/32 -> **30/32 (94%)**.
- Arm A, correct edits P_05, P_10, P_11, P_16, P_33: UNVERIFIED -> SAME. False alarms stay 0/65; UNVERIFIED 7 -> 0.
- Arm B (final edits): 6 correct edits UNVERIFIED -> SAME.
- Caveat: those SAME verdicts rest on 1 to 3 generated inputs each (the rest crash in the old code), so the evidence is thin; the text now says "N more inputs were left out". The oracle skips old-crash inputs the same way, so agreement here is not independent confirmation.
- This is a change made after seeing the study results: the new numbers are tuned on this study's failures, not untuned.

# Re-measure after the all-NULL-group generator fix (8 Dec 2026)

Change (`sqlequiv.generate_inputs` / `harvest_strings`): (1) for each harvested text literal, an input where every row has that literal in a text column and one other column is all NULL; (2) whole string literals are harvested first (`'credit_card'` used to be split at `_`, a LIKE wildcard, and never produced whole). Regression tests: `tests/test_sqlequiv_null_filter_sum.py`.

Re-measured the two misses only (S1_01, S2_06, arms A and B, fresh process, seed 1337, duckdb 1.5.6, sqlglot 30.38.0): all four SAME -> DIFFERS. Before the fix both were SAME in the same harness. **This is TUNED on the study's own failures, not an untuned number.** Untuned figure stays 28/32 (and 30/32 after the crash fix). Tuned arm A SQL: 21/21 wrong caught. False-alarm re-check, arm A, the 41 SQL edits the oracle calls equivalent: 0 DIFFERS (0/41), same harness.
