## fixwitness: INCONCLUSIVE (2 checks)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | not checked | `dbt compile` failed in integration_tests: Encountered an error: / Compilation Error / Model 'model.zendesk_source.stg_zendesk__user_tag_tmp' (models/tmp/stg_zendesk__user_tag_tmp.sql) depends on a node named 'user_tag_data' which was not found / [WARNING][DeprecationsSummary]: Deprecated functional |
| `zendesk_source_v0_4_2 (dbt project)` | dbt | not checked | no sample for the dbt source(s) zendesk.ticket, zendesk.user: put a CSV named after each table in the project's seeds/ or data/ folder, or pass --table ticket=FILE |

Not checked: `CHANGELOG.md` (documentation)

`integration_tests (dbt project)`:

```
Running with dbt=1.11.17
Registered adapter: postgres=1.11.0
[WARNING]: Deprecated functionality
The `source-paths` config has been renamed to `model-paths`. Please update your
`dbt_project.yml` configuration to reflect this change.
[WARNING]: Deprecated functionality
The `data-paths` config has been renamed to `seed-paths`. Please update your
`dbt_project.yml` configuration to reflect this change.
Unable to do partial parsing because saved manifest not found. Starting full parse.
Encountered an error:
Compilation Error
  Model 'model.zendesk_source.stg_zendesk__user_tag_tmp' (models/tmp/stg_zendesk__user_tag_tmp.sql) depends on a node named 'user_tag_data' which was not found
[WARNING][DeprecationsSummary]: Deprecated functionality
Summary of encountered deprecations:
```

To see what is missing and the command that fixes it: `fixwitness doctor`.
