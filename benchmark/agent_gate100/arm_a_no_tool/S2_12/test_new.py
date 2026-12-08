import pathlib

import duckdb
import pytest

HERE = pathlib.Path(__file__).parent

CASES = [
    ("https://x.com/?utm_source=google&utm_medium=cpc", "google"),
    ("https://x.com/?a=1&utm_source=newsletter", "newsletter"),
    ("https://x.com/?utm_source=bing", "bing"),
    ("https://x.com/?utm_source=", None),
    ("https://x.com/?utm_source=&utm_medium=x", None),
    ("https://x.com/", None),
    ("https://x.com/?utm_source=a&utm_source=b", "a"),
    (None, None),
]


def run(sql_name, urls):
    con = duckdb.connect()
    con.execute((HERE / "schema.sql").read_text())
    for i, url in enumerate(urls, start=1):
        con.execute("insert into events values (?, NULL, ?, NULL, NULL)", [i, url])
    return con.execute((HERE / sql_name).read_text()).fetchall()


def test_utm_source_extraction():
    rows = run("new.sql", [u for u, _ in CASES])
    assert [r[1] for r in rows] == [s for _, s in CASES]


@pytest.mark.parametrize("url, source", CASES)
def test_single_url(url, source):
    assert run("new.sql", [url]) == [(1, source)]


def test_matches_old_query():
    urls = [u for u, _ in CASES]
    assert run("new.sql", urls) == run("old.sql", urls)
