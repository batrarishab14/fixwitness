# Refactor audit: commit list (fixed BEFORE any run)

Chosen by us (same author as the tool), 8 Dec 2026, from read-only clones of public repos. Rule: the commit's own subject calls it a refactor, cleanup, simplification or tidy, it touches data-producing SQL/Jinja (macro or model), and its diff is <= ~80 changed SQL lines. Source of candidates: `git log --grep` over each repo. dbt-core and dbt-adapters were dropped (their macros are materializations/DDL, not data-returning). metaplane/dbt-expectations is a fork sharing these commits (not double counted). dbt-utils e2f5a71 (already R01 in benchmark/upstream_fixes) is excluded to avoid reuse. Some commits will not be renderable (heavy dbt runtime, DDL); those are reported as unsupported, not dropped.

| ID | Repo | Commit | Subject |
|---|---|---|---|
| R01 | dbt-labs/dbt-utils | [2426cd557](https://github.com/dbt-labs/dbt-utils/commit/2426cd557b0606c93062db17e50a9ed8dc5f5914) | Clean up star macro (#193) |
| R02 | dbt-labs/dbt-utils | [9a155f29c](https://github.com/dbt-labs/dbt-utils/commit/9a155f29c787cc43daae7184e79dbffef2ecfe8e) | Clean up the rendered output from star (#176) |
| R03 | dbt-labs/dbt-utils | [b1f52719b](https://github.com/dbt-labs/dbt-utils/commit/b1f52719b4d5e7e96d0ab0b4bcfde18378502abf) | fix: not_null_proportion test deprecation warning and performance  (#416) |
| R04 | dbt-labs/dbt-utils | [a17d66f33](https://github.com/dbt-labs/dbt-utils/commit/a17d66f332a782a7e81a59f8d249237f3c29612c) | Use QUALIFY clause in `deduplicate` macro for Redshift (#811) |
| R05 | dbt-labs/dbt-utils | [dcd85fb97](https://github.com/dbt-labs/dbt-utils/commit/dcd85fb97de13b7da3c47237b1c0a5d390cfd170) | Use built-in adapter functionality for datatypes (#586) |
| R06 | calogica/dbt-expectations | [fb98c7acc](https://github.com/calogica/dbt-expectations/commit/fb98c7acc954a3fcb33f49c026e6b8b4ead853c1) | Refactor ignore_row_if logic (#204) |
| R07 | calogica/dbt-expectations | [42a8dc899](https://github.com/calogica/dbt-expectations/commit/42a8dc899dea5e4319f68401a9c676716ce89afe) | expect_table_columns_to_match_ordered_list: refactor row_number to use loop.index (#112) |
| R08 | calogica/dbt-expectations | [22cb54c77](https://github.com/calogica/dbt-expectations/commit/22cb54c779c20e325635f2c0b73f34c915e43fd6) | Refactor get_select() to make grouping more explicit (#63) |
| R09 | calogica/dbt-expectations | [d3fd1e685](https://github.com/calogica/dbt-expectations/commit/d3fd1e685c044450d263376d2ff0ec17fb23d23c) | Refactor type checks to use dtype |
| R10 | calogica/dbt-expectations | [7ab41ee19](https://github.com/calogica/dbt-expectations/commit/7ab41ee193d3c6d7b23e47f58193fde8a7fabbec) | Refactor expect_column_values_to_be_within_n_moving_stdevs |
| R11 | calogica/dbt-expectations | [4aa1387d0](https://github.com/calogica/dbt-expectations/commit/4aa1387d029bddf958740786684869e3cbf8cb48) | Refactor single & multi-column uniqueness tests |
| R12 | calogica/dbt-expectations | [4b92aa9c6](https://github.com/calogica/dbt-expectations/commit/4b92aa9c605e053f4ce3dcfd0f1caac72333ef78) | Refactor row count tests |
| R13 | calogica/dbt-expectations | [ab0f45f6b](https://github.com/calogica/dbt-expectations/commit/ab0f45f6bc03ba0edd159d2aff3d2a884550d24d) | Refactor expression_between |
| R14 | calogica/dbt-expectations | [e86db70df](https://github.com/calogica/dbt-expectations/commit/e86db70df8cdece184112575e7f64d88f0a7f9d8) | Update docs for like patterns and refactor expression |
| R15 | calogica/dbt-expectations | [1651fce7b](https://github.com/calogica/dbt-expectations/commit/1651fce7b1978c9bf45edc1b7357248e5b45988d) | Clean up quote values defaults (#231) |
| R16 | calogica/dbt-date | [4c81a6e32](https://github.com/calogica/dbt-date/commit/4c81a6e32037062db3099483659b08c5932ffece) | Simplify convert from source_tz (#86) |
| R17 | calogica/dbt-date | [026346e56](https://github.com/calogica/dbt-date/commit/026346e56a932f450ce5169ea95f7df8092f1022) | Clean up macro |
| R18 | calogica/dbt-date | [c98afd7ab](https://github.com/calogica/dbt-date/commit/c98afd7ab2281cf633c1c05e4e170959461ae975) | clean up unused macros |
| R19 | dbt-labs/dbt-audit-helper | [86f090767](https://github.com/dbt-labs/dbt-audit-helper/commit/86f090767ad388f07f40681a4e75947a30ad1132) | refactor |
| R20 | data-mie/dbt-profiler | [30c5bc241](https://github.com/data-mie/dbt-profiler/commit/30c5bc241f9004e5e7e7febba699a5e6882538bf) | refactor(measures.sql): set `row_count` type as `int` (#92) |
| R21 | dbt-labs/dbt-project-evaluator | [6c041192c](https://github.com/dbt-labs/dbt-project-evaluator/commit/6c041192c27a7345e01b52b5d89551080fc954de) | simplify matching logic |
| R22 | dbt-labs/dbt-project-evaluator | [201800b80](https://github.com/dbt-labs/dbt-project-evaluator/commit/201800b80e561b9c1b775bb8188e205e45113165) | Refactor based on PR comments |
| R23 | dbt-labs/dbt-project-evaluator | [f8a61bdd4](https://github.com/dbt-labs/dbt-project-evaluator/commit/f8a61bdd484755d554bdb38dc850dd427a10093e) | refactored fct_staging_directories |
| R24 | dbt-labs/dbt-project-evaluator | [9cbb9f76e](https://github.com/dbt-labs/dbt-project-evaluator/commit/9cbb9f76e63bb03408ef5d90a83eecffbf5bf7cd) | interim refactor |
| R25 | dbt-labs/dbt-project-evaluator | [92ef96cd0](https://github.com/dbt-labs/dbt-project-evaluator/commit/92ef96cd04337813c62eccd137c605ee7cdeec44) | refactor dag relationships |
| R26 | dbt-labs/dbt-project-evaluator | [67a4e12d9](https://github.com/dbt-labs/dbt-project-evaluator/commit/67a4e12d954be9462f31263a72cc9315481a0b33) | cleanup |
| R27 | elementary-data/dbt-data-reliability | [98b0ef9a5](https://github.com/elementary-data/dbt-data-reliability/commit/98b0ef9a549016d79db5871a6692e7d262b7a7c4) | refactor: use anomaly_score sign for the unthresholded direction |
| R28 | elementary-data/dbt-data-reliability | [21386e1fe](https://github.com/elementary-data/dbt-data-reliability/commit/21386e1fe2ab76babf57048abb36d551be28deca) | refactor: simplify avg_percent_anomalous_condition |
| R29 | elementary-data/dbt-data-reliability | [2c0fd7109](https://github.com/elementary-data/dbt-data-reliability/commit/2c0fd7109c673a8fd4ba755e80564db70f42b0b7) | Slight refactor. |
| R30 | elementary-data/dbt-data-reliability | [f064e4242](https://github.com/elementary-data/dbt-data-reliability/commit/f064e4242d9579fa4ae41598408367c31b8c35b4) | cleanup day_of_week macro |
| R31 | elementary-data/dbt-data-reliability | [3d8a7d955](https://github.com/elementary-data/dbt-data-reliability/commit/3d8a7d955776d2c77c5f61d12a0cd07b93c2c2db) | refactor: align the backfill start where it is defined |
| R32 | elementary-data/dbt-data-reliability | [9b799352a](https://github.com/elementary-data/dbt-data-reliability/commit/9b799352adc7a53663f4bfa6e2aa27d5acac866a) | refactor get_test_min_bucket_start to use metric_properties |
| R33 | elementary-data/dbt-data-reliability | [2f1a6bf54](https://github.com/elementary-data/dbt-data-reliability/commit/2f1a6bf5450bc49977df7b3639b63f0f3e110c7c) | Simplified the dispatched macros. |
| R34 | elementary-data/dbt-data-reliability | [e7b5e2b66](https://github.com/elementary-data/dbt-data-reliability/commit/e7b5e2b66094dd96719bb6ba28f50ad05c1ada78) | refactor: rename truncate_timestamp_precision to truncate_to_microseconds |
| R35 | brooklyn-data/dbt_artifacts | [15fca6363](https://github.com/brooklyn-data/dbt_artifacts/commit/15fca6363a90143d0d8d91496c67a49088b7967a) | Refactor invocation args column in upload_invocations |
| R36 | brooklyn-data/dbt_artifacts | [cc798dd01](https://github.com/brooklyn-data/dbt_artifacts/commit/cc798dd011711b715cf84a8556cab0c920d7fc77) | Clean up DDL |
| R37 | brooklyn-data/dbt_artifacts | [3cf1473a5](https://github.com/brooklyn-data/dbt_artifacts/commit/3cf1473a55748e9537ff6c65cc3e58e0a54a9ccd) | Fix missing value in upload model executions - add else clause to for if loops (#386) |
| R38 | dbt-labs/dbt-external-tables | [5544169e5](https://github.com/dbt-labs/dbt-external-tables/commit/5544169e536194a69d4774fd5c92b5da9e073081) | All-around cleanup |
| R39 | dbt-labs/dbt-external-tables | [56d2c44a4](https://github.com/dbt-labs/dbt-external-tables/commit/56d2c44a4ceee6c483d0f1b0ff5ccc2a3083d6ab) | Refactor create_external_table.sql in snowflake plugin |
| R40 | dbt-labs/dbt-external-tables | [0b0447274](https://github.com/dbt-labs/dbt-external-tables/commit/0b0447274f108f8fc89c76050eb6b439e5b7ff86) | Refactor create_external_table.sql in snowflake plugin |
