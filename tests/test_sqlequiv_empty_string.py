"""The generated text pool has an empty string, and a counterexample shows it differently from NULL."""
import pytest
from fixwitness import sqlequiv

SCHEMA = {"t": {"id": "integer", "tname": "text"}}


@pytest.mark.needs("duckdb", "sqlglot")
def test_oracle_empty_string_is_caught():
    r = sqlequiv.check_equivalence("select id from t where nullif(tname, '') is null", "select id from t where tname is null", SCHEMA)
    assert r["verdict"] == "different"


@pytest.mark.needs("duckdb", "sqlglot")
def test_correct_rewrite_is_not_flagged():
    r = sqlequiv.check_equivalence("select id from t where nullif(tname, '') is null",
                                   "select id from t where tname is null or tname = ''", SCHEMA)
    assert r["verdict"] == "equivalent"


def test_csv_keeps_empty_string_and_null_apart():
    out = sqlequiv._csv({"a": "text", "b": "text"}, [{"a": "", "b": None}]).decode()
    assert out.splitlines()[1] == '"",'
