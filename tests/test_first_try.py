"""Two things that stop a first try on a public dbt project."""

import pytest
pytest.importorskip("sqlglot")

from fixwitness import dbtcheck
from fixwitness.discover import query_tables


def test_words_in_a_jinja_comment_are_not_tables():
    sql = "{#- we would select from the table here -#}\nselect * from {{ ref('raw_orders') }}"
    assert query_tables(sql) == ["raw_orders"]


def test_a_missing_profile_says_what_to_save(tmp_path):
    (tmp_path / "dbt_project.yml").write_text("name: shop\nprofile: 'jaffle_shop'\n", encoding="utf-8")
    error = dbtcheck.CheckError("dbt compile failed")
    with pytest.raises(dbtcheck.CheckError, match="profile named jaffle_shop"):
        dbtcheck._explain_missing_profile(tmp_path, "Invalid value for '--profiles-dir'", error)
    dbtcheck._explain_missing_profile(tmp_path, "Compilation Error in model orders", error)
