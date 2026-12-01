## fixwitness: INCONCLUSIVE (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | not checked | `dbt seed` failed in integration_tests: [ERROR]: in seed discount_data_postgres (seeds/discount_data_postgres.csv) / Database Error in seed discount_data_postgres (seeds/discount_data_postgres.csv) / syntax error at or near "end" / LINE 3: ...xt,credit_note_line_item_id text,customer_id text,end tim |

Not checked: `CHANGELOG.md` (documentation); `README.md` (documentation)

`integration_tests (dbt project)`:

```
21 of 27 OK loaded seed file fw_1ae720da4b.product_data ........................ [INSERT 10 in 0.28s]
24 of 27 START seed file fw_1ae720da4b.subscription_discount_data .............. [RUN]
20 of 27 OK loaded seed file fw_1ae720da4b.price_data .......................... [INSERT 4 in 0.35s]
25 of 27 START seed file fw_1ae720da4b.subscription_history_data ............... [RUN]
22 of 27 OK loaded seed file fw_1ae720da4b.refund_data ......................... [INSERT 4 in 0.20s]
26 of 27 START seed file fw_1ae720da4b.subscription_item_data .................. [RUN]
23 of 27 OK loaded seed file fw_1ae720da4b.subscription_data ................... [INSERT 2 in 0.14s]
24 of 27 ERROR loading seed file fw_1ae720da4b.subscription_discount_data ...... [ERROR in 0.11s]
27 of 27 START seed file fw_1ae720da4b.transfer_data ........................... [RUN]
25 of 27 OK loaded seed file fw_1ae720da4b.subscription_history_data ........... [INSERT 2 in 0.11s]
26 of 27 OK loaded seed file fw_1ae720da4b.subscription_item_data .............. [INSERT 14 in 0.15s]
27 of 27 OK loaded seed file fw_1ae720da4b.transfer_data ....................... [INSERT 10 in 0.14s]

Finished running 27 seeds in 0 hours 0 minutes and 2.47 seconds (2.47s).
```

To see what is missing and the command that fixes it: `fixwitness doctor`.
