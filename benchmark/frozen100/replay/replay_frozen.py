"""Replay the replayable frozen cases (SELECTION_RULE_v2, cases_frozen.csv) once, untuned.

Inputs are NOT hand-written: for each changed macro, the first maintainer test call in the
upstream repo's integration_tests/ at the commit is parsed (ast), and every ref('x') is mapped
to the upstream seed CSV named x.csv, loaded into DuckDB with its inferred column types.
Rendering reuses benchmark/upstream_fixes/dbtshim.py (old = parent, new = commit).
Usage: python replay_frozen.py <clones_dir> <cases.csv> <out.json>
"""
import ast, csv, json, os, re, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "upstream_fixes"))
import dbtshim as S
import duckdb

CLONES, CASES, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
REPOS = {"dbt-utils", "dbt-audit-helper", "dbt-codegen"}   # repos with seed CSVs and test calls
JLIT = [(r"\btrue\b", "True"), (r"\bfalse\b", "False"), (r"\bnone\b", "None")]

def git(repo, *a):
    return subprocess.run(["git", "-C", os.path.join(CLONES, repo), *a], capture_output=True, text=True).stdout

def call_text(src, name):
    m = re.search(r"\b" + re.escape(name) + r"\s*\(", src)
    if not m: return None
    i, depth, j = m.end(), 1, m.end()
    while j < len(src) and depth:
        depth += {"(": 1, ")": -1}.get(src[j], 0); j += 1
    return src[m.end():j - 1] if depth == 0 else None

def set_vars(src, rels):
    """Simple one-line {% set NAME = expr %} in the test model, evaluated when possible."""
    env = {}
    def ref(*a): rels.append(a[-1]); return S.Rel(a[-1])
    base = {"ref": ref, "source": ref, "True": True, "False": False, "None": None}
    for name, expr in re.findall(r"\{%-?\s*set\s+(\w+)\s*=\s*(.*?)\s*-?%\}", src):
        t = expr
        for pat, rep in JLIT: t = re.sub(pat, rep, t)
        try:
            env[name] = eval(t, dict(base, **env), {})
        except Exception:
            pass
    return env

def parse_args(argtext, rels, env=None):
    def ref(*a): rels.append(a[-1]); return S.Rel(a[-1])
    ns = {"ref": ref, "source": ref, "True": True, "False": False, "None": None}
    ns.update(env or {})
    t = argtext
    for pat, rep in JLIT: t = re.sub(pat, rep, t)
    node = ast.parse(f"_f({t})", mode="eval").body
    args = [eval(compile(ast.Expression(a), "x", "eval"), ns, {}) for a in node.args]
    kwargs = {k.arg: eval(compile(ast.Expression(k.value), "x", "eval"), ns, {}) for k in node.keywords}
    return args, kwargs

def seed_path(repo, commit, name):
    for p in git(repo, "ls-tree", "-r", "--name-only", commit, "integration_tests").split():
        if re.search(r"(^|/)" + re.escape(name) + r"\.csv$", p): return p
    return None

def load_tables(repo, commit, names):
    con = duckdb.connect()
    tables = {}
    for n in set(names):
        p = seed_path(repo, commit, n)
        if p is None: raise S.ShimError(f"no seed for {n}")
        csv_text = git(repo, "show", f"{commit}:{p}")
        tmp = f"/tmp/work/seed_{repo}_{commit[:8]}_{n}.csv"
        open(tmp, "w").write(csv_text)
        con.execute(f"create or replace table {n} as select * from read_csv_auto('{tmp}', all_varchar=false)")
        tables[n] = {c: t for c, t, *_ in con.execute(f"describe {n}").fetchall()}
    return tables, con

def wrap(sql):
    return f"select count(*) as n from (\n{sql.strip().rstrip(';')}\n) q"

def main():
    rows = [r for r in csv.DictReader(open(CASES)) if r["repo"] in REPOS]
    out = []
    for r in rows:
        rec = dict(commit=r["commit"], repo=r["repo"], stratum=r["stratum"], subject=r["subject"][:80], status="", old="", new="", tables={})
        try:
            parent, commit, repo = r["parent"], r["commit"], r["repo"]
            files = [f for f in git(repo, "diff", "--name-only", parent, commit).split() if re.search(r"(^|/)macros/.*\.sql$", f)]
            if not files: raise S.ShimError("no changed macro")
            new_src = {f: git(repo, "show", f"{commit}:{f}") for f in files}
            macros = sorted({m for t in new_src.values() for m in re.findall(r"\{%-?\s*macro\s+(\w+)\s*\(", t)})
            tests = [f for f in git(repo, "ls-tree", "-r", "--name-only", commit, "integration_tests").split() if f.endswith(".sql")]
            chosen = None
            for m in macros:
                for tf in tests:
                    txt = git(repo, "show", f"{commit}:{tf}")
                    ct = call_text(txt, m)
                    if ct is not None:
                        chosen = (m, ct, txt); break
                if chosen: break
            if not chosen: raise S.ShimError("no maintainer test call")
            macro, ct, ttxt = chosen
            rels = []
            args, kwargs = parse_args(ct, rels, set_vars(ttxt, rels))
            tables, con = load_tables(repo, commit, rels)
            rec["tables"] = tables
            extra = S.files_at(os.path.join(CLONES, "dbt-utils"), "HEAD") if repo != "dbt-utils" else None
            old_sql, _ = S.render(S.files_at(os.path.join(CLONES, repo), parent), macro, args, kwargs, tables, extra)
            new_sql, _ = S.render(S.files_at(os.path.join(CLONES, repo), commit), macro, args, kwargs, tables, extra)
            rec["old"], rec["new"] = wrap(old_sql), wrap(new_sql)
            rec["macro"] = macro
            for side in ("old", "new"):
                con.execute(rec[side]).fetchall()   # must run on the seed data
            rec["status"] = "ok" if rec["old"] != rec["new"] else "same_sql"
        except Exception as e:
            rec["status"] = f"excluded: {type(e).__name__}: {str(e).splitlines()[0][:90] if str(e) else ''}"
        print(r["commit"][:8], r["stratum"], rec["status"], flush=True)
        out.append(rec)
    json.dump(out, open(OUT, "w"), indent=1)

if __name__ == "__main__":
    main()
