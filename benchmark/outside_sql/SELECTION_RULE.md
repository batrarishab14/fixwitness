# Outside .sql diff audit: selection rule (frozen before any run)

Purpose: measure how often `fixwitness verify old.sql new.sql` (PR 137, main 07dce5f) can actually check
real outside .sql changes. Cases are NOT written by us; the rule is mechanical, no hand picking.
Measured once, untuned. Run date 2026-12-11.

Repos (fixed list, written before looking at any diff; 8): mozilla/bigquery-etl (dialect bigquery),
PostHog/posthog (clickhouse), gitlabhq/gitlabhq (postgres), mattermost/mattermost (postgres),
metabase/metabase (postgres), dbt-labs/dbt-project-evaluator (none), elementary-data/elementary (none),
dbt-labs/dbt-utils (none).
Excluded in advance: tobymao/sqlglot (its .sql files are parser test fixtures, not queries).
Dialect is the fixed value above for every case of that repo; it is never changed per case.

Commits: default branch, no merge commits, author date 2025-12-11 or later, newest first.
A commit qualifies if it touches exactly one .sql file in total and that change is a modification (status M)
with non-empty old and new content that differ.
Selection: round-robin over the 8 repos (one commit per repo per round, in the order listed above),
until 50 cases are picked or the repos run out. Shortfall is reported, not filled.
No exclusion for Jinja/templating: cases with {{ or {% are kept and reported as their own stratum
("templated"); the headline "runnable" number is quoted both for all cases and for plain SQL only.

Run: `fixwitness verify old.sql new.sql --dialect <repo dialect> --seed 0` (defaults otherwise), once.
Verdicts as printed: PASS, FAIL_DIVERGENCE, NEEDS_SCHEMA, UNSURE (anything else, incl. crash, is "ERROR").
"Runnable" = PASS or FAIL_DIVERGENCE (a definite answer). FAIL_DIVERGENCE is reviewed by hand and checked
for duplicates with GitHub search before it is called a find. Nothing is filed.

Amendment (same day, before any case was selected or seen): git log runs with --no-renames for speed; a rename shows as delete+add (2 files) and was excluded anyway, so the selected set is unchanged in meaning.
