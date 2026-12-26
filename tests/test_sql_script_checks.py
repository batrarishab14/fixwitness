"""Scripts of SQL data checks: one changed query among several, custom ERROR() messages, strings inside arrays."""

import pytest

pytest.importorskip("duckdb")
pytest.importorskip("sqlglot")

from fixwitness import focus  # noqa: E402
from fixwitness.standalone import verify_sql  # noqa: E402

HEAD = """#fail
{{ is_unique(["id"], "d = @d") }}

#fail
{{ not_null(["id"]) }}
-- what the next query warns on

#warn
"""


def _check(old, new, **kw):
    return verify_sql(old, new, dialect="bigquery", **kw)


def test_focus_keeps_only_the_changed_query():
    tail = "SELECT COUNT(*) AS n FROM t;\n\n#warn\nSELECT a FROM u WHERE a > {};\n"
    old, new, note = focus.focus(HEAD + tail.format(1), HEAD + tail.format(2))
    assert old.endswith("a > 1") and new.endswith("a > 2")
    assert "3 unchanged" in note


@pytest.mark.parametrize("other", [
    "CREATE TEMP TABLE x AS SELECT 1;\n",           # writes: the changed query may read it
    "{% if true %}SELECT 1;{% endif %}\n",          # a tag may span statements
])
def test_focus_leaves_the_file_whole_when_it_cannot_tell(other):
    old, new = other + "SELECT a FROM x WHERE a > 1;\n", other + "SELECT a FROM x WHERE a > 2;\n"
    assert focus.focus(old, new) == (old, new, None)


def test_focus_leaves_a_macro_that_is_part_of_the_query():
    old = "{{ my_ctes() }}\nSELECT a FROM x WHERE a > 1;\n"
    new = old.replace("> 1", "> 2")
    assert focus.focus(old, new) == (old, new, None)


def test_group_by_alias_is_not_an_input_column():
    q = "SELECT a AS k, COUNT(*) AS n FROM t GROUP BY k HAVING n > {}"
    rec = _check(q.format(1), q.format(2))
    assert rec["status"] == "FAIL_DIVERGENCE"
    assert list(rec["schema"]["t"]) == ["a"]


def test_different_custom_error_messages_are_a_difference():
    q = "SELECT IF(COUNT(*) > 0, ERROR(STRING_AGG(a, ', ' ORDER BY a)), NULL) AS r FROM t WHERE a != '{}'"
    assert _check(q.format("skip"), q.format("other"))["status"] == "FAIL_DIVERGENCE"


def test_same_error_message_in_another_order_is_not_a_difference():
    q = "SELECT ERROR(STRING_AGG(a, ', ' ORDER BY {})) AS r FROM t"
    assert _check(q.format("a"), q.format("a DESC"))["status"] != "FAIL_DIVERGENCE"


def test_large_count_threshold_over_array_elements():
    q = ("WITH k AS (SELECT p.key AS name, COUNT(*) AS n FROM `events_*`, UNNEST(params) AS p "
         "WHERE _TABLE_SUFFIX = FORMAT_DATE('%Y%m%d', @day) GROUP BY name HAVING n >= {}) "
         "SELECT IF((SELECT COUNT(*) FROM k) > 0, ERROR('unexpected'), NULL)")
    rec = _check(q.format(100), q.format(500), usage_infer=True)
    assert rec["status"] == "FAIL_DIVERGENCE", rec["detail"]
    assert 'CREATE TABLE "events_*"' in rec["repro_sql"]


def test_control_character_inside_an_array_of_structs():
    q = ("SELECT r.name FROM t CROSS JOIN UNNEST(t.results) AS r WHERE r.name != ''{}")
    rec = _check(q.format(""), q.format(r" AND NOT REGEXP_CONTAINS(r.name, r'[\x00-\x1f]')"), usage_infer=True)
    assert rec["status"] == "FAIL_DIVERGENCE", rec["detail"]
