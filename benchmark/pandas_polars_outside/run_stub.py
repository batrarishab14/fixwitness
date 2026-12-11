"""Runner stub: lists the frozen cases and writes a verdict sheet with NOT_RUN.
Does not run fixwitness. A later PR replaces `verdict_for` after the owner lifts the feature hold.
Usage: python3 run_stub.py OUT.csv
"""
import csv, glob, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
COLS = ["id", "row", "counts_toward_outside", "label", "label_author", "verdict", "run_mode", "notes"]

def verdict_for(case_dir):
    return "NOT_RUN"

def main(out):
    rows = []
    for grp in ("cases", "mutation", "controls"):
        for p in sorted(glob.glob(os.path.join(HERE, grp, "*", "meta.json"))):
            m = json.load(open(p))
            rows.append({"id": m["id"], "row": m["row"], "counts_toward_outside": m["row"] == "outside",
                         "label": m["label"], "label_author": m["label_author"],
                         "verdict": verdict_for(os.path.dirname(p)), "run_mode": "", "notes": ""})
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, COLS); w.writeheader(); w.writerows(rows)
    print(len(rows), "rows ->", out)

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "verdicts.csv")
