"""No `equivalent` when filled rows never ran: text source columns that the query casts, and rows that only empty
tables produce."""
import pytest

pytest.importorskip("duckdb")
pytest.importorskip("sqlglot")

from fixwitness import sqlequiv

# the shape of dbt_hubspot stg_hubspot__owner with its source columns loaded as text
OWNER = ("select cast(synced as timestamp) as synced, cast(created_at as timestamp) as created_at, "
         "cast(updated_at as timestamp) as updated_at, {name} as full_name from owner_data")
OWNER_SCHEMA = {"owner_data": {c: "text" for c in ("synced", "created_at", "updated_at", "first_name", "last_name")}}


def check(old, new, schema):
    return sqlequiv.check_equivalence(old, new, schema, "duckdb", "duckdb", literal_gate=True)


def test_dropped_trim_behind_text_timestamp_casts_is_different():
    rec = check(OWNER.format(name="trim(first_name || ' ' || last_name)"),
                OWNER.format(name="first_name || ' ' || last_name"), OWNER_SCHEMA)
    assert rec["verdict"] == "different"


def test_dropped_coalesce_is_different():
    sql = "select cast(synced as timestamp) as synced, {closed} as is_closed from stage"
    schema = {"stage": {"synced": "text", "is_closed": "text", "closed_won": "text"}}
    rec = check(sql.format(closed="coalesce(is_closed, closed_won)"), sql.format(closed="closed_won"), schema)
    assert rec["verdict"] == "different"


@pytest.mark.parametrize("old, new", [
    # COUNT(*) returns a row from an empty table; every filled row raises
    ("select count(*) c, max(cast(concat(name, 'zz') as integer)) m from t",
     "select count(*) c, max(cast(concat(trim(name), 'zz') as integer)) m from t"),
])
def test_rows_from_empty_tables_alone_are_not_evidence(old, new):
    assert check(old, new, {"t": {"name": "text"}})["verdict"] == "unverified"


def test_declared_text_values_are_still_tried():
    sql = "select cast(code as integer) as n from t where code = '{v}'"
    assert check(sql.format(v="01"), sql.format(v="1"), {"t": {"code": "text"}})["verdict"] == "different"


def test_a_real_refactor_stays_equivalent():
    old = OWNER.format(name="trim(first_name || ' ' || last_name)")
    new = OWNER.format(name="trim((first_name || ' ') || last_name)")
    assert check(old, new, OWNER_SCHEMA)["verdict"] == "equivalent"
