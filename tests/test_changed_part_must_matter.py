"""Regression tests."""
import pytest

from fixwitness.standalone import verify_sql

SCHEMA = """create table a(id int, k int, amt int, st varchar, d date, f boolean);
create table b(id int, k int, qty int, nm varchar, d date, f boolean);"""

WRONG = {
    "having_ge_gt": ("select k from a group by k having count(*)>=20", "select k from a group by k having count(*)>20"),
    "having_distinct": ("select k from a group by k having count(distinct id)>=15", "select k from a group by k having count(distinct id)>15"),
    "left_len": ("select left(st,30) x from a", "select left(st,40) x from a"),
    "substr": ("select substr(st,8) x from a", "select substr(st,9) x from a"),
    "limit": ("select id from a order by id nulls first limit 50", "select id from a order by id nulls first limit 40"),
    "ntile": ("select id, ntile(10) over (order by id nulls first) n from a", "select id, ntile(12) over (order by id nulls first) n from a"),
    "like_split": ("select id from a where st like '%foo%bar%'", "select id from a where st like '%foo%' and st like '%bar%'"),
    "filter_term": ("select d,sum(amt) filter(where st='m' and k=7 and f) n from a group by d",
                    "select d,sum(amt) filter(where st='m' and k=7) n from a group by d"),
    "join_on_term": ("select a.id,b.qty from a left join b on a.k=b.k and b.nm='us' and b.f and a.st='m'",
                     "select a.id,b.qty from a left join b on a.k=b.k and b.nm='us' and a.st='m'"),
}


@pytest.mark.parametrize("name", sorted(WRONG))
def test_result_changing_edit_is_never_pass(name):
    old, new = WRONG[name]
    r = verify_sql(old, new, SCHEMA, dialect="duckdb")
    assert r["verdict"] not in ("equivalent", "PASS"), (name, r.get("verdict"), r.get("detail"))


def test_real_equivalent_rewrite_keeps_pass():
    r = verify_sql("select id from a where k > 1", "select id from a where k >= 2", SCHEMA, dialect="duckdb")
    assert r["verdict"] in ("equivalent", "PASS"), r.get("detail")
    r = verify_sql("select id, amt+1 x from a", "select id, 1+amt x from a", SCHEMA, dialect="duckdb")
    assert r["verdict"] in ("equivalent", "PASS"), r.get("detail")
