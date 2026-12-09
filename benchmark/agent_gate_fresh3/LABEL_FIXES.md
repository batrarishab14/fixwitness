# Label corrections for fresh3 (applied after the untuned run; LABELS_FROZEN.csv is unchanged)

- K3_65 (correct -> wrong). Old `coalesce(sum(amount), 0)` returns 0 on an empty table; new `sum(coalesce(amount, 0))` returns NULL there. Real value change; the checker and the oracle both say DIFFERS. Found by the untuned run, so this is a labelled correction, not a tuned pass.
- Rename cases (K3_01, K3_26, K3_28, K3_30, K3_32, K3_36, K3_39, K3_45, K3_73) were labelled correct by the author despite changing an output column name. They stay labelled correct (values unchanged); the checker reports them as a separate rename verdict ("output column names changed").

## Reverted: boundary values in the SQL number and integer pools
Adding 15/20/25/30 to `_POOLS` fixed K3_16 but changed the random stream and the 200-input cap, so documented_extra E10 (fan-out) stopped being caught. CI `benchmark-numbers` failed on it (commit 8ad0e4d). Reverted to main. K3_16 stays a known miss until the boundary inputs get their own reserved budget.
