"""Step 2 runner: runs `fixwitness verify before.py after.py --json` once per frozen case.
Same CLI a user would run (no function name, no adapter flag). Writes a verdict CSV.
Usage: python run_step2.py OUT.csv [--named]   (--named: pass FILE.py:FUNCTION via the engine API)   (needs fixwitness importable, e.g. PYTHONPATH=src)
"""
import csv, glob, json, os, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
COLS = ["id", "row", "counts_toward_outside", "label", "label_author", "status", "verdict", "rc", "reason"]

def run(case_dir, func=None):
    if func:  # engine API with FILE.py:FUNCTION on both sides (the CLI `verify` rejects FILE:FUNC paths)
        sys.path.insert(0, os.path.join(HERE, "..", "..", "src"))
        from fixwitness.equiv.engine import verify_change
        try:
            r = verify_change(os.path.join(case_dir, "after.py") + ":" + func, None,
                              os.path.join(case_dir, "before.py") + ":" + func, None, None, 3, False, None)
        except Exception as e:
            return "ERROR", "", -1, f"{type(e).__name__}: {e}"[:200]
        return r.get("status", ""), r.get("verdict", ""), 0, str(r.get("reason") or r.get("difference") or "")[:200]
    cmd = [sys.executable, "-m", "fixwitness", "verify", os.path.join(case_dir, "before.py"),
           os.path.join(case_dir, "after.py"), "--json"]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    except subprocess.TimeoutExpired:
        return "TIMEOUT", "", -1, "timeout 300s"
    try:
        r = json.loads(p.stdout)
        return r.get("status", ""), r.get("verdict", ""), p.returncode, str(r.get("reason", ""))[:200]
    except Exception:
        return "ERROR", "", p.returncode, (p.stderr or p.stdout)[-200:].replace("\n", " ")

def main(out, named=False):
    rows = []
    for grp in ("cases", "mutation", "controls"):
        for p in sorted(glob.glob(os.path.join(HERE, grp, "*", "meta.json"))):
            m = json.load(open(p)); d = os.path.dirname(p)
            st, v, rc, why = run(d, (m.get("function") or m.get("base_function")) if named else None)
            rows.append({"id": m["id"], "row": m["row"], "counts_toward_outside": m["row"] == "outside",
                         "label": m["label"], "label_author": m["label_author"], "status": st,
                         "verdict": v, "rc": rc, "reason": why})
            print(m["id"], m["row"], st, flush=True)
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, COLS); w.writeheader(); w.writerows(rows)

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "step2_verdicts.csv", "--named" in sys.argv)
