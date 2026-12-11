#!/usr/bin/env python3
"""Run fixwitness ONCE on the frozen Gemini cases (rule: RULE.md). Usage: python3 run_gemini_cases.py [out.csv]"""
import csv, json, subprocess, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "src")); sys.path.insert(0, str(HERE / "order")); sys.path.insert(0, str(HERE / "finops"))
from fixwitness import sqlequiv
from fixwitness.standalone import verify_sql
import cases_order_gemini as OG

def body(p): return "\n".join(l for l in Path(p).read_text().splitlines() if not l.startswith("--")).strip()
label = {r["id"]: r for r in csv.DictReader(open(HERE / "label_check/label_check_results.csv"))}
rows = []
try: import fixwitness.finops as FO
except ImportError: FO = None
has_order_verdict = any("ORDER_DIVERGENCE" in p.read_text(errors="ignore") for p in (HERE.parents[1] / "src/fixwitness").rglob("*.py"))

schema = sqlequiv.parse_schema((HERE / "standalone/schemas/orders.sql").read_text())
for c in json.loads((HERE / "standalone/manifest.json").read_text()):
    o, n = body(HERE / "standalone" / c["old"]), body(HERE / "standalone" / c["new"])
    try: v1 = sqlequiv.check_equivalence(o, n, schema, max_inputs=200)["verdict"]
    except Exception as e: v1 = f"error:{type(e).__name__}"
    try: v2 = verify_sql(o, n, None, None, 200)["verdict"]
    except Exception as e: v2 = f"error:{type(e).__name__}"
    exp = c["expected"]; ok = (v1 == "different") if exp == "different" else (v1 == "equivalent")
    rows.append([c["id"], "standalone", c["role"], exp, label[c["id"]]["check_verdict"], v1, v2, ok])
osch = sqlequiv.parse_schema(OG.SCHEMA)
for c in OG.CASES:
    try: v = sqlequiv.check_equivalence(c["old"], c["new"], osch, max_inputs=200, ordered=True)["verdict"]
    except Exception as e: v = f"error:{type(e).__name__}"
    exp = c["expect"]; ok = (v == "different") if exp == "ORDER_DIVERGENCE" else (v != "different")
    rows.append([c["id"], "order", "bug" if exp == "ORDER_DIVERGENCE" else "control", exp, label[c["id"]]["check_verdict"], v, "", ok])
import build_cases_gemini as B
for c in B.C:
    if FO is None: got, ok = "NOT_IMPLEMENTED", None
    else:
        try:
            got = sorted(FO.check_finops("sql", c["old"], c["new"], (HERE / "standalone/schemas/orders.sql").read_text())); ok = (c["expected_flag"] in str(got)) if c["expected_flag"] != "NONE" else not got
        except Exception as e: got, ok = f"error:{type(e).__name__}", False
    rows.append([c["id"], "finops", "positive" if c["expected_flag"] != "NONE" else "negative", c["expected_flag"], label[c["id"]]["check_verdict"], str(got), "", ok])
out = sys.argv[1] if len(sys.argv) > 1 else "results.csv"
with open(out, "w", newline="") as f:
    w = csv.writer(f); w.writerow(["id","group","role","expected","label_check","verdict_primary","verdict_secondary","as_expected"]); w.writerows(rows)
print("order verdict feature present on this checkout:", has_order_verdict, "| finops module present:", FO is not None)
for g in ("standalone", "order", "finops"):
    for role in sorted({r[2] for r in rows if r[1] == g}):
        s = [r for r in rows if r[1] == g and r[2] == role and r[4] in ("CONFIRMED", "CONSISTENT")]
        print(g, role, "scored", len(s), "as_expected", sum(1 for r in s if r[7] is True), "| excluded", [r[0] for r in rows if r[1]==g and r[2]==role and r[4] not in ("CONFIRMED","CONSISTENT")])
