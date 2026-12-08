"""Run the migration pitfall benchmark ONCE, untuned. `python benchmark/migration_engines/run.py`"""
import csv, json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cases import C, PLAIN, SCHEMA, CONTROL_NONE, WRONG_EXPECTATION
from fixwitness import migrate

rows = []
def go(cid, kind, oe, ne, old, new, ordered, area, expected):
    r = migrate.check_migration(old, new, SCHEMA, oe, ne, max_inputs=200, seed=1337, ordered=ordered)
    rows.append(dict(id=cid, kind=kind, pair=f"{oe}->{ne}", mode=f"{r['old']['mode']}/{r['new']['mode']}", area=area,
                     expected=expected, verdict=r["verdict"], category=r.get("category", ""), detail=(r.get("detail") or "")[:110],
                     ok=(r["verdict"] == expected)))
t0 = time.time()
RUN = sys.argv[1] if len(sys.argv) > 1 else "2"
for c in C:
    if RUN == "2" and c["id"] in WRONG_EXPECTATION:
        go(c["id"], "plain", c["old_engine"], c["new_engine"], c["old"], c["naive"], c["ordered"], "no pitfall (label was wrong)", "equivalent")
        continue
    go(c["id"], "naive", c["old_engine"], c["new_engine"], c["old"], c["naive"], c["ordered"], c["area"], "different")
    if RUN == "1" or c["id"] not in CONTROL_NONE:
        go(c["id"], "correct", c["old_engine"], c["new_engine"], c["old"], c["correct"], c["ordered"], c["area"], "equivalent")
for pid, oe, ne, sql in PLAIN:
    go(pid, "plain", oe, ne, sql, sql, False, "no pitfall", "equivalent")
out = Path(__file__).parent / "results.csv"
with out.open("w", newline="") as f:
    w = csv.DictWriter(f, rows[0].keys()); w.writeheader(); w.writerows(rows)
naive = [r for r in rows if r["kind"] == "naive"]; ctrl = [r for r in rows if r["kind"] != "naive"]
print(f"naive ports caught: {sum(r['ok'] for r in naive)}/{len(naive)}")
print(f"controls flagged (false alarms): {sum(not r['ok'] for r in ctrl)}/{len(ctrl)}")
for r in rows:
    if not r["ok"]: print("MISS" if r["kind"] == "naive" else "FALSE ALARM", r["id"], r["pair"], r["verdict"], r["category"], r["detail"])
print(f"{time.time()-t0:.0f}s")
