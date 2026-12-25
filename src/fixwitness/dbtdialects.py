"""The dbt macros of dbtshims, written in the project's own SQL dialect.

The shims in dbtshims emit DuckDB SQL (they are checked against dbt-duckdb). A rendered model is read back in the
project's dialect, and some DuckDB text means something else there: `date_diff('day', a, b)` read as Snowflake or
BigQuery is "b minus a in units of ..." with the arguments in other places, `date_trunc('day', x)` read as BigQuery
truncates the string 'day', and `//` starts a comment in Snowflake. Each entry below therefore replaces a shim whose
DuckDB text does not mean the same in that dialect (or does not run on that warehouse, for --postgres-url) by what the
dialect's own dbt adapter emits. A shim without an entry is one whose DuckDB text reads back unchanged there;
tests/test_dbtdialects.py runs every shim in every dialect listed here and compares it with the DuckDB one.

A dialect that is not listed keeps the DuckDB text (dbt-impact gives no verdict for those: see standalone.dialect_gate).
"""
from __future__ import annotations

import datetime as _dt
from typing import Any, Callable

from fixwitness import dbtshims

DIALECTS = ("snowflake", "bigquery", "postgres", "redshift", "databricks")


def _join_args(name: str) -> Callable[..., str]:
    return lambda *args: f"{name}({', '.join(str(a) for a in args)})"


def _default_datediff(first_date: str, second_date: str, datepart: str) -> str:
    return f"datediff({datepart}, {first_date}, {second_date})"


def _default_dateadd(datepart: str, interval: Any, from_date_or_timestamp: str) -> str:
    return f"dateadd({datepart}, {interval}, {from_date_or_timestamp})"


def _cast(field: str, type_: str) -> str:
    return f"cast({field} as {type_})"


def _backslash_quotes(value: str) -> str:
    if not isinstance(value, str):
        raise dbtshims._render_error("dbt.escape_single_quotes() needs a string argument")
    return value.replace("'", "\\'")


def _no_limit(limit_num: Any) -> None:
    if limit_num:
        raise dbtshims._render_error("dbt.listagg with limit_num is not available")


# ---- BigQuery ----

def _bq_datediff(first_date: str, second_date: str, datepart: str) -> str:
    return f"datetime_diff(cast({second_date} as datetime), cast({first_date} as datetime), {datepart})"


def _bq_date_trunc(datepart: str, date: str) -> str:
    return f"timestamp_trunc(cast({date} as timestamp), {datepart})"


def _bq_hash(field: str) -> str:
    return f"to_hex(md5(cast({field} as string)))"


def _bq_string_literal(value: str) -> str:
    if not isinstance(value, str):
        raise dbtshims._render_error("dbt.string_literal() needs a string argument")
    return f"'''{value}'''"


def _bq_split_part(string_text: str, delimiter_text: str, part_number: Any) -> str:
    n = int(part_number)
    if n >= 0:
        at = str(n - 1)
    else:   # counted from the end: the number of parts plus part_number
        at = f"length({string_text}) - length(replace({string_text}, {delimiter_text}, '')) + 1 + {n}"
    return f"split({string_text}, {delimiter_text})[safe_offset({at})]"


# ---- Postgres ----

def _pg_dateadd(datepart: str, interval: Any, from_date_or_timestamp: str) -> str:
    return f"{from_date_or_timestamp} + ((interval '1 {datepart}') * ({interval}))"


def _pg_datediff(first_date: str, second_date: str, datepart: str) -> str:
    a, b, part = first_date, second_date, str(datepart).lower()

    def step(outer: str, factor: int, inner: str, kind: str, whole: bool = False) -> str:
        x, y = f"date_part('{inner}', ({b})::{kind})", f"date_part('{inner}', ({a})::{kind})"
        if whole:
            x, y = f"floor({x})", f"floor({y})"
        return f"({_pg_datediff(a, b, outer)} * {factor} + {x} - {y})"

    if part == "year":
        return f"(date_part('year', ({b})::date) - date_part('year', ({a})::date))"
    if part == "quarter":
        return step("year", 4, "quarter", "date")
    if part == "month":
        return step("year", 12, "month", "date")
    if part == "day":
        return f"(({b})::date - ({a})::date)"
    if part == "week":
        return (f"({_pg_datediff(a, b, 'day')} / 7 + case when date_part('dow', ({a})::timestamp) <= "
                f"date_part('dow', ({b})::timestamp) then case when {a} <= {b} then 0 else -1 end "
                f"else case when {a} <= {b} then 1 else 0 end end)")
    if part == "hour":
        return step("day", 24, "hour", "timestamp")
    if part == "minute":
        return step("hour", 60, "minute", "timestamp")
    if part == "second":
        return step("minute", 60, "second", "timestamp", whole=True)
    if part == "millisecond":
        return step("minute", 60000, "millisecond", "timestamp", whole=True)
    if part == "microsecond":
        return step("minute", 60000000, "microsecond", "timestamp", whole=True)
    raise dbtshims._render_error(f"Unsupported datepart for macro datediff in postgres: {datepart!r}")


# ---- Redshift, Databricks ----

def _rs_bool_to_text(field: str) -> str:
    return f"case when {field} is true then 'true' when {field} is false then 'false' end::text"


def _rs_listagg(measure, delimiter_text="','", order_by_clause=None, limit_num=None) -> str:
    _no_limit(limit_num)
    return f"listagg({measure}, {delimiter_text})" + (f" within group ({order_by_clause})" if order_by_clause else "")


def _dbx_datediff(first_date: str, second_date: str, datepart: str) -> str:
    return (f"timestampdiff({datepart}, {dbtshims.dbt_date_trunc(datepart, first_date)}, "
            f"{dbtshims.dbt_date_trunc(datepart, second_date)})")


def _dbx_listagg(measure, delimiter_text="','", order_by_clause=None, limit_num=None) -> str:
    _no_limit(limit_num)   # dbt-spark ignores order_by_clause (with a warning): the order is not defined there
    return f"array_join(collect_list({measure}), {delimiter_text})"


def _dbx_date(year: int, month: int, day: int) -> str:
    return f"to_date('{_dt.date(int(year), int(month), int(day)).isoformat()}', 'yyyy-MM-dd')"


_FLOAT = {"type_float": lambda: "float"}   # Postgres and Redshift have no type named DOUBLE

_OWN: dict[str, dict[str, Callable[..., str]]] = {
    "snowflake": {
        "datediff": _default_datediff,
    },
    "bigquery": {
        "datediff": _bq_datediff,
        "date_trunc": _bq_date_trunc,
        "hash": _bq_hash,
        "string_literal": _bq_string_literal,
        "escape_single_quotes": _backslash_quotes,
        "split_part": _bq_split_part,
        "date": _join_args("date"),
    },
    "postgres": {
        "datediff": _pg_datediff,
        "dateadd": _pg_dateadd,
        "safe_cast": _cast,
        "any_value": _join_args("min"),
        **_FLOAT,
    },
    "redshift": {
        "datediff": _default_datediff,
        "dateadd": _default_dateadd,
        "safe_cast": _cast,
        "any_value": _join_args("min"),
        "cast_bool_to_text": _rs_bool_to_text,
        "listagg": _rs_listagg,
        "array_construct": lambda inputs=(), data_type="integer": f"array({', '.join(str(i) for i in inputs)})",
        **_FLOAT,
    },
    "databricks": {
        "datediff": _dbx_datediff,
        "dateadd": lambda datepart, interval, from_date_or_timestamp:
            f"timestampadd({datepart}, {interval}, {from_date_or_timestamp})",
        "safe_cast": _cast,
        "listagg": _dbx_listagg,
        "date": _dbx_date,
        "escape_single_quotes": _backslash_quotes,
        "array_construct": lambda inputs=(), data_type="integer": f"array({', '.join(str(i) for i in inputs)})",
    },
}


def macros(dialect: str | None) -> dict[str, Callable[..., str]]:
    """{macro name without its package: function} for the macros that `dialect` writes differently, the ones built from
    them (last_day, date_spine, generate_surrogate_key) included. Empty for DuckDB and for a dialect not listed."""
    own = dict(_OWN.get((dialect or "").lower(), {}))
    if not own:
        return own
    dateadd = own.get("dateadd", dbtshims.dbt_dateadd)
    trunc = own.get("date_trunc", dbtshims.dbt_date_trunc)
    hash_ = own.get("hash", dbtshims.dbt_hash)

    def last_day(date: str, datepart: str) -> str:
        if dialect.lower() == "postgres" and str(datepart).lower() == "quarter":   # no quarter interval there
            return _cast(dateadd("day", "-1", dateadd("month", "3", trunc(datepart, date))), "date")
        return _cast(dateadd("day", "-1", dateadd(datepart, "1", trunc(datepart, date))), "date")

    own["last_day"] = last_day
    own["date_spine"] = lambda datepart, start_date, end_date: dbtshims.dbt_date_spine(
        datepart, start_date, end_date, dateadd=dateadd)
    own["generate_surrogate_key"] = lambda field_list, *a, **kw: dbtshims.dbt_utils_generate_surrogate_key(
        field_list, *a, hash_=hash_, **kw)
    return own
