"""The proof card: the result in two or three lines a stranger can read in under a minute.

PASS: "no difference on N generated inputs (seed S)" and the one command that reruns it.
FAIL/REVIEW: how many inputs differ, plus the same replay command (the counterexample itself is shown by the
caller). It states only what was measured: the generated input kinds, not a formal proof of equivalence.
"""

from __future__ import annotations

from pathlib import Path


def _counts(proof: dict) -> tuple[int, int, int]:
    b = proof.get("behavior") or {}
    n = int(b.get("valid_inputs") or 0)
    return n, int(b.get("identical") or 0), int(b.get("changed") or 0)


def replay_command(proof_path: Path | str) -> str:
    return f"fixwitness replay {proof_path}"


def card_lines(proof: dict, proof_path: Path | str | None, target: str = "") -> list[str]:
    """Plain-text card lines (no Markdown) for one check."""
    verdict = proof.get("verdict", "INCONCLUSIVE")
    n, same, changed = _counts(proof)
    seed = (proof.get("config") or {}).get("seed")
    seed_txt = f", seed {seed}" if seed is not None else ""
    name = f" `{target}`" if target else ""
    if verdict == "PASS":
        head = (f"Same output as the base version on all {n} generated inputs{seed_txt}{name}." if n
                else f"Same output as the base version on every compared input{seed_txt}{name}.")
        tail = "Not a formal proof: only the input kinds fixwitness generated were tested."
    elif verdict in ("FAIL", "REVIEW"):
        head = (f"Output differs from the base version on {changed} of {n} generated inputs{seed_txt}{name}." if n
                else f"Output differs from the base version{seed_txt}{name}.")
        tail = ("The data you gave it has this kind of input." if verdict == "FAIL"
                else "Only on edge cases your sample data does not contain today.")
    else:
        return [f"No verdict{name}: " + ((proof.get("reasons") or ["nothing comparable was found"])[0]).rstrip(".") + "."]
    lines = [head, tail]
    if proof_path is not None and verdict != "INCONCLUSIVE":
        lines.append(f"Replay: {replay_command(proof_path)}")
    return lines
