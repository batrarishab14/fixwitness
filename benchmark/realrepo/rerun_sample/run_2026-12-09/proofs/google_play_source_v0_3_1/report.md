## fixwitness: INCONCLUSIVE (2 checks)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | PASS 99/100 | - |
| `google_play_source_v0_3_1 (dbt project)` | dbt | not checked | no sample for the dbt source(s) google_play.financial_stats_subscriptions_country, google_play.stats_crashes_app_version, google_play.stats_crashes_os_version, google_play.stats_crashes_overview, google_play.stats_installs_app_version, google_play.stats_installs_country, google_play.stats_installs_d |

Not checked: `.buildkite/hooks/pre-command` (CI configuration); `CHANGELOG.md` (documentation); `docs/catalog.json` (not code); `docs/index.html` (not code); `docs/manifest.json` (not code); `docs/run_results.json` (not code)


To see what is missing and the command that fixes it: `fixwitness doctor`.
