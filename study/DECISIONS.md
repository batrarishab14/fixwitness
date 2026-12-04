# Decisions log (owner decisions; newest first)

## 4 Dec 2026: package name, interim install, expanded scope (owner: "Do it", in reply to the 3 Dec handoff)
- **Package name:** publish on PyPI as **`fixwitness-data`**. Changed in pyproject.toml, server.json (PyPI identifier),
  publish.yml, README, docs, launch drafts and CHANGELOG. The command `fixwitness`, the import name `fixwitness`, the MCP
  server name `io.github.batrarishab14/fixwitness` and the GitHub repository name stay the same. CITATION.cff names the tool,
  not the package, so it is unchanged. `fixwitness-data` was still free on PyPI on 4 Dec 2026
  (`curl -s -o /dev/null -w '%{http_code}' https://pypi.org/pypi/fixwitness-data/json` gave 404).
  **Still not done (owner steps):** PyPI trusted publisher for `fixwitness-data`, GitHub environment `pypi`, a release tag.
- **Interim install line:** until the release, every install line (README, Claude Skill, docs, launch drafts) is the GitHub
  install. The Skill no longer tries `pip install fixwitness`, which installs adondada/fixwitness, a different project.
  Extras from GitHub must use the new name: `pip install "fixwitness-data[duckdb] @ git+https://github.com/batrarishab14/fixwitness"`
  (pip rejects a direct reference whose name does not match the package).
- **Scope, expanded (owner's wish of 3 Dec):** the problem is the generic one, "did my change to data-processing code change
  what it should not?", not only dbt on DuckDB. Until each ecosystem is measured, the claims stay those of 2 Dec below.
  - Proposed design (assumption, not built): three swappable layers, run / generate inputs / compare, with an adapter per
    ecosystem.
  - Order (assumption): a measured beachhead study per ecosystem before claiming it. SQL and dbt: strengthen (measured today);
    DataFrames, pandas and PySpark: the largest gap, study first; pipeline scripts: partly done.
  - Rule: never claim an ecosystem in public text without its own measured study in the repository. Breadth without per-ecosystem
    proof weakens the evidence.

## 1 Dec 2026: the package name waits for the scope
- **Why it matters:** the PyPI name `fixwitness` belongs to another project (adondada/fixwitness, "Prove that a regression test actually detects the bug your patch fixes", versions 0.1.0 and 1.0.0, uploaded 2026-08-06). `pip install fixwitness` installs theirs, and a trusted publisher for that name cannot work.
- **Decision (owner):** the scope of the product will expand first; the name is chosen after that, to fit the wider scope. **Do not register any PyPI name, create the `pypi` publisher, or tag a release until the owner says so.** Do not rewrite install lines yet.
- **Naming checklist for later:** (1) free on PyPI, GitHub, and a domain; (2) no trademark conflict (search before deciding); (3) fits the expanded scope, not only dbt or SQL; (4) short and pronounceable; (5) the command the user types can stay the same or change with a documented alias.
- Candidates that were free on PyPI on 1 Dec 2026 (re-check before use): fixwitness-check, fixwitness-diff, fixwitness-cli, fixwitness-dbt, fixwitness-tool.
- A rename of the GitHub repository keeps redirects; the Zendesk pull request and the paper link to batrarishab14/fixwitness, so record any rename in CHANGELOG.md and CITATION.cff.

## 1 Dec 2026: other decisions
- Zendesk #284: pull request submitted by the owner (fivetran/dbt_zendesk#306). Say nothing public about it until merged.
- Gemini/Jules: not available in the owner's region; Gemini CLI works only with a free key and a small model; Gemini work is limited to text tasks and cards in study/GEMINI_TASK_CARDS.md.
- Weekly Claude usage: owner allowed spending up to about 95%. Be lean; no polling.
- Build chats may start only on code that PR #26 did not touch (merged on 1 Dec); all numbers reported must come from a command.

## 2 Dec 2026: scope and package name (decided by the owner's delegation; nothing registered yet)
- **Scope to sell:** deterministic differential verification for changes to data transformation code: dbt models, standalone .sql and .py (pandas, Polars) scripts. It runs locally: SQL is translated to DuckDB with sqlglot (many dialects), so it needs no warehouse account or credentials.
  Verified: Postgres (real packages), DuckDB. NOT verified on Snowflake, BigQuery or Databricks themselves: never say "works on all databases"; say "checks SQL written for many dialects, locally, with no warehouse access" and show the dialect benchmark limits (benchmark/dialects/RESULTS.md).
- **Package name:** keep the brand `fixwitness` and the command `fixwitness`; publish on PyPI as **`fixwitness-data`** (free on PyPI on 2 Dec 2026, also free: fixwitness-sql, fixwitness-parity, datawitness, dbwitness, tablewitness, changewitness, diffwitness, fixparity). Re-check availability immediately before registering; trademark search not done. Revisit a full rename only after launch feedback (another PyPI project already uses "fixwitness").
- **Not done yet (about 1 hour of work and a full test run):** change the package name in pyproject.toml, server.json, and the install lines in README, docs and launch drafts; then the owner does the PyPI steps in docs/RELEASE_CHECKLIST.md with the name filled in.
- **Fivetran dbt_zendesk #305 (their own fix, v1.11.1) changes the same two lines as our #306.** Our pull request is redundant; the finding was independently confirmed by the maintainers' fix. Do not claim credit for the fix; say the tool's finding matched what the maintainers shipped. Suggested: a short polite comment on #306, then close it.
- **PR #31 (receipts, PR gate) reviewed, not merged (owner decides):** code sound, study on its earlier commit shows no outcome change, 12 checks green; the Action's new output folder is `.fixwitness` (was `fixwitness-report`); the Action was not run end to end on GitHub.
