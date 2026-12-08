import pathlib

import duckdb
import pytest

HERE = pathlib.Path(__file__).parent

CASES = [
    ("https://www.example.com/a/b?x=1", "example.com"),
    ("http://example.com", "example.com"),
    ("example.com/path", "example.com"),
    ("www.example.com", "example.com"),
    ("https://example.com?x=1", "example.com?x=1"),
    ("https://sub.example.co.uk:8080/x", "sub.example.co.uk:8080"),
    ("/relative/path", ""),
    ("", ""),
    (None, None),
]


def run(sql_name, urls):
    con = duckdb.connect()
    con.execute((HERE / "schema.sql").read_text())
    for i, url in enumerate(urls, start=1):
        con.execute("insert into events values (?, NULL, ?, NULL, NULL)", [i, url])
    return con.execute((HERE / sql_name).read_text()).fetchall()


def test_host_extraction():
    urls = [u for u, _ in CASES]
    rows = run("new.sql", urls)
    assert [r[1] for r in rows] == [h for _, h in CASES]
    assert [r[0] for r in rows] == list(range(1, len(CASES) + 1))


@pytest.mark.parametrize("url, host", CASES)
def test_single_url(url, host):
    assert run("new.sql", [url]) == [(1, host)]


def test_matches_old_query_on_normal_urls():
    urls = [u for u, _ in CASES[:6]]
    assert run("new.sql", urls) == run("old.sql", urls)
