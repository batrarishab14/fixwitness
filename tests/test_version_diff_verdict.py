"""version-diff: a side that crashes is not a PASS."""
import json

import pytest

pytest.importorskip("pandas")

from fixwitness import cli  # noqa: E402


def _run(monkeypatch, capsys, **res):
    from fixwitness.equiv import versiondiff
    base = {"counterexample": None, "all_error": False, "loud_inputs": 0, "both_error_inputs": 0, "inputs_run": 10,
            "returns_none": False, "error": "", "last_error": "",
            "versions": {s: {"python": "3", "pandas": "2"} for s in ("before", "after")}}
    monkeypatch.setattr(versiondiff, "check_versions", lambda *a, **k: {**base, **res})
    code = cli.main(["version-diff", "f.py:f", "--before", "current", "--json"])
    return code, json.loads(capsys.readouterr().out)["verdict"]


@pytest.mark.parametrize("res", [{"loud_inputs": 10}, {"loud_inputs": 1}, {"all_error": True}, {"returns_none": True},
                                 {"both_error_inputs": 8}])
def test_nothing_compared_is_not_a_pass(monkeypatch, capsys, res):
    assert _run(monkeypatch, capsys, **res) == (3, "UNVERIFIED")


def test_a_clean_run_still_passes(monkeypatch, capsys):
    assert _run(monkeypatch, capsys, both_error_inputs=2) == (0, "PASS")
