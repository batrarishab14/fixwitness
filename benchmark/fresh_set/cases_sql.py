"""Fresh set (F-series). Sources found 7 Dec 2026 by web search; none of these ids/sources were used in market23 or documented_extra.
Labels and SQL written BEFORE the first run. The tool is NOT tuned on this set. `c` = equivalent control.
SQL is our rendering of what each source describes (sources rarely show the SQL); same-author caveat applies.
Dialect: DuckDB (default), 200 inputs, seed 1337."""
def C(id, expected, old, new, schema, st, src, note=""):
    return dict(id=id, expected=expected, old=old, new=new, schema=schema, old_dialect=None, new_dialect=None,
                ordered=False, source_type=st, source=src, note=note)

DU = "https://github.com/dbt-labs/dbt-utils/issues/"
DE = "https://github.com/calogica/dbt-expectations/issues/258"
FZ = "https://github.com/fivetran/dbt_zendesk/issues/131"
AP = "https://github.com/fivetran/dbt_apple_store/issues/15"
RG = {"t": {"lo": "date", "hi": "date"}}
VT = {"t": {"v": "text"}}
DD = {"t": {"a": "integer", "b": "integer", "c": "integer"}}
UR = {"t": {"u": "text"}}
ZD = {"t": {"id": "integer", "agent_reply_at": "date", "next_start": "date"}}
AS = {"sales": {"app_id": "integer", "d": "date", "units": "integer"}, "apps": {"app_id": "integer", "app_name": "text"}}

CASES = [
    C("F01", "different",
      "select lo, hi from (select lo, hi, lead(lo) over (order by lo, hi) as nxt, row_number() over (order by lo desc, hi desc) = 1 as is_last from t) "
      "where not is_last and (nxt is null or nxt < hi)",
      "select lo, hi from (select lo, hi, lead(lo) over (order by lo, hi) as nxt from t) where nxt is not null and nxt < hi",
      RG, "ISSUE", DU + "981", "mutually_exclusive_ranges: duplicated zero-length ranges flagged (is_last_record uses desc order); simplified rendering"),
    C("F01c", "equivalent",
      "select lo, hi from (select lo, hi, lead(lo) over (order by lo, hi) as nxt from t) where nxt is not null and nxt < hi",
      "select a.lo, a.hi from (select lo, hi, lead(lo) over (order by lo, hi) as nxt from t) a where a.nxt < a.hi", RG, "ISSUE", DU + "981"),
    C("F02", "different",
      "select v from (select v, row_number() over (order by count(*) desc) as rk from t group by v) where rk = 1 and v not in ('a')",
      "select v from (select v, rank() over (order by count(*) desc) as rk from t group by v) where rk = 1 and v not in ('a')",
      VT, "ISSUE", DE, "most_common_value_to_be_in_set: ties dropped by row_number; rank keeps them"),
    C("F02c", "equivalent",
      "select v from (select v, rank() over (order by count(*) desc) as rk from t group by v) where rk = 1 and v not in ('a')",
      "select v from t group by v having count(*) = (select max(c) from (select count(*) c from t group by v)) and v not in ('a')", VT, "ISSUE", DE),
    C("F03", "different",
      "select distinct d.* from t d natural join (select *, row_number() over (partition by a order by b desc) as rn from t) r where r.rn = 1",
      "select a, b, c from (select *, row_number() over (partition by a order by b desc) as rn from t) where rn = 1",
      DD, "ISSUE", DU + "814", "deduplicate: natural join on all columns loses rows whose non-key column is NULL (reported on Spark); rendering on DuckDB"),
    C("F03c", "equivalent",
      "select a, b, c from (select *, row_number() over (partition by a order by b desc) as rn from t) where rn = 1",
      "select a, b, c from (select *, row_number() over (partition by a order by b desc) as rn from t) x where x.rn <= 1", DD, "ISSUE", DU + "814"),
    C("F04", "different",
      "select nullif(split_part(split_part(u, 'g=', 2), '&', 1), '') as p from t",
      "select nullif(regexp_extract(u, '[?&]g=([^&]+)', 1), '') as p from t",
      UR, "ISSUE", DU + "980", "get_url_parameter matches 'msg=' for parameter 'g'; macro SQL not shown in the issue, rendering is ours"),
    C("F04c", "equivalent",
      "select nullif(regexp_extract(u, '[?&]g=([^&]+)', 1), '') as p from t",
      "select case when regexp_matches(u, '[?&]g=([^&]+)') then nullif(regexp_extract(u, '[?&]g=([^&]+)', 1), '') end as p from t", UR, "ISSUE", DU + "980"),
    C("F05", "different",
      "select id from t where agent_reply_at is null and date '2026-01-01' < next_start",
      "select id from t where agent_reply_at is null and (date '2026-01-01' < next_start or next_start is null)",
      ZD, "ISSUE", FZ, "zendesk SLA filter: NULL next_schedule_start makes the comparison NULL, ticket dropped"),
    C("F05c", "equivalent",
      "select id from t where agent_reply_at is null and (date '2026-01-01' < next_start or next_start is null)",
      "select id from t where agent_reply_at is null and not (date '2026-01-01' >= next_start)", ZD, "ISSUE", FZ),
    C("F06", "different",
      "select s.d, s.app_id, a.app_name, sum(s.units) as units from sales s join apps a on a.app_id = s.app_id group by 1, 2, 3",
      "select s.d, s.app_id, max(a.app_name) as app_name, sum(s.units) as units from sales s join apps a on a.app_id = s.app_id group by 1, 2",
      AS, "ISSUE", AP, "apple_store: unique-combination test fails, duplicates differ only by app_name; rendering is ours (SQL not shown); fix proposed in thread: one name per app"),
    C("F06c", "equivalent",
      "select s.d, s.app_id, max(a.app_name) as app_name, sum(s.units) as units from sales s join apps a on a.app_id = s.app_id group by 1, 2",
      "select s.d, s.app_id, max(a.app_name) filter (where a.app_name is not null) as app_name, sum(s.units) as units from sales s join apps a on a.app_id = s.app_id group by 1, 2", AS, "ISSUE", AP)
]
OUT_OF_SCOPE = [
    ("dbt-utils#875", "not_null_proportion cast(count(*) as numeric) is NULL on Databricks decimal(10,0): engine type limits, not reproducible on DuckDB"),
    ("dbt-core#7595", "ephemeral CTE compiled with second WITH (sqlparse 0.4.4): compile-time, no data result"),
    ("dzone dbt false failures", "implicit cast makes the job fail on Snowflake optimizer pruning: error, engine-specific"),
]
