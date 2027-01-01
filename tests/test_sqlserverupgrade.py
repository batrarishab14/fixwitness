"""`upgrade sqlserver`. The tests at the end need a throwaway server in FIXWITNESS_ENGINE_URL."""
import os
from decimal import Decimal

import pytest

from fixwitness import sqlserverupgrade as s
from fixwitness import upgradehints
from fixwitness.cli import main

URL = os.environ.get("FIXWITNESS_ENGINE_URL", "")


def test_values_keep_the_digits_that_conversions_round():
    assert any(v.endswith(".003") for v in s.pool("datetime", "select 1", "tsql"))
    assert any(v.endswith(".0033333") for v in s.pool("datetime2", "select 1", "tsql"))
    assert Decimal("-1.15") in s.pool("decimal(38,2)", "select 1", "tsql")
    assert all(abs(v) < 1000 for v in s.pool("decimal(5,2)", "select 1", "tsql"))
    assert any(v.startswith("<a><b>") for v in s.pool("xml", "select d.value('(/a/b)[1]', 'int')", "tsql"))
    assert "Ashcraft" in s.pool("nvarchar(40)", "select soundex(n) from t", "tsql")


def test_listed_changes_load_and_name_the_level_they_start_at():
    assert {c.version for c in upgradehints.load("tsql")} == {(110,), (120,), (130,)}


def test_only_a_written_order_is_compared():
    pytest.importorskip("sqlglot")
    assert s.Flavor().order_shape("select a, b from t") == (None, False)
    assert s.Flavor().order_shape("select a, b from t order by 2") == (["b"], False)


def test_a_repro_writes_unicode_text_as_unicode():
    assert s._literal("é") == "N'é'"
    assert s._literal(Decimal("1E-7")) == "0.0000001"


def test_nothing_runs_for_a_changing_script_or_a_wrong_level():
    assert s.check("select getdate()", "create table t (a int)", 110, 160)["verdict"] == "unverified"
    assert s.check("select 1", "create table t (a int)", 110, 110)["verdict"] == "error"
    assert s.check("select 1", "create table t (a int)", 90, 160)["verdict"] == "error"


def test_the_command_asks_for_levels(tmp_path, capsys):
    (tmp_path / "q.sql").write_text("select a from t")
    assert main(["upgrade", "sqlserver", str(tmp_path / "q.sql")]) == 2
    assert "compatibility levels" in capsys.readouterr().err


needs_server = pytest.mark.skipif(not URL.startswith("sqlserver://"), reason="no SQL Server to test against")


@needs_server
def test_a_change_of_level_that_changes_rows_is_found():
    res = s.check("SELECT id, SOUNDEX(name) AS code FROM people ORDER BY id",
                  "CREATE TABLE people (id int identity primary key, name nvarchar(50) not null)", 100, 160, url=URL)
    assert res["status"] == "FAIL_DIVERGENCE", res
    assert "COMPATIBILITY_LEVEL" in res["repro_sql"]


@needs_server
def test_a_computed_column_is_filled_by_the_server():
    res = s.check("SELECT id, label FROM r ORDER BY id",
                  "CREATE TABLE r (id int primary key, t time(3), label AS CONVERT(varchar(30), t))", 100, 160, url=URL)
    assert res["status"] == "FAIL_DIVERGENCE", res


@needs_server
def test_no_difference_is_never_called_safe():
    res = s.check("SELECT grp, SUM(v) AS total FROM r GROUP BY grp",
                  "CREATE TABLE r (id int primary key, grp int, v int)", 110, 160, url=URL)
    assert res["verdict"] == "unverified" and "could not confirm" in res["detail"], res


def test_xml_documents_keep_sibling_elements_side_by_side():
    script = "select p.value('(/message/author)[1]', 'int'), p.value('(/message/body)[1]', 'int')"
    assert "<message><author>x</author><body>x</body></message>" == s._xml(script, "x")
