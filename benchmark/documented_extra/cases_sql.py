"""Documented cases added after market23 (see README.md for sources and honesty notes).
Labels were written here BEFORE the first run (commit order shows it). Ids E<n>; "c" suffix = equivalent control
(a correct rewrite of the same fix, expected `equivalent`). Orientation: old = the code as documented broken,
new = the documented fix, unless the source is a "wrong fix" example (E09), where new = the wrong fix.
Source types: ISSUE = real bug report in a project tracker; WRITEUP = migration/post-mortem write-up by a practitioner;
TUTORIAL = worked example in an article (numbers there are demo data, not an incident).
Each case: id, expected, old, new, schema, old_dialect, new_dialect, ordered, source_type, source, note.
"""
def C(id, expected, old, new, schema, st, src, note="", ordered=False):
    return dict(id=id, expected=expected, old=old, new=new, schema=schema, old_dialect=None, new_dialect=None,
                ordered=ordered, source_type=st, source=src, note=note)

MT = "https://www.montecarlo.ai/blog-how-tsa-caught-16k-a-day-bug"
EL = "https://www.github.com/elementary-data/dbt-data-reliability/issues/711"
DU = "https://github.com/dbt-labs/dbt-utils/issues/973"
AWS = "https://aws.amazon.com/blogs/database/handle-empty-strings-when-migrating-from-oracle-to-postgresql"
OW = "https://www.owox.com/blog/articles/join-fan-out-wrong-totals"
BD = "https://braindetox.kr/en/posts/sql_left_join_where_becomes_inner.html"
GC = "https://levelup.gitconnected.com/how-to-build-reliable-dbt-incremental-models-late-data-microbatch-and-tests-that-catch-duplicates-804312455456"
HN = "https://hackernoon.com/5-sql-mistakes-that-return-wrong-results-without-throwing-errors"

OPP = {"opp": {"id": "integer", "cid": "text", "uid": "text"}, "mc": {"id": "text", "aliases": "text"}}
BK = {"t": {"bucket_end": "date", "v": "number"}}
RC = {"t": {"g": "text", "n": "integer"}}
TN = {"t": {"id": "integer", "tname": "text"}}
ST = {"sales": {"store": "integer", "day": "date", "amt": "number"}, "traffic": {"store": "integer", "day": "date", "footfall": "integer"}}
PR = {"sales": {"id": "integer", "cat": "text", "d": "date", "amt": "number"},
      "promos": {"cat": "text", "start_d": "date", "end_d": "date"}}
CO = {"customers": {"customer_id": "integer"}, "orders": {"customer_id": "integer", "status": "text"}}
INC = {"src": {"id": "integer", "updated_at": "date", "loaded_at": "date"},
       "tgt": {"id": "integer", "updated_at": "date", "loaded_at": "date"}}
PH = {"customers": {"id": "integer", "phone": "text"}}

CASES = [
    C("E01", "different",
      "select o.id as oid, m.id as mid from opp o left join mc m on m.id = o.cid or m.aliases like '%' || o.uid || '%'",
      "select o.id as oid, m.id as mid from opp o left join mc m on m.id = o.cid or "
      "(not exists (select 1 from mc x where x.id = o.cid) and m.aliases like '%' || o.uid || '%')",
      OPP, "WRITEUP", MT, "OR alias fallback matched in addition to the direct id: 64 duplicate rows a day; fix gives direct match priority"),
    C("E01c", "equivalent",
      "select o.id as oid, m.id as mid from opp o left join mc m on m.id = o.cid or "
      "(not exists (select 1 from mc x where x.id = o.cid) and m.aliases like '%' || o.uid || '%')",
      "select o.id as oid, m.id as mid from opp o left join mc m on case when exists (select 1 from mc x where x.id = o.cid) "
      "then m.id = o.cid else m.aliases like '%' || o.uid || '%' end", OPP, "WRITEUP", MT),
    C("E02", "different",
      "select v from t where bucket_end >= (select max(bucket_end) from t) - interval 1 day",
      "select v from t where bucket_end > (select max(bucket_end) from t) - interval 1 day",
      BK, "ISSUE", EL, "detection_period of 1 day alerted on about 2 days of data: >= instead of >"),
    C("E02c", "equivalent",
      "select v from t where bucket_end > (select max(bucket_end) from t) - interval 1 day",
      "select v from t where bucket_end + interval 1 day > (select max(bucket_end) from t)", BK, "ISSUE", EL),
    C("E03", "different", "select sum(n) as fail from t where n <> 0", "select coalesce(sum(n), 0) as fail from t where n <> 0",
      RC, "ISSUE", DU, "simplified: equal_rowcount returned NULL instead of 0 when both tables are empty (dbt-utils 1.1.1)"),
    C("E03c", "equivalent", "select coalesce(sum(n), 0) as fail from t where n <> 0",
      "select ifnull(sum(n), 0) as fail from t where n <> 0", RC, "ISSUE", DU),
    C("E04", "different", "select id from t where nullif(tname, '') is null", "select id from t where tname is null",
      TN, "WRITEUP", AWS, "Oracle treats '' as NULL, PostgreSQL does not: IS NULL"),
    C("E04c", "equivalent", "select id from t where nullif(tname, '') is null",
      "select id from t where tname is null or tname = ''", TN, "WRITEUP", AWS),
    C("E05", "different", "select id, coalesce(nullif(tname, ''), 'A') as v from t", "select id, coalesce(tname, 'A') as v from t",
      TN, "WRITEUP", AWS, "same root cause as E04, COALESCE"),
    C("E05c", "equivalent", "select id, coalesce(nullif(tname, ''), 'A') as v from t",
      "select id, case when tname is null or tname = '' then 'A' else tname end as v from t", TN, "WRITEUP", AWS),
    C("E06", "different",
      "select id, case when nullif(tname, '') is null then 'NULL' else 'NOT NULL' end as k from t",
      "select id, case when tname is null then 'NULL' else 'NOT NULL' end as k from t", TN, "WRITEUP", AWS, "same root cause, CASE"),
    C("E06c", "equivalent",
      "select id, case when nullif(tname, '') is null then 'NULL' else 'NOT NULL' end as k from t",
      "select id, case when tname is null or tname = '' then 'NULL' else 'NOT NULL' end as k from t", TN, "WRITEUP", AWS),
    C("E07", "different", "select id, length(nullif(tname, '')) as l from t", "select id, length(tname) as l from t",
      TN, "WRITEUP", AWS, "same root cause, LENGTH('') is NULL in Oracle, 0 in PostgreSQL"),
    C("E07c", "equivalent", "select id, length(nullif(tname, '')) as l from t",
      "select id, case when tname = '' then null else length(tname) end as l from t", TN, "WRITEUP", AWS),
    C("E08", "different",
      "select sum(t.footfall) as visitors from sales s join traffic t on s.store = t.store and s.day = t.day",
      "select sum(t.footfall) as visitors from traffic t where exists (select 1 from sales s where s.store = t.store and s.day = t.day)",
      ST, "TUTORIAL", OW, "footfall summed once per sales line (demo data in the source)"),
    C("E08c", "equivalent",
      "select sum(t.footfall) as visitors from traffic t where exists (select 1 from sales s where s.store = t.store and s.day = t.day)",
      "select sum(t.footfall) as visitors from traffic t join (select distinct store, day from sales) s on s.store = t.store and s.day = t.day",
      ST, "TUTORIAL", OW),
    C("E09", "different",
      "select sum(t.footfall) as visitors from traffic t where exists (select 1 from sales s where s.store = t.store and s.day = t.day)",
      "select sum(distinct t.footfall) as visitors from sales s join traffic t on s.store = t.store and s.day = t.day",
      ST, "TUTORIAL", OW, "SUM(DISTINCT) offered as a fix to the fan-out: wrong when two store-days have equal footfall"),
    C("E10", "different",
      "select sum(s.amt) as total from sales s join promos p on s.cat = p.cat and s.d between p.start_d and p.end_d",
      "select sum(s.amt) as total from sales s where exists (select 1 from promos p where s.cat = p.cat and s.d between p.start_d and p.end_d)",
      PR, "TUTORIAL", OW, "overlapping promotion ranges multiply sales lines"),
    C("E10c", "equivalent",
      "select sum(s.amt) as total from sales s where exists (select 1 from promos p where s.cat = p.cat and s.d between p.start_d and p.end_d)",
      "select sum(s.amt) as total from sales s where (select count(*) from promos p where s.cat = p.cat and s.d between p.start_d and p.end_d) > 0",
      PR, "TUTORIAL", OW),
    C("E11", "different",
      "select c.customer_id, o.status from customers c left join orders o on c.customer_id = o.customer_id where o.status = 'paid'",
      "select c.customer_id, o.status from customers c left join orders o on c.customer_id = o.customer_id and o.status = 'paid'",
      CO, "WRITEUP", BD + " (same pattern in " + OW + " and " + HN + ")", "report count slightly low every month: LEFT JOIN turned inner by WHERE"),
    C("E11c", "equivalent",
      "select c.customer_id, o.status from customers c left join orders o on c.customer_id = o.customer_id and o.status = 'paid'",
      "select c.customer_id, o.status from customers c left join (select * from orders where status = 'paid') o on c.customer_id = o.customer_id",
      CO, "WRITEUP", BD),
    C("E12", "different", "select id from src where updated_at > (select max(updated_at) from tgt)",
      "select id from src where loaded_at >= (select max(loaded_at) from tgt) - interval 3 day",
      INC, "TUTORIAL", GC, "incremental filter on business time drops late events; fix uses load time with a 3-day lookback"),
    C("E12c", "equivalent", "select id from src where loaded_at >= (select max(loaded_at) from tgt) - interval 3 day",
      "select id from src where loaded_at + interval 3 day >= (select max(loaded_at) from tgt)", INC, "TUTORIAL", GC),
    C("E13", "different", "select id from customers where phone = null", "select id from customers where phone is null",
      PH, "TUTORIAL", HN, "= NULL never true"),
    C("E13c", "equivalent", "select id from customers where phone is null", "select id from customers where not (phone is not null)",
      PH, "TUTORIAL", HN),
]

# Documented cases found in the same search that cannot be an old/new code pair (reported separately, not run).
OUT_OF_SCOPE = [
    ("X01", "https://dev.to/de_clerke/-dbt-in-production-5-gotchas-that-broke-my-pipelines-1aln", "dbt run replaced a raw table with a view of the same name (3,200 rows lost); materialization and naming, no query diff"),
    ("X02", "same", "dbt +schema produced public_staging, not staging: config, not query"),
    ("X03", "same", "incremental on_schema_change=ignore dropped a new column: config, not query"),
    ("X04", "https://www.github.com/calogica/dbt-expectations/issues/212", "date-only column compared with a timestamp relative to run time: depends on the clock"),
    ("X05", "https://www.github.com/calogica/dbt-expectations/issues/236", "DST gap flagged as missing hour on Snowflake timestamp_tz: needs the Snowflake time zone engine"),
    ("X06", "https://wiki.postgresql.org/wiki/Things_to_find_out_about_when_moving_from_MySQL_to_PostgreSQL", "MySQL || is OR, PostgreSQL || concatenates: same text, different engine, the text does not change"),
    ("X07", "https://docs.celonis.com/en/known-transpilation-issues.html", "Vertica CAST AS CHAR(n) counts bytes; LISTAGG max_length; date guess: engine semantics, not reproducible on DuckDB"),
    ("X08", "https://dev.to/tradevodata/we-shipped-a-10x-error-on-general-mills-heres-the-bug-and-the-check-that-would-have-caught-it-5gml", "Python tag-priority list and dict last-wins: Python code, not a table in table out function; not attempted"),
    ("X09", "https://github.com/tobymao/sqlglot/discussions/2995", "transpiled DuckDB range() fails to parse in SQLite: a parse error, not a different result"),
    ("X10", "https://github.com/dbt-labs/dbt-utils/issues/848", "not_constant false positive for a group of one: the issue does not show the macro SQL, so no honest pair can be written"),
]
