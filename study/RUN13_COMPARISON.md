# Study run 13 (30 Nov 2026): pairs make a later and an earlier version of a record (linkedin@v0.6.1 caught)

Run 13 = GitHub study run on 750abee (main 984a565 + the pairs generator from the W1 work, without its key-linking change), results on branch
`study-results-run35`; compared with run 12 (`study-results-run33`, main before this change), 116 candidates, computed from the two results.csv files.

## Verified
- Exactly one candidate changed outcome: **linkedin@v0.6.1, bug fix, PASS -> FAIL (1 difference)**.
- No confirmed catch lost. Refactors: the same 2 FAILs (fivetran_log@v2.4.0-a1, netsuite@v1.7.0), no new false alarm.
- **marketo@v0.9.1 finishes (586 s; 644 s in run 12).** The W1 version, which also changed key linking, timed out at 1500 s in its run (study-results-run34), so only the pairs part is taken.
- No candidate is more than 2x + 60 s slower than in run 12.

## Reading of the new FAIL (by hand)
- Release note (dbt_linkedin v0.6.1, PR #26): `linkedin_ads__url_report` "will now effectively filter out all those entries from `stg_linkedin_ads__creative_history` that are not the latest version of the creative".
- The diff is one added line, `where is_latest_version`. The change is run in the direction a bug arrives, so it removes that filter.
- The finding: two `linkedin_creative_history_data` rows of one creative (two versions) make `linkedin_ads__url_report` return 2 rows instead of 1. That is the old version leaking into the report. Classified **matches**.
- **Confirmed catches: 25 -> 26 of 63 (41%).** linkedin is in the tune half (tune 15 of 31); the held-out half is unchanged at 11 of 32.

## Why it was missed before
Timestamp pairs copied the value or added a space; they never made a later or earlier version of a record. The twin was always made from row 1, whose `click_uri` was empty, and the report drops rows where it is null. Now pairs add a twin a day later and a day earlier, also on the row with the most cells filled.

## Not fixed here
marketo@v0.9.1 is still PASS: its 31 delete rows point at no real lead. The W1 key-linking change that addressed it made the run time out, so it is not included.
