"""Freeze the 50 real dbt diffs: round-robin over repos (alphabetical), newest commit first within a repo, until 50.
Written 19 Dec 2026 before any fixwitness run on these diffs. Usage: freeze_selection.py candidates.csv cases.csv"""
import csv, sys, hashlib, itertools
from collections import defaultdict
rows = list(csv.DictReader(open(sys.argv[1])))
by = defaultdict(list)
for r in rows: by[r["repo"]].append(r)
for k in by: by[k].sort(key=lambda r: r["date"], reverse=True)
out = []
for i in itertools.count():
    added = False
    for k in sorted(by):
        if i < len(by[k]) and len(out) < 50:
            out.append(by[k][i]); added = True
    if not added or len(out) >= 50: break
for n, r in enumerate(out, 1): r["id"] = f"D{n:02d}"
cols = ["id", "repo", "sha", "parent", "date", "files", "subject"]
w = csv.DictWriter(open(sys.argv[2], "w", newline=""), fieldnames=cols, extrasaction="ignore"); w.writeheader(); w.writerows(out)
print(len(out), hashlib.sha256(open(sys.argv[2], "rb").read()).hexdigest())
