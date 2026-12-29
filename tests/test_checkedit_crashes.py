"""check_edit when one side crashes on some generated inputs (correct pandas edits were UNVERIFIED because
the old code crashes on NULLs)."""
import tempfile
import unittest
from pathlib import Path

try:
    import pandas  # noqa: F401
    from fixwitness import checkedit
except ImportError:
    checkedit = None

OLD = "import pandas as pd\n\n\ndef f(df):\n    return df.assign(n=df['name'].apply(lambda s: len(s.strip())))\n"
NEW_OK = "import pandas as pd\n\n\ndef f(df):\n    return df.assign(n=df['name'].str.strip().str.len())\n"
OLD_OK = "import pandas as pd\n\n\ndef f(df):\n    return df[df['x'] > 0]\n"
NEW_CRASHES = "import pandas as pd\n\n\ndef f(df):\n    return df[df['x'].astype(int) > 0]\n"


@unittest.skipIf(checkedit is None, "needs pandas")
class CrashHandling(unittest.TestCase):
    def _run(self, old, new, schema):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "old.py").write_text(old)
            Path(d, "new.py").write_text(new)
            return checkedit.check_edit(str(Path(d, "new.py")) + ":f", before=str(Path(d, "old.py")), schema=schema, out_dir=None)

    def test_old_crash_that_the_new_code_survives_is_a_difference(self):
        r = self._run(OLD, NEW_OK, "name=str")
        self.assertEqual(r["status"], "DIFFERS", r)
        self.assertIn("old code raises", r["reason"])

    def test_crash_on_nulls_in_both_is_not_a_difference(self):
        r = self._run(OLD, OLD.replace("len(s.strip())", "len(s.lstrip().rstrip())"), "name=str")
        self.assertIn(r["status"], ("SAME", "UNVERIFIED"), r)   # the crashing rows are never a difference

    def test_new_crash_where_old_ran_is_a_difference(self):
        r = self._run(OLD_OK, NEW_CRASHES, "x=float")
        self.assertEqual(r["status"], "DIFFERS", r)

    def test_differs_text_says_not_to_ship(self):
        r = self._run(OLD_OK, NEW_CRASHES, "x=float")
        self.assertIn("Do not ship", checkedit.render(r))


if __name__ == "__main__":
    unittest.main()
