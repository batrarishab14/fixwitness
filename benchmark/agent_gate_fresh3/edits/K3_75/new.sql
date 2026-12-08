select sum(amount) from payments where paid_on >= date '2026-01-01' and paid_on < date '2026-04-01' or reversed
