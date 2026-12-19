"""Compile one dbt project at one commit with real dbt (dbt-duckdb, in-memory, no network, no warehouse) and keep target/manifest.json.
Usage: dbt_compile.py REPO_CLONE SHA OUT_DIR [--pkgs DIR]
Packages: dbt_utils / fivetran_utils / spark_utils / audit_helper come from local clones (hub.getdbt.com is not reachable),
copied from PKGS at fixed tags. Fivetran packages are compiled through their own integration_tests project (local package ../)."""
import json, os, shutil, subprocess, sys, tempfile
from pathlib import Path
repo, sha, out = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
PKGS = Path(os.environ.get("PKGS", "/home/user/pkgs"))
TAGS = {"dbt_utils": ("dbt-utils", "1.3.0"), "fivetran_utils": ("dbt_fivetran_utils", "v0.4.14"),
        "spark_utils": ("spark-utils", "0.3.3"), "audit_helper": ("dbt-audit-helper", None),
        "dbt_date": ("dbt-date", None), "dbt_expectations": ("dbt-expectations", None)}
out.mkdir(parents=True, exist_ok=True)
wt = Path(tempfile.mkdtemp(prefix="wt_", dir=os.environ.get("WT", "/tmp")))
def run(cmd, **kw): return subprocess.run(cmd, capture_output=True, text=True, **kw)
r = run(["git", "-C", str(repo), "worktree", "add", "--detach", str(wt), sha]); 
if r.returncode: print("WORKTREE_FAIL", r.stderr[:300]); sys.exit(2)
try:
    proj = wt
    for cand in ("integration_tests", "integration_test_project", "dbt", "."):
        if (wt / cand / "dbt_project.yml").exists() and (cand != "." or not (wt / "integration_tests" / "dbt_project.yml").exists()):
            proj = wt / cand
            if cand in ("integration_tests", "integration_test_project"): break
    import yaml
    src = wt / "_pk"; src.mkdir()
    for name, (d, tag) in TAGS.items():
        if tag: run(["git", "-C", str(PKGS / d), "checkout", "-q", tag])
        shutil.copytree(PKGS / d, src / name, ignore=shutil.ignore_patterns(".git", "integration_tests", "dbt_packages", "packages.yml"))
    locals_ = [f"{name}" for name in TAGS]
    if proj != wt and proj.name == "integration_tests":    # the package under test (local: ../)
        pname = yaml.safe_load((wt / "dbt_project.yml").read_text())["name"]
        shutil.copytree(wt, src / pname, ignore=shutil.ignore_patterns(".git", "integration_tests", "dbt_packages", "packages.yml", "_pk"))
        locals_.append(pname)
    (proj / "packages.yml").write_text("packages:\n" + "".join(f"  - local: {(src / n).resolve()}\n" for n in locals_))
    prof = wt / "_profiles"; prof.mkdir()
    cfg = yaml.safe_load((proj / "dbt_project.yml").read_text())
    pname = cfg.get("profile") or "default"
    # seeds are the source tables (Fivetran integration tests): build them in the schema the sources' `*_schema` var names
    sch = next((str(v) for k, v in (cfg.get("vars") or {}).items() if str(k).endswith("_schema") and isinstance(v, str)), "main")
    (prof / "profiles.yml").write_text(f"{pname}:\n  target: dev\n  outputs:\n    dev:\n      type: duckdb\n      path: '{wt}/_wh.duckdb'\n      schema: {sch}\n")
    tgt = out / "target"
    env = dict(os.environ, DBT_SEND_ANONYMOUS_USAGE_STATS="false", DBT_PARTIAL_PARSE="false")
    pr = run(["dbt", "deps", "--project-dir", str(proj), "--profiles-dir", str(prof)], env=dict(os.environ, DBT_SEND_ANONYMOUS_USAGE_STATS="false"))
    (out / "dbt_deps.log").write_text(pr.stdout[-3000:] + pr.stderr[-2000:])
    sd = run(["dbt", "seed", "--project-dir", str(proj), "--profiles-dir", str(prof), "--target-path", str(out / "target_seed"), "--log-path", str(out / "logs"), "--quiet"],
             env=dict(os.environ, DBT_SEND_ANONYMOUS_USAGE_STATS="false"), timeout=1500)
    (out / "dbt_seed.log").write_text(sd.stdout[-3000:] + sd.stderr[-2000:])
    # run the models too (ignore failures): macros such as get_column_values need the upstream relations to exist, and the catalog then has model columns
    run(["dbt", "run", "--exclude", "resource_type:test", "--project-dir", str(proj), "--profiles-dir", str(prof), "--target-path", str(out / "target_run"), "--log-path", str(out / "logs"), "--quiet"],
        env=dict(os.environ, DBT_SEND_ANONYMOUS_USAGE_STATS="false"), timeout=1500)
    r = run(["dbt", "docs", "generate", "--exclude", "resource_type:test", "--project-dir", str(proj), "--profiles-dir", str(prof), "--target-path", str(tgt), "--log-path", str(out / "logs"), "--no-partial-parse", "--quiet"],
            env=env, timeout=900)
    (out / "dbt_compile.log").write_text(r.stdout[-6000:] + "\n--- stderr\n" + r.stderr[-3000:])
    m = tgt / "manifest.json"
    print("OK" if m.exists() and r.returncode == 0 else ("PARSED_ONLY" if m.exists() else "FAIL"), r.returncode, proj.relative_to(wt))
finally:
    run(["git", "-C", str(repo), "worktree", "remove", "--force", str(wt)])
