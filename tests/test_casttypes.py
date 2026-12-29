import subprocess
import sys

import pytest

pytest.importorskip("duckdb")
pytest.importorskip("sqlglot")

from fixwitness import standalone  # noqa: E402

OLD = "select id, merged_ids from t"
NEW = "select id, cast(merged_ids as varchar) as merged_ids from t"


def check(old, new, schema=None):
    return standalone.verify_sql(old, new, schema_text=schema)


def test_new_cast_on_a_guessed_column_is_not_equivalent():
    rec = check(OLD, NEW)
    assert rec["status"] == "UNSURE", rec
    assert "t.merged_ids" in rec["detail"]


def test_stated_type_keeps_equivalent():
    rec = check(OLD, NEW, "create table t(id int, merged_ids text);")
    assert rec["status"] == "PASS", rec


def test_column_the_query_uses_as_text_keeps_equivalent():
    rec = check(OLD + " where merged_ids like 'a%'", NEW + " where merged_ids like 'a%'")
    assert rec["status"] == "PASS", rec


def test_the_module_loads_without_sqlglot():
    code = "import sys; sys.modules['sqlglot'] = None; import fixwitness.standalone"
    subprocess.run([sys.executable, "-c", code], check=True)
