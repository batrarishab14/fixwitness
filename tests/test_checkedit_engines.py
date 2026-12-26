"""check_edit / check_edits use the same gates and engines as `verify`: never SAME where verify has no verdict."""
import importlib.util
import subprocess
import textwrap

import pytest

from fixwitness import checkedit, checkedits, sparkrun

pytest.importorskip("sqlglot")
pytest.importorskip("duckdb")


def _pg():
    try:
        from fixwitness import pglocal
        import psycopg  # noqa: F401
        pglocal.find_bin()
        return True
    except Exception:
        return False


needs_pg = pytest.mark.skipif(not _pg(), reason="no local Postgres")
needs_spark = pytest.mark.skipif(sparkrun.unavailable_reason() is not None, reason="no local Spark")


def _repo(d, files):
    for name, text in files.items():
        (d / name).write_text(text)
    for args in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "base"]):
        subprocess.run(["git", "-C", str(d), "-c", "user.email=t@t", "-c", "user.name=t", *args], check=True, capture_output=True)


SCHEMA = "create table t (id int, name text);\n"
COLLECT = ("select id, collect_list(name) n from t group by id", "select id, array_agg(name) n from t group by id")


@pytest.mark.parametrize("dialect", ["databricks", "spark"])
def test_engine_dialect_without_the_engine_is_unverified_never_duckdb(tmp_path, monkeypatch, dialect):
    monkeypatch.setattr(sparkrun, "unavailable_reason", lambda: "no Java found")
    _repo(tmp_path, {"schema.sql": SCHEMA, "q.sql": COLLECT[0]})
    (tmp_path / "q.sql").write_text(COLLECT[1])
    res = checkedit.check_edit(str(tmp_path / "q.sql"), dialect=dialect, out_dir=None)
    assert res["status"] == "UNVERIFIED" and "Spark" in res["reason"] and "pyspark" in res["fix"]
    many = checkedits.check_edits(root=str(tmp_path), dialect=dialect, out_dir=None)
    assert many["status"] == "UNVERIFIED"


def test_postgres_without_the_engine_is_unverified(tmp_path, monkeypatch):
    from fixwitness import pglocal

    def gone():
        raise pglocal.Unavailable("no local Postgres found")
    monkeypatch.setattr(pglocal, "find_bin", gone)
    _repo(tmp_path, {"schema.sql": SCHEMA, "q.sql": "select id from t"})
    (tmp_path / "q.sql").write_text("select t.id from t")
    res = checkedit.check_edit(str(tmp_path / "q.sql"), dialect="postgresql", out_dir=None)
    assert res["status"] == "UNVERIFIED" and "Postgres" in res["reason"]


@pytest.mark.parametrize("dialect,old,new", [
    (None, "select id, id / 2 as h from t", "select id, id // 2 as h from t"),
    ("redshift", "select id, id / 2 as h from t", "select id, cast(id / 2 as int) as h from t"),
    ("trino", "select id from t", "select t.id from t"),
])
def test_where_verify_has_no_verdict_check_edit_has_none(tmp_path, dialect, old, new):
    from fixwitness.standalone import verify_sql
    assert verify_sql(old, new, SCHEMA, dialect)["status"] != "PASS"
    _repo(tmp_path, {"schema.sql": SCHEMA, "q.sql": old})
    (tmp_path / "q.sql").write_text(new)
    assert checkedit.check_edit(str(tmp_path / "q.sql"), dialect=dialect, out_dir=None)["status"] != "SAME"
    assert checkedits.check_edits(root=str(tmp_path), dialect=dialect, out_dir=None)["status"] != "SAME"


def test_multi_table_without_a_schema_says_types_were_guessed(tmp_path):
    _repo(tmp_path, {"q.sql": "select a.id from a join b on a.id = b.id where b.n > 3"})
    (tmp_path / "q.sql").write_text("select a.id from a join b on a.id = b.id where b.n >= 3")
    res = checkedit.check_edit(str(tmp_path / "q.sql"), out_dir=None)
    assert res["status"] == "DIFFERS" and res["schema_note"].startswith("schema GUESSED")


def test_a_second_statement_is_not_ignored_downstream(tmp_path):
    _repo(tmp_path, {"schema.sql": SCHEMA, "base.sql": "select id from t", "top.sql": "select id from base"})
    (tmp_path / "top.sql").write_text("select id from base; delete from t")
    res = checkedits.check_edits(root=str(tmp_path), out_dir=None)
    assert res["status"] == "UNVERIFIED"


def test_spaces_inside_a_string_are_not_identical(tmp_path):
    _repo(tmp_path, {"schema.sql": SCHEMA, "q.sql": "select id from t where name = 'a  b'"})
    (tmp_path / "q.sql").write_text("select id from t where name = 'a b'")
    assert checkedits.check_edits(root=str(tmp_path), out_dir=None)["status"] != "SAME"


@needs_pg
def test_postgres_runs_on_postgres_and_has_no_replay(tmp_path):
    _repo(tmp_path, {"schema.sql": "create table t (id int, n int);\n", "q.sql": "select id, n / 2 h from t"})
    (tmp_path / "q.sql").write_text("select id, n / 2.0 h from t")
    res = checkedit.check_edit(str(tmp_path / "q.sql"), dialect="postgres", out_dir=str(tmp_path / "out"))
    assert res["status"] == "DIFFERS" and res["engine"].startswith("postgres") and "replay" not in res
    assert not (tmp_path / "out").exists()


@needs_pg
def test_postgres_downstream_model_is_run_as_written(tmp_path):
    _repo(tmp_path, {"schema.sql": "create table t (id int, n int);\n",
                     "base.sql": "select id, n from t where n > 1 -- keep\n;",
                     "top.sql": "with base as (select * from base) select id, sum(n) s from base group by id"})
    (tmp_path / "base.sql").write_text("select id, n from t where n >= 1;")
    res = checkedits.check_edits(root=str(tmp_path), dialect="postgres", out_dir=None)
    got = {m["model"]: m for m in res["models"]}
    assert got["top"]["status"] == "DIFFERS" and got["top"]["engine"].startswith("postgres"), got


@needs_spark
def test_databricks_runs_on_spark(tmp_path):
    _repo(tmp_path, {"schema.sql": SCHEMA, "q.sql": COLLECT[0]})
    (tmp_path / "q.sql").write_text(COLLECT[1])
    res = checkedit.check_edit(str(tmp_path / "q.sql"), dialect="databricks", out_dir=None)
    assert res["status"] == "UNVERIFIED", res   # collect_list depends on row order: no SAME from a DuckDB rewrite


DAG = textwrap.dedent('''
    from airflow.providers.common.sql.operators.sql import SQLExecuteQueryOperator

    load = SQLExecuteQueryOperator(task_id="load", sql="select id from t where id > 3")
''')


def test_airflow_dag_is_checked_and_needs_a_dialect(tmp_path):
    _repo(tmp_path, {"schema.sql": SCHEMA, "dag.py": DAG})
    (tmp_path / "dag.py").write_text(DAG.replace("> 3", ">= 3"))
    res = checkedit.check_edit(str(tmp_path / "dag.py"), out_dir=None)
    assert res["status"] == "UNVERIFIED" and "dialect" in res["reason"]
    res = checkedit.check_edit(str(tmp_path / "dag.py"), dialect="duckdb", out_dir=None)
    assert res["status"] == "DIFFERS", res


def test_airflow_comment_only_change_is_same(tmp_path):
    _repo(tmp_path, {"dag.py": DAG})
    (tmp_path / "dag.py").write_text(DAG + "# a note\n")
    assert checkedit.check_edit(str(tmp_path / "dag.py"), out_dir=None)["status"] == "SAME"


PY = textwrap.dedent('''
    import pandas as pd

    QUERY = "select id from t where id > 3"

    def double(df):
        return df.assign(x=df.x * 2)
''')


def test_pandas_same_is_not_same_when_the_file_builds_sql(tmp_path):
    pytest.importorskip("pandas")
    _repo(tmp_path, {"m.py": PY})
    (tmp_path / "m.py").write_text(PY.replace("df.x * 2", "df.x + df.x"))
    res = checkedit.check_edit(str(tmp_path / "m.py") + ":double", schema="x=int", out_dir=None)
    assert res["status"] == "UNVERIFIED" and "SQL" in res["reason"], res
