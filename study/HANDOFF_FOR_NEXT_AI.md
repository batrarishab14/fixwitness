# FIXWITNESS HANDOFF FOR THE NEXT AI (written 27 Nov 2026, ~19:40 UTC)

Self-contained: read this whole file, then continue from "NEXT STEPS". Everything below was checked against git/GitHub/CI in
the session that wrote it, unless marked INFERRED or UNVERIFIED. If you cannot verify something, say so; never round up.

## 1. What this is and why it matters
fixwitness (github.com/batrarishab14/fixwitness, the user's own repo, MIT) checks a change to SQL / dbt / pandas / PySpark code:
it runs the original and the changed code on ~300 generated edge-case inputs and reports where the output differs. No expected
output is needed. Pitch: "See what your code change does to the numbers before it ships."
The user's real goal: outside-verifiable recognition (EB-1A evidence) by solving real problems: merged fixes in widely used
products, real users, a paper. Judge every piece of work by: solves a real problem, easy to adopt, reliable, verifiable.
Honest state: ZERO outside users, one ready-but-unsubmitted outside fix (Zendesk #284). Hardening work is not evidence by itself.

## 2. Rules from the user (follow strictly)
- Verify every number before reporting it; separate VERIFIED from INFERRED. Never assume.
- Commits authored as `Rishab Batra <batrarishab14@gmail.com>`; trailer `Co-Authored-By:` naming YOUR model. No Morgan Stanley material anywhere.
- Never open a PR / issue / comment on someone else's repo without explicit go-ahead. Never merge any branch unless the user says so.
- Save continuously (commit + push) and update a status file after every step.
- One item at a time, in order. The user reads on a phone and wants short answers, ETAs when asked, and plain English.
- The user is near a weekly usage limit (warning, not blocked; resets Thu 3 Dec 20:00 UTC). Prefer cheap steps; do not poll CI.

## 3. Repo and branch state (VERIFIED 27 Nov)
- **UPDATE 27 Nov 20:50 UTC: PR #2 was MERGED into main by the user's instruction ("merge it if it adds value"); main HEAD is now e33db04.** All checks were green on its last commit (a582481). CI on main after the merge was not yet checked at this point. Wherever this file says PR #2 is a draft or unmerged, that is out of date. The branch `claude/fixwitness-memory-leak-8ej3fi` was restarted from the new main for further docs work.
- exercise-check, exercise-synthesis and mutation-bench are still unmerged; each may now need `main` merged into it (study/DEVLOG_v0.6.md will conflict with exercise-synthesis).
- `main` HEAD b5945cb, CI green. Contains fixwitness 0.6 (PR #1 merged) and the Claude Skill at `.claude/skills/fixwitness-check/SKILL.md`.
- `claude/fixwitness-memory-leak-8ej3fi` = DRAFT PR #2 into main (head 4e77fb3, docs-only on top of ddeec08). Memory-runaway fix. See section 4.
  CI: last fully green commit 723ae81 (tests + data, push + PR). Checks on ddeec08 were still running at hand-off (`data` takes ~90 min). Check them first.
- Unmerged, all CI green when last checked, user decides on merging: `exercise-check` ("not exercisable with this data" check instead of a silent PASS),
  `exercise-synthesis` (includes exercise-check; adds value synthesis + a CI job `install-from-github`), `mutation-bench`
  (27 mutants from 6 author-written SQL queries on SQLite; fixwitness caught 18/18 non-equivalent; SMALL sample, author-written).
  PR #2 merges cleanly into mutation-bench; into exercise-synthesis only `study/DEVLOG_v0.6.md` conflicts (both append to it).
- Other branches: `study-results` (110 rows of the exercise-synthesis study run; force-pushed by every full study run), `study-results-only`
  (NEW: the six shard-5 candidates), `diag-tmp` (throwaway diagnostics, never merge), `dev-0.6` (merged).

## 4. This session's main result: memory runaway FIXED (VERIFIED)
Study shard 5 killed its runner on every run. Cause: every SQL case stored a JSON bundle of ALL input tables, built before the 300-case cap;
dbt_jira's comment.csv seed is 16.8 MB, so fixwitness passed 5 GB. A user project with one big seed would hit this too.
Fix: `Case.content` may be a function (`cases._Content`); SQL cases share one tables dict (`sql.lazy_bundle`). jira@v1.10.3 now finishes:
PASS, peak ~783 MB, 288 valid inputs, 0 changed (234 marked "unstable": the original's own output varied between runs; NOT investigated).
Regression test `test_cases_do_not_each_hold_every_table` fails on old code (176 MB for 90 cases) and passes now. Full suite: 128 passed, 19 skipped.
Guard: `benchmark/realrepo/run_study.py --memory-gb` (default 8) records an out-of-memory candidate as "could not run" instead of killing the shard.
`study.yml`: a run with `only=...` now saves to `study-results-only`, not over `study-results`.
Benchmarks: run_sql_bench and run_complex_bench give IDENTICAL results on main's code and on PR #2 (14 complex cases ran; pandas/polars/pyarrow cases
skipped locally for lack of libraries). The committed benchmark result files are out of date vs main itself (they predate the `pairs` category); not regenerated.

## 5. Study facts (VERIFIED unless marked)
- Run 5 (Fivetran dbt packages): bug fixes 63 of 71 checked; 31 flagged (49%, upper bound); hand-read against release notes: 22 confirmed (35%), 3 same model
  field not named, 4 unclear, 2 not the bug; 32 missed; 8 not checked. Refactors: 25 of 39 checked, 2 flagged, both real, 14 not checked. Files: benchmark/realrepo/runs/run5/.
- 9 of 9 checked misses share one cause: the package's own integration-test seed data lacks the row combination the bug needs (e.g. zero "Accounts Payable"
  rows). Not a fixwitness generation gap. 22 of the 32 misses are still undiagnosed. (lever-43, fivetran_log@v0.6.4, quickbooks@v0.5.3/v0.9.1/v1.6.2/v1.9.2, zendesk@v0.8.1/v1.0.1/v1.5.1.)
- Study with exercise-synthesis (run 45962989074, 110 rows): bug FAIL 31->32 (new: quickbooks@v0.5.3, matches hand diagnosis; NOT yet hand-read), 9 silent PASSes became
  "not exercisable". Refactor FAIL stayed 2 (no new false alarms). Do NOT quote a new catch rate until hand-read.
- Six shard-5 candidates, run 46053580295 on PR #2's branch (no "not exercisable" check, so NOT comparable to the 110): jira@v1.10.3 PASS, pendo@v1.4.0 PASS,
  zendesk@v0.18.1 PASS, fivetran_log@v2.1.0 and shopify_source@v0.15.0 "no compiled SQL changed", quickbooks@v0.5.1 FAIL (50 differences; `unique_id` replaced by
  `transaction_id` in quickbooks__general_ledger; the release note mentions that index change but its stated bug is duplicate records) = UNCLEAR, not a confirmed catch.
- Non-dbt: SQLMesh/Dagster history has almost no usable SQL bug-fix pairs. OpenBB PR #7807 (commit c6d097b27, Yang-Zhang volatility counted overnight variance twice) is a real
  pandas fix: `benchmark/nondbt/openbb_yang_zhang/` (build.py rebuilds it from an OpenBB clone; OpenBB is Apache-2.0; code deliberately not copied). fixwitness FAIL on 170 of 208 inputs at
  window 2. RETROSPECTIVE: someone else already fixed it; not a new find. I also read OpenBB's Parkinson, Garman-Klass, Hodges-Tompkins, Sharpe, Sortino, Omega, skew, kurtosis: they match their definitions, no bug found.
- Competitors: Datafold data-diff archived May 2024; Recce (dbt PR validation, Apache-2.0, ~484 stars).

## 6. Known fixwitness weaknesses (VERIFIED, not yet fixed)
1. [PARTLY FIXED 27 Nov, PR #2: CSV script mode only, `core._widen`; verified on the OpenBB case at window 30: 207 of 208 inputs; suite 139 passed, 10 skipped (pandas installed, so more ran than before). NOT fixed for SQL/JSON/Parquet/DataFrame-function mode.] Cases vary only the FIRST 3 ROWS. Rolling-window code (default window 30, most finance/time-series code) gets almost no useful cases: at window 5, 1 of 208 inputs showed the change; at window 2, 170.
   Fix idea: use more rows when the code needs them, and report "not enough rows to exercise this" instead of PASS.
2. Report wording says "rows added or lost" when only values changed.
3. Skill install fallback `pip install git+https://github.com/batrarishab14/fixwitness.git` is UNVERIFIED on a normal-network machine (the sandbox cannot reach PyPI for build deps; CI job `install-from-github` on exercise-synthesis tests it in a clean venv).
4. The "unstable" outputs on jira (234 of 288) are unexplained.

## 7. Environment notes and traps learned
- Sandbox: no `gh` for most things but `gh run`/`gh api` worked; `git push -u origin <branch>` works. hub.getdbt.com is BLOCKED, so `dbt deps` fails locally: use a shim that copies fivetran_utils 0.4.14, spark_utils 0.3.5, dbt_utils 1.3.3
  from GitHub and writes a package-lock.yml (see how it was done in the git history of this session's notes; CI uses real `dbt deps`). Local reproduction needs Postgres 16 (`service postgresql start`, user ci/ci, db test) and
  `FIXWITNESS_STUDY_WAREHOUSE=postgres://ci@localhost:5432/test`. Study = Postgres, NOT DuckDB: testing a package with plain DuckDB gives misleading crashes (an earlier session wasted time on this).
- CI has `concurrency: cancel-in-progress`: pushing a new commit cancels the 90-minute `data` run of the previous one. Use `[skip ci]` in docs-only commits.
- Every full study run force-pushes `study-results` (an `only=` run on this branch now writes `study-results-only`). Study artifacts cannot be downloaded from the sandbox; use the `collect` job's branch instead.
- Comparing "main vs branch" in a benchmark: use `git worktree` plus `PYTHONPATH=<worktree>/src`, because fixwitness is installed editable; a plain `cd` runs the wrong code (this caught one invalid run).
- A GitHub event's `head_sha` can be an older commit; check the current head before concluding anything.
- A quoted licence must be checked, not assumed (an AGPL claim about OpenBB was wrong; it is Apache-2.0).

## 8. NEXT STEPS (in order; do one at a time, report each)
1. Check CI on PR #2's head (tests + data). If green, tell the user it is ready; DO NOT merge.
2. Hand-read the new quickbooks@v0.5.3 FAIL (exercise-synthesis study) and quickbooks@v0.5.1 against their release notes; update counts only if verified.
3. Fix weakness 1 (rolling-window / row budget) and 2 on a new branch with a regression test; re-run the OpenBB Yang-Zhang case at window 30 to prove it.
4. Find still-open bugs: run fixwitness on recent refactor commits in widely used non-dbt products (candidates to fit-check, none verified to have bugs: Umami, Lago (Rails, ClickHouse not supported), OpenBB, Metabase/Superset/Lightdash).
   Goal 3-5 merged fixes. The user approves every PR.
5. Adoption (Phase 1): browser playground on GitHub Pages (Pyodide), GitHub Marketplace Action PR comment, pre-commit hook, MCP registry listing. `fixwitness check` with no args already checks the whole git change; `fixwitness doctor`, `fixwitness ui` and MCP-registry publishing on release already exist: do NOT rebuild them.
6. USER-ONLY steps (remind, never do): submit Zendesk #284 PR from the fork batrarishab14/dbt_zendesk branch `fix-unreplied-ticket-count` (commit b29ef3e; text in benchmark/realrepo/open_issues/zendesk-284/PR.md); create release v0.6.0; add PyPI pending publisher (project `fixwitness`, workflow `publish.yml`, environment `pypi`); create GitHub environment `pypi`; enable Pages (main, /docs); decide merges of PR #2, exercise-check, exercise-synthesis, mutation-bench.
7. Later: arXiv/IST paper, one article (validate venue first), talks, launch with ONE real story ("ran it on N products, found X wrong-number bugs, Y merged"): Show HN, r/dataengineering, dbt Slack.
8. After every step append to study/STATUS_*.md (or this file) and push.

## 9. Open question the user has not answered
Whether to start with step 4 (find still-open bugs in popular non-dbt products) or step 3 (fix the rolling-window limit). My recommendation: step 3 first (small, makes finance/time-series results trustworthy), then step 4.

## 10. OpenBB bug search, 27 Nov evening (VERIFIED by reading; nothing sent to OpenBB)
- OpenBB's recent history has almost no clean refactor/fix pairs (large "[Feature]" merge commits), so a before/after sweep is not practical there.
- Read and checked against published definitions: Parkinson, Garman-Klass, Rogers-Satchell, Hodges-Tompkins, standard deviation, Yang-Zhang (already fixed upstream),
  Clenow momentum, cones, Sharpe, Sortino, Omega, skew, kurtosis, Fibonacci direction logic: no bug found.
- ONE minor lead: `calculate_fib_levels` (openbb_technical/helpers.py:587) uses `[0, 0.235, 0.382, 0.5, 0.618, 0.65, 1]`. The standard Fibonacci retracement ratio is 0.236
  (0.2360679...), and 0.65 is not a standard level (0.786 is). Effect: the 23.5% level is off by 0.1% of the price range. It has been in the code since OpenBB Platform v4 (2023).
  Also hard-coded in the charting plugin and a test constant. Low impact; whether upstream already knows is UNVERIFIED (issues not searchable from the sandbox). Do not open anything without the user's approval.
- Conclusion: reading well-reviewed formulas finds little. Better yield needs either tools on code nobody has reviewed, or contributing where maintainers already want fixes.

## 11. UPDATE 28 Nov ~05:30 UTC: where things stand (supersedes anything above that says otherwise)
- MERGED into main (c3dcd2c, CI green): PR #1, PR #2 (memory fix + rolling-window fix), PR #3 (`exercise-check`). Still UNMERGED: `exercise-synthesis`, `mutation-bench`.
- Working branch `claude/fixwitness-memory-leak-8ej3fi` (head 69d99f3 or later, ahead of main, NO open PR yet) holds: migration benchmark (benchmark/migration/), CTO review (study/CTO_REVIEW_2026-11-28.md,
  the 90-day plan E1-E6/A1-A3/R1-R2), and E1 part 1: a data change that only CRASHES on malformed-text input (categories numeric-format, whitespace, pairs, delimiter-mix, shell-metachar, csv-structure,
  unicode, long, punctuation, quotes, date-format) is a robustness finding (review), not a FAIL; changed values still FAIL; `--strict-robustness` restores the old behaviour; "-0.0" == "0.0".
- Why not "ignore all malformed-text categories": hand-read study catches: 2 of 22 confirmed catches (fivetran_log@v1.4.1, stripe@v0.14.1) show only such categories in run 5, so a blunt rule could lose them.
- E1 NOT yet verified: the migration benchmark must show correct pandas->Polars rewrites PASS and wrong ones FAIL, and the study must show no lost catches / no new false alarms.
- IN-FLIGHT runs (the container restarts now and then and kills background jobs; they are RESUMABLE, finished variants are kept):
  1. baseline, OLD code (main checkout): `cd /home/user/fixwitness && python benchmark/migration/run_migration_bench.py --workers 4` (work dir /tmp/fw-migration-work, log mig_run4.log in the scratchpad)
  2. E1, NEW code: `cd <worktree of 69d99f3> && PYTHONPATH=<worktree>/src python benchmark/migration/run_migration_bench.py --workers 2 --work /tmp/fw-migration-work-e1`
  Each writes benchmark/migration/results.csv and prints three settings (default, tuned, tuned2). Commit the results with a short RESULTS.md (verified numbers only). Run 1 (old code, two settings) is saved as
  benchmark/migration/results_run1_two_settings.csv: 9/9 wrong migrations caught, 8/8 CORRECT migrations also flagged (false alarms), sample test caught 8/9.
- Do NOT edit src/ in /home/user/fixwitness while run 1 is going (it executes that tree); develop in a `git worktree` with PYTHONPATH.
- Next: compare the two runs; if E1 works, run the study refactor + bug candidates on the branch; then E2 (precondition synthesis, merge/re-validate exercise-synthesis), E3 honest confidence, E4 speed, E5 nightly corpus, E6 PR Action.
- User decisions pending: merge exercise-synthesis / mutation-bench; Zendesk #284 PR; PyPI release; Pages; open issue links for a second upstream fix (I cannot read issues on other repos).

## 12. UPDATE 28 Nov 1:15 PM EST (supersedes sections 3 and 11 where they conflict)
- MERGED into main, all CI green: PR #1, #2, #3, and PR #4 (64ff597): `--profile migration`, `--same-numbers`, robustness findings (a data change that
  only crashes on malformed text is a review finding; not for repairs or file-structure categories; `--strict-robustness` restores it), the pandas->Polars
  migration benchmark (benchmark/migration/, CI workflow migration-bench, results on branch migration-results) and the CTO review.
- Migration benchmark result (CI, commit 7f71d51): 9/9 wrong migrations caught in every setting; correct migrations wrongly flagged: previous code 8/8, default 4/8,
  tuned 2/8, `--profile migration` 0/8. LIMITS: author-written, 8 tasks, one library pair, profile fitted after seeing the runs. See benchmark/migration/RESULTS.md.
- NOT measured: the real-package study (catch rate, false alarms) with the new code. It has not been re-run.
- Still unmerged: `exercise-synthesis` (includes exercise-check, which is already in main via PR #3, so expect conflicts), `mutation-bench`.
- Working branch `claude/fixwitness-memory-leak-8ej3fi` was restarted from main after PR #4.
- The sandbox container restarts every ~30-60 min and wipes /tmp: run heavy jobs on GitHub Actions (benchmark/study workflows), not here.
- Next (CTO review section 5): E3 honest confidence score, E6 PR-comment GitHub Action, re-run the real-package study on CI, E4 speed, E5 nightly corpus; then E2 precondition synthesis and the paper.
- User-only: Zendesk #284 PR, PyPI release (+ `pypi` environment, trusted publisher), enable GitHub Pages, decide on exercise-synthesis / mutation-bench, give open-issue links for a second upstream fix.

## 13. UPDATE 28 Nov 3:30 PM EST
- PR #5 (honest confidence score, "not a proof" under every PASS) MERGED (4c4d6ce). main CI green.
- Study re-run 6 (116 rows) compared with run 5: 21 of 22 confirmed catches kept, no new refactor false alarm, 13 silent PASSes became "not exercisable". One catch LOST,
  stripe@v0.14.1, because my robustness rule demoted a crash on quantity = 0 (a valid number, category numeric-format). Fixed in PR #6 (a value that fits its numeric column is never demoted).
  See study/RUN6_COMPARISON.md. After PR #6 merges: re-run only=stripe@v0.14.1,fivetran_log@v1.4.1 on CI and confirm; and the migration bench must still show 0/8 false alarms (migration-bench workflow runs on push).
- Next: E6 PR-comment GitHub Action; E4 speed; E5 nightly corpus; then E2 and the paper. Lesson: after any change to what counts as a failure, re-run the real-package study, not only the synthetic benchmark.

## 14. UPDATE 28 Nov 5:45 PM EST
- PR #6 merged (2c88277): stripe@v0.14.1 catch restored; confirmed on the real study (run 46191429535): stripe FAIL, fivetran_log@v1.4.1 FAIL. All 22 hand-confirmed catches kept.
- CORRECTION: the PR-comment GitHub Action (E6) already exists (action.yml, used in ci.yml). Adoption is gated on the v0.6.0 release (user step), not code.
- New (PR #7): weekly real-package regression check, `.github/workflows/regression.yml` + benchmark/realrepo/regression.csv (13 packages, outcomes verified) + check_regression.py.
  Against study run 6 it flags exactly the lost stripe catch. Add to it only outcomes you verified by hand.
- Still unmerged: exercise-synthesis, mutation-bench. User-only: release v0.6.0 + PyPI, Pages, Zendesk #284 PR.

## 15. UPDATE 28 Nov 6:30 PM EST (latest; read this first)
- MERGED into main today, each with CI green on its final commit: PR #2 (memory fix + rolling windows), #3 (exercise-check), #4 (`--profile migration`, `--same-numbers`, robustness findings, migration benchmark),
  #5 (honest confidence score), #6 (stripe@v0.14.1 catch restored), #7 (weekly real-package regression check; 13 of 13 as expected). main = 7e0add9.
- OPEN: PR #8 (README matches the product), branch claude/fixwitness-memory-leak-8ej3fi, head 8a29134 plus this handoff note; docs only. Merge when tests + data are green on 8a29134.
- Verified numbers (do not round up): study run 6 (116 candidates, main 64ff597): 21 of 22 hand-confirmed catches kept, stripe@v0.14.1 lost then restored by PR #6 and confirmed (run 46191429535),
  no new refactor FAIL, 13 silent PASSes became "not exercisable". Migration benchmark (8 correct + 9 wrong pandas->Polars rewrites, author-written): `--profile migration` 9/9 caught, 0/8 correct flagged;
  default settings 9/9 caught, 8/8 correct flagged; plain sample test 8/9 caught. NOT measured: a full study re-run on the final main code; a catch rate beyond the 22-of-63 hand-confirmed.
- STILL UNMERGED: `exercise-synthesis` (the main accuracy lever: synthesises rows a bug needs), `mutation-bench`. A scheduled check (8:10 PM EST) assesses exercise-synthesis against main; merge only if the full suite,
  CI, a full study re-run (no confirmed catch lost, no new refactor FAIL, new FAILs hand-read) and the regression check all hold.
- CORRECTION: the PR-comment GitHub Action already exists (action.yml); adoption is gated on the v0.6.0 release.
- USER-ONLY: create release v0.6.0 + PyPI trusted publisher (project fixwitness, workflow publish.yml, environment pypi), enable GitHub Pages (main, /docs), submit the Zendesk #284 PR
  (fork batrarishab14/dbt_zendesk branch fix-unreplied-ticket-count, text in benchmark/realrepo/open_issues/zendesk-284/PR.md), send open-issue links for a second upstream fix.
- Operating notes: the sandbox restarts every ~30-60 min and wipes /tmp (recreate /tmp/fw: python3 -m venv /tmp/fw && pip install -e . pandas polars pytest dbt-core dbt-duckdb sqlglot);
  run heavy jobs on GitHub (study, migration-bench, regression workflows); full test suite (about 9 min) before every code push; never skip tests; times in EST for the user.
