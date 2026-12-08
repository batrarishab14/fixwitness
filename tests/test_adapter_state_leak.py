"""The pandas adapter is a process-wide singleton: the verdict for one comparison must not depend on earlier ones
(found by the 100-task study: the same edit gave DIFFERS after other checks and SAME in a fresh process)."""
import tempfile
import unittest
from pathlib import Path

try:
    import pandas  # noqa: F401
    from fixwitness.equiv import pandas_adapter as pa
except ImportError:  # pandas is optional
    pa = None


def _write(d, name, body):
    p = Path(d) / name
    p.write_text("import pandas as pd\n\n\ndef f(df):\n" + body)
    return str(p) + ":f"


@unittest.skipIf(pa is None, "needs pandas")
class LiteralLeak(unittest.TestCase):
    def test_literals_do_not_leak_between_comparisons(self):
        with tempfile.TemporaryDirectory() as d:
            ad = pa.PandasAdapter()
            a = _write(d, "a.py", "    return df[df['k'] == 4242]\n")
            b = _write(d, "b.py", "    return df[df['k'] == 7373]\n")
            ad.load(a, "before"); ad.load(a, "after")
            self.assertIn(4242, ad._literals)
            ad.load(b, "before"); ad.load(b, "after")
            self.assertNotIn(4242, ad._literals)
            self.assertIn(7373, ad._literals)

    def test_before_and_after_literals_are_both_kept(self):
        with tempfile.TemporaryDirectory() as d:
            ad = pa.PandasAdapter()
            a = _write(d, "a.py", "    return df[df['k'] == 1111]\n")
            b = _write(d, "b.py", "    return df[df['k'] == 2222]\n")
            ad.load(a, "before"); ad.load(b, "after")
            self.assertTrue({1111, 2222} <= set(ad._literals))


if __name__ == "__main__":
    unittest.main()
