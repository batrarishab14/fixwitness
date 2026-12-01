## fixwitness: INCONCLUSIVE (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | not checked | `dbt deps` failed in integration_tests: [ERROR]: Encountered an error: / Internal Error / Error checking out spec='None' for repo https://github.com/Project-Rouge/dbt_xero_source / Cloning into 'c916a0b47e0fbb75ec68489348b2c6b8'... |

`integration_tests (dbt project)`:

```
Running with dbt=1.12.7
[ERROR]: Encountered an error:
Internal Error
  Error checking out spec='None' for repo https://github.com/Project-Rouge/dbt_xero_source
  Cloning into 'c916a0b47e0fbb75ec68489348b2c6b8'...
  fatal: could not read Username for 'https://github.com': No such device or address
```

To see what is missing and the command that fixes it: `fixwitness doctor`.
