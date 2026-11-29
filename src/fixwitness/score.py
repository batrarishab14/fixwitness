"""Confidence score.

The score is a transparent heuristic, not the probability that the fix is correct.

* It is 0 when the check fails: any valid input changed, the fix is still exploitable, or it
  still fails on the incident input.
* Evidence strength uses the "rule of three": if the fix gives identical output on n
  independent inputs, the 95% upper bound on the share of such inputs it would change is
  about 3/n. Evidence strength is therefore 1 - 3/n.
* Claims must be demonstrated on the original: that an attack payload worked on it (security
  fixes) and/or that the incident input broke it (repairs). If a claim could not be
  demonstrated, "the fix resolves it" is unproven and the score is multiplied by 0.7.

score = round(100 * evidence_strength * reproduction_factor)

n counts the smaller of the identical inputs and the distinct (column, category) kinds of change they cover.
The proof carries a `limitation` sentence (a PASS is not a proof; the study's measured miss rate), and the
report prints it under every PASS.
"""

from __future__ import annotations

UNREPRODUCED_FACTOR = 0.7
HIGH = 90
MEDIUM = 75

METHOD = (
    "score = 100 x (1 - 3/n) x r, where n is the number of valid inputs that gave identical "
    "output (rule of three) and r is 1.0 if every claim was demonstrated on the original (the exploit "
    "worked on it, the incident input broke it), else 0.7. 0 if any valid input changed, the fix is "
    "still exploitable or it still fails on the incident input. A heuristic, not a probability."
)


LIMITATION = (
    "Not a proof. The inputs are variations of the first rows of your sample. In the real-package study, fixwitness "
    "flagged about a third of known bug fixes (22 of 63 hand-confirmed); most misses were bugs whose rows the sample "
    "did not contain. A PASS means no difference was found on these inputs."
)


def confidence(verdict: str, identical_valid: int, reproduced: bool, kinds: int | None = None) -> dict:
    """`kinds`: how many different (column, category) kinds of change the identical inputs covered. A hundred
    variations of one cell are not a hundred independent pieces of evidence, so the rule of three counts the
    smaller of the two numbers."""
    inputs = identical_valid
    if kinds is not None and kinds > 0:
        identical_valid = min(identical_valid, kinds)
    if verdict != "PASS" or identical_valid <= 0:
        return {
            "score": 0,
            "level": "NONE",
            "components": {
                "valid_inputs_identical": identical_valid,
                "evidence_strength": 0.0,
                "reproduction_factor": 1.0 if reproduced else UNREPRODUCED_FACTOR,
                "original_exploit_reproduced": reproduced,
            },
            "method": METHOD,
            "limitation": LIMITATION,
        }
    evidence = max(0.0, 1.0 - 3.0 / identical_valid)
    factor = 1.0 if reproduced else UNREPRODUCED_FACTOR
    score = round(100 * evidence * factor)
    level = "HIGH" if score >= HIGH else "MEDIUM" if score >= MEDIUM else "LOW"
    return {
        "score": score,
        "level": level,
        "components": {
            "valid_inputs_identical": inputs,
            "kinds_of_change_checked": identical_valid,
            "evidence_strength": round(evidence, 3),
            "reproduction_factor": factor,
            "original_exploit_reproduced": reproduced,
        },
        "method": METHOD,
        "limitation": LIMITATION,
    }
