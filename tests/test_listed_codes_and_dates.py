"""Differences that need a particular code in a long key/value table, or dates far apart, are found."""
import pytest

from fixwitness.sqlequiv import check_equivalence

pytest.importorskip("sqlglot")
pytest.importorskip("duckdb")

PEOPLE = {"admissions": {"person_id": "integer", "admitted": "timestamp"}, "people": {"person_id": "integer", "born": "timestamp"}}
EVENTS = {"events": {"stay_id": "integer", "itemid": "integer", "num": "number", "charted": "timestamp"}}


def run(old, new, schema):
    return check_equivalence(old, new, schema, "duckdb", "duckdb", literal_gate=True)


def test_age_filter_change_is_different():
    old = ("select a.person_id from admissions a join people p on a.person_id = p.person_id "
           "where date_diff('year', p.born, a.admitted) > 15")
    assert run(old, old.replace("> 15", "> 40"), PEOPLE)["verdict"] == "different"


def test_change_behind_a_late_code_in_a_long_list_is_different():
    codes = ", ".join(str(220000 + 7 * i) for i in range(30))
    old = f"select stay_id, sum(case when itemid = {220000 + 7 * 27} and num > 50 then -num else num end) as v " \
          f"from events where itemid in ({codes}) group by stay_id"
    new = old.replace(f"itemid = {220000 + 7 * 27}", f"itemid = {220000 + 7 * 28}")
    assert run(old, new, EVENTS)["verdict"] == "different"


def test_harmless_reorder_of_listed_codes_is_not_different():
    old = "select stay_id, max(num) as v from events where itemid in (220045, 220179, 225309) group by stay_id"
    new = "select stay_id, max(num) as v from events where itemid in (225309, 220045, 220179) group by stay_id"
    assert run(old, new, EVENTS)["verdict"] == "equivalent"


def test_column_swap_behind_one_listed_code_is_never_same():
    events = {"events": {"stay_id": "integer", "itemid": "integer", "amount": "number", "amountnum": "number"}}
    old = "select stay_id, max(case when itemid = 4649 and amount is not null then 1 else 0 end) as v " \
          "from events where itemid = 4649 group by stay_id"
    new = old.replace("amount is not null", "amountnum is not null")
    assert run(old, new, events)["verdict"] == "different"
