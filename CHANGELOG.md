# Changelog

## Unreleased

- **PASS with a caveat (SQL)**: when two queries agree on every legal generated input and differ only on input that breaks a constraint the schema declares (NOT NULL, PRIMARY KEY, UNIQUE), the verdict is now `equivalent` / `PASS` (exit 0) with a visible caveat line and two machine-readable fields, `caveat` and `assumed_constraints` (also in the proof envelope; the illegal counterexample stays in the record and is replayed). `ILLEGAL_INPUT` (exit 3, REVIEW) remains only when fewer than 20 legal inputs ran, so the legal search is too small to trust. Shown by `sql-equiv`, `verify`, `check-edit` / `check_edit` and the PR comment. `verify --proof` on SQL now writes the envelope like the other writers.
- **Proof envelope** (`docs/PROOF_PARITY.md`): every proof/record gets one additive `envelope` key (schema_version, tool, status, verdict, target, replay, digest), the same from the CLI, the Action and the MCP server; `fixwitness replay` and MCP `replay_proof` now replay core proofs, `equiv-record/1` and sql-equiv records. Action input `offline`.
- `check_edits` (CLI `check-edits`, MCP tool `check_edits`): check a multi-file edit and every model downstream of it, models combined down to the base tables.
- Fix: join keys are now found through subqueries and CTEs, so join fan-out is generated for combined queries.

## 0.6.0 (release prepared 8 Dec 2026; not published until the owner runs the publish workflow)

**Checks the whole change, honestly.**

### Package name
- The PyPI distribution is renamed to **`fixwitness-data`** (not yet published). `pip install fixwitness` installs a different, unrelated project; until the release, install from GitHub. The command (`fixwitness`), the import name and the MCP server name are unchanged. Extras from GitHub: `pip install "fixwitness-data[duckdb,dialects] @ git+https://github.com/batrarishab14/fixwitness"`.

### New
- **`check_edit` / `fixwitness check-edit`**: one call for an AI agent after it edits a `.sql` file or pandas function. Old version from git, schema found next to the file, answer SAME / DIFFERS (smallest input) / UNVERIFIED (reason and fix). Setup for Claude Code and Cursor in `docs/AGENT_EDIT_CHECK.md`.
- **`fixwitness upgrade pandas|polars|duckdb|postgres`** and MCP tool `check_upgrade`: the same code under an old and a new library or engine version, PASS / FAIL / UNVERIFIED / ERROR with exit codes 0/1/2/2, proof stage off. Release-note benchmark in `benchmark/upgrade_release_notes/`.
- **Translation guard** (`fixwitness/guard.py`): `sql-equiv` answers `unverified` instead of `equivalent` when sqlglot dropped or kept as opaque text a construct of either query (FOR UPDATE, IGNORE NULLS, vanished clauses or numbers). Version-diff environments install prebuilt wheels only.
- **PySpark adapter for `fixwitness equiv`** (`equiv/pyspark_adapter.py`): old vs new PySpark DataFrame functions on generated inputs, with proof and counterexample like pandas and Polars. Without pyspark or Java the result is INCONCLUSIVE with reason "UNVERIFIED". `fixwitness upgrade pyspark FILE.py:f --from 4.0.0 --to 4.0.1` and `version-diff --stack pyspark` run the same code under two PySpark versions (sdist install, needs Java; without it the verdict is `unverified`). `benchmark/pyspark_docs`: 19 PySpark old/new pairs written by Claude from Spark's NULL-semantics docs page, one untuned run: 9/9 result-changing edits caught, 0/10 pure refactors flagged (small, same-author set). Files that import PySpark are no longer claimed by the pandas/Polars adapters.
- **Snowflake/BigQuery divergences from vendor docs**: 186 doc-sourced cases (`benchmark/dialect_docs`, one untuned run: 158 match, 9 approximate, 10 differ, 9 unsupported), a divergence list with links (`docs/DIALECT_DIVERGENCES.md`) and three new transfer-note rules (BigQuery INSTR with position/occurrence, MOD/DIV by zero, EXTRACT(WEEK)); those rules were added after seeing the failures (tuned).
- **SQL equivalence: optional proof stage before sampling** (`src/fixwitness/sqlprove.py`): when both queries reduce to the same statement under 11 sound rewrite rules (GROUP/ORDER BY ordinals, comparison flips, `BETWEEN`, IN-list and AND/OR order over plain predicates, `NOT NOT`, `COUNT(1)`, `CASE ... ELSE NULL`, union branch order, top-level ORDER BY when order is not part of the result), the verdict is `proved equivalent (stage, rules used)` in milliseconds and no inputs run; anything else is sampled as before. `--no-prove` turns it off. Numbers: `benchmark/proof_stage/README.md`.
- **Real multi-table dbt projects**: a project that pins `require-dbt-version` to a newer dbt compiles anyway; source samples in nested folders (`seeds/<source>/`) are found; large source tables (tens of thousands of rows) are cut to rows that still join (keys found by value), so a check takes seconds, not minutes; ISO timestamps in samples are typed as timestamps; a new `orphan-key` input points one row's key at no row of the other table. Measured on 17 jaffle-shop models: `benchmark/realmodels/RESULTS.md`.
- **SQL equivalence: string literals and your own rows**: text columns now get strings built from the literals, LIKE patterns and regex/split arguments in the queries (the literal alone, inside other text, a different prefix such as `msg=` for `g=`, near-misses), so a rewrite that only differs on text containing the searched-for string is caught (dbt-utils #980 case). New `--rows FILE_OR_DIR` (JSON or `<table>.csv`) tries your sample rows first and is stored in the proof for replay.
- **Dialect transfer notes and probe battery**: `dialect transfer:` notes for Snowflake and BigQuery SQL (the verdict is from DuckDB; constructs known to differ are listed with probe ids), 92 probes in `benchmark/transfer/`, and `docs/DIALECT_COMPAT.md`.
- **Version-diff mode** (`fixwitness version-diff FILE.py:f --before "pandas==1.0.3" --after current`): the same code under an old and a new pandas or Polars pin; any output difference is reported with the smallest input. See `benchmark/version_diff/README.md`.
- **SQL equivalence: join fan-out and coverage gaps**: generated inputs now share join keys across tables with 1, 2 or 3 rows per key (catches fan-out and `SUM(DISTINCT)` fixes), and an `equivalent` result lists changed WHERE/JOIN/CASE conditions the inputs never made true or never made false (`coverage` in the record).
- **Whole-pipeline and schema/config report** (`fixwitness pipeline-diff OLD_MANIFEST NEW_MANIFEST`, also inside every dbt `check` report): every model added, removed or edited, the models downstream of each change, which affected models the data run did not compare, column removed / added / renamed / retyped, a downstream model that still reads a removed column, seed changes, contract changes, materialization/schema/incremental settings, and a plain list of what was NOT checked. Needs no data. Numbers and caveats: `benchmark/pipeline_changes/README.md`.
- **Receipt fields**: every proof carries `reason_code` (`NO_DIFFERENCE`, `SAMPLE_DIFFERS`, `INPUT_DIFFERS`, `EDGE_CASE_ONLY`, `NOT_EXERCISABLE`, ...; listed in `docs/proof.schema.json`) and a `coverage` note when the sample does not exercise the change, the same from the CLI, the GitHub Action and the MCP server. They sit outside `proof_id`: older proofs replay unchanged.
- **PR gate**: the Action's comment answers first (verdict, one sentence, smallest input, how to reproduce), REVIEW warns and exits 0, FAIL exits 1, `.fixwitness/**/proof.json` is uploaded. See `docs/ci/`. Release smoke test: `scripts/release_smoke.sh`.
- **SQL dialect auto-detection**, always said in the report: from the dbt manifest's adapter, from the dbt profile's adapter (profiles.yml; only when every target uses the same one), or from words only one dialect has (`zeroifnull`, `safe_cast`, `select top`...). Checked first by translating the original with sqlglot; dropped, with a note, if that fails. `--dialect` wins. A failed original now names its first error and the `--dialect` fix.
- First-run help: a script's named data file is its sample, hints show in the terminal report, and bare `fixwitness` prints usage. See docs/FIRST_RUN_NOTES.md.
- `--time-budget SECONDS` (default 600, 0 = no limit): a check always finishes. When the cases would take longer than the budget (estimated from the original's measured run on the sample), the most varied run first (one per column and category) and the report says `ran N of M cases to stay within 10 minutes`; a case still unstarted when the time is up is left out. A replay runs the same cases.
- `--profile migration` for rewrites between libraries or dialects (pandas -> Polars, one SQL dialect to another): numbers are compared by value
  and crashes on malformed text are review findings; a changed value still fails. On a small author-written benchmark of 17 pandas -> Polars
  migrations it caught 9 of 9 wrong ones and flagged 0 of 8 correct ones (default settings flag 8 of 8). See benchmark/migration/RESULTS.md.
- `--same-numbers`: "1" and "1.0", "1e+30" and "1e30" are the same number (exact decimal equality; a lost digit still differs).
- `--strict-robustness`: fail a data change that crashes on malformed text (otherwise a review finding).
- **Not exercisable with this data**: a PASS becomes INCONCLUSIVE when the change tests a value no input has, or reads a column empty in every input.
- **Precondition synthesis** (SQL/dbt): a value the change tests that no input has is given to its column; and for each value the SQL compares a
  column with, two rows get it, so a join or filter can fan out. On Fivetran's dbt packages this added one hand-confirmed catch in a held-out half.
- More rows per case when the first 3 give the original no output (rolling windows), in CSV script mode.
- A weekly CI check on 13 real dbt packages with hand-verified outcomes.

### Changed
- The confidence score counts the distinct kinds of change checked, not raw inputs, and every PASS report says it is not a proof
  (small samples now score lower: the demo went from about 96 to 67).
- `-0.0` and `0.0` compare equal.

### Fixed
- Memory: SQL cases no longer each hold a copy of every table (a 16.8 MB seed made a check grow past 5 GB).
- A crash on an ordinary value of a numeric column (a division by zero on 0) is always a failure, never a robustness finding.

### Measured (real-package study, Fivetran dbt packages; study/RUN8_COMPARISON.md)
- Real bug fixes: 23 of 63 checked are hand-confirmed catches (37%). Real refactors: 2 flagged in 22 checked, both real; no false alarm.

## 0.4.0
See the v0.4.0 release on GitHub.
