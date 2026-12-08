"""Lay out one folder per task for the edit agents: REQUEST.txt, old.(sql|py), schema.sql (SQL) or SCHEMA.txt (pandas). Agents see only these."""
import os, sys, importlib.util
HERE = os.path.dirname(os.path.abspath(__file__))
def load(n):
    s = importlib.util.spec_from_file_location(n, os.path.join(HERE, n + ".py")); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m.TASKS
ALL = {}
for n in ("tasks_S1", "tasks_S2", "tasks_S3", "tasks_P"):
    for t in load(n): ALL[t["id"]] = t
if __name__ == "__main__":
    OUT = sys.argv[1]
    for i, t in ALL.items():
        d = os.path.join(OUT, i); os.makedirs(d, exist_ok=True)
        open(f"{d}/REQUEST.txt", "w").write(t["request"] + "\n")
        if i.startswith("P"):
            open(f"{d}/old.py", "w").write(t["old"].rstrip() + "\n")
            open(f"{d}/SCHEMA.txt", "w").write(", ".join(f"{c}={ty}" for c, ty in t["schema"].items()) + "\n")
        else:
            open(f"{d}/old.sql", "w").write(t["old"].strip().rstrip(";") + "\n")
            open(f"{d}/schema.sql", "w").write("\n".join(f"create table {tb} (" + ", ".join(f"{c} {ty}" for c, ty in cols.items()) + ");" for tb, cols in t["schema"].items()) + "\n")
    print(len(ALL))
