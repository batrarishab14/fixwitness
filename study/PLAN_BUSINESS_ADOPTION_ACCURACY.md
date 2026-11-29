# Plan: business use case, adoption and accuracy (written 28 Nov 2026)

Starting point (verified): reliability and honesty improved this week; **accuracy did not move (22 of 63 real bug fixes
hand-confirmed, 35%)** and **adoption is zero** (no PyPI release, no outside users). This plan targets those two plus a sharper
business case. Owner per item: **R** = Rishab, **C** = Claude (engineering in this repo). Weeks start Mon 30 Nov.

## 1. Business use case: lead with one painful, timely job

**Problem with today's pitch:** "evidence that an automated fix did what it claims" covers security fixes, self-healing repairs
and data changes. A reader cannot tell in 10 seconds who it is for, and our evidence exists only for data changes.

**New lead use case: "Did the upgrade or migration change my numbers?"**
- **Why now (verified):** dbt's own CLI prints "dbt v2 is available, and is the default for new installations ... Existing v1 project -
  upgrade guide" (seen when installing dbt-core 1.12.7 in this project's CI sandbox, 27 Nov). Every existing dbt project faces that upgrade.
  Library migrations (pandas -> Polars), warehouse moves (Snowflake <-> BigQuery/Databricks) and AI-written refactors are the same question.
- **Why fixwitness fits:** a migration should change nothing, so any difference is a finding (clear pass/fail). Our measured precision is
  best exactly there: 2 of 2 real refactor flags were real; `--profile migration` flagged 0 of 8 correct rewrites (small, author-written benchmark).
- **What competitors do (from earlier research, re-check before quoting):** dbt unit tests need hand-written expected rows; data-diff tools
  (Recce; Datafold's open-source data-diff was archived May 2024) compare against data you already have. fixwitness generates the edge cases
  your data does not contain, and needs no expected output.

**Second use case (keep, do not lead):** a PR check for AI-written SQL/dbt changes. The GitHub Action already posts a comment.

**Validate before building more (R, week 1-2):** ask 8-10 analytics engineers (dbt Community Slack, LinkedIn, former colleagues outside
your employer) three questions: (1) the last time a change or upgrade silently changed a number, what did it cost? (2) how do you check an
upgrade today? (3) would you run a one-command check in CI? Write the answers down verbatim. **Kill signal:** if fewer than 3 of 10 have
had the problem in the last year, the use case is weaker than assumed; re-think before marketing.

## 2. Product work that serves the use case (C)

| # | Work | Done when (measured) | Effort |
|---|---|---|---|
| P1 | **Upgrade mode**: same project, two toolchains (e.g. dbt v1 vs v2, pandas 2 vs 3): `fixwitness check --before-env <venv or command> --after-env ...` reusing `run_after`. | One public dbt package compared on two dbt versions in CI, with a report; differences hand-read | 2-3 days |
| P2 | **Migration profile by default when a migration is detected** (two different libraries or dialects on the two sides), with a note saying so | Migration benchmark: default = profile results | 0.5 day |
| P3 | **Speed for PR use**: compare only models downstream of the change, reuse the base build | Typical dbt PR under 2 minutes in CI; jira package under 3 | 2 days |
| P4 | **First-run experience**: `fixwitness check` prints the 3 most useful lines first (verdict, the one finding, how to reproduce); `fixwitness doctor` tells exactly what to install | A new user on a clean machine gets a result in under 5 minutes (R tests it Monday) | 1 day |

## 3. Accuracy: raise the 35% without fooling ourselves (C, Opus for design and hand-reads)

**Root cause (verified on 9 of 9 diagnosed misses):** the sample data lacks the row combination the bug needs. So the lever is
*generating the rows*, not more single-cell mutations.

| # | Work | Done when |
|---|---|---|
| A1 | **Re-validate and merge `exercise-synthesis`** (gives the tested-but-absent value to its column) against current main | Full suite + CI + full study re-run: no confirmed catch lost, no new refactor FAIL, every new FAIL hand-read |
| A2 | **Precondition synthesis from the SQL** (sqlglot): for each join add a second child row per parent (fan-out); for each `where col = 'X'` add rows with X and a second row of the same type; for window functions add ties on the partition/order keys; for each foreign key make one row point at an existing parent | Each of the 9 hand-diagnosed misses becomes a unit fixture that the generator now exposes |
| A3 | **Use the project's own dbt tests as generators** (accepted_values, relationships, unique) to create valid edge rows, not only as filters | Measured on the study |
| A4 | **Honest measurement**: split the 63 bug fixes into a tuning half and a held-out half *before* A2; report both. Add real bug fixes released after the freeze (`after_freeze.csv`) as a second held-out set | Held-out catch rate reported next to the tuning rate |

**Target (a hypothesis, not a promise):** confirmed catches from 22 of 63 to 30+ on the held-out half, with zero new refactor false alarms.
**Kill / pivot:** if A1+A2 leave the held-out rate under ~45%, stop presenting fixwitness as a bug finder; present it as a migration and
refactor checker (where precision is high) plus the research finding.

## 4. Adoption and marketing (mostly R; C prepares material)

**Monday (R, ~30 min):** release v0.6.0, PyPI trusted publisher, GitHub Pages, Zendesk #284 PR. Then (C) verify `pip install fixwitness`
on a clean machine in CI and fix anything that breaks.

**Weeks 1-3: be findable and easy to try**
- GitHub Marketplace listing for the Action (R clicks publish; C writes the listing text).
- MCP registry listing (automatic from `publish.yml` on release; C verifies it appears).
- Playground on GitHub Pages works and is linked from the README's first screen (C checks after Pages is on).
- A 60-second demo GIF/video in the README: a dbt change that silently changes a number, caught with one command (C scripts it; R records).

**Weeks 2-5: one strong story, told in the right places**
- **The story:** "We ran a differential checker on 116 real releases of Fivetran's dbt packages. Here's what their own tests miss and why."
  Lead with the finding (fixtures lack the rows the bug needs), not the tool. Every number from the study, with the limits.
- **Where:** one long post (your blog or dev.to/Medium, R decides), then short versions for r/dataengineering, the dbt Community Slack
  (the channel where tools are allowed, read its rules first), LinkedIn, Locally Optimistic, and Hacker News (Show HN only once PyPI
  install and the playground work).
- **Talks:** submit the story to a dbt meetup and a data-engineering conference CFP (R checks dates; virtual meetups first).
- **Do not:** cold-message maintainers in bulk, post the same text everywhere on one day, or claim a catch rate that is not hand-read.

**Weeks 2-6: credibility through upstream fixes**
- R sends 5-10 links to open bug issues in widely used dbt packages (C cannot read other repos' issues). C reproduces each with fixwitness,
  writes the fix, the test and the proof on a branch. R reviews and submits each PR. Target: 3 merged in 6 weeks.
- Each merged fix becomes a line in an evidence log anyone can check (link to the merged PR + the fixwitness proof).

**Metrics to track weekly (C keeps a table in the repo; numbers only from their source):** PyPI downloads, GitHub stars and forks,
repositories using the Action (GitHub "used by"), issues or PRs from people other than R, merged upstream fixes, interview answers (section 1).

## 5. Evidence for EB-1A (R decides with the attorney; C prepares)
- **Public benchmark with a DOI** (the 116 real releases + labels + harness + migration benchmark), so others can cite and reuse it (C, week 3-4).
- **Paper** on the empirical finding and the method (C drafts weeks 4-6; R picks the venue after checking it is peer-reviewed and not pay-to-publish).
- **Merged upstream fixes** and **outside users' issues** (section 4) are the independent evidence; the tool alone is not.

## 6. Six-week timeline

| Week (from) | R | C |
|---|---|---|
| 1 (30 Nov) | Release + PyPI + Pages + Zendesk PR; start interviews; send issue links | Verify install; P2; A4 split; A1 re-validation |
| 2 (7 Dec) | Interviews done; Marketplace listing | A2 precondition synthesis; demo script; first upstream-fix branches |
| 3 (14 Dec) | Record demo; submit 1-2 upstream PRs | Study re-run, hand-read; P1 upgrade mode; benchmark DOI package |
| 4 (21 Dec) | Publish the story post; meetup CFP | P3 speed; respond to issues; paper outline |
| 5 (28 Dec) | Short posts in communities; Show HN if install + playground work | Fix what users report; paper draft |
| 6 (4 Jan) | Review metrics; decide continue / pivot (kill criteria above) | Evidence log; paper revision |

## 7. Honest risks
- The dbt v2 upgrade wedge is an inference from one CLI message; how much v2 changes outputs is unknown until P1 runs on real packages.
- Interviews may show the pain is smaller than assumed; then the plan changes before marketing spend.
- Accuracy gains from A2 may be modest; the held-out set will tell, and we will publish whatever it says.
- Community posts can be ignored; one strong story with real numbers beats many weak posts.
