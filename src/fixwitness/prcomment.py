"""The pull-request comment: the answer first, then the report.

    python -m fixwitness.prcomment .fixwitness   ->  Markdown on stdout

Reads summary.json (a check of everything the pull request changed) or a single proof.json from the report
folder. Verdict, one sentence, the smallest input that shows it, how to reproduce it; then what each verdict
means for a reviewer; then the full report.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

MARKER = "<!-- fixwitness -->"

MEANING = (
    "- **PASS**: every compared input gave the same output. Not a proof: it covers the sample and the generated cases.",
    "- **REVIEW**: the output differs only on edge cases your data does not contain today (exit 0, a warning). "
    "Decide whether those cases can occur; if the change is intended, `fixwitness accept`.",
    "- **FAIL**: the change alters output on your sample or on a kind of input your data has (exit 1). "
    "Fix it, or mark it intended with `fixwitness accept`.",
)

_ORDER = {"FAIL": 0, "REVIEW": 1, "INCONCLUSIVE": 2, "NOT CHECKED": 3, "PASS": 4}


def _proofs(folder: Path) -> tuple[str, list[tuple[str, dict, Path]]]:
    """(overall verdict, [(target, proof, proof path)]) from the report folder."""
    summary = folder / "summary.json"
    if summary.is_file():
        data = json.loads(summary.read_text(encoding="utf-8"))
        out = []
        for c in data["checks"]:
            p = Path(c["proof"]) if c.get("proof") else None
            if p is not None and p.is_file():
                out.append((c["target"], json.loads(p.read_text(encoding="utf-8")), p))
            else:
                out.append((c["target"], {"verdict": c["verdict"], "reasons": [c.get("reason") or ""],
                                          "differences": [], "reason_code": c.get("reason_code"),
                                          "coverage": c.get("coverage")}, p or folder))
        return data["verdict"], out
    proof = folder / "proof.json"
    if proof.is_file():
        p = json.loads(proof.read_text(encoding="utf-8"))
        return p["verdict"], [("the change", p, proof)]
    return "INCONCLUSIVE", []


def _sentence(verdict: str, target: str, proof: dict) -> str:
    reasons = [r for r in proof.get("reasons") or [] if r]
    diffs = [d for d in proof.get("differences", []) if d.get("kind") != "review" and d.get("explanation")]
    if verdict in ("FAIL", "REVIEW") and diffs:
        return diffs[0]["explanation"].rstrip(".") + "."
    if reasons:
        return reasons[0][:1].upper() + reasons[0][1:].rstrip(".") + "."
    if verdict == "PASS":
        return "No compared input gave a different output."
    return "No verdict could be reached."


def _smallest(proof: dict, proof_path: Path) -> str | None:
    repro = proof_path.parent / "repro"
    if not repro.is_dir():
        return None
    for d in proof.get("differences", []):
        if d.get("kind") != "review" and (repro / d["id"]).is_dir():
            files = sorted(f.name for f in (repro / d["id"]).iterdir() if f.name.startswith("input"))
            shrunk = "reduced to the rows that still show it" if d.get("shrunk") else "not reduced further"
            return f"`{repro / d['id']}/{files[0] if files else ''}` ({shrunk})"
    return None


def build(folder: Path, full_report: str = "") -> str:
    verdict, checks = _proofs(folder)
    shown = sorted(checks, key=lambda c: _ORDER.get(c[1]["verdict"], 9))
    lines = [MARKER, f"## fixwitness: **{verdict}**", ""]
    worst = next((c for c in shown if c[1]["verdict"] == verdict), shown[0] if shown else None)
    if worst is None:
        lines.append("Nothing was checked.")
    else:
        target, proof, path = worst
        code = proof.get("reason_code")
        lines.append(f"{_sentence(verdict, target, proof)} (`{target}`" + (f", `{code}`" if code else "") + ")")
        if proof.get("coverage"):
            lines += ["", f"Coverage: {proof['coverage']}"]
        small = _smallest(proof, path)
        if small:
            lines += ["", f"Smallest input: {small}"]
        if verdict in ("FAIL", "REVIEW"):
            lines += ["", "Reproduce: download the `fixwitness-proof` artifact of this run, then "
                          "`fixwitness replay <path>/proof.json`."]
    lines += ["", *MEANING]
    if full_report:
        lines += ["", "<details><summary>Full report</summary>", "", full_report.strip(), "", "</details>"]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    folder = Path(argv[0] if argv else ".fixwitness")
    report = folder / "report.md"
    text = build(folder, report.read_text(encoding="utf-8") if report.is_file() else "")
    if len(text) > 60000:
        text = text[:60000] + "\n\n(truncated; the full report is in the job summary and the fixwitness-proof artifact)\n"
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
