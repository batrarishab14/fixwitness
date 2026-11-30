# Launch posts (drafts, not posted)

Post only after `pip install fixwitness` works (PyPI) and the v0.6.0 release exists. Every number below is verified in this repo
(study/RUN8_COMPARISON.md, benchmark/realrepo/runs/run5/RESULTS.md, benchmark/migration/RESULTS.md). Re-check them on the day.
Do not add a claim that is not in those files. If the Zendesk #284 PR is merged by then, add one line with its link; until then, say nothing about it.

---

## Show HN

**Title:** Show HN: fixwitness – see what a SQL/dbt/pandas change does to data you don't have yet

We took 116 real releases of Fivetran's public dbt packages (bug fixes and refactors, chosen from their changelogs and frozen before
anything ran) and asked: would a differential checker that needs no expected outputs have caught the bugs the maintainers later fixed?

fixwitness runs the original and the changed version on about 300 edge-case inputs built from the sample data the repository already
has (NULLs, repeated keys, case and whitespace variants, boundary numbers and times, two rows sharing a value a join depends on), compares
the outputs cell by cell, and reports the smallest input that shows each difference.

Results with default settings on Postgres:
- Real bug fixes: 23 of 63 checkable ones caught, each read against its release note (37%).
- Real refactors: 2 differences in 22 checkable releases, both real; no false alarm.

The more interesting result is why the other bugs were missed. In every miss we diagnosed (10 of them), the package's own test data
did not contain the rows the bug needs: a second account of a type, two policies on one ticket, a foreign key that points at a real row.
No test, and no tool that only mutates the existing rows, can find a bug like that. So fixwitness now generates some of those rows from the
SQL itself, and says "not exercisable with this data" instead of a silent PASS when it cannot reach the change.

`pip install fixwitness`, then `fixwitness check` in a git repo (or the GitHub Action for a PR comment). Method, every result and the
corpus: https://github.com/batrarishab14/fixwitness

What it is not: a proof (it's differential testing; a PASS means no difference on these inputs), or a replacement for dbt tests (it uses
them: inputs that break your tests are reviewed, not failed). Feedback on misses is the most useful thing you can send.

---

## r/dataengineering

**Title:** Your dbt test seeds probably can't catch your next bug. We checked 116 real releases of Fivetran's packages.

(Same body as Show HN, shortened: lead with the fixture finding, then the 23 of 63 and no false alarms, then the one-line install. Link to
study/RUN8_COMPARISON.md for the numbers. Ask: "how do you test dbt upgrades and migrations today?")

---

## dbt Community Slack (the channel where sharing tools is allowed; read its rules first)

> We ran a differential checker on 116 real releases of Fivetran's dbt packages: it caught 23 of 63 real bug fixes with no false alarm on
> refactors, and every miss we diagnosed came down to the integration-test seeds lacking the rows the bug needs. Open source:
> github.com/batrarishab14/fixwitness. Curious how others test upgrades (dbt v2 is now the default for new installs).

---

## LinkedIn

> Most data bugs aren't missed because tests are bad. They're missed because the test data never contains the situation the bug needs.
> We checked 116 real releases of widely used dbt packages: in every miss we diagnosed, the fixture lacked the rows. I built fixwitness
> to find what a change does to data you don't have yet: 23 of 63 real bug fixes caught, no false alarms on refactors.
> Method and data: github.com/batrarishab14/fixwitness

---

## Demo script (60 seconds, for a GIF or video)

1. A dbt model changes `count(*)` to `count(o.amount)`. The project's tests pass.
2. `fixwitness check` -> FAIL: "If an `orders` row has an empty `amount`, `orders` for 'east' changes from 1 to 0", with the 2-row input.
3. `fixwitness check --profile migration` on a pandas -> Polars rewrite that keeps the NULL group -> FAIL with the one row that shows it.
4. End on the GitHub Action comment on a pull request.
