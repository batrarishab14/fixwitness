"""Run the whole-pipeline cases: check_edits vs the baseline of check_edit on each changed file alone.

python benchmark/whole_pipeline/run.py [cases_b] -> results[_b].csv, results.txt (needs duckdb and sqlglot)
Untuned: the cases were fixed before the first run (see cases.py for who wrote them).
"""
import csv
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "src"))
sys.path.insert(0, str(HERE))
import importlib  # noqa: E402
_mod = importlib.import_module(sys.argv[1] if len(sys.argv) > 1 else 'cases')
CASES = _mod.CASES
from cases import SCHEMA  # noqa: E402
TAG = '' if len(sys.argv) < 2 or sys.argv[1] == 'cases' else '_' + sys.argv[1].split('_')[-1]

from fixwitness import checkedit, checkedits  # noqa: E402


def git(d, *a):
    subprocess.run(["git", "-C", str(d), "-c", "user.email=t@t", "-c", "user.name=t", *a], check=True, capture_output=True)


def main():
    rows, lines = [], []
    for c in CASES:
        d = Path(tempfile.mkdtemp())
        (d / "schema.sql").write_text(SCHEMA)
        for n, t in c["old"].items():
            (d / n).write_text(t)
        git(d, "init", "-q"); git(d, "add", "."); git(d, "commit", "-qm", "base")
        for n, t in c["new"].items():
            if t is None:
                (d / n).unlink()
            else:
                (d / n).write_text(t)
        res = checkedits.check_edits(None, str(d), "HEAD", out_dir=None)
        got = {m["model"]: m["status"] for m in res["models"]}
        exp = c["expect"]
        ok_models = all((got.get(m) not in (None, "SAME") if s == "NOTSAME" else got.get(m) == s) for m, s in exp["models"].items())
        ok_models &= all(a not in got for a in exp.get("absent", []))
        overall_ok = (res["status"] != "SAME") if exp["overall"] == "DIFFERS" else res["status"] == "SAME"
        # baseline: each changed file alone
        base_flag = False
        for n, t in c["new"].items():
            if t is None or not n.endswith(".sql"):
                continue
            r = checkedit.check_edit(str(d / n), out_dir=None)
            base_flag |= r["status"] == "DIFFERS"
        base_ok = base_flag if exp["overall"] == "DIFFERS" else not base_flag
        # downstream models that should differ but the per-file baseline cannot even look at
        rows.append(dict(id=c["id"], expected=exp["overall"], check_edits=res["status"], overall_ok=overall_ok,
                         per_model_ok=ok_models, baseline_overall_ok=base_ok, got=";".join(f"{k}={v}" for k, v in got.items()), note=c["note"]))
        lines.append(f"{c['id']} exp={exp['overall']:8} check_edits={res['status']:10} overall_ok={overall_ok} per_model_ok={ok_models} baseline_ok={base_ok} {got}")
    with open(HERE / f"results{TAG}.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    diff = [r for r in rows if r["expected"] == "DIFFERS"]
    ctl = [r for r in rows if r["expected"] == "SAME"]
    summ = (f"overall: caught {sum(r['overall_ok'] for r in diff)}/{len(diff)}, controls clean {sum(r['overall_ok'] for r in ctl)}/{len(ctl)}; "
            f"per-model exact {sum(r['per_model_ok'] for r in rows)}/{len(rows)}; "
            f"baseline (check_edit per file) caught {sum(r['baseline_overall_ok'] for r in diff)}/{len(diff)}, controls clean {sum(r['baseline_overall_ok'] for r in ctl)}/{len(ctl)}")
    (HERE / f"results{TAG}.txt").write_text("\n".join(lines + ["", summ]) + "\n")
    print("\n".join(lines + ["", summ]))


main()
