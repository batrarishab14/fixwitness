"""Dialect-transfer probe battery. Each probe: (id, dialect, category, sql, expected).

`expected` is the result the vendor documentation gives, as read by the author from memory of the
documented behaviour; the vendor pages were NOT fetched here and no Snowflake or BigQuery account was
available. "ERR" means the warehouse raises an error. Values are python values compared by run.py.
Rows are tuples; a probe selects one row (or an ordered column for the ordering probes).
"""
import datetime as dt
D = dt.date

P = []
def p(id, dialect, cat, sql, expected, note=""):
    P.append(dict(id=id, dialect=dialect, category=cat, sql=sql, expected=expected, note=note))

# ---------------- NULL ordering
vals = "(values (1),(null),(3)) t(x)"
p("sf_nulls_asc", "snowflake", "null ordering", f"select x from {vals} order by x", [1,3,None], "NULL is highest: ASC puts NULL last")
p("sf_nulls_desc", "snowflake", "null ordering", f"select x from {vals} order by x desc", [None,3,1], "DESC puts NULL first")
p("bq_nulls_asc", "bigquery", "null ordering", "select x from unnest([1,null,3]) x order by x", [None,1,3], "NULL is lowest: ASC puts NULL first")
p("bq_nulls_desc", "bigquery", "null ordering", "select x from unnest([1,null,3]) x order by x desc", [3,1,None], "DESC puts NULL last")
# ---------------- integer division / numeric
p("sf_div_int", "snowflake", "integer division", "select 7/2", 3.5, "Snowflake / on integers is exact decimal, not truncating")
p("bq_div_int", "bigquery", "integer division", "select 7/2", 3.5, "BigQuery / always FLOAT64")
p("bq_div_fn", "bigquery", "integer division", "select div(7,2)", 3, "DIV truncates")
p("bq_div_fn_neg", "bigquery", "integer division", "select div(-7,2)", -3, "DIV truncates toward zero")
p("sf_div_zero", "snowflake", "integer division", "select 1/0", "ERR", "error 100051 division by zero")
p("bq_div_zero", "bigquery", "integer division", "select 1/0", "ERR", "division by zero error")
p("sf_div0", "snowflake", "integer division", "select div0(1,0)", 0, "DIV0 returns 0")
p("bq_safe_divide", "bigquery", "integer division", "select safe_divide(1,0)", None, "SAFE_DIVIDE returns NULL")
p("bq_mod_neg", "bigquery", "integer division", "select mod(-7,3)", -1, "sign follows dividend")
p("sf_mod_neg", "snowflake", "integer division", "select mod(-7,3)", -1, "sign follows dividend")
# ---------------- rounding
p("sf_round_half", "snowflake", "rounding", "select round(2.5), round(-2.5), round(0.5)", (3,-3,1), "half away from zero")
p("bq_round_half", "bigquery", "rounding", "select round(2.5), round(-2.5), round(0.5)", (3,-3,1), "half away from zero")
p("sf_cast_half", "snowflake", "rounding", "select cast(2.5 as int), cast(-2.5 as int), cast(3.5 as int)", (3,-3,4), "cast to integer rounds half away from zero")
p("bq_cast_half", "bigquery", "rounding", "select cast(2.5 as int64), cast(-2.5 as int64), cast(3.5 as int64)", (3,-3,4), "cast FLOAT64 to INT64 rounds half away from zero")
p("bq_round_float", "bigquery", "rounding", "select round(1.005, 2)", 1.0, "1.005 is FLOAT64 so binary 1.00499999...; rounds to 1.0")
p("sf_round_decimal", "snowflake", "rounding", "select round(1.005, 2)", 1.01, "1.005 is NUMBER(4,3), exact; rounds to 1.01")
p("bq_trunc_neg", "bigquery", "rounding", "select trunc(-2.7)", -2.0, "toward zero")
p("sf_floor_neg", "snowflake", "rounding", "select floor(-2.5), ceil(-2.5)", (-3,-2), "")
# ---------------- strings
p("sf_concat_null", "snowflake", "string functions", "select concat('a', null)", None, "CONCAT with NULL returns NULL")
p("bq_concat_null", "bigquery", "string functions", "select concat('a', null)", None, "CONCAT with NULL returns NULL")
p("sf_pipe_null", "snowflake", "string functions", "select 'a' || null", None, "")
p("sf_concat_ws_null", "snowflake", "string functions", "select concat_ws(',', 'a', null, 'b')", None, "CONCAT_WS returns NULL if any argument is NULL (Snowflake docs)")
p("sf_substr_zero", "snowflake", "string functions", "select substr('abcd', 0, 2)", "ab", "start 0 is treated as 1")
p("bq_substr_zero", "bigquery", "string functions", "select substr('abcd', 0, 2)", "ab", "position 0 is treated as 1")
p("sf_substr_neg", "snowflake", "string functions", "select substr('abcd', -2)", "cd", "")
p("bq_substr_neg", "bigquery", "string functions", "select substr('abcd', -2)", "cd", "")
p("sf_split_part_oob", "snowflake", "string functions", "select split_part('a,b', ',', 3)", "", "out of range gives empty string")
p("sf_split_part_neg", "snowflake", "string functions", "select split_part('a,b,c', ',', -1)", "c", "negative counts from the end")
p("sf_initcap", "snowflake", "string functions", "select initcap('hello wORLD-foo')", "Hello World-Foo", "delimiters include hyphen")
p("sf_len_empty", "snowflake", "string functions", "select length(''), length(null)", (0,None), "")
p("sf_lpad_trunc", "snowflake", "string functions", "select lpad('abc', 2, 'x')", "ab", "truncates to length")
p("bq_lpad_trunc", "bigquery", "string functions", "select lpad('abc', 2, 'x')", "ab", "truncates to length")
p("sf_charindex", "snowflake", "string functions", "select charindex('b', 'abc'), charindex('z', 'abc')", (2,0), "1-based, 0 if absent")
p("bq_strpos", "bigquery", "string functions", "select strpos('abc','b'), strpos('abc','z')", (2,0), "")
p("bq_regexp_contains", "bigquery", "string functions", "select regexp_contains('abc','b')", True, "unanchored")
p("sf_regexp_like", "snowflake", "string functions", "select regexp_like('abc','b')", False, "implicitly anchored")
p("bq_reverse", "bigquery", "string functions", "select reverse('abc')", "cba", "")
p("bq_split_empty", "bigquery", "string functions", "select array_length(split('', ','))", 1, "splitting '' gives one empty element")
p("bq_replace_empty_pat", "bigquery", "string functions", "select replace('abc', '', 'x')", "abc", "empty pattern: no change")
p("bq_starts_with", "bigquery", "string functions", "select starts_with('abc','ab')", True, "")
# ---------------- case sensitivity
p("sf_eq_case", "snowflake", "case sensitivity", "select 'a' = 'A'", False, "default collation is case-sensitive")
p("bq_eq_case", "bigquery", "case sensitivity", "select 'a' = 'A'", False, "case-sensitive")
p("sf_ilike", "snowflake", "case sensitivity", "select 'a' ilike 'A'", True, "")
p("sf_lt_case", "snowflake", "case sensitivity", "select 'a' < 'B'", False, "binary order: uppercase before lowercase")
p("bq_lt_case", "bigquery", "case sensitivity", "select 'a' < 'B'", False, "binary order")
p("sf_group_case", "snowflake", "case sensitivity", "select count(*) from (select distinct x from (values ('a'),('A')) t(x))", 2, "")
# ---------------- date/time
p("sf_dayofweek", "snowflake", "date/time", "select dayofweek(date '2026-03-01')", 0, "0 = Sunday at default WEEK_START")
p("bq_dayofweek", "bigquery", "date/time", "select extract(dayofweek from date '2026-03-01')", 1, "1 = Sunday")
p("sf_trunc_week", "snowflake", "date/time", "select date_trunc('week', date '2026-03-04')", D(2026,3,2), "Monday at default WEEK_START")
p("bq_trunc_week", "bigquery", "date/time", "select date_trunc(date '2026-03-04', week)", D(2026,3,1), "week starts Sunday")
p("bq_trunc_isoweek", "bigquery", "date/time", "select date_trunc(date '2026-03-04', isoweek)", D(2026,3,2), "")
p("sf_dateadd_eom", "snowflake", "date/time", "select dateadd(month, 1, date '2026-01-31')", D(2026,2,28), "clamps to end of month")
p("bq_dateadd_eom", "bigquery", "date/time", "select date_add(date '2026-01-31', interval 1 month)", D(2026,2,28), "clamps")
p("sf_datediff_month", "snowflake", "date/time", "select datediff(month, date '2026-01-31', date '2026-02-01')", 1, "counts boundaries")
p("bq_datediff_week", "bigquery", "date/time", "select date_diff(date '2026-03-01', date '2026-02-28', week)", 1, "week boundary (Sunday) crossed")
p("sf_datediff_week", "snowflake", "date/time", "select datediff(week, date '2026-03-01', date '2026-03-02')", 1, "week starts Monday: boundary crossed")
p("bq_datediff_day", "bigquery", "date/time", "select date_diff(date '2026-03-01', date '2026-02-27', day)", 2, "")
p("sf_datediff_day", "snowflake", "date/time", "select datediff(day, date '2026-02-27', date '2026-03-01')", 2, "")
p("sf_last_day", "snowflake", "date/time", "select last_day(date '2026-02-10')", D(2026,2,28), "")
p("bq_last_day", "bigquery", "date/time", "select last_day(date '2026-02-10')", D(2026,2,28), "")
p("bq_parse_date", "bigquery", "date/time", "select parse_date('%Y%m%d', '20260301')", D(2026,3,1), "")
p("sf_to_date", "snowflake", "date/time", "select to_date('03/01/2026', 'MM/DD/YYYY')", D(2026,3,1), "")
p("bq_format_date", "bigquery", "date/time", "select format_date('%Y-%m', date '2026-03-01')", "2026-03", "")
p("sf_to_char_date", "snowflake", "date/time", "select to_char(date '2026-03-01', 'YYYY-MM')", "2026-03", "")
p("bq_extract_week", "bigquery", "date/time", "select extract(week from date '2026-03-01')", 9, "WEEK starts Sunday; 2026-03-01 begins week 9")
p("bq_unix_date", "bigquery", "date/time", "select unix_date(date '1970-01-10')", 9, "")
# ---------------- overflow / integer types
p("sf_big_add", "snowflake", "overflow", "select 9223372036854775807 + 1", 9223372036854775808, "literals are NUMBER(38,0): no overflow")
p("bq_big_add", "bigquery", "overflow", "select 9223372036854775807 + 1", "ERR", "INT64 overflow error")
p("sf_cast_int_big", "snowflake", "overflow", "select cast(3000000000 as int)", 3000000000, "INT is NUMBER(38,0)")
p("bq_cast_int_big", "bigquery", "overflow", "select cast(3000000000 as int64)", 3000000000, "")
p("bq_mul_overflow", "bigquery", "overflow", "select 4611686018427387904 * 2", "ERR", "INT64 overflow error")
p("bq_safe_cast", "bigquery", "overflow", "select safe_cast('x' as int64)", None, "NULL, not an error")
p("sf_try_cast", "snowflake", "overflow", "select try_cast('x' as int)", None, "NULL, not an error")
p("sf_sum_big", "snowflake", "overflow", "select sum(x) from (values (9223372036854775807),(1)) t(x)", 9223372036854775808, "NUMBER(38) sum, no overflow")
p("bq_sum_big", "bigquery", "overflow", "select sum(x) from unnest([9223372036854775807, 1]) x", "ERR", "INT64 SUM overflow error")
p("bq_cast_float_int", "bigquery", "overflow", "select cast(1e19 as int64)", "ERR", "out of range error")
# ---------------- misc semantics
p("bq_array_ordinal", "bigquery", "arrays", "select [10,20,30][ordinal(1)], [10,20,30][offset(1)]", (10,20), "")
p("bq_array_oob_safe", "bigquery", "arrays", "select [10,20,30][safe_offset(5)]", None, "")
p("bq_array_oob", "bigquery", "arrays", "select [10,20,30][offset(5)]", "ERR", "")
p("sf_array_get", "snowflake", "arrays", "select get(array_construct(10,20,30), 0)", 10, "0-based")
p("sf_nvl", "snowflake", "null handling", "select nvl(null, 5), zeroifnull(null), nullifzero(0)", (5,0,None), "")
p("bq_ifnull", "bigquery", "null handling", "select ifnull(null, 5), coalesce(null, null, 7)", (5,7), "")
p("sf_null_eq", "snowflake", "null handling", "select null = null, null is not distinct from null", (None, True), "")
p("sf_count_distinct_null", "snowflake", "null handling", "select count(distinct x), count(x), count(*) from (values (1),(null),(1)) t(x)", (1,2,3), "")
p("sf_avg_int", "snowflake", "numeric", "select avg(x) from (values (1),(2)) t(x)", 1.5, "")
p("bq_avg_int", "bigquery", "numeric", "select avg(x) from unnest([1,2]) x", 1.5, "")
p("bq_float_sum", "bigquery", "numeric", "select 0.1 + 0.2 = 0.3", False, "FLOAT64")
p("sf_decimal_sum", "snowflake", "numeric", "select 0.1 + 0.2 = 0.3", True, "NUMBER exact")

_u = "(select [1,2] a union all select array<int64>[])"
p("bq_unnest_empty_drop", "bigquery", "arrays", f"select count(*) from {_u} t, unnest(t.a) x", 2, "cross join UNNEST drops rows with an empty array")
p("bq_unnest_left_empty", "bigquery", "arrays", f"select count(*) from {_u} t left join unnest(t.a) x", 3, "LEFT JOIN UNNEST keeps the row with one NULL")
p("bq_unnest_null_array", "bigquery", "arrays", "select count(*) from (select [1,2] a union all select cast(null as array<int64>)) t, unnest(t.a) x", 2, "a NULL array is treated as empty")
p("bq_unnest_null_elem", "bigquery", "arrays", "select count(*), count(x) from unnest([1,null,3]) x", (3,2), "a NULL element is a row")
p("bq_generate_array", "bigquery", "arrays", "select x from unnest(generate_array(1,3)) x order by x", [1,2,3], "inclusive")
p("bq_unnest_offset", "bigquery", "arrays", "select o from unnest(['a','b']) x with offset o order by o", [0,1], "WITH OFFSET starts at 0 (plain sqlglot translation starts at 1; verify rewrites the offset to (n - 1) when safe, see tests/test_bq_array_translate.py)")
