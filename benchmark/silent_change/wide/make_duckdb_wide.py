"""Generate the widened DuckDB battery: ~300 SQL expressions in 7 functions (about 43 each).
Full-SELECT expressions are skipped by this shape (they change the row count); see README note.

Each expression is evaluated on its own inside the function: a SQL error is recorded as
"ERROR <ExceptionType>" for that expression, so one bad expression does not hide the rest. A value
difference names the expression by its id. Written before any run; untuned.
Expressions written by us (same-author caveat), grouped by category.
"""
import json
from pathlib import Path

HERE = Path(__file__).parent / "cases_duckdb"
CATS = {
    "strings": [
        "upper(s)", "lower(s)", "trim(s)", "ltrim(s)", "rtrim(s)", "length(s)", "substring(s, 2, 3)",
        "replace(s, 'a', 'b')", "regexp_replace(s, '[0-9]+', 'N')", "regexp_extract(s, '([a-z]+)', 1)",
        "split_part(s, ',', 2)", "string_split(s, ',')", "concat_ws('-', s, k)", "s || k", "left(s, 2)",
        "right(s, 2)", "lpad(s, 6, '*')", "rpad(s, 6, '*')", "contains(s, 'a')", "starts_with(s, 'a')",
        "instr(s, 'b')", "reverse(s)", "repeat(s, 2)", "strip_accents(s)", "initcap(s)",
        "count_substring(s, 'a')", "position('a' IN s)", "ascii(s)", "chr(65)", "md5(s)",
        "s LIKE 'a%'", "s ILIKE 'A%'", "lower(trim(s)) = 'abc'", "coalesce(s, 'missing')", "nullif(s, '')",
        "string_agg(s, ',')", "unicode(s)", "octet_length(s)", "trim(s, 'ab')", "translate(s, 'ab', 'xy')",
        "regexp_matches(s, '^a')", "list_aggregate(string_split(s, ','), 'string_agg')",
        "format('{}-{}', s, k)", "printf('%05d', y)", "to_hex(y)", "hash(s) IS NOT NULL", "k || '' IS NULL",
    ],
    "dates": [
        "date_trunc('month', d)", "date_trunc('day', ts)", "date_part('year', d)", "extract(dow FROM d)",
        "d + INTERVAL 1 MONTH", "ts - INTERVAL 1 HOUR", "age(ts, d)", "date_diff('day', d, d + 40)",
        "strftime(d, '%Y-%m')", "strptime('2024-02-29', '%Y-%m-%d')::DATE", "last_day(d)", "make_date(2024, 2, 30)",
        "ts AT TIME ZONE 'UTC'", "ts::DATE", "d::TIMESTAMP", "epoch(ts)", "to_timestamp(y)", "dayname(d)",
        "monthname(d)", "isodow(d)", "week(d)", "date_sub('day', d, 3)", "time_bucket(INTERVAL 1 DAY, ts)",
        "generate_series(1, 3)", "d - DATE '2000-01-01'", "CAST('2024-01-01' AS DATE) = d", "year(ts)",
        "quarter(d)", "julian(d)", "ts + INTERVAL 1 SECOND", "date_diff('month', d, DATE '2030-01-01')",
        "epoch_ms(ts)", "datepart('week', d)", "make_timestamp(2024, 1, 1, 0, 0, 0)",
        "timezone('Europe/Berlin', ts)", "strftime(ts, '%H:%M:%S.%g')", "to_days(y)", "current_date IS NOT NULL",
        "d < ts", "CAST(ts AS TIME)", "CAST(d AS VARCHAR)", "interval '1 day' * y", "EXTRACT(epoch FROM ts)",
        "day(d) + month(d)", "date_trunc('week', d)", "ts::VARCHAR", "d BETWEEN DATE '2020-01-01' AND DATE '2030-01-01'",
        "ceil(epoch(ts) / 3600)", "make_date(y, 1, 1)", "strptime(s, '%Y')",
    ],
    "numbers": [
        "round(x)", "round(x, 2)", "round(x, -1)", "floor(x)", "ceil(x)", "trunc(x)", "x // 2", "x % 3",
        "y / 2", "y // 2", "CAST(x AS INTEGER)", "CAST(x AS DECIMAL(10,2))", "x::DECIMAL(18,6) * 3",
        "abs(x)", "sign(x)", "sqrt(abs(x))", "power(y, 2)", "exp(0)", "ln(abs(x) + 1)", "log10(abs(x) + 1)",
        "greatest(x, y)", "least(x, y)", "x * y", "y + 0.1", "1e308 * y", "-x", "CAST(-x AS INTEGER)",
        "bit_count(y)", "y & 3", "y | 4", "y << 2", "x IS NaN", "isinf(x)", "round(x / 3, 3)", "cbrt(y)",
        "sin(x)", "pi() * x", "cot(x)", "mod(y, 0)", "y / 0", "x / 0", "x::FLOAT", "x::DOUBLE / 7",
        "round(2.5)", "round(-2.5)", "round(0.125, 2)", "round(1.005, 2)", "CAST(2.5 AS INTEGER)",
        "CAST(-2.5 AS INTEGER)", "sum(y) OVER ()", "avg(x)", "stddev_pop(x)", "var_samp(x)", "median(y)",
        "quantile_cont(x, 0.5)", "mode(s)", "product(y)", "corr(x, y)", "covar_pop(x, y)", "kurtosis(x)",
    ],
    "windows": [
        "row_number() OVER (ORDER BY x)", "rank() OVER (ORDER BY y)", "dense_rank() OVER (ORDER BY y)",
        "lag(x) OVER (ORDER BY y)", "lead(x, 2) OVER (ORDER BY y)", "first_value(s) OVER (ORDER BY y)",
        "last_value(s) OVER (ORDER BY y ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING)",
        "sum(x) OVER (PARTITION BY k ORDER BY y)", "avg(y) OVER (ORDER BY y ROWS 2 PRECEDING)",
        "ntile(2) OVER (ORDER BY y)", "percent_rank() OVER (ORDER BY x)", "cume_dist() OVER (ORDER BY y)",
        "nth_value(x, 2) OVER (ORDER BY y)", "count(*) OVER (PARTITION BY k)", "min(x) OVER (ORDER BY y RANGE 1 PRECEDING)",
        "max(s) OVER (PARTITION BY k)", "sum(x) OVER (ORDER BY y RANGE BETWEEN 1 PRECEDING AND CURRENT ROW)",
        "lag(s, 1, 'none') OVER (ORDER BY y)", "row_number() OVER (PARTITION BY k ORDER BY x DESC NULLS FIRST)",
        "first(x) OVER (ORDER BY y)", "arg_max(s, y) OVER (PARTITION BY k)", "fill(x) OVER (ORDER BY y)",
        "sum(y) FILTER (WHERE y > 0) OVER ()", "rank() OVER (PARTITION BY k ORDER BY s NULLS LAST)",
        "count(x) OVER (ORDER BY y ROWS BETWEEN 1 PRECEDING AND 1 FOLLOWING)", "mean(x) OVER (ORDER BY y)",
        "median(x) OVER (PARTITION BY k)", "string_agg(s, ',') OVER (PARTITION BY k)", "nth_value(s, 1) OVER ()",
        "row_number() OVER ()", "rank() OVER ()", "sum(x) OVER (ROWS UNBOUNDED PRECEDING)", "cume_dist() OVER ()",
        "last(s) OVER (ORDER BY y ROWS BETWEEN 1 PRECEDING AND CURRENT ROW)", "lag(d) OVER (ORDER BY y)",
        "first_value(x) OVER (PARTITION BY k ORDER BY s)", "avg(x) OVER (PARTITION BY s)",
        "dense_rank() OVER (PARTITION BY k ORDER BY x NULLS LAST)", "sum(y) OVER (ORDER BY x, y)",
        "lead(s) OVER (PARTITION BY k ORDER BY y)", "row_number() OVER (ORDER BY k, s, y)", "min(d) OVER ()",
        "any_value(s) OVER (PARTITION BY k)", "bool_or(y > 1) OVER (PARTITION BY k)",
    ],
    "nulls_casts": [
        "x IS NULL", "s IS DISTINCT FROM k", "x = NULL", "x <> y", "coalesce(x, y, 0)", "ifnull(s, 'z')",
        "NULLIF(y, 0)", "y IN (1, NULL)", "NOT (y IN (1, 2))", "count(s)", "count(*)", "count_if(x > 0)",
        "bool_and(x > 0)", "bool_or(x IS NULL)", "min(s)", "max(y)", "sum(x)", "CAST(s AS INTEGER)",
        "TRY_CAST(s AS INTEGER)", "CAST(y AS VARCHAR)", "CAST(x AS VARCHAR)", "CAST(d AS VARCHAR)",
        "CAST(NULL AS INTEGER) + 1", "list_value(x, NULL)", "struct_pack(a := x, b := s)", "[x, y]",
        "map(['a'], [y])", "json_extract_string('{\"a\": 1}', '$.a')", "to_json(s)", "CAST(x AS BOOLEAN)",
        "CAST(y AS BOOLEAN)", "CAST('1e3' AS INTEGER)", "CAST(' 12 ' AS INTEGER)", "CAST('TRUE' AS BOOLEAN)",
        "s::BLOB", "CAST(1 AS UTINYINT) - 2", "CAST(255 AS UTINYINT) + 1", "2147483647 + y", "9223372036854775807 + y",
        "CAST(1e20 AS BIGINT)", "CAST('nan' AS DOUBLE)", "CAST('inf' AS DOUBLE)", "x = 'NaN'::DOUBLE",
        "list_sort([y, NULL])", "array_agg(y ORDER BY y NULLS FIRST)", "len(list_value(NULL, y))",
        "unnest([1, NULL, 2])", "x IS NOT DISTINCT FROM y", "CAST(k AS INTEGER)", "COALESCE(d, DATE '1970-01-01')",
        "CASE WHEN y IS NULL THEN 'n' ELSE 'v' END", "y BETWEEN NULL AND 3", "SUM(DISTINCT y)", "COUNT(DISTINCT s)",
        "CAST(d AS TIMESTAMP_NS)", "EXCLUDE_NULLS", "UNION_NULLS",
    ],
    "joins_groups": [
        "SELECT count(*) FROM df a JOIN df b ON a.k = b.k", "SELECT count(*) FROM df a LEFT JOIN df b USING (k)",
        "SELECT count(*) FROM df a FULL JOIN df b ON a.s = b.s", "SELECT count(*) FROM df a ASOF JOIN df b ON a.y >= b.y",
        "SELECT count(*) FROM df a CROSS JOIN df b", "SELECT count(*) FROM df WHERE k NOT IN (SELECT k FROM df WHERE y > 1)",
        "SELECT count(DISTINCT k) FROM df", "SELECT k, count(*) FROM df GROUP BY ALL", "SELECT k, sum(x) FROM df GROUP BY k HAVING sum(x) > 0",
        "SELECT k, arg_min(s, x) FROM df GROUP BY k", "SELECT DISTINCT ON (k) k, x FROM df ORDER BY k, y",
        "SELECT k FROM df UNION SELECT s FROM df", "SELECT k FROM df INTERSECT ALL SELECT s FROM df",
        "SELECT k FROM df EXCEPT SELECT s FROM df", "SELECT count(*) FROM df a SEMI JOIN df b ON a.k = b.k",
        "SELECT count(*) FROM df a ANTI JOIN df b ON a.k = b.k", "SELECT k, count(*) FROM df GROUP BY ROLLUP (k)",
        "SELECT k, s, count(*) FROM df GROUP BY CUBE (k, s)", "SELECT k, count(*) FROM df GROUP BY GROUPING SETS ((k), ())",
        "SELECT k, sum(y) FROM df PIVOT (sum(y) FOR s IN ('a', 'b')) ", "SELECT * FROM df ORDER BY x LIMIT 3",
        "SELECT * FROM df ORDER BY s NULLS FIRST", "SELECT * FROM df QUALIFY row_number() OVER (PARTITION BY k ORDER BY y) = 1",
        "SELECT k, median(x) FROM df GROUP BY k", "SELECT k, string_agg(s ORDER BY y) FROM df GROUP BY k",
        "SELECT k, list(y ORDER BY x) FROM df GROUP BY k", "SELECT k, count(*) FILTER (WHERE x > 0) FROM df GROUP BY k",
        "SELECT a.k FROM df a JOIN df b ON a.y = b.y AND a.s IS NOT DISTINCT FROM b.s", "SELECT k FROM df GROUP BY k ORDER BY count(*) DESC",
        "SELECT count(*) FROM df a POSITIONAL JOIN df b", "SELECT k, max(y) FROM df GROUP BY 1",
        "SELECT * FROM df SAMPLE 0 ROWS", "SELECT * FROM df USING SAMPLE 3 ROWS (reservoir, 1)",
        "SELECT k FROM df WINDOW w AS (PARTITION BY k) ", "SELECT k FROM df ORDER BY ALL",
        "SELECT k, sum(x) OVER (PARTITION BY k) FROM df", "SELECT k FROM (VALUES (NULL), ('a')) t(k) ORDER BY k",
        "SELECT t.k FROM df t, LATERAL (SELECT max(y) AS m) l WHERE t.y = l.m", "WITH r AS (SELECT k FROM df) SELECT k FROM r",
        "SELECT k, unnest(list(y)) FROM df GROUP BY k", "SELECT k FROM df GROUP BY k ORDER BY k DESC NULLS LAST",
        "SELECT count(*) FROM df a JOIN df b ON a.k IS NOT DISTINCT FROM b.k", "SELECT max(s) FROM df WHERE s LIKE '%'",
    ],
}

TEMPLATE = """\"\"\"Battery function __NAME__ (duckdb, widened, __N__ scalar expressions). Generated by make_duckdb_wide.py; untuned.\"\"\"
import json
import duckdb
import pandas as pd

SCHEMA = {"k": "str", "x": "float", "y": "int", "s": "str", "d": "date", "ts": "timestamp"}
EXPRS = __EXPRS__


def cell(v):
    # one spelling for missing (NULL), exact repr for floats (keeps the sign of zero), str otherwise
    if v is None or (not isinstance(v, str) and pd.isna(v)):
        return "NULL"
    return repr(v) if isinstance(v, float) else str(v)


def f(df):
    con = duckdb.connect()
    frame = df.reset_index(drop=True).assign(__id=range(len(df)))  # keep input order: window results come back unordered otherwise
    con.register("df", frame)
    cols = {}
    for i, e in enumerate(EXPRS):
        if e.upper().startswith(("SELECT", "WITH")):
            continue  # whole-statement expressions change the row count; not covered by this shape
        try:
            vals = [cell(v) for v in con.sql("select (" + e + ") as v, __id from df order by __id").df()["v"].tolist()]
        except Exception as exc:
            vals = ["ERROR " + type(exc).__name__] * len(df)
        cols["c%03d" % i] = vals
    return pd.DataFrame(cols, index=range(len(df)))
"""


def main():
    HERE.mkdir(parents=True, exist_ok=True)
    for f in HERE.glob("*.py"):
        f.unlink()
    exprs = [e for cat in CATS for e in CATS[cat]]
    fn = 0
    for start in range(0, len(exprs), 43):
        chunk = exprs[start:start + 43]
        fn += 1
        name = "db_wide_%02d" % fn
        text = TEMPLATE.replace("__NAME__", name).replace("__N__", str(len(chunk))).replace("__EXPRS__", json.dumps(chunk, indent=1))
        (HERE / (name + ".py")).write_text(text, encoding="utf-8")
    print("expressions:", len(exprs), "functions:", fn)


if __name__ == "__main__":
    main()
