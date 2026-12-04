# Beachhead study: pandas and PySpark ("did my numbers change?")

**Status: PARTIAL.** Written 4 Dec 2026 under a deadline. Only the pandas M10 fixwitness checks finished, plus the
ground-truth and sample-diff numbers for all families. PySpark fixwitness checks and the pandas M11 checks did
not finish in the time available (background processes stopped between sessions; see "What did not finish").

## Scope

Same question as the SQL mutation study (benchmark/mutation): a change to data-processing code, checked on a sample
of 50 rows. Here the code is a DataFrame function, in pandas (the two original jobs M10 and M11) and in PySpark
(ports of the same two jobs, written for this study in benchmark/dataframes/models/*_spark). Also a migration
check: the pandas original against its PySpark port.

Not claimed: "works on all DataFrame libraries". Verified here: pandas 2.x and PySpark 3.5.3 on local[2] with Java 21,
two jobs, 13 + 13 non-equivalent mutants, 4 + 2 correct rewrites, 2 migration pairs (planned).

## Three layers (design)

- **run**: execute a function on DataFrames. Implemented by fixwitness.pyrun (pandas, polars, pyspark) and, for this
  harness, benchmark/dataframes/run.py `execute()`.
- **generate inputs**: seeded generators from benchmark/mutation/gen.py (1,000-5,000 rows, NULLs, duplicates, mixed case).
- **compare**: canonical row comparison (benchmark/mutation/run.py `canon`) for ground truth; fixwitness's own compare for the verdict.

Adapters for new libraries would implement the run layer only. That is design intent, not something this study tests.

## Numbers (with commands)

Ground truth and sample diff, all families (`python benchmark/dataframes/run.py --no-fw`, writes results.csv):

| family | non-equivalent mutants | correct rewrites / ports (same output on full data) | sample diff catches | sample diff false alarms |
|---|---|---|---|---|
| pandas (M10, M11) | 13 | 4 | 8/13 | 0/4 |
| PySpark (M10, M11 ports) | 13 | 2 | 8/13 | 0/2 |
| migration pandas to PySpark | 0 | 2 (port output identical to pandas on full data) | n/a | 0/2 |

fixwitness, pandas M10 only (`python benchmark/dataframes/run.py`, verdicts from the run log):

| variant | kind | fixwitness |
|---|---|---|
| a_chain | rewrite | PASS |
| b_map_lookup | rewrite | REVIEW |
| m1 inner merge | mutant | FAIL |
| m2 no dedupe | mutant | FAIL |
| m3 case-sensitive status | mutant | FAIL |
| m4 NULL group dropped | mutant | FAIL |
| m5 count not nunique | equivalent on full data | REVIEW (excluded from recall) |
| m6 wrong rounding | mutant | FAIL |
| m7 NULLs as zero | mutant | REVIEW |

On M10 (6 non-equivalent mutants): fixwitness FAIL 5/6, REVIEW 1/6; sample diff 2/6.
False alarms on the 2 correct rewrites: FAIL 0/2 (one REVIEW). These are 9 checks on one job: too few to generalise.

## What did not finish

- fixwitness on the 9 pandas M11 variants and on all PySpark variants (the run stopped; each PySpark check starts one JVM
  per generated case, so a full check is slow; `--time-budget` was added to the harness for PySpark, 300 s, but that run
  also stopped before the first PySpark check finished).
- The PySpark and migration verdicts therefore have no fixwitness numbers yet.

## Reproduce

    python benchmark/dataframes/run.py --no-fw     # ground truth + sample diff, about 2 minutes
    python benchmark/dataframes/run.py --jobs 2    # adds fixwitness verdicts (slow for PySpark)
