"""A changed condition whose probe cannot run is not evidence that the two queries agree."""
import pytest

pytest.importorskip("sqlglot")
pytest.importorskip("duckdb")

from fixwitness import sqlequiv

SCHEMA = {"t": {"x": "text", "y": "text", "z": "text", "w": "text", "n": "integer", "m": "integer"}}
CORRELATED = ("(select count(*) from t b where b.n = a.n and upper(a.x || b.y) = reverse(b.z || b.{}) "
              "and length(a.x) > 1)")
AGGREGATE = "case when count({}) = count(z) * 977 + 13 then 1 else 0 end as f"


def _record(old: str, new: str) -> dict:
    return sqlequiv.check_equivalence(old, new, SCHEMA, "duckdb", "duckdb", literal_gate=True)


@pytest.mark.parametrize("template, old, new", [
    (f"select {AGGREGATE} from t", "y", "w"),
    (f"select x, {AGGREGATE} from t group by x", "y", "w"),
    (f"select n, {CORRELATED} as c from t a", "y", "w"),
])
def test_unmeasured_change_is_not_called_the_same(template, old, new):
    record = _record(template.format(old), template.format(new))
    assert record["verdict"] == "unverified", record.get("detail")


def test_aggregate_case_that_groups_exercise_is_still_the_same():
    sql = "select x, case when {} then 1 else 0 end as f from t group by x"
    record = _record(sql.format("count(*) > 1"), sql.format("count(*) >= 2"))
    assert record["verdict"] == "equivalent", record.get("detail")
