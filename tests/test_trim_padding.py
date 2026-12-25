"""A dropped or added trim() must not read as equivalent: the two differ only on the compared text with spaces around it
(found on the latent-change set, case L11)."""
from __future__ import annotations

import pytest

pytest.importorskip("duckdb")
pytest.importorskip("sqlglot")

from fixwitness import sqlequiv  # noqa: E402

SCHEMA = "create table orders (order_id bigint primary key, status varchar)"
TRIMMED = "select order_id from orders where trim(status) = 'completed'"
PLAIN = "select order_id from orders where status = 'completed'"


@pytest.mark.parametrize("old,new", [(TRIMMED, PLAIN), (PLAIN, TRIMMED),
                                     (TRIMMED.replace("trim(", "rtrim("), PLAIN),
                                     (TRIMMED.replace("trim(", "ltrim("), PLAIN)])
def test_a_changed_trim_is_a_difference(old, new):
    res = sqlequiv.check_equivalence(old, new, sqlequiv.parse_schema(SCHEMA, "duckdb"))
    assert res["verdict"] == "different", res


def test_padded_values_are_only_added_when_trim_use_differs():
    assert " completed" in sqlequiv.harvest_strings(TRIMMED, PLAIN)
    for pair in ((PLAIN, PLAIN), (TRIMMED, TRIMMED)):
        assert " completed" not in sqlequiv.harvest_strings(*pair)
