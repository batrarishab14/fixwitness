"""Beachhead study: "I changed or migrated this DataFrame code: did my numbers change?" (pandas, PySpark).

    python benchmark/dataframes/run.py            # writes results.csv and RESULTS.md next to this file
    python benchmark/dataframes/run.py --no-fw    # ground truth and sample-diff only (fast)

Reuses the generators, sampling and fixwitness wrapper of benchmark/mutation/run.py, so the data and
the methods are the same as the SQL study. What is new here:
  * the SAME two jobs (M10 orders/customers report, M11 events report) written in PySpark as well as
    pandas (models/M10_spark, models/M11_spark; the pandas originals are benchmark/mutation/models);
  * a migration check: the pandas original (before) against its PySpark port (after), which should
    be the same output if the port is correct.
Ground truth is always the FULL generated data. A mutant with identical full output is "equivalent"
and left out of recall. Methods are judged on the 50-row sample, as in the SQL study.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import csv
import importlib.util
import hashlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MUT_DIR = HERE.parent / "mutation"

spec = importlib.util.spec_from_file_location("mutation_run", MUT_DIR / "run.py")
mut = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mut)  # brings gen, SEED, SAMPLE_ROWS, canon, fixwitness(), wilson()

_SPARK = None


def spark():
    global _SPARK
    if _SPARK is None:
        from pyspark.sql import SparkSession
        _SPARK = (SparkSession.builder.master("local[2]")
                  .config("spark.ui.enabled", "false")
                  .config("spark.sql.shuffle.partitions", "4")
                  .getOrCreate())
        _SPARK.sparkContext.setLogLevel("ERROR")
    return _SPARK


def is_spark(path: Path) -> bool:
    return "pyspark" in path.read_text()


def execute(path: Path, files: dict):
    """-> ('ok', (cols, rows)) or ('error', message); same contract as mutation/run.py."""
    try:
        if is_spark(path):
            s = spark()
            spec_ = importlib.util.spec_from_file_location("spk_" + hashlib.md5(str(path).encode()).hexdigest()[:8], path)
            mod = importlib.util.module_from_spec(spec_)
            spec_.loader.exec_module(mod)
            dfs = {k: s.read.csv(str(v), header=True, inferSchema=True) for k, v in files.items()}
            out = mod.report(**dfs)
            return "ok", mut.canon(out.columns, [tuple(r) for r in out.collect()])
        return "ok", mut.run_py(path, files, "report")
    except Exception as e:
        return "error", f"{type(e).__name__}: {str(e).splitlines()[0][:160]}"


def make_data(gid: str):
    """Same seed rule as mutation/run.py: generator M10/M11 with seed SEED + 10/11."""
    d = mut.WORK / "dataframes" / gid
    tables = mut.gen.GENERATORS[gid[:3]](mut.SEED + int(gid[1:3]))
    out = {}
    for name, (header, rows) in tables.items():
        full, samp = d / "full" / f"{name}.csv", d / "sample" / f"{name}.csv"
        mut.write_csv(full, header, rows)
        mut.write_csv(samp, header, rows[:mut.SAMPLE_ROWS])
        out[name] = (full, samp)
    return out


BUDGET_SECONDS = 300  # PySpark checks start one JVM per generated case: cap each check's time


def fixwitness_budgeted(model, variant, orig, sample_files):
    """mutation/run.py's fixwitness() with --time-budget for checks that use PySpark (cache-keyed separately)."""
    if not (is_spark(variant["path"]) or is_spark(orig["path"])):
        return mut.fixwitness(model, variant, orig, sample_files, True)
    key = hashlib.sha256(b"budget|" + str(BUDGET_SECONDS).encode() + b"|" + orig["path"].read_bytes()
                         + variant["path"].read_bytes() + b"".join(p.read_bytes() for p in sample_files.values())
                         ).hexdigest()[:24]
    cache = mut.WORK / "cache" / f"df_{key}.json"
    if cache.exists():
        import json
        return json.loads(cache.read_text())
    import subprocess, time, json
    out_dir = mut.WORK / "fw_df" / model["id"] / variant["name"]
    cmd = [sys.executable, "-m", "fixwitness", "check", "--before", str(orig["path"]), "--after", str(variant["path"]),
           "--json", "--out-dir", str(out_dir), "--function", "report", "--time-budget", str(BUDGET_SECONDS),
           "--workers", "4"]
    for n, p in sample_files.items():
        cmd += ["--table", f"{n}={p}"]
    t0 = time.time()
    p = subprocess.run(cmd, capture_output=True, text=True, cwd=mut.WORK)
    secs = round(time.time() - t0, 1)
    try:
        d = json.loads(p.stdout)
        res = {"verdict": d["verdict"], "reason": (d["reasons"] or [""])[0][:200], "seconds": secs}
    except Exception:
        res = {"verdict": "NO_VERDICT", "reason": (p.stderr or "").strip().splitlines()[-1][:200] if p.stderr.strip() else "", "seconds": secs}
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(res))
    return res


def load(base: Path, only):
    mut.HERE = base
    return mut.load_models(only)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-fw", action="store_true")
    ap.add_argument("--jobs", type=int, default=3)
    args = ap.parse_args()

    families = []  # (family, model)
    for m in load(MUT_DIR, ["M10", "M11"]):
        families.append(("pandas", m))
    for m in load(HERE, None):
        families.append(("pyspark", m))
    # migration: pandas original (before) vs its PySpark port (after), per job
    spark_orig = {m["id"][:3]: m["variants"][0] for f, m in families if f == "pyspark"}

    rows, jobs = [], []
    for fam, m in families:
        gid = m["id"]
        tables = make_data(gid)
        full_f = {k: v[0] for k, v in tables.items()}
        samp_f = {k: v[1] for k, v in tables.items()}
        orig = m["variants"][0]
        ok_full = execute(orig["path"], full_f)
        ok_samp = execute(orig["path"], samp_f)
        variants = [(v, "pandas" if fam == "pandas" else "pyspark") for v in m["variants"][1:]]
        mig = None
        if fam == "pandas":
            mig = {"model": m, "name": "spark_port", "kind": "migration",
                   "mistake": "migration: pandas original vs its PySpark port",
                   "path": spark_orig[gid[:3]]["path"]}
            variants.append((mig, "migration"))
        for v, label in variants:
            vfull = execute(v["path"], full_f)
            vsamp = execute(v["path"], samp_f)
            if ok_full[0] != "ok":
                truth = "orig-crash"
            elif vfull[0] != "ok":
                # a variant that crashes on the full data is a change in what the code does
                truth = "mutant-changes" if v["kind"] == "mutant" else "crash"
            elif vfull[1] == ok_full[1]:
                truth = "same"
            else:
                truth = "changed"
            if v["kind"] == "mutant" and truth == "same":
                truth = "equivalent"
            if v["kind"] == "mutant" and truth == "changed":
                truth = "mutant-changes"
            flag_s = (vsamp[0] != "ok") or (ok_samp[0] == "ok" and vsamp[1] != ok_samp[1])
            rows.append({"family": label, "model": gid, "variant": v["name"], "kind": v["kind"],
                         "truth": truth, "sample_diff_flags": int(flag_s), "fw_verdict": "", "fw_reason": "",
                         "fw_seconds": "", "mistake": v["mistake"], "_orig": orig, "_v": v,
                         "_samp": {k: str(p) for k, p in samp_f.items()}, "_model": m})
            print(f"{gid:10} {v['name']:28} truth={truth:15} sample_diff={int(flag_s)}", flush=True)

    if not args.no_fw:
        def job(r):
            res = fixwitness_budgeted(r["_model"], r["_v"], r["_orig"], {k: Path(p) for k, p in r["_samp"].items()})
            return r, res
        with cf.ThreadPoolExecutor(max_workers=args.jobs) as ex:
            for r, res in ex.map(job, rows):
                r["fw_verdict"], r["fw_reason"], r["fw_seconds"] = res["verdict"], res["reason"], res["seconds"]
                print(f"{r['model']:10} {r['variant']:28} fixwitness={r['fw_verdict']} ({r['fw_seconds']} s)", flush=True)

    write_outputs(rows, args.no_fw)


FIELDS = ["family", "model", "variant", "kind", "truth", "sample_diff_flags", "fw_verdict", "fw_reason", "fw_seconds", "mistake"]


def write_outputs(rows, no_fw):
    with open(HERE / "results.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    o = ["# Beachhead: pandas vs PySpark, did my numbers change?", "",
         "Generated by `python benchmark/dataframes/run.py`; every number is computed from `results.csv`. "
         "Data: benchmark/mutation generators, seed 20261130; the sample is the first 50 rows. "
         "Spark: local[2], Spark 3.5.3, Java 21. Ground truth: FULL generated data.", ""]
    for fam in ("pandas", "pyspark", "migration"):
        sub = [r for r in rows if r["family"] == fam]
        mut_ = [r for r in sub if r["truth"] == "mutant-changes"]
        same = [r for r in sub if r["kind"] == "rewrite" and r["truth"] == "same"]
        bad = [r for r in sub if r["kind"] in ("rewrite", "migration") and r["truth"] == "changed"]
        if fam == "migration":
            same = [r for r in sub if r["truth"] == "same"]
            bad = [r for r in sub if r["truth"] == "changed"]
        o.append(f"## {fam}")
        o.append("")
        o.append(f"- Non-equivalent mutants: {len(mut_)}; correct rewrites / ports (same output): {len(same)}; "
                 f"changed-output rewrites: {len(bad)}; crashes: {sum(1 for r in sub if r['truth'] == 'crash')}.")
        if not no_fw:
            fw_caught = sum(1 for r in mut_ if r["fw_verdict"] == "FAIL")
            fw_rev = sum(1 for r in mut_ if r["fw_verdict"] == "REVIEW")
            fw_fa = sum(1 for r in same if r["fw_verdict"] == "FAIL")
            fw_bad_caught = sum(1 for r in bad if r["fw_verdict"] == "FAIL")
            o.append(f"- fixwitness: caught {fw_caught}/{len(mut_)} mutants as FAIL (+{fw_rev} as REVIEW); "
                     f"false alarms {fw_fa}/{len(same)}; changed-output rewrites flagged {fw_bad_caught}/{len(bad)}.")
        sd_caught = sum(1 for r in mut_ if r["sample_diff_flags"])
        sd_fa = sum(1 for r in same if r["sample_diff_flags"])
        o.append(f"- sample diff: caught {sd_caught}/{len(mut_)}; false alarms {sd_fa}/{len(same)}.")
        o.append("")
    o.append("## Per variant")
    o.append("")
    o.append("| family | model | variant | kind | truth (full data) | sample diff | fixwitness | mistake |")
    o.append("|---|---|---|---|---|---|---|---|")
    for r in rows:
        o.append(f"| {r['family']} | {r['model']} | {r['variant']} | {r['kind']} | {r['truth']} | "
                 f"{'flag' if r['sample_diff_flags'] else 'pass'} | {r['fw_verdict'] or '-'} | {r['mistake']} |")
    (HERE / "RESULTS.md").write_text("\n".join(o) + "\n")
    print("wrote", HERE / "results.csv", HERE / "RESULTS.md")


if __name__ == "__main__":
    main()
