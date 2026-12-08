# Plan: whole-pipeline edits (check_edits)

Milestone served: locked scope, milestone 2 (independent check of AI-agent edits to dbt/SQL/pandas/Polars). Owner chose
"whole-pipeline edits" on 8 Dec. Builds on PR 93 (check_edit, one file) and PR 94 (manifest schema/config diff).

## Gap today
`check_edit` takes one file and compares it as if its inputs never change. An agent (or a refactor prompt) usually edits
several files at once, and a change in model A reaches the models that read A. Today two edited files that read each other
are each checked against an unchanged neighbour, which is the wrong question, and unedited dependents are never looked at.

## Build (small, one new module)
`fixwitness check-edits [paths...]` and MCP `check_edits`:
1. Changed set = given paths, or `git diff` + untracked files against a base (default HEAD).
2. Project graph = every `.sql` under the git root whose name (file stem) another file reads as a table.
3. For each edited model and each model downstream of an edit (old graph and new graph), inline the project models
   (old versions for the old side, new versions for the new side) down to base tables, then run the existing sql-equiv
   engine on old vs new. Verdict per model: DIFFERS (output changes), SAME (absorbed or unchanged), UNVERIFIED (with fix).
4. Deleted model still read by others: reported without data. `.py` files are checked one by one with check_edit.
5. One overall status and one text an agent can read; replayable record per DIFFERS.
Not in this PR: dbt Jinja (use compiled SQL, or the existing pipeline-diff for manifests), pandas pipelines across files.

## Measure (untuned, one run, cases written by Claude from public dbt/SQL docs patterns, same-author caveat)
~16 multi-file scenarios (staging filter change reaching a mart, join fan-out in a middle model, two files edited together
that cancel out, rename of a column read downstream, dependent that absorbs a change, pure refactor across files, deleted
model). Compare with check_edit per file alone (baseline). No holdout rows read.
Drop rule for this lane: whole-pipeline adds catches over per-file check_edit on fewer than 3 cases, or >1 false alarm in the controls.

## Self-review (before building)
- Risk: inlining changes semantics (name capture, ORDER BY in subqueries, CTE name clash). Mitigation: skip refs shadowed by a
  CTE, cap depth 6, say UNVERIFIED on parse failure rather than guessing.
- Risk: schema missing for base tables. Mitigation: never guess for composed queries; UNVERIFIED with the exact fix.
- Risk: claiming more than shown. Output states "evidence on generated inputs", lists models not checked.
- Scope: no new product surface beyond one command and one MCP tool; stays inside locked scope.

## "Scope 8 out of 10" (owner, 8 Dec) - defined so it can be measured
Scope 8 = whole-pipeline edits (several models edited together, downstream propagation, deleted/renamed models; schema and config
changes via pipeline-diff on manifests) are checked and:
1. caught >= 80% on cases written from public patterns, untuned, one run, author labelled;
2. false alarms <= 1 in 15 on controls;
3. verdicts do not depend on the Python hash seed;
4. limits are printed with every answer (Jinja, tests/docs, outside readers, same-name models, generated inputs only).
Status after set B (Claude-written, same author, small SQL): 1 met at 15/15; 2 met on A+B controls (1/16), not on B alone (1/12);
3 met on tested seeds; 4 met. Not shown: real projects with dbt Jinja (needs compile), pandas pipelines across files, warehouse-only
behaviour. Independent cases (not written by us) are still missing, so the number is a floor on the machinery, not on accuracy in the wild.

## Update: real commits (jaffle-shop, 8 Dec)
10 real commits from a public dbt project (labels by Claude from the diffs before the run, single labeller). First run untuned: 2/7 changes
caught, 3/3 controls clean, rest UNVERIFIED because of two tool bugs only real dbt SQL showed (generic-dialect writer, CTE named like its model).
After fixing them (tuned on these cases): 7/7 and 3/3. Sets A/B unchanged. Honest scope score: about 7.5/10; the 8 needs a second real project
and a blind label review, and the tuned 7/7 is not an untuned number.

## Update 2: second real project and blind review
Classic jaffle_shop, all 20 models commits, untuned one run: 6 ran (14 excluded by the pre-declared bind rule): 1/1 changes caught, 5/5 controls clean.
Blind Haiku review of both projects' 30 commits: agrees with every label on the commits that were measured. Honest scope score 8/10 on
"works on real dbt history without false alarms", with the caveats: two projects, 16 real cases ran, one labeller plus one blind model reviewer
(no human), mostly formatting/alias commits in the classic project, and the catch rate on real changes is 7/7 tuned (2/7 untuned) on jaffle-shop and 1/1 on classic.
