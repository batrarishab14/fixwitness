import os

import duckdb

HERE = os.path.dirname(os.path.abspath(__file__))


def _run(fixture_sql):
    con = duckdb.connect()
    con.execute(open(os.path.join(HERE, "schema.sql")).read())
    con.execute(fixture_sql)
    rows = con.execute(open(os.path.join(HERE, "new.sql")).read()).fetchall()
    con.close()
    return sorted(rows, key=repr)


def test_percentages_rounded_to_one_decimal():
    fixture = """
        insert into t values (1, 4), (1, 3), (0, 5), (5, 5);
    """
    expected = sorted(
        [
            (1, 4, 25.0),
            (1, 3, 33.3),
            (0, 5, 0.0),
            (5, 5, 100.0),
        ],
        key=repr,
    )
    assert _run(fixture) == expected


def test_null_part_gives_null_pct():
    fixture = "insert into t values (NULL, 8);"
    assert _run(fixture) == [(None, 8, None)]
