"""A change inside one branch of a compound condition must be exercised where that branch decides the result."""
import pytest

pytest.importorskip("sqlglot")
pytest.importorskip("duckdb")

from fixwitness import sqlequiv

SCHEMA = {"t": {"x": "text", "y": "text", "z": "text", "w": "text", "n": "integer", "m": "integer"}}
NEVER = "upper(x || y) = reverse(z || {}) and length(x) > 1"   # no generated row satisfies it


def _record(old: str, new: str) -> dict:
    return sqlequiv.check_equivalence(old, new, SCHEMA, "duckdb", "duckdb", literal_gate=True)


@pytest.mark.parametrize("template", [
    "select n from t where n > 0 or ({})",
    "select n from t where not (n > 0 and not ({}))",
    "select a.n from t a join t b on a.n = b.n and (a.n > 0 or (upper(a.x || a.y) = reverse(a.z || a.{}) and length(a.x) > 1))",
    "select n, case when n > 0 or ({}) then 1 else 0 end as f from t",
])
def test_change_in_a_branch_no_row_reaches_is_not_called_the_same(template):
    a, b = ("y", "w") if "a.{}" in template else (NEVER.format("y"), NEVER.format("w"))
    record = _record(template.format(a), template.format(b))
    assert record["verdict"] == "unverified", record.get("detail")


@pytest.mark.parametrize("old, new", [
    ("n in (1, 2) or m > 0", "n = 1 or n = 2 or m > 0"),
    ("not (n > 0 or m > 0)", "not n > 0 and not m > 0"),
    ("x = y or (x <> y and z = w)", "x = y or (not x = y and z = w)"),
    ("coalesce(n, 0) > 0 or m > 0", "n > 0 or m > 0"),
    ("n > 0 or m > 0", "n >= 1 or m >= 1"),
    ("case when n > 0 or m > 0 then 1 else 0 end = 1", "case when m > 0 or n > 0 then 1 else 0 end = 1"),
])
def test_harmless_rewrites_stay_the_same(old, new):
    record = _record(f"select n from t where {old}", f"select n from t where {new}")
    assert record["verdict"] == "equivalent", record.get("detail")


def test_condition_of_a_case_with_one_result_is_ignored():
    sql = "select n, case when n > 0 or m > {} then 1 else 1 end as f from t"
    assert _record(sql.format(5), sql.format(7))["verdict"] == "equivalent"
