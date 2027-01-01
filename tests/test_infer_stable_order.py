"""The inferred schema decides which inputs are generated, so it must not depend on PYTHONHASHSEED."""
import pytest
import os
import subprocess
import sys

SCRIPT = """
from fixwitness.standalone import infer_sql_schema
sql = '''with d as (select hadm_id, icd_code, icd_version from diagnoses)
select a.subject_id, g.age, d.icd_code from admissions a
left join d on a.hadm_id = d.hadm_id left join age g on g.hadm_id = a.hadm_id
where g.age < 50 and d.icd_version = 9'''
print([(t, list(c.items())) for t, c in infer_sql_schema(sql, sql, dialect="duckdb")[0].items()])
"""


@pytest.mark.needs("sqlglot")
def test_inferred_schema_order_is_the_same_under_every_hash_seed():
    seen = {subprocess.run([sys.executable, "-c", SCRIPT], capture_output=True, text=True, check=True,
                           env={**os.environ, "PYTHONHASHSEED": str(seed)}).stdout for seed in range(5)}
    assert len(seen) == 1, seen
