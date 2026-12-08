# 100-task AI-edit gate study (8 Dec 2026)

**Question (launch gate):** when an AI agent rewrites real-looking SQL or pandas code, does `check_edit` catch the wrong edits that the agent's own tests and a row-count/sum diff miss, without crying wolf on correct edits? Gate: at least 70% of wrong edits caught, at most 1 false alarm in 15 (6.7%) on correct edits.

**Verdict on the gate numbers: passed on this study, with large caveats below.** Untuned, final run, arm A (agent did not use the tool), 97 scored edits (3 excluded): of **32 wrong edits** the agents' own tests caught **0**, the row-count/sum diff caught **17 (53%)**, `check_edit` caught **28 (88%)**. On **65 correct edits** `check_edit` raised **0** false alarms (row-count diff: 1). Not a rate to quote as "88% in the wild": see caveats.

## Numbers (command: `python benchmark/agent_gate100/analyze.py benchmark/agent_gate100/results_final_fresh_process.csv`)

| detector (arm A, 97 edits) | wrong caught | wrong caught, excluding 7 debatable | false alarms on correct |
|---|---|---|---|
| agent's own tests fail | 0/32 | 0/25 | 0/65 |
| row-count/sum diff | 17/32 (53%) | 14/25 (56%) | 1/65 |
| `check_edit` says DIFFERS | 28/32 (88%) | 22/25 (88%) | 0/65 |

- SQL: 21 wrong, caught 19; 41 correct, 0 false alarms. pandas: 11 wrong, caught 9; 24 correct, 0 false alarms, but **5 of the 24 got UNVERIFIED** (not a false alarm, also not useful: old code crashes on the NULLs the generator makes, P_05, P_10, P_11, P_16, P_33).
- Missed by `check_edit`: S1_01 and S2_06 (CASE-sum to FILTER-sum with `coalesce`: differs only when the matching amounts are all NULL; the generator did not produce it), P_14 and P_28 (UNVERIFIED: the old code crashes on the generated input).
- Missed by tests AND row-count diff, caught by `check_edit` (11): P_04, P_09, P_13, P_20, P_21, P_30, P_31, P_35, S2_11, S3_03, S3_15.
- Agent-run tests passed on all 97 edits including the 32 wrong ones. Typical test: three hand-picked rows plus the NULL case the agent thought of.

**Arm B (a second batch of Haiku agents that ran `check_edit` themselves and could revise):** 15 wrong edits shipped vs 32 in arm A (different agent runs, so this is noisy, not a controlled effect). Of those 15, `check_edit` said DIFFERS on 13: the agent saw the warning, judged the difference acceptable (usually "the request allows it" or "old code has a quirk") and kept the edit. On the final edits, `check_edit` flagged 13/15 wrong and 0/82 correct. I did not count how often agents changed an edit after a DIFFERS; their `TOOL_LOG.txt` files show some did. That is a product finding: DIFFERS needs to say what input and say it forcefully.

## Who wrote what
- **Tasks (100)**: old code and request were written by three Claude Sonnet 5.5 sub-agents (SQL) and one (pandas) from public sources, not by fixwitness's generator, and before any edit existed. **Same-author caveat: all Claude, same family as fixwitness's author.** Provenance differs by group, see each task's `source`:
  - `S1_*` (22) and most of `S2_*` (22): adapted from real files in dbt-labs/jaffle-shop, jaffle_shop, mrr-playbook, dbt-utils, dbt-audit-helper, dbt-expectations (cloned read-only, Jinja compiled by hand, `ref()` replaced by table names) and DuckDB/PostgreSQL docs.
  - `S3_*` (21) and `P_*` (35): **written from memory in the style of public patterns** (StackOverflow, Mode, pandas user guide). URLs name the pattern; the code is not a verbatim copy and the URLs were not all re-fetched. Treat these as "public-pattern" cases, not "real repo" cases.
  - Requests are generic refactor instructions ("use QUALIFY", "remove the loop"). None names a trap. The authors tagged roughly a third of tasks as trap-prone (that tag was not used in scoring).
- **Edits and the agents' own tests**: 20 fresh Claude Haiku agents (10 for arm A, 10 for arm B), each given only the request, old code and schema. Raw output: `arm_a_no_tool/`, `arm_b_with_check_edit/` (new files, tests, `TOOL_LOG.txt` of every check the arm B agents ran). Three agents died before their final reply; their files were complete and used.
- **Oracle** (the label "wrong" or "correct"): an independent random generator in `run_study.py` (not fixwitness's): 500 SQL inputs or 600 pandas frames, NULL/duplicate/tie/empty heavy, comparing old vs new as multisets of rows; inputs on which old errors are skipped. A third of the oracle's pool is literals harvested from the old query.
- `check_edit`: `fixwitness.checkedit.check_edit(new, before=old, schema=...)`, default settings, seed 1337, git 5d90925f (main), duckdb 1.5.6, sqlglot 30.38.0, pandas 3.0.5, Python 3.13.

## What was NOT untuned (read this)
- **The oracle was fixed twice after I saw disagreements** (first-run CSV kept as `results_first_run.csv`, second as `results_second_run.csv`, third as `results_third_run_shared_processes.csv`): (1) None-vs-NaN and int-vs-float representation counted as differences, row order of pandas results ignored (check_edit's default is also unordered), (2) literals from the old SQL added to the value pool because dates such as `'2024-05-01'` were never generated and two real differences were invisible to the oracle (S3_15 and S2_11). Fixes were made to the oracle only; no fixwitness code was changed. Both fixes make the oracle stricter, which is why the "wrong" count went up after seeing fixwitness catch cases the first oracle missed. This is the same kind of leakage the project rule 3 warns about; a fully blind oracle would have to be frozen first.
- **Exclusions** (decided before reading `check_edit` verdicts): S2_19 and S3_20 (the request itself says UNION ALL, so dropping de-duplication is intended; an excluded id is excluded in both arms), S1_11 (old query reads `current_timestamp`).
- **7 "debatable" labels** (kept in the headline, reported separately): P_06 (old code's chained assignment is a silent no-op under pandas 3), P_20 and P_28 (pandas 3 `groupby.apply` drops the group column in old), P_30 (old returns a phantom row on an empty frame), P_31 (differs only on an empty frame), S1_12, S1_14 (output columns changed). Excluding them: 22/25 = 88%.
- Hand review of the 32 oracle-different cases was partial: I read the counterexamples for P_16, P_09, P_20, P_28, S1_22, S2_06, S2_11, S3_15 and the debatable ones; the rest are NULL/duplicate/tie cases where the oracle's printed input differs between old and new output. A second reviewer has not read them.
- Haiku agents write weaker edits than a frontier agent; the wrong-edit rate (33%) is likely higher than for stronger agents. The gate answers "can check_edit catch what agents get wrong", not "how often agents are wrong".

## Product finding: state leak (real bug, not fixed in this PR)
`PandasAdapter` (and the Polars adapter) is a process-wide singleton and `load()` appends the string literals of every file it has ever loaded to `self._literals`. In one long-lived process (an MCP server, a test run, this study's first three runs) the generated inputs for check N depend on checks 1..N-1. Seen here: B/P_03 returned DIFFERS after earlier pandas checks and SAME in a fresh process (40/40 fresh runs SAME). Fix: reset `_literals` when `side == "before"`; needs a test. This study's final numbers use one fresh process per edit (what the CLI does). Shared-process numbers (run 3): arm A 29/32 caught, 0/65 false alarms; arm B 1 false alarm (P_03).

## Reproduce
`python benchmark/agent_gate100/prep.py DIR` lays out the tasks the agents saw; edits are in `arm_*`. `python benchmark/agent_gate100/run_study.py arm_a_no_tool arm_b_with_check_edit out.csv` (about 10 minutes, 6 processes, spawn). Results are only repeatable for the checks; agent edits are fixed in the repo.
