"""No "equivalent" when the parts that decide which rows come out differ, whatever the generated inputs showed."""
import pytest

pytest.importorskip("sqlglot")

import sqlglot

from fixwitness import coverage, sqlequiv


def _shape(sql):
    return coverage.shape(sqlglot.parse(sql, read="postgres"))


@pytest.mark.parametrize("old,new", [
    ("with c as (select a from t where a > 1) select * from c", "select * from (select a from t where 1 < a) c"),
    ("select a from t join u on t.k = u.k where b = 1 and c = 2", "select a from t, u where c = 2 and t.k = u.k and b = 1"),
    ("select a, b from t group by a, b", "select distinct (a), b from t"),
    ("select a, max(b) from t group by a order by a limit 5", "with s as (select * from t) select a, max(b) from s group by 1 order by a limit 5"),
    ("select a from t where a in (select k from u)", "select a from t where a in (select distinct k from u)"),
    ("with recursive r(n) as (select 1 union all select n + 1 from r where n < 3) select n from r",
     "with recursive r(n) as (select 1 union all select 1 + n from r where n < 3) select n from r"),
])
def test_rewrites_keep_the_shape(old, new):
    assert _shape(old) == _shape(new)


@pytest.mark.parametrize("old,new", [
    ("select a from t union all select a from u", "select a from t union select a from u"),
    ("select a from t", "select distinct a from t"),
    ("select a, max(b) from t group by a", "select distinct on (a) a, b from t order by a, b desc"),
    ("select a, max(b) from t group by a", "select a, max(b) from t group by a, c"),
    ("select a from t limit 5", "select a from t limit 5 offset 1"),
    ("select sum(a) over (order by b rows between 1 preceding and current row) from t",
     "select sum(a) over (order by b rows between 2 preceding and current row) from t"),
    ("select a from t join u on t.k = u.k", "select a from t left join u on t.k = u.k"),
    ("with c as (select a from t) select * from c", "with c as (select distinct a from t) select * from c"),
])
def test_changes_that_alter_the_shape(old, new):
    assert _shape(old) != _shape(new)


def _gate(old, new):
    record = {"verdict": "equivalent", "inputs_run": 5}
    sqlequiv._apply_shape_gate(record, old, new, "postgres", "postgres")
    return record


def test_gate_takes_back_same_and_names_what_changed():
    record = _gate("select a from t join u on t.k = u.k", "select a from t left join u on t.k = u.k")
    assert record["verdict"] == "unverified"
    assert record["shape_gate"]["changed"] == ["join kind"]
    assert "NOT evidence of equivalence" in record["detail"]


def test_gate_leaves_matching_and_unchanged_queries_alone():
    assert _gate("select a from t where a > 1", "select a from t where 1 < a")["verdict"] == "equivalent"
    assert _gate("not sql (", "not  sql (")["verdict"] == "equivalent"


def test_gate_takes_back_same_when_a_side_cannot_be_read():
    assert _gate("select a from t", "select (((")["verdict"] == "unverified"
