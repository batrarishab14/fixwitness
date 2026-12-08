"""Doc-sourced dialect cases. Written BEFORE the first run; not edited after seeing results (see RESULTS.md).

Every case is (id, dialect, sql, expected, source URL). `expected` is the result a vendor-documentation page
prints for that example, as returned by the page-fetch tool on 2026-12-08 (a model summarises the page, so a few
values may be paraphrased: the pages flagged 'condensed' in README.md). "ERR" = the page says the call is an error.
Author: Claude (Sonnet 5.5), same author as the tool. No Snowflake or BigQuery account was used.

Excluded before running, because the fetched text looked garbled or the example needs a table, not a literal:
Snowflake SPLIT_PART('%a%b%c%','|',1) and SPLIT_PART('data1|%data2%-data3---data4','|-',n) (summary contradicts
the function's definition), the INITCAP default-delimiter table (14 rows, not quoted), the SUBSTR customer-table
examples, DATEDIFF with CURRENT_TIMESTAMP, and every BigQuery string function whose page text was cut off
(SUBSTR, SPLIT, STRPOS, TRIM, RIGHT).
"""
import datetime as dt
D = dt.date
SF = "https://docs.snowflake.com/en/sql-reference/functions/"
BQM = "https://docs.cloud.google.com/bigquery/docs/reference/standard-sql/mathematical_functions"
BQS = "https://docs.cloud.google.com/bigquery/docs/reference/standard-sql/string_functions"
BQD = "https://docs.cloud.google.com/bigquery/docs/reference/standard-sql/date_functions"
inf, nan = float("inf"), float("nan")
C = []
def c(id, dialect, sql, expected, url, cat):
    C.append(dict(id=id, dialect=dialect, sql=sql, expected=expected, url=url, category=cat))

# ---- Snowflake
for i, (sql, e) in enumerate([("select div0(1, 2)", 0.5), ("select div0(1, 0)", 0), ("select 1/0", "ERR"), ("select 1/2", 0.5)]):
    c(f"S_div{i}", "snowflake", sql, e, SF + "div0", "division")
for i, (sql, e) in enumerate([
    ("select round(135.135)", 135), ("select round(-975.975)", -976), ("select round(-975.975, -1)", -980),
    ("select round(-975.975, 2)", -975.98), ("select round(135.135, -2)", 100), ("select round(135.135, 1)", 135.1),
    ("select round(135.135, 3)", 135.135), ("select round(135.135, null)", None),
    ("select round(2.5, 0, 'HALF_TO_EVEN')", 2), ("select round(-2.5, 0, 'HALF_TO_EVEN')", -2),
    ("select round(2.5, 0)", 3), ("select round(-2.5, 0)", -3),
    ("select round(cast(1.005 as float), 2)", 1.0), ("select round(cast(-1.005 as float), 2)", -1.0),
    ("select round(cast(1.005 as decimal(10,3)), 2)", 1.01), ("select round(cast(-1.005 as decimal(10,3)), 2)", -1.01)]):
    c(f"S_round{i}", "snowflake", sql, e, SF + "round", "rounding")
for i, (sql, e) in enumerate([
    ("select trunc(-975.975, -1)", -970), ("select trunc(-975.975, 0)", -975), ("select trunc(-975.975, 2)", -975.97),
    ("select trunc(135.135, -2)", 100), ("select trunc(135.135, 1)", 135.1), ("select trunc(135.135, null)", None),
    ("select truncate(-975.975)", -975)]):
    c(f"S_trunc{i}", "snowflake", sql, e, SF + "trunc", "rounding")
for i, (sql, e) in enumerate([("select mod(3, 2)", 1), ("select mod(4.5, 1.2)", 0.9), ("select mod(-3, 2)", -1)]):
    c(f"S_mod{i}", "snowflake", sql, e, SF + "mod", "division")
for i, (sql, e) in enumerate([("select nullifzero(0)", None), ("select nullifzero(52)", 52), ("select nullifzero(3.14159)", 3.14159)]):
    c(f"S_nullifzero{i}", "snowflake", sql, e, SF + "nullifzero", "null handling")
for i, (sql, e) in enumerate([
    ("select split_part('11.22.33', '.', 0)", "11"), ("select split_part('11.22.33', '.', 1)", "11"),
    ("select split_part('11.22.33', '.', 3)", "33"), ("select split_part('11.22.33', '.', 4)", ""),
    ("select split_part('11.22.33', '.', -1)", "33"), ("select split_part('11.22.33', '.', -3)", "11"),
    ("select split_part('11.22.33', '.', -4)", ""), ("select split_part('aaa--bbb-BBB--ccc', '--', 2)", "bbb-BBB"),
    ("select split_part('user@snowflake.com', '', 1)", "user@snowflake.com"),
    ("select split_part('user@snowflake.com', '', 2)", ""), ("select split_part('user@snowflake.com', '', -2)", "")]):
    c(f"S_split{i}", "snowflake", sql, e, SF + "split_part", "string")
for i, (sql, e) in enumerate([
    ("select substr('testing 1 2 3', 9, 3)", "1 2"), ("select substr('mystring', -1, 3)", "g"),
    ("select substr('mystring', -3, 3)", "ing"), ("select substr('mystring', -3, 7)", "ing"),
    ("select substr('mystring', -5, 3)", "tri"), ("select substr('mystring', -7, 3)", "yst"),
    ("select substr('mystring', 0, 3)", "mys"), ("select substr('mystring', 0, 7)", "mystrin"),
    ("select substr('mystring', 7, 3)", "ng"), ("select substr('mystring', null, 3)", None),
    ("select substr('mystring', 3, null)", None)]):
    c(f"S_substr{i}", "snowflake", sql, e, SF + "substr", "string")
for i, (sql, e) in enumerate([
    ("select initcap('this is the new Frame+work', '')", "This is the new frame+work"),
    ("select initcap('iqamqinterestedqinqthisqtopic', 'q')", "IqAmqInterestedqInqThisqTopic")]):
    c(f"S_initcap{i}", "snowflake", sql, e, SF + "initcap", "string")
for i, (sql, e) in enumerate([
    ("select dateadd(year, 2, date '2022-05-08')", D(2024, 5, 8)), ("select dateadd(year, -2, date '2022-05-08')", D(2020, 5, 8)),
    ("select dateadd(month, 1, '2023-01-31'::date)", D(2023, 2, 28)), ("select dateadd(month, 1, '2023-02-28'::date)", D(2023, 3, 28)),
    ("select dateadd(hour, 2, '2022-04-05'::date)", dt.datetime(2022, 4, 5, 2, 0))]):
    c(f"S_dateadd{i}", "snowflake", sql, e, SF + "dateadd", "date")
dd = lambda u, a, b: f"select datediff({u}, '{a}'::timestamp, '{b}'::timestamp)"
for i, (sql, e) in enumerate([
    (dd("year", "2015-12-30", "2015-12-31"), 0), (dd("month", "2015-12-30", "2015-12-31"), 0), (dd("day", "2015-12-30", "2015-12-31"), 1),
    (dd("year", "2015-12-31", "2016-01-01"), 1), (dd("month", "2015-12-31", "2016-01-01"), 1),
    (dd("year", "2016-01-01", "2017-12-31"), 1), (dd("month", "2016-01-01", "2017-12-31"), 23), (dd("day", "2016-01-01", "2017-12-31"), 730),
    (dd("month", "2016-08-23", "2016-09-07"), 1), (dd("day", "2016-08-23", "2016-09-07"), 15),
    (dd("hour", "2000-01-01 01:59:59", "2000-01-01 02:00:00"), 1), (dd("minute", "2000-01-01 01:59:59", "2000-01-01 02:00:00"), 1),
    (dd("second", "2000-01-01 01:59:59", "2000-01-01 02:00:00"), 1),
    (dd("hour", "2000-01-01 01:00:00", "2000-01-01 01:59:00"), 0), (dd("minute", "2000-01-01 01:00:00", "2000-01-01 01:59:00"), 59),
    (dd("second", "2000-01-01 01:00:00", "2000-01-01 01:59:00"), 3540),
    (dd("hour", "2000-01-01 01:00:59", "2000-01-01 02:00:00"), 1), (dd("minute", "2000-01-01 01:00:59", "2000-01-01 02:00:00"), 60),
    (dd("second", "2000-01-01 01:00:59", "2000-01-01 02:00:00"), 3541),
    (dd("month", "2024-11-28", "2024-12-05"), 1), (dd("month", "2021-01-01", "2021-02-28"), 1)]):
    c(f"S_datediff{i}", "snowflake", sql, e, SF + "datediff", "date")
for i, (sql, e) in enumerate([("select last_day('2025-05-08'::date)", D(2025, 5, 31)), ("select last_day('2024-05-08'::date, 'year')", D(2024, 12, 31))]):
    c(f"S_lastday{i}", "snowflake", sql, e, SF + "last_day", "date")

# ---- BigQuery (examples as printed in the GoogleSQL function reference that the BigQuery pages are built from)
for i, (sql, e) in enumerate([
    ("select round(2.0)", 2.0), ("select round(2.3)", 2.0), ("select round(2.8)", 3.0), ("select round(2.5)", 3.0),
    ("select round(-2.3)", -2.0), ("select round(-2.8)", -3.0), ("select round(-2.5)", -3.0),
    ("select round(cast('inf' as float64))", inf), ("select round(cast('nan' as float64))", nan),
    ("select round(123.7, -1)", 120.0), ("select round(1.235, 2)", 1.24),
    ("select round(numeric '2.25', 1, 'ROUND_HALF_EVEN')", 2.2), ("select round(numeric '2.35', 1, 'ROUND_HALF_EVEN')", 2.4),
    ("select round(numeric '2.251', 1, 'ROUND_HALF_EVEN')", 2.3), ("select round(numeric '-2.5', 0, 'ROUND_HALF_EVEN')", -2),
    ("select round(numeric '2.5', 0, 'ROUND_HALF_AWAY_FROM_ZERO')", 3), ("select round(numeric '-2.5', 0, 'ROUND_HALF_AWAY_FROM_ZERO')", -3),
    ("select ceil(2.3)", 3.0), ("select ceil(-2.5)", -2.0), ("select ceil(-2.8)", -2.0),
    ("select floor(2.8)", 2.0), ("select floor(-2.3)", -3.0), ("select floor(-2.5)", -3.0)]):
    c(f"B_round{i}", "bigquery", sql, e, BQM, "rounding")
for i, (sql, e) in enumerate([
    ("select mod(25, 12)", 1), ("select mod(25, 0)", "ERR"), ("select div(20, 4)", 5), ("select div(12, -7)", -1),
    ("select div(20, 3)", 6), ("select div(0, 20)", 0), ("select div(20, 0)", "ERR"),
    ("select safe_divide(20, 4)", 5), ("select safe_divide(0, 20)", 0), ("select safe_divide(20, 0)", None),
    ("select safe_add(5, 4)", 9), ("select safe_multiply(20, 4)", 80), ("select safe_subtract(5, 4)", 1),
    ("select ieee_divide(20.0, 4.0)", 5.0), ("select ieee_divide(20.0, 6.0)", 3.3333333333333335),
    ("select ieee_divide(25.0, 0.0)", inf), ("select ieee_divide(-25.0, 0.0)", -inf), ("select ieee_divide(0.0, 0.0)", nan),
    ("select abs(-25)", 25)]):
    c(f"B_math{i}", "bigquery", sql, e, BQM, "division")
for i, (sql, e) in enumerate([
    ("select instr('banana', 'an', 1, 1)", 2), ("select instr('banana', 'an', 1, 2)", 4), ("select instr('banana', 'an', 1, 3)", 0),
    ("select instr('banana', 'an', 3, 1)", 4), ("select instr('banana', 'an', -1, 1)", 4), ("select instr('banana', 'an', -3, 1)", 4),
    ("select instr('banana', 'ann', 1, 1)", 0), ("select instr('helloooo', 'oo', 1, 1)", 5), ("select instr('helloooo', 'oo', 1, 2)", 6),
    ("select concat('T.P.', ' ', 'Bar')", "T.P. Bar"), ("select concat('Summer', ' ', 1923)", "Summer 1923"),
    ("select length('абвгд')", 5), ("select length(cast('абвгд' as bytes))", 10), ("select char_length('абвгд')", 5),
    ("select initcap('Hello World-everyone!')", "Hello World-Everyone!"),
    ("select initcap('Apples1oranges2pears', '12')", "Apples1Oranges2Pears"),
    ("select left('banana', 3)", "ban"), ("select repeat('abc', 3)", "abcabcabc"), ("select repeat('abc', null)", None),
    ("select repeat(null, 3)", None), ("select reverse('abc')", "cba"),
    ("select lpad('b', 5, 'a')", "aaaab"), ("select lpad('abc', 10, 'ghd')", "ghdghdgabc"), ("select lpad('abc', 2, 'd')", "ab"),
    ("select ltrim('***apple***', '*')", "apple***"), ("select ltrim('xxxapplexxx', 'xyz')", "applexxx")]):
    c(f"B_str{i}", "bigquery", sql, e, BQS, "string")
for i, (sql, e) in enumerate([
    ("select date_add(date '2008-12-25', interval 5 day)", D(2008, 12, 30)), ("select date_sub(date '2008-12-25', interval 5 day)", D(2008, 12, 20)),
    ("select date_diff(date '2010-07-07', date '2008-12-25', day)", 559),
    ("select date_diff(date '2023-11-30', date '2020-01-01', year)", 3), ("select date_diff(date '2023-02-01', date '2020-01-01', year)", 3),
    ("select date_diff(date '2020-01-01', date '2023-11-30', year)", -3), ("select date_diff(date '2020-01-01', date '2023-02-01', year)", -3),
    ("select date_diff(date '2017-10-15', date '2017-10-14', day)", 1), ("select date_diff(date '2017-10-15', date '2017-10-14', week)", 1),
    ("select date_diff(date '2017-12-30', date '2014-12-30', year)", 3), ("select date_diff(date '2017-12-30', date '2014-12-30', isoyear)", 2),
    ("select date_diff(date '2017-12-18', date '2017-12-17', week)", 0),
    ("select date_diff(date '2017-12-18', date '2017-12-17', week(monday))", 1), ("select date_diff(date '2017-12-18', date '2017-12-17', isoweek)", 1),
    ("select date_trunc(date '2008-12-25', month)", D(2008, 12, 1)), ("select date_trunc(date '2017-11-05', week(monday))", D(2017, 10, 30)),
    ("select date_trunc(date '2015-06-15', isoyear)", D(2014, 12, 29)),
    ("select last_day(date '2008-11-25', month)", D(2008, 11, 30)), ("select last_day(date '2008-11-25', year)", D(2008, 12, 31)),
    ("select last_day(date '2008-11-10', week(sunday))", D(2008, 11, 15)), ("select last_day(date '2008-11-10', week(monday))", D(2008, 11, 16)),
    ("select extract(day from date '2013-12-25')", 25),
    ("select extract(week(sunday) from date '2017-11-05')", 45), ("select extract(week(monday) from date '2017-11-05')", 44),
    ("select extract(isoyear from date '2016-01-01')", 2015), ("select extract(isoweek from date '2016-01-01')", 53),
    ("select extract(week from date '2016-01-01')", 0), ("select extract(week from date '2016-01-04')", 1),
    ("select format_date('%x', date '2008-12-25')", "12/25/08"), ("select format_date('%b-%d-%Y', date '2008-12-25')", "Dec-25-2008"),
    ("select format_date('%b %Y', date '2008-12-25')", "Dec 2008"),
    ("select parse_date('%x', '12/25/08')", D(2008, 12, 25)), ("select parse_date('%Y%m%d', '20081225')", D(2008, 12, 25))]):
    c(f"B_date{i}", "bigquery", sql, e, BQD, "date")
