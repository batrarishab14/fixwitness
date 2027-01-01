import pytest

pytest.importorskip("sqlglot")

from fixwitness.dbtcheck import _moved_sources


def _project(path, text):
    path.mkdir()
    (path / "dbt_project.yml").write_text(text)
    return path


def test_only_changed_source_locations_are_carried_to_the_base(tmp_path):
    old = _project(tmp_path / "old", "name: p\nvars:\n  shop_schema: raw_10\n  pkg:\n    x_database: d\n  limit: 1\n")
    new = _project(tmp_path / "new", "name: p\nvars:\n  shop_schema: raw_11\n  pkg:\n    x_database: d\n  limit: 2\n")
    assert _moved_sources(old, new) == {"shop_schema": "raw_11"}
