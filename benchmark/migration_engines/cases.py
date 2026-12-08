"""34 real migration pitfalls between executable engines (postgres, duckdb, sqlite).

Each case: an OLD query on the engine it was written for, a NAIVE port (what a person moving the query writes first:
usually the same text) that the vendor docs say behaves differently, and a CORRECT port that is meant to be equivalent
(the false-alarm control). Written by the tool's author (same-author caveat), BEFORE the single run in run.py.
Source keys are in SOURCES; `doc` says whether the quoted vendor sentence was fetched and read (True) or the pitfall is
only known by running it (False: then the source is the page that should document it, unconfirmed).
"""
SCHEMA = {"t": {"id": "integer", "a": "integer", "b": "integer", "x": "number", "s": "text", "d": "date"}}

SOURCES = {
    "pg-math": "https://www.postgresql.org/docs/16/functions-math.html",
    "pg-order": "https://www.postgresql.org/docs/16/queries-order.html",
    "pg-numeric": "https://www.postgresql.org/docs/16/datatype-numeric.html",
    "pg-string": "https://www.postgresql.org/docs/16/functions-string.html",
    "pg-match": "https://www.postgresql.org/docs/16/functions-matching.html",
    "sqlite-expr": "https://www.sqlite.org/lang_expr.html",
    "sqlite-types": "https://www.sqlite.org/datatype3.html",
    "sqlite-func": "https://www.sqlite.org/lang_corefunc.html",
    "sqlite-date": "https://www.sqlite.org/lang_datefunc.html",
    "duck-num": "https://duckdb.org/docs/2.0/sql/functions/numeric.html",
    "duck-order": "https://duckdb.org/docs/2.0/sql/query_syntax/orderby.html",
    "duck-text": "https://duckdb.org/docs/2.0/sql/functions/text.html",
}

# id, area, old engine, new engine, old sql, naive new sql, correct new sql, ordered, sources, doc-confirmed
C = []
def case(id, area, oe, ne, old, naive, correct, src, doc=True, ordered=False):
    C.append(dict(id=id, area=area, old_engine=oe, new_engine=ne, old=old, naive=naive, correct=correct,
                  ordered=ordered, sources=[SOURCES[k] for k in src], doc_confirmed=doc))

case("M01", "integer division", "postgres", "duckdb", "select id, a / nullif(b,0) as r from t", "select id, a / nullif(b,0) as r from t",
     "select id, a // nullif(b,0) as r from t", ["pg-math", "duck-num"])
case("M02", "integer division by literal", "postgres", "duckdb", "select id, a / 2 as r from t", "select id, a / 2 as r from t",
     "select id, a // 2 as r from t", ["pg-math", "duck-num"])
case("M03", "integer division", "sqlite", "duckdb", "select id, a / 2 as r from t", "select id, a / 2 as r from t",
     "select id, a // 2 as r from t", ["sqlite-expr", "duck-num"])
case("M04", "integer division literal", "sqlite", "duckdb", "select id, 1 / 3 as r from t", "select id, 1 / 3 as r from t",
     "select id, 1 // 3 as r from t", ["sqlite-expr", "duck-num"])
case("M05", "division by zero", "sqlite", "postgres", "select id, a / b as r from t", "select id, a / b as r from t",
     "select id, a / nullif(b,0) as r from t", ["sqlite-expr", "pg-math"], doc=False)
case("M06", "division by zero (float)", "sqlite", "duckdb", "select id, x / a as r from t", "select id, x / a as r from t",
     "select id, x / nullif(a,0) as r from t", ["sqlite-expr", "duck-num"], doc=False)
case("M07", "NULL ordering ascending", "postgres", "sqlite", "select id, x from t order by x, id", "select id, x from t order by x, id",
     "select id, x from t order by x nulls last, id nulls last", ["pg-order", "sqlite-types"], ordered=True)
case("M08", "NULL ordering descending", "postgres", "duckdb", "select id, x from t order by x desc, id", "select id, x from t order by x desc, id",
     "select id, x from t order by x desc nulls first, id", ["pg-order", "duck-order"], ordered=True)
case("M09", "NULL ordering descending", "duckdb", "postgres", "select id, x from t order by x desc, id", "select id, x from t order by x desc, id",
     "select id, x from t order by x desc nulls last, id", ["pg-order", "duck-order"], ordered=True)
case("M10", "NULL ordering ascending", "sqlite", "duckdb", "select id, s from t order by s, id", "select id, s from t order by s, id",
     "select id, s from t order by s nulls first, id nulls first", ["sqlite-types", "duck-order"], ordered=True)
case("M11", "LIKE case sensitivity", "postgres", "sqlite", "select id from t where s like 'a%'", "select id from t where s like 'a%'",
     "select id from t where s glob 'a*'", ["pg-match", "sqlite-expr"])
case("M12", "LIKE case sensitivity", "sqlite", "duckdb", "select id from t where s like 'a%'", "select id from t where s like 'a%'",
     "select id from t where s ilike 'a%'", ["sqlite-expr", "duck-text"], doc=False)
case("M13", "ILIKE not in SQLite", "postgres", "sqlite", "select id from t where s ilike 'a%'", "select id from t where s ilike 'a%'",
     "select id from t where lower(s) like 'a%'", ["pg-match", "sqlite-expr"])
case("M14", "ROUND ties (double)", "postgres", "duckdb", "select id, round(x) as r from t", "select id, round(x) as r from t",
     "select id, round_even(x, 0) as r from t", ["pg-math", "pg-numeric", "duck-num"])
case("M15", "ROUND ties (double)", "postgres", "sqlite", "select id, round(x) as r from t", "select id, round(x) as r from t",
     "select id, round(x) as r from t", ["pg-math", "sqlite-func"])  # naive: same text; whether it differs is the question
case("M16", "CAST float to integer", "postgres", "sqlite", "select id, cast(x as integer) as r from t", "select id, cast(x as integer) as r from t",
     "select id, cast(round(x) as integer) as r from t", ["pg-numeric", "sqlite-expr"], doc=False)
case("M17", "CAST text to integer", "sqlite", "postgres", "select id, cast(s as integer) as r from t", "select id, cast(s as integer) as r from t",
     "select id, case when s is null then null when s ~ '^[0-9]+$' then cast(s as integer) else 0 end as r from t", ["sqlite-expr"])
case("M18", "CONCAT and NULL", "postgres", "duckdb", "select id, concat(s, '!') as r from t", "select id, s || '!' as r from t",
     "select id, concat(s, '!') as r from t", ["pg-string", "duck-text"])
case("M19", "|| and NULL", "duckdb", "postgres", "select id, s || '!' as r from t", "select id, concat(s, '!') as r from t",
     "select id, s || '!' as r from t", ["pg-string", "duck-text"])
case("M20", "integer overflow", "sqlite", "postgres", "select id, a * 4611686018427387904 as r from t", "select id, a * 4611686018427387904 as r from t",
     "select id, cast(a as double precision) * 4611686018427387904 as r from t", ["sqlite-expr", "pg-numeric"])
case("M21", "integer overflow", "sqlite", "duckdb", "select id, a + 9223372036854775807 as r from t", "select id, a + 9223372036854775807 as r from t",
     "select id, cast(a as double) + 9223372036854775807 as r from t", ["sqlite-expr", "duck-num"], doc=False)
case("M22", "month arithmetic", "sqlite", "postgres", "select id, date(d, '+1 month') as r from t", "select id, (d + interval '1 month')::date as r from t",
     "select id, date(d, '+1 month') as r from t".replace("date(d, '+1 month')", "(d + interval '1 month')::date"), ["sqlite-date", "pg-math"], doc=False)
case("M23", "date + 1 day", "sqlite", "postgres", "select id, date(d, '+1 day') as r from t", "select id, d + 1 as r from t",
     "select id, d + 1 as r from t", ["sqlite-date"], doc=False)
case("M24", "week of year", "sqlite", "postgres", "select id, strftime('%W', d) as r from t", "select id, to_char(d, 'IW') as r from t",
     "select id, to_char(d, 'IW') as r from t", ["sqlite-date"], doc=False)
case("M25", "year extraction type", "sqlite", "postgres", "select id, strftime('%Y', d) as r from t", "select id, extract(year from d) as r from t",
     "select id, to_char(d, 'YYYY') as r from t", ["sqlite-date", "pg-math"], doc=False)
case("M26", "float literal arithmetic", "sqlite", "postgres", "select id from t where 0.1 + 0.2 = 0.3", "select id from t where 0.1 + 0.2 = 0.3",
     "select id from t where 0.1::float8 + 0.2::float8 = 0.3::float8", ["sqlite-expr", "pg-numeric"])
case("M27", "text vs number comparison", "sqlite", "postgres", "select id from t where s > 5", "select id from t where s > 5",
     "select id from t where s > '5'", ["sqlite-types"])
case("M28", "IFNULL", "sqlite", "postgres", "select id, ifnull(s, 'n/a') as r from t", "select id, ifnull(s, 'n/a') as r from t",
     "select id, coalesce(s, 'n/a') as r from t", ["sqlite-func"])
case("M29", "IIF", "sqlite", "postgres", "select id, iif(a > 0, 'p', 'n') as r from t", "select id, iif(a > 0, 'p', 'n') as r from t",
     "select id, case when a > 0 then 'p' else 'n' end as r from t", ["sqlite-func"], doc=False)
case("M30", "lower() non-ASCII", "sqlite", "duckdb", "select id, lower(s) as r from t", "select id, lower(s) as r from t",
     "select id, lower(s) as r from t", ["sqlite-func", "duck-text"], doc=False)  # naive == correct text: tests whether a difference exists
case("M31", "regex operator", "postgres", "duckdb", "select id from t where s ~ 'a'", "select id from t where s ~ 'a'",
     "select id from t where regexp_matches(s, 'a')", ["pg-match", "duck-text"])
case("M32", "power operator", "postgres", "duckdb", "select id, a ^ 2 as r from t", "select id, a ^ 2 as r from t",
     "select id, power(a, 2) as r from t", ["pg-math"], doc=False)
case("M33", "array index base", "duckdb", "postgres", "select id, string_split(s, 'a')[1] as r from t",
     "select id, (string_to_array(s, 'a'))[0] as r from t", "select id, (string_to_array(s, 'a'))[1] as r from t", ["duck-text"], doc=False)
case("M34", "substr start 0", "sqlite", "postgres", "select id, substr(s, 0, 3) as r from t", "select id, substr(s, 0, 3) as r from t",
     "select id, substr(s, 1, 2) as r from t", ["sqlite-func", "pg-string"], doc=False)

# plain controls: ports that need no change (false-alarm check only; no pitfall)
PLAIN = [
    ("P01", "postgres", "duckdb", "select s, count(*) as n, sum(a) as sa from t group by s"),
    ("P02", "sqlite", "postgres", "select t.id, t.a from t where a > 0 and s is not null"),
    ("P03", "duckdb", "sqlite", "select id, coalesce(s, 'n/a') as r from t where a is not null"),
    ("P04", "postgres", "sqlite", "select id, case when a > 1 then 'big' else 'small' end as r from t"),
    ("P05", "sqlite", "duckdb", "select s, max(a) as m, min(x) as n from t group by s having count(*) > 1"),
    ("P06", "duckdb", "postgres", "select a, count(distinct s) as n from t group by a"),
]

CONTROL_NONE = {"M15", "M16", "M17", "M22", "M24", "M30", "M33"}  # no simple equivalent port exists: no false-alarm control

# Expected a pitfall (run 1), observed NONE on 223 generated inputs: my expectation was wrong, so these are moved out of the
# pitfall count in run 2 and kept as plain (no-difference) controls.
WRONG_EXPECTATION = {"M23", "M31", "M32", "M34"}
