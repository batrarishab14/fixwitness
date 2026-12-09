"""Fresh pandas cases, written 2026-12-09 before any run. Labels frozen here.
Author: Claude (Haiku), same-author caveat. Expected: 'different' = a wrong edit, 'equivalent' = a correct edit.
Schema: id int, cust str, amount float. Each case defines f(df) in old and new code.
"""
SCHEMA = {"id": "int", "cust": "str", "amount": "float"}
HEAD = "import pandas as pd\nimport numpy as np\n\n\ndef f(df):\n"

# (id, expected, old_return_expr, new_return_expr)
WRONG = [
    ("PW01", "different", 'df.groupby("cust")["amount"].sum()', 'df.groupby("cust")["amount"].mean()'),
    ("PW02", "different", 'df[df.amount > 0]', 'df[df.amount >= 0]'),
    ("PW03", "different", 'df.assign(a=df.amount.fillna(0))', 'df.assign(a=df.amount.fillna(-1))'),
    ("PW04", "different", 'df.iloc[1:]', 'df.iloc[2:]'),
    ("PW05", "different", 'df.drop_duplicates()', 'df.drop_duplicates(subset=["cust"])'),
    ("PW06", "different", 'df.assign(a=df.amount.round(2))', 'df.assign(a=df.amount.round(1))'),
    ("PW07", "different", 'df.assign(a=df.amount.astype(int))', 'df.assign(a=df.amount.round().astype(int))'),
    ("PW08", "different", 'df.assign(c=df.cust.str.upper())', 'df.assign(c=df.cust)'),
    ("PW09", "different", 'df.groupby("cust")["amount"].count()', 'df.groupby("cust")["amount"].size()'),
    ("PW10", "different", 'df.sort_values("amount", ascending=False).head(3)', 'df.sort_values("amount").head(3)'),
    ("PW11", "different", 'df.query("amount > 0")', 'df.query("amount < 0")'),
    ("PW12", "different", 'df.assign(c=df.amount.cumsum())', 'df.assign(c=df.groupby("cust")["amount"].cumsum())'),
    ("PW13", "different", 'df.assign(m=df.groupby("cust")["amount"].transform("max"))', 'df.assign(m=df.groupby("cust")["amount"].transform("min"))'),
    ("PW14", "different", 'df.dropna(subset=["cust"])', 'df.dropna()'),
    ("PW15", "different", 'df.head(len(df) - 1)', 'df.head(len(df))'),
    ("PW16", "different", 'pd.concat([df, df])', 'df'),
    ("PW17", "different", 'df.cust.value_counts(normalize=True)', 'df.cust.value_counts()'),
    ("PW18", "different", 'df.nlargest(3, "amount")', 'df.nsmallest(3, "amount")'),
    ("PW19", "different", 'df.assign(a=df.amount.ffill())', 'df.assign(a=df.amount.bfill())'),
    ("PW20", "different", 'df.assign(a=df.amount.clip(lower=0))', 'df.assign(a=df.amount.clip(upper=0))'),
    ("PW21", "different", 'df.assign(a=df.amount.mean(skipna=True))', 'df.assign(a=df.amount.mean(skipna=False))'),
    ("PW22", "different", 'df.loc[df.cust != "x"]', 'df.loc[df.cust == "x"]'),
    ("PW23", "different", 'df.assign(a=df.amount.shift(1))', 'df.assign(a=df.amount.shift(-1))'),
    ("PW24", "different", 'df.groupby("cust", as_index=False)["amount"].sum()', 'df.groupby("cust", as_index=False)["id"].sum()'),
    ("PW25", "different", 'df.assign(r=df.amount.rank(method="min"))', 'df.assign(r=df.amount.rank(method="max"))'),
]

CORRECT = [
    ("PC01", "equivalent", 'df[df.amount > 0]', 'df.loc[df.amount > 0]'),
    ("PC02", "equivalent", 'df.assign(x=df.amount * 2)', 'df.assign(x=lambda d: d.amount * 2)'),
    ("PC03", "equivalent", 'df.reset_index(drop=True)', 'df'),
    ("PC04", "equivalent", 'df.copy()', 'df.copy(deep=True)'),
    ("PC05", "equivalent", 'df.astype({"id": "int64"})', 'df'),
    ("PC06", "equivalent", 'df.amount.fillna(0.0)', 'df.amount.fillna(0)'),
    ("PC07", "equivalent", 'df[df.amount > 0]', 'df.query("amount > 0")'),
    ("PC08", "equivalent", 'df.dropna(subset=["cust"])', 'df[df.cust.notna()]'),
    ("PC09", "equivalent", 'df.groupby("cust")["amount"].sum().reset_index()', 'df.groupby("cust", as_index=False)["amount"].sum()'),
    ("PC10", "equivalent", 'df.head(10**9)', 'df'),
    ("PC11", "equivalent", 'df.assign(a=df.amount).drop(columns="a")', 'df'),
    ("PC12", "equivalent", 'df[["id", "cust", "amount"]]', 'df'),
    ("PC13", "equivalent", 'df.loc[:, df.columns]', 'df'),
    ("PC14", "equivalent", 'df.assign(a=df.amount + 0)', 'df.assign(a=df.amount)'),
    ("PC15", "equivalent", 'df.assign(a=df.amount * 1)', 'df.assign(a=df.amount)'),
    ("PC16", "equivalent", 'df.sort_index()', 'df'),
    ("PC17", "equivalent", 'df.pipe(lambda d: d)', 'df'),
    ("PC18", "equivalent", 'df.iloc[:]', 'df'),
    ("PC19", "equivalent", 'df.drop_duplicates(subset=["id"])', 'df.drop_duplicates(subset=["id"], keep="first")'),
    ("PC20", "equivalent", 'df.assign(a=df.amount.abs())', 'df.assign(a=np.abs(df.amount))'),
    ("PC21", "equivalent", 'df.set_index("id").reset_index()', 'df[["id", "cust", "amount"]]'),
    ("PC22", "equivalent", 'df.assign(a=df.amount.where(df.amount.notna(), 0.0))', 'df.assign(a=df.amount.fillna(0.0))'),
    ("PC23", "equivalent", 'df.assign(a=df.amount.clip(lower=0))', 'df.assign(a=np.maximum(df.amount, 0))'),
    ("PC24", "equivalent", 'df.assign(a=df.cust.str.strip())', 'df.assign(a=df.cust.str.strip(" "))'),
    ("PC25", "equivalent", 'df.assign(a=df.amount.round(2))', 'df.assign(a=df.amount.round(decimals=2))'),
]

def cases():
    out = []
    for kind, group in (("wrong", WRONG), ("correct", CORRECT)):
        for cid, exp, old, new in group:
            out.append(dict(id=cid, kind=kind, expected=exp,
                            old=HEAD + "    return " + old + "\n",
                            new=HEAD + "    return " + new + "\n"))
    return out
