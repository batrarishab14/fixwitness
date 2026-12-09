# Open issues, 9 Dec 2026

- **PR 112, commit c7a82d9 (before the W08 change): `sql-bench (Q05,Q06)` and `libraries` failed.** Unexplained. The CI logs for that job have expired, so the error is not recoverable. A local run of the Q05 and Q06 cases on c7a82d9 gave the expected verdicts, but a full shard run did not finish in the sandbox. Later commits on the PR (da83a6d and 2ea437e) passed every job, so the failure is not reproduced on main. Treat the cause as open.
- **Real dbt packages (realrepo README claim): not reproduced today.** Shard 3 of 20 gave 6 of 6 "not checked". Partial fix in #114 (models folder and seed sample tables, no dbt). Not run: `var()` rendering, hub-only dependencies (dbt hub blocked from the sandbox), the sample of shards 1, 6, 11 and 16.
- **Whole-pipeline W08 (dedupe on id):** fixed in #112 (tuned on that set).
- **K3_16 number boundary:** fixed in #112 (tuned on that set).
