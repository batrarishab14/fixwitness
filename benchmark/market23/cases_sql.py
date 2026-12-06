"""The 23 documented cases from study/MARKET_PAIN_2026-12-06.md that can be written as old/new SQL, plus
equivalent controls (correct fixes of the same pattern). Labels are fixed here BEFORE the run (see README.md).
Case ids M<n> match the table in the study. Cases the study marked N (cause outside the code diff) are in
OUT_OF_SCOPE with the reason, and are not run.
Each case: id, expected, old, new, schema, old_dialect, new_dialect, ordered, note.
"""
def C(id, expected, old, new, schema, od=None, nd=None, ordered=False, note=""):
    return dict(id=id, expected=expected, old=old, new=new, schema=schema, old_dialect=od, new_dialect=nd,
                ordered=ordered, note=note)

PROMO = {"orders": {"id": "integer", "promo": "text", "amount": "number"}, "promos": {"code": "text", "pct": "number"}}
OI = {"orders": {"id": "integer", "total": "number"}, "items": {"order_id": "integer", "sku": "text"}}
SUBS = {"subs": {"plan_id": "integer", "plan_name": "text", "revenue": "number"}}
CUS = {"cust_old": {"id": "integer", "name": "text"}, "cust_new": {"id": "integer", "name": "text"}}
TD = {"t": {"d": "date", "amt": "number"}}
CA = {"t": {"cust": "text", "d": "date", "amt": "number"}}
DISC = {"t": {"acct": "integer", "disc": "number", "prio": "integer"}}
NUL = {"t": {"id": "integer", "amt": "number"}}
WIN = {"t": {"c": "text", "d": "date", "v": "number"}}
TWO = {"t": {"a": "date", "b": "date"}}
DIV = {"t": {"a": "number", "b": "number"}}
NI = {"orders": {"id": "integer", "cust": "text"}, "blocked": {"cust": "text"}}

CASES = [
    C("M01", "different", "select sum(o.amount) as s from orders o",
      "select sum(o.amount) as s from orders o left join promos p on o.promo = p.code", PROMO, note="promo join fan-out"),
    C("M01c", "equivalent", "select sum(o.amount) as s from orders o",
      "select sum(o.amount) as s from orders o left join (select distinct code from promos) p on o.promo = p.code", PROMO),
    C("M02", "different", "select sum(total) as s from orders",
      "select sum(o.total) as s from orders o join items i on i.order_id = o.id", OI, note="order total repeated per item"),
    C("M03", "different", "select plan_name, sum(revenue) as r from subs group by plan_name",
      "select plan_name, sum(revenue) as r from subs group by plan_id, plan_name", SUBS, note="grain includes plan_id"),
    C("M03c", "equivalent", "select plan_name, sum(revenue) as r from subs group by plan_name",
      "select plan_name, sum(revenue) as r from subs group by 1", SUBS),
    C("M04", "different", "select id from cust_new",
      "select id from cust_old union all select id from cust_new", CUS, note="pre/post cutover overlap"),
    C("M04c", "equivalent", "select id from cust_new union select id from cust_old",
      "select id from cust_old union select id from cust_new", CUS),
    C("M05", "different", "select sum(amt) as s from t where d >= '2024-01-01' and d < '2024-07-01'",
      "select sum(amt) as s from (select * from t where d >= '2024-01-01' and d < '2024-04-01' union all "
      "select * from t where d >= '2024-03-01' and d < '2024-07-01') x", TD, note="boundary month in two branches"),
    C("M05c", "equivalent", "select sum(amt) as s from t where d >= '2024-01-01' and d < '2024-07-01'",
      "select sum(amt) as s from (select * from t where d >= '2024-01-01' and d < '2024-04-01' union all "
      "select * from t where d >= '2024-04-01' and d < '2024-07-01') x", TD),
    C("M06", "different", "select id, amt as v from t", "select id, amt * 100000 as v from t", NUL, note="dollars vs millicents"),
    C("M07", "different",
      "select acct, disc from (select acct, disc, row_number() over (partition by acct order by prio) as rn from t) x where rn = 1",
      "select acct, disc from (select acct, disc, row_number() over (partition by acct) as rn from t) x where rn = 1", DISC,
      note="discount priority relies on implicit order"),
    C("M07c", "equivalent",
      "select acct, disc from (select acct, disc, row_number() over (partition by acct order by prio, disc) as rn from t) x where rn = 1",
      "select acct, disc from t qualify row_number() over (partition by acct order by prio asc nulls last, disc asc) = 1", DISC,
      note="same ordering written as QUALIFY"),
    C("M08", "different", "select quarter(d) as q from t",
      "select case when month(d) between 1 and 3 then 1 when month(d) between 4 and 7 then 2 when month(d) between 8 and 9 then 3 when month(d) between 10 and 12 then 4 end as q from t",
      TD, note="fiscal quarter boundary wrong (Q2 spans 4 months)"),
    C("M08c", "equivalent", "select quarter(d) as q from t",
      "select case when month(d) between 1 and 3 then 1 when month(d) between 4 and 6 then 2 when month(d) between 7 and 9 then 3 when month(d) between 10 and 12 then 4 end as q from t", TD),
    C("M12", "different", "select cust, sum(amt) over (partition by cust) as tot from t",
      "with g as (select cust, d, sum(amt) as amt from t group by cust, d) select cust, sum(amt) over (partition by cust) as tot from g",
      CA, note="window granularity changed by moving into CTE"),
    C("M13", "different", "select id from t order by amt desc", "select id from t order by amt desc", NUL,
      od="snowflake", nd="trino", ordered=True, note="NULLs sort first on desc in Snowflake, last in Trino"),
    C("M13c", "equivalent", "select id from t order by amt desc", "select id from t order by amt desc nulls first", NUL,
      od="snowflake", nd="trino", ordered=True),
    C("M14", "different", "select c, last_value(v) over (partition by c order by d) as lv from t",
      "select c, last_value(v) over (partition by c order by d) as lv from t", WIN,
      od="snowflake", nd="trino", note="default frame: whole partition vs up to current row (per the source post)"),
    C("M14c", "equivalent", "select c, last_value(v) over (partition by c order by d rows between unbounded preceding and unbounded following) as lv from t",
      "select c, last_value(v) over (partition by c order by d rows between unbounded preceding and unbounded following) as lv from t", WIN,
      od="snowflake", nd="trino"),
    C("M15", "different", "select dayofweek(d) as w from t", "select isodow(d) as w from t", TD, note="Sunday is 0 vs 7"),
    C("M15c", "equivalent", "select dayofweek(d) as w from t", "select isodow(d) % 7 as w from t", TD),
    C("M17", "different", "select datediff(day, a, b) as n from t", "select datediff(day, b, a) as n from t", TWO,
      od="snowflake", nd="snowflake", note="argument order swapped"),
    C("M17b", "different", "select datediff(b, a) as n from t", "select datediff(day, b, a) as n from t", TWO,
      od="spark", nd="snowflake", note="migration keeps spark argument order in snowflake"),
    C("M17c", "equivalent", "select datediff(b, a) as n from t", "select datediff(day, a, b) as n from t", TWO,
      od="spark", nd="snowflake"),
    C("M18", "different", "select a / b as r from t", "select div0(a, b) as r from t", DIV,
      od="spark", nd="snowflake", note="NULL on zero vs 0"),
    C("M18c", "equivalent", "select a / b as r from t", "select a / nullif(b, 0) as r from t", DIV, od="spark", nd="snowflake"),
    C("M23", "different", "select id from orders where cust not in (select cust from blocked)",
      "select id from orders o where not exists (select 1 from blocked b where b.cust = o.cust)", NI, note="NOT IN with NULLs"),
    C("M23c", "equivalent", "select id from orders where cust is not null and cust not in (select cust from blocked where cust is not null)",
      "select id from orders o where cust is not null and not exists (select 1 from blocked b where b.cust = o.cust)", NI,
      note="first control (without the cust IS NOT NULL guard) was mislabelled by the author: NULL cust differs; corrected before any generator change"),
]

# (study case number, reason). Not run: nothing in an old/new code pair shows the difference.
OUT_OF_SCOPE = [
    ("M09", "partner CSV prefixes differ from the database: a data mismatch, code unchanged"),
    ("M10", "the 2.185x multiplier lives in a database row, not in code"),
    ("M11", "2 years of history lost when a region moved schema: needs production data and migration history"),
    ("M16", "SEQ4 date spine gaps depend on warehouse size: engine runtime behaviour"),
    ("M19", "pandas library upgrade, user code unchanged: no old/new code pair (would need two library versions)"),
    ("M20", "pandas library upgrade, user code unchanged: same"),
    ("M22", "Spark ANSI mode default changed: a session setting, not a code change"),
]
