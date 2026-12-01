## fixwitness: INCONCLUSIVE (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | not checked | `dbt compile` failed in integration_tests: [ERROR]: Encountered an error: / Runtime Error / Compilation Error in model int_zendesk__sla_policy_applied (models/sla_policy/int_zendesk__sla_policy_applied.sql) / 'dbt.context.macros.MacroNamespace object' has no attribute 'json_parse'. This can happen w |

`integration_tests (dbt project)`:

```
Running with dbt=1.12.7
Registered adapter: postgres=1.11.0
Found 23 seeds, 88 models, 1 operation, 13 data tests, 20 sources, 706 macros

Concurrency: 4 threads (target='postgres')

[ERROR]: Encountered an error:
Runtime Error
  Compilation Error in model int_zendesk__sla_policy_applied (models/sla_policy/int_zendesk__sla_policy_applied.sql)
    'dbt.context.macros.MacroNamespace object' has no attribute 'json_parse'. This can happen when calling a macro that does not exist. Check for typos and/or install package dependencies with "dbt deps".
```

To see what is missing and the command that fixes it: `fixwitness doctor`.
