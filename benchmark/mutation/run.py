"""Mutation benchmark: "I changed or migrated this code: did my numbers change?"

    python benchmark/mutation/run.py            # writes results.csv and RESULTS.md next to this file

For every model under models/ (SQL on DuckDB, or a pandas function):
  * data: a seeded generator (gen.py) writes 1,000-5,000-row tables; the SAMPLE is the first 50 rows
    of each table, which is what a user would hand to a checker;
  * variants: correct rewrites (rewrites/*) and mutants, each one realistic mistake applied to the
    original (mutants.toml: text substitutions; some models also have whole files under mutants/);
  * ground truth: original and variant are run on the FULL data. A mutant whose output is identical
    on the full data is labelled "equivalent" and left out of recall. A correct rewrite whose output
    differs on the full data is a bug in the benchmark and aborts the run;
  * methods, all judged on the sample only:
      fixwitness        `fixwitness check --before original --after variant --table T=sample.csv`
                        flagged iff the verdict is FAIL
      sample diff       run both on the sample, flag iff the outputs differ ("run the sample only")
      reconciliation    run both on the sample, flag iff the row count or the sum of any numeric
                        column differs (the usual "counts and totals match" check)
      reconciliation    the same check, but on the full data (what a reconciliation would show
      on full data      if it were run on production; an upper bound for the sample-only checks)
Everything in RESULTS.md is computed from results.csv by this script.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import csv
import datetime as dt
import decimal
import hashlib
import importlib.util
import json
import math
import re
import subprocess
import sys
import time
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

import gen  # noqa: E402

WORK = HERE / ".work"
SEED = 20261130
SAMPLE_ROWS = 50
FW_TIMEOUT = 900

# mistake text starts with a short description; map it to a class for the per-class table
CLASS_RULES = [
    (r"count\(\*\)|count\(distinct|count\(user|count\(|nunique|size became|size vs|count\b", "count / count distinct / size"),
    (r"inner|left join|merge", "join type (inner vs left)"),
    (r"dropped filter|dropped step|filter|dedupe", "dropped or wrong filter / dedupe step"),
    (r"flipped comparison|off by one|off-by-one", "flipped comparison / off-by-one"),
    (r"rounding", "wrong rounding"),
    (r"datediff", "datediff argument order"),
    (r"null-unsafe|NULL", "NULL handling"),
    (r"window|frame|rows frame|partition|rank|sort|tie|top", "window / ranking"),
    (r"integer division", "integer division"),
    (r"mixed case|padding", "case / padding"),
    (r"fan-?out|NOT IN|anti-join|NOT EXISTS|EXISTS", "join fan-out / anti-join"),
]


def classify(mistake: str) -> str:
    head = mistake.split(":", 1)[0]
    for pat, name in CLASS_RULES:
        if re.search(pat, head, re.I):
            return name
    return "other"


# ---------------------------------------------------------------- data

def write_csv(path: Path, header, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        for r in rows:
            w.writerow(["" if v is None else v for v in r])


def make_data(mid: str, dirpath: Path):
    tables = gen.GENERATORS[mid](SEED + int(mid[1:]))
    out = {}
    for name, (header, rows) in tables.items():
        full = dirpath / "full" / f"{name}.csv"
        samp = dirpath / "sample" / f"{name}.csv"
        write_csv(full, header, rows)
        write_csv(samp, header, rows[:SAMPLE_ROWS])
        out[name] = (full, samp, len(rows))
    return out


# ---------------------------------------------------------------- running variants

def norm(v):
    if v is None:
        return None
    if hasattr(v, "item") and not isinstance(v, (str, bytes)):
        try:
            v = v.item()
        except Exception:
            pass
    if isinstance(v, decimal.Decimal):
        v = float(v)
    if isinstance(v, float):
        if math.isnan(v):
            return None
        return round(v, 6)
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat()
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, int):
        return v
    s = str(v)
    return s


def canon(cols, rows):
    rows = [tuple(norm(v) for v in r) for r in rows]
    rows.sort(key=lambda r: tuple((x is None, str(x)) for x in r))
    return list(cols), rows


def run_sql(sql: str, files: dict):
    import duckdb
    con = duckdb.connect()
    for name, path in files.items():
        con.execute(f"create table {name} as select * from read_csv_auto('{path}', sample_size=-1)")
    cur = con.execute(sql)
    cols = [d[0] for d in cur.description]
    return canon(cols, cur.fetchall())


def run_py(path: Path, files: dict, func: str):
    import pandas as pd
    spec = importlib.util.spec_from_file_location("variant_" + hashlib.md5(str(path).encode()).hexdigest()[:8], path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    args = {k: pd.read_csv(v) for k, v in files.items()}
    df = getattr(mod, func)(**args)
    if not isinstance(df, pd.DataFrame):
        df = df.to_frame()
    if df.index.name is not None or not isinstance(df.index, pd.RangeIndex):
        df = df.reset_index()
    return canon(list(df.columns), df.itertuples(index=False, name=None))


def execute(variant: dict, files: dict):
    """-> ('ok', (cols, rows)) or ('error', message)"""
    try:
        if variant["path"].suffix == ".sql":
            return "ok", run_sql(variant["path"].read_text(), files)
        return "ok", run_py(variant["path"], files, "report")
    except Exception as e:  # a crash is data, not a benchmark failure
        return "error", f"{type(e).__name__}: {str(e).splitlines()[0][:160]}"


def same(a, b) -> bool:
    return a == b


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def reconciles(a, b) -> bool:
    """Row count equal and every numeric column's sum equal (by column name)."""
    (ca, ra), (cb, rb) = a, b
    if len(ra) != len(rb):
        return False
    for i, c in enumerate(ca):
        if c not in cb:
            return False
        j = cb.index(c)
        xa = [r[i] for r in ra if is_num(r[i])]
        xb = [r[j] for r in rb if is_num(r[j])]
        if not xa and not xb:
            continue
        if abs(sum(xa) - sum(xb)) > 1e-6 * max(1.0, abs(sum(xa))):
            return False
    return True


# ---------------------------------------------------------------- loading models

def load_models(only):
    models = []
    for d in sorted((HERE / "models").iterdir()):
        if not d.is_dir() or (only and d.name not in only):
            continue
        orig = next(d.glob("original.*"))
        ext = orig.suffix
        text = orig.read_text()
        title = re.search(r"^(?:--|#) title: (.*)$", text, re.M).group(1)
        variants = [{"model": d.name, "name": "original", "kind": "original", "mistake": "", "path": orig}]
        for p in sorted((d / "rewrites").glob("*" + ext)):
            first = p.read_text().splitlines()[0]
            variants.append({"model": d.name, "name": p.stem, "kind": "rewrite",
                             "mistake": re.sub(r"^(--|#) rewrite: ", "", first), "path": p})
        mdir = WORK / "variants" / d.name
        mdir.mkdir(parents=True, exist_ok=True)
        mt = d / "mutants.toml"
        if mt.exists():
            for m in tomllib.loads(mt.read_text())["mutant"]:
                if text.count(m["old"]) != 1:
                    raise SystemExit(f"{d.name}/{m['name']}: 'old' text occurs {text.count(m['old'])} times in original (must be 1)")
                p = mdir / (m["name"] + ext)
                p.write_text(text.replace(m["old"], m["new"]))
                variants.append({"model": d.name, "name": m["name"], "kind": "mutant", "mistake": m["mistake"], "path": p})
        for p in sorted((d / "mutants").glob("*" + ext)):
            first = p.read_text().splitlines()[0]
            variants.append({"model": d.name, "name": p.stem, "kind": "mutant",
                             "mistake": re.sub(r"^(--|#) mistake: ", "", first), "path": p})
        models.append({"id": d.name, "title": title, "ext": ext, "variants": variants})
    return models


# ---------------------------------------------------------------- fixwitness

SRC_HASH = hashlib.sha256(b"".join(p.read_bytes() for p in sorted((ROOT / "src" / "fixwitness").glob("*.py")))).hexdigest()[:16]


def fixwitness(model, variant, orig, sample_files, use_cache):
    key = hashlib.sha256(b"|".join([SRC_HASH.encode(), orig["path"].read_bytes(), variant["path"].read_bytes()] +
                                   [Path(p).read_bytes() for p in sample_files.values()])).hexdigest()[:24]
    cache = WORK / "cache" / f"{key}.json"
    if use_cache and cache.exists():
        return json.loads(cache.read_text())
    out_dir = WORK / "fw" / model["id"] / variant["name"]
    cmd = [sys.executable, "-m", "fixwitness", "check", "--before", str(orig["path"]), "--after", str(variant["path"]),
           "--json", "--out-dir", str(out_dir)]
    for n, p in sample_files.items():
        cmd += ["--table", f"{n}={p}"]
    if model["ext"] == ".sql":
        cmd += ["--engine", "duckdb"]
    else:
        cmd += ["--function", "report"]
    t0 = time.time()
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=FW_TIMEOUT, cwd=WORK)
        secs = round(time.time() - t0, 1)
        try:
            d = json.loads(p.stdout)
            res = {"verdict": d["verdict"], "reason": (d["reasons"] or [""])[0][:200], "seconds": secs,
                   "score": d["confidence"]["score"], "returncode": p.returncode}
        except Exception:
            res = {"verdict": "NO_VERDICT", "reason": (p.stderr or p.stdout).strip().splitlines()[-1][:200] if (p.stderr or p.stdout).strip() else "",
                   "seconds": secs, "score": "", "returncode": p.returncode}
    except subprocess.TimeoutExpired:
        res = {"verdict": "TIMEOUT", "reason": f"> {FW_TIMEOUT}s", "seconds": FW_TIMEOUT, "score": "", "returncode": ""}
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(res))
    return res


# ---------------------------------------------------------------- statistics

def wilson(k, n, z=1.96):
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def rate(k, n):
    if n == 0:
        return "n/a (0)"
    lo, hi = wilson(k, n)
    return f"{k}/{n} = {100 * k / n:.0f}% (95% CI {100 * lo:.0f}-{100 * hi:.0f}%)"


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", default="", help="comma-separated model ids, e.g. M01,M05")
    ap.add_argument("--jobs", type=int, default=2, help="fixwitness checks run in parallel (default 2)")
    ap.add_argument("--no-cache", action="store_true", help="re-run fixwitness even if the inputs and the tool are unchanged")
    ap.add_argument("--no-fixwitness", action="store_true", help="ground truth and baselines only")
    a = ap.parse_args()
    only = {x for x in a.only.split(",") if x}
    from fixwitness import __version__

    models = load_models(only)
    rows, jobs = [], []
    print(f"fixwitness {__version__}; {len(models)} models; seed {SEED}; sample = first {SAMPLE_ROWS} rows", flush=True)
    for m in models:
        data = make_data(m["id"], WORK / "data" / m["id"])
        full = {n: str(f) for n, (f, s, _) in data.items()}
        samp = {n: str(s) for n, (f, s, _) in data.items()}
        sizes = {n: c for n, (_, _, c) in data.items()}
        orig = m["variants"][0]
        so_full, o_full = execute(orig, full)
        so_samp, o_samp = execute(orig, samp)
        if so_full != "ok" or so_samp != "ok":
            raise SystemExit(f"{m['id']}: the ORIGINAL fails: full={o_full if so_full != 'ok' else 'ok'} sample={o_samp if so_samp != 'ok' else 'ok'}")
        print(f"{m['id']} {m['title']}: tables {sizes}; original output {len(o_full[1])} rows on full, {len(o_samp[1])} on sample", flush=True)
        for v in m["variants"][1:]:
            sf, vf = execute(v, full)
            ss, vs = execute(v, samp)
            row = {"model": m["id"], "title": m["title"], "variant": v["name"], "kind": v["kind"], "mistake": v["mistake"],
                   "class": classify(v["mistake"]) if v["kind"] == "mutant" else "",
                   "full_rows_original": len(o_full[1])}
            if sf != "ok":
                row["ground_truth"] = "crashes"
                row["gt_note"] = vf
            else:
                row["ground_truth"] = "same" if same(o_full, vf) else "differs"
                row["gt_note"] = f"{len(o_full[1])} vs {len(vf[1])} output rows"
            if v["kind"] == "rewrite" and row["ground_truth"] != "same":
                raise SystemExit(f"BENCHMARK BUG: correct rewrite {m['id']}/{v['name']} gives {row['ground_truth']} on the full data ({row['gt_note']})")
            row["sample_diff"] = (1 if (ss != "ok" or not same(o_samp, vs)) else 0)
            row["sample_note"] = vs if ss != "ok" else ""
            row["recon_sample"] = (1 if (ss != "ok" or not reconciles(o_samp, vs)) else 0)
            row["recon_full"] = (1 if (sf != "ok" or not reconciles(o_full, vf)) else 0)
            rows.append(row)
            jobs.append((m, v, orig, samp, row))
    if not a.no_fixwitness:
        def go(j):
            m, v, orig, samp, row = j
            return fixwitness(m, v, orig, samp, not a.no_cache)
        with cf.ThreadPoolExecutor(max_workers=a.jobs) as ex:
            for (m, v, orig, samp, row), res in zip(jobs, ex.map(go, jobs)):
                row["fw_verdict"], row["fw_reason"], row["fw_seconds"], row["fw_score"] = res["verdict"], res["reason"], res["seconds"], res["score"]
                row["fw_flag"] = 1 if res["verdict"] == "FAIL" else 0
                print(f"  fixwitness {m['id']}/{v['name']}: {res['verdict']} ({res['seconds']}s)", flush=True)
    else:
        for row in rows:
            row.update(fw_verdict="not run", fw_reason="", fw_seconds="", fw_score="", fw_flag=0)

    fields = ["model", "variant", "kind", "class", "ground_truth", "fw_verdict", "fw_flag", "sample_diff", "recon_sample", "recon_full",
              "fw_seconds", "fw_score", "fw_reason", "gt_note", "full_rows_original", "mistake", "title"]
    with (HERE / "results.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    (HERE / "RESULTS.md").write_text(report(rows, models, __version__, a.no_fixwitness), encoding="utf-8")
    print("wrote", HERE / "results.csv", "and", HERE / "RESULTS.md")


TUNE = {"M01", "M02", "M03", "M04", "M05", "M06"}   # the rule was chosen on these models only
UNTOUCHED = {"M07", "M08", "M09", "M10", "M11"}      # reported without ever being looked at while choosing it


def review_tables(rows):
    """Before/after tables for the REVIEW verdict. 'Before' is results_before.csv (the run on main, where a
    difference on any generated input was a FAIL); 'after' is this run."""
    path = HERE / "results_before.csv"
    if not path.exists() or any(r["fw_verdict"] == "not run" for r in rows):
        return []
    before = {(r["model"], r["variant"]): r["fw_verdict"] for r in csv.DictReader(path.open(encoding="utf-8"))}
    o = ["## REVIEW verdict: before and after\n",
         "Before = `results_before.csv` (the run on main: every difference is a FAIL). After = this run (`results.csv`): a "
         "difference only on a generated input the data does not contain (no NULL in that column, no repeated key, no case "
         "variant ...) is REVIEW, exit code 0. Models M01-M06 were used to choose the rule; M07-M11 were not looked at "
         "until it was fixed. \"Caught as review\" = the mistake is REVIEW, not FAIL; it is not counted in the FAIL recall.\n",
         "| Models | Non-equivalent mistakes | FAIL before | FAIL after | Caught as REVIEW after | FAIL or REVIEW after | "
         "Correct rewrites | Wrongly FAIL before | Wrongly FAIL after | Rewrites REVIEW after |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    def line(label, ids):
        mu = [r for r in rows if r["kind"] == "mutant" and r["ground_truth"] == "differs" and r["model"] in ids]
        rw = [r for r in rows if r["kind"] == "rewrite" and r["model"] in ids]
        if not mu and not rw:
            return None
        n = lambda rs, v: sum(1 for r in rs if r["fw_verdict"] == v)
        nb = lambda rs: sum(1 for r in rs if before.get((r["model"], r["variant"])) == "FAIL")
        return (f"| {label} | {len(mu)} | {nb(mu)} | {n(mu, 'FAIL')} | {n(mu, 'REVIEW')} | {n(mu, 'FAIL') + n(mu, 'REVIEW')} | "
                f"{len(rw)} | {nb(rw)} | {n(rw, 'FAIL')} | {n(rw, 'REVIEW')} |")
    for label, ids in (("M01-M06 (rule chosen on these)", TUNE), ("M07-M11 (untouched)", UNTOUCHED),
                       ("all 11", TUNE | UNTOUCHED)):
        ln = line(label, ids)
        if ln:
            o.append(ln)
    o.append("")
    changed = [r for r in rows if r["fw_verdict"] == "REVIEW" and r["kind"] == "mutant" and r["ground_truth"] == "differs"]
    if changed:
        o.append("Mistakes that are only REVIEW after (a lost FAIL): " + "; ".join(
            f"{r['model']}/{r['variant']} ({r['mistake'][:70]})" for r in changed) + ".\n")
    return o


def report(rows, models, version, no_fw):
    mut = [r for r in rows if r["kind"] == "mutant"]
    rew = [r for r in rows if r["kind"] == "rewrite"]
    crash = [r for r in mut if r["ground_truth"] == "crashes"]
    equiv = [r for r in mut if r["ground_truth"] == "same"]
    real = [r for r in mut if r["ground_truth"] == "differs"]
    methods = [("fixwitness", "fw_flag"), ("sample diff (run the sample only)", "sample_diff"),
               ("reconciliation: row count + column sums, sample", "recon_sample"),
               ("reconciliation: row count + column sums, FULL data", "recon_full")]
    o = []
    o.append("# Mutation benchmark: did my numbers change?\n")
    o.append("Generated by `python benchmark/mutation/run.py`; every number below is computed from `results.csv` by that script. "
             f"fixwitness {version}; data seed {SEED}; the sample is the first {SAMPLE_ROWS} rows of each table.\n")
    o.append("## Headline\n")
    o.append(f"- {len(models)} models ({sum(1 for m in models if m['ext'] == '.sql')} SQL on DuckDB, {sum(1 for m in models if m['ext'] == '.py')} pandas), "
             f"{len(rew)} correct rewrites, {len(mut)} mutants (one realistic mistake each).")
    o.append(f"- Ground truth, original vs mutant on the FULL generated data: {len(real)} mutants change the output, "
             f"**{len(equiv)} are equivalent** (identical output on the full data; excluded from recall), {len(crash)} crash.")
    o.append(f"- All {len(rew)} correct rewrites give identical output on the full data (the run aborts otherwise).\n")
    o.append("| Method (judged on the sample unless stated) | Recall: non-equivalent mutants flagged | False alarms: correct rewrites flagged |")
    o.append("|---|---|---|")
    for name, col in methods:
        o.append(f"| {name} | {rate(sum(r[col] for r in real), len(real))} | {rate(sum(r[col] for r in rew), len(rew))} |")
    if no_fw:
        o.append("\n(fixwitness was not run: `--no-fixwitness`.)")
    o.append("\nRecall = non-equivalent mutants flagged / non-equivalent mutants. False-alarm rate = correct rewrites flagged / correct rewrites. "
             "\"Flagged\" means: fixwitness verdict FAIL; the outputs differ; the row count or a column sum differs. "
             "A method that is also flagged because a run crashed on the sample counts that as flagged.\n")
    nv = [r for r in rows if r["fw_verdict"] not in ("PASS", "FAIL", "not run")]
    o.append(f"fixwitness verdicts other than PASS/FAIL: {len(nv)}" + ("" if not nv else " (" + ", ".join(f"{r['model']}/{r['variant']}={r['fw_verdict']}" for r in nv) + ")") + ".\n")
    ts = [float(r["fw_seconds"]) for r in rows if r["fw_seconds"] not in ("", None)]
    if ts:
        o.append(f"fixwitness run time per check: median {sorted(ts)[len(ts) // 2]:.0f} s, max {max(ts):.0f} s (run with the default 2 parallel checks, or --jobs N, on a shared container, so only indicative).\n")

    o.extend(review_tables(rows))
    o.append("## By mistake class (non-equivalent mutants)\n")
    o.append("| Mistake class | Mutants | fixwitness | sample diff | reconciliation (sample) |")
    o.append("|---|---|---|---|---|")
    for c in sorted({r["class"] for r in real}):
        rs = [r for r in real if r["class"] == c]
        o.append(f"| {c} | {len(rs)} | {sum(r['fw_flag'] for r in rs)} | {sum(r['sample_diff'] for r in rs)} | {sum(r['recon_sample'] for r in rs)} |")
    o.append("\nClasses are assigned by keyword from the first words of each mutant's description (`CLASS_RULES` in run.py); a mutant can fit more than one class and is counted in the first that matches.\n")

    o.append("## By model\n")
    o.append("| Model | Rewrites flagged | Non-equivalent mutants | fixwitness caught | sample diff caught | reconciliation caught | Equivalent mutants |")
    o.append("|---|---|---|---|---|---|---|")
    for m in models:
        rr = [r for r in rew if r["model"] == m["id"]]
        mm = [r for r in real if r["model"] == m["id"]]
        eq = [r for r in equiv if r["model"] == m["id"]]
        o.append(f"| {m['id']} {m['title']} | {sum(r['fw_flag'] for r in rr)}/{len(rr)} | {len(mm)} | {sum(r['fw_flag'] for r in mm)} | "
                 f"{sum(r['sample_diff'] for r in mm)} | {sum(r['recon_sample'] for r in mm)} | {len(eq)} |")

    o.append("\n## Every mutant\n")
    o.append("`GT` = ground truth on the full data. fixwitness / sample / recon: 1 = flagged.\n")
    o.append("| Model | Mutant | GT | fixwitness | sample diff | recon (sample) | recon (full) | Mistake |")
    o.append("|---|---|---|---|---|---|---|---|")
    for r in mut:
        o.append(f"| {r['model']} | {r['variant']} | {r['ground_truth']} | {r['fw_verdict']} | {r['sample_diff']} | {r['recon_sample']} | {r['recon_full']} | {r['mistake']} |")
    triage = {}
    tp = HERE / "rewrite_triage.csv"
    if tp.exists():
        triage = {(t["model"], t["rewrite"]): t for t in csv.DictReader(tp.open(encoding="utf-8"))}
    flagged = [r for r in rew if r["fw_flag"]]
    o.append("\n## Every correct rewrite\n")
    o.append("\"Correct\" here means: identical output on the full generated data. Flagged rewrites were read by hand against the "
             "differences in fixwitness's proof (`rewrite_triage.csv`, hand-written, not computed).\n")
    real_diff = [r for r in flagged if triage.get((r["model"], r["variant"]), {}).get("label") == "real-edge-difference"]
    unread = [r for r in flagged if (r["model"], r["variant"]) not in triage]
    o.append(f"- Flagged rewrites: {len(flagged)}. Hand-read as a real difference on an edge-case input that the full data does not contain: {len(real_diff)}. "
             f"Flagged but not triaged: {len(unread)}. Flagged with no real difference found: {len(flagged) - len(real_diff) - len(unread)}.\n")
    o.append("| Model | Rewrite | fixwitness | sample diff | recon (sample) | fixwitness reason | Hand triage |")
    o.append("|---|---|---|---|---|---|---|")
    for r in rew:
        t = triage.get((r["model"], r["variant"]), {})
        o.append(f"| {r['model']} | {r['variant']} | {r['fw_verdict']} | {r['sample_diff']} | {r['recon_sample']} | {r['fw_reason'] if r['fw_flag'] else ''} | {t.get('why', '')} |")
    missed = [r for r in real if not r["fw_flag"]]
    o.append("\n## Non-equivalent mutants fixwitness did not flag\n")
    for r in missed:
        o.append(f"- {r['model']}/{r['variant']}: {r['mistake']} (sample diff {r['sample_diff']}, reconciliation on full data {r['recon_full']})")
    o.append("\n## Equivalent mutants (identical output on the full data)\n")
    if equiv:
        for r in equiv:
            o.append(f"- {r['model']}/{r['variant']} ({r['mistake']}); fixwitness: {r['fw_verdict']}")
        o.append("\nA fixwitness FAIL on an equivalent mutant is not counted as a false alarm: the generated inputs (NULLs, duplicates, case) can expose a "
                 "difference the full data does not contain.")
    else:
        o.append("none")
    o.append("\n## Honest limits\n")
    o += LIMITS
    return "\n".join(o) + "\n"


LIMITS = [
    "- **Author-written and small.** The models, rewrites and mutants were written by the author of this benchmark (and the tool), "
    f"for 11 models. Nothing here is a sample of real-world migrations; the mistake classes are the ones the author thought of.",
    "- **The data is synthetic.** The generators plant NULLs, duplicates, ties, mixed case and boundary dates at rates of roughly 1-15%. "
    "Whether a mistake shows on the sample depends on those rates, which the author chose (before running the tool, and not tuned afterwards).",
    "- **The sample is the first 50 rows of each table**, in id/date order. Child tables are generated so their first rows refer to early parents, "
    "but a real user's sample can be better or worse than this.",
    "- **Small counts.** Recall and false-alarm rates carry wide intervals (shown); a few mutants moving changes the percentages by several points. "
    "Per-class rows have only a handful of mutants and are descriptive, not estimates.",
    "- **A FAIL is not checked for being the *right* reason.** On a mutant, fixwitness FAIL means it found some input where the two versions differ. "
    "Since the mutant really differs from the original, that is a true difference, but this benchmark does not check that it points at the injected mistake.",
    "- **Equivalent-mutant labelling uses the full generated data only.** A mutant labelled equivalent might still differ on other data; "
    "a correct rewrite is only known to match on the full generated data, so a fixwitness FAIL on a rewrite may be a real edge-case difference "
    "(each flagged rewrite is read by hand in the PR notes) rather than an error of the tool.",
    "- **Baselines are the author's idea of a baseline.** 'Reconciliation' is row count plus per-column sums on the query output; a team's real "
    "reconciliation may compare more (or less). The full-data reconciliation shows what it would catch if run on production data, which a user migrating "
    "usually cannot do before the cut-over.",
    "- **One engine, one dialect.** SQL runs on DuckDB in DuckDB's own dialect; no cross-warehouse behaviour is tested here (see `examples/migration_dialect`).",
    "- **Timing** is from a shared cloud container and is only indicative.",
]

if __name__ == "__main__":
    main()
