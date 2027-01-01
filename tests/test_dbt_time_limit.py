"""dbt-check's limit on the whole run: the answers reached are returned and the rest are unverified."""
import json

import pytest

pytest.importorskip("duckdb")
pytest.importorskip("sqlglot")

from test_dbtimpact import EV, M, _manifest  # noqa: E402

from fixwitness import dbtcheck, dbtimpact  # noqa: E402


def _pair(tmp_path):
    for name, bound in (("old", 0), ("new", 1)):
        models = {m: M(f'select user_id, amount from "main"."events" where amount > {bound}', ["events"])
                  for m in ("a", "b")}
        models["c"] = M('select  user_id, amount  from "main"."events"' if bound else
                        'select user_id, amount from "main"."events"', ["events"])
        (tmp_path / f"{name}.json").write_text(json.dumps(_manifest(models, EV)))
    return str(tmp_path / "old.json"), str(tmp_path / "new.json")


def test_models_not_reached_are_unverified_and_never_same(tmp_path):
    old, new = _pair(tmp_path)
    res = dbtimpact.dbt_impact(old, new, deadline=0.0)
    assert res["status"] == "UNVERIFIED"
    for row in res["models"]:
        if row["model"] in ("a", "b"):
            assert (row["status"], row["reason_code"], row["reason"]) == ("UNVERIFIED", "TIMEOUT", dbtimpact.OUT_OF_TIME)


def test_answers_reached_before_the_limit_are_kept(tmp_path, monkeypatch):
    old, new = _pair(tmp_path)
    monkeypatch.setenv("FIXWITNESS_WORKERS", "1")
    clock = [1000.0]
    real = dbtimpact._compare_model

    def slow(*args, **kwargs):
        out = real(*args, **kwargs)
        clock[0] += 100   # the first model uses up the time
        return out

    monkeypatch.setattr(dbtimpact, "_compare_model", slow)
    monkeypatch.setattr(dbtimpact.time, "time", lambda: clock[0])
    res = dbtimpact.dbt_impact(old, new, deadline=1050.0)
    got = {r["model"]: r["status"] for r in res["models"] if r["model"] in ("a", "b")}
    assert got == {"a": "DIFFERS", "b": "UNVERIFIED"} and res["status"] == "DIFFERS"


def test_the_command_takes_a_limit_and_still_prints(tmp_path, capsys):
    old, new = _pair(tmp_path)
    code = dbtcheck.main(["--base-manifest", old, "--manifest", new, "--unit-tests", "", "--time-limit", "0.000001"])
    out = capsys.readouterr().out
    assert code == 2 and "fixwitness dbt-check: unverified" in out and dbtimpact.OUT_OF_TIME in out


def test_the_limit_of_one_model_never_passes_what_is_left():
    assert dbtimpact._left(None, 300) == 300
    assert dbtimpact._left(0, 300) == 0.001
    assert dbtimpact._left(dbtimpact.time.time() + 1000, 300) == 300
    assert 0 < dbtimpact._left(dbtimpact.time.time() + 10, 0) <= 10
