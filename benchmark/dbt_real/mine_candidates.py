"""List candidate dbt diffs: non-merge commits (since SINCE) that change 1-3 model .sql files under models/ (not integration_tests),
whose parent exists. Read-only on the clones. Usage: mine_candidates.py REPOS_DIR OUT.csv"""
import csv, subprocess, sys
from pathlib import Path
SINCE = "2024-01-01"
repos_dir, out = Path(sys.argv[1]), sys.argv[2]
rows = []
for d in sorted(p for p in repos_dir.iterdir() if (p / ".git").exists()):
    log = subprocess.run(["git", "-C", str(d), "log", "--no-merges", f"--since={SINCE}", "--format=@@%H|%P|%cs|%s", "--name-status", "--", "."],
                         capture_output=True, text=True).stdout
    cur = None
    def flush():
        if cur and cur["parent"]:
            m = [f for st, f in cur["files"] if st == "M" and f.endswith(".sql") and "/models/" in "/" + f and "integration_tests" not in f]
            other_sql = [f for st, f in cur["files"] if f.endswith(".sql") and f not in m]
            if 1 <= len(m) <= 3 and not other_sql:
                rows.append([d.name, cur["sha"], cur["parent"], cur["date"], ";".join(m), cur["subject"]])
    for line in log.splitlines():
        if line.startswith("@@"):
            flush()
            sha, parents, date, subj = line[2:].split("|", 3)
            cur = {"sha": sha, "parent": parents.split()[0] if parents else "", "date": date, "subject": subj, "files": []}
        elif line.strip() and cur:
            parts = line.split("\t")
            if len(parts) == 2: cur["files"].append((parts[0], parts[1]))
    flush()
with open(out, "w", newline="") as f:
    w = csv.writer(f); w.writerow(["repo", "sha", "parent", "date", "files", "subject"]); w.writerows(rows)
print(len(rows), "candidates")
