from fixwitness import pysql

OLD = '''
def task(table, start):
    sql = f"SELECT id, amount FROM {table} WHERE status = '{status}' AND d > 5"
    return sql
'''


def test_table_and_literal_placeholders_pair_up():
    new = OLD.replace("d > 5", "d > 6")
    pairs, ref = pysql.pair(OLD, new)
    assert len(pairs) == 1 and not ref
    o, n = pairs[0]
    assert "fw_t_table" in o.text and "fw_v_status" in o.text and o.placeholders["fw_t_table"] == "table"


def test_unsupported_positions_are_refused_not_guessed():
    old = 'def t(n):\n    return f"SELECT a FROM t WHERE x > {n} AND b = 1"\n'
    new = old.replace("b = 1", "b = 2")
    pairs, ref = pysql.pair(old, new)
    assert not pairs and "placeholder position" in ref[0]["reason"]


def test_changed_expression_is_refused():
    new = OLD.replace("FROM {table}", "FROM {other}")
    pairs, ref = pysql.pair(OLD, new)
    assert not pairs and "expression changed" in ref[0]["reason"]


def test_changed_binding_is_refused():
    old = 'def t():\n    tbl = "a"\n    return f"SELECT a FROM {tbl} WHERE b = 1 AND c > 1"\n'
    new = old.replace('"a"', '"b"').replace("c > 1", "c > 2")
    pairs, ref = pysql.pair(old, new)
    assert not pairs and "assigned differently" in ref[0]["reason"]


def test_call_in_expression_is_refused():
    old = 'def t():\n    return f"SELECT a FROM {get()} WHERE c > 1 AND d > 1"\n'
    pairs, ref = pysql.pair(old, old.replace("c > 1", "c > 2"))
    assert not pairs and "call" in ref[0]["reason"]


def test_fragments_inside_fstring_are_not_extracted_as_sql():
    src = 'def t(x):\n    return f"SELECT a, b, c FROM {x} WHERE q = 1 AND z > 4"\n'
    assert len(pysql.extract(src)) == 1


def test_docstrings_and_prose_are_not_sql():
    src = 'def t():\n    """Select the rows from the table and then write a long enough explanation here."""\n    return 1\n'
    assert pysql.extract(src) == []
    src2 = 'x = "please select a name from the list of long enough prose strings, ok?"\n'
    assert pysql.extract(src2) == []


def test_driver_markers_and_jinja_in_comments_are_refused():
    base = 'def t():\n    return """SELECT a, b FROM t WHERE c > 1 AND d > 1 MORE"""\n'
    for more, why in (("AND e = %s", "marker"), ("AND e = :x", "marker"), ("-- {{ ds }}", "comment"), ("/* {% if x %} */", "comment")):
        old = base.replace("MORE", more)
        pairs, ref = pysql.pair(old, old.replace("c > 1", "c > 2"))
        assert not pairs and why in ref[0]["reason"]
