"""The upstream-fix benchmark files are consistent (no network, no upstream clones needed)."""
import csv, json
from pathlib import Path

D = Path(__file__).resolve().parent.parent / "benchmark" / "upstream_fixes"


def test_rendered_cases_are_well_formed():
    cases = json.loads((D / "cases_rendered.json").read_text())
    ok = [c for c in cases if c["status"] == "ok"]
    assert len(ok) >= 30
    for c in ok:
        assert c["label"] in ("different", "equivalent")
        assert c["old"].strip() and c["new"].strip() and c["old"] != c["new"]
        assert c["source"].startswith("https://github.com/") and "/commit/" in c["source"]


def test_results_match_cases():
    ids = {c["id"] for c in json.loads((D / "cases_rendered.json").read_text()) if c["status"] == "ok"}
    rows = list(csv.DictReader((D / "results_untuned.csv").open()))
    assert {r["id"] for r in rows} == ids
    assert all(r["verdict"] in ("different", "equivalent", "error", "inconclusive") for r in rows)
