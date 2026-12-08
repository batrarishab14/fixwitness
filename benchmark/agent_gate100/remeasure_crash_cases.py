"""Re-measure ONLY the edits whose check_edit verdict was UNVERIFIED in results_final_fresh_process.csv, after the
'old code crashes on some inputs -> skip those inputs' change. Everything else is untouched. Same harness, fresh process each."""
import csv, os, sys, multiprocessing as mp
from concurrent.futures import ProcessPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import run_study
if __name__ == "__main__":
    A, B, base, out = sys.argv[1:5]
    prev = [r for r in csv.DictReader(open(base)) if r["check_edit"] == "UNVERIFIED"]
    jobs = [(r["arm"], A if r["arm"] == "A" else B, r["id"]) for r in prev]
    with ProcessPoolExecutor(4, mp_context=mp.get_context("spawn"), max_tasks_per_child=1) as ex: rows = list(ex.map(run_study.one, jobs))
    old = {(r["arm"], r["id"]): r for r in prev}
    with open(out, "w", newline="") as f:
        w = csv.writer(f); w.writerow(["arm", "id", "oracle", "before", "after", "after_detail"])
        for r in rows:
            w.writerow([r["arm"], r["id"], r["oracle"], "UNVERIFIED", r["check_edit"], r["check_detail"]]); print(r["arm"], r["id"], r["oracle"], "UNVERIFIED ->", r["check_edit"], "|", r["check_detail"][:110])
