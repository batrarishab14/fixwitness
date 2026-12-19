"""Run dbt_impact once, untuned, on the frozen AQ cases, without and with schema DDL.
Usage: python run_lineage.py [--out results_untuned_run1.csv]"""
import argparse, csv, json, re, sys
from pathlib import Path
here = Path(__file__).parent
sys.path.insert(0, str(here))
from schemas import S
from fixwitness import checkedits, dbtimpact

def render(sql):
    sql = re.sub(r"\{\{\s*source\('raw',\s*'(\w+)'\)\s*\}\}", r"\1", sql)
    return re.sub(r"\{\{\s*ref\('(\w+)'\)\s*\}\}", r"\1", sql)

def manifest(models):
    nodes, sources = {}, {}
    for name, sql in models.items():
        deps = []
        for t in sorted(checkedits._reads(sql, "duckdb")):
            if t in models: deps.append(f"model.p.{t}")
            else:
                deps.append(f"source.p.s.{t}")
                sources[f"source.p.s.{t}"] = {"source_name": "s", "name": t, "identifier": t, "relation_name": f'"main"."{t}"'}
        nodes[f"model.p.{name}"] = {"resource_type": "model", "name": name, "relation_name": f'"main"."{name}"',
            "original_file_path": f"models/{name}.sql", "config": {"materialized": "view"}, "compiled_code": sql, "depends_on": {"nodes": deps}}
    return {"metadata": {"adapter_type": "duckdb", "project_name": "p"}, "nodes": nodes, "sources": sources}

ap = argparse.ArgumentParser(); ap.add_argument("--out"); a = ap.parse_args()
rows = []
for with_schema in (False, True):
    for d in sorted((here / "cases").iterdir()):
        meta = json.loads((d / "meta.json").read_text())
        old = {m: render((d / f"{m}.sql").read_text()) for m in ("stg", "int", "mart")}
        new = dict(old); new[meta["edited_model"]] = render(meta["edited_sql"])
        try:
            res = dbtimpact.dbt_impact(manifest(old), manifest(new), schema_text=S[d.name] if with_schema else None)
        except Exception as e:
            res = {"status": f"CRASH {type(e).__name__}: {e}", "models": []}
        got = {r["model"]: r["status"] for r in res["models"]}
        flagged = got.get("mart") == "DIFFERS"
        rows.append(dict(schema=with_schema, id=d.name, label=meta["label"], overall=res["status"],
                         mart=got.get("mart"), models=";".join(f"{k}={v}" for k, v in sorted(got.items())),
                         codes=";".join(f"{r['model']}:{r.get('reason_code','')}" for r in res["models"] if r.get("reason_code")),
                         flagged_mart=flagged))
for ws in (False, True):
    r = [x for x in rows if x["schema"] == ws]
    w = [x for x in r if x["label"] == "wrong"]; c = [x for x in r if x["label"] == "correct"]
    print(f"schema={ws}: wrong caught (mart DIFFERS) {sum(x['flagged_mart'] for x in w)}/{len(w)}; "
          f"correct falsely flagged {sum(x['flagged_mart'] for x in c)}/{len(c)}; "
          f"correct not SAME {sum(x['mart']!='SAME' for x in c)}/{len(c)}")
for x in rows: print(x["schema"], x["id"], x["label"], x["overall"], x["models"], x["codes"])
if a.out:
    with open(a.out, "w", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=list(rows[0])); wr.writeheader(); wr.writerows(rows)
