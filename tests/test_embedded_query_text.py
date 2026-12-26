"""A changed query held in a variable, in a file whose other Python changed too: "different" per query, never "same"."""
import pytest

pytest.importorskip("sqlglot")
pytest.importorskip("duckdb")

from fixwitness import embedded

SCHEMA = "create table orders (id int, amount int)"
FILE = '''import logging

QUERY = """{sql}"""


def run(hook):
    logging.info({msg!r})
    return hook.fetch(QUERY)
'''


def check(old, new, dialect="duckdb"):
    return embedded.check_py(FILE.format(sql=old, msg="a"), FILE.format(sql=new, msg="b"), dialect, SCHEMA, max_inputs=20)


def test_a_changed_query_is_reported():
    rec = check("select id from orders where amount > 10", "select id from orders where amount >= 10")
    assert rec["status"] == "DIFFERS", rec
    assert "QUERY" in rec["reason"] and "not how the program runs it" in rec["reason"]


def test_an_equivalent_rewrite_is_never_called_same():
    rec = check("select id from orders where amount > 10", "select id from orders where 10 < amount")
    assert rec["status"] == "UNVERIFIED", rec


def test_without_an_engine_nothing_is_said():
    assert check("select id from orders where amount > 10", "select id from orders where amount >= 10", None)["status"] == "UNVERIFIED"
