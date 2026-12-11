#!/usr/bin/env python3
"""Run the standalone-check acceptance spec (20 cases) against the installed fixwitness.

  python3 benchmark/standalone_spec/run_spec.py           # table + exit 1 on any spec failure
  python3 benchmark/standalone_spec/run_spec.py --json    # machine-readable

Two layers per case:
  verdict : did fixwitness say equivalent/different as the manifest expects? (works today)
  flags   : WARN_FINOPS flags (cartesian, fan_out, dropped_filter). Needs fixwitness.finops.check_finops
            (contract in README.md)\n  --baseline : also run scripts/check_benchmark_numbers.py (BASELINE.md, ~15 min) and require exit 0. Reported as NOT_IMPLEMENTED until that module exists.
Controls must raise no flag and no difference. Nothing is tuned: the result is whatever the code says.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "src"))


NO_SCHEMA = "--no-schema" in sys.argv   # SQL cases run through verify_sql with NO schema file (inferred)


def load_manifest():
    return json.loads((HERE / "manifest.json").read_text(encoding="utf-8"))


def run_case(case, manifest):
    """-> {"verdict": "equivalent"|"different"|"error", "detail": str}"""
    old, new = HERE / case["old"], HERE / case["new"]
    try:
        if case["stack"] == "sql":
            if NO_SCHEMA:   # the user-facing path: `fixwitness verify old.sql new.sql`, schema inferred from the SQL
                from fixwitness.standalone import verify_sql
                rec = verify_sql(old.read_text(encoding="utf-8"), new.read_text(encoding="utf-8"), None, None, 200)
                return {"verdict": "error" if rec["verdict"] == "unverified" else rec["verdict"], "detail": rec.get("detail", "")[:120]}
            from fixwitness import sqlequiv
            schema = sqlequiv.parse_schema((HERE / manifest["schemas"][case["schema"]]).read_text(encoding="utf-8"))
            rec = sqlequiv.check_equivalence(old.read_text(encoding="utf-8"), new.read_text(encoding="utf-8"), schema, max_inputs=200)
            return {"verdict": rec["verdict"], "detail": ""}
        from fixwitness.equiv.engine import verify_change
        res = verify_change(f"{new}:f", None, f"{old}:f", case["schema"], None, 3, False, case["stack"])
        v = {"PASS": "equivalent", "FAIL": "different"}.get(res["verdict"], "error")
        return {"verdict": v, "detail": res.get("reason", "") if v == "error" else ""}
    except Exception as exc:  # reported, never hidden
        return {"verdict": "error", "detail": f"{type(exc).__name__}: {exc}"}


def run_flags(case, manifest):
    """-> set of flags, or None when fixwitness.finops is not implemented yet."""
    try:
        from fixwitness import finops
    except ImportError:
        return None
    schema_file = manifest["schemas"].get(case["schema"]) if case["stack"] == "sql" else None
    schema_text = (HERE / schema_file).read_text(encoding="utf-8") if schema_file else None
    return set(finops.check_finops(case["stack"], (HERE / case["old"]).read_text(encoding="utf-8"),
                                   (HERE / case["new"]).read_text(encoding="utf-8"), schema_text or case["schema"]))


def gates(rows, m):
    """Encode the owner's gates (10 Dec): >=9/10 bug pairs caught, 0/10 controls flagged, FinOps flags match."""
    G = m["gates"]
    bugs = [r for r in rows if r["role"] == "bug"]
    ctl = [r for r in rows if r["role"] == "control"]
    fin = [r for r in rows if r["role"] == "finops"]
    caught = sum(r["verdict_ok"] for r in bugs)
    flagged = sum((r["got"] != "equivalent") or bool(r["got_flags"]) for r in ctl)
    fin_ok = sum(bool(r["flags_ok"]) for r in fin)
    out = {"bugs_caught": caught, "bugs_total": len(bugs), "controls_flagged": flagged, "controls_total": len(ctl),
           "finops_ok": fin_ok, "finops_total": len(fin), "finops_implemented": all(r["flags_ok"] is not None for r in fin)}
    out["pass"] = (caught >= G["standalone_bugs_min"] and flagged <= G["controls_flagged_max"] and fin_ok == len(fin)
                   and len(bugs) == G["standalone_bugs_total"] and len(ctl) == G["controls_total"])
    return out


def gate_text(g):
    fin = "FinOps flags NOT IMPLEMENTED" if not g["finops_implemented"] else f"FinOps {g['finops_ok']}/{g['finops_total']}"
    return (f"GATES: bugs caught {g['bugs_caught']}/{g['bugs_total']} (need >=9); controls flagged {g['controls_flagged']}/"
            f"{g['controls_total']} (need 0); {fin}; overall {'PASS' if g['pass'] else 'NOT PASSING'}")


def main(argv):
    m = load_manifest()
    rows = []
    for c in m["cases"]:
        r = run_case(c, m)
        flags = run_flags(c, m)
        verdict_ok = r["verdict"] == c["expected"]
        flags_ok = None if flags is None else flags == set(c["expect_flags"])
        rows.append({"id": c["id"], "stack": c["stack"], "role": c["role"], "expected": c["expected"], "got": r["verdict"],
                     "verdict_ok": verdict_ok, "expect_flags": c["expect_flags"],
                     "got_flags": None if flags is None else sorted(flags), "flags_ok": flags_ok, "detail": r["detail"]})
    if "--json" in argv:
        print(json.dumps(rows, indent=1))
    else:
        print(f"{'id':4} {'stack':7} {'role':8} {'expected':10} {'got':10} verdict  flags")
        for r in rows:
            fl = "NOT_IMPLEMENTED" if r["flags_ok"] is None else ("ok" if r["flags_ok"] else f"WRONG got={r['got_flags']}")
            print(f"{r['id']:4} {r['stack']:7} {r['role']:8} {r['expected']:10} {r['got']:10} {'ok' if r['verdict_ok'] else 'FAIL':7}  {fl}  {r['detail'][:60]}")
        print("\n" + gate_text(gates(rows, m)))
    g = gates(rows, m)
    if "--baseline" in argv:
        import subprocess
        rc = subprocess.call([sys.executable, str(HERE.parents[1] / "scripts" / "check_benchmark_numbers.py")],
                             env={**__import__("os").environ, "PYTHONPATH": str(HERE.parents[1] / "src")})
        g["baseline_ok"] = rc == 0
    return 0 if g["pass"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
