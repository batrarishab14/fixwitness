# Re-measure after "skip inputs the old code crashes on" (8 Dec 2026)

Change: when the OLD code crashes on a generated input (usually NULLs), that input is left out and counted instead of making the whole check UNVERIFIED; a crash in the NEW code where the old one ran is a difference. `check_edit` text for DIFFERS now says not to ship unless the request asked for the change.

Re-measured only the 13 edits that were UNVERIFIED in `results_final_fresh_process.csv` (arm A 7, arm B 6), same harness, fresh process each, nothing else changed (`results_remeasure_after_crash_fix.csv`). Labels are the oracle's from the final run (not re-labelled).
- Arm A, wrong edits P_14 and P_28: UNVERIFIED -> DIFFERS (both correct). Arm A wrong caught 28/32 -> **30/32 (94%)**.
- Arm A, correct edits P_05, P_10, P_11, P_16, P_33: UNVERIFIED -> SAME. False alarms stay 0/65; UNVERIFIED 7 -> 0.
- Arm B (final edits): 6 correct edits UNVERIFIED -> SAME.
- Caveat: those SAME verdicts rest on 1 to 3 generated inputs each (the rest crash in the old code), so the evidence is thin; the text now says "N more inputs were left out". The oracle skips old-crash inputs the same way, so agreement here is not independent confirmation.
- This is a change made after seeing the study results: the new numbers are tuned on this study's failures, not untuned.
