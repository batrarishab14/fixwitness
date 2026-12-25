"""Check everything a change touched, with no setup: `fixwitness check` with no file named.

Each changed file is classified and checked the way that fits it:

  in a dbt project (models, macros, seeds)  the project, compiled by dbt, finals downstream compared
  a .sql file                               a query; its tables found by name among the data files
  a .py file with changed DataFrame          each changed function, called with tables found by name
    functions (pandas, polars, PySpark)       (from its parameter names)
  a runnable script (Python, shell, ...)    run on its sample (CSV, JSON, JSON Lines or Parquet)

Files that are not code (docs, data, config) are listed as not checked. The combined verdict is
FAIL if any check fails, PASS if every check passes, and INCONCLUSIVE otherwise.
"""

from __future__ import annotations

import dataclasses
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from fixwitness.config import Config, ConfigError
from fixwitness.receipt import fields as receipt_fields
from fixwitness.plan import PlanError, _git, changed_files, program_for, repo_root

CODE_SUFFIXES = {".py", ".sh", ".bash", ".js", ".mjs", ".ts", ".rb", ".pl", ".php", ".r", ".R", ".sql"}
TEST_FILE = re.compile(r"(^|/)(tests?/|test_[^/]*\.py$|[^/]*_test\.py$|conftest\.py$)")


@dataclass
class Item:
    target: str                  # what the report calls it, e.g. "etl/revenue.py: revenue()"
    kind: str                    # dbt, sql, dataframe, script
    overrides: dict = field(default_factory=dict)


def _show(root: Path, commit: str, rel: str) -> str | None:
    try:
        return _git(["show", f"{commit}:{rel}"], root)
    except Exception:
        return None


CI_FOLDERS = {".github", ".buildkite", ".circleci", ".gitlab", ".azure-pipelines", ".teamcity"}

def dbt_item_overrides(project: Path, dbt_ok: bool, has_tables: bool, model_paths: list[str]) -> dict:
    """Settings for one dbt project. Without dbt, fixwitness renders the models itself: it looks at the package's own
    models folder when the project is an integration-test project (integration_tests/ installs the package above it),
    and uses the project's seed CSVs as sample tables unless --table was given. With dbt, the project is compiled as before."""
    if dbt_ok:
        return {"path": str(project)}
    target = project / model_paths[0]
    if not target.is_dir() and (project.parent / "dbt_project.yml").is_file() and (project.parent / model_paths[0]).is_dir():
        target = project.parent / model_paths[0]  # the package's models, for an integration-test project
    out = {"path": str(target)}
    seeds = project / "seeds"
    if not has_tables and seeds.is_dir():
        found = {f.stem: str(f) for f in sorted(seeds.glob("*.csv"))}
        if found:
            out["tables"] = found
    return out



def plan_items(cfg: Config) -> tuple[list[Item], list[tuple[str, str]]]:
    """The checks to run for the working tree's changes against cfg.base (or for cfg.path only)."""
    from fixwitness.dbtmode import find_project
    from fixwitness.discover import frame_functions, is_runnable_script
    anchor = cfg.resolve(cfg.path) if cfg.path else cfg.base_dir
    root = repo_root(anchor if anchor.is_dir() else anchor.parent)
    commit = _git(["rev-parse", "--verify", f"{cfg.base}^{{commit}}"], root).strip()
    changes = changed_files(root, commit)
    if cfg.path:
        rel = anchor.resolve().relative_to(root.resolve()).as_posix()
        changes = [(st, p) for st, p in changes if rel in (".", p) or p.startswith(rel.rstrip("/") + "/")] \
            or [("M", rel)]
    items: list[Item] = []
    skipped: list[tuple[str, str]] = []
    projects: dict[str, Path] = {}
    from fixwitness.adapters import claim, load_adapters
    adapters = load_adapters(root)
    for status, rel in changes:
        path = root / rel
        if adapters and path.is_file() and not status.startswith(("D", "A")) and status != "??":
            got = claim(adapters, path, root)
            if got is not None:
                kind, settings = got
                settings.pop("allow_any_command", None)  # only the user can lift the program allow-list
                for key in ("sample", "incident", "incident_expected", "before", "after"):
                    if isinstance(settings.get(key), str) and not Path(settings[key]).is_absolute():
                        settings[key] = str(root / settings[key])
                items.append(Item(rel, kind, {"path": str(path), **settings}))
                continue
        project = find_project(path if path.exists() else path.parent, root) if cfg.dbt != "off" else None
        if project is not None and Path(rel).suffix.lower() in (".sql", ".yml", ".yaml", ".csv", ".md") \
                and "target/" not in rel and "dbt_packages/" not in rel and not Path(rel).name.startswith("."):
            if Path(rel).suffix.lower() in (".md",):
                skipped.append((rel, "documentation"))
                continue
            from fixwitness.dbtmode import runnable_project
            project = runnable_project(project)  # a package: compiled through its integration tests
            projects.setdefault(project.relative_to(root).as_posix() or ".", project)
            continue
        if Path(rel).parts[:1] and Path(rel).parts[0] in CI_FOLDERS:
            skipped.append((rel, "CI configuration"))
            continue
        if status.startswith("D"):
            skipped.append((rel, "deleted: nothing to run"))
            continue
        if status.startswith("A") or status == "??":
            skipped.append((rel, "new file: there is no original to compare"))
            continue
        suffix = path.suffix
        if suffix not in CODE_SUFFIXES and not (path.is_file() and program_for(path)):
            skipped.append((rel, "not code"))
            continue
        if TEST_FILE.search(rel):
            skipped.append((rel, "a test file"))
            continue
        if suffix.lower() == ".sql":
            items.append(Item(rel, "sql", {"path": str(path)}))
            continue
        if suffix == ".py":
            before, after = _show(root, commit, rel) or "", path.read_text(encoding="utf-8", errors="replace")
            roots = [path.parent, *path.parent.parents[:3], root]
            if cfg.function:
                items.append(Item(f"{rel}: {cfg.function}()", "dataframe", {"path": str(path)}))
                continue
            funcs = frame_functions(before, after, list(dict.fromkeys(roots)))
            for name, tables in funcs:
                items.append(Item(f"{rel}: {name}()", "dataframe",
                                  {"path": str(path), "function": name,
                                   "tables": {t: str(p) for t, p in tables.items()}}))
            if funcs:
                continue
            if not is_runnable_script(after):
                skipped.append((rel, "a module with no changed function that takes tables (name the parameters "
                                     "after data files, or pass --function and --table)"))
                continue
        items.append(Item(rel, "script", {"path": str(path)}))
    from fixwitness.dbtmode import dbt_available, project_settings
    for prel, project in sorted(projects.items()):
        name = f"{prel if prel != '.' else (root.name or '.')} (dbt project)"
        overrides = dbt_item_overrides(project, dbt_available() or bool(cfg.manifest), bool(cfg.tables),
                                       project_settings(project).get("model-paths") or ["models"])
        items.insert(0, Item(name, "dbt", overrides))
    return items, skipped



def _no_data_fallback(item: Item, cfg: Config, exc: Exception) -> dict | None:
    """A changed SQL file with no sample data used to stop the check as NOT CHECKED, so a first run gave no answer.
    Here old and new are compared on generated inputs, with the column types taken from the SQL. A difference is a
    FAIL. No difference stays INCONCLUSIVE, never PASS: the types were guessed, not read from your data.
    None when the fallback does not apply (dbt, a function, a directory, or the equivalence check itself fails)."""
    from fixwitness.equiv.engine import EquivError, summary_text, verify_change
    if item.kind != "sql" or cfg.function or cfg.lenient_dbt or not str(exc).startswith("no data file found"):
        return None
    rel = item.overrides.get("path") or item.target
    full = Path(rel) if Path(rel).is_absolute() else repo_root(cfg.base_dir) / rel
    try:
        res = verify_change(str(full), cfg.base or "HEAD", None, None, None, 3, False, None)
    except EquivError:
        return None
    base = {"target": item.target, "kind": item.kind, "score": None, "coverage": None, "reason_code": None,
            "proof": None, "proof_id": None}
    if res["verdict"] == "FAIL":
        first = summary_text(res).splitlines()
        reason = " ".join(first[:2])[:300]
        return {**base, "verdict": "FAIL", "reason": reason + " (types inferred from the SQL; add --schema or a sample for your real types)"}
    if res["verdict"] == "PASS":
        n = res.get("inputs_checked")
        return {**base, "verdict": "INCONCLUSIVE", "reason": (f"no difference on {n} generated inputs, but no sample data was "
                "found and the column types were inferred from the SQL, so this is not a PASS. Add a sample "
                "(data/<table>.csv) or --schema for a verdict on your data.")}
    return {**base, "verdict": "INCONCLUSIVE", "reason": str(res.get("reason") or res["verdict"])[:300]}


def run_items(cfg: Config, items: list[Item], out_dir: Path | None = None) -> dict:
    from fixwitness.core import run_check
    from fixwitness.report import write_outputs
    results = []
    started = time.time()
    for i, item in enumerate(items):
        try:
            sub = dataclasses.replace(cfg, **{k: v for k, v in item.overrides.items()})
            if cfg.time_budget > 0:  # the budget is for the whole change: each check gets an equal share of what is left
                sub = dataclasses.replace(sub, time_budget=max(1.0, (started + cfg.time_budget - time.time())
                                                               / (len(items) - i)))
        except TypeError as exc:  # an adapter gave a setting fixwitness doesn't have
            results.append({"target": item.target, "kind": item.kind, "verdict": "NOT CHECKED", "reason_code": None, "coverage": None,
                            "reason": f"unknown setting from the adapter: {exc}", "proof": None})
            continue
        if item.kind != "dataframe":
            sub = dataclasses.replace(sub, function=None) if not cfg.function else sub
        try:
            sub.validate()
            proof = run_check(sub)
        except (PlanError, ConfigError) as exc:
            fallback = _no_data_fallback(item, cfg, exc) if isinstance(exc, PlanError) else None
            if fallback is not None:
                results.append(fallback)
                continue
            results.append({"target": item.target, "kind": item.kind, "verdict": "NOT CHECKED", "reason_code": None, "coverage": None,
                            "reason": str(exc).splitlines()[0][:300], "proof": None,
                            "detail": "\n".join(str(exc).splitlines()[1:])[-4000:] or None})
            continue
        first = next((d.get("explanation") for d in proof["differences"]
                      if d["kind"] != "review" and d.get("explanation")), None)
        entry = {"target": item.target, "kind": item.kind, "verdict": proof["verdict"],
                 "score": proof["confidence"]["score"], "reason": (None if proof.get("list_order_only") else first) or "; ".join(proof["reasons"]) or "-",
                 "proof_id": proof["proof_id"][:16], "proof": None, "_proof": proof,
                 **receipt_fields(proof)}
        if out_dir is not None:
            slug = re.sub(r"[^A-Za-z0-9_.-]+", "_", item.target).strip("_")[:80] or f"check{i}"
            entry["proof"] = str(write_outputs(proof, out_dir / slug))
        results.append(entry)
    verdicts = [r["verdict"] for r in results]
    if "FAIL" in verdicts:
        verdict = "FAIL"
    elif verdicts and all(v in ("PASS", "REVIEW") for v in verdicts) and "REVIEW" in verdicts:
        verdict = "REVIEW"
    elif verdicts and all(v == "PASS" for v in verdicts):
        verdict = "PASS"
    else:
        verdict = "INCONCLUSIVE"
    return {"verdict": verdict, "checks": results}


def summary_markdown(result: dict, skipped: list[tuple[str, str]]) -> str:
    from fixwitness.report import markdown
    icon = {"PASS": "PASS", "FAIL": "**FAIL**", "REVIEW": "**REVIEW**", "INCONCLUSIVE": "INCONCLUSIVE", "NOT CHECKED": "not checked"}
    lines = [f"## fixwitness: {result['verdict']} ({len(result['checks'])} check"
             f"{'s' if len(result['checks']) != 1 else ''})", "",
             "| Changed | Checked as | Result | Why |", "|---|---|---|---|"]
    for r in result["checks"]:
        res = icon.get(r["verdict"], r["verdict"]) + (f" {r['score']}/100" if r["verdict"] == "PASS" else "")
        lines.append(f"| `{r['target']}` | {r['kind']} | {res} | {r['reason']} |")
    if skipped:
        lines += ["", "Not checked: " + "; ".join(f"`{p}` ({why})" for p, why in skipped)]
    from fixwitness.report import visible_notes
    for r in result["checks"]:  # a check that is shown in full below carries its notes there
        if r.get("_proof") is not None and r["verdict"] == "PASS":
            lines += ["", *(f"Note on `{r['target']}`: {n}" for n in visible_notes(r["_proof"]))]
    for r in result["checks"]:
        if r["verdict"] == "NOT CHECKED" and r.get("detail"):
            lines += ["", f"`{r['target']}`:", "", "```", *r["detail"].splitlines()[:14], "```"]
    if any(r["verdict"] == "NOT CHECKED" for r in result["checks"]):
        lines += ["", "To see what is missing and the command that fixes it: `fixwitness doctor`."]
    for r in result["checks"]:
        if r.get("_proof") is not None and r["verdict"] != "PASS":
            lines += ["", "---", "", f"### `{r['target']}`", ""]
            lines += markdown(r["_proof"], r.get("proof")).splitlines()[1:]
    return "\n".join(lines) + "\n"
