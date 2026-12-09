"""Replay frozen cases through real dbt (dbt-core 1.11 + dbt-duckdb 1.11.1), once, untuned.

For each case, old (parent) and new (commit) trees are extracted from the read-only clone with
git archive. `dbt seed` loads the upstream's own seeds; `dbt compile` renders the maintainer's
integration test model that calls a changed macro. The compiled SQL of each side is checked by
fixwitness sqlequiv (200 generated inputs, seed 1337, DuckDB), same call as upstream_fixes/run.py.

Usage: python dbt_replay.py <clones_dir> <cases.csv> <workdir> <out.json>
"""
import csv, glob, json, os, re, shutil, subprocess, sys
CLONES, CASES, WORK, OUT = sys.argv[1:5]
REPOS = {"dbt-utils", "dbt-audit-helper", "dbt-codegen", "dbt-expectations", "dbt-date", "elementary", "dbt-external-tables", "dbt_github", "dbt_salesforce", "dbt-unit-testing", "automate-dv", "dbt_zendesk", "dbt_jira", "dbt_hubspot", "dbt_shopify"}
MACRO_RE = re.compile(r"\{%-?\s*macro\s+(\w+)\s*\(")
FW_SRC = "/tmp/work/fw/src"
DBT_BIN = os.environ.get("DBT_BIN", "/tmp/work/venv/bin/dbt")   # dbt-core version under test
DBT_VERSION = subprocess.run([DBT_BIN, "--version"], capture_output=True, text=True).stdout.split("installed:")[1].split()[0]
sys.path.insert(0, FW_SRC)

def git(repo, *a):
    return subprocess.run(["git", "-C", os.path.join(CLONES, repo), *a], capture_output=True, text=True).stdout

def call_text(src, name):
    m = re.search(r"\b" + re.escape(name) + r"\s*\(", src)
    if not m: return None
    depth, j = 1, m.end()
    while j < len(src) and depth:
        depth += {"(": 1, ")": -1}.get(src[j], 0); j += 1
    return src[m.end():j-1] if depth == 0 else None

def find_model(repo, commit, macros):
    files = [f for f in git(repo, "ls-tree", "-r", "--name-only", commit, "integration_tests/models").split() if f.endswith(".sql")]
    for m in macros:
        for f in files:
            if call_text(git(repo, "show", f"{commit}:{f}"), m) is not None:
                return f, m
    return None, None

def vendor_hub_packages(proj):
    """hub.getdbt.com is blocked here. Each Hub package in packages.yml is replaced by a shallow
    copy of its GitHub repo (owner/name, hyphens for underscores). Versions are NOT pinned: a
    deviation recorded in the results."""
    pf = os.path.join(proj, "packages.yml")
    if not os.path.exists(pf): return
    txt = open(pf).read()
    names = re.findall(r"package:\s*['\"]?([\w.-]+/[\w.-]+)", txt)
    if not names: return
    out = []
    for nm in names:
        owner, pkg = nm.split("/")
        dest = os.path.join("/tmp/work/vendor", pkg)
        if not os.path.isdir(dest):
            ok = False
            cands = [pkg.replace('_', '-'), f"dbt-{pkg.replace('_', '-')}", f"dbt-{pkg.replace('_', '-').replace('-source', '')}"]
            cands += [c.replace("hubspot-source", "hubspot-source") for c in cands]
            for name in dict.fromkeys(cands):
                url = f"https://github.com/{owner}/{name}.git"
                if subprocess.run(["git", "clone", "-q", "--depth", "1", url, dest], capture_output=True, text=True,
                                  env=dict(os.environ, GIT_TERMINAL_PROMPT="0")).returncode == 0:
                    ok = True; break
            if not ok: raise RuntimeError(f"vendor {nm}: no GitHub repo found")
        out.append(f"  - local: {dest}")
    open(pf, "w").write("packages:\n" + "\n".join(out) + "\n")

def run_side(repo, rev, tag, case_dir, model_rel):
    d = os.path.join(case_dir, tag)
    shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
    subprocess.run(f"git -C {os.path.join(CLONES, repo)} archive {rev} | tar -x -C {d}", shell=True, check=True)
    proj = os.path.join(d, "integration_tests")
    if not os.path.exists(os.path.join(proj, "dbt_project.yml")): raise RuntimeError("no integration_tests project at this commit")
    prof = os.path.join(d, "profiles"); os.makedirs(prof)
    yml = open(os.path.join(proj, "dbt_project.yml")).read()
    pj = re.search(r"^name:\s*['\"]?([\w-]+)", yml, re.M).group(1)
    pname = re.search(r"^profile:\s*['\"]?([\w-]+)", yml, re.M).group(1)
    open(os.path.join(prof, "profiles.yml"), "w").write(
        f"{pname}:\n  target: dev\n  outputs:\n    dev:\n      type: duckdb\n      path: {d}/wh.duckdb\n      threads: 1\n")
    vendor_hub_packages(proj)
    vendor_hub_packages(os.path.dirname(proj))   # the package's own packages.yml is resolved too
    env = dict(os.environ, DBT_PROFILES_DIR=prof, GIT_TERMINAL_PROMPT="0", DBT_SEND_ANONYMOUS_USAGE_STATS="false")
    def dbt(*args):
        return subprocess.run([DBT_BIN, *args, "--project-dir", proj, "--profiles-dir", prof, "--no-use-colors"],
                              capture_output=True, text=True, env=env, cwd=proj, timeout=900)
    for step, args in (("deps", ["deps"]), ("seed", ["seed"]), ("compile", ["compile", "--select", os.path.splitext(os.path.basename(model_rel))[0]])):
        r = dbt(*args)
        if r.returncode:
            lines = [l.strip() for l in (r.stdout + r.stderr).splitlines() if l.strip()]
            hit = [l for l in lines if re.search(r"error|exception|parsing|not found|compilation", l, re.I)] or lines[-1:]
            raise RuntimeError(f"{step}: " + (hit[0][:140] if hit else "failed"))
    name = os.path.splitext(os.path.basename(model_rel))[0]
    hits = glob.glob(os.path.join(proj, "target", "compiled", "**", "models", "**", name + ".sql"), recursive=True)
    if not hits: raise RuntimeError("compiled SQL not found for " + name)
    sql = open(sorted(hits, key=len)[0]).read()
    sql = re.sub(r'"(?:wh|main)"\."(?:main"\.)?"?(\w+)"?', r"\1", sql)
    return sql, os.path.join(proj, "wh.duckdb")

def tables_from(duck):
    import duckdb
    con = duckdb.connect(duck, read_only=True)
    return {t: {c: ty for c, ty, *_ in con.execute(f"describe {t}").fetchall()} for (t,) in con.execute("show tables").fetchall()}

def main():
    from fixwitness import sqlequiv
    rows = [r for r in csv.DictReader(open(CASES)) if r["repo"] in REPOS]
    out = []
    for r in rows:
        c8 = r["commit"][:8]; case_dir = os.path.join(WORK, DBT_VERSION, c8)
        rec = dict(commit=r["commit"], repo=r["repo"], stratum=r["stratum"], subject=r["subject"][:70], status="", verdict="", detail="", dbt_core=DBT_VERSION)
        try:
            parent, commit, repo = r["parent"], r["commit"], r["repo"]
            changed = [f for f in git(repo, "diff", "--name-only", parent, commit).split() if re.search(r"(^|/)macros/.*\.sql$", f)]
            macros = sorted({m for f in changed for m in MACRO_RE.findall(git(repo, "show", f"{commit}:{f}"))})
            model_rel, macro = find_model(repo, commit, macros)
            if not model_rel:   # v3: a changed package model, compiled inside the integration project
                pm = [f for f in git(repo, "diff", "--name-only", parent, commit).split()
                      if re.search(r"(^|/)models/.*\.sql$", f) and "integration_tests" not in f]
                if not pm: raise RuntimeError("no replayable change")
                model_rel, macro = pm[0], "(model)"
            rec["model"], rec["macro"] = model_rel, macro
            old_sql, _ = run_side(repo, parent, "old", case_dir, model_rel)
            new_sql, duck = run_side(repo, commit, "new", case_dir, model_rel)
            if " ".join(old_sql.split()) == " ".join(new_sql.split()):
                rec.update(status="ok", verdict="same_sql")
            else:
                res = sqlequiv.check_equivalence(old_sql, new_sql, tables_from(duck), None, None, 200, 1337, False)
                rec.update(status="ok", verdict=res["verdict"], detail=res.get("detail", "")[:160].replace("\n", " "))
        except Exception as e:
            rec["status"] = "excluded: " + f"{type(e).__name__}: {str(e).splitlines()[0][:120] if str(e) else ''}"
        print(c8, r["stratum"], rec["status"], rec["verdict"], flush=True)
        out.append(rec)
    json.dump(out, open(OUT, "w"), indent=1)

if __name__ == "__main__":
    main()
