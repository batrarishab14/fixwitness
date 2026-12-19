"""One-command run on dbt repos: dbt next to the venv's Python, models left out of a compile."""
import json
import os
import sys
from pathlib import Path

from fixwitness import dbtmode


def test_dbt_exe_found_next_to_python_when_not_on_path(tmp_path, monkeypatch):
    fake_py = tmp_path / "bin" / "python"
    fake_py.parent.mkdir()
    fake_py.write_text("")
    dbt = fake_py.parent / "dbt"
    dbt.write_text("#!/bin/sh\n")
    monkeypatch.setattr(sys, "executable", str(fake_py))
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    assert dbtmode.dbt_exe() == str(dbt)


def test_dbt_exe_none_when_missing(tmp_path, monkeypatch):
    fake_py = tmp_path / "bin" / "python"
    fake_py.parent.mkdir()
    fake_py.write_text("")
    monkeypatch.setattr(sys, "executable", str(fake_py))
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    assert dbtmode.dbt_exe() is None


def _manifest(tmp_path, compiled):
    nodes = {}
    for name, code in compiled.items():
        nodes[f"model.p.{name}"] = {"resource_type": "model", "name": name, "compiled_code": code,
                                    "config": {"materialized": "table"}, "original_file_path": f"models/{name}.sql",
                                    "depends_on": {"nodes": []}, "package_name": "p"}
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps({"nodes": nodes, "sources": {}, "metadata": {"project_name": "p", "adapter_type": "duckdb"}}))
    return path


def test_model_left_out_of_compile_is_skipped_not_fatal(tmp_path):
    g = dbtmode.read_manifest(_manifest(tmp_path, {"a": "select 1 as x", "b": None}), None)
    assert "a" in g.models and "b" not in g.models
    assert any(s.startswith("b ") for s in g.skipped)


def test_parse_only_manifest_still_raises(tmp_path):
    import pytest
    with pytest.raises(dbtmode.DbtError):
        dbtmode.read_manifest(_manifest(tmp_path, {"a": None}), None)
