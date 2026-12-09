## fixwitness: INCONCLUSIVE (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | not checked | no dbt model's compiled SQL changed between the two versions |

Not checked: `.buildkite/scripts/run_models.sh` (CI configuration); `CHANGELOG.md` (documentation); `DECISIONLOG.md` (documentation); `README.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code); `docs/run_results.json` (not code)

To see what is missing and the command that fixes it: `fixwitness doctor`.
