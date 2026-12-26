"""dbt-check: compare the query an incremental run would execute, not only the full-refresh one.

`dbt compile` renders `is_incremental()` as false unless the table is already built, so an edit inside that branch
never reaches the comparison. Here both versions are compiled once more with `is_incremental()` forced on, in a
temporary copy of the project, and the model's own table (`{{ this }}`) becomes one more generated input.

This only ever adds information: a model whose incremental query gives different rows becomes DIFFERS; anything else
stays UNVERIFIED with what was compared. It never turns an answer into SAME, because generated rows need not reach the
boundary an incremental filter turns on, and how the rows are merged into the table is not run.
"""
from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path

from fixwitness.notcompiled import _SETTINGS, _by_name, _macros, _norm, _source

MACRO_FILE = "zz_fixwitness_is_incremental.sql"
MACRO = """{% macro is_incremental() %}
  {{ return(execute and model.config.materialized == 'incremental') }}
{% endmacro %}
"""
SUFFIX = "__existing"


def targets(raw0: dict, raw1: dict) -> list[str]:
    """Models that are incremental on both sides, with the same incremental settings, whose source or macros changed."""
    old, new = _by_name(raw0, "model"), _by_name(raw1, "model")
    out = []
    for name in sorted(set(old) & set(new)):
        a, b = old[name][1], new[name][1]
        ca, cb = a.get("config") or {}, b.get("config") or {}
        if ca.get("materialized") != "incremental" or cb.get("materialized") != "incremental":
            continue
        if any(ca.get(k) != cb.get(k) for k in _SETTINGS):
            continue
        if _norm(_source(a)) != _norm(_source(b)) or _macros(raw0, a) != _macros(raw1, b):
            out.append(name)
    return out


def copy_project(project: Path, dest: Path) -> Path:
    """A copy of the project's repository with the is_incremental() override added to the copy; returns the project
    folder in it. The whole repository, so that `local: ../` packages still resolve; links are kept as links."""
    project = project.resolve()
    root = next((p for p in (project, *project.parents) if (p / ".git").exists()), project)
    shutil.copytree(root, dest, symlinks=True,
                    ignore=shutil.ignore_patterns("target", "logs", ".git", ".fixwitness", "node_modules", ".venv"))
    copied = dest / project.relative_to(root)
    macro_dir = "macros"
    try:
        import yaml  # dbt depends on it
        paths = (yaml.safe_load((copied / "dbt_project.yml").read_text(encoding="utf-8")) or {}).get("macro-paths")
        macro_dir = paths[0] if paths else macro_dir
    except (ImportError, OSError, ValueError):
        pass
    (copied / macro_dir).mkdir(parents=True, exist_ok=True)
    (copied / macro_dir / MACRO_FILE).write_text(MACRO, encoding="utf-8")
    return copied


def _column_types(manifest: dict, catalog: dict, uid: str, node: dict) -> dict:
    """Columns of the model's own table: as built (catalog), as declared, else typed like the same-named column of a
    table the model reads."""
    out: dict[str, str] = {}

    def take(cols, key: str) -> None:
        for name, col in (cols or {}).items():
            if (col or {}).get(key):
                out.setdefault(name.lower(), col[key])

    def read(node_id: str) -> None:
        for kind in ("nodes", "sources"):
            take(((catalog.get(kind) or {}).get(node_id) or {}).get("columns"), "type")
            take(((manifest.get(kind) or {}).get(node_id) or {}).get("columns"), "data_type")

    read(uid)
    for parent in (node.get("depends_on") or {}).get("nodes") or []:
        read(parent)
    return {name: {"name": name, "data_type": kind} for name, kind in out.items()}


def splice(primary: dict, incremental: dict, names: list[str], catalog: dict | None = None) -> tuple[dict, list[str]]:
    """`primary` with each named model's SQL replaced by its incremental query, the model's own table made a source.
    Returns (manifest, names that have an incremental query)."""
    out = dict(primary, nodes=copy.deepcopy(primary.get("nodes") or {}), sources=dict(primary.get("sources") or {}))
    mine, forced = _by_name(out, "model"), _by_name(incremental, "model")
    done = []
    for name in names:
        if name not in mine or name not in forced:
            continue
        uid, node = mine[name]
        sql = forced[name][1].get("compiled_code") or forced[name][1].get("compiled_sql")
        this = forced[name][1].get("relation_name")
        if not sql or not this:
            continue
        table = name + SUFFIX
        quote = this[-1] if this[-1] in '"`' else ""
        head, _, _ = this.rstrip('"`').rpartition(name)
        existing = f"{head}{table}{quote}" if head else table
        sid = f"source.fixwitness.existing.{table}"
        out["sources"][sid] = {"resource_type": "source", "source_name": "existing", "name": table,
                               "identifier": table, "relation_name": existing,
                               "columns": _column_types(primary, catalog or {}, uid, node)}
        node["compiled_code"] = sql.replace(this, existing)
        node.pop("compiled_sql", None)
        depends = node.setdefault("depends_on", {})
        depends["nodes"] = list(depends.get("nodes") or []) + [sid]
        done.append(name)
    return out, done


def add_incremental(result: dict, compared: dict, identical: list[str], names: list[str]) -> None:
    """Fold the comparison of the incremental queries into dbt-check's result (in place)."""
    by_model = {r.get("model"): r for r in compared.get("models") or []}
    for row in result.get("models") or []:
        name = row.get("model")
        if name not in names or row.get("status") != "UNVERIFIED":
            continue
        inc = by_model.get(name)
        before = row.get("reason") or ""
        if name in identical:
            note = "the incremental query was compiled too and is the same in both versions"
        elif inc and inc.get("status") == "DIFFERS":
            for key in ("input_tables", "old_result", "new_result", "inputs", "inputs_source", "schema_notes",
                        "engine", "engine_note"):
                if key in inc:
                    row[key] = inc[key]
            row.pop("reason_code", None)
            row["status"] = "DIFFERS"
            row["checked"] = "incremental"
            row["reason"] = (f"incremental run: the query returns different rows ({inc.get('reason', '')}). "
                             f"'{name}{SUFFIX}' stands for the table already built; its rows are generated, and how "
                             "the run merges the new rows into it was not run")
            row["unit_test_skipped"] = "no unit test is written for an incremental run yet"
            continue
        elif inc and inc.get("status") == "SAME":
            note = ("the incremental query was compared too and no difference was found on generated rows "
                    "(not proof: the rows may not reach the incremental boundary)")
        else:
            why = (inc or {}).get("reason") or "no answer"
            note = f"the incremental query could not be compared: {why}"
        row["reason"] = f"{before}; {note}" if before else note
    statuses = {r.get("status") for r in result.get("models") or []}
    if "DIFFERS" in statuses:
        result["status"] = "DIFFERS"
        result.pop("reason", None)
        result.pop("reason_code", None)


def check_incremental(result: dict, project: Path, base: Path, old_m: Path, new_m: Path, tdp: Path, compile_fn,
                      impact_fn, catalog: Path | None = None) -> None:
    """Compile the incremental queries of both versions and compare them. Any failure leaves the result unverified
    and says why; it never raises."""
    try:
        raw0, raw1 = (json.loads(p.read_text(encoding="utf-8")) for p in (old_m, new_m))
        waiting = {r.get("model") for r in result.get("models") or [] if r.get("status") == "UNVERIFIED"}
        names = [n for n in targets(raw0, raw1) if n in waiting]
        if not names:
            return
        spliced = []
        for side, src, primary in (("old", base, raw0), ("new", project, raw1)):
            copied = copy_project(src, tdp / f"inc_{side}_project")
            m = compile_fn(copied, tdp / f"inc_{side}", names)
            built = json.loads(catalog.read_text(encoding="utf-8")) if catalog and catalog.is_file() else {}
            manifest, done = splice(primary, json.loads(m.read_text(encoding="utf-8")), names, built)
            names = done
            spliced.append(manifest)
        if not names:
            return
        sql = [{n: node.get("compiled_code") for n, (_, node) in _by_name(s, "model").items()} for s in spliced]
        identical = [n for n in names if _norm(sql[0][n] or "") == _norm(sql[1][n] or "")]
        paths = []
        for side, manifest in zip(("old", "new"), spliced):
            paths.append(tdp / f"inc_{side}.json")
            paths[-1].write_text(json.dumps(manifest), encoding="utf-8")
        compared = impact_fn(*paths) if len(identical) < len(names) else {}
        add_incremental(result, compared, identical, names)
    except Exception as exc:  # an extra check: whatever goes wrong, the unverified answer stands and says why
        for row in result.get("models") or []:
            if row.get("status") == "UNVERIFIED" and "is_incremental" in (row.get("reason") or ""):
                row["reason"] += f"; the incremental query could not be compared: {str(exc)[:300]}"
