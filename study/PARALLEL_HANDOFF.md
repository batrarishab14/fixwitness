# fixwitness: parallel work handoff (30 Nov 2026)

For a second AI chat (Claude Code, Gemini or other). Read all of it before starting.

## 1. Connect
**Claude Code on the web** (easiest): open claude.ai/code. Pick the repository `batrarishab14/fixwitness`. GitHub access is already linked there.
If GitHub access is denied, connect it at claude.ai (Settings, then Connectors, then GitHub). Then install the Claude GitHub App on the repository.

**Gemini CLI or any local AI** on the owner's computer:
```
gh auth login                      # once, as the repository owner
git clone https://github.com/batrarishab14/fixwitness && cd fixwitness
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]" pandas duckdb sqlglot   # optional extras the tests use
python -m pytest -q tests          # about 6-8 minutes; must pass before any push
```

## 2. Rules (from the owner; do not break them)
- **Never push to `main`.** Work on your own branch, `claude/<topic>` or `gemini/<topic>`, and open a draft pull request.
- **Start every branch from the latest `main`:** `git fetch origin && git checkout -b <branch> origin/main`.
  A branch started from a stale `main` cost an hour on 29 Nov.
- Run the full test suite before every push.
- Merge only when CI is green on the final commit, the full suite passed, and every number is verified.
- **Report only numbers you computed from files in the repository.** Say "not measured" otherwise. Keep verified facts separate from guesses.
- Never open issues or PRs, and never comment, on anyone else's repository. Never contact anyone outside.
- No material from any employer. Commits are authored by Rishab Batra (the repository owner).

## 3. Where things are
- Tool: `src/fixwitness/`. Tests: `tests/test_fixwitness.py`.
- Real-package study: `benchmark/realrepo/`, 116 releases of Fivetran dbt packages.
  - Run it on GitHub Actions with the `study` workflow: Actions, then study, then "Run workflow", choosing your branch.
  - Leave `only` empty for all packages. Put e.g. `intercom@v0.9.1,linkedin@v0.6.1` to run just those.
  - Results land on branch `study-results` for a full run, or `study-results-only` for a run with `only` set.
- Hand-read labels: `benchmark/realrepo/runs/run5/bug_inspections.csv`. `matches` means a confirmed catch.
- Held-out split: commit b65408b, file `benchmark/realrepo/holdout.csv`.
  - **Tune on the `tune` half only.** Report the held-out half last.
- Current numbers:
  - Confirmed catches 24 of 63 (38%); held-out half 11 of 32.
  - Refactors: 0 false alarms (2 flagged, both real).
  - Run 9 results (the baseline to compare against): branch `study-results-run23`.
- Misses already diagnosed: `study/MISSES_TUNE_HALF.md` on branch `claude/exp-trigger`, plus `study/MISSED_BUGS.md`.

## 4. Work packages (independent; take one)

### W1: accuracy, linkedin@v0.6.1 and marketo@v0.9.1 (tune half)
- Both are bugs with a duplicate key or version. A generator that should cover them exists, but both still PASS.
- intercom@v0.9.1 had the same symptom. Its cause was that the key linker did not match `conversation_id` to `conversation_history_data`. The fix is on branch `claude/exp-names2`, function `_names_for` in `src/fixwitness/sql.py`.
- Method that worked:
  1. Do a blobless clone of the package: `git clone --filter=blob:none https://github.com/fivetran/dbt_linkedin`.
  2. Read `git diff <parent> <commit> -- models`. The commit and parent are in `benchmark/realrepo/candidates.csv`.
  3. Read the seed CSVs in `integration_tests/seeds/`.
  4. Read the run's `proof.json` on the study-results branch, especially the `cases` list and the `notes`.
  5. Find why no case gives the rows the bug needs.
- Done when: the cause is written down, with a fix and a unit test if there is one. A full study run shows the gain, no lost catch and no new refactor difference, compared with `study-results-run23`.

### W2: business case, the migration demo
- Build `examples/migration_dialect/`, a query written for one warehouse and its translation for another, with one real dialect pitfall.
  - Example: `DATEDIFF` argument order differs between Snowflake and Databricks.
  - Example: a hash-based surrogate key that differs between warehouses.
- Show that `fixwitness check` catches it on DuckDB, with the smallest input, and that row-count and sum checks pass it.
- Sources for the pitfalls:
  - fgarofalo56.github.io/csa-inabox/migrations/snowflake/tutorial-dbt-snowflake-to-fabric/
  - community.databricks.com R1 case study ("847 models, 12 weeks")
- Done when: the example runs with one command, there is a test for it, and the README has a short section with the real output.

## 5. Launch (target: Monday 30 Nov)
Owner steps (about 15 minutes):
1. On pypi.org, add a pending trusted publisher: project `fixwitness`, owner `batrarishab14`, repository `fixwitness`, workflow `publish.yml`, environment `pypi`.
2. GitHub repository settings, Environments: create `pypi`.
3. GitHub repository settings, Pages: branch `main`, folder `/docs`.

Then an AI creates the release `v0.6.0` on `main`, watches `publish.yml`, and checks `pip install fixwitness` in a clean virtual environment.
Launch post drafts are in `docs/launch/POSTS.md`. Update their numbers to the current ones before posting. The owner posts them.

## 6. Status, 30 Nov 2026, 12:20 AM EST (verified)
- Merged to `main` tonight: #15 (pandas scripts about 19x faster, plain report, attacks opt-in), #16 (table-name linking:
  intercom@v0.9.1 caught), #18 (`--after-dialect`, Snowflake to Databricks demo in `examples/migration_dialect`).
- **Confirmed catches on main: 25 of 63 (40%)** (run 12, `study-results-run33`; study/RUN12_COMPARISON.md). Refactors: 2 FAIL,
  both real. Held-out half 11 of 32 (unchanged; all of tonight's catches are in the tune half).
- PR #17 (W1, linkedin and marketo): run 34 (`study-results-run34`) adds linkedin@v0.6.1, read against its release note as the bug
  (would be 26 of 63). But marketo@v0.9.1 now times out (1500 s; it ran in 624 s before): a reliability regression. Not merged.
  The W1 session was asked to bound marketo's run time without losing linkedin.

## 7. Fast check set and rules for parallel accuracy work (30 Nov 2026)
A full study run uses all 20 GitHub runner slots for about 35-40 minutes, so parallel full runs queue behind each other.
Use the **fast set** first: the 13 regression packages plus the 17 tune-half misses (30 candidates, about 10-15 minutes):
```
asana@v1.4.0,fivetran_log@v1.4.1,fivetran_log@v2.4.0-a1,google_ads@v0.9.1,google_ads@v1.3.1,google_ads_source@v0.9.3,hubspot@v1.9.3,iterable@v1.5.0,jira@v1.10.3,klaviyo@v1.1.1,linkedin@v0.6.1,marketo@v0.9.1,marketo_source@v0.7.2,pendo@v1.4.0,quickbooks@v0.12.2,quickbooks@v0.14.1,quickbooks@v0.15.0,quickbooks@v0.18.1,quickbooks@v0.5.3,quickbooks@v0.9.1,quickbooks@v1.6.2,quickbooks@v1.9.2,sage_intacct@v0.5.0,salesforce@v1.0.2,salesforce@v1.1.1,shopify_source@v0.8.1,shopify_source@v0.8.3,stripe@v0.14.1,workday@v0.1.1,zendesk_source@v0.18.1
```
Run it with workflow `study.yml`, input `only` = that list (results go to branch `study-results-only`; each run overwrites the
last, so read yours right after it finishes and copy it to your own branch `study-results-<topic>`). Full run only once the fast set is clean.
- Held-out misses must NOT be read or tuned on. Diagnose and tune on the `tune` half only (`benchmark/realrepo/holdout.csv`, commit b65408b).
- A change that loses a confirmed catch, adds a refactor difference, or makes any package slower than 2x its run-33 time does not merge.
- Time of each candidate is the `seconds` column of results.csv (baseline: branch `study-results-run33`).

## 8. Change of direction (30 Nov 2026, 1:00 AM EST, decided by the owner)
Chasing a higher catch rate on the packages' own tiny test seeds (25 of 63) is stopped (tracks A1 and A2 archived).
The product is judged on "I changed or migrated this code: did my numbers change?":
- C1: a mistake-injection benchmark on realistic-size data (real models, correct rewrites, injected realistic mistakes; catch rate and false-alarm rate).
- C2: dbt upgrade checking (the same project built under two dbt versions; compare the published models).
- D1: a SQL dialect migration pack (more real pitfalls, a corpus of correct and wrong rewrites, measured catch and false-alarm rates).
- B1: usability and adaptiveness (time budget, zero-config first run, dialect auto-detect).
Rules in section 2 still apply. A number is reported only when computed from files in the repository by a command anyone can rerun.

## 9. Status, 30 Nov 2026, 6:30 AM EST (verified)
Merged to `main` since section 6: #19 `--dbt-upgrade` (DuckDB; clean-venv rerun reproduced FAIL on duckdb 1.1.3 vs 2.0.1, proof replays; a PYTHONPATH bug that
hid every difference was found and fixed), #20 launch assets, #21 time budget + zero-config + dialect auto-detect (study run 14: no outcome changed),
#22 linkedin pairs (26 of 63, 41%), #23 mistake-injection benchmark, #24 dialect pack, #25 docs. Checks on the merged `main` (aee9974): 6 of 6 green, including the full test suite on 3 Python versions. (A local full run of the merged tree was lost to a container restart; the CI run covers it.)
- Real bug fixes caught: 26 of 63 (41%); held-out half 11 of 32; 0 false alarms in 26 refactors.
- Benchmarks (committed results files): 63 of 68 injected mistakes caught vs 50 for the plain sample test, but 10 of 22 correct rewrites flagged (benchmark/mutation);
  15 of 19 wrong dialect rewrites caught, 4 of 19 correct flagged, running the sample once 16 and 2 (benchmark/dialects).
- Not done: PyPI release (needs the owner's trusted-publisher setup), real Snowflake/Databricks runs, outside users, Gemini/Jules (not available in the owner's region),
  packages E1 (PR gate), E2 (library migration pack), E4 (safer runs), A1, A2, F1 (study/GEMINI_TASKS.md).
- Next product idea, supported by the benchmark: a 'review' level for differences that appear only on inputs the real data does not contain (the 45% false-alarm rate).
