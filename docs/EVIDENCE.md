# Evidence index

An honest index of what this project can document. Each claim gives its source file or public link, and a status:

- **V**: re-checked by a command or a live GitHub query while writing this file (4 Dec 2026).
- **H**: taken from the project's own records (a file in this repo, or a message from the owner). Not re-run here.
- **U**: unverified or reported second-hand. Treat as a lead, not a fact.

Nothing here was submitted to a third party by this file. Where a claim depends on another project's maintainers, it says so.

## 1. The tool

- fixwitness checks whether a change to data-transformation code (SQL, dbt, pandas, Polars) changed output it should not have. It runs both versions on generated inputs and reports the smallest input where they differ.
- Source: `README.md`, `src/`. Status: **V** (the code is in the repo; tests run in CI on Python 3.11 to 3.13).

## 2. Fivetran dbt packages

### 2a. Real bug fixes in released packages (benchmark)

*Not re-run on 13 Dec 2026:* the Fivetran study needs the package clones and the held-out rows (not read here). It is a committed record from 2 Dec 2026, not a current measurement; the re-runnable SQL numbers are in benchmark/BASELINE.md.

- **27 of 63 known real bug fixes caught (43%)**, each read by hand against its release note. Current code, run 15 (2 Dec 2026). Source: `study/RUN15_COMPARISON.md`, `README.md` (line about "27 of 63"). Status: **H**.
- **11 of 32 on the held-out half (34%)**. That is 11 divided by 32. The held-out half was never used for tuning. Source: `study/RUN15_COMPARISON.md`. Status: **H** (the number is also in `README.md`). The held-out rows are not reproduced in this file.
- Earlier runs gave lower counts (for example 24 of 63 at run 9, `study/RUN9_COMPARISON.md`). `docs/CTO_BRIEF.md` still shows the run 9 number and is out of date.
- Misses are explained case by case in `study/MISSED_BUGS.md`. Status: **H**.
- Not claimed: a catch rate beyond these numbers, or any measured adoption.

### 2b. Scan of open pull requests (62 PRs, 14 packages)

- Outcomes: 21 PASS, 20 FAIL, 21 not checked. Confirmed real regressions: **0**. Three FAILs are unclear and need a maintainer's view: jira #114, workday #39, workday #45. Source: `study/SCAN1_FINDINGS.md`, `study/RUN15_COMPARISON.md`. Status: **H**.
- Caveats written in the source: PR state was inferred from merge refs, not read from GitHub; nothing was replayed locally; "intended" means the PR text says so, not that the change is correct.
- Not claimed: any new bug in Fivetran code.

### 2c. Zendesk two-line bug (`dbt_zendesk`, issue #284)

- Bug: `zendesk__ticket_summary` counts unreplied tickets with `total_agent_replies < 0`. That value is never negative, so both `unreplied_ticket_count` and `unreplied_unsolved_ticket_count` are always 0.
- Reproduction on DuckDB with the integration seeds: the new integrity test fails on `main`, and the two-line fix makes it pass. Nothing else in `zendesk__ticket_summary` changes across 283 generated inputs. Source: `benchmark/realrepo/open_issues/zendesk-284/PR.md`, with logs in the linked folder on branch `dev-0.6`. Status: **H** (CI run on 24 Nov 2026, not re-run here).
- Pull request on the Fivetran repo: the owner opened `fivetran/dbt_zendesk` PR #306 with this fix. On 3 Dec 2026 the Fivetran maintainer fivetran-savage replied that it was already addressed in a patch release (v1.11.1) going out that day, closed the PR unmerged and wrote "we welcome additional contributions". The CLA check on the PR reads "All committers have signed the CLA". On 5 Dec 2026 the owner added a short comment stating the tool reproduced the bug independently. Source: the PR #306 page as pasted by the owner on 5 Dec 2026 and the maintainer comment fetched from GitHub the same day. Status: **V** for the maintainer's reply and the closed state (the owner read these on GitHub on 5 Dec 2026); the issue #284 was open before this work began, and the v1.11.1 changelog credits another contributor, so this is not a first discovery.
- What this supports: an independent maintainer confirmed the bug was real. What it does not support: a merged contribution. The PR was closed unmerged.

## 3. pandas case study (GH#59350)

- Public issue: groupby-resample with `on=` returns values in the wrong rows when the index is out of order.
- Reproduced on pandas 3.1.2. Root cause located in `pandas/core/groupby/grouper.py`. Candidate fix and regression test written. Source: `docs/case-studies/pandas-gh59350.md` (in PR #39; this file is on that branch until #39 merges). Status: **H**.
- Not submitted upstream. Upstream PR pandas-dev/pandas#72257 already exists for this issue.
- The candidate patch, as written, breaks two existing tests in a patched copy of pandas 3.1.2: `test_groupby_resample_on_api_with_getitem` and `test_resample_groupby_agg`. Status: **H**. The case study says this plainly.

## 4. FinQuant (numpy 2.3 dtype fix)

- Pull request https://github.com/fmilthaler/FinQuant/pull/140, opened by the owner as a draft. It is pending maintainer review; CI is waiting for maintainer approval. It is **not merged**. Source: project memory and owner's message. Status: **U** for the current PR state (not checked from here, since other repositories are not reachable from this session).
- AI disclosure: AI-assisted; the owner reviewed and applied the change.

## 5. Merged in this repo on 4 Dec 2026 (V)

Squash-merged after review, with CI green on each head commit: #38 (deterministic budget test), #34 (pre-commit hook), #36 (browser playground), #35 (action metadata), #37 (beachhead study, partial). PR #39 (pandas case study) is merged only once its CI finishes.

Caveat on #37: it is a partial study. Only pandas M10 has fixwitness verdicts; pandas M11 and all PySpark checks are not finished. The full test suite was not run for it, so run `python -m pytest -q tests` before relying on it.

Caveat on #38: the time-budget check can return PASS when some cases did not run. The output says "ran N of M", but the verdict does not. This is a product decision for the owner and is not changed here.

## 6. Mutation benchmark (synthetic)

- 68 injected mistakes that change the output (2 more are equivalent and excluded), plus 22 correct rewrites. Source: `benchmark/mutation/RESULTS.md`. Status: **H**.
- FAIL caught **60 of 68 (88%)**. FAIL or REVIEW caught **63 of 68**. A plain sample test caught 50 of 68. A correct rewrite was flagged FAIL once in 22.
- The rule that makes REVIEW was chosen on M01 to M06 and reported on M07 to M11. REVIEW means "read this": it is not a pass.
- Not claimed: real-world rates on this kind of benchmark.

## 7. Not claimed

- Any user or company adoption.
- Any merged upstream contribution to Fivetran, pandas or FinQuant.
- That fixwitness found the Zendesk bug first. It is an independent reproduction of a bug the maintainers had already fixed in v1.11.1.
- Any catch rate outside the numbers above.
- Any PyPI release or tag.
