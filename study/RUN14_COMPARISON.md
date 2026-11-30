# Study run 14 (30 Nov 2026): the usability changes (time budget, zero-config, dialect auto-detect) changed no outcome

Run 14 = GitHub study run on ac51e46 (main with #22 plus PR #21), results on branch `study-results-run36`; compared with run 13
(`study-results-run35`, main with #22), 116 candidates, computed from the two results.csv files.

## Verified
- **No candidate changed outcome.** Bug fixes: 37 FAIL, 25 PASS, 11 not checked in both. Refactors: the same 2 FAILs (fivetran_log@v2.4.0-a1, netsuite@v1.7.0).
- The catches that mattered still hold: linkedin@v0.6.1, intercom@v0.9.1, quickbooks@v0.15.0, stripe@v0.14.1 FAIL; marketo@v0.9.1 finishes (554 s; 586 s before).
- Times are equal or lower on the packages checked by hand: intercom 158 s (196), quickbooks@v0.15.0 151 s (231), jira@v1.10.3 636 s (776), linkedin 94 s (96), stripe 140 s (129).
- **Confirmed catches stay at 26 of 63 (41%); held-out half 11 of 32.**

## Reading
The default `--time-budget 600` did not cut cases enough on any package to change a result. It stays the product default because a check that
times out gives no answer at all; the report says `ran N of M cases` whenever cases were left out.
