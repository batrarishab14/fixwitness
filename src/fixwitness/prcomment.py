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

from fixwitness.proofcard import card_lines  # noqa: E402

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
    picked = _pick(proof)
    if verdict in ("FAIL", "REVIEW") and picked and picked.get("explanation"):
        return picked["explanation"].rstrip(".") + "."
    if reasons:
        return reasons[0][:1].upper() + reasons[0][1:].rstrip(".") + "."
    if verdict == "PASS":
        return "No compared input gave a different output."
    return "No verdict could be reached."


def _pick(proof: dict) -> dict | None:
    """The difference to show: prefer one reduced to its smallest input, else the first real one."""
    real = [d for d in proof.get("differences", []) if d.get("kind") != "review"]
    return next((d for d in real if d.get("shrunk")), real[0] if real else None)


def _clip(text: str, lines: int = 6, width: int = 100) -> str:
    rows = [r[:width] + ("..." if len(r) > width else "") for r in text.strip().splitlines()]
    if len(rows) > lines:
        rows = rows[:lines] + [f"... ({len(rows) - lines} more rows)"]
    return "\n".join(rows) if rows else "(empty)"


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _input_text(case: Path) -> str | None:
    """The counterexample input as readable text: each table of input.json as CSV, else the first input* file."""
    for f in sorted(case.glob("input*")):
        raw = _read(f)
        if raw is None:
            continue
        try:
            tables = json.loads(raw).get("tables")
        except (ValueError, AttributeError):
            tables = None
        if isinstance(tables, dict) and tables:
            return "\n".join(f"-- {name}\n{_clip(str(csv))}" for name, csv in tables.items())
        return _clip(raw)
    return None


def _example(proof: dict, proof_path: Path) -> list[str]:
    """The counterexample: input, old output, new output (empty when the proof has no repro folder)."""
    d = _pick(proof)
    case = proof_path.parent / "repro" / d["id"] if d else None
    if d is None or case is None or not case.is_dir():
        return []
    shrunk = "reduced to the rows that still show it" if d.get("shrunk") else "not reduced further"
    out = ["", f"**Counterexample** ({shrunk}; case `{d['id']}`)"]
    text = _input_text(case)
    if text:
        out += ["", "Input:", "```", text, "```"]
    old, new = _read(case / "original.csv"), _read(case / "fix.csv")
    if old is not None or new is not None:
        out += ["", "| Old output (base) | New output (this PR) |", "|---|---|",
                f"| `{_oneline(old)}` | `{_oneline(new)}` |"]
    for line in (d.get("details") or [])[:3]:
        out.append(f"- {line}")
    out += ["", f"Smallest input file: `{case}/input*`"]
    return out


def _oneline(text: str | None) -> str:
    if text is None:
        return "(not recorded)"
    rows = text.strip().splitlines()
    if len(rows) <= 1:
        return "(no rows)"
    return " / ".join(r[:40] for r in rows[1:4]) + (f" / ... (+{len(rows) - 4})" if len(rows) > 4 else "")


def _scope(proof: dict) -> list[str]:
    b = proof.get("behavior") or {}
    out = []
    if b.get("valid_inputs"):
        out.append(f"**Covered:** {b['valid_inputs']} generated inputs compared old vs new: "
                   f"{b.get('identical', 0)} identical, {b.get('changed', 0)} changed.")
    if proof.get("coverage"):
        out.append(f"**Coverage:** {proof['coverage']}")
    lim = [x for x in proof.get("limitations") or [] if "differential" in x or "outside" in x]
    if lim:
        out.append("**Not covered:** " + " ".join(lim))
    return out


def bump_kind(actor: str = "", head_ref: str = "") -> str:
    """'Dependabot' or 'Renovate' when the pull request comes from that bot, else ''."""
    a, r = actor.lower(), head_ref.lower()
    if "dependabot" in a or r.startswith("dependabot/"):
        return "Dependabot"
    if "renovate" in a or r.startswith("renovate/"):
        return "Renovate"
    return ""


def bump_note(bot: str, checked: int) -> str:
    base = f"This is a {bot} dependency update. "
    if checked:
        return (base + "fixwitness compared the old and new version of the SQL, dbt or DataFrame code this pull "
                "request changed. It did not run your code on the new library version.")
    return (base + "No SQL, dbt or DataFrame file changed, so nothing was compared. To check what the new library "
            "version does to your models, run `fixwitness check --dbt-upgrade OLD NEW` (dbt) or `fixwitness equiv`.")


def build(folder: Path, full_report: str = "", bump: str = "") -> str:
    verdict, checks = _proofs(folder)
    shown = sorted(checks, key=lambda c: _ORDER.get(c[1]["verdict"], 9))
    lines = [MARKER, f"## fixwitness: **{verdict}**", ""]
    worst = next((c for c in shown if c[1]["verdict"] == verdict), shown[0] if shown else None)
    if worst is None:
        lines.append("Nothing was checked: no SQL, dbt, DataFrame or script file changed.")
        if bump:
            lines += ["", bump_note(bump, 0)]
    else:
        target, proof, path = worst
        code = proof.get("reason_code")
        lines.append(f"{_sentence(verdict, target, proof)} (`{target}`" + (f", `{code}`" if code else "") + ")")
        if verdict == "PASS" and proof.get("caveat"):
            lines += ["", f"**Caveat:** {proof['caveat']}. If the real table does not enforce these constraints, treat this as a failure."]
        cl = card_lines(proof, path if path.is_file() else None)
        lines += ["", "> " + "  \n> ".join(f"Replay: `{c[8:]}`" if c.startswith("Replay: ") else c for c in cl)]
        if bump:
            lines += ["", bump_note(bump, len(checks))]
        if len(checks) > 1:
            lines += ["", "Checked: " + ", ".join(f"`{t}` {p['verdict']}" for t, p, _ in shown)]
        if verdict in ("FAIL", "REVIEW"):
            lines += _example(proof, path)
        lines += ["", *_scope(proof)]
        if verdict in ("PASS", "FAIL", "REVIEW"):
            lines += ["", "The proof file is in the `fixwitness-proof` artifact of this run; download it and run "
                          "`fixwitness replay <path>/proof.json` to get the same result."]
    lines += ["", "<details><summary>What PASS, REVIEW and FAIL mean</summary>", "", *MEANING, "", "</details>"]
    if full_report:
        lines += ["", "<details><summary>Full report</summary>", "", full_report.strip(), "", "</details>"]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    folder = Path(argv[0] if argv else ".fixwitness")
    report = folder / "report.md"
    import os
    bump = bump_kind(os.environ.get("GITHUB_ACTOR", ""), os.environ.get("GITHUB_HEAD_REF", ""))
    text = build(folder, report.read_text(encoding="utf-8") if report.is_file() else "", bump)
    if len(text) > 60000:
        text = text[:60000] + "\n\n(truncated; the full report is in the job summary and the fixwitness-proof artifact)\n"
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
