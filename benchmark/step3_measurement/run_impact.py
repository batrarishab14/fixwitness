"""Run dbt_impact once on the frozen Step 3 downstream cases (cases_downstream.py), without and with schema.sql.

Cases are turned into compiled manifests (models = the case's .sql files, sources = every table no model defines).
Usage: PYTHONPATH=src python benchmark/step3_measurement/run_impact.py [--out results_impact.csv]
"""
import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from cases_downstream import CASES, SCHEMA  # noqa: E402

from fixwitness import checkedits, dbtimpact  # noqa: E402


def manifest(files: dict) -> dict:
    models = {Path(k).stem: v for k, v in files.items()}
    nodes, sources = {}, {}
    for name, sql in models.items():
        deps = []
        for t in sorted(checkedits._reads(sql, "duckdb")):
            if t in models:
                deps.append(f"model.p.{t}")
            else:
                deps.append(f"source.p.s.{t}")
                sources[f"source.p.s.{t}"] = {"source_name": "s", "name": t, "identifier": t, "relation_name": f'"main"."{t}"'}
        nodes[f"model.p.{name}"] = {"resource_type": "model", "name": name, "relation_name": f'"main"."{name}"',
                                    "original_file_path": f"models/{name}.sql", "config": {"materialized": "view"},
                                    "compiled_code": sql, "depends_on": {"nodes": deps}}
    return {"metadata": {"adapter_type": "duckdb", "project_name": "p"}, "nodes": nodes, "sources": sources}


def score(c, res):
    exp = c["expect"]
    got = {r["model"]: r["status"] for r in res["models"]}
    ok = res["status"] == exp["overall"]
    for m, want in exp["models"].items():
        have = got.get(m)
        ok = ok and (have != "SAME" and have is not None if want == "NOTSAME" else have == want)
    return ok, got


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    rows = []
    for with_schema in (False, True):
        for c in CASES:
            new_files = {**c["old"], **c["new"]}
            try:
                res = dbtimpact.dbt_impact(manifest(c["old"]), manifest(new_files), schema_text=SCHEMA if with_schema else None)
            except Exception as exc:  # a crash is a result, not a stop
                res = {"status": f"CRASH {type(exc).__name__}: {exc}", "models": []}
            ok, got = score(c, res)
            codes = ";".join(f"{r['model']}:{r.get('reason_code', '')}" for r in res["models"] if r.get("reason_code"))
            rows.append(dict(schema=with_schema, id=c["id"], kind=c["kind"], overall=res["status"], match=ok,
                             models=";".join(f"{k}={v}" for k, v in sorted(got.items())), codes=codes))
    for ws in (False, True):
        for kind in ("break", "control"):
            r = [x for x in rows if x["schema"] == ws and x["kind"] == kind]
            print(f"schema.sql={ws} {kind}: {sum(x['match'] for x in r)}/{len(r)} as expected; "
                  f"DIFFERS overall: {sum(x['overall'] == 'DIFFERS' for x in r)}; UNVERIFIED overall: {sum(x['overall'] == 'UNVERIFIED' for x in r)}")
    for x in rows:
        if not x["match"]:
            print("MISS", x["schema"], x["id"], x["kind"], x["overall"], x["models"], x["codes"])
    if a.out:
        with open(a.out, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)


if __name__ == "__main__":
    main()
