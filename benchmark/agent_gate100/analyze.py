"""python analyze.py results.csv -> the gate table. Exclusions and 'debatable' tags are fixed here, written after reading oracle output but before reading check_edit verdicts."""
import csv, sys, collections
EXCLUDE = {"S2_19": "request asks for UNION ALL (drops de-duplication on purpose)", "S3_20": "request asks for UNION ALL (arm A applied it literally)",
           "S1_11": "old query reads current_timestamp: output is time-dependent"}
# debatable = oracle-different only through an old-code quirk or an output-schema/empty-input effect
DEBATABLE = {"P_06": "old code's chained assignment is a no-op under pandas 3 copy-on-write", "P_20": "pandas 3 groupby.apply drops the group column in old",
             "P_28": "pandas 3 groupby.apply drops the group column in old", "P_30": "old returns a phantom row on an empty frame",
             "P_31": "differs only on an empty frame (column set)", "S1_12": "output column list and empty-table behaviour changed", "S1_14": "helper output columns removed"}
R = list(csv.DictReader(open(sys.argv[1])))
def rate(x, n): return f"{x}/{n} ({100*x/n:.0f}%)" if n else "n/a"
out = []
for arm in "AB":
    rs = [r for r in R if r["arm"] == arm and r["id"] not in EXCLUDE]
    bad = [r for r in rs if r["oracle"] == "different"]; ok = [r for r in rs if r["oracle"] == "same"]
    clear = [r for r in bad if r["id"] not in DEBATABLE]
    out.append(f"## Arm {arm}: {len(rs)} edits scored ({len(EXCLUDE)} excluded), oracle: {len(bad)} wrong ({len(clear)} not debatable), {len(ok)} equivalent")
    comps = [("agent's own tests fail", lambda r: r["agent_tests"] == "fail"), ("row-count/sum diff", lambda r: r["sample_diff"] == "different"),
             ("fixwitness check_edit DIFFERS", lambda r: r["check_edit"] == "DIFFERS")] if arm == "A" else [("row-count/sum diff", lambda r: r["sample_diff"] == "different"), ("fixwitness check_edit DIFFERS (final edit)", lambda r: r["check_edit"] == "DIFFERS")]
    out.append("| detector | wrong caught (all) | wrong caught (not debatable) | false alarms on equivalent |\n|---|---|---|---|")
    for name, fl in comps:
        out.append(f"| {name} | {rate(sum(fl(r) for r in bad), len(bad))} | {rate(sum(fl(r) for r in clear), len(clear))} | {rate(sum(fl(r) for r in ok), len(ok))} |")
    out.append(f"check_edit UNVERIFIED: on wrong {sum(r['check_edit']=='UNVERIFIED' for r in bad)}, on equivalent {sum(r['check_edit']=='UNVERIFIED' for r in ok)}")
    for kind in ("sql", "pandas"):
        b = [r for r in bad if r["kind"] == kind]; o = [r for r in ok if r["kind"] == kind]
        out.append(f"- {kind}: wrong {len(b)}, check_edit caught {sum(r['check_edit']=='DIFFERS' for r in b)}; equivalent {len(o)}, false alarms {sum(r['check_edit']=='DIFFERS' for r in o)}, unverified {sum(r['check_edit']=='UNVERIFIED' for r in o)}")
    if arm == "A":
        out.append("missed by tests and row-count diff, caught by check_edit: " + ", ".join(r["id"] for r in bad if r["agent_tests"] == "pass" and r["sample_diff"] == "same" and r["check_edit"] == "DIFFERS"))
        out.append("missed by check_edit: " + ", ".join(f"{r['id']}({r['check_edit']})" for r in bad if r["check_edit"] != "DIFFERS"))
    out.append("false alarms: " + ", ".join(r["id"] for r in ok if r["check_edit"] == "DIFFERS") + "\n")
a = {r["id"]: r for r in R if r["arm"] == "A"}; b = {r["id"]: r for r in R if r["arm"] == "B"}
ids = [i for i in a if i not in EXCLUDE]
out.append(f"## A vs B (same {len(ids)} tasks): wrong edits shipped A {sum(a[i]['oracle']=='different' for i in ids)}, B {sum(b[i]['oracle']=='different' for i in ids)}; "
           f"B still wrong AND tool said DIFFERS on the final edit (agent overrode it): {sum(b[i]['oracle']=='different' and b[i]['check_edit']=='DIFFERS' for i in ids)}; B wrong and tool said SAME/UNVERIFIED: {sum(b[i]['oracle']=='different' and b[i]['check_edit']!='DIFFERS' for i in ids)}")
print("\n".join(out))
