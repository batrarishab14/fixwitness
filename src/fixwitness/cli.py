"""Command-line interface: fixwitness check | init | replay | demo | categories | mcp."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from fixwitness import __version__
from fixwitness.cases import CATEGORY_DESCRIPTIONS, DEFAULT_KIND, SampleError
from fixwitness.config import ConfigError, load_config
from fixwitness.core import dry_run, replay, run_check
from fixwitness.report import markdown, plan_text, write_outputs
from fixwitness.runner import RunConfigError

EXAMPLES = Path(__file__).parent / "examples"


def _csv_list(value: str | None) -> list[str] | None:
    if value is None:
        return None
    return [v.strip() for v in value.split(",") if v.strip()]


def _table_map(values: list[str] | None, flag: str) -> dict[str, str] | None:
    if not values:
        return None
    out = {}
    for item in values:
        name, sep, path = item.partition("=")
        if not sep or not name.strip() or not path.strip():
            raise ConfigError(f"{flag} expects NAME=FILE.csv, got {item!r}")
        out[name.strip()] = str((Path.cwd() / Path(path.strip()).expanduser()).resolve())
    return out


def _overrides(args: argparse.Namespace) -> dict:
    return {
        "tables": _table_map(args.table, "--table"),
        "incident_tables": _table_map(args.incident_table, "--incident-table"),
        "engine": args.engine, "sql_ordered": True if args.sql_ordered else None,
        "dialect": args.dialect, "after_dialect": args.after_dialect, "sql_outputs": _csv_list(args.sql_outputs),
        "function": args.function, "library": args.library,
        "manifest": args.manifest, "base_manifest": args.base_manifest, "dbt_upgrade": args.dbt_upgrade, "warehouse": args.warehouse,
        "path": args.path, "base": args.base, "command": args.command, "incident": args.incident,
        "incident_expected": args.incident_expected,
        "attacks": True if args.attacks else (False if args.no_attacks else None),
        "before": args.before, "after": args.after, "sample": args.sample, "run": args.run,
        "run_after": args.run_after,
        "columns": _csv_list(args.columns), "review": _csv_list(args.review), "output": args.output,
        "ignore_columns": _csv_list(args.ignore_columns), "ignore_patterns": args.ignore_pattern or None,
        "expect_change": _csv_list(getattr(args, "expect_change", None)),
        "tolerance": args.tolerance, "unordered": True if args.unordered else None,
        "auto_ignore_unstable": False if args.no_auto_ignore else None,
        "shrink": False if getattr(args, "no_shrink", False) else None,
        "exercise_check": False if getattr(args, "no_exercise_check", False) else None,
        "strict_robustness": True if getattr(args, "strict_robustness", False) else None,
        "same_numbers": True if getattr(args, "same_numbers", False) else None,
        "review_unseen": True if getattr(args, "review_unseen", False) else (
            False if getattr(args, "no_review_unseen", False) else None),
        "profile": getattr(args, "profile", None),
        "lenient_dbt": True if getattr(args, "lenient_dbt", False) else None,
        "max_cases": args.max_cases, "time_budget": args.time_budget, "seed": args.seed, "timeout": args.timeout, "workers": args.workers,
        "pass_env": args.pass_env or None, "max_memory_mb": args.max_memory_mb, "allow_any_command": True if args.allow_any_command else None,
        "no_network": True if args.no_network else None,
    }


def _config(args: argparse.Namespace):
    config_path = Path(args.config) if args.config else None
    explicit = args.path or args.before or args.command
    if config_path is None and not explicit and Path("fixwitness.toml").is_file():
        config_path = Path("fixwitness.toml")
    overrides = _overrides(args)
    if config_path is None and Path("fixwitness.toml").is_file():  # differences marked as intended still apply
        import tomllib
        try:
            with open("fixwitness.toml", "rb") as fh:
                overrides["accept"] = tomllib.load(fh).get("accept")
        except (OSError, tomllib.TOMLDecodeError):
            pass
    return load_config(config_path, overrides)


def _whole_change(cfg, args: argparse.Namespace) -> int | None:
    """Several checks for one change (the whole working tree, or a file with several changed
    functions); None when the change is a single ordinary check."""
    from fixwitness.changes import plan_items, run_items, summary_markdown
    if cfg.dbt_upgrade:
        return None
    whole = not (cfg.path or cfg.command or cfg.before or cfg.after or cfg.manifest)
    if not whole and not (cfg.path and not cfg.command and not cfg.function
                          and cfg.resolve(cfg.path).suffix == ".py"):
        return None
    try:
        items, skipped = plan_items(cfg)
    except Exception as exc:
        if whole:
            raise ConfigError(f"nothing to check: {exc}") from exc
        return None
    if not whole and len(items) == 1 and items[0].kind == "script":
        return None
    if not items:
        print("fixwitness: nothing to check in this change" + (
            ": " + "; ".join(f"{p} ({why})" for p, why in skipped) if skipped else
            f": no file differs from {cfg.base or 'HEAD'}. Edit a SQL, dbt, pandas or script file and run it again, "
            "or compare with another branch: fixwitness check --base main"))
        return 0 if whole else 1
    if args.dry_run:
        for it in items:
            print(f"  {it.kind:10} {it.target}")
        for p, why in skipped:
            print(f"  {'skipped':10} {p}: {why}")
        return 0
    out = Path(args.out_dir)
    result = run_items(cfg, items, out)
    text = summary_markdown(result, skipped)
    out.mkdir(parents=True, exist_ok=True)
    if not (out / ".gitignore").exists():  # keep reports out of `git add -A`, e.g. after a failed pre-commit hook
        (out / ".gitignore").write_text("*\n", encoding="utf-8")
    (out / "report.md").write_text(text, encoding="utf-8")
    _open(args, _write_whole_html(result, skipped, out, cfg))
    clean = {"verdict": result["verdict"], "checks": [{k: v for k, v in r.items() if not k.startswith("_")}
                                                       for r in result["checks"]],
             "not_checked": [{"path": p, "why": w} for p, w in skipped]}
    from fixwitness.proofenvelope import add
    clean = add(clean, target=cfg.path or ".", proof_path=out / "summary.json")
    (out / "summary.json").write_text(json.dumps(clean, indent=2), encoding="utf-8")
    print(json.dumps(clean, indent=2) if args.json else text)
    return 0 if result["verdict"] in ("PASS", "REVIEW") else 1


def _open(args: argparse.Namespace, path: Path | None) -> None:
    if path is not None and getattr(args, "open", False):
        import webbrowser
        webbrowser.open(path.resolve().as_uri())
    elif path is not None and not getattr(args, "json", False):
        print(f"Report: {path}")


def _write_whole_html(result: dict, skipped, out: Path, cfg) -> Path | None:
    from fixwitness.core import REPRO
    from fixwitness.htmlreport import render
    checks = []
    for r in result["checks"]:
        proof = r.get("_proof")
        info = REPRO.get(proof["proof_id"], {}) if proof else {}
        checks.append({"target": r["target"], "kind": r["kind"], "verdict": r["verdict"], "proof": proof,
                       "reason": r.get("reason"), "explained": info.get("explained") or {},
                       "repro_dir": Path(r["proof"]).parent / "repro" if r.get("proof") else None})
    base = next((r["_proof"]["inputs"].get("base_commit") for r in result["checks"] if r.get("_proof")), None)
    context = (f"Original: {cfg.base}" + (f" (commit {base[:12]})" if base else "") + ". Fix: your working tree.")
    try:
        path = out / "report.html"
        path.write_text(render(checks, skipped, "fixwitness report", context), encoding="utf-8")
        return path
    except Exception as exc:
        print(f"fixwitness: report.html could not be built: {exc}", file=sys.stderr)
        return None


def cmd_check(args: argparse.Namespace) -> int:
    cfg = _config(args)
    multi = _whole_change(cfg, args)
    if multi is not None:
        return multi
    if args.dry_run:
        summary = dry_run(cfg)
        print(json.dumps(summary, indent=2) if args.json else plan_text(summary))
        return 0
    from fixwitness.plan import PlanError
    try:
        proof = run_check(cfg)
    except PlanError as exc:
        if not cfg.lenient_dbt:
            raise
        from fixwitness import lenient
        handled = lenient.direct(cfg, exc, args)
        if handled is None:
            raise
        return handled
    proof_path = write_outputs(proof, Path(args.out_dir))
    print(json.dumps(proof, indent=2, ensure_ascii=False) if args.json else markdown(proof, str(proof_path)))
    if not args.json:
        from fixwitness.proofcard import card_lines
        print("\n".join(["", f"fixwitness {proof['verdict']}:", *("  " + c for c in card_lines(proof, proof_path))]))
    _open(args, proof_path.parent / "report.html")
    if proof["verdict"] == "REVIEW":
        return 0
    if proof["verdict"] != "PASS":
        return 1
    if proof["confidence"]["score"] < args.min_confidence:
        print(f"Confidence {proof['confidence']['score']} is below --min-confidence {args.min_confidence}.")
        return 1
    return 0


def _toml_value(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, list):
        return "[" + ", ".join(_toml_value(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{k} = {_toml_value(x)}" for k, x in v.items()) + " }"
    return json.dumps(str(v))


def cmd_equiv(args: argparse.Namespace) -> int:
    from fixwitness.equiv.engine import (EquivError, dump_record, replay_record, summary_text,
                                         verify_change)
    if args.replay:
        rec = json.loads(Path(args.replay).read_text(encoding="utf-8"))
        try:
            res = replay_record(rec.get("record") or rec)
        except EquivError as exc:
            print(f"fixwitness equiv: {exc}", file=sys.stderr)
            return 2
        print("reproduced" if res["reproduced"] else "NOT reproduced: " + "; ".join(res["problems"]))
        return 0 if res["reproduced"] else 1
    if not args.path:
        print("fixwitness equiv: give the changed file, e.g. `fixwitness equiv query.sql --schema \"id=int,name=str\"` "
              "(compared with its last git commit), or --replay RECORD to re-run a saved result", file=sys.stderr)
        return 2
    try:
        res = verify_change(args.path, args.base, args.before, args.schema, args.sample, args.n, args.ordered,
                            args.adapter, planner=bool(getattr(args, "planner", False)))
    except EquivError as exc:
        print(f"fixwitness: {exc}", file=sys.stderr)
        return 2
    dump_record(res, args.out_dir)
    print(json.dumps({k: v for k, v in res.items() if k != "record"}, indent=2, default=repr)
          if args.json else summary_text(res))
    return {"PASS": 0, "FAIL": 1}.get(res["verdict"], 3)


def cmd_check_edit(args: argparse.Namespace) -> int:
    from fixwitness import checkedit
    res = checkedit.check_edit(args.path, args.base, args.before, args.schema, args.dialect, args.ordered,
                               args.max_cases, args.seed, args.out_dir,
                               intent=args.intent, expect=args.expect, from_tests=args.from_tests,
                               use_tests=not args.no_tests)
    print(json.dumps(res, indent=2, default=repr) if args.json else checkedit.render(res))
    return {"SAME": 0, "DIFFERS": 1}.get(res["status"], 3)


def cmd_check_edits(args: argparse.Namespace) -> int:
    from fixwitness import checkedits
    res = checkedits.check_edits(args.paths or None, args.root, args.base, args.dialect, args.ordered, args.max_cases,
                                 args.seed, args.out_dir)
    print(json.dumps(res, indent=2, default=repr) if args.json else checkedits.render(res))
    return {"SAME": 0, "DIFFERS": 1}.get(res["status"], 3)


def cmd_spark_column(args: argparse.Namespace) -> int:
    from fixwitness import sparkcolumn
    res = sparkcolumn.check(args.old_root, args.new_root, args.module, args.function, timeout=args.timeout)
    print(json.dumps(res, indent=2, default=repr) if args.json else sparkcolumn.render(res))
    return {"SAME": 0, "DIFFERS": 1}.get(res["status"], 3)


def cmd_version_diff(args: argparse.Namespace) -> int:
    from fixwitness.equiv.engine import parse_schema
    from fixwitness.equiv.versiondiff import VersionDiffError, check_versions
    try:
        res = check_versions(args.path, parse_schema(args.schema) if args.schema else None, args.before, args.after,
                             stack=args.stack, packages=args.stack and [args.stack], n=args.n, ordered=args.ordered)
    except (VersionDiffError, OSError) as exc:
        print(f"fixwitness version-diff: {exc}", file=sys.stderr)
        return 2
    cx, why = res["counterexample"], None
    if not cx:   # no difference is a PASS only when both versions ran and gave something to compare
        total, both = res.get("inputs_run", 0), res.get("both_error_inputs", 0)
        error = res.get("last_error") or res.get("error") or "error"
        if res.get("all_error"):
            why = f"the code fails on every generated input on both versions ({error}), so nothing was compared"
        elif res.get("loud_inputs"):
            why = f"{res['loud_inputs']} of {total} generated inputs crash on one version only ({error}): the versions do not behave the same"
        elif res.get("returns_none"):
            why = "the function returns None on every input, so there was no output to compare"
        elif both * 2 > total:
            why = f"{both} of {total} generated inputs crash on both versions ({error}), so too few were compared"
    verdict = "FAIL" if cx else ("UNVERIFIED" if why else "PASS")
    if args.json:
        print(json.dumps({"verdict": verdict, "reason": why, "versions": res["versions"], "counterexample": cx},
                         indent=2, default=repr))
    else:
        v = res["versions"]
        pair = " -> ".join(f"{v[s].get(args.stack)} (python {v[s]['python']})" for s in ("before", "after"))
        print(f"{args.stack} {pair}")
        print("FAIL: same code, different output" if cx else
              f"UNVERIFIED: {why}" if why else "PASS: same code, same output on every generated input")
        if cx:
            print(f"  smallest input: columns {cx['columns']}, rows {cx['rows']}")
            print(f"  before: {cx['before']}\n  after:  {cx['after']}")
    return {"FAIL": 1, "UNVERIFIED": 3, "PASS": 0}[verdict]


def cmd_upgrade(args: argparse.Namespace) -> int:
    from fixwitness import upgradecheck
    kind = args.stack
    before, after = args.from_version, args.to_version
    if kind == "postgres":
        before, after = args.from_bin, args.to_bin
    if kind == "mysql":
        return _upgrade_mysql(args, before or "5.7", after or "8.4")
    if kind == "sqlserver":
        return _upgrade_sqlserver(args, before, after)
    if kind == "postgres" and args.from_version and args.to_version and not args.from_bin:
        return _upgrade_images(args, args.from_version, args.to_version)
    if not (before and after):
        what = "--from and --to (image versions), or --from-bin and --to-bin (two installs)" if kind == "postgres" else "--from and --to (versions)"
        print(f"fixwitness upgrade {kind}: give {what}", file=sys.stderr)
        return 2
    if getattr(args, "auto", False):
        if kind not in ("pandas", "polars", "numpy") or not args.package:
            print("fixwitness upgrade --auto: pandas, polars or numpy, and give --package PKG==VERSION (the installed code "
                  "to check)", file=sys.stderr)
            return 2
        from fixwitness import autoinput
        res = autoinput.run_auto(kind, args.path, before, after, args.package, python=args.python,
                                 with_both=args.with_both or "")
        print(json.dumps(res, indent=2, default=repr) if args.json else upgradecheck.render(res))
        return upgradecheck.EXIT[res["verdict"]]
    res = upgradecheck.run_upgrade(kind, args.path, before=before, after=after, schema=args.schema, n=args.n,
                                   ordered=args.ordered, dialect=args.dialect, seed=args.seed,
                                   max_cases=args.max_cases, extra_before=args.with_before or args.with_both or "",
                                   extra_after=args.with_after or args.with_both or "", python=args.python,
                                   strict_warnings=args.strict_warnings)
    print(json.dumps(res, indent=2, default=repr) if args.json else upgradecheck.render(res))
    return upgradecheck.EXIT[res["verdict"]]


def _upgrade_mysql(args: argparse.Namespace, before: str, after: str) -> int:
    from fixwitness import mysqlupgrade
    if not args.schema:
        print("fixwitness upgrade mysql: give --schema FILE with the CREATE TABLE statements", file=sys.stderr)
        return 2
    res = mysqlupgrade.check(Path(args.path).read_text(encoding="utf-8"), Path(args.schema).read_text(encoding="utf-8"),
                             before, after, seed=args.seed)
    print(json.dumps(res, indent=2, default=repr) if args.json else mysqlupgrade.render(res, before, after))
    return mysqlupgrade.EXIT[res["verdict"]]


def _upgrade_sqlserver(args: argparse.Namespace, before: str | None, after: str | None) -> int:
    from fixwitness import mysqlupgrade, sqlserverupgrade
    if not (args.schema and before and after and before.isdigit() and after.isdigit()):
        print("fixwitness upgrade sqlserver: give --schema FILE with the CREATE TABLE statements, and --from and --to "
              "as compatibility levels, e.g. 110 and 160", file=sys.stderr)
        return 2
    res = sqlserverupgrade.check(Path(args.path).read_text(encoding="utf-8-sig"),
                                 Path(args.schema).read_text(encoding="utf-8-sig"), int(before), int(after),
                                 seed=args.seed)
    print(json.dumps(res, indent=2, default=repr) if args.json
          else sqlserverupgrade.render(res, int(before), int(after)))
    return mysqlupgrade.EXIT[res["verdict"]]


def _upgrade_images(args: argparse.Namespace, before: str, after: str) -> int:
    from fixwitness import mysqlupgrade, pgupgrade
    if not args.schema:
        print("fixwitness upgrade postgres: give --schema FILE with the CREATE TABLE statements", file=sys.stderr)
        return 2
    res = pgupgrade.check(Path(args.path).read_text(encoding="utf-8"), Path(args.schema).read_text(encoding="utf-8"),
                          before, after, seed=args.seed)
    print(json.dumps(res, indent=2, default=repr) if args.json else pgupgrade.render(res, before, after))
    return mysqlupgrade.EXIT[res["verdict"]]


def cmd_accept(args: argparse.Namespace) -> int:
    from fixwitness.config import append_accept
    path = Path(args.config or "fixwitness.toml")
    entry = append_accept(path, args.target, args.category, args.column, args.note)
    print(f"Recorded in {path}: {entry}. Inputs of this kind are now reported as reviewed, not failed.")
    return 0


def cmd_setup(args: argparse.Namespace) -> int:
    from fixwitness.plan import repo_root
    from fixwitness.setup import setup
    try:
        root = repo_root(Path.cwd())
    except Exception:
        root = Path.cwd()
    for line in setup(args.target, root, args.instructions):
        print(line)
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    from fixwitness.doctor import checks, render
    from fixwitness.plan import repo_root
    try:
        root = repo_root(Path.cwd())
    except Exception:
        root = Path.cwd()
    warehouse = args.warehouse or os.environ.get("FIXWITNESS_WAREHOUSE")
    text, ready = render(checks(root, args.base, warehouse, connect=bool(warehouse) and not args.no_connect))
    print(text, end="")
    return 0 if ready else 1


def cmd_ui(args: argparse.Namespace) -> int:
    from fixwitness.ui import serve
    return serve(port=args.port, open_browser=not args.no_browser)


def cmd_init(args: argparse.Namespace) -> int:
    target = Path(args.write)
    if target.exists() and not args.force:
        print(f"fixwitness: {target} already exists (use --force to overwrite)", file=sys.stderr)
        return 2
    cfg = load_config(None, _overrides(args))
    summary = dry_run(cfg)
    here = Path.cwd()

    def rel(p: str | None) -> str | None:
        if not p:
            return None
        q = Path(p).resolve()
        try:
            return q.relative_to(here.resolve()).as_posix()
        except ValueError:
            return str(q)

    fix = {}
    if cfg.mode() == "files":
        fix["before"], fix["after"] = rel(str(cfg.resolve(cfg.before))), rel(str(cfg.resolve(cfg.after)))
    else:
        if cfg.path:
            fix["path"] = rel(str(cfg.resolve(cfg.path)))
        fix["base"] = cfg.base
        if cfg.command:
            fix["command"] = cfg.command
    if cfg.tables:
        fix["sample"] = None
    else:
        fix["sample"] = rel(summary["sample"])
    if cfg.incident:
        fix["incident"] = rel(str(cfg.resolve(cfg.incident)))
    if cfg.incident_expected:
        fix["incident_expected"] = rel(str(cfg.resolve(cfg.incident_expected)))
    if not cfg.command and not cfg.tables and summary["output"] and "fixwitness.sqlrun" not in summary["run"] \
            and "fixwitness.pyrun" not in summary["run"]:
        fix["run"] = summary["run"]
    cases = {"attacks": cfg.attacks, "columns": cfg.columns or [], "review": cfg.review,
             "max_cases": cfg.max_cases, "seed": cfg.seed}
    compare = {"output": summary["output"], "ignore_columns": cfg.ignore_columns,
               "ignore_patterns": cfg.ignore_patterns, "tolerance": cfg.tolerance, "unordered": cfg.unordered,
               "timeout_seconds": cfg.timeout}
    sections = [("fix", fix), ("cases", cases), ("compare", compare)]
    if "fixwitness.sqlrun" in summary["run"] or "fixwitness.pyrun" in summary["run"]:
        sql = {"engine": cfg.engine, "sql_ordered": cfg.sql_ordered}
        if cfg.dialect:
            sql["dialect"] = cfg.dialect
        if cfg.function:
            sql["function"] = cfg.function
            sql["library"] = cfg.library
            sql.pop("engine")
        if cfg.sql_outputs:
            sql["sql_outputs"] = cfg.sql_outputs
        if cfg.tables:
            sql["tables"] = {k: rel(v) for k, v in cfg.tables.items()}
        if cfg.incident_tables:
            sql["incident_tables"] = {k: rel(v) for k, v in cfg.incident_tables.items()}
        sections.append(("sql", sql))
    out = ["# Written by `fixwitness init`. Run `fixwitness check` in this folder.", ""]
    for name, section in sections:
        out.append(f"[{name}]")
        out += [f"{k} = {_toml_value(v)}" for k, v in section.items() if v is not None]
        out.append("")
    target.write_text("\n".join(out), encoding="utf-8")
    print(plan_text(summary))
    print(f"Wrote {target}. Run `fixwitness check` to compare.")
    return 0


def cmd_replay(args: argparse.Namespace) -> int:
    proof = json.loads(Path(args.proof).read_text(encoding="utf-8"))
    from fixwitness.proofenvelope import dispatch_replay
    result = dispatch_replay(proof, allow_any_command=True if args.allow_any_command else None)
    if result["reproduced"]:
        print(f"REPRODUCED: proof {result['original_proof_id'][:16]} gives the same evidence "
              f"(verdict {result['verdict']}).")
        return 0
    print("NOT REPRODUCED:")
    for p in result["problems"]:
        print(f"- {p}")
    return 1


def _git(cwd: Path, *a: str) -> None:
    subprocess.run(["git", "-c", "user.name=fixwitness", "-c", "user.email=fixwitness@example.invalid", *a],
                   cwd=cwd, check=True, capture_output=True)


def cmd_demo(args: argparse.Namespace) -> int:
    from fixwitness import firstrun
    if not args.all:
        if firstrun.available():
            return firstrun.run()
        print('The one-minute SQL demo needs DuckDB and sqlglot (install "fixwitness-data[duckdb,dialects]").\n'
              "Running the built-in script examples instead.\n")
    with tempfile.TemporaryDirectory(prefix="fixwitness-demo-") as tmp:
        work = Path(tmp) / "examples"
        shutil.copytree(EXAMPLES, work)
        runs = [
            ("python_eval", "clean_amounts_fix_naive.py", "Python ETL: eval() replaced with float()  (the obvious AI fix)"),
            ("python_eval", "clean_amounts_fix_safe.py", "Python ETL: eval() replaced with a literal parser"),
            ("shell_eval", "normalize_regions_fix_naive.sh", "Shell: 'eval echo $region' removed  (the obvious AI fix)"),
            ("shell_eval", "normalize_regions_fix_safe.sh", "Shell: eval removed, whitespace handling kept"),
            ("pipeline_repair", "load_payments_repair_naive.py",
             "Self-healing repair: strip every non-digit so '1,250.00' parses  (the obvious agent repair)"),
            ("pipeline_repair", "load_payments_repair_safe.py",
             "Self-healing repair: accept thousands separators, change nothing else"),
        ]
        for folder, after, title in runs:
            cfg = load_config(work / folder / "fixwitness.toml", {"after": str(work / folder / after)})
            print("=" * 78 + f"\n{title}\n" + "=" * 78)
            print(markdown(run_check(cfg)))
        print("Note: every naive fix gives identical output on the sample file itself, and the naive")
        print("repair makes the failing pipeline green. Only the generated inputs show what they break.\n")

        if shutil.which("git"):
            repo = Path(tmp) / "repo"
            (repo / "etl").mkdir(parents=True)
            shutil.copy(work / "python_eval" / "clean_amounts.py", repo / "etl" / "clean_amounts.py")
            shutil.copy(work / "python_eval" / "sample.csv", repo / "etl" / "sample.csv")
            _git(repo, "init", "-q")
            _git(repo, "add", ".")
            _git(repo, "commit", "-q", "-m", "original")
            shutil.copy(work / "python_eval" / "clean_amounts_fix_safe.py", repo / "etl" / "clean_amounts.py")
            print("=" * 78 + "\nOne-line usage in a git repo:  fixwitness check etl/clean_amounts.py\n" + "=" * 78)
            old = os.getcwd()
            os.chdir(repo)
            try:
                print(markdown(run_check(load_config(None, {"path": "etl/clean_amounts.py"}))))
            finally:
                os.chdir(old)
        return 0


def cmd_categories(args: argparse.Namespace) -> int:
    from fixwitness.formats import JSON_CATEGORY_DESCRIPTIONS
    for name, desc in CATEGORY_DESCRIPTIONS.items():
        print(f"{name:15} {DEFAULT_KIND[name]:7} {desc}")
    for name, desc in JSON_CATEGORY_DESCRIPTIONS.items():
        print(f"{name:15} {'valid':7} {desc} (JSON inputs)")
    return 0


def cmd_mcp(args: argparse.Namespace) -> int:
    from fixwitness.mcp_server import serve
    return serve()


def _selection_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("path", nargs="?", help="the file you changed (compared with git --base, default HEAD)")
    p.add_argument("--sample", help="sample input CSV with a header row (found automatically if there is one)")
    p.add_argument("--base", help="git revision holding the original (default HEAD)")
    p.add_argument("--command", help="entry command for fixes spread over several files, run in the repo root, "
                                     "e.g. 'python3 etl/run.py {input} {output}'")
    p.add_argument("--before", help="original file (no git needed)")
    p.add_argument("--after", help="fixed file (no git needed)")
    p.add_argument("--run", help="how to run one script, e.g. 'python3 {script} {input} {output}' (auto-detected)")
    p.add_argument("--incident", help="for self-healing repairs: the input that broke the original; "
                                      "the fix must process it")
    p.add_argument("--incident-expected", help="optional: the correct output for the incident input")
    p.add_argument("--attacks", action="store_true",
                   help="also run attack payloads (for a security fix: shows the hole is closed)")
    p.add_argument("--no-attacks", action="store_true", help="skip attack payloads (the default)")
    p.add_argument("--table", action="append", metavar="NAME=FILE",
                   help="SQL/dbt: a table the query reads and its sample CSV (repeatable)")
    p.add_argument("--incident-table", action="append", metavar="NAME=FILE",
                   help="SQL/dbt: a table's contents when the original broke (repeatable)")
    p.add_argument("--engine", choices=["auto", "duckdb", "sqlite"],
                   help="SQL/dbt: query engine (default: DuckDB if installed, else SQLite)")
    p.add_argument("--sql-ordered", "--ordered", dest="sql_ordered", action="store_true",
                   help="SQL/dbt and DataFrames: compare result rows in order (default: as a set of rows)")
    p.add_argument("--warehouse", metavar="URL",
                   help="SQL/dbt: run both versions in your warehouse (postgres://USER@HOST/DB, "
                        "snowflake://USER@ACCOUNT/DB?warehouse=WH, bigquery://PROJECT); password from the driver's "
                        "own setting, never the URL")
    p.add_argument("--manifest", metavar="FILE", help="dbt: the fix's target/manifest.json (from dbt compile)")
    p.add_argument("--base-manifest", metavar="FILE", help="dbt: the original's manifest.json")
    p.add_argument("--dbt-upgrade", nargs=2, metavar=("OLD", "NEW"),
                   help="dbt: build the same project with two sets of package versions (comma-separated pins, e.g. "
                        "'dbt-core==1.8.9,dbt-duckdb==1.8.4' 'dbt-core==1.11.17,dbt-duckdb==1.11.1'), each installed "
                        "into its own virtual environment, and compare the models (the path is the dbt project)")
    p.add_argument("--function", metavar="NAME",
                   help="Python DataFrame code: the function to call with the tables (pandas, polars or PySpark)")
    p.add_argument("--library", choices=["auto", "pandas", "polars", "pyspark"],
                   help="DataFrame library (default: from the script's imports)")
    p.add_argument("--after-dialect", help="SQL: the warehouse the changed SQL is written for, when it differs from "
                   "--dialect (a migration, e.g. --dialect snowflake --after-dialect databricks)")
    p.add_argument("--dialect", help="SQL/dbt: the warehouse the SQL is written for (snowflake, bigquery, "
                                     "postgres, tsql, ...); translated with sqlglot to the engine")
    p.add_argument("--sql-outputs", metavar="MODEL,...",
                   help="SQL/dbt folder of models: the models to compare (default: the final ones; dbt project: every changed model and everything downstream; 'all' for every model)")
    p.add_argument("--run-after", help="run command for the fix when it differs (e.g. a rewrite in another language)")
    p.add_argument("--columns", help="comma-separated columns to probe (default: all)")
    p.add_argument("--review", help="comma-separated categories where differences are expected")
    p.add_argument("--output", choices=["csv", "json", "text"],
                   help="how to compare outputs (default: json for JSON inputs, else csv)")
    p.add_argument("--ignore-columns", help="comma-separated output columns to leave out of the comparison")
    p.add_argument("--expect-change", metavar="COLUMNS",
                   help="for a bug fix: the output columns it should change (model.column or column, comma-separated); "
                        "the check passes when nothing else changes")
    p.add_argument("--ignore-pattern", action="append", help="regex masked out of every compared value (repeatable)")
    p.add_argument("--tolerance", type=float, help="relative tolerance for numeric values, e.g. 1e-9")
    p.add_argument("--unordered", action="store_true", help="ignore row order")
    p.add_argument("--no-auto-ignore", action="store_true", help="don't ignore columns that are not deterministic")
    p.add_argument("--no-shrink", action="store_true",
                   help="don't shrink each difference to the smallest input that shows it")
    p.add_argument("--no-exercise-check", action="store_true",
                   help="don't turn a PASS into INCONCLUSIVE when no input reaches what the change touched")
    p.add_argument("--strict-robustness", action="store_true",
                   help="fail a data change that crashes on a malformed-text input the original ran "
                        "(by default that is reported as a robustness finding)")
    p.add_argument("--review-unseen", action="store_true",
                   help="a difference only on inputs the data does not contain (no NULL there, no repeated key, no "
                        "case variant ...) is REVIEW (exit code 0), not FAIL; on by default except for dbt projects")
    p.add_argument("--no-review-unseen", action="store_true", help="every difference is a FAIL")
    p.add_argument("--lenient-dbt", action="store_true",
                   help="dbt projects that do not run here as they are: placeholder values for env_var() with no "
                        "default, warehouse seed column types translated to DuckDB (in fixwitness's copy), a change "
                        "that compiles to identical SQL is a PASS with that caveat, and sources with no sample are "
                        "compared on generated inputs (off by default)")
    p.add_argument("--profile", choices=["migration", "none"],
                   help="a preset: migration = a rewrite between libraries or dialects (numbers compared by value; "
                        "text-format edge cases reported as review findings, not failures); applied by itself when "
                        "the two sides import different DataFrame libraries; none = never")
    p.add_argument("--same-numbers", action="store_true",
                   help="compare numbers by value: \"1\" and \"1.0\", \"1e+30\" and \"1e30\" are the same "
                        "(for library migrations; by default an integer turning into a decimal is a change)")
    p.add_argument("--max-cases", type=int)
    p.add_argument("--seed", type=int)
    p.add_argument("--time-budget", type=float, metavar="SECONDS",
                   help="most seconds a check may take (default 600; 0 = no limit): when the cases would take "
                        "longer, fewer run and the report says how many")
    p.add_argument("--timeout", type=float, help="seconds per run (default 10)")
    p.add_argument("--workers", type=int, help="parallel cases (default: up to 8)")
    p.add_argument("--pass-env", action="append", help="environment variable to pass through (repeatable)")
    p.add_argument("--max-memory-mb", type=int, help="memory limit per run in MB (Linux/macOS; default off)")
    p.add_argument("--allow-any-command", action="store_true", help="allow programs outside the allow-list")
    p.add_argument("--no-network", action="store_true", help="run scripts without network access (Linux)")


def cmd_sql_equiv(args: argparse.Namespace) -> int:
    import json as _json
    from fixwitness import sqlequiv
    if args.replay:
        ok, msg = sqlequiv.replay_proof(_json.loads(Path(args.replay).read_text(encoding="utf-8")))
        print(("fixwitness sql-equiv: " + msg) if ok else ("fixwitness sql-equiv: DOES NOT REPRODUCE - " + msg))
        return 0 if ok else 1
    if not (args.old and args.new and args.schema):
        print("fixwitness sql-equiv: give OLD.sql NEW.sql --schema SCHEMA (or --replay proof.json)", file=sys.stderr)
        return 2
    sd = args.dialect
    schema_text = Path(args.schema).read_text(encoding="utf-8")
    schema = sqlequiv.parse_schema(schema_text, args.schema_dialect or sd)
    from fixwitness.constraints import parse_constraints
    constraints = parse_constraints(schema_text, args.schema_dialect or sd, extended=bool(args.planner))
    record = sqlequiv.check_equivalence(Path(args.old).read_text(encoding="utf-8"), Path(args.new).read_text(encoding="utf-8"),
                                        schema, args.old_dialect or sd, args.new_dialect or sd, args.max_cases or 200,
                                        args.seed if args.seed is not None else 1337, args.ordered,
                                        sqlequiv.load_sample_rows(args.rows, schema) if args.rows else None,
                                        not args.no_prove, constraints or None,
                                        planner=args.planner,
                                        require_coverage=args.require_coverage, time_limit=args.time_limit, literal_gate=True)
    if args.proof:
        from fixwitness.proofenvelope import add
        Path(args.proof).write_text(_json.dumps(add(record, proof_path=args.proof), indent=2), encoding="utf-8")
    print(_json.dumps(record, indent=2) if args.json else sqlequiv.render(record))
    if args.unit_test and record["verdict"] == "different":
        from fixwitness import dbtunit
        ut = dbtunit.unit_test(args.model or Path(args.new).stem, record["counterexample"], why=record.get("detail", ""))
        if ut["status"] == "written":
            Path(args.unit_test).write_text(ut["yaml"], encoding="utf-8")
            print(f"dbt unit test: {args.unit_test}", file=sys.stderr if args.json else sys.stdout)
        else:
            print(f"no dbt unit test: {ut['reason']}", file=sys.stderr if args.json else sys.stdout)
    return {"equivalent": 0, "different": 1, "illegal_input": 3}.get(record["verdict"], 2)   # 3: differs only on input that breaks a declared constraint


def cmd_verify(args: argparse.Namespace) -> int:
    from fixwitness.standalone import verify_command
    return verify_command(args)


def cmd_airflow(args: argparse.Namespace) -> int:
    from fixwitness import airflowrun
    return airflowrun.command(args)


def cmd_try(args: argparse.Namespace) -> int:
    from fixwitness import tryit
    return tryit.run(args.path, args.budget, args.commits)


def cmd_schema_diff(args: argparse.Namespace) -> int:
    import json as _json
    from fixwitness import schemadiff
    found = schemadiff.diff_manifests(args.old, args.new)
    if args.json:
        print(_json.dumps([f.__dict__ for f in found], indent=2))
    else:
        print(schemadiff.render(found))
    return 1 if schemadiff.verdict(found) == "different" else 0


def cmd_pipeline_diff(args: argparse.Namespace) -> int:
    import json as _json
    from fixwitness import pipeline
    rep = pipeline.analyze(args.old, args.new)
    print(_json.dumps(rep.to_dict(), indent=2) if args.json else pipeline.render(rep))
    return 1 if rep.verdict == "different" else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="fixwitness",
                                     description="See what a change to SQL, dbt or DataFrame code does to the data: the original and the changed version run on hundreds of edge-case inputs built from your sample, and every difference comes with the smallest input that shows it.")
    parser.add_argument("--version", action="version", version=f"fixwitness {__version__}")
    sub = parser.add_subparsers(dest="command_name")
    parser.set_defaults(func=_no_command)

    tr = sub.add_parser("try", help="first answer on your project, no settings: finds a change it can check")
    tr.add_argument("path", nargs="?", default=".", help="a folder in the git repository (default: here)")
    tr.add_argument("--budget", type=float, default=300.0, help="most seconds to spend, setup included (default 300)")
    tr.add_argument("--commits", type=int, default=300, help="how far back to look (default 300 commits)")
    tr.set_defaults(func=cmd_try)

    check = sub.add_parser("check", help="compare the original with the fix")
    _selection_args(check)
    check.add_argument("--config", help="TOML config (default: ./fixwitness.toml when no file is given)")
    check.add_argument("--out-dir", default=".fixwitness", help="where to write proof.json, report.md and report.html")
    check.add_argument("--open", action="store_true", help="open report.html in your browser when the check ends")
    check.add_argument("--min-confidence", type=int, default=0, help="fail if confidence is below this")
    check.add_argument("--json", action="store_true", help="print JSON instead of the summary")
    check.add_argument("--dry-run", action="store_true", help="show what would be compared, without comparing")
    check.set_defaults(func=cmd_check)

    eq = sub.add_parser("equiv", help="equivalence check: old vs new code on generated inputs, proof or counterexample")
    eq.add_argument("path", nargs="?", help="the changed file")
    eq.add_argument("--base", default="HEAD", help="git revision holding the old version (default HEAD)")
    eq.add_argument("--before", help="old version as a file, instead of git")
    eq.add_argument("--schema", help="input columns, e.g. 'id=int,name=str' (kinds: int float str bool date timestamp decimal)")
    eq.add_argument("--sample", help="sample CSV to seed the generated inputs")
    eq.add_argument("--n", type=int, default=3, help="generated input tables (default 3)")
    eq.add_argument("--ordered", action="store_true", help="row order matters")
    eq.add_argument("--adapter", help="force one adapter by name")
    eq.add_argument("--out-dir", default=".fixwitness", help="where to write equiv-record.json")
    eq.add_argument("--json", action="store_true")
    eq.add_argument("--replay", metavar="RECORD", help="re-run a saved equiv-record.json")
    eq.set_defaults(func=cmd_equiv)
    ce = sub.add_parser("check-edit", help="after an edit (yours or an AI agent's): same behaviour as the committed version? SAME, DIFFERS or UNVERIFIED")
    ce.add_argument("path", help="the edited .sql or .py file (old version = git HEAD); SQL inside a .py file (Airflow) is checked too")
    ce.add_argument("--base", default="HEAD", help="git revision holding the old version (default HEAD)")
    ce.add_argument("--before", help="old version as a file, instead of git")
    ce.add_argument("--schema", help="CREATE TABLE file or JSON (SQL), or 'id=int,name=str' (pandas). Default: found next to the file")
    ce.add_argument("--dialect", help="dialect of the SQL. postgres runs on a throwaway local Postgres, databricks/spark on a local "
                                      "Spark; others (snowflake, bigquery ...) are translated to DuckDB behind the same gates as verify")
    ce.add_argument("--ordered", action="store_true", help="row order is part of the result")
    ce.add_argument("--max-cases", type=int, default=200)
    ce.add_argument("--seed", type=int, default=1337)
    ce.add_argument("--out-dir", default=".fixwitness", help="where to write the replayable record")
    ce.add_argument("--intent", choices=["preserve", "change"], default=None, help="edit intent for loop guidance")
    ce.add_argument("--expect", default=None, help="expected change description when --intent change")
    ce.add_argument("--from-tests", nargs="?", const="", default=None, metavar="TESTS",
                    help="Python only: also run your tests (with pytest) and compare old and new on every argument they pass "
                         "to the function. It can show a difference, never that there is none. TESTS: a test file or folder; default: "
                         "the files that name the function")
    ce.add_argument("--no-tests", action="store_true",
                    help="Python only: do not fall back to your tests (as they were at --base) when inputs cannot be generated")
    ce.add_argument("--json", action="store_true")
    ce.set_defaults(func=cmd_check_edit)
    cs = sub.add_parser("check-edits", help="after a multi-file edit: which edited models, and which models that read them, now give different output?")
    cs.add_argument("paths", nargs="*", help="the edited files (default: every .sql/.py changed against --base)")
    cs.add_argument("--root", default=".", help="a folder inside the git project (default .)")
    cs.add_argument("--base", default="HEAD", help="git revision holding the old versions (default HEAD)")
    cs.add_argument("--dialect", help="sqlglot dialect of the SQL")
    cs.add_argument("--ordered", action="store_true", help="row order is part of the result")
    cs.add_argument("--max-cases", type=int, default=200)
    cs.add_argument("--seed", type=int, default=1337)
    cs.add_argument("--out-dir", default=".fixwitness", help="where to write replayable records")
    cs.add_argument("--json", action="store_true")
    cs.set_defaults(func=cmd_check_edits)
    sc = sub.add_parser("spark-column", help="a PySpark function that returns a Column: old vs new on generated typed inputs",
                        description="For functions that take column names and scalars and return a pyspark Column (check rules, derived "
                                    "columns). Each version runs from its own checkout. Exit 0 = SAME, 1 = DIFFERS, 3 = UNVERIFIED.")
    sc.add_argument("--old-root", required=True, help="checkout of the old version")
    sc.add_argument("--new-root", required=True, help="checkout of the new version")
    sc.add_argument("module", help="the .py file, relative to each root")
    sc.add_argument("function")
    sc.add_argument("--timeout", type=int, default=240)
    sc.add_argument("--json", action="store_true")
    sc.set_defaults(func=cmd_spark_column)
    vd = sub.add_parser("version-diff", help="same code under an old and a new library version: any output difference is a finding")
    vd.add_argument("path", help="FILE.py:function taking one DataFrame")
    vd.add_argument("--before", required=True, help='old environment, e.g. "python=3.11 pandas==1.5.3 numpy<2" ("current" = this interpreter)')
    vd.add_argument("--after", default="current", help="new environment (default: this interpreter)")
    vd.add_argument("--stack", choices=("pandas", "polars", "pyspark"), default="pandas")
    vd.add_argument("--schema", help="input columns, e.g. 'cust=str,amount=float' (or SCHEMA = {...} in the file)")
    vd.add_argument("--n", type=int, default=3)
    vd.add_argument("--ordered", action="store_true")
    vd.add_argument("--json", action="store_true")
    vd.set_defaults(func=cmd_version_diff)
    up = sub.add_parser("upgrade", help="the same code before and after a library or engine upgrade (pandas, polars, numpy, duckdb, postgres, mysql, sqlserver)",
                        description="Run unedited code under an old and a new version of the library or engine, on generated inputs. "
                                    "Exit 0 = no difference, 1 = the upgrade changes the output, 2 = could not check or cannot vouch; mysql, postgres and sqlserver never exit 0.")
    up.add_argument("stack", choices=("pandas", "polars", "pyspark", "numpy", "duckdb", "postgres", "mysql", "sqlserver"))
    up.add_argument("path", help="pandas/polars/pyspark: FILE.py:function taking one DataFrame, or taking no parameters (it builds its own data; called once per version); duckdb: QUERY.sql, or FILE.py:function with no parameters that calls duckdb; postgres, mysql and sqlserver: QUERY.sql")
    up.add_argument("--from", dest="from_version", metavar="VERSION", help="version you run today, e.g. 1.5.3")
    up.add_argument("--to", dest="to_version", metavar="VERSION", help="version you are moving to, e.g. 2.2.3")
    up.add_argument("--from-bin", help="postgres: bin folder of the install you run today (holds initdb, pg_ctl)")
    up.add_argument("--to-bin", help="postgres: bin folder of the install you are moving to")
    up.add_argument("--schema", help="pandas/polars: 'cust=str,amount=float' (or SCHEMA = {...} in the file); SQL: CREATE TABLE file or JSON")
    up.add_argument("--dialect", help="SQL: dialect the query is written in (default: postgres for postgres, else DuckDB SQL)")
    up.add_argument("--with", dest="with_both", metavar="REQ", help="extra pip requirements for both sides, e.g. 'numpy<2'")
    up.add_argument("--with-before", metavar="REQ", help="extra pip requirements for the old side only")
    up.add_argument("--with-after", metavar="REQ", help="extra pip requirements for the new side only")
    up.add_argument("--python", help="Python version for both environments (needs uv), e.g. 3.11")
    up.add_argument("--n", type=int, default=3, help="pandas/polars: generated input tables (default 3)")
    up.add_argument("--max-cases", type=int, default=100, help="SQL: generated inputs (default 100)")
    up.add_argument("--seed", type=int, default=1337)
    up.add_argument("--ordered", action="store_true", help="row order matters")
    up.add_argument("--json", action="store_true")
    up.add_argument("--strict-warnings", action="store_true", help="treat new deprecation warnings on pass as warn (exit 3)")
    up.add_argument("--auto", action="store_true",
                    help="pandas, polars, numpy: PATH is MODULE:FUNCTION of an installed package (--package); inputs are generated from "
                         "the function's own code, and a generic rewrite is tried to explain any difference")
    up.add_argument("--package", metavar="PKG==VERSION", help="with --auto: the package that holds the function")
    up.set_defaults(func=cmd_upgrade)
    eq = sub.add_parser("sql-equiv", help="SQL old vs new on generated inputs from a schema (no data, no warehouse)")
    eq.add_argument("old", nargs="?", help="the old query (.sql)")
    eq.add_argument("new", nargs="?", help="the new query (.sql)")
    eq.add_argument("--schema", help="CREATE TABLE statements (.sql) or JSON {table: {column: type}}")
    eq.add_argument("--dialect", help="sqlglot dialect of both queries (snowflake, bigquery, postgres, spark ...)")
    eq.add_argument("--old-dialect", help="dialect of the old query")
    eq.add_argument("--new-dialect", help="dialect of the new query (a migration: old snowflake, new bigquery)")
    eq.add_argument("--schema-dialect", help="dialect of the schema file (default: --dialect)")
    eq.add_argument("--max-cases", type=int, help="generated inputs (default 200)")
    eq.add_argument("--seed", type=int)
    eq.add_argument("--rows", help="your own sample rows, tried first: JSON {table: [{column: value}]} or a directory of <table>.csv")
    eq.add_argument("--ordered", action="store_true", help="row order is part of the result")
    eq.add_argument("--no-prove", action="store_true", help="skip the proof stage and always sample")
    eq.add_argument("--planner", action="store_true", help="use the input planner (off by default; experimental)")
    eq.add_argument("--time-limit", type=float, help="seconds the check may take before it stops with verdict unverified "
                    "(default: FIXWITNESS_MODEL_TIME_LIMIT, else no limit)")
    eq.add_argument("--require-coverage", action="store_true",
                    help="never answer EQUIVALENT unless every changed part was exercised and runs the same on this engine; otherwise UNVERIFIED (exit 2)")
    eq.add_argument("--proof", help="write the replayable record to this file")
    eq.add_argument("--replay", help="re-run a record written by --proof")
    eq.add_argument("--unit-test", metavar="FILE", help="when they differ, write a dbt unit test to FILE: the counterexample "
                    "rows as given (each table as ref('<table>')), the old query's output as expected")
    eq.add_argument("--model", help="model name for --unit-test (default: the file name of NEW without .sql)")
    eq.add_argument("--json", action="store_true")
    eq.set_defaults(func=cmd_sql_equiv)

    from fixwitness.standalone import VERIFY_HELP_DESCRIPTION, VERIFY_HELP_EPILOG
    vf = sub.add_parser("verify", help="standalone check, no dbt project: OLD.sql NEW.sql or OLD.py NEW.py (schema inferred; "
                                      "UNVERIFIED when it cannot be)",
                        description=VERIFY_HELP_DESCRIPTION, epilog=VERIFY_HELP_EPILOG,
                        formatter_class=argparse.RawDescriptionHelpFormatter)
    vf.add_argument("old", help="the old query or function file")
    vf.add_argument("new", help="the new query or function file")
    vf.add_argument("--schema", help="SQL: a CREATE TABLE file (overrides inference). Python: 'id=int,name=str'")
    vf.add_argument("--dialect", help="sqlglot dialect of both SQL files")
    vf.add_argument("--engine", choices=("sqlserver", "mysql", "oracle", "db2"), help="SQL: run both scripts as written on this database, in a throwaway Docker container that fixwitness starts and removes (needs --schema and the database's Python driver)")
    vf.add_argument("--engine-url", metavar="URL", help="with --engine: use a server that is already running (scheme://user@host:port, password in FIXWITNESS_ENGINE_PASSWORD). The scripts run under a new login limited to a test database, so the URL's login must be able to create one; not for db2. With --dialect tsql and --schema, a sqlserver:// URL runs the check on that server without --engine. Use a test server")
    vf.add_argument("--postgres-local", action="store_true", help="SQL: run both queries as written on a throwaway Postgres that fixwitness creates and deletes (needs initdb/pg_ctl and psycopg); reads only, one query per file")
    vf.add_argument("--postgres-setup", action="append", metavar="PATH", help="with --postgres-local: a .sql file or folder whose CREATE FUNCTION/TYPE/DOMAIN statements are run on the throwaway server first (repeatable)")
    vf.add_argument("--var", action="append", metavar="NAME=VALUE", help="with --postgres-local or --engine: the value of {{ NAME }} (or @NAME) in both queries, for example ds=2026-01-31 (repeatable); the verdict is for that value only")
    vf.add_argument("--freeze-clock", action="store_true", help="with --postgres-local: replace now(), current_date and the like with fixed moments, instead of refusing; the answer says so")
    vf.add_argument("--ignore-array-order", action="store_true", help="with --postgres-local: compare arrays and joined strings built without ORDER BY by their contents, instead of refusing; the answer says so")
    vf.add_argument("--search-path", metavar="SCHEMAS", help="with --postgres-local: comma-separated schemas a bare table name can mean, as your database's search_path has them")
    vf.add_argument("--spark-local", action="store_true", help="SQL: run both Databricks/Spark queries as written on a local Spark session (needs pyspark and Java; never contacts a workspace); reads only, one query per file")
    vf.add_argument("--max-cases", type=int, help="generated inputs (default 200)")
    vf.add_argument("--seed", type=int)
    vf.add_argument("--ordered", action="store_true", help="row order is part of the result")
    vf.add_argument("--no-prove", action="store_true", help="skip the proof stage and always sample")
    vf.add_argument("--proof", help="write the replayable record here (SQL: a file; Python: a directory)")
    vf.add_argument("--emit-repro", metavar="FILE", help="on a divergence, write a standalone DuckDB script (DDL, rows, both queries, EXCEPT diff)")
    vf.add_argument("--project", metavar="DIR", help="dbt project root for both files: its macros and vars feed the render step for templated .sql")
    vf.add_argument("--project-old", metavar="DIR", help="dbt project root of the OLD file (e.g. a checkout of the parent commit)")
    vf.add_argument("--project-new", metavar="DIR", help="dbt project root of the NEW file")
    vf.add_argument("--manifest", metavar="FILE", help="dbt manifest.json for both files (exposes `graph` in the render step)")
    vf.add_argument("--manifest-old", metavar="FILE", help="dbt manifest.json for the OLD file")
    vf.add_argument("--manifest-new", metavar="FILE", help="dbt manifest.json for the NEW file")
    vf.add_argument("--dbt-parse", action="store_true", help="run `dbt parse` into a temp dir to produce manifest.json when a project dir is given")
    vf.add_argument("--catalog", metavar="FILE", help="dbt catalog.json (`dbt docs generate`): the schema is read from it for the tables the model reads (default: target/catalog.json of --project, or next to --manifest)")
    vf.add_argument("--time-budget", type=float, default=240.0, metavar="SECONDS", help="SQL: stop generating and running inputs after this many seconds (default 240; 0 = no limit). A check that ran out of time says UNSURE with the number of inputs that ran, never PASS")
    vf.add_argument("--shared-lineage", action="store_true", help="dbt: inline the models both queries read down to sources and seeds, so inputs are generated for those root tables only (needs --project with --dbt-parse, or a manifest; off by default)")
    vf.add_argument("--null-order-runs", action="store_true", help="when the only reason for UNSURE is an ORDER BY without NULLS FIRST/LAST, run the check once per way engines sort NULLs (the --dialect's own way if given) instead; any difference is reported with the way that shows it (off by default)")
    vf.add_argument("--window-runs", action="store_true", default=None, help="when the only reasons for UNSURE are window/LIMIT ORDER BY without NULLS FIRST/LAST or QUALIFY, run each way engines sort NULLs and check ties with rows reversed (defaults on for --project runs)")
    vf.add_argument("--model-name", help="dbt model name for templated .sql (default: the NEW file name without .sql)")
    vf.add_argument("--emit-schema-template", metavar="FILE", help="when SELECT * columns are unknown, write a CREATE TABLE template with known columns here")
    vf.add_argument("--infer-from-usage", action="store_true", help="SQL: when the SQL gives no evidence for the type of an array-element or struct field, guess it from the field name instead of answering NEEDS_SCHEMA; a PASS then holds only for those assumed types (off by default)")
    vf.add_argument("--json", action="store_true")
    vf.add_argument("--no-legality", action="store_true", help="skip the check that the counterexample passes the dbt project's own tests (and its repair)")
    vf.set_defaults(func=cmd_verify)

    af = sub.add_parser("airflow", help="an edit to an Airflow .py file: which rows do its SQL statements now return or write? "
                                        "(reads the file without running it; needs a local Postgres)")
    af.add_argument("old", help="the DAG file before the edit")
    af.add_argument("new", help="the DAG file after the edit")
    af.add_argument("--schema", help="a CREATE TABLE file (column types are inferred for tables it lacks)")
    af.add_argument("--setup", action="append", metavar="PATH", help="a .sql file or folder, such as the project itself: its CREATE FUNCTION/TYPE/DOMAIN statements that the changed SQL uses are run on the test server, and its CREATE TABLE statements give column types (repeatable)")
    af.add_argument("--time-budget", type=float, default=90.0, metavar="SECONDS", help="stop after this many seconds (default 90)")
    af.add_argument("--seed", type=int, default=0)
    af.add_argument("--json", action="store_true")
    af.set_defaults(func=cmd_airflow)

    sub.add_parser("dbt-check", add_help=False,
                   help="a dbt pull request in one command: same, different or unverified per model, and a dbt unit test "
                        "for each different one (also: fixwitness dbt; see dbt-check --help)")
    sub.add_parser("dbt-impact", add_help=False,
                   help="two dbt projects or manifests: which models give different output on generated inputs "
                        "(--planner and --warehouse-rules can be used together; `fixwitness dbt-impact --help`)")
    sd = sub.add_parser("schema-diff", help="dbt manifests old vs new: output columns, materialization, schema and incremental config")
    sd.add_argument("old", help="the old manifest.json")
    sd.add_argument("new", help="the new manifest.json")
    sd.add_argument("--json", action="store_true")
    sd.set_defaults(func=cmd_schema_diff)

    pd_ = sub.add_parser("pipeline-diff", help="dbt manifests old vs new, whole pipeline: every changed model, what reads it, "
                                                "schema/config changes, and what was not checked")
    pd_.add_argument("old", help="the old manifest.json")
    pd_.add_argument("new", help="the new manifest.json")
    pd_.add_argument("--json", action="store_true")
    pd_.set_defaults(func=cmd_pipeline_diff)

    init = sub.add_parser("init", help="detect settings and save them to fixwitness.toml")
    _selection_args(init)
    init.add_argument("--write", default="fixwitness.toml", help="file to write")
    init.add_argument("--force", action="store_true", help="overwrite an existing file")
    init.set_defaults(func=cmd_init)

    rp = sub.add_parser("replay", help="re-run a saved proof and check it reproduces")
    rp.add_argument("proof", help="path to proof.json")
    rp.add_argument("--allow-any-command", action="store_true")
    rp.set_defaults(func=cmd_replay)

    acc = sub.add_parser("accept", help="mark a difference as intended (recorded in fixwitness.toml)")
    acc.add_argument("--category", required=True, help="the input category, e.g. case or null-column")
    acc.add_argument("--column", help="the column it is about, e.g. orders.status (default: any column)")
    acc.add_argument("--target", help="the changed file it is about, e.g. models/revenue.sql (default: any)")
    acc.add_argument("--note", help="why the difference is intended")
    acc.add_argument("--config", help="settings file to write (default: ./fixwitness.toml)")
    acc.set_defaults(func=cmd_accept)
    st = sub.add_parser("setup", help="connect fixwitness to Claude Code, Cursor, VS Code, GitHub or pre-commit")
    st.add_argument("target", choices=["claude", "cursor", "vscode", "github", "pre-commit"])
    st.add_argument("--instructions", action="store_true",
                    help="also tell coding agents (CLAUDE.md or AGENTS.md) to call prove_change before finishing")
    st.set_defaults(func=cmd_setup)
    dr = sub.add_parser("doctor", help="say whether this repository is ready to check, and what to install")
    dr.add_argument("--base", help="git revision to compare with (default HEAD)")
    dr.add_argument("--warehouse", help="also check this warehouse (postgres://USER@HOST/DB, ...)")
    dr.add_argument("--no-connect", action="store_true", help="don't connect to the warehouse")
    dr.set_defaults(func=cmd_doctor)
    ui = sub.add_parser("ui", help="open the local web app: run checks, read reports, mark differences as intended")
    ui.add_argument("--port", type=int, default=0, help="port on 127.0.0.1 (default: any free port)")
    ui.add_argument("--no-browser", action="store_true", help="don't open a browser window")
    ui.set_defaults(func=cmd_ui)
    demo = sub.add_parser("demo", help="see one silent change caught: an AI edit to a SQL query")
    demo.add_argument("--all", action="store_true", help="run the built-in script, shell and pipeline-repair examples")
    demo.set_defaults(func=cmd_demo)
    sub.add_parser("categories", help="list the input categories fixwitness generates").set_defaults(func=cmd_categories)
    sub.add_parser("mcp", help="start the MCP server on stdio").set_defaults(func=cmd_mcp)
    return parser


def _no_command(args: argparse.Namespace) -> int:
    print("fixwitness checks that a change to your data code does what it should and nothing else.\n\n"
          "  fixwitness try              first answer on this project, no settings needed\n"
          "  fixwitness check            check every file you changed in this git repository (against HEAD)\n"
          "  fixwitness check --base main   ... against the branch main\n"
          "  fixwitness doctor           what is installed and what is missing, with the command to fix it\n"
          "  fixwitness --help           every command and option")
    return 0


# module name -> the package that provides it, for the optional dependencies
_OPTIONAL = {"sqlglot": "sqlglot", "duckdb": "duckdb", "jinja2": "jinja2", "yaml": "pyyaml", "pandas": "pandas",
             "polars": "polars", "pyarrow": "pyarrow", "pyspark": "pyspark", "psycopg": "psycopg[binary]"}


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        if argv[:1] == ["dbt-impact"]:   # its own argument parser (fixwitness.dbtimpact.main); every flag passed through as is
            from fixwitness import dbtimpact
            return dbtimpact.main(argv[1:])
        if argv[:1] in (["dbt-check"], ["dbt"]):    # its own argument parser (fixwitness.dbtcheck.main); `dbt` is short for it
            from fixwitness import dbtcheck
            return dbtcheck.main(argv[1:])
        args = build_parser().parse_args(argv)
        return args.func(args)
    except (ConfigError, RunConfigError, SampleError) as exc:
        import os as _os
        if _os.environ.get("FIXWITNESS_TRACE"):
            raise
        print(f"fixwitness: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("fixwitness: stopped (Ctrl-C). Nothing was changed in your files.", file=sys.stderr)
        return 130
    except BrokenPipeError:   # `fixwitness ... | head`
        return 0
    except Exception as exc:  # a stack trace is not an answer: say what failed and what to do, keep it behind FIXWITNESS_TRACE
        import os as _os
        if _os.environ.get("FIXWITNESS_TRACE"):
            raise
        print(f"fixwitness: {_friendly(exc)}", file=sys.stderr)
        return 2


def _friendly(exc: Exception) -> str:
    """One or two lines for an exception that no command handled: what failed, and the next step."""
    import json as _json
    if isinstance(exc, ModuleNotFoundError) and exc.name in _OPTIONAL:
        return f"this needs {_OPTIONAL[exc.name]}, which is not installed: pip install {_OPTIONAL[exc.name]}"
    if isinstance(exc, FileNotFoundError):
        return f"file not found: {exc.filename or exc}. Check the path (you are in {Path.cwd()})."
    if isinstance(exc, (IsADirectoryError, NotADirectoryError)):
        return f"{exc.filename or exc} is not the kind of path expected here (file vs folder). Check the path."
    if isinstance(exc, PermissionError):
        return f"no permission to read or write {exc.filename or exc}. Check the file's permissions."
    if isinstance(exc, UnicodeDecodeError):
        return "a file is not UTF-8 text (is it a binary or a spreadsheet?). Save it as UTF-8 and try again."
    if isinstance(exc, _json.JSONDecodeError):
        return f"a JSON file could not be read ({exc.msg} at line {exc.lineno}). Check the file is complete."
    from fixwitness.sql import SqlError
    if isinstance(exc, SqlError):
        return f"{exc}"
    return (f"unexpected {type(exc).__name__}: {exc}. This is a bug in fixwitness: re-run with FIXWITNESS_TRACE=1 "
            "to see the stack trace and include it in an issue at https://github.com/batrarishab14/fixwitness/issues.")
    dump_record(res, args.out_dir)
    print(json.dumps({k: v for k, v in res.items() if k != "record"}, indent=2, default=repr)
          if args.json else summary_text(res))
    return {"PASS": 0, "FAIL": 1}.get(res["verdict"], 3)
