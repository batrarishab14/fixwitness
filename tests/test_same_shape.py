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
    ("select k, count(1), max(t.a) from t group by k", "select k, count(*), max(a) from t group by k"),
    ("select a from t order by a", "select a from t order by a desc"),
    ("select k, sum(1) from t group by k", "select k, count(*) from t group by k"),
    ("select a from t order by a limit 1", "select a from t order by a asc limit 1"),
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
    ("with c as (select k, max(d) m from t group by k) select * from c", "with c as (select k, min(d) m from t group by k) select * from c"),
    ("select k, count(*) from t group by k", "select k, count(a) from t group by k"),
    ("select k, sum(a) from t group by k", "select k, sum(distinct a) from t group by k"),
    ("select row_number() over (partition by k order by d) from t", "select row_number() over (partition by k order by d desc) from t"),
    ("select a from t order by b limit 1", "select a from t order by b desc limit 1"),
    ("select distinct on (a) a, b from t order by a, b", "select distinct on (a) a, b from t order by a, b desc"),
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


KEYS = {"t": {"unique": [["id"]], "not_null": ["id"], "primary_key": None}, "u": {"unique": [["k"]], "not_null": [], "primary_key": None}}


@pytest.mark.parametrize("old,new", [
    ("select distinct id, a from t", "select id, a from t"),
    ("select t.id, t.a, sum(v.n) from t join v on v.k = t.id group by t.id, t.a",
     "select t.id, max(t.a), sum(v.n) from t join v on v.k = t.id group by t.id"),
    ("select t.id, t.a, sum(v.n) from t join v on v.k = t.id group by t.id, t.a",
     "select t.id, t.a, sum(v.n) from t join v on v.k = t.id group by t.id"),
    ("select sum(o.n) from o", "select sum(o.n) from o left join (select distinct code from p) q on o.c = q.code"),
    ("select o.a, count(distinct o.id) from o group by o.a",
     "select o.a, count(distinct o.id) from o left join p on p.a = o.a group by o.a"),
    ("select o.a from o", "select o.a from o left join u on u.k = o.a"),
    ("select o.a from o", "select o.a, t.b from o left join t on t.id = o.a"),
    ("with c as (select o.a, t.b from o left join t on t.id = o.a) select sum(a) from c", "select sum(a) from o"),
])
def test_rewrites_that_cannot_change_the_rows(old, new):
    parse = lambda q: sqlglot.parse(q, read="postgres")
    assert coverage.shape(parse(old), KEYS) == coverage.shape(parse(new), KEYS)


@pytest.mark.parametrize("old,new", [
    ("select distinct a from t", "select a from t"),
    ("select distinct k from u", "select k from u"),                  # a unique column that may be NULL can repeat
    ("select distinct id from t join v on v.k = t.id", "select id from t join v on v.k = t.id"),
    ("select sum(o.n) from o", "select sum(o.n) from o left join p on o.c = p.code"),
    ("select sum(o.n) from o", "select sum(o.n) from o left join (select distinct code, z from p) q on o.c = q.code"),
    ("select o.a from o", "select o.a from o left join p on p.a = o.a"),
    ("select o.a, count(*) from o group by o.a", "select o.a, count(*) from o left join p on p.a = o.a group by o.a"),
    ("select o.a from o", "select o.a from o left join u on u.k = o.a where u.k is null"),
    ("select sum(o.a) from o", "select sum(o.a) from o left join t on t.id > o.a"),
])
def test_changes_a_declared_key_does_not_excuse(old, new):
    parse = lambda q: sqlglot.parse(q, read="postgres")
    assert coverage.shape(parse(old), KEYS) != coverage.shape(parse(new), KEYS)
