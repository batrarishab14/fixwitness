# upgrade_modern results (19 Dec 2026, main aac089b, untuned, cases and wrappers by us)

Frozen: BUMPS_FROZEN_v2.csv (21 bumps: 11 pandas 2.0.3 -> 3.1.2, 10 polars 1.30.0 -> 2.2.0; 6 patch controls), sha256 in FROZEN.sha256. 88 bump x wrapper rows.

Run history (disclosed): run 1 invalid (4 parallel workers raced on the env cache; pyjanitor 0.32.87 needs pandas>=3; some polars versions have no wheel) -> list amended to v2 before any valid run. Run 2 (serial): 78 pass, 2 fail, 8 error (M15, M16 env build failed from a stale cache dir left by run 1). Those 8 rows were re-run once with a fresh env dir (results_retry_m15_m16.csv): 8 pass. Final: 86 pass, 2 fail, 0 error.

| bump | wrapper | result | replayed | label |
|---|---|---|---|---|
| M02 pandas 2.1.4 -> 2.2.3 | great_expectations hash_pandas_dataframe | md5 of hash_pandas_object differs when a nullable dtype (Int64/Float64/boolean) holds NA | yes, direct 2-version replay | DOCUMENTED: pandas 2.2.0 whatsnew "The hash values of nullable extension dtypes changed" (pandas #56507) |
| M10 pandas 3.0.6 -> 3.1.0 | great_expectations hash_pandas_dataframe | hash of -0.0 now equals hash of 0.0 | yes, direct replay (x=-0.0 hash changes, 0 after) | DOCUMENTED: pandas 3.1.0 whatsnew, hash_array/hash_pandas_object 0.0 vs -0.0 (pandas #28363) |

Patch controls (6: M04, M05, M06, M08, M11, M17): 0 flagged. Polars 1.x -> 2.0 -> 2.2 on pyjanitor.polars: no difference on 4 functions. Not claimed: anything beyond these 9 wrappers on generated inputs.
Duplicate check: both changes are in the upstream release notes (read via raw.githubusercontent.com whatsnew files), so verdict DUPLICATE/known, not NEW; nothing filed.
