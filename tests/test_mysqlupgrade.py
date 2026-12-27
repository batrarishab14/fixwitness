"""`upgrade mysql`: the rules that decide what counts as a difference, and which rows are loaded."""

import pytest

pytest.importorskip("sqlglot")

from fixwitness import mysqlupgrade as m  # noqa: E402


def test_order_shape():
    assert m.order_shape("select a, count(*) from t group by a") == (None, True)
    assert m.order_shape("select a from t order by a") == (["a"], False)


def test_keys_are_respected():
    tables = {"t": [("id", "int", False, None), ("code", "varchar(5)", False, 5)]}
    data = {"t": [(1, "a"), (1, "A"), (2, "b")]}
    assert m.respect_keys(data, {"t": [[0]]}, tables)["t"] == [(1, "a"), (2, "A"), (3, "b")]
    assert m.respect_keys(data, {"t": [[1]]}, tables)["t"] == [(1, "a"), (2, "b")]


def test_values_stay_inside_the_column_type():
    values = m.Values("select 500 from t", "select 500 from t", "mysql", 1)
    for _ in range(200):
        assert -127 <= (values.make("n", "tinyint", False, None)) <= 127
        assert values.make("n", "int unsigned", False, None) >= 0
        assert values.make("s", "enum('new','paid')", False, 4) in ("new", "paid")


def test_ties_in_order_by_are_not_a_difference():
    a = ("ok", [("result 1", [("k", "3"), ("v", "3")], [("1", "x"), ("1", "y")])])
    b = ("ok", [("result 1", [("k", "3"), ("v", "3")], [("1", "y"), ("1", "x")])])
    assert m._unordered(a) == m._unordered(b)
    assert m._order_keys(a, ["k"]) == m._order_keys(b, ["k"])


def test_a_refused_script_is_not_run():
    res = m.check("select load_file('/etc/passwd')", "create table t (a int)")
    assert res["status"] == "UNSURE" and "nothing was run" in res["detail"]


def test_the_throwaway_database_name_is_not_a_difference():
    a = ("ok", [("result 1", [("d", "253")], [("'fw_1a'",)])])
    b = ("ok", [("result 1", [("d", "253")], [("'fw_2b'",)])])
    assert m._same_database(a, "fw_1a") == m._same_database(b, "fw_2b")
