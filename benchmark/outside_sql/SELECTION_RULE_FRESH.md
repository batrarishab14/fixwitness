# Outside .sql audit, FRESH set (frozen before any fix and before any run)

Purpose: an untuned number after the blocker fixes. Written by outside maintainers; selected mechanically.
Disjoint from set 1 by construction: set 1 used commits dated 2025-12-11 or later; this set uses commits dated
2025-01-01 up to 2025-12-10 (clones of dbt-core, doris, starrocks, supabase, discourse, cockroach, vitess are
shallow since 2025-01-01).

Repos (fixed, 10): mozilla/bigquery-etl (bigquery), PostHog/posthog (clickhouse), supabase/supabase (postgres),
discourse/discourse (postgres), cockroachdb/cockroach (postgres), apache/doris (mysql), StarRocks/starrocks (mysql),
vitessio/vitess (mysql), dbt-labs/dbt-core (none), metabase/metabase (postgres).
Commits: no merges, author date in the window, touches exactly one file in total, a modified .sql,
old and new non-empty and different, and NO templating ("{{" or "{%" anywhere) -> plain SQL only.
Selection: round-robin over repos in the listed order, newest first, until 50 or exhausted. Shortfall reported.
Run once, untuned, after the three blocker fixes merge: `fixwitness verify old new --dialect <fixed repo dialect> --seed 0`.
