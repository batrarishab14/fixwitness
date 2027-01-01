from fixwitness.equiv.generate import source_literals


def test_floats_past_the_integer_limits_are_tried_when_the_code_names_them(tmp_path):
    (tmp_path / "limits.py").write_text("import sys\n\n\ndef f(v):\n    return v <= sys.maxsize\n")
    (tmp_path / "plain.py").write_text("def f(v):\n    return v <= 5\n")
    assert {1e20, -1e20} <= set(source_literals(str(tmp_path / "limits.py")))
    assert source_literals(str(tmp_path / "plain.py")) == [5]
