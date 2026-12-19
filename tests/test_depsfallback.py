"""dbt packages from GitHub when hub.getdbt.com cannot be reached."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fixwitness import depsfallback as d


class VersionTests(unittest.TestCase):
    def test_version_ranges(self):
        cases = [((0, 4, 11), [">=0.4.0", "<0.5.0"], True), ((0, 5, 0), [">=0.4.0", "<0.5.0"], False),
                 ((1, 1, 1), "1.1.1", True), ((1, 1, 2), "1.1.1", False), ((1, 3, 0), [">=1.0.0", "<2.0.0"], True)]
        for version, spec, ok in cases:
            with self.subTest(version=version, spec=spec):
                self.assertIs(d._satisfies(d._pad(version), spec), ok)

    def test_tag_parsing(self):
        self.assertEqual(d._ver("v1.2.3"), (1, 2, 3))
        self.assertEqual(d._ver("1.2"), (1, 2))
        self.assertIsNone(d._ver("main"))

    def test_candidates_cover_the_usual_repository_names(self):
        self.assertIn("https://github.com/dbt-labs/dbt-utils.git", d._candidates("dbt-labs/dbt_utils"))
        self.assertIn("https://github.com/fivetran/dbt_fivetran_utils.git", d._candidates("fivetran/fivetran_utils"))


try:
    import yaml  # noqa: F401
except ModuleNotFoundError:
    yaml = None


@unittest.skipIf(yaml is None, "PyYAML (installed with dbt-core) is needed")
class VendorTests(unittest.TestCase):
    def test_local_packages_are_linked_and_lock_matches_folders(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t) / "pkg"
            (root / "it").mkdir(parents=True)
            (root / "dbt_project.yml").write_text("name: pkg\n")
            (root / "it" / "dbt_project.yml").write_text("name: it\n")
            (root / "it" / "packages.yml").write_text("packages:\n  - local: ../\n")
            self.assertEqual(d.vendor(root / "it"), ["pkg: linked ../"])
            self.assertTrue((root / "it" / "dbt_packages" / "pkg").is_symlink())
            self.assertIn("dbt_packages/pkg", (root / "it" / "package-lock.yml").read_text())

    def test_unknown_hub_package_raises(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            (root / "dbt_project.yml").write_text("name: p\n")
            (root / "packages.yml").write_text("packages:\n  - package: nobody/nothing\n    version: 1.0.0\n")
            with mock.patch.object(d, "_tags", side_effect=d.DepsError("no repo")):
                with self.assertRaises(d.DepsError):
                    d.vendor(root)


if __name__ == "__main__":
    unittest.main()
