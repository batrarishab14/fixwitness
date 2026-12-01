## fixwitness: INCONCLUSIVE (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | not checked | `dbt parse` failed in integration_tests: [ERROR]: Encountered an error: / Compilation Error in model zendesk__ticket_backlog (models/zendesk__ticket_backlog.sql) / argument of type 'bool' is not iterable |

Not checked: `CHANGELOG.md` (documentation); `DECISIONLOG.md` (documentation); `README.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code)

`integration_tests (dbt project)`:

```
Running with dbt=1.12.7
Registered adapter: postgres=1.11.0
Unable to do partial parsing because saved manifest not found. Starting full parse.
[ERROR]: Encountered an error:
Compilation Error in model zendesk__ticket_backlog (models/zendesk__ticket_backlog.sql)
  argument of type 'bool' is not iterable
```

To see what is missing and the command that fixes it: `fixwitness doctor`.
