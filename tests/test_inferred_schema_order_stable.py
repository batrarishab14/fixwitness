"""The inferred schema must not depend on PYTHONHASHSEED (it decided verdicts on a dbt pair)."""
import pytest
import json
import os
import subprocess
import sys

SQL_OLD = "select b.z, a.y, a.x, c.q from t_b b join t_a a on a.x = b.z left join t_c c on c.q = a.y where a.x > 1"
SQL_NEW = "select b.z, a.y, a.x, c.q from t_b b join t_a a on a.x = b.z left join t_c c on c.q = a.y where a.x > 2"

CODE = (
    "import json,sys\n"
    "from fixwitness.standalone import infer_sql_schema\n"
    "s,_=infer_sql_schema(sys.argv[1], sys.argv[2])\n"
    "print(json.dumps([[t,list(c)] for t,c in s.items()]))\n"
)


def _run(seed):
    env = dict(os.environ, PYTHONHASHSEED=str(seed))
    out = subprocess.run([sys.executable, "-c", CODE, SQL_OLD, SQL_NEW], env=env,
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)


@pytest.mark.needs("sqlglot")
def test_inferred_schema_order_is_sorted_and_seed_independent():
    runs = [_run(s) for s in (0, 1, 7)]
    assert runs[0] == runs[1] == runs[2]
    tables = [t for t, _ in runs[0]]
    assert tables == sorted(tables)
    for _, cols in runs[0]:
        assert cols == sorted(cols)
