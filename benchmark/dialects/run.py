#!/usr/bin/env python3
"""Dialect migration pack: run fixwitness and two baselines on every Snowflake -> Databricks/BigQuery pair.

    python benchmark/dialects/run.py                 # everything, writes RESULTS.md and results.json
    python benchmark/dialects/run.py --only datediff_dbx,nulls_asc_dbx
    python benchmark/dialects/run.py --no-fixwitness # baselines and emulation probes only (seconds)

Every number in RESULTS.md is computed here. Each side of a pair is translated by sqlglot to DuckDB (what fixwitness
does), so this measures the checking method, not the warehouses (see 'Known emulation gaps' in RESULTS.md).
"""
import argparse, json, math, subprocess, sys, tempfile, time
from collections import OrderedDict
from pathlib import Path

HERE = Path(__file__).resolve().parent
SAMPLE = HERE / "sample.csv"
TOOL = "fixwitness check (sqlglot -> DuckDB, 40 cases/pair, seed 1)"


def to_duckdb(sql, dialect):
    import sqlglot
    return sqlglot.transpile(sql, read=dialect, write="duckdb")[0]


def run_sql(sql, dialect):
    import duckdb
    con = duckdb.connect()
    con.execute(f"create table t as select * from read_csv_auto('{SAMPLE}')")
    cur = con.execute(to_duckdb(sql, dialect))
    return cur.fetchall()


def same(a, b):
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return math.isclose(float(a), float(b), rel_tol=1e-9, abs_tol=1e-9)
    return str(a) == str(b)


def rows_same(r1, r2, ordered):
    if len(r1) != len(r2):
        return False
    if not ordered:
        key = lambda r: tuple((v is None, str(v)) for v in r)
        r1, r2 = sorted(r1, key=key), sorted(r2, key=key)
    return all(len(x) == len(y) and all(same(p, q) for p, q in zip(x, y)) for x, y in zip(r1, r2))


def totals(rows):
    if not rows:
        return []
    out = []
    for i in range(len(rows[0])):
        col = [r[i] for r in rows if isinstance(r[i], (int, float)) and not isinstance(r[i], bool)]
        out.append(sum(col) if col else None)
    return out


def baselines(case, variant):
    """Return {'totals': 'differs'|'same'|'error', 'once': ...} for the Snowflake query vs one rewrite."""
    try:
        old = run_sql(case["before_sql"], "snowflake")
        new = run_sql(case[variant + "_sql"], case["after_dialect"])
    except Exception as e:  # noqa: BLE001
        msg = str(e).splitlines()[0][:120]
        return {"totals": "error", "once": "error", "error": msg}
    ot, nt = totals(old), totals(new)
    t_same = len(old) == len(new) and len(ot) == len(nt) and all(same(a, b) for a, b in zip(ot, nt))
    return {"totals": "same" if t_same else "differs",
            "once": "same" if rows_same(old, new, case["ordered"]) else "differs"}


def fixwitness(case, variant, max_cases, tmp, sample=None):
    d = Path(tmp)
    (d / "before.sql").write_text(case["before_sql"] + "\n")
    (d / "after.sql").write_text(case[variant + "_sql"] + "\n")
    cmd = ["fixwitness", "check", "--before", str(d / "before.sql"), "--after", str(d / "after.sql"),
           "--table", f"t={sample or SAMPLE}", "--dialect", "snowflake", "--after-dialect", case["after_dialect"],
           "--max-cases", str(max_cases), "--seed", "1", "--json", "--out-dir", str(d / "out")]
    if case["ordered"]:
        cmd.append("--ordered")
    t0 = time.time()
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        j = json.loads(p.stdout)
        v = j.get("verdict")
        reason = (j.get("reasons") or [""])[0]
        n_diff = len(j.get("differences") or [])
        diffs = j.get("differences") or []
        if v == "FAIL" and diffs and all(x.get("status") == "after-failed" for x in diffs):
            v, reason = "CRASH", "the rewrite fails to run on every input (not a semantic difference): " + str(diffs[0].get("explanation", ""))[:160]
        return {"verdict": v, "reason": reason, "differences": n_diff, "seconds": round(time.time() - t0, 1)}
    except Exception as e:  # noqa: BLE001
        return {"verdict": "ERROR", "reason": f"{type(e).__name__}: {str(e)[:100]}", "differences": 0,
                "seconds": round(time.time() - t0, 1)}


def probe(p):
    try:
        rows = run_sql_probe(p["sql"], p["dialect"])
        got = rows[0][0] if len(rows) == 1 and len(rows[0]) == 1 else [r[0] for r in rows]
    except Exception as e:  # noqa: BLE001
        got = "ERROR"
        p["error"] = str(e).splitlines()[0][:100]
    exp = p["documented"]
    if isinstance(got, list):
        ok = isinstance(exp, list) and len(got) == len(exp) and all(same(a, b) for a, b in zip(got, exp))
    elif exp == "ERROR" or got == "ERROR":
        ok = exp == got
    else:
        ok = same(got, exp) or (isinstance(exp, str) and str(got).startswith(exp + " 00:00:00"))
    p["emulated"] = got if isinstance(got, (int, float, str, list, type(None))) else str(got)
    p["match"] = ok
    return p


def run_sql_probe(sql, dialect):
    import duckdb
    return duckdb.connect().execute(to_duckdb(sql, dialect)).fetchall()


def pct(a, b):
    return f"{a} of {b}" + (f" ({100 * a / b:.0f}%)" if b else "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--no-fixwitness", action="store_true")
    ap.add_argument("--max-cases", type=int, default=40)
    ap.add_argument("--out", default=str(HERE / "RESULTS.md"))
    a = ap.parse_args()
    cases = [json.load(open(f)) for f in sorted((HERE / "cases").glob("*.json"))]
    if a.only:
        keep = set(a.only.split(","))
        cases = [c for c in cases if c["id"] in keep]
    res = []
    for c in cases:
        r = {"id": c["id"], "pitfall": c["pitfall"], "target": c["after_dialect"], "status": c["status"]}
        for v in ("correct", "wrong"):
            r[v] = {"baseline": baselines(c, v)}
            if not a.no_fixwitness:
                with tempfile.TemporaryDirectory() as tmp:
                    r[v]["fixwitness"] = fixwitness(c, v, a.max_cases, tmp)
            fw = r[v].get("fixwitness", {}).get("verdict", "-")
            print(f"{c['id']:22s} {v:8s} fixwitness={fw:12s} totals={r[v]['baseline']['totals']:8s} once={r[v]['baseline']['once']}", flush=True)
        res.append(r)
    sens = []
    if not a.no_fixwitness:
        lines = SAMPLE.read_text().splitlines()
        with tempfile.TemporaryDirectory() as tmp:
            rev = Path(tmp) / "sample_reversed.csv"
            rev.write_text("\n".join([lines[0]] + lines[:0:-1]) + "\n")
            for c, r in zip(cases, res):
                if c["status"] == "cited" and r["wrong"]["fixwitness"]["verdict"] != "FAIL" and r["wrong"]["baseline"]["once"] == "differs":
                    with tempfile.TemporaryDirectory() as t2:
                        sens.append({"id": c["id"], "fixwitness_reversed": fixwitness(c, "wrong", a.max_cases, t2, sample=rev)["verdict"]})
    probes = [probe(p) for p in json.load(open(HERE / "probes.json"))]
    json.dump({"cases": res, "probes": probes, "sensitivity": sens}, open(HERE / "results.json", "w"), indent=1)
    if a.only or a.no_fixwitness:
        print("partial run: RESULTS.md not rewritten")
        return
    Path(a.out).write_text(render(cases, res, probes, sens))
    print("wrote", a.out)


def render(cases, res, probes, sens):
    by_id = {c["id"]: c for c in cases}
    cited = [r for r in res if r["status"] == "cited"]
    pend = [r for r in res if r["status"] != "cited"]
    L = []
    w = L.append

    def flagged(r, v, m):
        x = r[v]["fixwitness"]["verdict"] == "FAIL" if m == "fixwitness" else r[v]["baseline"][m] == "differs"
        return x

    w("# Dialect migration pack: results\n")
    w("Generated by `python benchmark/dialects/run.py`; every number below is computed by that command from the files in this folder.")
    w(f"Method: each Snowflake query is checked against a correct and a wrong rewrite for Databricks or BigQuery on `sample.csv` "
      f"(20 rows with NULLs, ties and mixed-case text). {TOOL}. Both sides are *emulated* on DuckDB: this measures the checking method, "
      "not the warehouses. No real Snowflake, Databricks or BigQuery account was available.\n")
    w("**Citation status.** The vendor documentation hosts were blocked in the build container, so no page was fetched. Each pitfall cites the vendor "
      "page URL and the documented behaviour as reported by a web-search summary of that page (field `evidence` in `cases/*.json`). "
      "The summaries are not verbatim quotes. Cases without a search-result citation for every side are `citation_pending` and are excluded from the headline numbers.\n")
    n = len(cited)
    w(f"## Headline ({n} cases with citations; {len(pend)} citation-pending cases excluded)\n")
    w("| Method | Wrong rewrites caught | Correct rewrites flagged (false alarms) |")
    w("|---|---|---|")
    names = [("fixwitness", "fixwitness (verdict FAIL)"), ("totals", "Baseline: row count and totals match"),
             ("once", "Baseline: run the sample once and compare")]
    for m, label in names:
        w(f"| {label} | {pct(sum(flagged(r, 'wrong', m) for r in cited), n)} | {pct(sum(flagged(r, 'correct', m) for r in cited), n)} |")
    other = [r for r in cited for v in ("correct", "wrong") if r[v]["fixwitness"]["verdict"] not in ("PASS", "FAIL")]
    w(f"\nfixwitness verdicts other than PASS or FAIL on cited cases: {len(other)} "
      + ("(" + ", ".join(f"{r['id']}" for r in other) + ")" if other else "") + "\n")
    w("A baseline that crashes on a rewrite counts as 'not flagged' (see the error column below).\n")
    if sens:
        w("## Sample-order sensitivity\n")
        w("fixwitness varies only the first rows of the sample (its documented limit), so a difference that sits in a later row can be missed. "
          "For each cited case where fixwitness did not flag the wrong rewrite but the run-the-sample-once baseline did, the same check was re-run on the same sample with its rows in reverse order:\n")
        w("| Case | fixwitness verdict, reversed sample |")
        w("|---|---|")
        for x in sens:
            w(f"| {x['id']} | {x['fixwitness_reversed']} |")
        w("")
    w("## Per pitfall\n")
    w("Cells: `wrong` / `correct` as fixwitness verdict (F = FAIL, P = PASS, I = INCONCLUSIVE, C = the rewrite crashes on every input so nothing semantic was compared, E = error), then baseline 'totals' and 'once' (X = differs, . = same, E = error).\n")
    w("| Case | Target | Pitfall | fixwitness wrong / correct | totals wrong / correct | once wrong / correct |")
    w("|---|---|---|---|---|---|")
    code = {"FAIL": "F", "PASS": "P", "INCONCLUSIVE": "I", "ERROR": "E", "CRASH": "C"}
    bc = {"differs": "X", "same": ".", "error": "E"}
    for r in cited:
        fw = " / ".join(code.get(r[v]["fixwitness"]["verdict"], r[v]["fixwitness"]["verdict"]) for v in ("wrong", "correct"))
        tt = " / ".join(bc[r[v]["baseline"]["totals"]] for v in ("wrong", "correct"))
        oo = " / ".join(bc[r[v]["baseline"]["once"]] for v in ("wrong", "correct"))
        w(f"| {r['id']} | {r['target']} | {r['pitfall']} | {fw} | {tt} | {oo} |")
    w("\n## Per pitfall family\n")
    fam = OrderedDict()
    for r in cited:
        fam.setdefault(r["pitfall"], []).append(r)
    w("| Pitfall | Cases | Wrong caught by fixwitness | Correct flagged by fixwitness | Wrong caught by totals baseline | Wrong caught by run-once baseline |")
    w("|---|---|---|---|---|---|")
    for k, rs in fam.items():
        w(f"| {k} | {len(rs)} | {sum(flagged(r,'wrong','fixwitness') for r in rs)} | {sum(flagged(r,'correct','fixwitness') for r in rs)} | "
          f"{sum(flagged(r,'wrong','totals') for r in rs)} | {sum(flagged(r,'wrong','once') for r in rs)} |")
    if pend:
        w("\n## Citation-pending cases (not in the headline)\n")
        w("| Case | Target | Pitfall | fixwitness wrong / correct | totals wrong / correct | once wrong / correct |")
        w("|---|---|---|---|---|---|")
        for r in pend:
            fw = " / ".join(code.get(r[v]["fixwitness"]["verdict"], r[v]["fixwitness"]["verdict"]) for v in ("wrong", "correct"))
            tt = " / ".join(bc[r[v]["baseline"]["totals"]] for v in ("wrong", "correct"))
            oo = " / ".join(bc[r[v]["baseline"]["once"]] for v in ("wrong", "correct"))
            w(f"| {r['id']} | {r['target']} | {r['pitfall']} | {fw} | {tt} | {oo} |")
    errs = [(r["id"], v, r[v]["baseline"]["error"]) for r in res for v in ("correct", "wrong") if "error" in r[v]["baseline"]]
    errs += [(r["id"], v, r[v]["fixwitness"]["reason"]) for r in res for v in ("correct", "wrong")
             if r[v]["fixwitness"]["verdict"] not in ("PASS", "FAIL")]
    if errs:
        w("\n## Runs that crashed or were not conclusive\n")
        for i, v, e in errs:
            w(f"- `{i}` ({v}): {e}")
    # Known gaps
    w("\n## Known emulation gaps\n")
    w("All entries are **documented, not verified on a real warehouse**: the documented behaviour comes from the vendor page named in each row "
      "(via a search summary, see above) and is compared with what sqlglot + DuckDB returns.\n")
    bad = [p for p in probes if not p["match"]]
    w(f"### Behaviour probes: {len(probes) - len(bad)} of {len(probes)} emulated as documented, {len(bad)} differ\n")
    w("| Probe | Dialect | SQL | Documented | Emulated on DuckDB | Source |")
    w("|---|---|---|---|---|---|")
    for p in bad:
        em = p["emulated"] if p["emulated"] != "ERROR" or "error" not in p else f"ERROR ({p['error']})"
        w(f"| {p['id']} | {p['dialect']} | `{p['sql']}` | {p['documented']} | {em} | [{p['says']}]({p['url']}) |")
    w("\nProbes that matched: " + ", ".join(p["id"] for p in probes if p["match"]) + ".\n")
    w("### Cases whose outcome contradicts the documented behaviour\n")
    w("A correct rewrite flagged, or a wrong rewrite not flagged, by fixwitness (cited cases only):\n")
    w("| Case | Problem | Likely cause |")
    w("|---|---|---|")
    causes = {p["id"]: p for p in bad}
    any_ = False
    for r in cited:
        for v, flag_ok in (("correct", False), ("wrong", True)):
            fl = flagged(r, v, "fixwitness")
            if fl != flag_ok:
                any_ = True
                what = "correct rewrite flagged (false alarm)" if v == "correct" else "wrong rewrite not flagged (miss)"
                note = by_id[r["id"]].get("note", "")
                w(f"| {r['id']} | {what}; fixwitness verdict {r[v]['fixwitness']['verdict']} | {note or 'see probes above'} |")
    if not any_:
        w("| (none) | | |")
    w("\n## Reproduce\n")
    w("```bash\npip install -e . duckdb sqlglot\npython benchmark/dialects/run.py        # about 10-15 minutes; rewrites this file and results.json\n```")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
