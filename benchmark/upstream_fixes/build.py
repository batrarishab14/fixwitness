"""python build.py [--only ID,...]  Render old (sha^) and new (sha) macro SQL for each case in cases_def.py -> cases_rendered.json.
Needs the upstream repos cloned read-only under $UPSTREAM_DIR (default ~/up). Reports cases that cannot be rendered (excluded, reason kept)."""
import json, os, re, sys
import dbtshim as S
from cases_def import CASES

BASE = os.environ.get("UPSTREAM_DIR", os.path.expanduser("~/up"))
SCALAR = re.compile(r"select\s+count\(\*\)(\s+as\s+\w+)?\s+from\s+\w+\s*;?\s*$", re.I)

def rel(x):
    return S.Rel(x[1:]) if isinstance(x, str) and x.startswith("@") else x

def wrap(sql, fc, mode):
    if mode == "query":
        return sql.strip().rstrip(";")
    if mode == "cols":
        return f"select {sql} from t"
    if mode == "expr":
        return f"select {sql} as v from t"
    sql = sql.strip().rstrip(";")
    if fc is None and SCALAR.search(sql):          # old-style test: returns the failure count itself
        return sql
    return f"select {fc or 'count(*)'} as n from (\n{sql}\n) q"

def one(c, rev):
    repo = f"{BASE}/{c['repo']}"
    files = S.files_at(repo, rev)
    extra = S.files_at(f"{BASE}/dbt-utils", "HEAD") if c["repo"] != "dbt-utils" else None
    sql, fc = S.render(files, c["macro"], [rel(a) for a in c["args"]], {k: rel(v) for k, v in c["kwargs"].items()}, c["tables"], extra, c.get("pref", "default"))
    return wrap(sql, fc, c["mode"])

if __name__ == "__main__":
    only = None
    if "--only" in sys.argv: only = sys.argv[sys.argv.index("--only") + 1].split(",")
    out = []
    for c in CASES:
        if only and c["id"] not in only: continue
        rec = {k: c[k] for k in ("id", "repo", "sha", "macro", "label", "tables", "note")}
        org = "calogica" if c["repo"] in ("dbt-expectations", "dbt-date") else "dbt-labs"
        rec["source"] = f"https://github.com/{org}/{c['repo']}/commit/{c['sha']}"
        try:
            rec["old"], rec["new"] = one(c, c["sha"] + "^"), one(c, c["sha"])
            rec["status"] = "same_sql" if re.sub(r"\s+", " ", rec["old"]) == re.sub(r"\s+", " ", rec["new"]) else "ok"
        except S.ShimError as e:
            rec["status"] = "excluded: " + str(e)
        except Exception as e:
            rec["status"] = f"excluded: {type(e).__name__}: {str(e)[:80]}"
        if rec["status"] == "ok":   # both queries must at least run on empty tables, else it is a crash, not a behaviour comparison
            import duckdb
            con = duckdb.connect()
            for t, cols in c["tables"].items():
                con.execute(f"create table {t} ({', '.join(f'{k} {v}' for k, v in cols.items())})")
            for side in ("old", "new"):
                try: con.execute(rec[side]).fetchall()
                except Exception as e: rec["status"] = f"excluded: {side} query does not run on empty tables ({str(e).splitlines()[0][:70]})"; break
        print(c["id"], c["sha"], rec["status"])
        out.append(rec)
    json.dump(out, open("cases_rendered.json" if not only else "/tmp/partial.json", "w"), indent=1)
