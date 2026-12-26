"""BigQuery: functions defined in the repository, unnamed UNNEST and array positions."""
import pytest

pytest.importorskip("duckdb")
pytest.importorskip("sqlglot")

from fixwitness.guard import translation_drops  # noqa: E402
from fixwitness.udfs import expand  # noqa: E402


def test_repository_function_is_written_out(tmp_path):
    (tmp_path / ".git").mkdir()
    fn = tmp_path / "sql" / "udf" / "twice"
    fn.mkdir(parents=True)
    (fn / "udf.sql").write_text("CREATE OR REPLACE FUNCTION udf.twice(x INT64) AS (x * 2);\n")
    sql, written = expand("SELECT udf.twice(a + 1) AS b FROM t", tmp_path / "q.sql", "bigquery")
    assert written and "* 2" in sql and "udf.twice" not in sql


def test_unknown_function_is_left_alone(tmp_path):
    (tmp_path / ".git").mkdir()
    query = "SELECT udf.other(a) AS b FROM t"
    assert expand(query, tmp_path / "q.sql", "bigquery") == (query, [])


def test_array_position_counted_from_zero_is_not_a_dropped_number():
    assert translation_drops("SELECT SPLIT(a, '/')[SAFE_OFFSET(3)] AS p FROM t", "bigquery") == []
