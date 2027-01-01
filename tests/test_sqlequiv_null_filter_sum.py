"""CASE-sum -> FILTER-sum with coalesce differs only when every matching amount is NULL; the generator must make that input."""
import pytest
from fixwitness import sqlequiv

SCHEMA = {"orders": {"customer_id": "integer", "status": "text", "amount": "number"}}
OLD = "select customer_id, sum(case when status = 'completed' then amount else 0 end) as c from orders group by customer_id"
NEW = "select customer_id, coalesce(sum(amount) filter (where status = 'completed'), 0) as c from orders group by customer_id"


@pytest.mark.needs("duckdb", "sqlglot")
def test_case_sum_vs_filter_sum_is_caught():
    assert sqlequiv.check_equivalence(OLD, NEW, SCHEMA)["verdict"] == "different"


def test_underscore_literal_is_kept_whole():
    assert sqlequiv.harvest_strings("select 1 from t where m = 'credit_card'")[0] == "credit_card"


@pytest.mark.needs("duckdb", "sqlglot")
def test_case_sum_vs_filter_sum_with_underscore_literal():
    old = OLD.replace("completed", "credit_card")
    new = NEW.replace("completed", "credit_card")
    assert sqlequiv.check_equivalence(old, new, SCHEMA)["verdict"] == "different"


@pytest.mark.needs("duckdb", "sqlglot")
def test_equivalent_filter_rewrite_is_not_flagged():
    new = "select customer_id, sum(amount) filter (where status = 'completed') as c from orders group by customer_id"
    old = "select customer_id, sum(case when status = 'completed' then amount end) as c from orders group by customer_id"
    assert sqlequiv.check_equivalence(old, new, SCHEMA)["verdict"] == "equivalent"
