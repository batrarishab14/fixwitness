"""The receipt fields every check carries, whichever way it was started.

`reason_code` says in one machine-readable word why the verdict is what it is; `coverage` says, in a sentence,
when the sample does not exercise the change (so a PASS that proves little says so in the receipt). Both are
derived from the finished proof and sit outside the hashed evidence, so proof_id of a proof, and the replay of a
proof made before these fields existed, are unchanged.
"""

from __future__ import annotations

REASON_CODES = (
    "NO_DIFFERENCE",      # PASS: every compared input gave identical output
    "SAMPLE_DIFFERS",     # FAIL: the sample as given differs
    "INPUT_DIFFERS",      # FAIL: a generated input of a kind the data has differs
    "STILL_EXPLOITABLE",  # FAIL: a security payload still works on the fix
    "INCIDENT_NOT_RESOLVED",  # FAIL: the recorded incident still fails or resolves wrongly
    "EDGE_CASE_ONLY",     # REVIEW: differs only on edge cases the data does not contain today
    "LIST_ORDER_ONLY",    # REVIEW: differs only in the order of lists built without ORDER BY
    "NOT_EXERCISABLE",    # INCONCLUSIVE: the sample does not reach what the change touched
    "NO_COMPARABLE_INPUT",  # INCONCLUSIVE: the original failed on every input
    "EXPECTED_CHANGE_ABSENT",  # INCONCLUSIVE: the change you expected did not show
)


def reason_code(proof: dict) -> str:
    v = proof["verdict"]
    if v == "PASS":
        return "NO_DIFFERENCE"
    if v == "REVIEW":
        return "LIST_ORDER_ONLY" if proof.get("list_order_only") else "EDGE_CASE_ONLY"
    if v == "FAIL":
        if (proof.get("security") or {}).get("fix_exploited"):
            return "STILL_EXPLOITABLE"
        inc = proof.get("incident")
        if inc and inc.get("status") in ("still-failing", "resolved-incorrectly"):
            return "INCIDENT_NOT_RESOLVED"
        for d in proof.get("differences", []):
            if d.get("kind") != "review" and (d.get("id") == "000" or "as given" in str(d.get("value") or "")):
                return "SAMPLE_DIFFERS"
        return "INPUT_DIFFERS"
    if (proof.get("exercise") or {}).get("findings"):
        return "NOT_EXERCISABLE"
    if not (proof.get("behavior") or {}).get("identical") and not (proof.get("behavior") or {}).get("changed"):
        return "NO_COMPARABLE_INPUT"
    return "EXPECTED_CHANGE_ABSENT"


def coverage(proof: dict) -> str | None:
    """A sentence when the sample does not exercise the change, else None."""
    ex = proof.get("exercise") or {}
    if not ex.get("findings"):
        return None
    from fixwitness.exercise import summary
    return summary(ex)


def fields(proof: dict) -> dict:
    """The field set common to every entry point: verdict, reason_code, coverage."""
    return {"verdict": proof["verdict"], "reason_code": proof.get("reason_code") or reason_code(proof),
            "coverage": proof["coverage"] if "coverage" in proof else coverage(proof)}
