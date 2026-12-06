"""Frozen holdout for the equivalence check (written before the first run; see PROTOCOL.md).
Labels are by semantics of the engine named. Fields: id, stack, expected, old, new, ordered, schema.
"""
SQL_ORD = {"orders": {"id": "integer", "cust": "text", "amount": "number"}}
SQL_OC = {**SQL_ORD, "customers": {"cust": "text", "region": "text"}}
DF = {"id": "int", "cust": "str", "amount": "float", "qty": "int"}
EQ, DIFF = "equivalent", "different"
CASES = []

def sql(id, exp, old, new, schema=SQL_ORD):
    CASES.append(dict(id=id, stack="sql", expected=exp, old=old, new=new, ordered=False, schema=schema))

def df(stack, id, exp, old, new, ordered=False):
    head = "import pandas as pd\nimport numpy as np\n" if stack == "pandas" else "import polars as pl\n"
    mk = lambda body: head + "\n\ndef f(df):\n" + "".join("    " + l + "\n" for l in body.split("\n"))
    CASES.append(dict(id=id, stack=stack, expected=exp, old=mk(old), new=mk(new), ordered=ordered, schema=DF))

# ---------------- SQL (DuckDB after sqlglot) ----------------
sql("HS01", EQ, "select cust, max(amount) as m from orders group by cust",
    "select cust, amount as m from (select cust, amount, row_number() over (partition by cust order by amount desc nulls last) rn from orders) t where rn = 1")
sql("HS02", EQ, "select id from orders where amount between 1 and 10", "select id from orders where amount >= 1 and amount <= 10")
sql("HS03", EQ, "select id from orders where cust in ('a','b')", "select id from orders where cust = 'a' or cust = 'b'")
sql("HS04", EQ, "select cust, count(*) as n from orders group by cust", "select cust, count(1) as n from orders group by cust")
sql("HS05", EQ, "select id, case when amount > 0 then 'pos' else 'nonpos' end as s from orders",
    "select id, case when amount <= 0 or amount is null then 'nonpos' else 'pos' end as s from orders")
sql("HS06", EQ, "select cust from orders union select cust from customers",
    "select distinct cust from (select cust from orders union all select cust from customers) t", SQL_OC)
sql("HS07", EQ, "select o.id, c.region from orders o left join customers c on o.cust = c.cust",
    "select o.id, c.region from customers c right join orders o on o.cust = c.cust", SQL_OC)
sql("HS08", EQ, "select cust, sum(amount) as s from orders group by cust",
    "select cust, sum(amount) as s from orders where cust is not null group by cust union all select null as cust, sum(amount) as s from orders where cust is null having count(*) > 0")
sql("HS09", EQ, "select distinct id, cust from orders", "select id, cust from orders group by id, cust")
sql("HS10", EQ, "select id, nullif(cust, '') as c from orders", "select id, case when cust = '' then null else cust end as c from orders")
sql("HS11", EQ, "select count(distinct cust) as n from orders", "select count(*) as n from (select distinct cust from orders where cust is not null) t")
sql("HS12", EQ, "select id from orders where amount > (select avg(amount) from orders)",
    "select o.id from orders o cross join (select avg(amount) as a from orders) t where o.amount > t.a")
sql("HS13", DIFF, "select id from orders where amount < 100", "select id from orders where amount <= 100")
sql("HS14", DIFF, "select cust, sum(amount) as s from orders group by cust", "select cust, sum(distinct amount) as s from orders group by cust")
sql("HS15", DIFF, "select o.id, c.region from orders o join customers c on o.cust = c.cust",
    "select o.id, c.region from orders o left join customers c on o.cust = c.cust", SQL_OC)
sql("HS16", DIFF, "select cust, avg(amount) as a from orders group by cust", "select cust, sum(amount) / count(*) as a from orders group by cust")
sql("HS17", DIFF, "select id from orders where cust <> 'a'", "select id from orders where cust <> 'a' or cust is null")
sql("HS18", DIFF, "select cust from orders union select cust from customers", "select cust from orders union all select cust from customers", SQL_OC)
sql("HS19", DIFF, "select count(amount) as n from orders", "select count(*) as n from orders")
sql("HS20", DIFF, "select id, coalesce(amount, 0) as a from orders", "select id, ifnull(amount, 1) as a from orders")
sql("HS21", DIFF, "select lower(cust) as k, count(*) as n from orders group by 1", "select cust as k, count(*) as n from orders group by 1")
sql("HS22", DIFF, "select id from orders where cust like 'a%'", "select id from orders where cust like '%a%'")
sql("HS23", DIFF, "select id from (select id, row_number() over (partition by cust order by id desc) rn from orders) t where rn = 1",
    "select id from (select id, row_number() over (partition by cust order by id asc) rn from orders) t where rn = 1")
sql("HS24", DIFF, "select id, round(amount, 0) as r from orders", "select id, floor(amount) as r from orders")

# ---------------- pandas ----------------
P = lambda *a, **k: df("pandas", *a, **k)
P("HP01", EQ, 'return df[df.amount.notna()]', 'return df.dropna(subset=["amount"])')
P("HP02", EQ, 'return df.groupby("cust", dropna=False)["qty"].sum()', 'return df.groupby("cust", dropna=False).agg(qty=("qty", "sum"))["qty"]')
P("HP03", EQ, 'return df.assign(t=df.amount * df.qty)', 'return df.assign(t=lambda d: d.qty * d.amount)')
P("HP04", EQ, 'return df.amount.clip(lower=0)', 'return df.amount.where(~(df.amount < 0), 0)')
P("HP05", EQ, 'return df.cust.str.upper()', 'return df.cust.map(lambda s: s.upper() if isinstance(s, str) else s)')
P("HP06", EQ, 'return df.drop_duplicates(subset=["cust"], keep="first")', 'return df[~df.cust.duplicated(keep="first")]')
P("HP07", EQ, 'return df[df.qty.isin([1, 2])]', 'return df[(df.qty == 1) | (df.qty == 2)]')
P("HP08", EQ, 'return df.amount.abs()', 'return df.amount.where(df.amount >= 0, -df.amount)')
P("HP09", EQ, 'return df.sort_values(["cust", "id"]).reset_index(drop=True)',
  'return df.sort_values("id", kind="stable").sort_values("cust", kind="stable").reset_index(drop=True)', ordered=True)
P("HP10", EQ, 'return df.groupby("cust")["amount"].count()', 'return df.groupby("cust")["amount"].agg(lambda s: s.notna().sum())')
P("HP11", DIFF, 'return df.groupby("cust")["amount"].sum()', 'return df.groupby("cust")["amount"].sum(min_count=1)')
P("HP12", DIFF, 'return df.drop_duplicates(subset=["cust"], keep="first")', 'return df.drop_duplicates(subset=["cust"], keep="last")')
P("HP13", DIFF, 'return df[df.amount > 0]', 'return df[df.amount >= 0]')
P("HP14", DIFF, 'tot = df.groupby("cust")["qty"].sum().rename("tot")\nreturn df.merge(tot, on="cust")',
  'tot = df.groupby("cust")["qty"].sum().rename("tot")\nreturn df.merge(tot, on="cust", how="left")')
P("HP15", DIFF, 'return df.qty // 2', 'return np.trunc(df.qty / 2)')
P("HP16", DIFF, 'return df.amount.fillna(df.amount.mean())', 'return df.amount.fillna(df.amount.median())')
P("HP17", DIFF, 'return df.sort_values("amount", ascending=False)', 'return df.sort_values("amount", ascending=False, na_position="first")', ordered=True)
P("HP18", DIFF, 'return df.cust.str.strip()', 'return df.cust.str.strip().str.lower()')
P("HP19", DIFF, 'return df.groupby("cust")["qty"].nunique()', 'return df.groupby("cust")["qty"].count()')
P("HP20", DIFF, 'return df.assign(r=df.amount / df.qty)', 'return df.assign(r=df.amount // df.qty)')

# ---------------- Polars ----------------
L = lambda *a, **k: df("polars", *a, **k)
L("HL01", EQ, 'return df.filter(pl.col("amount").is_not_null())', 'return df.drop_nulls("amount")')
L("HL02", EQ, 'return df.with_columns((pl.col("amount") * 2).alias("d"))', 'return df.with_columns(d=pl.col("amount") + pl.col("amount"))')
L("HL03", EQ, 'return df.filter(pl.col("qty").is_in([1, 2]))', 'return df.filter((pl.col("qty") == 1) | (pl.col("qty") == 2))')
L("HL04", EQ, 'return df.unique(subset=["cust"], keep="first", maintain_order=True)', 'return df.filter(pl.col("cust").is_first_distinct())', ordered=True)
L("HL05", EQ, 'return df.select(pl.col("amount").fill_null(0))', 'return df.select(pl.when(pl.col("amount").is_null()).then(0).otherwise(pl.col("amount")).alias("amount"))')
L("HL06", EQ, 'return df.group_by("cust").len()', 'return df.group_by("cust").agg(pl.len().alias("len"))')
L("HL07", EQ, 'return df.sort(["cust", "id"])', 'return df.sort("id").sort("cust", maintain_order=True)', ordered=True)
L("HL08", EQ, 'return df.with_columns(pl.col("cust").str.to_uppercase())', 'return df.with_columns(pl.col("cust").map_elements(lambda s: s.upper(), return_dtype=pl.String))')
L("HL09", EQ, 'return df.filter(pl.col("amount") > 0)', 'return df.filter(~(pl.col("amount") <= 0))')
L("HL10", EQ, 'return df.select(pl.col("qty").sum())', 'return df.select(pl.col("qty").drop_nulls().sum())')
L("HL11", DIFF, 'return df.filter(pl.col("cust") != "a")', 'return df.filter(pl.col("cust").ne_missing("a"))')
L("HL12", DIFF, 'return df.sort("amount")', 'return df.sort("amount", nulls_last=True)', ordered=True)
L("HL13", DIFF, 'return df.select(pl.col("qty") // 2)', 'return df.select((pl.col("qty") / 2).cast(pl.Int64))')
L("HL14", DIFF, 'return df.group_by("cust").agg(pl.col("amount").n_unique())', 'return df.group_by("cust").agg(pl.col("amount").count())')
L("HL15", DIFF, 'return df.unique(subset=["cust"], keep="first", maintain_order=True)', 'return df.unique(subset=["cust"], keep="last", maintain_order=True)', ordered=True)
L("HL16", DIFF, 'tot = df.group_by("cust").agg(pl.col("qty").sum().alias("tot"))\nreturn df.join(tot, on="cust", how="left")',
  'tot = df.group_by("cust").agg(pl.col("qty").sum().alias("tot"))\nreturn df.join(tot, on="cust", how="inner")')
L("HL17", DIFF, 'return df.with_columns(pl.col("amount").round(0))', 'return df.with_columns(pl.col("amount").floor())')
L("HL18", DIFF, 'return df.filter(pl.col("amount") < 100)', 'return df.filter(pl.col("amount") <= 100)')
L("HL19", DIFF, 'return df.select(pl.col("amount").mean())', 'return df.select(pl.col("amount").fill_null(0).mean())')
L("HL20", DIFF, 'return df.group_by("cust").agg(pl.col("qty").first())', 'return df.group_by("cust").agg(pl.col("qty").last())')
