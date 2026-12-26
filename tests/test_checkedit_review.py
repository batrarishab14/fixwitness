"""Ways a real change could be reported as the same, found by review."""
import subprocess

from fixwitness.checkedit import check_edit
from fixwitness.checkedits import check_edits

SCHEMA = "create table orders(id int, amt int);\n"
PLAIN = "select id from orders where amt > 1\n"


def _repo(tmp_path, before, after):
    def write(files):
        for name, text in files.items():
            (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / name).write_text(text)

    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    write(before)
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    subprocess.run(["git", "-c", "user.name=a", "-c", "user.email=a@e.x", "commit", "-qm", "b"], cwd=tmp_path, check=True)
    write(after)
    return tmp_path


def test_changed_files_with_one_name_are_never_dropped(tmp_path):
    d = _repo(tmp_path, {"schema.sql": SCHEMA, "a/load.sql": PLAIN, "b/load.sql": PLAIN},
              {"a/load.sql": "select id from orders where amt > 100\n", "b/load.sql": "select id from orders where 1 < amt\n"})
    res = check_edits(root=str(d), out_dir=None)
    assert res["status"] == "UNVERIFIED"
    assert sorted(m["path"] for m in res["models"]) == ["a/load.sql", "b/load.sql"]


PANDAS = '''import pandas as pd

def transform(df: pd.DataFrame) -> pd.DataFrame:
    return df[df["amt"] > 1]

def _load(engine):
    q = "SELECT id " + "FROM orders WHERE amt > 1"
    engine.execute(q)
'''


def test_sql_built_from_pieces_is_not_passed_by_the_dataframe_check(tmp_path):
    d = _repo(tmp_path, {"j.py": PANDAS}, {"j.py": PANDAS.replace('WHERE amt > 1"', 'WHERE amt > 100"')})
    assert check_edit(str(d / "j.py"), schema="amt=int", out_dir=None)["status"] != "SAME"


def test_a_query_with_no_table_in_its_text_is_not_passed_by_the_dataframe_check(tmp_path):
    text = PANDAS.replace('"SELECT id " + "FROM orders WHERE amt > 1"', '"SELECT id " + COLS + " WHERE amt > 1"')
    d = _repo(tmp_path, {"j.py": text}, {"j.py": text.replace('amt > 1"', 'amt > 100"')})
    assert check_edit(str(d / "j.py"), schema="amt=int", out_dir=None)["status"] != "SAME"


def test_a_value_between_two_literals_survives_the_input_budget():
    import pytest

    from fixwitness import pglocal, pgverify
    pytest.importorskip("psycopg")
    try:
        pglocal.find_bin()
    except pglocal.Unavailable:
        pytest.skip("no PostgreSQL install")
    rec = pgverify.verify_postgres("select id from orders where amt > 10", "select id from orders where amt >= 10.01",
                                   "create table orders(id int, amt numeric(10,4));\n")
    assert rec["status"] == "FAIL_DIVERGENCE", rec.get("detail")
