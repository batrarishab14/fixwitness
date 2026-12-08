# AI-agent edit study (8 Dec 2026)

**Question:** when an AI agent edits SQL or pandas code and is asked to keep the results the same, does fixwitness catch wrong edits that (1) the agent's own tests and (2) a simple row-count-and-sum diff miss?

**Verdict: fixwitness adds something, but the evidence is thin.** Of 34 edits, the oracle marks 7 as wrong. Two of those are debatable (A02: the old query is nondeterministic; P02: a dtype difference on an empty frame only). On the 5 clear ones the agent's own tests caught 0, the row-count/sum diff caught 2, fixwitness caught 4. The wrong edits only fixwitness caught: A01 (SQL, NULL handling) and P03 (pandas, empty result shape). That is 2 cases, not a rate. fixwitness missed P09. All numbers are **untuned**: one run, default settings, nothing changed after seeing results.

## Who wrote what
- **Tasks** (request + old code): written by us (Claude Sonnet 5.5) before any agent ran: `tasks.py` (24 SQL), `tasks_pandas.py` (10 pandas). Not chosen by an outside party; same-author caveat. Tasks do not name the trap. No dbt tasks (SQL tasks are the kind of query a dbt model holds).
- **Edits and the agent's own tests**: written by fresh Claude Haiku agents (3 agents for SQL, 1 for pandas), each given only the request, old code, schema. Raw output kept in `agent_output/` and `agent_output_pandas/`. One agent (SQL batch 2) died before replying, its files were complete and used.
- **Oracle labels**: an independent random generator written by us in `run_study*.py` (NULL, duplicate, tie and empty heavy; 500 inputs for SQL, 1500 for pandas), not fixwitness's generator. Every oracle-different case was inspected by hand. One oracle bug (NaN != NaN, made A10 look different) was found and fixed before the final run; first-run CSV is not kept.
- **Comparators**: (1) agent's own test file, run on the edited code; (2) row count and sums of numeric output columns on one "typical" 200-row sample (5% NULL, no edge values); (3) `fixwitness.sqlequiv.check_equivalence` (200 inputs, seed 1337) for SQL and `equiv.driver.check` (3 inputs) for pandas.

## Results (untuned, run 8 Dec 2026; duckdb 1.5.6, sqlglot 30.38, pandas 3.1.2, Python 3.13)
| | wrong edits caught | false alarms on correct edits |
|---|---|---|
| SQL (24 edits; oracle: 4 wrong, 20 fine) | | |
| agent's own tests | 0 of 4 | 0 of 20 |
| row-count/sum diff | 2 of 4 | 0 of 20 |
| fixwitness | 4 of 4 | 0 of 20 |
| pandas (10 edits; oracle: 3 wrong, 7 fine) | | |
| agent's own tests | 0 of 3 | 0 of 7 |
| row-count/sum diff | 0 of 3 | 0 of 7 |
| fixwitness | 1 of 3 | 0 of 7 |

Wrong edits: **A01** `NOT IN` to `NOT EXISTS` with an extra NULL guard, drops NULL-customer rows when the blocked list is empty (real; only fixwitness caught it). **A11** join to EXISTS, loses duplicate matches (sample diff and fixwitness caught). **A13** left-join anti-pattern to NOT EXISTS, changes NULL-key handling (both caught). **A02** correlated `LIMIT 1` to `any_value`: old picks an arbitrary row when a customer repeats, so labelling it "wrong" is debatable (only fixwitness caught it). **P03** loop to boolean mask: empty result is 0x3 not 0x0; the agent noticed this in its own summary but its tests passed (fixwitness caught). **P02** dtype of the new column on an empty frame (cosmetic, nobody caught). **P09** `nlargest` to sort+head drops a NaN row when fewer rows than n (real; nobody caught, fixwitness's generated inputs did not hit it).

Counting all 7 (including the two debatable ones): tests 0/7, sample diff 2/7, fixwitness 5/7 (it caught A02, not P02). Counting the 5 clear ones: tests 0/5, sample diff 2/5, fixwitness 4/5.

## What this means
- Agent tests were weak: they passed every wrong edit. The agents wrote small happy-path fixtures plus the NULL cases they thought of.
- Row-count/sum diff catches edits that change duplicate counts (A11, A13) but not NULL-edge or empty-input changes.
- fixwitness's added value over both is the NULL/empty-input class (A01, P03). That is 1 clearly real SQL case and 1 pandas case. Too few to claim a rate.
- No false alarms on 27 correct edits (several were identical or trivially equivalent rewrites, which makes that number easy).
- Not covered: dbt Jinja models, Polars, multi-model changes, edits by agents stronger than Haiku (which would likely produce fewer wrong edits). All results are one run.

Reproduce: `python benchmark/agent_edits/run_study.py` (about 8 minutes) and `run_study_pandas.py`.
