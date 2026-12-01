## fixwitness: INCONCLUSIVE (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | not checked | `dbt compile` failed in integration_tests: [ERROR]: Encountered an error: / Runtime Error / Compilation Error in model shopify__transactions (models/rest/shopify__transactions.sql) / 'dbt.context.macros.MacroNamespace object' has no attribute 'json_parse'. This can happen when calling a macro that d |

`integration_tests (dbt project)`:

```
Running with dbt=1.12.7
Registered adapter: postgres=1.11.0
Found 95 seeds, 240 models, 198 data tests, 87 sources, 765 macros

Concurrency: 4 threads (target='postgres')

[ERROR]: Encountered an error:
Runtime Error
  Compilation Error in model shopify__transactions (models/rest/shopify__transactions.sql)
    'dbt.context.macros.MacroNamespace object' has no attribute 'json_parse'. This can happen when calling a macro that does not exist. Check for typos and/or install package dependencies with "dbt deps".
```

To see what is missing and the command that fixes it: `fixwitness doctor`.
