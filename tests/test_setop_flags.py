"""A change between UNION ALL and UNION (and the INTERSECT / EXCEPT forms) is never `equivalent` unless an input
could have shown the difference."""
import pytest

pytest.importorskip("duckdb")
pytest.importorskip("sqlglot")

from fixwitness.sqlequiv import check_equivalence  # noqa: E402

CLAIMS = {"claims": {"claim_id": "integer", "claim_type": "text", "admitted": "date"}}
BRANCH = "select claim_id, min(admitted) as d from claims where claim_type = '{}' group by claim_id"


def run(old, new, schema):
    return check_equivalence(old, new, schema, "duckdb", "duckdb", literal_gate=True)


def test_union_all_to_union_across_filtered_groups_is_different():
    # the branches return the same row only when two rows differ in the filtered column alone
    old = BRANCH.format("institutional") + " union all " + BRANCH.format("professional")
    new = BRANCH.format("institutional") + " union " + BRANCH.format("professional")
    assert run(old, new, CLAIMS)["verdict"] == "different"
    assert run(new, old, CLAIMS)["verdict"] == "different"


def test_except_all_to_except_is_different():
    old = "with c as (select a from t) select a from c except all select a from c where a > 1"
    new = "with c as (select a from t) select a from c except select a from c where a > 1"
    assert run(old, new, {"t": {"a": "integer"}})["verdict"] == "different"


def test_flag_change_no_input_can_show_gets_no_answer():
    old = "select distinct a, 1 as s from t union select distinct a, 2 as s from t"
    new = "select distinct a, 1 as s from t union all select distinct a, 2 as s from t"
    record = run(old, new, {"t": {"a": "integer"}})
    assert record["verdict"] == "unverified"
    assert "ALL against DISTINCT" in record["detail"]


def test_unchanged_set_operation_is_still_equivalent():
    old = "select a from t union all select a from t"
    new = "select a from t union all select a from t where 1 = 1"
    assert run(old, new, {"t": {"a": "integer"}})["verdict"] == "equivalent"
