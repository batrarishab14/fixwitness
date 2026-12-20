"""Zero-argument upgrade mode on two fake library "versions". No network, no real pip."""
import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fixwitness import upgradecheck

SRC = str(Path(upgradecheck.__file__).resolve().parents[1])


def _fake_lib(root: Path, version: str, body: str) -> str:
    lib = root / f"lib_{version}"
    (lib / "fakelib").mkdir(parents=True, exist_ok=True)
    (lib / "fakelib" / "__init__.py").write_text(body, encoding="utf-8")
    exe = root / f"py_{version}"
    exe.write_text(f'#!/bin/sh\nPYTHONPATH="{lib}:{SRC}" exec "{sys.executable}" "$@"\n', encoding="utf-8")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    return str(exe)


class ZeroArgTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def check(self, code, old, new, **kw):
        f = self.root / "case.py"
        f.write_text(code, encoding="utf-8")
        exes = {"fakelib==1": _fake_lib(self.root, "1", old), "fakelib==2": _fake_lib(self.root, "2", new)}
        with mock.patch("fixwitness.equiv.versiondiff.ensure_env", side_effect=lambda spec: exes[spec.strip()]):
            return upgradecheck._zero_arg_upgrade("fakelib", f"{f}:run", "1", "2", "", "", None, **kw)

    def test_same_output_passes(self):
        rec = self.check("import fakelib\ndef run():\n    return [(1, 'a'), (2, 'b')]\n", "", "")
        self.assertEqual(rec["verdict"], "pass")
        self.assertEqual(rec["mode"], "zero-arg")

    def test_different_output_fails_with_replayable_counterexample(self):
        rec = self.check("import fakelib\ndef run():\n    return fakelib.X\n", "X = 1\n", "X = 2\n", replay="fixwitness upgrade ...")
        self.assertEqual(rec["verdict"], "fail")
        cx = rec["counterexample"]
        self.assertEqual((cx["before"], cx["after"]), ([[1]], [[2]]))
        self.assertIn("replay: fixwitness upgrade", upgradecheck.render(rec))

    def test_crash_after_upgrade_only_is_fail(self):
        rec = self.check("import fakelib\ndef run():\n    return fakelib.gone()\n", "def gone():\n    return 1\n", "")
        self.assertEqual(rec["verdict"], "fail")
        self.assertIn("raises AttributeError after the upgrade", rec["detail"])

    def test_crash_before_only_is_fail(self):
        rec = self.check("import fakelib\ndef run():\n    return fakelib.new()\n", "", "def new():\n    return 1\n")
        self.assertEqual(rec["verdict"], "fail")
        self.assertIn("old version only", rec["detail"])

    def test_crash_on_both_sides_is_error(self):
        rec = self.check("def run():\n    raise ValueError('boom')\n", "", "")
        self.assertEqual(rec["verdict"], "error")

    def test_warning_on_one_side_is_reported_but_verdict_unchanged(self):
        rec = self.check("import fakelib\ndef run():\n    return fakelib.f()\n",
                         "def f():\n    return 5\n",
                         "import warnings\ndef f():\n    warnings.warn('f is deprecated', DeprecationWarning)\n    return 5\n")
        self.assertEqual(rec["verdict"], "pass")
        self.assertEqual(rec["warnings"]["before"], [])
        self.assertEqual(len(rec["warnings"]["after"]), 1)
        self.assertIn("warnings only after the upgrade", rec["detail"])

    def test_return_shapes(self):
        for body, rows in [("return 7", [[7]]), ("return [1, 2]", [[1], [2]]), ("return [(1, 2), (3, 4)]", [[1, 2], [3, 4]]),
                           ("import datetime\n    return [datetime.datetime(2024, 1, 1)]", None), ("return {'a': 1}", [["a", 1]])]:
            rec = self.check(f"def run():\n    {body}\n", "", "")
            self.assertEqual(rec["verdict"], "pass", body)

    def test_is_zero_arg(self):
        f = self.root / "m.py"
        f.write_text("def a():\n    pass\ndef b(df):\n    pass\ndef c(x=1):\n    pass\n", encoding="utf-8")
        self.assertTrue(upgradecheck.is_zero_arg(f"{f}:a"))
        self.assertFalse(upgradecheck.is_zero_arg(f"{f}:b"))
        self.assertFalse(upgradecheck.is_zero_arg(f"{f}:c"))
        self.assertFalse(upgradecheck.is_zero_arg(f"{f}:missing"))
        self.assertFalse(upgradecheck.is_zero_arg(str(f)))

    def test_run_upgrade_routes_by_signature_and_leaves_frame_path_alone(self):
        f = self.root / "m.py"
        f.write_text("def a():\n    return 1\ndef b(df):\n    return df\n", encoding="utf-8")
        with mock.patch.object(upgradecheck, "_zero_arg_upgrade", return_value={"verdict": "pass"}) as z, \
                mock.patch.object(upgradecheck, "_frame_upgrade", return_value={"verdict": "pass"}) as fr:
            upgradecheck.run_upgrade("pandas", f"{f}:a", before="1", after="2")
            upgradecheck.run_upgrade("duckdb", f"{f}:a", before="1", after="2")
            self.assertEqual(z.call_count, 2)
            self.assertEqual(fr.call_count, 0)
            upgradecheck.run_upgrade("pandas", f"{f}:b", before="1", after="2")
            self.assertEqual((z.call_count, fr.call_count), (2, 1))

    def test_install_failure_is_error_not_pass(self):
        f = self.root / "m.py"
        f.write_text("def a():\n    return 1\n", encoding="utf-8")
        from fixwitness.equiv.versiondiff import VersionDiffError
        with mock.patch("fixwitness.equiv.versiondiff.ensure_env", side_effect=VersionDiffError("no wheel")):
            rec = upgradecheck.run_upgrade("pandas", f"{f}:a", before="1", after="2")
        self.assertEqual(rec["verdict"], "error")


if __name__ == "__main__":
    unittest.main()
