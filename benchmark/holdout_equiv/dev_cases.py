"""DEV set: same gap categories as holdout misses, different cases. Generator fixes are tuned on this, not on cases.py."""
import cases as H
CASES = []
def add(stack, id, exp, old, new, ordered=False):
    H.CASES.clear()
    H.df(stack, id, exp, old, new, ordered)
    CASES.extend(H.CASES); H.CASES.clear()
add("pandas", "DP01", "different", 'return df[df.qty < 13]', 'return df[df.qty <= 13]')
add("pandas", "DP02", "different", 'return df[df.amount > 2.5]', 'return df[df.amount >= 2.5]')
add("pandas", "DP03", "different", 'return df.groupby("cust")["qty"].first()', 'return df.groupby("cust")["qty"].last()')
add("polars", "DL01", "different", 'return df.filter(pl.col("qty") > 41)', 'return df.filter(pl.col("qty") >= 41)')
add("polars", "DL02", "different", 'return df.filter(pl.col("amount") > 2.5)', 'return df.filter(pl.col("amount") >= 2.5)')
add("polars", "DL03", "different", 'return df.group_by("cust").agg(pl.col("amount").first())', 'return df.group_by("cust").agg(pl.col("amount").last())')
add("polars", "DL04", "equivalent", 'return df.filter(pl.col("qty") > 41)', 'return df.filter(pl.col("qty") >= 42)')
add("pandas", "DP04", "equivalent", 'return df[df.qty > 13]', 'return df[df.qty >= 14]')
