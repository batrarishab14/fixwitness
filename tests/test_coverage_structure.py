"""Changes no single condition shows: a regrouped AND/OR, a CASE result nothing reaches, an unexercised HAVING."""
import pytest

pytest.importorskip("sqlglot")
pytest.importorskip("duckdb")

from fixwitness import sqlequiv

SCHEMA = {"t": {"x": "text", "y": "text", "z": "text", "w": "text", "n": "integer", "m": "integer"}}
NEVER = "(upper(x || y) = reverse(z || y) and length(x) > 1)"   # no generated row satisfies either
NEVER2 = "(upper(x || w) = reverse(z || w) and length(x) > 1)"


def _record(old: str, new: str) -> dict:
    return sqlequiv.check_equivalence(old, new, SCHEMA, "duckdb", "duckdb", literal_gate=True)


@pytest.mark.parametrize("old, new", [
    (f"select n from t where m > 0 or ({NEVER} and {NEVER2})", f"select n from t where m > 0 or ({NEVER} or {NEVER2})"),
    (f"select case when {NEVER} then n else 0 end as f from t", f"select case when {NEVER} then m else 0 end as f from t"),
    ("select x from t group by x having count(*) > 0 or count(y) = count(z) * 977 + 13",
     "select x from t group by x having count(*) > 0 or count(w) = count(z) * 977 + 13"),
    # the same kinds of change with a CASE or a SELECT added, so the two queries no longer line up one to one
    (f"select case when {NEVER} then n else 0 end as f, m as g from t",
     f"select case when {NEVER} then m else 0 end as f, case when 1 = 1 then m end as g from t"),
    (f"select case when {NEVER} then n else 0 end as f from t",
     f"with s as (select * from t) select case when {NEVER} then m else 0 end as f from s"),
    ("select x from t group by x having count(*) > 0 or count(y) = count(z) * 977 + 13",
     "with s as (select * from t) select x from s group by x having count(*) > 0 or count(w) = count(z) * 977 + 13"),
])
def test_unexercised_change_is_not_called_the_same(old, new):
    record = _record(old, new)
    assert record["verdict"] == "unverified", record.get("detail")


@pytest.mark.parametrize("old, new", [
    ("select n from t where (n > 0 and m > 0) or (n > 0 and x = 'a')", "select n from t where n > 0 and (m > 0 or x = 'a')"),
    ("select case when n > 0 then coalesce(m, 0) else 0 end as f from t",
     "select case when n > 0 then case when m is null then 0 else m end else 0 end as f from t"),
    ("select x, count(*) as c from t group by x having count(*) > 1", "select x, count(*) as c from t group by x having count(*) >= 2"),
    ("select x, count(*) as c from t group by 1 having c > 1", "select x, count(*) as c from t group by 1 having 1 < c"),
    ("select n from t where n > 0", "with s as (select * from t) select n from s where n > 0"),
    ("select case when n > 0 then m end as f from t", "with s as (select * from t) select case when n > 0 then m end as f from s"),
])
def test_harmless_rewrites_stay_the_same(old, new):
    record = _record(old, new)
    assert record["verdict"] == "equivalent", record.get("detail")
