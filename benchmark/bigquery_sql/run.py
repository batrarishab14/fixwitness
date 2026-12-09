#!/usr/bin/env python3
"""Run fixwitness once, untuned, on the frozen Spark SQL set (cases.py). Writes results.csv and prints counts.

    python benchmark/bigquery_sql/run.py

Each case: fixwitness check (dialect bigquery, sqlglot -> DuckDB emulation) on benchmark/dialects/sample.csv,
40 cases, seed 1. A verdict FAIL on a 'wrong' case is a catch; FAIL on a 'correct' case is a false alarm.
"""
import csv, json, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from cases import CASES  # noqa: E402

SAMPLE = HERE.parent / "dialects" / "sample.csv"
DIALECT = "bigquery"
FW = str(Path(sys.executable).parent / "fixwitness")


def check(case):
    with tempfile.TemporaryDirectory() as d:
        dp = Path(d)
        (dp / "before.sql").write_text(case[3] + "\n")
        (dp / "after.sql").write_text(case[4] + "\n")
        cmd = [FW, "check", "--before", str(dp / "before.sql"), "--after", str(dp / "after.sql"),
               "--table", f"t={SAMPLE}", "--dialect", DIALECT, "--after-dialect", DIALECT,
               "--max-cases", "40", "--seed", "1", "--json", "--out-dir", str(dp / "out")]
        if case[5]:
            cmd.append("--sql-ordered")
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        try:
            data = json.loads(p.stdout)
            verdict = data.get("verdict", "?")
        except Exception:  # noqa: BLE001
            verdict = "ERROR"
        return verdict, (p.stderr.strip().splitlines() or [""])[-1][:160] if verdict == "ERROR" else ""


def main():
    out = HERE / "results.csv"
    rows = []
    for c in CASES:
        verdict, err = check(c)
        caught = verdict == "FAIL"
        rows.append({"id": c[0], "label": c[1], "pitfall": c[2], "verdict": verdict,
                     "outcome": ("caught" if caught else "missed") if c[1] == "wrong"
                     else ("false_alarm" if caught else "clean"), "error": err})
        print(c[0], verdict, rows[-1]["outcome"], flush=True)
    with out.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    wrong = [r for r in rows if r["label"] == "wrong"]
    corr = [r for r in rows if r["label"] == "correct"]
    print(f"wrong caught: {sum(r['outcome']=='caught' for r in wrong)}/{len(wrong)}")
    print(f"correct false alarms: {sum(r['outcome']=='false_alarm' for r in corr)}/{len(corr)}")
    print(f"errors: {sum(r['verdict']=='ERROR' for r in rows)}")


if __name__ == "__main__":
    main()
