"""Two spellings of one query are the same without running it, even where its result has no fixed order."""
import pytest

from fixwitness.dbtimpact import _statement_tokens

pytest.importorskip("sqlglot")

BASE = "select a.id, sum(b.x) over (order by a.d) as total from a left join b on a.id = b.id"


@pytest.mark.parametrize("edited", [
    BASE.replace("left join", "left outer join"),
    BASE.replace("left join", "LEFT OUTER JOIN"),
    BASE.replace(" from ", "\n-- the join\nfrom "),
])
def test_same_statement(edited):
    assert _statement_tokens(edited, "duckdb") == _statement_tokens(BASE, "duckdb")


@pytest.mark.parametrize("edited", [
    BASE.replace("left join", "join"),
    BASE.replace("left join", "full outer join"),
    BASE.replace("order by a.d", "order by a.d desc"),
    BASE.replace("a.id = b.id", "a.id = b.ID_"),
    BASE.replace("select", "select /*! distinct */"),
])
def test_different_statement(edited):
    assert _statement_tokens(edited, "duckdb") != _statement_tokens(BASE, "duckdb")


def test_string_contents_are_kept():
    assert _statement_tokens("select 'left outer join'", "duckdb") != _statement_tokens("select 'left join'", "duckdb")
