"""10 pandas edit requests (8 Dec 2026), written by us BEFORE any agent ran. Input df columns: id int, cust str, amount float. Function f(df) in old.py."""
SCHEMA = {"id": "int", "cust": "str", "amount": "float"}
P = lambda id, request, body: dict(id=id, request=request, old="import pandas as pd\n\n\ndef f(df):\n" + "".join("    " + l + "\n" for l in body.strip().split("\n")))
TASKS = [
P("P01","Make this faster and more idiomatic.",'return df.groupby("cust")["amount"].sum()'),
P("P02","Replace the apply with a vectorised version.",'out = df.copy()\nout["tier"] = out["amount"].apply(lambda a: "big" if a > 100 else "small")\nreturn out'),
P("P03","Remove the explicit loop.",'rows = []\nfor _, r in df.iterrows():\n    if r["amount"] > 0:\n        rows.append(r)\nreturn pd.DataFrame(rows)'),
P("P04","Simplify the null handling.",'out = df.copy()\nout["amount"] = out["amount"].fillna(0)\nout = out[out["amount"] != 0]\nreturn out'),
P("P05","Rewrite using merge instead of map.",'m = df.groupby("cust")["amount"].mean()\nout = df.copy()\nout["cust_avg"] = out["cust"].map(m)\nreturn out'),
P("P06","Use drop_duplicates instead of the groupby.",'return df.groupby("cust", as_index=False).first()'),
P("P07","Rewrite the filter with query().",'return df[(df["amount"] > 10) & (df["cust"] != "x")]'),
P("P08","Compute the share of total more simply.",'out = df.copy()\nout["share"] = out["amount"] / out["amount"].sum()\nreturn out'),
P("P09","Use sort_values and head instead of nlargest.",'return df.nlargest(3, "amount")'),
P("P10","Replace the boolean flag column logic with np.where-style code.",'out = df.copy()\nout["flag"] = (out["amount"] > 0) & out["cust"].notna()\nreturn out'),
]
