"""Fresh Polars cases, written 2026-12-09 before any run. Labels frozen here.
Author: Claude (Haiku), same-author caveat. 'different' = wrong edit, 'equivalent' = correct edit.
Schema: id int, cust str, amount float. Each case defines f(df) on a polars DataFrame.
"""
SCHEMA = {"id": "int", "cust": "str", "amount": "float"}
HEAD = "import polars as pl\n\n\ndef f(df):\n"

WRONG = [
    ("LW01", "different", 'df.group_by("cust").agg(pl.col("amount").sum())', 'df.group_by("cust").agg(pl.col("amount").mean())'),
    ("LW02", "different", 'df.filter(pl.col("amount") > 0)', 'df.filter(pl.col("amount") >= 0)'),
    ("LW03", "different", 'df.with_columns(a=pl.col("amount").fill_null(0))', 'df.with_columns(a=pl.col("amount").fill_null(-1))'),
    ("LW04", "different", 'df.slice(1)', 'df.slice(2)'),
    ("LW05", "different", 'df.unique(subset=["id"])', 'df.unique(subset=["cust"])'),
    ("LW06", "different", 'df.with_columns(a=pl.col("amount").round(2))', 'df.with_columns(a=pl.col("amount").round(1))'),
    ("LW07", "different", 'df.with_columns(a=pl.col("amount").cast(pl.Int64))', 'df.with_columns(a=pl.col("amount").round(0).cast(pl.Int64))'),
    ("LW08", "different", 'df.with_columns(c=pl.col("cust").str.to_uppercase())', 'df.with_columns(c=pl.col("cust"))'),
    ("LW09", "different", 'df.group_by("cust").agg(pl.col("amount").count())', 'df.group_by("cust").agg(pl.len())'),
    ("LW10", "different", 'df.sort("amount", descending=True).head(3)', 'df.sort("amount").head(3)'),
    ("LW11", "different", 'df.filter(pl.col("amount") > 0)', 'df.filter(pl.col("amount") < 0)'),
    ("LW12", "different", 'df.with_columns(c=pl.col("amount").cum_sum())', 'df.with_columns(c=pl.col("amount").cum_sum().over("cust"))'),
    ("LW13", "different", 'df.with_columns(m=pl.col("amount").max().over("cust"))', 'df.with_columns(m=pl.col("amount").min().over("cust"))'),
    ("LW14", "different", 'df.drop_nulls(subset=["cust"])', 'df.drop_nulls()'),
    ("LW15", "different", 'df.head(df.height - 1)', 'df.head(df.height)'),
    ("LW16", "different", 'pl.concat([df, df])', 'df'),
    ("LW17", "different", 'df.group_by("cust").agg(pl.len().alias("n")).with_columns(p=pl.col("n") / pl.col("n").sum())', 'df.group_by("cust").agg(pl.len().alias("n"))'),
    ("LW18", "different", 'df.top_k(3, by="amount")', 'df.bottom_k(3, by="amount")'),
    ("LW19", "different", 'df.with_columns(a=pl.col("amount").forward_fill())', 'df.with_columns(a=pl.col("amount").backward_fill())'),
    ("LW20", "different", 'df.with_columns(a=pl.col("amount").clip(lower_bound=0))', 'df.with_columns(a=pl.col("amount").clip(upper_bound=0))'),
    ("LW21", "different", 'df.with_columns(a=pl.col("amount").sum())', 'df.with_columns(a=pl.col("amount").mean())'),
    ("LW22", "different", 'df.filter(pl.col("cust") != "x")', 'df.filter(pl.col("cust") == "x")'),
    ("LW23", "different", 'df.with_columns(a=pl.col("amount").shift(1))', 'df.with_columns(a=pl.col("amount").shift(-1))'),
    ("LW24", "different", 'df.group_by("cust").agg(pl.col("amount").sum())', 'df.group_by("cust").agg(pl.col("id").sum())'),
    ("LW25", "different", 'df.with_columns(r=pl.col("amount").rank("min"))', 'df.with_columns(r=pl.col("amount").rank("max"))'),
]

CORRECT = [
    ("LC01", "equivalent", 'df.filter(pl.col("amount") > 0)', 'df.filter(pl.col("amount").gt(0))'),
    ("LC02", "equivalent", 'df.with_columns(x=pl.col("amount") * 2)', 'df.with_columns(x=pl.col("amount").mul(2))'),
    ("LC03", "equivalent", 'df.with_row_index("rn").drop("rn")', 'df'),
    ("LC04", "equivalent", 'df.clone()', 'df'),
    ("LC05", "equivalent", 'df.with_columns(pl.col("id").cast(pl.Int64))', 'df.with_columns(pl.col("id"))'),
    ("LC06", "equivalent", 'df.with_columns(a=pl.col("amount").fill_null(0.0))', 'df.with_columns(a=pl.col("amount").fill_null(0))'),
    ("LC07", "equivalent", 'df.filter(pl.col("amount") > 0)', 'df.filter(pl.col("amount").is_not_null() & (pl.col("amount") > 0))'),
    ("LC08", "equivalent", 'df.drop_nulls(subset=["cust"])', 'df.filter(pl.col("cust").is_not_null())'),
    ("LC09", "equivalent", 'df.group_by("cust").agg(pl.col("amount").sum())', 'df.group_by("cust").agg(pl.sum("amount"))'),
    ("LC10", "equivalent", 'df.slice(0, 10**9)', 'df'),
    ("LC11", "equivalent", 'df.with_columns(a=pl.col("amount")).drop("a")', 'df'),
    ("LC12", "equivalent", 'df.select(["id", "cust", "amount"])', 'df'),
    ("LC13", "equivalent", 'df.select(pl.all())', 'df'),
    ("LC14", "equivalent", 'df.with_columns(a=pl.col("amount") + 0)', 'df.with_columns(a=pl.col("amount"))'),
    ("LC15", "equivalent", 'df.with_columns(a=pl.col("amount") * 1)', 'df.with_columns(a=pl.col("amount"))'),
    ("LC16", "equivalent", 'df.pipe(lambda d: d)', 'df'),
    ("LC17", "equivalent", 'df.unique(subset=["id"], keep="first")', 'df.unique(subset=["id"])'),
    ("LC18", "equivalent", 'df.with_columns(a=pl.col("amount").abs())', 'df.with_columns(a=pl.col("amount").abs())'),
    ("LC19", "equivalent", 'df.with_columns(a=pl.col("amount").clip(0, None))', 'df.with_columns(a=pl.col("amount").clip(lower_bound=0))'),
    ("LC20", "equivalent", 'df.with_columns(a=pl.col("cust").str.strip_chars())', 'df.with_columns(a=pl.col("cust").str.strip_chars(None))'),
    ("LC21", "equivalent", 'df.with_columns(a=pl.col("amount").round(2))', 'df.with_columns(a=pl.col("amount").round(decimals=2))'),
    ("LC22", "equivalent", 'df.lazy().collect()', 'df'),
    ("LC23", "equivalent", 'df.filter(pl.col("amount").is_between(-1e18, 1e18))', 'df.filter(pl.col("amount").is_finite() | pl.col("amount").is_null())'),
    ("LC24", "equivalent", 'df.with_columns(a=pl.when(pl.col("amount") > 0).then(1).otherwise(0))', 'df.with_columns(a=(pl.col("amount") > 0).cast(pl.Int64))'),
    ("LC25", "equivalent", 'df.sort("id")', 'df.sort(by="id", descending=False)'),
]

def cases():
    out = []
    for kind, group in (("wrong", WRONG), ("correct", CORRECT)):
        for cid, exp, old, new in group:
            out.append(dict(id=cid, kind=kind, expected=exp,
                            old=HEAD + "    return " + old + "\n",
                            new=HEAD + "    return " + new + "\n"))
    return out
