## fixwitness: INCONCLUSIVE (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | not checked | `dbt compile` failed in integration_tests: [ERROR]: Encountered an error: / Runtime Error / Compilation Error in model int_jira__user_metrics (models/intermediate/int_jira__user_metrics.sql) / 'dbt.context.macros.MacroNamespace object' has no attribute 'percentile'. This can happen when calling a ma |

`integration_tests (dbt project)`:

```
Running with dbt=1.12.7
Registered adapter: postgres=1.11.0
Found 22 seeds, 61 models, 2 analyses, 40 data tests, 18 sources, 681 macros

Concurrency: 4 threads (target='postgres')

[ERROR]: Encountered an error:
Runtime Error
  Compilation Error in model int_jira__user_metrics (models/intermediate/int_jira__user_metrics.sql)
    'dbt.context.macros.MacroNamespace object' has no attribute 'percentile'. This can happen when calling a macro that does not exist. Check for typos and/or install package dependencies with "dbt deps".
```

To see what is missing and the command that fixes it: `fixwitness doctor`.
