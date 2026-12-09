"""dbt project settings without dbt installed: the package's models folder for integration_tests/, and seed CSVs as sample tables.

Regression for the realrepo shard 3 result: every candidate was "file not found: integration_tests/models"."""
from pathlib import Path

from fixwitness.changes import dbt_item_overrides


def _package(tmp_path: Path) -> tuple[Path, Path]:
    pkg = tmp_path / "dbt_pkg"
    (pkg / "models").mkdir(parents=True)
    (pkg / "dbt_project.yml").write_text("name: pkg\n")
    it = pkg / "integration_tests"
    (it / "seeds").mkdir(parents=True)
    (it / "dbt_project.yml").write_text("name: it\n")
    (it / "seeds" / "orders.csv").write_text("id\n1\n")
    (it / "seeds" / "customers.csv").write_text("id\n1\n")
    return pkg, it


def test_dbt_available_compiles_the_project_as_before(tmp_path):
    _, it = _package(tmp_path)
    assert dbt_item_overrides(it, True, False, ["models"]) == {"path": str(it)}


def test_integration_tests_without_dbt_uses_the_package_models_folder(tmp_path):
    pkg, it = _package(tmp_path)
    out = dbt_item_overrides(it, False, True, ["models"])
    assert out["path"] == str(pkg / "models")


def test_seed_csvs_become_sample_tables_when_no_dbt_and_no_table_flag(tmp_path):
    _, it = _package(tmp_path)
    out = dbt_item_overrides(it, False, False, ["models"])
    assert out["tables"] == {"customers": str(it / "seeds" / "customers.csv"), "orders": str(it / "seeds" / "orders.csv")}


def test_an_explicit_table_flag_wins_over_seeds(tmp_path):
    _, it = _package(tmp_path)
    assert "tables" not in dbt_item_overrides(it, False, True, ["models"])


def test_a_plain_project_without_seeds_has_no_tables(tmp_path):
    proj = tmp_path / "proj"
    (proj / "models").mkdir(parents=True)
    (proj / "dbt_project.yml").write_text("name: proj\n")
    out = dbt_item_overrides(proj, False, False, ["models"])
    assert out == {"path": str(proj / "models")}
