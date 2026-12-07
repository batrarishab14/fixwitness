# Generated-Input Differential Testing for SQL Transformation Changes

**DRAFT, not for submission.** Author: Rishab Batra (independent researcher). Tool: fixwitness (https://github.com/batrarishab14/fixwitness).
Every number below is copied from a results file in this repository (path given). Items marked **[PLACEHOLDER]** are not yet measured.
Citations are in `references.md`, each with a verification status.

## Abstract

Analytics teams and AI agents routinely change SQL that feeds production tables: refactors, dialect migrations, and automated "fixes".
Reviewers usually see only a text diff or a comparison on whatever data is at hand. We describe a check that needs neither production data nor a warehouse.
Given the old and new query and a table schema, it generates edge-case inputs (empty tables, NULLs, ties, duplicates, boundary dates and values), runs both versions on an embedded engine, and returns either a replayable record of "no difference on N inputs" or a minimal counterexample.
On 65 hand-written SQL cases (35 behaviour changes, 30 equivalent rewrites) the implementation found 33 of 35 changes and flagged 2 of 30 rewrites; static AST diff flagged 26 to 27 of the 30 rewrites, and sample-based table diffing tools missed 4 to 15 changes depending on the sample.
The cases were written by the tool's author, and part of the result was tuned on its own failures, so we report untuned figures separately: 12 of 19 on cases not used for development. We discuss why these numbers do not support a general detection rate and what an independent evaluation needs.
**[PLACEHOLDER: one sentence on the outside benchmark and real-model results once measured.]**

## 1. Introduction

A change to a SQL model is usually judged by (a) reading the diff, (b) running tests that exist, and (c) comparing outputs on current data. All three share one blind spot: a difference that only appears on inputs not present today, such as a NULL in a compared column, duplicate keys, ties, an empty table, or a date on a month boundary. Example: `NOT IN (subquery)` and `NOT EXISTS` agree until the subquery column contains a NULL.
Agents that repair pipelines make the problem more pressing because the reviewer did not write the change.

Contributions (as far as this draft supports them):
1. A method: schema-driven input generation plus differential execution of two SQL versions, with a replayable proof/counterexample record (Section 3).
2. A public benchmark of 65 SQL cases built from documented bugs, with controls that must not be flagged, and a harness that runs five rival approaches (Section 4).
3. A report that separates tuned from untuned results and lists every miss and false alarm (Section 5, 6).

Non-contributions: the paper does not claim a formal guarantee, a general detection rate, or superiority over formal verifiers on their domain.

## 2. Related work

**Formal SQL equivalence.** Cosette (Chu et al. 2017) and the algebraic approaches that followed prove or refute equivalence of query pairs; SPES, SQLSolver and VeriEQL extend coverage using SMT, linear integer arithmetic, and bounded verification with integrity constraints (refs 1 to 5). They give guarantees for the supported SQL fragment. Real warehouse SQL (dialect functions, date arithmetic, window frames, string functions) is largely outside those fragments, and their question "are these equivalent for all inputs" is the one we answer only approximately, by execution.
**Test data generation for SQL.** XData (Chandra et al., ref 6) generates datasets that distinguish a query from mutants of itself, mainly for grading. Our generator is the same idea aimed at two given versions rather than mutants.
**Differential testing and DBMS testing.** Differential testing (McKeeman 1998, ref 7) and random SQL testing (Slutz 1998, ref 8) compare implementations on generated inputs. SQLancer-style work (PQS, TLP, NoREC; refs 9 to 11) finds logic bugs in database engines by metamorphic or oracle-based generation. Those target the engine; we target a user's change between two queries on one engine.
**Data-diff tools.** SQLMesh `table_diff`, `reladiff` (fork of data-diff), `datacompy`, and dbt `audit_helper` compare two materialised result sets. SQLMesh and sqlglot also classify changes from the AST. These are software, not papers; we cite documentation/repositories (refs 12 to 16) and run them in Section 4. They depend on the data supplied.
**LLM judgement of SQL equivalence and patch correctness.** LLMs are evaluated on deciding SQL equivalence and on patch overfitting detection (refs 17, 18). Execution-based generated tests are complementary to model judgement.

## 3. Method

Input: old query, new query, schema (CREATE TABLE or JSON), optional dialect per version. Each version is translated to DuckDB through sqlglot, so a migration is checked locally (`docs/EQUIV_SQL.md`).
Generation: per table, empty tables, NULL-heavy columns, ties, duplicated rows, boundary numeric values, small value pools so joins and groups collide, a date pool covering every month and weekday, and literals and neighbouring dates harvested from the queries (`benchmark/market23/README.md`). Seeded, so a run is reproducible.
Comparison: results compared as multisets (row order ignored unless requested), numbers by value, NULL = NULL.
Modelled semantics: integer division and case-insensitive default collation for MySQL/SQL Server are modelled; others are listed in the record's `notes`.
Output: `EQUIVALENT, no difference on N generated inputs` with a record containing inputs hash, versions, seed (replayable), or `DIFFERENT` with a shrunk input and both outputs.
Limitation by construction: a semantic that DuckDB or the sqlglot translation does not reproduce (time zones, other collations, decimal precision, warehouse-specific behaviour) is invisible.

## 4. Benchmark and baselines

Three case sets, all SQL, labels fixed before runs per each set's README: `market23` (cases from documented user-reported bugs), `documented_extra`, `fresh_set` (6 cases from real GitHub issues found 7 Dec 2026). Each bug case has an "equivalent control" (a correct fix of the same pattern). Total 65 cases: 35 bug cases, 30 controls (`benchmark/rivals/RESULTS.md`).
Baselines (`benchmark/rivals/README.md`): sqlglot AST diff; sqlglot optimizer canonical form; a multiset diff emulating `audit_helper` logic (emulated in DuckDB SQL, the dbt package was not installed); `datacompy`; `reladiff`; SQLMesh `table_diff`. The data-based baselines run on 3 random databases of 1000 rows each in two configurations: "generic" and "edge" (edge includes NULLs, empty strings, boundary dates). The edge sample was designed by the author after seeing which classes the cases exercise, so it favours the baselines.
Versions: duckdb 1.5.6, sqlglot 30.8.0, reladiff 0.6.0, sqlmesh 0.236.4, datacompy 1.3.0.

## 5. Results

Table 1 (all 65 cases; `benchmark/rivals/RESULTS.md`). "Errors" are cases the tool could not run.

| tool | caught (of 35) | false alarms (of 30) | errors |
|---|---|---|---|
| sqlglot AST diff | 35 | 27 | 0 |
| sqlglot canonical | 35 | 26 | 0 |
| multiset diff, generic / edge | 27 / 31 | 3 / 3 | 2 / 2 |
| datacompy, generic / edge | 26 / 31 | 4 / 5 | 2 / 2 |
| reladiff, generic / edge | 21 / 25 | 2 / 2 | 9 / 11 |
| SQLMesh table_diff, generic / edge | 20 / 24 | 1 / 1 | 10 / 10 |
| fixwitness (200 inputs, seed 1337) | 33 | 2 | 2 |

Reading. (i) AST diff catches everything only because it flags almost every change, including 26 to 27 of 30 correct rewrites; it does not answer whether a change matters. (ii) With the edge-designed sample, the multiset diff is close (31/35, 3/30 versus 33/35, 2/30); a 2-case difference on n = 35 is not significant. (iii) With a generic sample, data-based tools lose mainly the empty-string, NULL-ordering and rare-value cases, which is the input-generation burden the method removes. (iv) One case (E01) cannot be executed by any tool and F04 is missed by every execution tool, so the practical ceiling is below 35.

Table 2 (untuned results, i.e. runs before any change to the tool for those cases):
| set | caught | notes |
|---|---|---|
| documented_extra (first run) | 7 of 13 | misses: empty-string gap, join fan-out; `benchmark/documented_extra` |
| fresh_set | 5 of 6 | F05c counted as false alarm is a labelling error by the author (`benchmark/fresh_set/README.md`) |
| pooled untuned | 12 of 19 (63%) | 95% interval for 5 of 6 is roughly 36% to 99% (as stated in the repo) |

After an owner-approved fix for the empty-string gap, documented_extra reached 12 of 13 on the same set; that figure is a development-set number and must not be quoted as a detection rate.
Earlier benchmark (`benchmark/equiv/RESULTS.md`): 16/16 changes found, 0/16 false alarms on 32 cases; that result is not blind, because cases for two fixed misses were added after the fix.

**[PLACEHOLDER: Table 3, mined real fix commits (before/after SQL from git history of public dbt packages), pre-registered query, all hits reported.]**
**[PLACEHOLDER: Table 4, mutation testing on public dbt projects with equivalent refactors as controls.]**
**[PLACEHOLDER: Table 5, run on real production-style models; runtime and false alarm rate.]**

## 6. Threats to validity

- **Self-authored cases and labels.** The same person wrote the SQL renderings, the labels, the rival harness and the tool. Several renderings were written from issue prose rather than quoted SQL (F04, F06 fully ours; F01, F03 simplified).
- **Tuned versus untuned.** The tool was changed after its misses (date pool, empty-string pool, integer division, collation). Only first-run numbers are fair detection estimates; Table 1 mixes tuned and untuned sets.
- **README claim M18c.** `market23/README.md` states 0/12 false alarms; with DuckDB 1.5.6 the control M18c is flagged (float division by zero returns `inf` where Spark returns NULL), so that README number no longer reproduces (`benchmark/rivals/README.md`, point 4). This paper uses the re-run figure (1/12 on market23).
- **Rival fairness.** Rival setups are our reconstruction, not vendor-recommended workflows. `audit_helper` is emulated. A synthetic key had to be built for key-based tools, and some of their errors (empty output tables) are friction from our wrapping.
- **Small n, narrow sources.** 35 bug cases; 5 of 6 fresh cases come from dbt package issues. No significance claims between fixwitness and the edge-sample baselines.
- **Execution engine.** All SQL runs on DuckDB after translation. Agreement of DuckDB and the target warehouse is assumed except where modelled.
- **Selection of documented bugs.** Cases are bugs people reported, so they are biased to those noticed and written up.

## 7. Limits

"Equivalent" means no difference on the generated inputs, not a proof. The method cannot see bugs that exist only in production data, runtime behaviour (e.g. warehouse-size dependent sequences), session settings, or library upgrades with unchanged code (7 of the 23 market cases are out of scope for this reason, `benchmark/market23/README.md`). Pandas and Polars adapters exist but are not evaluated here.

## 8. Conclusion

Generated-input differential testing is a cheap complement to static diff, sample diff and formal verifiers for SQL changes. Current evidence is a small, author-built benchmark with a narrow edge over well-configured sample diffing and a larger edge over generic samples; confirming it needs independent cases and real models (Section 5 placeholders).

## Reproduction
`python benchmark/rivals/run.py && python benchmark/rivals/summarize.py`; per-set runners in each `benchmark/<set>/run.py`. `benchmark/realrepo/holdout.csv` was not read for this paper.
