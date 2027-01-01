import pytest


def test_two_spellings_of_a_column_are_one_column():
    pytest.importorskip("sqlglot")
    from fixwitness.standalone import infer_sql_schema

    schema, _ = infer_sql_schema("SELECT MAX(CASE WHEN itemid = 1 THEN valuenum END) AS a FROM t WHERE ITEMID IN (1, 2)",
                                 dialect="bigquery")
    assert len(schema["t"]) == len({c.lower() for c in schema["t"]}) == 2


def test_a_python_verify_names_the_old_file(tmp_path):
    from fixwitness.equiv.engine import summary_text, verify_change

    (tmp_path / "old.py").write_text("def f(x: int):\n    return x + 1\n")
    (tmp_path / "new.py").write_text("def f(x: int):\n    return x + 2\n")
    res = verify_change(f"{tmp_path / 'new.py'}:f", None, f"{tmp_path / 'old.py'}:f", None, None, 3, False, None)
    head = summary_text(res).splitlines()[0]
    assert "old.py" in head and "None" not in head, head
