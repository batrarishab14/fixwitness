"""Dev-set regression for dbt-impact with declared constraints (frozen fresh set P layout).
Each case runs twice (same seed and budget): without a schema, and with the case's schema_for_labels.sql passed as --schema.
Classes: caught_plain / caught_with_schema / caught_only_without_schema (a catch that needed illegal data),
miss, ok, fa_plain, fa_with_schema, illegal_input_on_control (not a false alarm), illegal_input_on_break (a miss).
Dev-set re-run, TUNED: label any number from it so.
Usage: PYTHONPATH=src python scripts/dbt_constraint_regression.py ROOT [--out results.csv]"""
import csv, json, sys, pathlib
from concurrent.futures import ProcessPoolExecutor


def one(args):
    root, d = args
    from fixwitness import dbtimpact
    meta = json.JSONDecoder().raw_decode((d / "meta.json").read_text(encoding="utf-8").strip())[0]
    cid = meta["id"]
    man = root / "manifests" / cid
    schema = (d / "schema_for_labels.sql").read_text(encoding="utf-8") if (d / "schema_for_labels.sql").exists() else None
    out = {"id": cid, "role": meta["role"]}
    for name, sch in (("plain", None), ("schema", schema)):
        try:
            res = dbtimpact.dbt_impact(man / "old_manifest.json", man / "new_manifest.json", schema_text=sch)
        except Exception as exc:
            res = {"status": f"CRASH {type(exc).__name__}", "models": []}
        st = {m["model"]: m for m in res.get("models", [])}
        illegal = any(m.get("reason_code") == "ILLEGAL_INPUT" for m in st.values())
        if meta["role"] == "break":
            ok = res["status"] == "DIFFERS" and all(st.get(m, {}).get("status") == "DIFFERS" for m in meta["expect_changed"])
        else:
            names = meta["expect_unchanged"] if meta["expect"] == "UNUSED" else list(st)
            ok = not any(st.get(m, {}).get("status") == "DIFFERS" for m in names)   # control OK = no named model DIFFERS
        out[name] = ("ILLEGAL_INPUT" if illegal else "") + ("|" if illegal else "") + ("ok" if ok else "bad")
    p, s = out["plain"], out["schema"]
    if meta["role"] == "break":
        out["class"] = ("caught_with_schema" if s == "ok" else "caught_only_without_schema" if p == "ok" else "miss")
    else:
        out["class"] = ("ok" if s == "ok" else "illegal_input_on_control" if "ILLEGAL_INPUT" in s and p != "ok" else "fa_with_schema")
    return out


if __name__ == "__main__":
    root = pathlib.Path(sys.argv[1])
    dirs = sorted((root / "gemini_dbt_fresh" / "cases").iterdir())
    with ProcessPoolExecutor(3) as ex:
        rows = list(ex.map(one, [(root, d) for d in dirs]))
    for r in rows:
        print(r)
    from collections import Counter
    print(dict(Counter(r["class"] for r in rows)))
    if "--out" in sys.argv:
        with open(sys.argv[sys.argv.index("--out") + 1], "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
