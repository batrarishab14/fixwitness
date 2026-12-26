"""`ROW_NUMBER() OVER (ORDER BY 1)` orders nothing, so a difference in who gets which number decides nothing."""
import pytest

pytest.importorskip("duckdb")
pytest.importorskip("sqlglot")

from fixwitness import sqlequiv

SCHEMA = {"t": {"id": "integer", "k": "integer", "v": "number"}}
PICK = "select id from (select id, row_number() over (partition by k order by {by}) as rn from {src}) q where rn = 1"


def check(old, new):
    return sqlequiv.check_equivalence(old, new, SCHEMA, "duckdb", "duckdb", literal_gate=True)


@pytest.mark.parametrize("by", ["1", "null"])
def test_equivalent_queries_are_not_called_different(by):
    rec = check(PICK.format(by=by, src="t"), PICK.format(by=by, src="(select * from t order by id desc) s"))
    assert rec["verdict"] == "unverified" and "cannot decide" in rec["detail"]


def test_a_change_that_does_not_depend_on_the_numbering_is_still_different():
    sql = "select id, row_number() over (order by 1) as rn from t"
    assert check(sql, sql + " where v > 0")["verdict"] == "different"


def test_a_real_order_by_still_decides():
    assert check(PICK.format(by="id", src="t"), PICK.format(by="id desc", src="t"))["verdict"] == "different"
