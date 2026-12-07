"""Fresh set 2 (G-series): 10 bug cases + 10 equivalent controls, written 7 Dec 2026 BEFORE the first run.
Sources are issues/PRs/articles not used in market23, documented_extra or fresh_set (F-series).
SQL is our rendering of what each source describes (the sources rarely show the SQL). Same-author caveat applies.
G01 is the same family as F04 (substring matches inside another name) so it is NOT independent of the literal-harvesting fix.
G06 is a documented behaviour change (opt-in trim), not a bug fix. Dialect DuckDB, 200 inputs, seed 1337.
`c` = equivalent control (labelled by reasoning, then checked by running)."""
def C(id, expected, old, new, schema, st, src, note=""):
    return dict(id=id, expected=expected, old=old, new=new, schema=schema, old_dialect=None, new_dialect=None,
                ordered=False, source_type=st, source=src, note=note)

DU = "https://github.com/dbt-labs/dbt-utils/issues/"
UR = {"t": {"u": "text"}}
PO = {"t": {"p": "integer", "o": "text"}}
GC = {"t": {"c1": "text", "c2": "integer"}}
AB = {"a": {"x": "integer"}, "b": {"x": "integer"}}
RF = {"t": {"charge_rate": "number", "refund_rate": "number", "amount": "number"}}
KC = {"t": {"c": "text"}}
SC = {"tickets": {"id": "integer", "d": "date"}, "sched": {"valid_from": "date", "valid_to": "date"}}
TU = {"t": {"x": "integer"}, "u": {"y": "integer"}}
DM = {"a": {"dim": "text", "m": "integer"}, "b": {"dim": "text", "n": "integer"}}

_URL_NEW = ("select case when strpos(u, '?ce=') > 0 then split_part(split_part(u, '?ce=', 2), '&', 1) "
            "when strpos(u, '&ce=') > 0 then split_part(split_part(u, '&ce=', 2), '&', 1) end as p from t")
_AM = "(select x from a except select x from b)"
_BM = "(select x from b except select x from a)"

CASES = [
    C("G01", "different", "select split_part(split_part(u, 'ce=', 2), '&', 1) as p from t",
      "select case when contains(u, '?ce=') then split_part(split_part(u, '?ce=', 2), '&', 1) "
      "when contains(u, '&ce=') then split_part(split_part(u, '&ce=', 2), '&', 1) end as p from t",
      UR, "ISSUE", DU + "884", "short parameter 'ce' matches the end of utm_source; same family as F04"),
    C("G01c", "equivalent", "select case when contains(u, '?ce=') then split_part(split_part(u, '?ce=', 2), '&', 1) "
      "when contains(u, '&ce=') then split_part(split_part(u, '&ce=', 2), '&', 1) end as p from t", _URL_NEW, UR, "ISSUE", DU + "884"),
    C("G02", "different",
      "select p, o from (select p, o, row_number() over (partition by p order by o nulls first) as rn from t) where rn = 1",
      "select p, o from (select p, o, row_number() over (partition by p order by o nulls last) as rn from t) where rn = 1",
      PO, "ISSUE", DU + "621", "deduplicate on Spark orders NULLs first so the NULL row wins; fix is nulls last; rendering is ours"),
    C("G02c", "equivalent",
      "select p, o from (select p, o, row_number() over (partition by p order by o nulls last) as rn from t) where rn = 1",
      "select p, o from (select p, o, row_number() over (partition by p order by (o is null), o) as rn from t) where rn = 1",
      PO, "ISSUE", DU + "621"),
    C("G03", "different",
      "select c1 from t where c2 is not null group by c1 having count(c2) = 0",
      "select c1 from t group by c1 having count(c2) = 0",
      GC, "ISSUE", DU + "838", "at_least_one with group_by: pruning NULLs before grouping hides the group that has only NULLs"),
    C("G03c", "equivalent",
      "select c1 from t group by c1 having count(c2) = 0",
      "select c1 from t group by c1 having sum(case when c2 is not null then 1 else 0 end) = 0 or count(*) = 0", GC, "ISSUE", DU + "838"),
    C("G04", "different",
      f"select (select count(*) from {_AM}) + (select count(*) from {_BM}) + abs((select count(*) from {_AM}) - (select count(*) from {_BM})) as n",
      f"select (select count(*) from {_AM}) + (select count(*) from {_BM}) as n",
      AB, "ISSUE", DU + "836", "equality test failure count inflated by abs(a_minus_b - b_minus_a)"),
    C("G04c", "equivalent",
      f"select (select count(*) from {_AM}) + (select count(*) from {_BM}) as n",
      "select count(*) as n from ((select x from a except select x from b) union all (select x from b except select x from a)) z",
      AB, "ISSUE", DU + "836"),
    C("G05", "different", "select coalesce(charge_rate, 1) * amount as converted from t",
      "select coalesce(charge_rate, refund_rate, 1) * amount as converted from t",
      RF, "ISSUE", "https://www.github.com/fivetran/dbt_shopify/issues/69", "refund receipts carry the rate elsewhere; fallback 1 distorts amounts; rendering is ours"),
    C("G05c", "equivalent", "select coalesce(charge_rate, refund_rate, 1) * amount as converted from t",
      "select case when charge_rate is not null then charge_rate when refund_rate is not null then refund_rate else 1 end * amount as converted from t",
      RF, "ISSUE", "https://www.github.com/fivetran/dbt_shopify/issues/69"),
    C("G06", "different", "select md5(coalesce(cast(c as varchar), '')) as k from t",
      "select md5(coalesce(trim(cast(c as varchar)), '')) as k from t",
      KC, "PR", "https://github.com/dbt-labs/dbt-utils/pull/1069", "documented opt-in behaviour change (trim), not a bug fix"),
    C("G06c", "equivalent", "select md5(coalesce(trim(cast(c as varchar)), '')) as k from t",
      "select md5(trim(coalesce(cast(c as varchar), ''))) as k from t", KC, "PR", "https://github.com/dbt-labs/dbt-utils/pull/1069"),
    C("G07", "different",
      "select t.id, s.valid_from from tickets t join sched s on t.d between s.valid_from and s.valid_to",
      "select t.id, s.valid_from from tickets t join sched s on t.d >= s.valid_from and t.d < s.valid_to",
      SC, "ISSUE", "https://www.github.com/fivetran/dbt_zendesk/issues/144", "adjacent schedule windows share a boundary day: ticket matched twice; rendering is ours"),
    C("G07c", "equivalent",
      "select t.id, s.valid_from from tickets t join sched s on t.d >= s.valid_from and t.d < s.valid_to",
      "select t.id, s.valid_from from tickets t join sched s on t.d >= s.valid_from and not (t.d >= s.valid_to)", SC, "ISSUE",
      "https://www.github.com/fivetran/dbt_zendesk/issues/144"),
    C("G09", "different", "select x from t where x not in (select y from u)",
      "select x from t where not exists (select 1 from u where u.y = t.x)",
      TU, "ARTICLE", "https://kb.databricks.com/dbsql/sql-filters-using-not-in-returning-zero-rows-instead-of-expected-number-of-rows",
      "NOT IN returns nothing when the subquery holds a NULL"),
    C("G09c", "equivalent", "select x from t where not exists (select 1 from u where u.y = t.x)",
      "select t.x from t left join u on u.y = t.x where u.y is null", TU, "ARTICLE", "https://kb.databricks.com/"),
    C("G10", "different", "select a.dim, a.m, b.n from a join b on a.dim = b.dim",
      "select a.dim, a.m, b.n from a join b on a.dim is not distinct from b.dim",
      DM, "ISSUE", "https://lightrun.com/answers/dbt-labs-dbt_metrics-multiple-metrics-macro-does-not-include-results-when-dimension-has-null-values",
      "rows whose dimension is NULL vanish from the join"),
    C("G10c", "equivalent", "select a.dim, a.m, b.n from a join b on a.dim is not distinct from b.dim",
      "select a.dim, a.m, b.n from a join b on a.dim = b.dim or (a.dim is null and b.dim is null)", DM, "ISSUE", "https://lightrun.com/"),
]
