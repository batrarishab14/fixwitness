# Why the tuning half is missed: 13 misses read (29 Nov 2026)

Scope: the **tuning half only** (benchmark/realrepo/holdout.csv), so generators designed from it do not contaminate the held-out half.
Run 9 (main 6f809ca): 36 bug fixes, 18 FAIL, 13 PASS, 5 not checked. The 13 PASS were read against their release notes and the real code diff
(a blobless clone of each package). No result below comes from a run unless stated.

| Miss | What the bug is | What the data would need | Class |
|---|---|---|---|
| quickbooks@v0.9.1 | `credit` sign flip on `total_amount` | an amount in the row where `credit` flips | precondition: empty column (a generator exists; still PASS, not diagnosed) |
| quickbooks@v1.6.2, v1.9.2 | fallback account lookup | a foreign key that points at a real parent | broken link in the seed (linked-rows generator in PR #13) |
| marketo@v0.9.1 | a lead deleted twice duplicates rows | two delete rows for one lead | duplicate key (an existing `duplicate` case; not diagnosed why it stays PASS) |
| google_ads_source@v0.9.3 | a column removed upstream (grain change) | not a data bug | schema drift: out of scope |
| quickbooks@v0.14.1 | `nullif(total_amount, 0)` against a divide by zero | a deposit with total 0 (`total_amount` is empty in the seed) | the empty-column fill never targets it: the column's use count is unchanged. **Changed on branch `claude/exp-trigger`: fill the columns on changed lines** (study pending) |
| quickbooks@v0.12.2 | one more column (`sales_item_account_id`) in a `coalesce` list | a row where the earlier columns are NULL and this one is set | same cause; the same change may expose it (not confirmed) |
| google_ads@v1.3.1 | the fix reads two NEW source columns (`start_date_time`, `end_date_time`) | those columns, with values, in the seed | the seed lacks the columns: needs a generator that adds a column the change reads |
| hubspot@v1.9.3 | integer overflow: ids cast to `int` instead of `bigint` | an id above 2,147,483,647 | an extra edge value (int32 overflow); depends on the seed's declared type |
| intercom@v0.9.1 | an unused left join to the active contact history removed | two active contact rows for one conversation | duplicate join key: an existing case should cover it, so something else prevents it (not diagnosed) |
| linkedin@v0.6.1 | `where is_latest_version` added | two versions of one creative | duplicate key plus version; same question as intercom |
| klaviyo@v1.1.1 | a new JSON shape in `property_attribution` | a JSON value shaped like the new structure | narrow: needs a JSON-shaped value |
| salesforce@v1.0.2 | an empty `lead` table breaks a compile-time `run_query` | an empty table | **structural**: the query runs when dbt compiles, before any test data is swapped in, so no generated input can reach it |

Not diagnosed: why the existing duplicate-key cases do not expose intercom@v0.9.1 and linkedin@v0.6.1 (and marketo@v0.9.1). Next step: a diagnostic run that prints,
for those, the generated cases and their statuses.
Reading rule: this was done for the tuning half only; the held-out half's misses are deliberately NOT read until the generators are fixed.
