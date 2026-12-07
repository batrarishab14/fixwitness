# Problems fixwitness does not catch today, grouped by cause

Status: DRAFT research note. No code built, nothing filed or contacted. Counts come from the files named in each row.
Holdout file `benchmark/realrepo/holdout.csv` was not read.

## Where the examples come from

| Set | File | Cases | Caught by tool today | Missed, in scope | Out of scope |
|---|---|---|---|---|---|
| market23 (documented) | `benchmark/market23/results.csv` | 23 | 15 (includes 3 fixed on the dev set) | 0 | 7 (M09, M10, M11, M16, M19, M20, M22); M21 not reproduced |
| documented_extra | `benchmark/documented_extra/results.csv` | 13 | 11 (7 untuned + 4 fixed on the dev set) | 2 (E08, E09) | 10 (X01-X10, PR 60) |
| Fivetran real-repo misses | `study/MISSED_BUGS.md` | 10 diagnosed of 32 | 0 of 10 | 10 | 22 of 32 not diagnosed |

Caveat: the 15 market23 and 11 documented_extra catches include cases fixed after seeing them (dev set). The untuned rates are 7/13 and 15/23 before fixes. These are author-written SQL pairs, not an independent benchmark.

## Groups

Each documented case is assigned to exactly one group. The group is my judgment from the case notes.

| Group | Cause | Cases (ids) | Caught now | Example count |
|---|---|---|---|---|
| G1 | Data precondition absent from the fixture: the buggy code path never runs on the seed | Fivetran #1-#10 | 0 of 10 | 10 |
| G2 | Generator gap inside the tool (date pool, empty string, literals) | E04-E07, M05, M08, M15 | 7 after dev-set fixes (4 E + 3 M) | 7 |
| G3 | Engine or dialect semantics: same SQL text, different engine behaviour | M22, X05, X06, X07 | 0 | 4 |
| G4 | Library version upgrade, code unchanged | M19, M20, M21 (pandas, Polars) | 0 (M21 not reproduced) | 3 |
| G5 | Schema, config or materialization change, not a query change | X01, X02, X03, plus `dbt_google_ads_source` v0.9.3 (from MISSED_BUGS note) | 0 | 4 |
| G6 | Clock- or run-time dependence | X04 | 0 | 1 |
| G7 | Production data, runtime or stored config, so no code pair exists | M09, M10, M11, M16 | 0 | 4 |
| G8 | Not SQL, parse error, or no SQL published | X08 (Python), X09 (parse error), X10 (no SQL) | 0 | 3 |
| H | Join fan-out, aggregate-level (duplicate rows counted twice) | E08, E09 | 0 | 2 |

Coverage: all 23 market23 cases, all 13 documented_extra cases and all 10 out-of-scope X-cases each fall in one group. The Fivetran 10 are a separate set. G5 also has one google_ads case that is in neither set.

## Two local probes (not in the corpus)

- `benchmark/market23` MARKET_PAIN local run, integer division `v/2` vs `cast(v as double)/2`: missed. DuckDB `/` always does float division, so this is G3, an engine effect.
- NULL sort order across Snowflake and Trino: EQUIVALENT, because both sides run on DuckDB. Also G3.
- Boundary literal `between ... and '2024-03-31'` and case-variant `lower(x)='abc'`: missed. G2 generator gaps, not yet fixed.

## Feasibility, effort and value per group

Effort (S/M/L) and value (H/M/L) are my estimates, not measured. Feasibility is judged from the case notes.

| Group | Feasible check | Catches it? | Effort | Value |
|---|---|---|---|---|
| G1 precondition absent | (a) coverage report: flag when the changed code path has zero rows in the fixture; (b) synthetic augmentation that keeps FK constraints | (a) does not catch the bug, but turns silent passes into "not exercised". (b) could catch some; it is the largest real-world bucket | (a) S; (b) L | H |
| G2 generator gap | Fix generator: weekday coverage, harvest literals, case variants, empty string | Yes for the listed cases; already partly done | S each | M |
| G3 engine/dialect | Run both sides on a second real engine (Postgres, Snowflake) | Partly; needs engine access | L | M |
| G4 library upgrade | Version-diff mode: same code, two environments (old vs new library pins), reuse the diff harness | Yes in principle for all 3 | M | H |
| G5 schema/config | Diff output schema (names, types, nullability) and compiled config (materialization, incremental strategy) | Yes for X01-X03 and the google_ads drift | S | M |
| G6 clock | Run twice with fixed clocks; flag output that changes | Yes, only with a fixed-clock harness | M | L |
| G7 production data | Runtime assertions (row-count match rate, key uniqueness) on real data | Out of scope for diff; a different product | L | M |
| G8 non-SQL | None within scope | No | n/a | L |
| H fan-out | Key-multiplicity generation in join inputs (duplicate keys on both sides); grain-uniqueness assertion on declared keys | Likely for E08/E09 once fan-out is generated; not verified | S | H |

## Recommendation: top 3 to build (no build yet)

1. **Coverage-gap report (G1a, plus H generator fix).** Effort S, value H. Every diagnosed Fivetran miss has a precondition the fixture lacks, so a report that says "changed code not exercised by any input" would have flagged all 10 of them. This is cheap and removes false confidence even where we cannot catch the bug. Pair with the join-key multiplicity generator fix, which is the one candidate for E08/E09.
2. **Version-diff mode (G4).** Effort M, value H. Three documented cases and two real pandas issues (`pandas #33200`, `pandas #52151`) are library upgrades with unchanged code. The existing harness already compares two outputs; only the environment changes.
3. **Schema and config diff (G5).** Effort S, value M. Four cases, and the check is cheap. Materialization and schema drift are common dbt incidents.

Not recommended now: G3 (needs real engines), G6 (small count), G7 (different product: runtime assertions), G8 (out of scope).

Also, the 22 undiagnosed Fivetran misses are unknown. Before deciding on G1b (synthetic augmentation, effort L), diagnose them.

## Candidate new sources (found by search, NOT verified, NOT counted)

- Library upgrades: [pandas 1.5.1 whatsnew](https://pandas.pydata.org/docs/whatsnew/v1.5.1.html), [lightrun groupby behaviour change](https://lightrun.com/answers/pandas-dev-pandas-bug-groupby-behavior-changed-since-14x), [Polars #16170](https://www.github.com/pola-rs/polars/issues/16170), [Polars #24489](https://github.com/pola-rs/polars/issues/24489)
- Join fan-out: [OWOX join fan-out wrong totals](https://www.owox.com/blog/articles/join-fan-out-wrong-totals)
- Incremental schema and materialization: [dbt-snowflake #1017](https://github.com/dbt-labs/dbt-snowflake/issues/1017), [full-refresh replaces table with only new data](https://discourse.getdbt.com/t/full-refresh-is-not-rebuilding-the-table-but-replacing-it-with-only-new-data/14498)

Each needs a fetch to confirm the case before it is counted.
