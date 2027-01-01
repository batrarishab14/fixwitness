"""A seed with no documented columns: its file says which columns it has."""
import pytest

from fixwitness import dbtmode


def test_seed_columns_are_typed_by_their_values(tmp_path):
    seed = tmp_path / "s.csv"
    seed.write_text("id,ratio,day,at,ok,name,empty\n1,0.5,2026-01-02,2026-01-02 03:04:05,true,a1,\n"
                    "-2,2,2026-02-03,2026-02-03,False,2,\n")
    assert dbtmode.seed_column_types(seed) == {"id": "bigint", "ratio": "double", "day": "date", "at": "timestamp",
                                               "ok": "boolean", "name": "varchar", "empty": "varchar"}
    assert dbtmode.seed_column_types(tmp_path / "missing.csv") == {}


def test_a_column_that_shares_its_name_with_an_alias_gets_an_answer(tmp_path):
    pytest.importorskip("duckdb")
    pytest.importorskip("sqlglot")
    from test_dbtimpact import M, _manifest

    from fixwitness import dbtimpact

    (tmp_path / "seeds").mkdir()
    (tmp_path / "seeds" / "s.csv").write_text(
        "domain_userid,user_start_tstamp,user_end_tstamp,start_tstamp,end_tstamp,domain_sessionid,page_views\n"
        "u1,2026-01-01 00:00:00,2026-01-01 01:00:00,2026-01-01 00:00:00,2026-01-01 00:30:00,s1,3\n")
    sql = ("select domain_userid, user_start_tstamp as start_tstamp, user_end_tstamp as end_tstamp, "
           "max(case when start_tstamp = user_start_tstamp then domain_sessionid end) as a, {} as p "
           'from "main"."s" group by 1,2,3')
    old, new = (_manifest({"mart": M(sql.format(expr), ["s"])}, seeds={"s": {}})
                for expr in ("sum(page_views)", "sum(coalesce(page_views,0))"))
    for manifest in (old, new):
        manifest["nodes"]["model.proj.mart"]["depends_on"]["nodes"] = ["seed.proj.s"]
    res = dbtimpact.dbt_impact(old, new, old_project=tmp_path, new_project=tmp_path)
    assert res["models"][0]["status"] == "DIFFERS", res["models"][0]
