"""Run fixwitness.finops.finops_warnings once on the frozen 24 cases (data = schema_data.sql, the same rows the oracle uses).
Not tuned: authored after the freeze, by Claude. Usage: python run_finops.py [out.csv]"""
import csv, json, os, sys
import duckdb
from fixwitness.finops import finops_warnings
from fixwitness.sqlequiv import Input

HERE = os.path.dirname(os.path.abspath(__file__))
SCHEMA = {
    "orders": {"id": "integer", "customer_id": "integer", "status": "text", "amount": "number", "order_date": "date"},
    "customers": {"id": "integer", "name": "text", "region": "text"},
    "addresses": {"customer_id": "integer", "city": "text"},
    "order_items": {"order_id": "integer", "item": "integer"},
    "status_map": {"status": "text", "kind": "text", "label": "text"},
    "calendar_months": {"month": "integer"},
}
con = duckdb.connect()
con.execute(open(f"{HERE}/schema_data.sql").read())
tables = {}
for t, cols in SCHEMA.items():
    cur = con.execute(f"SELECT {', '.join(cols)} FROM {t}")
    tables[t] = [{c: (str(v) if k in ("date", "number") else v) for (c, k), v in zip(cols.items(), r)} for r in cur.fetchall()]
inp = Input("frozen_schema_data", tables)
rows, ok_pos, ok_neg, npos, nneg = [], 0, 0, 0, 0
for k in json.load(open(f"{HERE}/manifest.json")):
    notes = []
    w = finops_warnings(k["old"], k["new"], SCHEMA, None, None, [inp], notes)
    got = sorted(x["code"] for x in w)
    exp = [] if k["expected_flag"] == "NONE" else [k["expected_flag"]]
    # label names -> flag codes
    exp = [{"cartesian": "CROSS_PRODUCT", "fan_out": "FAN_OUT", "dropped": "DROPPED_PARTITION_FILTER"}.get(e, e) for e in exp]
    if exp:
        npos += 1; ok_pos += (exp[0] in got)
    else:
        nneg += 1; ok_neg += (not got)
    rows.append([k["id"], ",".join(exp) or "NONE", ",".join(got) or "NONE", exp == got or (exp and exp[0] in got) or (not exp and not got), "; ".join(notes)])
    print(rows[-1])
print(f"positives caught: {ok_pos}/{npos}; negatives not flagged: {ok_neg}/{nneg} (flagged {nneg - ok_neg})")
if len(sys.argv) > 1:
    with open(sys.argv[1], "w", newline="") as fh:
        csv.writer(fh).writerow(["id", "expected", "got", "pass", "notes"]); csv.writer(fh).writerows(rows)
