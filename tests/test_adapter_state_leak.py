"""The pandas/Polars adapters are process-wide singletons: the verdict for one comparison must not depend on earlier ones
(found by the 100-task study: the same edit gave DIFFERS after other checks and SAME in a fresh process)."""
import pytest
pytest.importorskip("pandas")
from fixwitness.equiv import pandas_adapter as pa
from fixwitness.equiv.types import Table  # noqa: F401


def _write(tmp_path, name, body):
    p = tmp_path / name
    p.write_text("import pandas as pd\n\n\ndef f(df):\n" + body)
    return str(p) + ":f"


def test_literals_do_not_leak_between_comparisons(tmp_path):
    ad = pa.PandasAdapter()
    a = _write(tmp_path, "a.py", "    return df[df['k'] == 4242]\n")
    b = _write(tmp_path, "b.py", "    return df[df['k'] == 7373]\n")
    ad.load(a, "before"); ad.load(a, "after")
    assert 4242 in ad._literals
    ad.load(b, "before"); ad.load(b, "after")
    assert 4242 not in ad._literals
    assert 7373 in ad._literals


def test_before_and_after_literals_are_both_kept(tmp_path):
    ad = pa.PandasAdapter()
    a = _write(tmp_path, "a.py", "    return df[df['k'] == 1111]\n")
    b = _write(tmp_path, "b.py", "    return df[df['k'] == 2222]\n")
    ad.load(a, "before"); ad.load(b, "after")
    assert {1111, 2222} <= set(ad._literals)
