"""A changed numeric CAST scale or a dropped ROUND must show a difference on a value with enough decimals
(dbt_klaviyo cf75982e: numeric -> numeric(28,6) was PASS because no input had more than 2 decimals)."""
import pytest
from fixwitness.standalone import verify_sql

SCHEMA = None


def _v(old, new):
    r = verify_sql(old, new, dialect="duckdb")
    return r.verdict if hasattr(r, "verdict") else r["verdict"]


@pytest.mark.needs("duckdb", "sqlglot")
def test_cast_scale_change_inside_case_is_different():
    old = "select person_id, sum(case when lower(type)='order' then coalesce(try_cast(v as numeric),0) else 0 end) r from e group by person_id"
    new = old.replace("as numeric)", "as numeric(28,6))")
    assert "DIVERGENCE" in str(_v(old, new)).upper() or "DIFFERENT" in str(_v(old, new)).upper()


@pytest.mark.needs("duckdb", "sqlglot")
def test_dropped_round_is_different():
    old = "select id, round(amount, 3) as a from t"
    new = "select id, amount as a from t"
    assert "DIVERGENCE" in str(_v(old, new)).upper() or "DIFFERENT" in str(_v(old, new)).upper()


@pytest.mark.needs("duckdb", "sqlglot")
def test_identical_cast_stays_equivalent():
    old = "select id, cast(amount as numeric(28,6)) a from t where id > 1"
    new = "select id, cast(amount as numeric(28,6)) a from t where id >= 2"
    assert "PASS" in str(_v(old, new)).upper() or "EQUIV" in str(_v(old, new)).upper()


@pytest.mark.needs("duckdb", "sqlglot")
def test_coalesce_after_full_outer_join_one_sided_row():
    old = ("with a as (select s, v from t where k = 1), b as (select s, v from t where k = 2) "
           "select coalesce(a.s, a.s) as s, coalesce(a.v, b.v) as v from a full outer join b on a.s = b.s "
           "where coalesce(a.v, b.v) > 120")
    new = old.replace("coalesce(a.s, a.s)", "coalesce(a.s, b.s)")
    assert "DIVERGENCE" in str(_v(old, new)).upper() or "DIFFERENT" in str(_v(old, new)).upper()


def test_try_cast_to_strict_decimal_is_not_pass():
    old = "select id, try_cast(avg(v) as decimal) a from t group by id"
    new = "select id, cast(avg(v) as decimal(38,9)) a from t group by id"
    out = str(_v(old, new)).upper()
    assert "PASS" not in out and "EQUIV" not in out.replace("UNEQUIV", "")
