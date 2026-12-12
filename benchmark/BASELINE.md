# BASELINE: unmodified `main` at 88e24bc0 (v0.6.0), re-run 10 Dec 2026

Every later pull request that changes the generator is judged against this file only.

**Command (run today, Python 3.13, `duckdb==1.5.6`, `sqlglot==30.8.0`, pandas/polars/pyarrow installed):**
`PYTHONPATH=src python scripts/check_benchmark_numbers.py` (14 min 53 s). It re-runs the 8 SQL benchmarks below with `sqlequiv`
(200 inputs, seed 1337) and fails if any case's verdict differs from the committed CSV. **Exit code 0: all 8 sets reproduced
their committed verdicts case by case.** Per-set counts below are the counts printed by that run.

**Who wrote the cases:** Claude (same family as the tool's author) in every set below; labels were committed before the first run of each set.
Real sources are noted per set. No set is written by an outside party. `benchmark/realrepo/holdout.csv` was not read.

| Set (runner) | Bugs caught | Controls / correct rewrites flagged | Tuned or untuned | Misses and false alarms (all) |
|---|---|---|---|---|
| market23 (`benchmark/market23`) | 16/16 | 1/12 | **tuned** (generator was changed after its first run) | M18c: flips on sqlglot 30.8.0 (see its README) |
| documented_extra (`benchmark/documented_extra`) | 12/13 | 1/12 | **tuned** (empty-string fix after first run; first run was 7/13 untuned) | E01 missed and E01c flagged: DuckDB cannot run an OR join on a subquery |
| fresh_set (`benchmark/fresh_set`) | 6/6 | 1/6 | untuned first run (README: 5/6 then) | F05c is a labelling error in the case, per its README |
| fresh_set2 (`benchmark/fresh_set2`) | 9/9 | 0/9 | untuned first run | none |
| fanout_fresh (`benchmark/fanout_fresh`) | 12/12 | 0/10 | untuned (fix PR 64 was designed on documented_extra E08/E09, not on this set) | none |
| fanout_multikey (`benchmark/fanout_multikey`) | 12/12 | 0/10 | **tuned after seeing M06** (first run was 11/12 untuned; literal-aware fan-out inputs added 12 Dec) | none |
| upstream_fixes (`benchmark/upstream_fixes`) | 22/23 fixes | 1/9 controls | untuned (real before/after SQL from merged dbt-utils, dbt-expectations, audit-helper commits) | U26 (our label error), R01 (upstream "refactor" really changes behaviour) |
| equiv (`benchmark/equiv`) | 16/16 | 0/16 | tuned (amended 6 Dec after first run) | none |

## The four numbers the owner asked for (real denominators)

| Asked for | Real number today | Note |
|---|---|---|
| Refactor false alarms | **0/16** on `benchmark/equiv` (equivalent rewrites). Across the six documented-bug sets, controls flagged: **3/59** (M18c, E01c, F05c) | The owner's "/26" does not match any set in this repo. |
| Valid-rewrite REVIEW false alarms | **No REVIEW tier is measured by these sets** (verdicts are different / equivalent). Closest: controls flagged above | The owner's "/22" does not match anything in this repo. A `REVIEW` tier is not in `main`. |
| Realistic mistake recall | **67/68** on the six documented-bug sets (market23 16/16, documented_extra 12/13, fresh_set 6/6, fresh_set2 9/9, fanout_fresh 12/12, fanout_multikey 12/12 tuned after seeing M06; 11/12 untuned). Mixed tuned/untuned, see table. The only untuned-only subset (fresh_set2 + fanout_fresh + fanout_multikey + fresh_set) is **38/39** | The owner's "/68" matches this total. |
| Real Fivetran dbt bug recall | **Not re-runnable here: no Fivetran benchmark exists in the repo.** Nearest real-code set is upstream_fixes: **22/23** fixes caught, 1/9 controls flagged | The owner's "/63" matches no set. |

Not re-run (needs agent runs or external clones): `benchmark/agent_gate100` (committed results only; `analyze.py` re-computed today from
`results_final_fresh_process.csv`, arm A 97 edits: `check_edit` 28/32 wrong caught before the later crash fix, 0/65 false alarms, row-count diff 17/32),
`benchmark/frozen100` (needs the clones listed in its README), `benchmark/realmodels`, `benchmark/rivals/formal`, `benchmark/mutation`, `benchmark/dialects`.

## Reading this

- The documented-bug sets are nearly saturated: 2 misses in 68 (E01 is an engine limit, M06 is a real generator gap). A generator change can raise recall by at most 2 cases here.
  It can still lower it: a past change lost a benchmark case when targeted inputs were swapped for random ones.
- Pull requests are judged on: caught counts per set not lower than the table, controls flagged not higher, `equiv` stays 16/16 and 0/16.
