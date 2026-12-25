"""Offline shims for dbt and dbt_utils macros, gated by dbtshims_oracle.json.
A shim is only active when dbtshims_oracle.json records status == "verified".
"""
from __future__ import annotations

import datetime as _dt
import json
import re
from pathlib import Path
from typing import Any, Callable

_ORACLE_FILE = Path(__file__).with_name("dbtshims_oracle.json")
_CAST_DATE_RE = re.compile(r"^\s*cast\s*\(\s*'(\d{4}-\d{2}-\d{2})'\s+as\s+date\s*\)\s*$", re.I)
_PLAIN_DATE_RE = re.compile(r"^\s*'(\d{4}-\d{2}-\d{2})'\s*$")
_SUPPORTED_SPINE_PARTS = ("day", "week", "month", "quarter", "year")


def _load_oracle() -> dict[str, Any]:
    try:
        data = json.loads(_ORACLE_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def active(name: str) -> bool:
    """True iff dbtshims_oracle.json marks name as verified."""
    entry = _load_oracle().get(name)
    return isinstance(entry, dict) and entry.get("status") == "verified"


def render_note(names: list[str], dialect: str | None = None) -> str:
    data = _load_oracle()
    versions = sorted({str(data[n].get("dbt_core", "unknown")) for n in names if isinstance(data.get(n), dict)})
    ver = versions[0] if versions else "unknown"
    from fixwitness import dbtdialects
    own = dbtdialects.macros(dialect)
    where = f" (written as {dialect} SQL)" if any(n.split(".", 1)[-1] in own for n in names) else ""
    return f"rendered with offline shims verified against dbt-core {ver}: {', '.join(names)}{where}"


def _render_error(msg: str) -> Exception:
    from fixwitness.dbtrender import RenderError
    return RenderError(msg)


def _parse_literal_date(expr: str) -> _dt.date:
    if not isinstance(expr, str):
        raise _render_error("dbt.date_spine with a non-literal date is not known without a warehouse")
    m = _CAST_DATE_RE.match(expr) or _PLAIN_DATE_RE.match(expr)
    if not m:
        raise _render_error("dbt.date_spine with a non-literal date is not known without a warehouse")
    try:
        return _dt.date.fromisoformat(m.group(1))
    except ValueError as exc:
        raise _render_error("dbt.date_spine with a non-literal date is not known without a warehouse") from exc


def _sunday_of_week(d: _dt.date) -> _dt.date:
    # DuckDB date_part('dow', ...) is Sunday=0 .. Saturday=6
    dow = (d.weekday() + 1) % 7
    return d - _dt.timedelta(days=dow)


def _intervals_between(start: _dt.date, end: _dt.date, datepart: str) -> int:
    unit = datepart.lower()
    if unit == "day":
        return (end - start).days
    if unit == "week":
        return (_sunday_of_week(end) - _sunday_of_week(start)).days // 7
    if unit == "month":
        return (end.year - start.year) * 12 + (end.month - start.month)
    if unit == "quarter":
        return (end.year - start.year) * 4 + ((end.month - 1) // 3 - (start.month - 1) // 3)
    if unit == "year":
        return end.year - start.year
    raise _render_error(f"dbt.date_spine does not support datepart {datepart!r}")


def _get_powers_of_two(upper_bound: int) -> int:
    if upper_bound <= 0:
        raise _render_error("upper bound must be positive")
    for i in range(1, 100):
        if upper_bound <= (2 ** i):
            return i
    raise _render_error("upper bound too large for generate_series")


def _generate_series_sql(upper_bound: int) -> str:
    n = _get_powers_of_two(upper_bound)
    expr_terms = " + ".join(f"p{i}.generated_number * power(2, {i})" for i in range(n))
    joins = " cross join ".join(f"p as p{i}" for i in range(n))
    return (
        "with p as (\n"
        "    select 0 as generated_number union all select 1\n"
        "), unioned as (\n"
        f"select\n    {expr_terms}\n    + 1\n    as generated_number\n"
        f"from\n    {joins}\n"
        ")\n"
        "select *\nfrom unioned\n"
        f"where generated_number <= {upper_bound}\n"
        "order by generated_number"
    )


# ---- Tier 1 shims ----

def dbt_date_trunc(datepart: str, date: str) -> str:
    return f"date_trunc('{datepart}', {date})"


def dbt_dateadd(datepart: str, interval: Any, from_date_or_timestamp: str) -> str:
    unit = str(datepart).lower()
    if unit == "quarter":
        return f"({from_date_or_timestamp} + (cast({interval} as bigint) * 3) * interval 1 month)"
    if unit == "week":
        return f"({from_date_or_timestamp} + (cast({interval} as bigint) * 7) * interval 1 day)"
    return f"({from_date_or_timestamp} + cast({interval} as bigint) * interval 1 {unit})"


def dbt_datediff(first_date: str, second_date: str, datepart: str) -> str:
    # Mirrors dbt-duckdb's duckdb__datediff (dbt/include/duckdb/macros/utils/datediff.sql), week branch included.
    if datepart == "week":
        day = dbt_datediff(first_date, second_date, "day")
        return (
            f"({day} // 7 + case\n"
            f"            when date_part('dow', ({first_date})::timestamp) <= date_part('dow', ({second_date})::timestamp) then\n"
            f"                case when {first_date} <= {second_date} then 0 else -1 end\n"
            f"            else\n"
            f"                case when {first_date} <= {second_date} then 1 else 0 end\n"
            f"        end)"
        )
    return f"(date_diff('{datepart}', {first_date}::timestamp, {second_date}::timestamp ))"


def dbt_type_string() -> str:
    return "VARCHAR"


def dbt_hash(field: str) -> str:
    return f"md5(cast({field} as {dbt_type_string()}))"


def dbt_concat(fields: list[str] | tuple[str, ...]) -> str:
    if not isinstance(fields, (list, tuple)) or not all(isinstance(f, str) for f in fields):
        raise _render_error("dbt.concat() needs a list of SQL strings")
    return " || ".join(fields)


def dbt_date_spine(datepart: str, start_date: str, end_date: str, *, dateadd: Callable[..., str] = dbt_dateadd) -> str:
    unit = str(datepart).lower()
    if unit not in _SUPPORTED_SPINE_PARTS:
        raise _render_error(f"dbt.date_spine does not support datepart {datepart!r}")
    start_dt = _parse_literal_date(start_date)
    end_dt = _parse_literal_date(end_date)
    intervals = _intervals_between(start_dt, end_dt, unit)
    rawdata_sql = _generate_series_sql(intervals)
    add_expr = dateadd(unit, "row_number() over (order by 1) - 1", start_date)
    return (
        "with rawdata as (\n"
        f"{rawdata_sql}\n"
        "),\nall_periods as (\n"
        f"    select ({add_expr}) as date_{datepart}\n"
        "    from rawdata\n"
        "),\nfiltered as (\n"
        f"    select * from all_periods where date_{datepart} <= {end_date}\n"
        ")\n"
        "select * from filtered"
    )


def dbt_utils_generate_surrogate_key(field_list: list[str] | tuple[str, ...],
                                     treat_nulls_as_empty_strings: bool = False, *,
                                     hash_: Callable[..., str] = dbt_hash) -> str:
    if not isinstance(field_list, (list, tuple)) or not all(isinstance(f, str) for f in field_list):
        raise _render_error("dbt_utils.generate_surrogate_key() needs a list of SQL strings")
    default_null = "" if treat_nulls_as_empty_strings else "dbt_utils_surrogate_key_null"
    fields: list[str] = []
    for i, field in enumerate(field_list):
        fields.append(f"coalesce(cast({field} as {dbt_type_string()}), '{default_null}')")
        if i < len(field_list) - 1:
            fields.append("'-'")
    return hash_(dbt_concat(fields))


# ---- Tier 2 shims (sources present in bundle part 1) ----

def dbt_safe_cast(field: str, type_: str) -> str:
    return f"try_cast({field} as {type_})"


def dbt_cast_bool_to_text(field: str) -> str:
    return f"cast({field} as {dbt_type_string()})"


def dbt_split_part(string_text: str, delimiter_text: str, part_number: Any) -> str:
    return f"split_part({string_text}, {delimiter_text}, {part_number})"


def dbt_position(substring_text: str, string_text: str) -> str:
    return f"position({substring_text} in {string_text})"


def dbt_right(string_text: str, length_expression: Any) -> str:
    return f"right({string_text}, {length_expression})"


def dbt_length(expression: str) -> str:
    return f"length({expression})"


def dbt_last_day(date: str, datepart: str) -> str:
    return f"cast({dbt_dateadd('day', '-1', dbt_dateadd(datepart, '1', dbt_date_trunc(datepart, date)))} as date)"


def dbt_any_value(expression: str) -> str:
    return f"any_value({expression})"


def dbt_bool_or(expression: str) -> str:
    return f"bool_or({expression})"


def dbt_array_construct(inputs: list[str] | tuple[str, ...] = (), data_type: str = "integer") -> str:
    if inputs:
        return f"array[ {' , '.join(str(i) for i in inputs)} ]"
    return f"array[]::{data_type}[]"


def dbt_date(year: int, month: int, day: int) -> str:
    dt = _dt.date(int(year), int(month), int(day))
    return f"to_date('{dt.strftime('%Y-%m-%d')}', 'YYYY-MM-DD')"


def dbt_string_literal(value: str) -> str:
    """dbt-core default__string_literal is "'{{ value }}'": the value is wrapped in single quotes, not escaped.
    Active only while dbtshims_oracle.json records it as verified (checked against dbt-core 1.12.8 + dbt-duckdb)."""
    if not isinstance(value, str):
        raise _render_error("dbt.string_literal() needs a string argument")
    return f"'{value}'"


def dbt_current_timestamp_backcompat() -> str:
    """dbt-core default__current_timestamp_backcompat (dbt-duckdb does not override it)."""
    return "current_timestamp::timestamp"


SHIMS: dict[str, Callable[..., str]] = {
    "dbt.current_timestamp_backcompat": dbt_current_timestamp_backcompat,
    "dbt.string_literal": dbt_string_literal,
    "dbt.date_trunc": dbt_date_trunc,
    "dbt.dateadd": dbt_dateadd,
    "dbt.datediff": dbt_datediff,
    "dbt.hash": dbt_hash,
    "dbt.concat": dbt_concat,
    "dbt.type_string": dbt_type_string,
    "dbt.date_spine": dbt_date_spine,
    "dbt_utils.generate_surrogate_key": dbt_utils_generate_surrogate_key,
    "dbt.safe_cast": dbt_safe_cast,
    "dbt.cast_bool_to_text": dbt_cast_bool_to_text,
    "dbt.split_part": dbt_split_part,
    "dbt.position": dbt_position,
    "dbt.right": dbt_right,
    "dbt.length": dbt_length,
    "dbt.last_day": dbt_last_day,
    "dbt.any_value": dbt_any_value,
    "dbt.bool_or": dbt_bool_or,
    "dbt.array_construct": dbt_array_construct,
    "dbt.date": dbt_date,
}

SHIM_DEPS: dict[str, list[str]] = {
    "dbt.date_spine": ["dbt.dateadd", "dbt.datediff"],
    "dbt_utils.generate_surrogate_key": ["dbt.hash", "dbt.concat", "dbt.type_string"],
    "dbt.last_day": ["dbt.dateadd", "dbt.date_trunc"],
    "dbt.hash": ["dbt.type_string"],
    "dbt.cast_bool_to_text": ["dbt.type_string"],
}
