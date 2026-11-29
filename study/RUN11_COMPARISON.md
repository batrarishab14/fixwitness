# Study run 11 (29 Nov 2026): fill the columns on changed lines (a negative result, not merged)

Run 11 = GitHub run 46275200557 on 097522a (main b31e2fd + "fill the columns on changed lines"), results on branch `study-results-run28`; compared with run 9
(`study-results-run23`), 116 candidates, computed from the two results.csv files.

## Verified
- Exactly one candidate changed outcome: **quickbooks@v0.15.0 went FAIL -> PASS. It is a hand-confirmed catch (run 5 reading: `matches`), so confirmed catches drop 24 -> 23.**
- quickbooks@v0.14.1 (the case the change was written for) and quickbooks@v0.12.2 and v0.9.1 are still PASS. No new FAIL anywhere.

## Reading
The change loses a catch and gains none, so it is **not merged**. Likely cause (not tested): filling more columns replaces cases or rows that the v0.15.0 catch needed.
Branch `claude/exp-trigger2` kept for the record.
Net of today's generator experiments: five ideas tried on the tuning half, two added one catch each, three added none or lost one.
