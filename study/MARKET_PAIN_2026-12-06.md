# Is the equivalence check solving a real, current problem? (study, 6 Dec 2026)

Method: public web search plus page fetches (read-only, no contact with anyone), then the tool was run locally on the cases
that can be reproduced. Every link below was opened by a fetch in this session; claims are limited to what the page said.
Holdout file `benchmark/realrepo/holdout.csv` was not touched. Tool commit: main at 2fcdda1 (fixwitness 'equiv' + 'sql-equiv').

## 1. Documented cases (23)

"Catch?" = could `fixwitness equiv/sql-equiv` plausibly catch it when given old and new code. Y = yes in principle, N = no (the cause is outside
the code diff), P = partly or only if the generated inputs happen to hit it.

| # | Case (source) | What changed / what differed | Catch? |
|---|---|---|---|
| 1 | [Agent-written dbt change, anonymous, dev.to](https://dev.to/aiexplore369zoho/the-agent-written-data-pipeline-the-review-bottleneck-nobody-priced-in-4mmg) | Agent joined a promotions table (several rows per promo code) into the orders fact; revenue about 4% high, found by finance about 3 weeks later. CI, row counts and not-null tests passed. | Y (run below) |
| 2 | [dbt Labs via LetsDataScience, Oct 2026](https://letsdatascience.com/news/dbt-labs-tells-lds-why-valid-ai-written-sql-can-report-the-w-7d25a5d8) | Synthetic example: order-items join counts an order total twice. dbt's own seeded-fault test found 13 of 13 with reconciliation vs 3 with a manual check. Not a real incident. | Y |
| 3 | [Clarivant 15 silent bugs, #4](https://clarivant-site.pages.dev/en/insights/15-silent-bugs-financial-bi-migration) | `plan_id` in the grain, several ids per plan name: revenue duplicated. | Y |
| 4 | same, #11 | `UNION ALL` of pre- and post-cutover tables overlapped: customers double counted. | Y (run below) |
| 5 | same, #13 | Regional audit union included the boundary month twice. | Y |
| 6 | same, #10 | v1 reported dollars, v2 millicents: 1000x on every row. | Y |
| 7 | same, #12 | Discount priority relied on implicit ordering; wrong discount won for some accounts. | P |
| 8 | same, #5 | Fiscal quarter defined over 15 months. | P (only if old code had the right definition) |
| 9 | same, #9 | Partner CSV plan-name prefixes differ from the database; silent join failure. | N (data, not code) |
| 10 | same, #1 | 2.185x multiplier lived in a database row, not code. | N |
| 11 | same, #14 | Region moved schema; staging dropped old format, 2 years of history lost. | N (needs production data) |
| 12 | [Dataminded, Snowflake to Trino, lesson 4](https://www.dataminded.com/resources/7-lessons-learned-migrating-dbt-code-from-snowflake-to-trino) | Calculated column moved into a CTE: window granularity changed. | Y |
| 13 | same, lesson 5 | NULLs sort last in Snowflake ascending, first descending; Trino always last. | P (needs `--ordered`; see run) |
| 14 | same, lesson 6 | `LAST_VALUE` default frame: Snowflake whole partition, ANSI up to current row. | Y (run below) |
| 15 | same, lesson 7 | `DAYOFWEEK` Sunday is 0 vs 7; only Sunday rows differ. | Y in principle, MISSED in practice (run below) |
| 16 | same, bonus | `SEQ4` date spine had gaps on larger warehouses only. | N |
| 17 | [Netlify, Databricks to Snowflake](https://www.netlify.com/blog/2021/08/10/how-the-netlify-data-team-migrated-from-databricks-to-snowflake) | `datediff` argument order differs; swap flips results. They caught it by hand-built data comparisons. | P |
| 18 | same | Division by zero: Databricks NULL, Snowflake error, `div0()` gives 0 not NULL. | Y (run below, same pattern) |
| 19 | [pandas #33200](https://github.com/pandas-dev/pandas/issues/33200) | `groupby().quantile()` shifted with NaN group keys, regression since 0.25. | N (library upgrade, code unchanged) |
| 20 | [pandas #52151](https://github.com/pandas-dev/pandas/issues/52151) | `groupby.min` with `observed=False` on categoricals changed between 1.5.3 and 2.1. | N (same) |
| 21 | [Polars #16145](https://www.github.com/pola-rs/polars/issues/16145) | Adding a sort before a rolling aggregation produced corrupted ids; fixed in PR 16186. | P (code change triggers it, but it is an engine bug) |
| 22 | [Canonical, Spark 3 to 4](https://canonical.com/blog/migrating-from-apache-spark-3-to-spark-4) and [Databricks forum](https://community.databricks.com/t5/data-engineering/dangerous-implicit-type-conversions-on-17-3-lts/m-p/141594) | ANSI mode default: invalid casts and divide-by-zero went from NULL to errors. Errors are loud, but code that relied on NULL changes behaviour. | N (engine setting) |
| 23 | [MySQL bug 121082](https://bugs.mysql.com/bug.php?id=121082) and [Microsoft Postgres migration post](https://techcommunity.microsoft.com/blog/adforpostgresql/recovering-tps-after-a-cross-database-migration/4551936) | `NOT IN` with NULLs drops rows (the post); an engine bug returns wrong rows for `NOT IN (set-op)` (MySQL). | Y for the NULL semantics, N for the engine bug |

Count: Y or Y-in-principle 11, partly 6, N 6. Of the 23, only #1 is a described real agent-written change; #17, #12-#16 are
real migration write-ups; #19-#21 are real library issues. None gives a named company, a dollar loss or a count of how often it happens.

## 2. Local runs (tool as of main 2fcdda1, DuckDB 2.0.1, sqlglot 30.38.0)

Schema and every query pair are in `/tmp/cases` in the session; the table below is the full list, nothing omitted.

| Case | Result |
|---|---|
| NOT IN vs NOT EXISTS (#23) | caught, smallest input has a NULL customer |
| Promo join fan-out, row list and `sum` (#1) | caught both |
| UNION ALL overlap (#4) | caught |
| LEFT JOIN with filter moved from ON to WHERE | caught |
| Dedup `row_number` order asc vs desc | caught |
| `count(*)` vs `count(col)` | caught (all-NULL input) |
| `x/nullif(..)` vs `coalesce(..., 0)` (#18 pattern) | caught |
| Same-meaning rewrite (alias added) | EQUIVALENT, correct |
| Snowflake `LAST_VALUE` to Trino (#14) | caught |
| **Integer division `v/2` vs `cast(v as double)/2`** (#6-like) | **missed**: DuckDB `/` is always float division |
| **`dayofweek` (0-6) vs `isodow` (1-7), Sunday only (#15)** | **missed**: the generated date pool has no Sunday |
| **`between 2024-01-01 and 2024-03-31` vs `< 2024-03-31`** | **missed**: boundary day not generated, query literal not used |
| **`lower(customer)='abc'` vs `customer='abc'`** | **missed**: no upper/lower-case variants generated |
| Snowflake to Trino NULL ordering with `--ordered` (#13) | EQUIVALENT: both go through DuckDB, so the engines' difference is invisible |
| `select distinct a,b` vs `group by a` | error on the new query (invalid SQL), reported as ERROR |

Score on the 14 runnable behaviour changes (counting the NULL-ordering one): 9 caught, 5 missed. These are author-written
probes, not a benchmark.

The date pool is in `src/fixwitness/sqlequiv.py:35` (2024-01-01 Mon, 01-31 Wed, 02-29 Thu, 12-31 Tue, 1970-01-01 Thu: no Sat or Sun).
Four of the five misses are generator gaps that can be closed cheaply (weekday coverage, harvesting date/string literals from the
query, case variants of strings). The integer-division and NULL-ordering misses come from running everything on DuckDB.

## 3. Pattern scan for original upstream bugs

Differential probes of pandas 3.1.2, polars 2.2.0, duckdb 2.0.1, sqlglot 30.38.0 on 14 patterns (null group keys, null join keys,
integer division, modulo of negatives, rounding, null sort order, all-null mean and sum, case folding, dedup order, timezone
cast, std, quantile, sqlglot integer division across 6 dialects). Every cross-library difference found is a documented semantic
difference (for example pandas joins NaN keys, SQL and polars do not; polars default quantile is `nearest`, pandas `linear`; polars sorts nulls first).
**No confirmed original upstream bug came out of this scan.** One candidate is written up for completeness:

| Rank | Candidate | Repro | Existing report or fix? | Confidence it is new |
|---|---|---|---|---|
| 1 | sqlglot: `postgres`/`tsql`/`sqlite` to `duckdb` keeps `a / b` for integers, so 7/2 is 3.5 where the source gives 3; sqlglot's dialects expose `TYPED_DIVISION` but the DuckDB output ignores it even after `annotate_types` | [upstream_drafts/sqlglot_integer_division.md](upstream_drafts/sqlglot_integer_division.md) | Related PR [#8532](https://github.com/tobymao/sqlglot/pull/8532) (integer division truncation) exists; I could not check whether it covers this case | low (about 25%): probably known or by design. Search GitHub issues for "integer division" before filing |

It also matters for fixwitness itself: it is the root of the integer-division miss in section 2.

A real original finding needs a scan of many repos' code with the tool, which this study did not do; the scan above covers
library behaviour only. Stating that plainly rather than padding the list.

## 4. Verdict (evidence-limited)

- **Who has the pain:** teams doing warehouse or dialect migrations (cases 12-18, 23), teams reviewing AI-written or refactored SQL/dbt
  (cases 1-2), and library-upgrade owners (19-22, which this tool does not address).
- **How often:** unknown. The sources are blogs and issue threads; none counts incidents. Case 1 says a 4% error lasted about 3 weeks.
  I cannot give a frequency from this evidence.
- **What they use today (per the sources):** hand-built data comparisons between old and new warehouses (Netlify), count/min/max and
  aggregate checks, dbt tests (which passed in case 1), reconciliation against approved totals and unit tests (dbt Labs). No page
  I read mentioned a tool that compares old and new code on generated inputs without production data.
- **Fit:** the code-diff class (about 11 of 23 documented cases catchable, plus 6 partly) is real and the demo cases are
  caught. About a quarter of the cases are outside any code-diff check (data, engine, library). Locally the tool missed 5 of 14
  author-written probes, 4 of them fixable generator gaps, so claims about catch rates should stay at the benchmark's wording.
- **Not shown by this study:** that anyone would adopt it, or that competitors (which exist for migration data comparison) are weaker. I did not research them.
