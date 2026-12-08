"""python benchmark/proof_stage/run.py [out.csv]

Proof stage (sqlprove) over every labelled case we have: market23, documented_extra, fresh_set, fresh_set2
(SQL cases) and upstream_fixes (32 real old/new pairs). For each case: does the prover claim a proof, how long
did it take, and how long does sampling take on the same case (prove=False). A proof on a case labelled
`different` is a WRONG PROOF and must never happen. Rules were written before looking at fresh_set2's results
for them, but the rule list was shaped by the rewrites seen in the 65-case controls (labelled TUNED for those);
fresh_set2 numbers are the untuned ones. Cases and labels were written by the same author as the tool.
"""
import csv, importlib.util, json, os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); B = os.path.dirname(HERE)
from fixwitness import sqlequiv
from fixwitness.sqlprove import prove


def load(s):
    sp = importlib.util.spec_from_file_location("c_" + s, f"{B}/{s}/cases_sql.py"); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m)
    return [dict(set=s, id=c["id"], label=c["expected"], old=c["old"], new=c["new"], schema=c["schema"], od=c.get("old_dialect"),
                 nd=c.get("new_dialect"), ordered=c.get("ordered", False)) for c in m.CASES]


def cases():
    out = []
    for s in ["market23", "documented_extra", "fresh_set", "fresh_set2"]:
        out += load(s)
    for c in json.load(open(f"{B}/upstream_fixes/cases_rendered.json")):
        if c["status"] == "ok":
            out.append(dict(set="upstream_fixes", id=c["id"], label=c["label"], old=c["old"], new=c["new"], schema=c["tables"],
                            od=None, nd=None, ordered=False))
    return out


def main(out, time_sampling=True):
    rows = []
    for c in cases():
        t = time.time(); p = prove(c["old"], c["new"], c["od"], c["nd"], c["ordered"]); tp = time.time() - t
        r = sqlequiv.check_equivalence(c["old"], c["new"], c["schema"], c["od"], c["nd"], 200, 1337, c["ordered"])  # default: prove on
        proved = bool(r.get("proof"))
        ts = None
        if proved and time_sampling:
            t = time.time(); r2 = sqlequiv.check_equivalence(c["old"], c["new"], c["schema"], c["od"], c["nd"], 200, 1337, c["ordered"], prove=False)
            ts = round(time.time() - t, 2)
        rows.append(dict(set=c["set"], id=c["id"], label=c["label"], verdict=r["verdict"], proved=proved,
                         stage=(r.get("proof") or {}).get("stage", ""), rules=",".join((r.get("proof") or {}).get("rules", [])),
                         prove_s=round(tp, 3), sampling_s=ts if ts is not None else ""))
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    for name, sel in (("97-case set", lambda r: r["set"] != "fresh_set2"), ("fresh_set2", lambda r: r["set"] == "fresh_set2"), ("all", lambda r: True)):
        rs = [r for r in rows if sel(r)]
        eq = [r for r in rs if r["label"] == "equivalent"]; df = [r for r in rs if r["label"] == "different"]
        proofs = [r for r in rs if r["proved"]]; wrong = [r for r in df if r["proved"]]
        saved = sum(float(r["sampling_s"]) for r in proofs if r["sampling_s"] != "")
        print(f"{name}: {len(rs)} cases ({len(df)} different, {len(eq)} equivalent); proofs {len(proofs)}/{len(eq)} equivalents; "
              f"WRONG PROOFS on different cases: {len(wrong)}; sampling time avoided {saved:.1f}s")
        for r in wrong: print("  WRONG PROOF", r["set"], r["id"], r["rules"])
    print("proved:", ", ".join(f"{r['set']}/{r['id']}[{r['rules'] or r['stage']}]" for r in rows if r["proved"]))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "results.csv"))
