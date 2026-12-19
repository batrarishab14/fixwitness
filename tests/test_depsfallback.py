"""dbt packages from GitHub when hub.getdbt.com cannot be reached."""
from pathlib import Path

import pytest

from fixwitness import depsfallback as d


@pytest.mark.parametrize("version,spec,ok", [
    ((0, 4, 11), [">=0.4.0", "<0.5.0"], True),
    ((0, 5, 0), [">=0.4.0", "<0.5.0"], False),
    ((1, 1, 1), "1.1.1", True),
    ((1, 1, 2), "1.1.1", False),
    ((1, 3, 0), [">=1.0.0", "<2.0.0"], True),
])
def test_version_ranges(version, spec, ok):
    assert d._satisfies(d._pad(version), spec) is ok


def test_tag_parsing():
    assert d._ver("v1.2.3") == (1, 2, 3)
    assert d._ver("1.2") == (1, 2)
    assert d._ver("main") is None


def test_candidates_cover_the_usual_repository_names():
    urls = d._candidates("dbt-labs/dbt_utils")
    assert "https://github.com/dbt-labs/dbt-utils.git" in urls
    assert "https://github.com/fivetran/dbt_fivetran_utils.git" in d._candidates("fivetran/fivetran_utils")


def test_local_packages_are_linked_and_lock_matches_folders(tmp_path):
    root = tmp_path / "pkg"
    (root / "it").mkdir(parents=True)
    (root / "dbt_project.yml").write_text("name: pkg\n")
    (root / "it" / "dbt_project.yml").write_text("name: it\n")
    (root / "it" / "packages.yml").write_text("packages:\n  - local: ../\n")
    done = d.vendor(root / "it")
    assert done == ["pkg: linked ../"]
    assert (root / "it" / "dbt_packages" / "pkg").is_symlink()
    assert "dbt_packages/pkg" in (root / "it" / "package-lock.yml").read_text()


def test_unknown_hub_package_raises(monkeypatch, tmp_path):
    (tmp_path / "dbt_project.yml").write_text("name: p\n")
    (tmp_path / "packages.yml").write_text("packages:\n  - package: nobody/nothing\n    version: 1.0.0\n")
    monkeypatch.setattr(d, "_tags", lambda url: (_ for _ in ()).throw(d.DepsError("no repo")))
    with pytest.raises(d.DepsError):
        d.vendor(tmp_path)


def test_no_comparable_input_row_is_not_a_fail():
    from fixwitness import report
    src = Path(report.__file__).read_text()
    assert "not decided: no generated input could be compared" in src
