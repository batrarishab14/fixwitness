# Study run 12 (30 Nov 2026): table names with two suffixes now link (intercom caught)

Run 12 = GitHub study run on ffdcb1d (main b31e2fd + "strip every table-name suffix when linking keys"), results on branch
`study-results-run33`; compared with run 9 (`study-results-run23`), 116 candidates, computed from the two results.csv files.

## Verified
- Exactly one candidate changed outcome: **intercom@v0.9.1, bug fix, PASS -> FAIL (50 differences).**
- No hand-confirmed catch was lost. Refactors: the same 2 FAILs, both real (no new false alarm). Bug fixes: 36 FAIL, 26 PASS.

## Reading of the new FAIL (by hand, against the release note and the diff)
- Release note (dbt_intercom v0.9.1, PR #50): "Removed the reference and join to the `latest_conversation_contact` cte within the
  intercom__conversation_enhanced model". The change is run in the direction a bug arrives, so the "change" re-adds that left join.
- The finding: `intercom__conversation_enhanced` has 2 rows instead of 1 for conversation 156643300001311. The join fans out when a
  conversation has two active contact rows. Downstream, `intercom__admin_metrics.total_conversations_closed` changes from 2 to 9.
- Classified **matches**: the difference is the effect of the join the note removes.
- **Confirmed catches: 24 -> 25 of 63 (40%).** intercom is in the tune half, so the tune half goes 13 -> 14 of 31.
  The held-out half is unchanged at 11 of 32.

## Why it was missed before
`_names_for("conversation_history_data")` stripped only `_data`, so `conversation_id` never matched the table. The seed's contact
rows point at conversations that are not in the conversation seed, so the join matched nothing in any case. With both suffixes
stripped, the keys are linked and the existing two-row cases reach the join.

## Process note
An earlier attempt was built on an outdated local `main` (68 commits behind). Its study runs crashed one shard (jira, memory); those
results are discarded. This run is on current `main`.
