"""dbt-check: one command for a dbt pull request. Three plain answers per model: same, different, unverified.

    fixwitness dbt-check                       # the dbt project in this folder, against git HEAD
    fixwitness dbt-check --base origin/main    # against another git revision
    fixwitness dbt-check --state prod-target   # against a saved target/ folder (manifest.json, catalog.json optional)

Compiles the project with your own dbt (`dbt compile`, your profiles), compiles the base the same way in a temporary
git worktree (or reads --state), asks `dbt docs generate` for the real column types of your sources and seeds (names
and types only, no rows; --no-column-types skips it), runs dbt-impact on the two manifests and, for every model that gives different
results, writes a dbt unit test that fails on the edit (fixwitness.dbtunit). Never runs a model against your warehouse
data: the inputs are generated.

A model that gets no answer with its upstream models inlined (too deep, too slow, a type that cannot be inferred) is checked a
second time on its own, as dbt compiled it, against the tables it reads directly (`dbt-impact --local`). The answer says
so; --no-direct turns this off. A Postgres project needs --postgres-url (a throwaway database) to run as written.

Exit code: 0 all same, 1 something is different, 2 something is unverified and nothing is different.
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from fixwitness import dbtimpact, dbtmode, dbtoverrides, dbtunit, incremental

MARKER = "<!-- fixwitness -->"
ANSWER = {"SAME": "same", "DIFFERS": "different", "UNVERIFIED": "unverified"}
CODES = {"same": 0, "different": 1, "unverified": 2}
MEANING = ("**different**: on the rows shown, the edited project gives other results than the base. Commit the unit test "
           "to keep the old behaviour, or delete it if the change is intended.",
           "**unverified**: no answer for this model; the reason says what is missing. Not a pass.",
           "**same**: no difference on the generated inputs (proved where it says so). Evidence, not a proof.")


# reasons for no answer that checking the model on its own can settle: the others (dialect, render, a difference that
# needs an undeclared key or breaks the project's tests) would be the same, or would hide what the first pass found
RETRY_DIRECT = ("TOO_DEEP", "NEEDS_SCHEMA", "UNSURE", "UPSTREAM_MISSING_RELATION", "TIMEOUT")
DIRECT_NOTE = "checked on the rows of the tables it reads directly (upstream models not applied)"
POSTGRES_HINT = (" To run it on Postgres itself: --postgres-url postgres://USER@HOST:PORT/DB (use a throwaway database; "
                 "generated rows go into temporary tables).")


DEFAULT_TIME_LIMIT = 600.0   # dbt-check's whole run, in seconds


class CheckError(Exception):
    """A setup problem (no dbt, compile failed, not a git repository): reported in one line, exit 2."""


def _run(cmd: list[str], cwd: Path, env: dict, what: str, timeout: int) -> None:
    try:
        p = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError as exc:
        raise CheckError(f"{cmd[0]} is not installed or not on PATH (needed for {what}). "
                         "Install dbt with your adapter, e.g. pip install dbt-duckdb") from exc
    except subprocess.TimeoutExpired as exc:
        raise CheckError(f"{what} took longer than {timeout}s") from exc
    if p.returncode != 0:
        tail = "\n".join((p.stdout + "\n" + p.stderr).strip().splitlines()[-12:])
        error = CheckError(f"{what} failed ({' '.join(cmd)}):\n{tail}")
        error.output = p.stdout + "\n" + p.stderr
        raise error


_FAILED_NODE = re.compile(r"Error in (?:model|test|unit_test|snapshot|operation) (\S+) \(")
_EXCLUDED = "fixwitness_excluded.json"


def compile_project(project: Path, target: Path, compile_cmd: str = "dbt compile", env: dict | None = None,
                    timeout: int = 900) -> Path:
    """Run `dbt deps` when the project has packages and none are installed, then the compile command with
    --target-path TARGET. Returns TARGET/manifest.json."""
    env = dict(os.environ if env is None else env)
    cmd = shlex.split(compile_cmd)
    dbt = cmd[0] if cmd else "dbt"
    if ((project / "packages.yml").is_file() or (project / "dependencies.yml").is_file()) \
            and not (project / "dbt_packages").is_dir():
        _install_packages(project, dbt, env, timeout)
    excluded: list[str] = []
    for attempt in range(8):
        extra = ["--exclude", *excluded] if excluded else []
        try:
            _run([*cmd, *extra, "--target-path", str(target)], project, env, f"dbt compile in {project}", timeout)
            break
        except CheckError as exc:
            # some models cannot compile on this warehouse (BigQuery-only SQL on DuckDB, say): leave those out and say so
            plain = re.sub(r"\x1b\[[0-9;]*m", "", getattr(exc, "output", ""))
            new = [n for n in dict.fromkeys(_FAILED_NODE.findall(plain)) if n not in excluded]
            if not new or "--exclude" in cmd or "--select" in cmd or attempt == 7:
                _explain_missing_profile(project, plain, exc)
                raise
            excluded += new
    m = target / "manifest.json"
    if not m.is_file():
        raise CheckError(f"the compile command wrote no {m}")
    (target / _EXCLUDED).write_text(json.dumps(excluded), encoding="utf-8")
    return m


def _install_packages(project: Path, dbt: str, env: dict, timeout: int) -> None:
    """`dbt deps`; if it fails (hub or its downloads blocked), fetch the same packages with git instead."""
    try:
        _run([dbt, "deps"], project, env, f"dbt deps in {project}", timeout)
    except CheckError as exc:
        from fixwitness import depsfallback
        from fixwitness.dbtmode import cache_dir
        lock = project / "package-lock.yml"
        kept = lock.read_bytes() if lock.is_file() else None
        shutil.rmtree(project / "dbt_packages", ignore_errors=True)
        try:
            depsfallback.vendor(project, cache_dir())
        except (depsfallback.DepsError, OSError, ImportError) as again:
            shutil.rmtree(project / "dbt_packages", ignore_errors=True)
            raise CheckError(f"{exc}\n\nFetching the packages with git failed too: {again}") from exc
        finally:
            if kept is not None:    # leave a committed lock file as it was
                lock.write_bytes(kept)


_NO_PROFILE = re.compile(r"profiles[- ]dir|profiles\.yml|Could not find profile", re.IGNORECASE)


def _explain_missing_profile(project: Path, output: str, exc: CheckError) -> None:
    """dbt's own message does not say what to write; add the smallest profile that compiles a DuckDB project."""
    if not _NO_PROFILE.search(output):
        return
    found = re.search(r"^profile:\s*['\"]?([\w.-]+)", (project / "dbt_project.yml").read_text(encoding="utf-8"), re.MULTILINE)
    if found:
        raise CheckError(f"{exc}\n\ndbt has no profile named {found[1]}. If this project runs on DuckDB, save these lines "
                         f"as {project / 'profiles.yml'} and run again (needs dbt-duckdb):\n\n{found[1]}:\n  target: dev\n"
                         "  outputs:\n    dev:\n      type: duckdb\n      path: fixwitness.duckdb\n\n"
                         "For another warehouse, use the profile you normally run this project with.") from exc


def _moved_sources(old_project: Path, new_project: Path) -> dict:
    """Variables naming where the source data lives (*_schema, *_database) whose value the edit changed."""
    import yaml

    def places(project: Path) -> dict:
        try:
            config = yaml.safe_load((project / "dbt_project.yml").read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError):
            return {}
        found: dict = {}
        todo = [config.get("vars") or {}]
        while todo:
            for key, value in todo.pop().items():
                if isinstance(value, dict):
                    todo.append(value)
                elif isinstance(value, str) and str(key).endswith(("_schema", "_database")) and "{" not in value:
                    found[str(key)] = value
        return found

    old, new = places(old_project), places(new_project)
    return {k: v for k, v in new.items() if k in old and old[k] != v}


def _left_out(old_manifest: Path, new_manifest: Path) -> tuple[dict, list]:
    """Of the nodes left out of either compile: ({model or test: why} for those the edit may reach, all names)."""
    names: set = set()
    for m in (old_manifest, new_manifest):
        with contextlib.suppress(OSError, ValueError):
            names |= set(json.loads((m.parent / _EXCLUDED).read_text(encoding="utf-8")))
    if not names:
        return {}, []
    raws = [json.loads(m.read_text(encoding="utf-8")) for m in (old_manifest, new_manifest)]

    def signature(raw: dict, name: str):
        """The source of the node, of every macro it calls and of every node it reads."""
        nodes, macros = raw.get("nodes") or {}, raw.get("macros") or {}
        todo = [uid for uid, n in nodes.items() if n.get("name") == name]
        seen: dict = {}
        while todo:
            uid = todo.pop()
            node = nodes.get(uid) or macros.get(uid)
            if node is None or uid in seen:
                continue
            seen[uid] = node.get("raw_code") or node.get("macro_sql") or (node.get("checksum") or {}).get("checksum")
            deps = node.get("depends_on") or {}
            todo += [*deps.get("nodes", []), *deps.get("macros", [])]
        return seen

    reached = {n: "it does not compile on this warehouse and the edit may reach it" for n in sorted(names)
               if signature(raws[0], n) != signature(raws[1], n)
               # a test left out matters as much as a model: nothing else shows what an edited test macro does
               and any(x.get("resource_type") in ("model", "test") and x.get("name") == n
                       for x in (raws[1].get("nodes") or {}).values())}
    return reached, sorted(names)


def column_types(project: Path, target: Path, compile_cmd: str, env: dict, timeout: int = 600) -> Path | None:
    """A catalog.json holding only sources and seeds, from `dbt docs generate` (reads the warehouse's column names and
    types, no rows), or None when it cannot be made. Without real types a generated row can hold 2.5 in an integer
    column, and the dbt unit test written from it then fails on the old model too. Models are left out: what is built in
    the warehouse may be older than the code."""
    cmd = shlex.split(compile_cmd)
    if not cmd or Path(cmd[0]).name != "dbt":
        return None
    try:
        _run([cmd[0], "docs", "generate", "--no-compile", "--target-path", str(target)], project, env,
             f"dbt docs generate in {project}", timeout)
        full = json.loads((target / "catalog.json").read_text(encoding="utf-8"))
    except (CheckError, OSError, ValueError):
        return None
    kept = {"nodes": {k: v for k, v in (full.get("nodes") or {}).items() if k.startswith("seed.")},
            "sources": full.get("sources") or {}}
    if not kept["nodes"] and not kept["sources"]:
        return None
    out = target / "catalog_sources.json"
    out.write_text(json.dumps(kept), encoding="utf-8")
    return out


# `dbt run` for a model that asks which command is running: the same compile, with flags.WHICH read as "run"
_COMPILE_AS_RUN = """import copy, dbt.flags as f
real = f.get_flag_obj
def as_run():
    flags = copy.copy(real())
    flags.WHICH = "run"
    return flags
f.get_flag_obj = as_run
from dbt.cli.main import cli
cli()
"""
WHICH_REASON = ("this model branches on the dbt command (flags.WHICH), so `dbt compile` does not show what `dbt run` "
                "builds, and its run SQL could not be rendered here ({}). Not checked")


def _branches_on_command(node: dict | None, macros: dict) -> bool:
    """The model, or a project or package macro it calls, renders differently under `dbt run` than `dbt compile`."""
    if not node:
        return False
    if (node.get("config") or {}).get("materialized") == "ephemeral":   # has no run SQL of its own
        return "flags.WHICH" in (node.get("raw_code") or node.get("raw_sql") or "")
    return bool(dbtmode.command_dependent_source(node, macros))


def _dbt_python(command: str) -> str | None:
    """The interpreter the `dbt` script runs on, or None when the compile command is not a plain dbt."""
    found = shutil.which(command)
    if not found or Path(found).stem != "dbt":
        return None
    if os.name == "nt":
        py = Path(found).with_name("python.exe")
        return str(py) if py.is_file() else None
    with open(found, "rb") as f:
        first = f.readline(500).decode("utf-8", "replace").strip()
    return first[2:].strip() if first.startswith("#!") and "python" in first else None


def render_as_run(project: Path, manifest: Path, target: Path, compile_cmd: str, env: dict,
                  timeout: int = 900) -> str:
    """Give the models of a manifest we just compiled that branch on flags.WHICH the SQL `dbt run` builds, in place.
    Returns "" or why that could not be done; the models then stay unmarked and are reported as not checked."""
    data = json.loads(manifest.read_text(encoding="utf-8"))
    names = sorted(n["name"] for n in (data.get("nodes") or {}).values() if n.get("resource_type") == "model"
                   and _branches_on_command(n, data.get("macros") or {}) and (n.get("compiled_code") or n.get("compiled_sql")))
    if not names:
        return ""
    cmd = shlex.split(compile_cmd)
    python = _dbt_python(cmd[0]) if cmd else None
    if python is None:
        return "the compile command is not a plain `dbt`"
    try:
        _run([python, "-c", _COMPILE_AS_RUN, *cmd[1:], "--select", *names, "--target-path", str(target)], project, env,
             f"dbt compile (as run) in {project}", timeout)
    except CheckError as exc:
        return str(exc).splitlines()[-1][:300]
    dbtmode._use_run_sql(manifest, dbtmode._command_dependent_sql(target / "manifest.json"), project.name, None)
    return ""


# the same compile, also noting what each warehouse-asking macro returned (argv[1]: where to write it)
_COMPILE_AND_NOTE = """import atexit, json, sys, jinja2, dbt_common.clients.jinja as j
out = sys.argv.pop(1)
seen = {}
call = j.BaseMacroGenerator.call_macro
def call_macro(self, *args, **kwargs):
    value = call(self, *args, **kwargs)
    uid = ((self.context or {}).get("model") or {}).get("unique_id", "")
    name = getattr(getattr(self, "macro", None), "name", None)
    if name and uid.startswith("model.") and self.context.get("execute"):
        try:
            text = json.dumps(None if isinstance(value, jinja2.Undefined) else value)
        except (TypeError, ValueError):
            text = None
        seen.setdefault(uid, {}).setdefault(name, set()).add(text)
    return value
j.BaseMacroGenerator.call_macro = call_macro
def write():
    with open(out, "w") as f:
        json.dump({u: {n: json.loads(min(v)) for n, v in m.items() if len(v) == 1 and None not in v}
                   for u, m in seen.items()}, f)
atexit.register(write)
""" + _COMPILE_AS_RUN


def note_returns(project: Path, manifest: Path, target: Path, compile_cmd: str, env: dict, timeout: int = 900) -> None:
    """For the models of a manifest we just compiled that call a warehouse-asking macro: compile them
    once more and keep on each node what those macros returned, so a dbt unit test can override them with it. Nothing is
    noted when that cannot be done: the unit test is then skipped with its reason, as before."""
    data = json.loads(manifest.read_text(encoding="utf-8"))
    asking = dbtoverrides.asking_macros(data)
    steered = {}
    for uid, n in (data.get("nodes") or {}).items():
        if n.get("resource_type") == "model" and (n.get("compiled_code") or n.get("compiled_sql")):
            try:
                calls = dbtoverrides.tag_macros(n, data, asking) | dbtoverrides.asked(n, data, asking)
            except dbtoverrides.CannotPlan:
                continue
            if calls:
                steered[uid] = calls
    cmd = shlex.split(compile_cmd)
    python = _dbt_python(cmd[0]) if cmd and steered else None
    if python is None:
        return
    noted = target.parent / f"{target.name}.json"
    try:
        _run([python, "-c", _COMPILE_AND_NOTE, str(noted), *cmd[1:], "--select",
              *sorted(data["nodes"][u]["name"] for u in steered), "--target-path", str(target)], project, env,
             f"dbt compile (noting macro values) in {project}", timeout)
        found = json.loads(noted.read_text(encoding="utf-8"))
    except (CheckError, OSError, ValueError):
        return
    for uid, calls in steered.items():
        wanted = {c.split(".")[-1] for c in calls}
        data["nodes"][uid][dbtoverrides.RETURNS_KEY] = {n: v for n, v in (found.get(uid) or {}).items() if n in wanted}
    manifest.write_text(json.dumps(data), encoding="utf-8")


def _compile_only(manifest: dict) -> dict[str, dict]:
    """{name: node} of the models that branch on flags.WHICH and still hold `dbt compile` SQL."""
    return {n["name"]: n for n in (manifest.get("nodes") or {}).values()
            if n.get("resource_type") == "model" and _branches_on_command(n, manifest.get("macros") or {})
            and n.get(dbtmode.RUN_RENDERED_KEY) != "run"}


_INCREMENTAL_BLOCK = re.compile(r"\{%-?\s*if\s+is_incremental\(\s*\)\s*-?%\}\s*([^{}]+?)\s*(?:\{\{|\{%)")


def _took_incremental(node: dict) -> bool | None:
    """Whether the compiled SQL holds the text of the model's `{% if is_incremental() %}` block; None when the model has
    no such block or its own words cannot tell (they also stand elsewhere in the template)."""
    raw = node.get("raw_code") or node.get("raw_sql") or ""
    found = _INCREMENTAL_BLOCK.search(raw)
    words = found.group(1).split() if found else []
    if len("".join(words)) < 8:
        return None
    text = re.compile(r"\s+".join(map(re.escape, words)))
    if len(text.findall(raw)) != 1:
        return None
    return bool(text.search(node.get("compiled_code") or node.get("compiled_sql") or ""))


def _refuse_mixed_incremental(res: dict, m0: dict, m1: dict) -> None:
    """One side compiled as an incremental run and the other as a full build (the model's table is there for one and not
    the other): the two are different queries for a reason that is not the change, so there is no verdict."""
    old, new = ({n["name"]: _took_incremental(n) for n in (m.get("nodes") or {}).values()
                 if n.get("resource_type") == "model"} for m in (m0, m1))
    mixed = {name for name, took in new.items() if took is not None and old.get(name) is not None and old[name] != took}
    for r in res.get("models") or []:
        if r["model"] in mixed:
            for k in ("input_tables", "old_result", "new_result", "record_path", "replay", "evidence"):
                r.pop(k, None)
            r.update(status="UNVERIFIED", reason_code="UNSURE",
                     reason="compiled as an incremental run on one side and as a full build on the other, so the two are "
                            "not comparable. Not checked")
    statuses = {r["status"] for r in res.get("models") or []}
    if mixed and statuses:
        res["status"] = "DIFFERS" if "DIFFERS" in statuses else ("UNVERIFIED" if "UNVERIFIED" in statuses else "SAME")


def _refuse_compile_sql(res: dict, m0: dict, m1: dict, why: str) -> None:
    """A verdict on `dbt compile` SQL says nothing about a model that renders differently under `dbt run`, nor about the
    models that read it when it changed: those rows become unverified, and a changed one that was not listed is added."""
    old, new = _compile_only(m0), _compile_only(m1)
    bad = set(old) | set(new)
    if not bad or "models" not in res:
        return
    nodes = m1.get("nodes") or {}
    before = {n["name"]: n for n in (m0.get("nodes") or {}).values() if n.get("resource_type") == "model"}
    edited = {n["name"] for n in nodes.values() if n.get("resource_type") == "model" and n["name"] in bad
              and before.get(n["name"], {}).get("checksum") != n.get("checksum")}
    readers = {u for u, n in nodes.items() if n.get("resource_type") == "model" and n.get("name") in edited}
    grew = True
    while grew:
        more = {u for u, n in nodes.items() if u not in readers
                and readers & set((n.get("depends_on") or {}).get("nodes") or [])}
        readers |= more
        grew = bool(more)
    hit = bad | {nodes[u]["name"] for u in readers if nodes[u].get("resource_type") == "model"}
    reason = WHICH_REASON.format(why or "the manifest was compiled outside this run")
    listed = set()
    for r in res["models"]:
        listed.add(r["model"])
        if r["model"] in hit:
            for k in ("input_tables", "old_result", "new_result", "record_path", "replay", "evidence"):
                r.pop(k, None)
            r.update(status="UNVERIFIED", reason_code="UNSURE", reason=reason)
    for name in sorted(edited - listed):
        res["models"].append({"model": name, "path": new[name].get("original_file_path", "") if name in new else "",
                              "role": "edited", "status": "UNVERIFIED", "reason_code": "UNSURE", "reason": reason})
    statuses = {r["status"] for r in res["models"]}
    if statuses:
        res["status"] = "DIFFERS" if "DIFFERS" in statuses else ("UNVERIFIED" if "UNVERIFIED" in statuses else "SAME")


def _changed_models(old_manifest: Path, new_manifest: Path) -> tuple[list[str], list[str]]:
    """Models of both manifests whose file or compiled SQL differs, and those of them that no other one reads,
    directly or through other models."""
    def models(path: Path) -> tuple[dict, dict]:
        nodes = json.loads(path.read_text(encoding="utf-8")).get("nodes") or {}
        return nodes, {n["name"]: ((n.get("checksum") or {}).get("checksum"),
                                   n.get("compiled_code") or n.get("compiled_sql"))
                       for n in nodes.values() if n.get("resource_type") == "model"}

    old = models(old_manifest)[1]
    nodes, new = models(new_manifest)
    changed = sorted(m for m in new if m in old and old[m] != new[m])
    read: set[str] = set()
    seen: set[str] = set()
    todo = [u for u, n in nodes.items() if n.get("resource_type") == "model" and n.get("name") in changed]
    while todo:
        for parent in (nodes.get(todo.pop()) or {}).get("depends_on", {}).get("nodes") or []:
            if parent not in seen:
                seen.add(parent)
                todo.append(parent)
                read.add((nodes.get(parent) or {}).get("name"))
    return changed, [m for m in changed if m not in read]


def build_parents(project: Path, old_manifest: Path, new_manifest: Path, compile_cmd: str, env: dict,
                  target: Path, timeout: int = 1800) -> list[str]:
    """`dbt run` the models that the changed models read, so that macros which read a table's columns while
    compiling find the table. The last changed model of each chain is not built. Writes to the profile's target.
    Returns the changed models."""
    cmd = shlex.split(compile_cmd)
    if not cmd or Path(cmd[0]).name != "dbt" or "compile" not in cmd[1:]:
        raise CheckError("--build-upstream needs a compile command of the form `dbt compile ...`")
    cmd[cmd.index("compile", 1)] = "run"
    changed, last = _changed_models(old_manifest, new_manifest)
    if changed:
        _run([*cmd, "--select", *(f"+{m}" for m in changed), "--exclude", *last, "--target-path", str(target)],
             project, env, f"dbt run of the upstream models in {project}", timeout)
    return changed


def _hint_build_upstream(res: dict, manifest: Path) -> None:
    """A model that got no answer and reads a model compiled with columns set to NULL: its source tables were
    probably not built when dbt compiled it."""
    nodes = json.loads(manifest.read_text(encoding="utf-8")).get("nodes") or {}
    by_name = {n["name"]: n for n in nodes.values() if n.get("resource_type") == "model"}

    def nulled(name: str, seen: set) -> bool:
        for uid in (by_name.get(name, {}).get("depends_on") or {}).get("nodes") or []:
            parent = nodes.get(uid) or {}
            if parent.get("resource_type") != "model" or uid in seen:
                continue
            seen.add(uid)
            sql = (parent.get("compiled_code") or parent.get("compiled_sql") or "").lower()
            if len(re.findall(r"cast\(\s*null\s+as", sql)) >= 3 or nulled(parent["name"], seen):
                return True
        return False

    for r in res.get("models") or []:
        if r.get("status") == "UNVERIFIED" and nulled(r["model"], set()):
            r["reason"] = (r.get("reason") or "").rstrip(". ") + (
                ". An upstream model was compiled with columns set to NULL, which happens when the tables it reads "
                "are not built: build them, or rerun with --build-upstream on a development target")


def _share_packages(project: Path, old_project: Path) -> None:
    """Copy the installed dbt packages to the base when both sides declare the same ones: no second download.
    Never when one is a local package: its installed link or copy holds the edited code, not the base's."""
    installed = project / "dbt_packages"
    if not installed.is_dir() or (old_project / "dbt_packages").exists() \
            or any(p.is_symlink() for p in installed.iterdir()):
        return
    for name in ("packages.yml", "dependencies.yml"):
        a, b = project / name, old_project / name
        text = a.read_bytes() if a.is_file() else None
        if text != (b.read_bytes() if b.is_file() else None) \
                or (text and re.search(rb"^\s*(-\s*)?[\"']?local[\"']?\s*:", text, re.M)):
            return
    lock, old_lock = project / "package-lock.yml", old_project / "package-lock.yml"
    if lock.is_file() and old_lock.is_file() and lock.read_bytes() != old_lock.read_bytes():
        return
    shutil.copytree(installed, old_project / "dbt_packages", symlinks=True)
    if lock.is_file() and not old_lock.is_file():    # without it dbt counts the indirect packages as unexpected
        shutil.copyfile(lock, old_lock)


@contextlib.contextmanager
def _base_worktree(project: Path, rev: str):
    """The project folder as it is at git revision REV, in a temporary worktree (removed afterwards)."""
    try:
        root = Path(subprocess.run(["git", "-C", str(project), "rev-parse", "--show-toplevel"], capture_output=True,
                                   text=True, check=True).stdout.strip())
    except (subprocess.CalledProcessError, FileNotFoundError) as exc:
        raise CheckError(f"{project} is not inside a git repository: use --state DIR (a saved target/ folder) "
                         "or --base-manifest FILE for the base") from exc
    tmp = Path(tempfile.mkdtemp(prefix="fixwitness_base_"))
    wt = tmp / "base"
    p = subprocess.run(["git", "-C", str(root), "worktree", "add", "--detach", "--quiet", str(wt), rev],
                       capture_output=True, text=True)
    if p.returncode != 0:
        shutil.rmtree(tmp, ignore_errors=True)
        raise CheckError(f"could not check out the base revision {rev}: {p.stderr.strip()[-300:]} "
                         "(in CI, use actions/checkout with fetch-depth: 0)")
    try:
        old_project = wt / project.resolve().relative_to(root.resolve())
        _share_packages(project, old_project)
        yield old_project
    finally:
        subprocess.run(["git", "-C", str(root), "worktree", "remove", "--force", str(wt)], capture_output=True)
        shutil.rmtree(tmp, ignore_errors=True)


def check(project_dir: str | Path = ".", *, base: str | None = None, state: str | Path | None = None,
          base_manifest: str | Path | None = None, manifest: str | Path | None = None,
          compile_cmd: str = "dbt compile", unit_tests: str | Path | None = ".fixwitness/unit_tests",
          schema_text: str | None = None, dialect: str | None = None, max_cases: int = 200, seed: int = 1337,
          planner: bool = False, warehouse_rules: bool = False, local: bool = False,
          catalog: str | Path | None = None, postgres_url: str | None = None, direct: bool = True,
          real_types: bool = True, build_upstream: bool = False, time_limit: float = 0) -> dict:
    """The dbt-impact result for the project against its base, with "answer" on the result and on each model row,
    and `unit_test` / `unit_test_skipped` on each different model. Raises CheckError on a setup problem."""
    deadline = time.time() + time_limit if time_limit else None   # compiling counts towards it
    project = Path(project_dir)
    if manifest is None and not (project / "dbt_project.yml").is_file():
        raise CheckError(f"no dbt_project.yml in {project.resolve()}: run from the dbt project folder or pass --project-dir")
    env = dict(os.environ)
    if not env.get("DBT_PROFILES_DIR") and (project / "profiles.yml").is_file():
        env["DBT_PROFILES_DIR"] = str(project.resolve())   # the base worktree compiles with the same profile
    old_catalog = new_catalog = (Path(catalog) if catalog else None)
    with tempfile.TemporaryDirectory(prefix="fixwitness_dbt_") as td:
        tdp = Path(td)
        moved: dict = {}
        built: list[str] = []
        if build_upstream:
            if manifest:
                raise CheckError("--build-upstream compiles the project: it cannot be combined with --manifest")
            probe = compile_project(project, tdp / "probe_new", compile_cmd, env)
            if base_manifest or state:
                probe_old = Path(base_manifest) if base_manifest else Path(state) / "manifest.json"
                built = build_parents(project, probe_old, probe, compile_cmd, env, tdp / "probe_run")
            else:
                with _base_worktree(project, base or "HEAD") as old_project:
                    probe_old = compile_project(old_project, tdp / "probe_old", compile_cmd, env)
                    built = build_parents(project, probe_old, probe, compile_cmd, env, tdp / "probe_run")
        new_m = Path(manifest) if manifest else compile_project(project, tdp / "new", compile_cmd, env)
        unrendered = "" if manifest else render_as_run(project, new_m, tdp / "new_run", compile_cmd, env)
        if unit_tests and not manifest:
            note_returns(project, new_m, tdp / "new_noted", compile_cmd, env)
        if base_manifest:
            old_m = Path(base_manifest)
        elif state:
            old_m = Path(state) / "manifest.json"
            if not old_m.is_file():
                raise CheckError(f"--state {state}: no manifest.json there")
            if (Path(state) / "catalog.json").is_file() and catalog is None:
                old_catalog = Path(state) / "catalog.json"
                new_catalog = old_catalog   # source and seed columns rarely change in a PR; dbt-impact merges both
        else:
            with _base_worktree(project, base or "HEAD") as old_project:
                if not (old_project / "dbt_project.yml").is_file():
                    raise CheckError(f"the base revision {base or 'HEAD'} has no dbt project at {project}")
                moved = _moved_sources(old_project, project)
                old_cmd = compile_cmd
                if moved and "--vars" not in str(compile_cmd or ""):
                    old_cmd = f"{compile_cmd} --vars {shlex.quote(json.dumps(moved))}"
                else:
                    moved = {}
                old_m = compile_project(old_project, tdp / "old", old_cmd, env)
                unrendered = render_as_run(old_project, old_m, tdp / "old_run", old_cmd, env) or unrendered
                if unit_tests:
                    note_returns(old_project, old_m, tdp / "old_noted", old_cmd, env)
        if real_types and manifest is None and new_catalog is None:
            found = column_types(project, tdp / "new", compile_cmd, env)
            old_catalog = new_catalog = found
        unreached, left_out = _left_out(old_m, new_m)
        def impact(records: str, only_local: bool, only: set[str] | None = None,
                   manifests: tuple | None = None, catalogs: tuple | None = None) -> dict:
            a, b = manifests or (str(old_m), str(new_m))
            cat0, cat1 = catalogs or (old_catalog, new_catalog)
            found = dbtimpact.dbt_impact(a, b, schema_text=schema_text, dialect=dialect,
                                        max_cases=max_cases, seed=seed, out_dir=str(tdp / records),
                                        old_catalog=cat0, new_catalog=cat1, planner=planner,
                                        warehouse_rules=warehouse_rules, postgres_url=postgres_url, local=only_local, only=only,
                                        render_failed=unreached, deadline=deadline)
            sides = [json.loads(Path(p).read_text(encoding="utf-8")) for p in (old_m, new_m)]
            _refuse_compile_sql(found, *sides, unrendered)
            _refuse_mixed_incremental(found, *sides)
            return found

        res = impact("records", local)
        if moved:
            res["not_checked"] = [*(res.get("not_checked") or []),
                                  f"the edit changes where the source data is read from; both versions were compiled "
                                  f"with the new value of {', '.join(sorted(moved))} so they read the same data"]
        if left_out:
            res["not_checked"] = [*(res.get("not_checked") or []),
                                  "nodes that do not compile on this warehouse and were left out: " + ", ".join(left_out)]
        if direct and not local and (deadline is None or time.time() < deadline) \
                and any(_retry(r) for r in res.get("models") or []):
            _merge_direct(res, impact("records_direct", True))
            dbtimpact.carry_same(res)
        _hint_postgres(res, postgres_url)
        if not build_upstream:
            _hint_build_upstream(res, new_m)
        if built:
            res["not_checked"] = [*(res.get("not_checked") or []),
                                  "--build-upstream: the models that the changed ones read were built with the new "
                                  "code, and both versions were compiled against them"]
        if unit_tests:
            m0, m1 = (json.loads(p.read_text(encoding="utf-8")) for p in (old_m, new_m))

            engine = dbtimpact.postgres_engine(postgres_url, old_m, new_m, old_catalog, new_catalog)
            known = [json.loads(Path(c).read_text(encoding="utf-8")) if c else {} for c in (old_catalog, new_catalog)]

            def with_parents(models: set[str]) -> tuple:
                """The catalogs, with the column types of these models' parents as the first check saw them."""
                cats = [dict(k, nodes=dict(k.get("nodes") or {}), sources=k.get("sources") or {}) for k in known]
                for r in res.get("models") or []:
                    if r["model"] in models and r.get("checked") != "direct" and r.get("mode") != "local" and r.get("input_tables"):
                        with (engine() if engine and r.get("engine") == "postgres" else contextlib.nullcontext()):
                            for cat, found in zip(cats, dbtunit.parent_catalogs(r, m0, m1)):
                                cat["nodes"].update({u: c for u, c in found.items() if u not in cat["nodes"]})
                return tuple(c if c["nodes"] or c["sources"] else None for c in cats)

            def recheck(a: dict, b: dict, model: str) -> dict:
                own = impact("records_plan", True, {model}, (copy.deepcopy(a), copy.deepcopy(b)), with_parents({model}))
                return next((r for r in own.get("models") or [] if r["model"] == model), {})

            def write(result: dict, only_local: bool) -> None:
                dbtunit.from_impact(result, m1, unit_tests, old_manifest=m0, engine=dbtimpact.postgres_engine(
                    postgres_url, old_m, new_m, old_catalog, new_catalog, only_local),
                                    recheck=recheck)

            write(res, any(r.get("checked") == "direct" for r in res.get("models") or []))
            again = {r["model"] for r in res.get("models") or [] if r.get("role") == "edited"
                     and dbtunit.UPSTREAM in r.get("unit_test_skipped", "")}
            if direct and again:
                own = impact("records_own", True, again, catalogs=with_parents(again))
                write(own, True)
                _merge_own_tests(res, own, again)
        if manifest is None and not base_manifest and not state and Path(shlex.split(compile_cmd)[0]).name == "dbt":
            def compile_incremental(copied: Path, target: Path, names: list[str]) -> Path:
                cmd = shlex.join([*shlex.split(compile_cmd), "--select", *names])
                return compile_project(copied, target, cmd, env)

            types_file = tdp / "new" / "catalog.json"   # the incremental inputs are built models: use their types too

            def compare_incremental(a: Path, b: Path) -> dict:
                types = (types_file, types_file) if types_file.is_file() else (old_catalog, new_catalog)
                return dbtimpact.dbt_impact.__wrapped__(str(a), str(b), schema_text=schema_text, dialect=dialect,
                                            max_cases=max_cases, seed=seed, out_dir=str(tdp / "records_inc"),
                                            old_catalog=types[0], new_catalog=types[1], planner=planner,
                                            warehouse_rules=warehouse_rules, postgres_url=postgres_url, local=True,
                                            deadline=deadline)

            with _base_worktree(project, base or "HEAD") as old_project:
                incremental.check_incremental(res, project, old_project, old_m, new_m, tdp,
                                              compile_incremental, compare_incremental,
                                              catalog=types_file)
        for r in res.get("models") or []:   # the proof records lived in the temporary folder
            r.pop("record_path", None)
            r.pop("replay", None)
    res["answer"] = ANSWER.get(res.get("status"), "unverified")
    for r in res.get("models") or []:
        r["answer"] = ANSWER.get(r.get("status"), "unverified")
    return res


def _retry(row: dict) -> bool:
    return row.get("status") == "UNVERIFIED" and row.get("role") == "edited" and row.get("reason_code") in RETRY_DIRECT


def _merge_direct(res: dict, direct: dict) -> None:
    """Give each model that got no answer the answer of the direct check, when that one is definite, and say so."""
    definite = {r["model"]: r for r in direct.get("models") or []
                if r.get("role") == "edited" and r.get("status") in ("SAME", "DIFFERS")}
    rows = res.get("models") or []
    for i, r in enumerate(rows):
        if not (_retry(r) and r["model"] in definite):
            continue
        d = dict(definite[r["model"]])
        why = d.get("reason") or d.get("evidence") or ""
        d["reason"] = f"{DIRECT_NOTE}: {why}" if why else DIRECT_NOTE
        d["checked"] = "direct"
        d["first_pass_reason"] = r.get("reason", "")
        rows[i] = d
    order = {"DIFFERS": 0, "UNVERIFIED": 1, "SAME": 2}
    rows.sort(key=lambda r: (order.get(r["status"], 3), r["role"] != "edited", r["model"]))
    statuses = {r["status"] for r in rows}
    res["status"] = "DIFFERS" if "DIFFERS" in statuses else ("UNVERIFIED" if "UNVERIFIED" in statuses else "SAME")


def _merge_own_tests(res: dict, own: dict, names: set[str]) -> None:
    """An edited model whose parent also changed: the rows that show the difference start upstream, and a dbt unit test
    can only give rows to direct parents. So the model was checked once more on its own (its parents' rows generated):
    take that check's unit test, or say that the model's own SQL makes no difference. The answer stays as it was."""
    rows = {r["model"]: r for r in own.get("models") or []}
    for r in res.get("models") or []:
        if r["model"] not in names or "unit_test_skipped" not in r:
            continue
        o = rows.get(r["model"]) or {}
        if o.get("unit_test"):
            del r["unit_test_skipped"]
            r["unit_test"] = o["unit_test"]
            r["unit_test_rows"] = {k: o.get(k) for k in ("reason", "input_tables", "old_result", "new_result")}
            if o.get("unit_test_types"):
                r["unit_test_types"] = o["unit_test_types"]
        elif dbtunit.no_own_difference(o) or o.get("difference_from") == "upstream":
            r["unit_test_skipped"] = dbtunit.OWN_SAME
            r["difference_from"] = "upstream"
        else:
            r["unit_test_skipped"] += (". Checked on its own, it got no unit test either: "
                                       + str(o.get("unit_test_skipped") or o.get("reason") or "no answer"))


def _hint_postgres(res: dict, postgres_url: str | None) -> None:
    if postgres_url:
        return
    for r in res.get("models") or []:
        why = r.get("reason") or ""
        if r.get("status") == "UNVERIFIED" and r.get("reason_code") == "DIALECT" and "postgres" in why.lower():
            r["reason"] = why.rstrip(". ") + "." + POSTGRES_HINT


def _counts(res: dict) -> dict:
    c = {"different": 0, "unverified": 0, "same": 0}
    for r in res.get("models") or []:
        c[r.get("answer") or ANSWER.get(r.get("status"), "unverified")] += 1
    return c


def headline(res: dict) -> str:
    c = _counts(res)
    n = sum(c.values())
    if n == 0:
        return f"{res.get('answer', 'same')}: {res.get('reason') or 'no model to check'}"
    return f"{res['answer']} ({c['different']} different, {c['unverified']} unverified, {c['same']} same)"


def render_text(res: dict) -> str:
    out = ["fixwitness dbt-check: " + headline(res)]
    for r in res.get("models") or []:
        why = r.get("reason") or r.get("evidence") or ""
        out.append(f"  {r['answer']:<10}  {r['model']} ({r.get('role', '')}): {why}")
        if r.get("unit_test"):
            out.append(f"  {'':<10}  dbt unit test: {r['unit_test']}"
                       + (" (column types inferred: run it once on the base first)"
                          if r.get("unit_test_types") == "inferred" else ""))
        elif r.get("unit_test_skipped"):
            out.append(f"  {'':<10}  no dbt unit test: {r['unit_test_skipped']}")
    if res.get("not_checked"):
        out.append("Not checked: " + "; ".join(res["not_checked"]) + ".")
    return "\n".join(out)


def _code(text: str, lang: str = "", limit: int = 3000) -> str:
    text = text if len(text) <= limit else text[:limit] + "\n... (cut)"
    return f"```{lang}\n{text.rstrip()}\n```"


def render_comment(res: dict, limit: int = 60000) -> str:
    """Markdown for one pull-request comment (starts with the marker the Action uses to update it in place)."""
    c = _counts(res)
    models = res.get("models") or []
    title = {"different": "this change gives different results",
             "unverified": "no difference found, but some models have no answer",
             "same": "no difference found"}[res.get("answer", "unverified")]
    out = [MARKER, f"### fixwitness: {title}", ""]
    if models:
        out += ["| Answer | Models |", "|---|---|",
                f"| Different | {c['different']} |", f"| Unverified | {c['unverified']} |", f"| Same | {c['same']} |", ""]
    elif res.get("reason"):
        out += [res["reason"], ""]
    diff = [r for r in models if r["answer"] == "different"]
    if diff:
        out.append("**Different**")
        for r in diff:
            out.append(f"- `{r['model']}` ({r.get('role', '')}): {r.get('reason', '')}")
            if r.get("input_tables"):
                rows = "\n\n".join(f"{t}:\n{v.rstrip()}" for t, v in r["input_tables"].items())
                body = (f"Input rows\n\n{_code(rows, 'csv')}\n\nOld result\n\n{_code(r.get('old_result') or '', 'csv')}"
                        f"\n\nNew result\n\n{_code(r.get('new_result') or '', 'csv')}")
                out.append(f"  <details><summary>Rows that show it</summary>\n\n{body}\n\n  </details>")
            if r.get("unit_test") and Path(r["unit_test"]).is_file():
                y = Path(r["unit_test"]).read_text(encoding="utf-8")
                if r.get("unit_test_types") == "inferred":
                    out.append("  Column types were inferred, not read from a catalog: run the test once on the base "
                               "before committing it.")
                out.append(f"  <details><summary>dbt unit test that fails on this edit (commit it next to the model)"
                           f"</summary>\n\n{_code(y, 'yaml', 6000)}\n\n  </details>")
            elif r.get("unit_test_skipped"):
                out.append(f"  No unit test: {r['unit_test_skipped']}")
        out.append("")
    unv = [r for r in models if r["answer"] == "unverified"]
    if unv:
        out.append("**Unverified** (no answer, not a pass)")
        out += [f"- `{r['model']}`: {r.get('reason', '')}" for r in unv]
        out.append("")
    same = [r for r in models if r["answer"] == "same"]
    if same:
        proved = [r["model"] for r in same if r.get("proved")]
        names = ", ".join(f"`{r['model']}`" for r in same)
        out.append(f"**Same**: {names}" + (f" (proved: {', '.join(proved)})" if proved else ""))
        out.append("")
    if res.get("not_checked"):
        out += ["Not checked: " + "; ".join(res["not_checked"]) + ".", ""]
    out += ["<details><summary>What the answers mean</summary>", "", *[f"- {m}" for m in MEANING], "", "</details>"]
    text = "\n".join(out)
    return text if len(text) <= limit else text[:limit] + "\n\n... (comment cut; the full result is in the job's artifact)"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="fixwitness dbt-check",
                                description="One command for a dbt pull request: same, different or unverified per model, "
                                            "with a dbt unit test for every model that gives different results.")
    p.add_argument("--project-dir", default=".", help="the dbt project folder (default: here)")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--base", default=None, help="git revision of the base (default HEAD); compiled in a temporary worktree")
    g.add_argument("--state", default=None, metavar="DIR", help="a saved target/ folder of the base (manifest.json, "
                                                                "catalog.json optional), e.g. production's")
    g.add_argument("--base-manifest", default=None, metavar="FILE", help="the base's compiled manifest.json")
    p.add_argument("--manifest", default=None, metavar="FILE", help="this project's compiled manifest.json (default: compile now)")
    p.add_argument("--compile-command", default="dbt compile", help="how to compile (default 'dbt compile'; "
                   "--target-path is added). Uses your profiles.yml, so it can reach your warehouse for compiling only")
    p.add_argument("--unit-tests", default=".fixwitness/unit_tests", metavar="DIR",
                   help="where to write dbt unit tests for different models (default .fixwitness/unit_tests; '' for none)")
    p.add_argument("--catalog", default=None, metavar="FILE", help="a catalog.json (dbt docs generate) with your real "
                   "column types, for both sides; --state DIR uses DIR/catalog.json when present")
    p.add_argument("--build-upstream", action="store_true", help="first `dbt run` the models the changed ones read, "
                   "so macros that read a table's columns find it. Writes to your profile's target: use a development "
                   "or throwaway one")
    p.add_argument("--no-column-types", action="store_true", help="do not run `dbt docs generate` to read the column "
                   "types of your sources and seeds")
    p.add_argument("--schema", default=None, help="optional CREATE TABLE file for the source tables")
    p.add_argument("--dialect", default=None, help="override the dialect (default: the manifest's adapter)")
    p.add_argument("--max-cases", type=int, default=200)
    p.add_argument("--seed", type=int, default=1337)
    p.add_argument("--planner", action="store_true", help="the input planner (off by default; experimental)")
    p.add_argument("--warehouse-rules", action="store_true", help="Snowflake/BigQuery: emulate the warehouse's NULL "
                   "ordering, zero divisor and SUM overflow rules instead of declining (off by default)")
    p.add_argument("--local", action="store_true", help="check every changed model as compiled, without inlining "
                   "upstream models")
    p.add_argument("--no-direct", action="store_true", help="do not check a model on its own when it gets no answer "
                   "with its upstream models inlined")
    p.add_argument("--postgres-url", default=None, metavar="URL", help="a Postgres project: run old and new on this "
                   "server as written (postgres://USER@HOST:PORT/DB, password from PGPASSWORD). Use a throwaway database")
    p.add_argument("--time-limit", type=float, default=DEFAULT_TIME_LIMIT, metavar="SECONDS",
                   help="stop checking after this long and report the answers reached; models not reached are "
                        f"unverified (default {int(DEFAULT_TIME_LIMIT)}, 0 = no limit)")
    p.add_argument("--comment", default=None, metavar="FILE", help="also write the pull-request comment (Markdown) here")
    p.add_argument("--json", action="store_true", dest="as_json", help="print the full result as JSON")
    p.add_argument("--fail-on", choices=("different", "unverified", "never"), default=None,
                   help="exit 1 on: different (default: 1 different, 2 unverified), unverified (1 on either), never (0)")
    a = p.parse_args(argv)
    schema_text = Path(a.schema).read_text(encoding="utf-8") if a.schema else None
    try:
        res = check(a.project_dir, base=a.base, state=a.state, base_manifest=a.base_manifest, manifest=a.manifest,
                    compile_cmd=a.compile_command, unit_tests=a.unit_tests or None, schema_text=schema_text,
                    dialect=a.dialect, max_cases=a.max_cases, seed=a.seed, planner=a.planner,
                    warehouse_rules=a.warehouse_rules, local=a.local, catalog=a.catalog,
                    postgres_url=a.postgres_url or os.environ.get("FIXWITNESS_POSTGRES_URL") or None,
                    direct=not a.no_direct, real_types=not a.no_column_types, build_upstream=a.build_upstream,
                    time_limit=a.time_limit)
    except CheckError as exc:
        print(f"fixwitness dbt-check: {exc}", file=sys.stderr)
        return 2
    if a.comment:
        Path(a.comment).parent.mkdir(parents=True, exist_ok=True)
        Path(a.comment).write_text(render_comment(res), encoding="utf-8")
    print(json.dumps(res, indent=2, default=repr) if a.as_json else render_text(res))
    ans = res["answer"]
    if a.fail_on == "never":
        return 0
    if a.fail_on == "unverified":
        return 0 if ans == "same" else 1
    if a.fail_on == "different":
        return 1 if ans == "different" else 0
    return CODES[ans]


if __name__ == "__main__":
    sys.exit(main())
