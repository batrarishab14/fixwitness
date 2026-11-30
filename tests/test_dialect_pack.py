"""Structure checks for benchmark/dialects (the dialect migration pack). No warehouse and no fixwitness run needed."""
import json
from pathlib import Path

import pytest

PACK = Path(__file__).resolve().parent.parent / "benchmark" / "dialects"
CASES = sorted((PACK / "cases").glob("*.json"))


def test_pack_has_cases():
    assert len(CASES) >= 20


@pytest.mark.parametrize("path", CASES, ids=lambda p: p.stem)
def test_case_is_complete(path):
    c = json.loads(path.read_text())
    for k in ("id", "pitfall", "after_dialect", "status", "before_sql", "correct_sql", "wrong_sql", "citations"):
        assert k in c, k
    assert c["id"] == path.stem
    assert c["after_dialect"] in ("databricks", "bigquery")
    assert c["status"] in ("cited", "citation_pending")
    assert c["correct_sql"] != c["wrong_sql"] or c["id"] == "round_half_dbx"
    if c["status"] == "cited":
        vendors = {x["vendor"] for x in c["citations"]}
        assert {"snowflake", c["after_dialect"]} <= vendors, "a cited case needs a citation for both sides"
        for x in c["citations"]:
            assert x["url"].startswith("https://") and x["documented_behaviour"]


def test_baselines_and_probes_run():
    import importlib.util
    spec = importlib.util.spec_from_file_location("dialect_run", PACK / "run.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    case = json.loads((PACK / "cases" / "datediff_dbx.json").read_text())
    assert m.baselines(case, "correct") == {"totals": "same", "once": "same"}
    assert m.baselines(case, "wrong")["once"] == "differs"
    probes = [m.probe(p) for p in json.loads((PACK / "probes.json").read_text())]
    assert all("match" in p for p in probes)
