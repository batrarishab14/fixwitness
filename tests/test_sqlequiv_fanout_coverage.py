"""Join-key multiplicity inputs (fan-out) and the coverage-gap report."""
import pytest
from fixwitness import sqlequiv
from fixwitness.coverage import coverage_gaps

ST = {"sales": {"store": "integer", "day": "date", "amt": "number"},
      "traffic": {"store": "integer", "day": "date", "footfall": "integer"}}
JOIN = "select sum(t.footfall) as v from sales s join traffic t on s.store = t.store and s.day = t.day"
EXISTS = "select sum(t.footfall) as v from traffic t where exists (select 1 from sales s where s.store = t.store and s.day = t.day)"
DISTINCT = "select sum(distinct t.footfall) as v from sales s join traffic t on s.store = t.store and s.day = t.day"


@pytest.mark.needs("sqlglot")
def test_join_key_classes_by_name_and_by_equality():
    cls = sqlequiv.join_key_classes(ST)
    flat = {x for g in cls for x in g}
    assert ("sales", "store") in flat and ("traffic", "day") in flat and ("sales", "amt") not in flat
    s2 = {"a": {"x": "integer", "v": "integer"}, "b": {"y": "integer"}}
    assert sqlequiv.join_key_classes(s2) == []
    assert sqlequiv.join_key_classes(s2, "select 1 from a join b on a.x = b.y") == [[("a", "x"), ("b", "y")]]


@pytest.mark.needs("duckdb", "sqlglot")
def test_fan_out_is_caught():
    assert sqlequiv.check_equivalence(JOIN, EXISTS, ST)["verdict"] == "different"


@pytest.mark.needs("duckdb", "sqlglot")
def test_sum_distinct_as_fan_out_fix_is_caught():
    assert sqlequiv.check_equivalence(EXISTS, DISTINCT, ST)["verdict"] == "different"


@pytest.mark.needs("duckdb", "sqlglot")
def test_correct_rewrite_with_fan_out_inputs_not_flagged():
    sem = "select sum(t.footfall) as v from traffic t join (select distinct store, day from sales) s on s.store = t.store and s.day = t.day"
    assert sqlequiv.check_equivalence(EXISTS, sem, ST)["verdict"] == "equivalent"


def test_inputs_hold_shared_keys_with_duplicates():
    keys = sqlequiv.join_key_classes(ST)
    ins = sqlequiv.generate_inputs(ST, 1, 50, join_keys=keys)
    fan = next(i for i in ins if "fan-out" in i.label)
    assert len(fan.tables["sales"]) == 2 and fan.tables["sales"][0]["store"] == fan.tables["traffic"][0]["store"]


@pytest.mark.needs("duckdb", "sqlglot")
def test_coverage_flags_condition_that_never_filters():
    S = {"t": {"id": "integer", "a": "integer"}}
    r = sqlequiv.check_equivalence("select id from t where a > 1", "select id from t where a > 1 and (a is null or a is not null)", S)
    assert r["verdict"] == "equivalent"
    cov = r["coverage"]
    assert cov["changed"] >= 1 and any("never false" in g["reason"] for g in cov["gaps"])
    assert "coverage gap" in sqlequiv.render(r)


@pytest.mark.needs("duckdb", "sqlglot")
def test_coverage_no_gap_when_condition_is_exercised():
    S = {"t": {"id": "integer", "a": "integer"}}
    r = sqlequiv.check_equivalence("select id from t where a > 1", "select id from t where 1 < a", S)
    assert r["verdict"] == "equivalent" and r["coverage"]["gaps"] == []


@pytest.mark.needs("duckdb", "sqlglot")
def test_coverage_flags_unreachable_condition():
    S = {"t": {"id": "integer", "a": "integer"}}
    r = sqlequiv.check_equivalence("select id from t where a > 5 and a < 3", "select id from t where a > 5 and a < 3 and id = 7777", S)
    assert any("never true" in g["reason"] for g in r["coverage"]["gaps"])


@pytest.mark.needs("duckdb", "sqlglot")
def test_coverage_reports_when_change_is_not_a_condition():
    S = {"t": {"id": "integer", "a": "integer"}}
    r = sqlequiv.check_equivalence("select sum(a) as s from t", "select sum(a) as s from t -- same", S)
    assert r["coverage"]["changed"] == 0 and "no changed" in sqlequiv.render(r)


@pytest.mark.needs("sqlglot")
def test_coverage_never_changes_verdict_on_unreadable_probe():
    S = {"t": {"id": "integer", "a": "integer"}}
    cov = coverage_gaps("select id from t where a > 1", "select id from t where a > 2", S, None, None, [])
    assert cov["changed"] == 2 and cov["gaps"] == [] and cov["not_analysed"]
