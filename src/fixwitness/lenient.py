"""--lenient-dbt: a verdict for two dbt situations that otherwise stop `fixwitness check` with exit code 2.

1. No dbt model compiles differently between the two versions (a comment, whitespace, or an edit inside a branch
   for another adapter or another var setting). The compiled statements are identical, so on this adapter with
   these vars the change cannot alter any output: PASS, with that caveat written into the reason.
2. The sources the changed models read have no sample CSV (they load from a warehouse or an API). The two compiled
   manifests are compared on generated source inputs by dbt-impact (column types from the manifest, else inferred
   from the SQL), and the result is reported as PASS / FAIL_DIVERGENCE / INCONCLUSIVE with inputs_source
   "generated".

Only used when the flag is on; without it these situations raise the same errors, with the same messages, as before.
"""
from __future__ import annotations

import json
from pathlib import Path

EXIT = {"PASS": 0, "FAIL_DIVERGENCE": 1, "INCONCLUSIVE": 2}


def identical_result(adapter: str | None) -> dict:
    a = adapter or "duckdb"
    return {
        "verdict": "PASS",
        "lenient_dbt": True,
        "inputs_source": "none (identical compiled SQL)",
        "reasons": [f"PASS: the change does not alter any compiled model on {a} with the project's default vars "
                    "(compiled SQL identical); a branch for another adapter or another var setting was not checked"],
        "notes": ["--lenient-dbt: no dbt model's compiled SQL changed between the two versions"],
        "models": [],
    }


def generated_result(manifests: tuple, missing: list[str], out_dir: Path | None, max_cases: int = 200,
                     seed: int = 1337) -> dict:
    from fixwitness import dbtimpact
    as_arg = lambda m: m if isinstance(m, dict) else str(m)  # noqa: E731
    res = dbtimpact.dbt_impact(as_arg(manifests[0]), as_arg(manifests[1]), max_cases=max_cases, seed=seed,
                               out_dir=str(out_dir) if out_dir is not None else None)
    models = res.get("models") or []
    edited = [m for m in models if m.get("role") == "edited"] or models
    note = (f"dbt: no sample for {', '.join(missing)}; inputs were generated from the column types dbt and the SQL "
            "give (dbt-impact), not from your data")
    if any(m.get("status") == "DIFFERS" for m in edited):
        verdict = "FAIL_DIVERGENCE"
        first = next(m for m in edited if m.get("status") == "DIFFERS")
        reasons = [f"FAIL_DIVERGENCE on generated source inputs (no sample for: {', '.join(missing)}): "
                   f"{first['model']}: {first.get('reason') or 'output differs'}"]
    elif edited and all(m.get("status") == "SAME" for m in edited) and res.get("status") != "UNVERIFIED":
        verdict = "PASS"
        reasons = [f"PASS on generated source inputs (no sample for: {', '.join(missing)})"]
    elif not edited and res.get("status") == "SAME":
        verdict = "PASS"
        reasons = [f"PASS on generated source inputs (no sample for: {', '.join(missing)}): {res.get('reason', '')}".rstrip(": ")]
    else:
        verdict = "INCONCLUSIVE"
        bad = [m for m in edited if m.get("status") not in ("SAME", "DIFFERS")]
        detail = "; ".join(f"{m['model']}: {m.get('reason_code') or m.get('status')}: {m.get('reason', '')}"
                           for m in bad) or str(res.get("reason") or res.get("status"))
        reasons = [f"INCONCLUSIVE on generated source inputs (no sample for: {', '.join(missing)}): {detail}"]
    return {
        "verdict": verdict,
        "lenient_dbt": True,
        "inputs_source": "generated",
        "reason_code": next((m.get("reason_code") for m in edited if m.get("reason_code")), res.get("reason_code")),
        "reasons": reasons,
        "notes": [note],
        "models": [{k: m.get(k) for k in ("model", "role", "status", "reason_code", "reason", "record_path", "replay")
                    if m.get(k) is not None} for m in models],
    }


def direct(cfg, exc: Exception, args) -> int | None:
    """Print a verdict for a dbt situation --lenient-dbt handles and return the exit code; None: not handled."""
    from fixwitness.plan import NoCompiledChange, NoSourceSample
    out_dir = Path(getattr(args, "out_dir", None) or "fixwitness-out")
    if isinstance(exc, NoCompiledChange) and not cfg.dbt_upgrade:
        res = identical_result(exc.adapter)
    elif isinstance(exc, NoSourceSample):
        res = generated_result(exc.manifests, exc.missing, out_dir / "lenient-dbt", cfg.max_cases or 200,
                               cfg.seed if cfg.seed is not None else 1337)
    else:
        return None
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "lenient-dbt.json").write_text(json.dumps(res, indent=2, default=repr), encoding="utf-8")
    except OSError:
        pass
    if getattr(args, "json", False):
        print(json.dumps(res, indent=2, ensure_ascii=False, default=repr))
    else:
        print("\n".join(res["reasons"] + res["notes"]))
        for m in res["models"]:
            if m.get("replay"):
                print(f"replay {m['model']}: {m['replay']}")
        print(f"\nfixwitness {res['verdict']}")
    return EXIT[res["verdict"]]
