"""One untuned run of fixwitness dbt-impact on the frozen real dbt diffs (cases.csv).
Per case: real dbt (deps, seed, docs generate) on parent and commit; dbt-impact with the catalog; one JSON per case in OUT.
Rules fixed before the run (19 Dec 2026): --max-cases 50, seed 1337, 300 s limit per dbt-impact call, 900 s per compile.
Case verdict from the models with role 'edited': any DIFFERS -> FAIL; all SAME -> PASS; anything else (UNVERIFIED, timeout,
compile failure, no edited model found) -> NOT_DEFINITE with the reason.
Usage: run_real.py OUT_DIR [CASE_ID ...]"""
import csv, json, os, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
here = Path(__file__).parent
out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
only = set(sys.argv[2:])
REPOS = Path(os.environ.get("REPOS", "/home/user/repos"))
cases = [r for r in csv.DictReader(open(here / "cases.csv")) if not only or r["id"] in only]
def sh(cmd, timeout):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout); return r.returncode, r.stdout, r.stderr
    except subprocess.TimeoutExpired: return 124, "", "timeout"
def one(c):
    d = out / c["id"]; res = d / "result.json"
    if res.exists(): return
    d.mkdir(parents=True, exist_ok=True); t0 = time.time()
    rec = {"id": c["id"], "repo": c["repo"], "sha": c["sha"], "files": c["files"]}
    repo = REPOS / c["repo"]
    cs = []
    for side, sha in (("old", c["parent"]), ("new", c["sha"])):
        rc, o, e = sh([sys.executable, str(here / "dbt_compile.py"), str(repo), sha, str(d / side)], 900)
        rec[f"compile_{side}"] = (o.strip().splitlines() or [e[-200:]])[-1]
        cs.append(o.strip().startswith("OK"))
    if not all(cs):
        rec.update(verdict="NOT_DEFINITE", why="dbt compile failed: " + " | ".join([rec["compile_old"], rec["compile_new"]]))
    else:
        cmd = [sys.executable, "-m", "fixwitness.dbtimpact", "--base-manifest", str(d / "old/target/manifest.json"), "--base-catalog", str(d / "old/target/catalog.json"),
               "--manifest", str(d / "new/target/manifest.json"), "--catalog", str(d / "new/target/catalog.json"), "--max-cases", "50", "--seed", "1337",
               "--json", "--out", str(d / "proof")]
        rc, o, e = sh(cmd, 300)
        if rc == 124: rec.update(verdict="NOT_DEFINITE", why="dbt-impact timeout 300s")
        else:
            try: j = json.loads(o)
            except Exception: j = None
            if j is None: rec.update(verdict="NOT_DEFINITE", why="no JSON: " + e[-200:])
            else:
                ms = [m for m in j.get("models", []) if m.get("role") == "edited"]
                rec["overall"] = j.get("status"); rec["models"] = [{k: (str(v)[:300]) for k, v in m.items() if k in ("model", "status", "reason_code", "reason", "inputs_source", "proved", "inputs")} for m in ms]
                st = {m["status"] for m in ms}
                if "DIFFERS" in st: rec.update(verdict="FAIL", why="DIFFERS")
                elif ms and st == {"SAME"}: rec.update(verdict="PASS", why="SAME")
                elif not ms: rec.update(verdict="NOT_DEFINITE", why="no edited model compared (" + str(j.get("reason") or j.get("status")) + ")")
                else: rec.update(verdict="NOT_DEFINITE", why=";".join(sorted({m.get("reason_code") or m["status"] for m in ms if m["status"] != "SAME"})))
    rec["seconds"] = round(time.time() - t0)
    res.write_text(json.dumps(rec, indent=1)); print(c["id"], rec["verdict"], rec["why"][:80], rec["seconds"], flush=True)
with ThreadPoolExecutor(int(os.environ.get("JOBS", "4"))) as ex: list(ex.map(one, cases))
