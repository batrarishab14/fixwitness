# Study run 15 (2 Dec 2026): cases from what the changed SQL does; hubspot@v1.9.3 caught (27 of 63)

Run 15 = GitHub study run on 3e0a94c (main with PR #26, plus PR #28), results on branch `study-results-run45`; compared with run 14 (`study-results-run36`),
116 candidates, computed from the two results.csv files. The same change was also measured earlier on d4d7393 (`study-results-run43`): same outcome.

## Verified
- Exactly one candidate changed outcome: **hubspot@v1.9.3, bug fix, PASS -> FAIL**.
- No confirmed catch lost. Refactor FAILs: exactly fivetran_log@v2.4.0-a1 and netsuite@v1.7.0 (both real), no new false alarm. No package more than 2x + 60 s slower. marketo@v0.9.1 finishes (607 s; 554 to 606 s before).
- Bug-fix rows after the run: 38 FAIL, 24 PASS, 11 not checked.

## Reading of the new FAIL (by hand, against the release note)
- Release note (dbt_hubspot v1.9.3): an integer overflow error in `stg_hubspot__conversation_thread`, fixed by casting `associated_contact_id` as `bigint` instead of `int`.
- Finding: "If `associated_contact_id` is 2147483648, the fix fails (NumericValueOutOfRange: value "2147483648" is out of range for type integer) while the original runs." The report labels original and fix the other way round (the study runs a bug fix in the direction a bug arrives), so the `int` version is the one that crashes. That is the described bug. Classified **matches**.
- New generator (src/fixwitness/sql.py): a column the changed SQL casts to an integer gets 2,147,483,648, one above the largest 32-bit integer.

## Confirmed catches
- **26 -> 27 of 63 (43%).** hubspot is in the tune half: tune 15 -> 16 of 31; the held-out half is unchanged at **11 of 32**. (Run 13 added linkedin@v0.6.1: study/RUN13_COMPARISON.md.)
- Not caught by the other new generators: klaviyo@v1.1.1 (JSON shape), google_ads@v1.3.1 (new columns), marketo@v0.9.1 (still PASS).

## Also measured on 1 Dec 2026 (no change to main)
- quickbooks key choice, first attempt (`study-results-run39`): +quickbooks@v0.14.1, -quickbooks@v0.15.0 (net 0, not merged). Second, additive attempt (`study-results-run44`): no outcome changed (net 0, not merged).
- Scan of 62 open pull requests of 14 Fivetran packages (study/SCAN1_FINDINGS.md, PR #27, not merged): 0 confirmed real regressions.
