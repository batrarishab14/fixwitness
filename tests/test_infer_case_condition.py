import pytest
from fixwitness.standalone import infer_sql_schema

SQL = """
with d as (select id, case when icd_version = 9 then icd_code end as icd9 from diagnoses)
select id from d where substr(icd9, 1, 3) in ('410', '412') or icd9 in ('V42')
"""


@pytest.mark.needs("sqlglot")
def test_a_case_condition_column_is_not_typed_by_comparisons_on_the_result():
    schema, _ = infer_sql_schema(SQL, SQL, dialect="duckdb")
    assert schema["diagnoses"] == {"id": schema["diagnoses"]["id"], "icd_version": "integer", "icd_code": "text"}
