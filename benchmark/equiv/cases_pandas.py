"""pandas cases for the equivalence benchmark. Labels fixed here before any pandas run (see PROTOCOL.md).

Each case defines `f(df)` in old and new source. Schema: id int, cust str, amount float.
"""
SCHEMA = {"id": "int", "cust": "str", "amount": "float"}
HEAD = "import pandas as pd\n\n\ndef f(df):\n"

def C(id, kind, expected, old, new, note=""):
    return dict(id=id, kind=kind, expected=expected, old=HEAD + "    " + old + "\n", new=HEAD + "    " + new + "\n", note=note)

CASES = [
    C("PR01-sum-agg", "rewrite", "equivalent",
      'return df.groupby("cust")["amount"].sum()', 'return df.groupby("cust")["amount"].agg("sum")'),
    C("PR02-filter-query", "rewrite", "equivalent",
      'return df[df.amount > 0]', 'return df.query("amount > 0")'),
    C("PR03-fillna-to-where", "rewrite", "equivalent",
      'return df.amount.fillna(0)', 'return df.amount.where(df.amount.notna(), 0)'),
    C("PR04-dedupe-mask", "rewrite", "equivalent",
      'return df.drop_duplicates()', 'return df[~df.duplicated()]'),
    C("PR05-sort-then-sum", "rewrite", "equivalent",
      'return df.groupby("cust")["amount"].sum()',
      'return df.sort_values("id", kind="stable").groupby("cust")["amount"].sum()',
      "sum of floats is order-sensitive in the last bits; the comparison rounds"),
    C("PR06-assign-to-copy", "rewrite", "equivalent",
      'return df.assign(double=df.amount * 2)', 'out = df.copy()\n    out["double"] = out["amount"] * 2\n    return out'),
    C("PS01-groupby-dropna", "subtle", "different",
      'return df.groupby("cust")["amount"].sum()', 'return df.groupby("cust", dropna=False)["amount"].sum()',
      "NULL keys: default drops the group"),
    C("PS02-mean-vs-sum-over-len", "subtle", "different",
      'return pd.Series({"m": df.amount.mean()})', 'return pd.Series({"m": df.amount.sum() / len(df)})',
      "NaN rows count in the denominator"),
    C("PS03-dedupe-subset", "subtle", "different",
      'return df.drop_duplicates()', 'return df.drop_duplicates(subset=["cust"])'),
    C("PS04-gt-vs-ge", "subtle", "different",
      'return df[df.amount > 0]', 'return df[df.amount >= 0]'),
    C("PS05-strip-dropped", "subtle", "different",
      'return df.cust.str.strip().str.lower()', 'return df.cust.str.lower()'),
    C("PS06-count-vs-size", "subtle", "different",
      'return df.groupby("cust")["amount"].count()', 'return df.groupby("cust")["amount"].size()',
      "count skips NaN, size does not"),
    C("PS07-aligned-vs-positional", "subtle", "different",
      'return df.amount + df.amount.iloc[::-1]', 'return pd.Series(df.amount.values + df.amount.values[::-1])',
      "index alignment vs position"),
]
