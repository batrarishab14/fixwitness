"""Differential check: run a DuckDB expression in DuckDB, transpile with sqlglot to SQLite, run in SQLite, compare."""
import sqlite3, duckdb, sqlglot, sys, json
exprs = [
 "ROUND(2.5)", "ROUND(-2.5)", "ROUND(0.125, 2)", "7 / 2", "-7 / 2", "7 // 2", "-7 // 2", "7 % -3", "-7 % 3",
 "CAST(2.7 AS INTEGER)", "CAST(-2.7 AS INTEGER)", "CAST('12abc' AS INTEGER)",
 "SUBSTRING('hello', 0, 3)", "SUBSTRING('hello', -2)", "SUBSTRING('hello', 2, 100)", "SUBSTR('hello', 0)",
 "LEFT('hello', -1)", "RIGHT('hello', -1)", "LEFT('hello', 0)",
 "STRPOS('hello','l')", "STRPOS('hello','')", "REPLACE('abc','','x')", "LENGTH('héllo')", "UPPER('straße')", "LOWER('İ')",
 "CONCAT('a', NULL, 'b')", "'a' || NULL", "CONCAT_WS('-', 'a', NULL, 'b')",
 "COALESCE(NULL, 1)", "NULLIF(1,1)", "NULLIF('a','A')", "'a' = 'A'", "'a' < 'B'", "'a' LIKE 'A'", "'abc' ILIKE 'ABC'",
 "TRIM('  x  ')", "LTRIM('xxabc','x')", "RTRIM('abcxx','x')", "TRIM(BOTH 'x' FROM 'xxaxx')",
 "LPAD('5', 3, '0')", "RPAD('5', 3, '0')", "LPAD('hello', 3, '0')", "REVERSE('abc')", "REPEAT('ab', 3)", "REPEAT('ab', 0)",
 "ABS(-5)", "SIGN(-3)", "SIGN(0)", "CEIL(1.2)", "CEIL(-1.2)", "FLOOR(-1.2)", "TRUNC(-1.7)", "SQRT(4)", "POWER(2, 3)", "POWER(2, -1)", "LN(1)", "LOG(100)", "LOG10(100)", "EXP(0)", "MOD(-7, 3)", "GREATEST(1, NULL, 3)", "LEAST(1, NULL, 3)", "GREATEST(1,2,3)", "LEAST('a','b')",
 "CASE WHEN NULL THEN 1 ELSE 2 END", "1 IN (1, NULL)", "2 IN (1, NULL)", "2 NOT IN (1, NULL)", "NULL IS NOT DISTINCT FROM NULL", "1 IS DISTINCT FROM NULL",
 "TRUE AND NULL", "FALSE AND NULL", "TRUE OR NULL", "NOT NULL",
 "DATE '2024-01-31' + INTERVAL 1 MONTH", "DATE '2024-02-29' + INTERVAL 1 YEAR", "DATE_ADD(DATE '2024-01-31', INTERVAL 1 DAY)",
 "DATE_DIFF('day', DATE '2024-01-01', DATE '2024-03-01')", "DATE_DIFF('month', DATE '2024-01-31', DATE '2024-02-29')", "DATE_DIFF('year', DATE '2023-12-31', DATE '2024-01-01')",
 "DATE_TRUNC('month', DATE '2024-05-17')", "DATE_TRUNC('week', DATE '2024-05-17')", "DATE_TRUNC('year', DATE '2024-05-17')", "DATE_TRUNC('quarter', DATE '2024-05-17')",
 "EXTRACT(year FROM DATE '2024-05-17')", "EXTRACT(dow FROM DATE '2024-05-19')", "EXTRACT(doy FROM DATE '2024-12-31')", "EXTRACT(week FROM DATE '2024-12-30')", "EXTRACT(quarter FROM DATE '2024-05-17')", "EXTRACT(epoch FROM TIMESTAMP '2024-01-01 00:00:00')",
 "STRFTIME(DATE '2024-05-17', '%Y-%m')", "STRFTIME(TIMESTAMP '2024-05-17 13:05:09', '%H:%M:%S')", "STRFTIME(DATE '2024-05-17', '%j')", "STRFTIME(DATE '2024-05-17', '%A')",
 "STRPTIME('2024-05-17', '%Y-%m-%d')", "CAST('2024-05-17' AS DATE)", "CAST(DATE '2024-05-17' AS VARCHAR)", "CAST(TIMESTAMP '2024-05-17 01:02:03' AS DATE)",
 "LAST_DAY(DATE '2024-02-10')", "MAKE_DATE(2024, 2, 29)", "DAYNAME(DATE '2024-05-17')", "MONTHNAME(DATE '2024-05-17')",
 "CAST(1 AS BOOLEAN)", "CAST(0 AS BOOLEAN)", "CAST(TRUE AS INTEGER)", "CAST(1.5 AS VARCHAR)", "CAST(1e20 AS VARCHAR)", "CAST(100.0 AS VARCHAR)",
 "TRY_CAST('abc' AS INTEGER)", "TRY_CAST('12' AS INTEGER)", "TRY_CAST('1.5' AS INTEGER)", "TRY_CAST('2024-13-01' AS DATE)",
 "REGEXP_MATCHES('abc', 'b')", "REGEXP_REPLACE('aaa', 'a', 'b')", "REGEXP_REPLACE('aaa', 'a', 'b', 'g')", "REGEXP_EXTRACT('abc123', '[0-9]+')",
 "SPLIT_PART('a,b,c', ',', 2)", "SPLIT_PART('a,b,c', ',', 5)", "SPLIT_PART('a,b,c', ',', 0)", "SPLIT_PART('a,b,c', ',', -1)",
 "STARTS_WITH('abc','a')", "ENDS_WITH('abc','c')", "CONTAINS('abc','b')", "INSTR('abc','c')", "ASCII('A')", "CHR(65)", "MD5('a')", "HEX('a')",
 "INITCAP('hello world')", "TRANSLATE('abc','ab','xy')", "ARRAY_LENGTH([1,2,3])", "IFNULL(NULL, 5)", "IF(1 > 0, 'y', 'n')", "IF(NULL, 'y', 'n')", "IIF(1 > 0, 'y', 'n')",
 "1 / 0", "1 % 0", "0.1 + 0.2", "0.1 + 0.2 = 0.3", "10 / 4 * 4", "CAST(10 AS DOUBLE) / 4", "2 ** 3", "2 ^ 3", "5 & 3", "5 | 3", "~5", "1 << 3", "XOR(TRUE, FALSE)",
 "BIT_COUNT(7)", "FACTORIAL(5)", "PI()", "DEGREES(PI())", "ATAN2(1,1)", "COT(1)", "CBRT(27)", "ROUND(1234.5678, -2)", "ROUND(CAST(2.5 AS DOUBLE))", "ROUND(CAST(3.5 AS DOUBLE))", "ROUND(0.5)", "ROUND(1.5)",
 "LENGTH('')", "LENGTH(NULL)", "'' IS NULL", "SUBSTRING('abc', 2, -1)", "SUBSTRING('abc', 4)", "UPPER(NULL)",
 "TYPEOF(1)", "EPOCH(TIMESTAMP '2024-01-01 00:00:00')", "TO_TIMESTAMP(0)", "EPOCH_MS(0)", "AGE(DATE '2024-03-01', DATE '2024-01-01')",
]
def norm(v):
    if isinstance(v, float) and abs(v) < 1e15 and v == int(v): return ("num", float(v))
    if isinstance(v, bool): return ("num", float(v))
    if isinstance(v, (int,)): return ("num", float(v))
    if v is None: return None
    return ("s", str(v))
d = duckdb.connect()
out = []
for e in exprs:
    sql = f"SELECT {e}"
    try: dv = d.execute(sql).fetchone()[0]; dv_s = repr(dv)
    except Exception as ex: dv = ("ERR", str(ex)[:60]); dv_s = f"ERR {str(ex)[:60]}"
    try:
        t = sqlglot.transpile(sql, read="duckdb", write="sqlite")[0]
    except Exception as ex:
        out.append((e, "TRANSPILE_ERR", dv_s, None, str(ex)[:60])); continue
    try: sv = sqlite3.connect(":memory:").execute(t).fetchone()[0]; sv_s = repr(sv)
    except Exception as ex: sv = ("ERR", str(ex)[:60]); sv_s = f"ERR {str(ex)[:60]}"
    if isinstance(dv, tuple) and dv and dv[0]=="ERR" and isinstance(sv, tuple): continue
    if norm(dv) != norm(sv) and str(dv) != str(sv):
        out.append((e, t, dv_s, sv_s, ""))
print("sqlglot", sqlglot.__version__ if hasattr(sqlglot,"__version__") else "?", "duckdb", duckdb.__version__, "sqlite", sqlite3.sqlite_version)
print(len(exprs), "expressions;", len(out), "differ")
for o in out: print(json.dumps(o))
