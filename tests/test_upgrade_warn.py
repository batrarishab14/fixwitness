"""Tests for opt-in strict_warnings / warn verdict in fixwitness upgrade."""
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


class UpgradeWarnTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def _run_fake(self, code, old, new, *, strict_warnings=False):
        f = self.root / "case.py"
        f.write_text(code, encoding="utf-8")
        exes = {"fakelib==1": _fake_lib(self.root, "1", old), "fakelib==2": _fake_lib(self.root, "2", new)}
        with mock.patch("fixwitness.equiv.versiondiff.ensure_env", side_effect=lambda spec: exes[spec.strip()]):
            return upgradecheck._zero_arg_upgrade(
                "fakelib", f"{f}:run", "1", "2", "", "", None, strict_warnings=strict_warnings
            )

    def test_strict_off_keeps_pass_and_exit_0(self):
        rec = self._run_fake(
            "import fakelib\ndef run():\n    return fakelib.f()\n",
            "def f():\n    return 1\n",
            "import warnings\ndef f():\n    warnings.warn('old', FutureWarning)\n    return 1\n",
            strict_warnings=False,
        )
        self.assertEqual(rec["verdict"], "pass")
        self.assertEqual(upgradecheck.EXIT[rec["verdict"]], 0)

    def test_strict_on_future_warning_gives_warn_exit_3_and_render(self):
        rec = self._run_fake(
            "import fakelib\ndef run():\n    return fakelib.f()\n",
            "def f():\n    return 1\n",
            "import warnings\ndef f():\n    warnings.warn('old', FutureWarning)\n    return 1\n",
            strict_warnings=True,
        )
        self.assertEqual(rec["verdict"], "warn")
        self.assertEqual(upgradecheck.EXIT[rec["verdict"]], 3)
        txt = upgradecheck.render(rec)
        self.assertIn("fixwitness upgrade fakelib: WARN", txt)
        self.assertIn("FutureWarning: old", txt)
        self.assertIn("The output is identical on the generated inputs today; the new version warns that this code stops working in a later release.", txt)
        self.assertNotIn("proof", txt.lower())

    def test_user_warning_only_stays_pass(self):
        rec = self._run_fake(
            "import fakelib\ndef run():\n    return fakelib.f()\n",
            "def f():\n    return 1\n",
            "import warnings\ndef f():\n    warnings.warn('notice', UserWarning)\n    return 1\n",
            strict_warnings=True,
        )
        self.assertEqual(rec["verdict"], "pass")

    def test_warning_on_both_sides_stays_pass(self):
        w = "import warnings\ndef f():\n    warnings.warn('same', DeprecationWarning)\n    return 1\n"
        rec = self._run_fake("import fakelib\ndef run():\n    return fakelib.f()\n", w, w, strict_warnings=True)
        self.assertEqual(rec["verdict"], "pass")

    def test_value_diff_stays_fail_with_strict_on(self):
        rec = self._run_fake("import fakelib\ndef run():\n    return fakelib.X\n", "X = 1\n", "X = 2\n", strict_warnings=True)
        self.assertEqual(rec["verdict"], "fail")

    def test_frame_and_sql_paths_do_not_raise_with_strict_on(self):
        f = self.root / "m.py"
        f.write_text("def b(df):\n    return df\n", encoding="utf-8")
        with mock.patch.object(upgradecheck, "_frame_upgrade", return_value={"format": upgradecheck.FORMAT, "kind": "pandas", "verdict": "pass", "detail": "ok"}) as fr:
            rec = upgradecheck.run_upgrade("pandas", f"{f}:b", before="1", after="2", strict_warnings=True)
            self.assertEqual(rec["verdict"], "pass")
            self.assertEqual(fr.call_count, 1)
        sql = self.root / "q.sql"
        sql.write_text("SELECT 1", encoding="utf-8")
        with mock.patch.object(upgradecheck, "_sql_upgrade", return_value={"format": upgradecheck.FORMAT, "kind": "duckdb", "verdict": "pass", "detail": "ok"}) as sq:
            rec = upgradecheck.run_upgrade("duckdb", str(sql), before="1", after="2", strict_warnings=True)
            self.assertEqual(rec["verdict"], "pass")
            self.assertEqual(sq.call_count, 1)
