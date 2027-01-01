"""Packages fetched with git when `dbt deps` fails, the rows of a changed test, and missing-column messages."""
from pathlib import Path
from unittest import mock

import pytest
pytest.importorskip("sqlglot")

from fixwitness import dbtcheck, dbtimpact, depsfallback
from fixwitness.equiv import engine


def test_moved_packages_are_looked_up_at_their_new_address():
    assert depsfallback._candidates("calogica/dbt_date") == ["https://github.com/godatadriven/dbt-date.git"]


def _project(tmp_path: Path) -> Path:
    (tmp_path / "packages.yml").write_text("packages:\n  - package: org/pkg\n    version: 1.0.0\n")
    (tmp_path / "package-lock.yml").write_text("committed\n")
    return tmp_path


def test_failed_deps_fetches_with_git_and_keeps_the_lock_file(tmp_path):
    project = _project(tmp_path)

    def vendor(p, cache):
        (p / "dbt_packages").mkdir()
        (p / "package-lock.yml").write_text("replaced\n")

    with mock.patch.object(dbtcheck, "_run", side_effect=dbtcheck.CheckError("dbt deps failed")), \
            mock.patch.object(depsfallback, "vendor", vendor):
        dbtcheck._install_packages(project, "dbt", {}, 60)
    assert (project / "dbt_packages").is_dir()
    assert (project / "package-lock.yml").read_text() == "committed\n"


def test_failed_fetch_reports_both_errors_and_leaves_no_partial_packages(tmp_path):
    project = _project(tmp_path)
    with mock.patch.object(dbtcheck, "_run", side_effect=dbtcheck.CheckError("dbt deps failed")), \
            mock.patch.object(depsfallback, "vendor", side_effect=depsfallback.DepsError("no tag")):
        with pytest.raises(dbtcheck.CheckError, match="(?s)dbt deps failed.*no tag"):
            dbtcheck._install_packages(project, "dbt", {}, 60)
    assert not (project / "dbt_packages").exists()


def test_the_test_query_is_taken_back_out_of_the_count():
    body = "select * from t where x is null"
    assert dbtimpact._test_rows(dbtimpact._count_over("count(*)", body)) == body


@pytest.mark.parametrize("error, column", [
    ("KeyError: 'ds'", "ds"),
    ("KeyError: 'Column not found: ds'", "ds"),
    ('ColumnNotFoundError: unable to find column "ds"; valid columns: ["a"]', "ds"),
])
def test_missing_column_is_read_from_the_error(error, column):
    found = engine._MISSING_KEY.search(f"the old code crashed on all 9 generated inputs ({error})")
    assert found and found.group(1) == column
