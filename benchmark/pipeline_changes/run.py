"""Run pipeline.analyze on every case once. `python benchmark/pipeline_changes/run.py` -> results.csv + results.txt."""
import csv, sys
from pathlib import Path
here = Path(__file__).resolve().parent
sys.path.insert(0, str(here)); sys.path.insert(0, str(here.parent.parent / "src"))
from pipeline_cases import CASES
from fixwitness import pipeline

rows, wrong = [], 0
for c in CASES:
    rep = pipeline.analyze(c["old"], c["new"])
    kinds = {f.kind for f in rep.findings}
    problems = []
    if rep.verdict != c["expect"]:
        problems.append(f"verdict {rep.verdict}")
    if not c.get("kinds", set()) <= kinds:
        problems.append(f"missing {sorted(c['kinds'] - kinds)}")
    if c.get("absent", set()) & kinds:
        problems.append(f"unexpected {sorted(c['absent'] & kinds)}")
    if c.get("not_checked") and not any(c["not_checked"] in n for n in rep.not_checked):
        problems.append("not-checked note missing")
    wrong += bool(problems)
    rows.append([c["id"], c["expect"], rep.verdict, ";".join(sorted(kinds)), "ok" if not problems else "; ".join(problems), c["source"]])
with open(here / "results.csv", "w", newline="") as fh:
    w = csv.writer(fh); w.writerow(["id", "expected", "got", "finding_kinds", "result", "source"]); w.writerows(rows)
diff = [r for r in rows if r[1] == "different"]; eq = [r for r in rows if r[1] == "equivalent"]
txt = (f"caught {sum(r[2]=='different' for r in diff)}/{len(diff)} expected-different; "
       f"false alarms {sum(r[2]=='different' for r in eq)}/{len(eq)} controls; fully-correct cases {len(rows)-wrong}/{len(rows)}\n")
txt += "\n".join(f"{r[0]} {r[4]}" for r in rows if r[4] != "ok")
(here / "results.txt").write_text(txt + "\n"); print(txt)
