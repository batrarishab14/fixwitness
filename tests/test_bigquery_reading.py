"""BigQuery text that could not be read or answered, and what must still not pass."""
import pytest

pytest.importorskip("duckdb")
pytest.importorskip("sqlglot")

from fixwitness import outcolumns, standalone  # noqa: E402

SCHEMA = "CREATE TABLE t (a INTEGER, b INTEGER);"


def run(old, new, schema=None):
    return standalone.verify_sql(old, new, schema, "bigquery", max_cases=200, seed=1337)


def test_pipe_rename_is_read():
    text = "from t\n|> rename a AS x, b y\n|> where x > 1"
    assert "SELECT * RENAME (a AS x, b AS y)" in outcolumns.pipe_rename(text, "bigquery")
    assert outcolumns.pipe_rename(text, "snowflake") == text
    assert outcolumns.pipe_rename("select '|> rename a as b' as s from t", "bigquery") == "select '|> rename a as b' as s from t"


def test_a_change_inside_a_pipe_rename_is_a_difference():
    old = "from t |> rename a as x |> select x"
    assert run(old, "from t |> rename a as y |> select y as x", SCHEMA)["status"] == "PASS"
    assert run(old, "from t |> rename b as x |> select x", SCHEMA)["status"] == "FAIL_DIVERGENCE"


HELPER = "create temp function f(s string) returns string language js as '''\n  // {url}\n  return s;\n''';\n"


def test_a_comment_line_in_a_javascript_body_is_not_a_change():
    query = "select f(json_value(p, '$.a')) as v from t"
    rec = run(HELPER.format(url="old link") + query, HELPER.format(url="new link") + query)
    assert rec["status"] == "PASS" and "comments" in rec["detail"]


@pytest.mark.parametrize("old,new", [
    ("return s;", "return s + '1';"),
    ("return '//a';", "return '//b';"),
    ("return `\\n//a`;", "return `\\n//b`;"),
    ("/*\\n// */ return 1;", "/*\\n// */ return 2;"),
    ("return 'x\\\\\\n//a';", "return 'x\\\\\\n//b';"),
    ("var t = `\\n//a`;\\nreturn t;", "var t = `\\n//b`;\\nreturn t;"),
])
def test_a_change_to_javascript_code_is_not_read_as_a_comment(old, new):
    body = "create temp function f(s string) returns string language js as r'''\n{}\n''';\nselect f(a) as v from t"
    assert not outcolumns.only_layout_changed(body.format(old.replace("\\n", "\n")), body.format(new.replace("\\n", "\n")),
                                              "bigquery")


def test_renamed_columns_beside_a_helper_function_are_a_difference():
    old = HELPER.format(url="u") + "select f(s) as total, a / b as pct from t"
    rec = run(old, old.replace("as total", "as total_all"))
    assert rec["status"] == "FAIL_DIVERGENCE" and "total_all" in rec["detail"]

