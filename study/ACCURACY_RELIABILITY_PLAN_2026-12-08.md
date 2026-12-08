# Plan: accuracy and reliability to 8/10 (8 Dec 2026)

Milestone served: launch gate (project rule 9, "proof problem solved before launch"): check_edit catches wrong
AI edits to data code without crying wolf. Usage budget is tight (83%): Haiku does mechanical work, Sonnet judges, no Opus.

## What "8" means (measured, not felt)
Accuracy, on a FRESH set of >= 60 tasks never seen while fixing:
- >= 90% of wrong edits caught (DIFFERS)
- <= 1 false alarm in 15 correct edits (<= 6.7%)
- UNVERIFIED rate < 5% of all edits
Reliability:
- same verdict for the same input in 3 fresh processes
- 0 hangs (every check ends inside its time budget), errors are one clear line, never a stack trace
- tests pass on Python 3.11 / 3.12 / 3.13 with the exact duckdb and sqlglot pins CI uses

## Steps
1. Fix known gaps, tagged TUNED in the report: (a) all-NULL SUM misses S1_01/S2_06 (owned by thread "Fix two NULL sum misses", not duplicated here); (b) pandas UNVERIFIED when old code crashes on NULL inputs (P_05,10,11,16,33) and pandas edits resting on 1-3 inputs; (c) DIFFERS text so agents stop overriding it.
2. Freeze the oracle BEFORE the fresh run (the previous study changed it twice). Oracle = independent random generator, not fixwitness's.
3. Fresh set: 60+ tasks (target 40 SQL, 20 pandas/Polars), old code from public sources, edits written by Haiku agents that never see fixwitness or earlier failures. Cases are frozen and committed before check_edit is run. At least 15 are correct edits.
4. Run once, untuned. Report. Anything fixed after is labelled tuned, and the set is then "used", so a second fresh set is needed to claim the fix.
5. Reliability: 3 fresh-process runs, hang timeout test, 3.11/3.12/3.13 with pins, CI green.

## Self-review (my own plan, challenged)
- Risk: same-author bias (all Claude). Mitigation: old code from public repos/docs, edits by a different model (Haiku), oracle frozen first, label this in the report. Cannot remove it; say so.
- Risk: "from public sources" S3/P tasks last time were written from memory. This time each task records a real URL and is copied from a fetched file where the network allows; anything not fetched is labelled "pattern".
- Risk: fixes tuned on the old 97 will look good there. Only the fresh-set number counts.
- Risk: pandas "wrong" edits that only differ on empty frames or old-code quirks inflate or deflate. Label them debatable before the run, report both.
- Risk: budget. One Haiku agent per ~20 tasks (3 agents), no Opus, no big reruns of full suites more than needed.
- Not in scope: PyPI, release, outside contact, new features.
