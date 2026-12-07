"""Real public dbt models: refactors that must pass and bugs that must be caught.

Projects (public, read-only clones; nothing is sent anywhere):
  jaffle-shop           dbt-labs/jaffle-shop (dbt 2 layout; 6 source tables, 12 models, macros, dbt_utils)
  jaffle_shop_duckdb    dbt-labs/jaffle_shop_duckdb (3 seeds, 5 models)

For every model file a set of edits is applied one at a time to a fresh copy of the project, and
`fixwitness check <file>` runs on it. Edits are written by one author and labelled by hand:

  E  refactor that cannot change the result (keyword case, ON operands swapped, two independent CTEs
     reordered, a CTE renamed, the final select wrapped in a subquery)
  B  a change that changes the result for some data (left join -> inner join, count(distinct x) -> count(x),
     sum -> max, asc -> desc, > -> >=, a CASE value)
  D  a change that matters only if the input has identical whole rows (select distinct; count(x) ->
     count(distinct x) on an id): reported apart, because whether it is a bug depends on the data

Verdicts: FAIL (a difference was found), PASS (none on the generated inputs), other (INCONCLUSIVE, error,
timeout). Catch rate = B edits that gave FAIL; false alarm = E edits that gave FAIL.

Usage:
  python3 benchmark/realmodels/run.py --project NAME=PATH [--project ...] [--workers 4] [--max-cases 40]
          [--only MODEL,MODEL] [--out benchmark/realmodels/results.csv]

jaffle-shop's packages.yml names dbt_utils on the dbt package hub; when --local-dbt-utils PATH is given,
that line is replaced by a local copy (for a machine that can not reach the hub). That is the only change
made to any project.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

JINJA = re.compile(r"(\{\{.*?\}\}|\{%.*?%\}|\{#.*?#\})", re.DOTALL)


def outside_jinja(text: str, fn) -> str:
    """Apply fn to the SQL between Jinja tags only."""
    parts = JINJA.split(text)
    return "".join(p if i % 2 else fn(p) for i, p in enumerate(parts))


def upper_keywords(text: str) -> str:
    kw = r"\b(select|from|where|group by|order by|left join|inner join|join|on|as|case|when|then|else|end|and|or|not|with|over|partition by)\b"
    return outside_jinja(text, lambda s: re.sub(kw, lambda m: m.group(1).upper(), s))


def swap_on_operands(text: str) -> str:
    return re.sub(r"(?m)^(\s*(?:on\s+)?)(\w+\.\w+)\s*=\s*(\w+\.\w+)\s*$", r"\1\3 = \2", text, count=1)


def top_level_ctes(text: str):
    """[(name, start, end)] of the CTEs of the first WITH: end is just after the closing paren."""
    m = re.search(r"(?i)\bwith\b", text)
    if not m:
        return []
    out, i = [], m.end()
    pat = re.compile(r"\s*(\w+)\s+as\s*\(", re.I)
    while True:
        mm = pat.match(text, i)
        if not mm:
            return out
        depth, j = 1, mm.end()
        while depth and j < len(text):
            depth += (text[j] == "(") - (text[j] == ")")
            j += 1
        out.append((mm.group(1), mm.start(1), j))
        k = re.compile(r"\s*,").match(text, j)
        if not k:
            return out
        i = k.end()


def reorder_ctes(text: str) -> str:
    """Swap the first two adjacent CTEs when the second does not use the first."""
    ctes = top_level_ctes(text)
    for (n1, s1, e1), (n2, s2, e2) in zip(ctes, ctes[1:]):
        if not re.search(rf"\b{re.escape(n1)}\b", text[s2:e2].split("(", 1)[1]) and \
                not re.search(rf"\b{re.escape(n2)}\b", text[s1:e1].split("(", 1)[1]):
            return text[:s1] + text[s2:e2] + text[e1:s2] + text[s1:e1] + text[e2:]
    return text


def rename_cte(text: str) -> str:
    ctes = top_level_ctes(text)
    if len(ctes) < 2:
        return text
    name = ctes[-1][0]
    new = name + "_v2"
    return outside_jinja(text, lambda s: re.sub(rf"\b{re.escape(name)}\b", new, s))


def wrap_final(text: str) -> str:
    return re.sub(r"(?s)select \* from (\w+)\s*$", r"select * from (select * from \1) as wrapped\n", text.rstrip() + "\n", count=1)


def sub1(pattern: str, repl: str):
    return lambda text: outside_jinja(text, lambda s: re.sub(pattern, repl, s, count=1, flags=re.I)) \
        if re.search(pattern, text, flags=re.I) else text


EDITS = [
    ("E", "keywords_upper", upper_keywords),
    ("E", "on_operands_swapped", swap_on_operands),
    ("E", "ctes_reordered", reorder_ctes),
    ("E", "cte_renamed", rename_cte),
    ("E", "final_select_wrapped", wrap_final),
    ("B", "left_to_inner_join", sub1(r"\bleft join\b", "inner join")),
    ("B", "count_distinct_dropped", sub1(r"count\(\s*distinct\s+", "count(")),
    ("D", "count_becomes_distinct", sub1(r"\bcount\((?!\s*(distinct|\*))", "count(distinct ")),
    ("B", "sum_to_max", sub1(r"\bsum\(", "max(")),
    ("B", "asc_to_desc", sub1(r"\basc\b", "desc")),
    ("B", "gt_to_gte", sub1(r"(\w) > (\d)", r"\1 >= \2")),
    ("B", "case_value_changed", sub1(r"\bthen 1\b", "then 2")),
    ("D", "select_distinct", sub1(r"(?s)(select \* from \w+)\s*$", r"select distinct * from \1")),
]


# Labels corrected by hand after a first run, on reading the model: in jaffle_shop_duckdb's customers.sql the
# first `left join` joins payments to orders and the result is grouped by orders.customer_id; a payment
# with no order only makes a NULL group, which the later join to customers never matches, so inner join
# gives the same output and the edit is a refactor, not a bug.
RELABEL = {("jaffle_shop_duckdb", "customers", "left_to_inner_join"): "E"}


def models_of(project: Path) -> list[Path]:
    return sorted(p for p in (project / "models").rglob("*.sql") if "metricflow" not in p.name)


def one(job):
    name, root, rel, label, edit, fn, max_cases, local_utils, keep = job
    text = (root / rel).read_text(encoding="utf-8")
    new = fn(text)
    if new == text:
        return None
    with tempfile.TemporaryDirectory(prefix="rm-") as tmp:
        work = Path(tmp) / "p"
        shutil.copytree(root, work, ignore=shutil.ignore_patterns(".git", "target", "dbt_packages", ".fixwitness"))
        if local_utils and (work / "packages.yml").exists():
            (work / "packages.yml").write_text(f"packages:\n  - local: {local_utils}\n")
        subprocess.run(["git", "init", "-q"], cwd=work, check=True)
        subprocess.run(["git", "add", "-A"], cwd=work, check=True)
        subprocess.run(["git", "-c", "user.email=a@b", "-c", "user.name=a", "commit", "-qm", "base"], cwd=work, check=True)
        (work / rel).write_text(new, encoding="utf-8")
        t0 = time.time()
        try:
            r = subprocess.run(["fixwitness", "check", str(rel), "--json", "--max-cases", str(max_cases),
                                "--time-budget", "150"], cwd=work, capture_output=True, text=True, timeout=600)
            secs = time.time() - t0
            try:
                d = json.loads(r.stdout)
                verdict, code, why = d["verdict"], d.get("reason_code", ""), "; ".join(d.get("reasons", []))[:200]
            except Exception:
                verdict, code, why = "ERROR", "", (r.stderr or r.stdout).strip().splitlines()[-1][:200] if (r.stderr or r.stdout).strip() else ""
        except subprocess.TimeoutExpired:
            secs, verdict, code, why = time.time() - t0, "TIMEOUT", "", "over 600 s"
    label = RELABEL.get((name, rel.stem, edit), label)
    return {"project": name, "model": rel.stem, "edit": edit, "label": label, "verdict": verdict,
            "reason_code": code, "seconds": round(secs, 1), "why": why}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", action="append", required=True, help="NAME=PATH")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--max-cases", type=int, default=40)
    ap.add_argument("--only", default="")
    ap.add_argument("--local-dbt-utils", default="")
    ap.add_argument("--out", default=str(Path(__file__).with_name("results.csv")))
    a = ap.parse_args()
    only = set(filter(None, a.only.split(",")))
    jobs = []
    for spec in a.project:
        name, path = spec.split("=", 1)
        root = Path(path).resolve()
        for m in models_of(root):
            if only and m.stem not in only:
                continue
            for label, edit, fn in EDITS:
                jobs.append((name, root, m.relative_to(root), label, edit, fn, a.max_cases, a.local_dbt_utils, False))
    rows = []
    with ThreadPoolExecutor(a.workers) as ex, open(a.out, "w", newline="") as fh:
        w = csv.DictWriter(fh, ["project", "model", "edit", "label", "verdict", "reason_code", "seconds", "why"])
        w.writeheader()
        for res in ex.map(one, jobs):
            if res:
                rows.append(res)
                w.writerow(res)
                fh.flush()
                print(res["project"], res["model"], res["edit"], res["label"], res["verdict"], res["seconds"], flush=True)
    b = [r for r in rows if r["label"] == "B"]
    e = [r for r in rows if r["label"] == "E"]
    caught = sum(r["verdict"] == "FAIL" for r in b)
    false = sum(r["verdict"] == "FAIL" for r in e)
    d = [r for r in rows if r["label"] == "D"]
    other = [r for r in rows if r["verdict"] not in ("FAIL", "PASS")]
    secs = sorted(r["seconds"] for r in rows)
    print(f"\ndata-dependent edits flagged {sum(r['verdict'] == 'FAIL' for r in d)}/{len(d)}")
    print(f"bugs caught {caught}/{len(b)}; false alarms {false}/{len(e)}; not decided {len(other)}; "
          f"median {secs[len(secs)//2] if secs else 0}s, max {secs[-1] if secs else 0}s")


if __name__ == "__main__":
    sys.exit(main())
