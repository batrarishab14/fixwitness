"""Per-model runner for the GitHub Action (used when the `project-dir` input is set).

Finds the .sql models changed under project-dir against a base revision, runs
`fixwitness check <model> --base <rev>` on each one, and writes a job-summary table
(model, verdict PASS/FAIL/UNSURE, counterexample rows for FAIL). It does not change any
verdict: it only reads what `fixwitness check` decided.

Usage: python action_models.py --project-dir DIR --base REV --fail-on fail|unsure|never
                               [--out-dir DIR] [--summary FILE] [--output FILE] [--extra ARGS]
Exit code: 0 or 1 following --fail-on (2 on a usage error).
"""
from __future__ import annotations

import argparse
import json
import re
import shlex
import subprocess
import sys
from pathlib import Path


def changed_models(project_dir: str, base: str) -> tuple[list[str], list[str]]:
    """(modified, added) .sql files under project_dir between base and the working tree."""
    out = subprocess.run(["git", "diff", "--name-status", "--no-renames", base, "--", project_dir],
                         capture_output=True, text=True, check=True).stdout
    mod, added = [], []
    for line in out.splitlines():
        status, _, path = line.partition("\t")
        if not path.endswith(".sql"):
            continue
        if status == "M":
            mod.append(path)
        elif status == "A":
            added.append(path)
    return sorted(mod), sorted(added)


def map_verdict(v: str) -> str:
    """fixwitness verdicts onto the Action's three: REVIEW and INCONCLUSIVE are UNSURE."""
    return v if v in ("PASS", "FAIL") else "UNSURE"


def counterexample(report: Path, limit: int = 6) -> list[str]:
    """The 'What could go wrong' bullets of report.md (first few), as plain lines."""
    if not report.is_file():
        return []
    text = report.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"\*\*What could go wrong:\*\*\n(.*?)(?:\n\nProof ID|\Z)", text, re.S)
    if not m:
        return []
    lines = [ln.strip() for ln in m.group(1).splitlines() if ln.strip()]
    return lines[:limit * 3]


def run_one(model: str, base: str, out_dir: Path, extra: list[str]) -> dict:
    d = out_dir / re.sub(r"[^A-Za-z0-9_.-]+", "_", model)
    cmd = ["fixwitness", "check", model, "--base", base, "--out-dir", str(d), *extra]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    verdict, reason = "INCONCLUSIVE", ""
    sj = d / "summary.json"
    if sj.is_file():
        s = json.loads(sj.read_text(encoding="utf-8"))
        verdict = s.get("verdict", verdict)
        codes = [c.get("reason_code") for c in s.get("checks", []) if c.get("reason_code")]
        reason = codes[0] if codes else ""
    else:
        pj = next(d.glob("**/proof.json"), None)
        if pj is not None:
            p = json.loads(pj.read_text(encoding="utf-8"))
            verdict, reason = p.get("verdict", verdict), str(p.get("reason_code") or "")
    return {"model": model, "raw": verdict, "verdict": map_verdict(verdict), "reason": reason,
            "rc": proc.returncode, "lines": counterexample(d / "report.md") if verdict == "FAIL" else [],
            "tail": proc.stdout.strip().splitlines()[-1:] + proc.stderr.strip().splitlines()[-1:]}


def render(rows: list[dict], added: list[str]) -> str:
    out = ["## fixwitness: changed dbt models", "", "| Model | Verdict | Note |", "|---|---|---|"]
    for r in rows:
        note = r["reason"] or ("; ".join(t for t in r["tail"] if t)[:120] if r["verdict"] == "UNSURE" else "")
        out.append(f"| `{r['model']}` | {r['verdict']} | {note} |")
    for a in added:
        out.append(f"| `{a}` | UNSURE | new model, no earlier version to compare |")
    for r in rows:
        if r["verdict"] == "FAIL":
            out += ["", f"### Counterexample: `{r['model']}`", ""] + r["lines"]
    if not rows and not added:
        out.append("| (none) | | no .sql model changed under the project directory |")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project-dir", required=True)
    ap.add_argument("--base", required=True)
    ap.add_argument("--fail-on", default="fail", choices=["fail", "unsure", "never"])
    ap.add_argument("--out-dir", default=".fixwitness")
    ap.add_argument("--summary", default="")
    ap.add_argument("--output", default="")
    ap.add_argument("--extra", default="")
    a = ap.parse_args(argv)
    mod, added = changed_models(a.project_dir, a.base)
    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = [run_one(m, a.base, out_dir, shlex.split(a.extra)) for m in mod]
    text = render(rows, added)
    (out_dir / "report.md").write_text(text, encoding="utf-8")
    verdicts = [r["verdict"] for r in rows] + ["UNSURE"] * len(added)
    overall = "FAIL" if "FAIL" in verdicts else "UNSURE" if "UNSURE" in verdicts else "PASS" if verdicts else ""
    (out_dir / "models.json").write_text(json.dumps({"verdict": overall, "models": rows, "added": added}, indent=2),
                                         encoding="utf-8")
    print(text)
    if a.summary:
        with open(a.summary, "a", encoding="utf-8") as f:
            f.write(text)
    if a.output:
        with open(a.output, "a", encoding="utf-8") as f:
            f.write(f"verdict={overall}\n")
    bad = {"fail": {"FAIL"}, "unsure": {"FAIL", "UNSURE"}, "never": set()}[a.fail_on]
    return 1 if bad & set(verdicts) else 0


if __name__ == "__main__":
    sys.exit(main())
