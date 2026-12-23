"""Regression tests."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("duckdb")
pytest.importorskip("sqlglot")

FIX = Path(__file__).parent / "fixtures" / "compiled_ephemeral"

from fixwitness import dbtimpact as _dbtimpact  # noqa: E402
pytestmark = pytest.mark.skipif(not hasattr(_dbtimpact, "dbt_impact_dirs"), reason="job RC not built yet")


def _run(*args, cwd=None):
    return subprocess.run([sys.executable, "-m", "fixwitness.dbtimpact", *map(str, args)], capture_output=True,
                          text=True, timeout=600, cwd=cwd)


def test_explicit_manifest_flags_still_work():
    r = _run("--base-manifest", FIX / "base/manifest.json", "--manifest", FIX / "wrong_edit/manifest.json",
             "--base-catalog", FIX / "base/catalog.json", "--catalog", FIX / "wrong_edit/catalog.json")
    assert r.returncode == 1, r.stdout + r.stderr
    assert "DIFFERS: cust_totals" in r.stdout


def test_state_and_target_dir_wrong_edit():
    r = _run("--state", FIX / "base", "--target-dir", FIX / "wrong_edit")
    assert r.returncode == 1, r.stdout + r.stderr
    assert "DIFFERS: cust_totals" in r.stdout


def test_state_and_target_dir_right_edit():
    r = _run("--state", FIX / "base", "--target-dir", FIX / "right_edit")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "SAME: cust_totals" in r.stdout


def test_target_dir_defaults_to_target(tmp_path):
    shutil.copytree(FIX / "wrong_edit", tmp_path / "target")
    r = _run("--state", FIX / "base", cwd=tmp_path)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "DIFFERS: cust_totals" in r.stdout


def test_catalog_is_optional(tmp_path):
    for side in ("base", "wrong_edit"):
        (tmp_path / side).mkdir()
        shutil.copy(FIX / side / "manifest.json", tmp_path / side / "manifest.json")
    r = _run("--state", tmp_path / "base", "--target-dir", tmp_path / "wrong_edit")
    assert r.returncode in (0, 1, 2, 3), r.stdout + r.stderr
    assert "Traceback" not in r.stderr


def test_missing_manifest_is_a_clear_error(tmp_path):
    (tmp_path / "empty").mkdir()
    r = _run("--state", tmp_path / "empty", "--target-dir", FIX / "wrong_edit")
    assert r.returncode == 2
    assert "manifest.json" in (r.stdout + r.stderr)
    assert "Traceback" not in r.stderr


def test_state_conflicts_with_base_manifest():
    r = _run("--state", FIX / "base", "--base-manifest", FIX / "base/manifest.json", "--target-dir", FIX / "wrong_edit")
    assert r.returncode == 2
    assert "Traceback" not in r.stderr


def test_python_api_matches_explicit_call():
    from fixwitness import dbtimpact
    a = dbtimpact.dbt_impact_dirs(FIX / "base", FIX / "wrong_edit")
    b = dbtimpact.dbt_impact(FIX / "base/manifest.json", FIX / "wrong_edit/manifest.json",
                             old_catalog=FIX / "base/catalog.json", new_catalog=FIX / "wrong_edit/catalog.json")
    assert a["status"] == b["status"] == "DIFFERS"
    assert [m["model"] for m in a["models"]] == [m["model"] for m in b["models"]]


# --local: compare every model whose compiled SQL changed, exactly as dbt compiled it (ephemeral CTEs already
# inlined by dbt), reading the relations it names as tables whose columns come from catalog.json. No inlining of
# upstream models, so no NEEDS_SCHEMA from inlined intermediates and no TOO_DEEP. Off by default.

def test_local_wrong_edit():
    r = _run("--state", FIX / "base", "--target-dir", FIX / "wrong_edit", "--local")
    assert r.returncode == 1, r.stdout + r.stderr
    assert "DIFFERS: cust_totals" in r.stdout


def test_local_right_edit_through_ephemeral():
    r = _run("--state", FIX / "base", "--target-dir", FIX / "right_edit", "--local")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "SAME: cust_totals" in r.stdout


def test_local_json_marks_mode(tmp_path):
    import json
    r = _run("--state", FIX / "base", "--target-dir", FIX / "wrong_edit", "--local", "--json")
    assert r.returncode == 1, r.stdout + r.stderr
    rec = json.loads(r.stdout)
    rows = [m for m in rec["models"] if m["model"] == "cust_totals"]
    assert rows and rows[0].get("mode") == "local"
    assert "orders" in rows[0].get("reads", [])


def test_local_off_by_default_keeps_output():
    a = _run("--state", FIX / "base", "--target-dir", FIX / "wrong_edit", "--json")
    assert '"mode": "local"' not in a.stdout
