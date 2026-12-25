"""Warehouse-free dbt project impact via `dbt parse` + offline Jinja rendering."""

from __future__ import annotations

import copy
import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from fixwitness import dbtimpact, dbtrender

_SKIP_DIRS = {".git", "target", "logs"}


def _load_json_or_dict(obj: str | Path | dict[str, Any] | None) -> dict[str, Any] | None:
    if obj is None:
        return None
    if isinstance(obj, dict):
        return obj
    return json.loads(Path(obj).read_text(encoding="utf-8"))


def _read_yaml_safe(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        import yaml
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def detect_project_adapter(project_dir: str | Path | None, dialect: str | None = None) -> str | None:
    """Resolve adapter from explicit `dialect`, project's profiles.yml, or ~/.dbt/profiles.yml.

    Never reads the throwaway duckdb profile generated for `dbt parse`.
    """
    if dialect and dialect.strip():
        return dialect.strip().lower()
    if project_dir is None:
        return None
    proj = Path(project_dir)
    proj_cfg = _read_yaml_safe(proj / "dbt_project.yml")
    profile_name = proj_cfg.get("profile")

    candidates = [proj / "profiles.yml", Path.home() / ".dbt" / "profiles.yml"]
    for cfg_path in candidates:
        cfg = _read_yaml_safe(cfg_path)
        if not cfg:
            continue
        prof = cfg.get(profile_name) if profile_name else None
        if not isinstance(prof, dict):
            # Fallback to first profile dict if profile name wasn't explicitly matched
            for v in cfg.values():
                if isinstance(v, dict) and ("outputs" in v or "type" in v):
                    prof = v
                    break
        if isinstance(prof, dict):
            if isinstance(prof.get("type"), str) and prof["type"].strip():
                return prof["type"].strip().lower()
            outputs = prof.get("outputs")
            if isinstance(outputs, dict):
                target = prof.get("target")
                out = outputs.get(target) if isinstance(target, str) else None
                if not isinstance(out, dict):
                    out = next((v for v in outputs.values() if isinstance(v, dict)), None)
                if isinstance(out, dict) and isinstance(out.get("type"), str) and out["type"].strip():
                    return out["type"].strip().lower()
    return None


def merge_catalog(manifest: dict[str, Any], catalog: str | Path | dict[str, Any] | None) -> dict[str, Any]:
    """Merge catalog.json column types into manifest seeds/sources without overriding declared types."""
    cat = _load_json_or_dict(catalog)
    out = copy.deepcopy(manifest)
    if not cat:
        return out

    for section in ("nodes", "sources"):
        m_sec = out.get(section)
        c_sec = cat.get(section)
        if not isinstance(m_sec, dict) or not isinstance(c_sec, dict):
            continue
        for uid, c_entry in c_sec.items():
            if uid not in m_sec or not isinstance(c_entry, dict):
                continue
            m_entry = m_sec[uid]
            if not isinstance(m_entry, dict):
                continue
            if section == "nodes" and m_entry.get("resource_type") != "seed":
                continue
            m_cols = m_entry.setdefault("columns", {})
            c_cols = c_entry.get("columns")
            if not isinstance(m_cols, dict) or not isinstance(c_cols, dict):
                continue
            for cname, c_meta in c_cols.items():
                if not isinstance(c_meta, dict):
                    continue
                dtype = c_meta.get("type") if "type" in c_meta else c_meta.get("data_type")
                if not dtype or str(dtype).upper() == "UNKNOWN":
                    continue
                key = c_meta.get("name") or cname
                target_col = m_cols.get(key) or m_cols.get(cname)
                if isinstance(target_col, dict):
                    if not target_col.get("data_type"):
                        target_col["data_type"] = dtype
                else:
                    m_cols[key] = {"name": key, "data_type": dtype}
    return out


def _copy_project(src: Path, dst: Path) -> None:
    for item in src.iterdir():
        if item.name in _SKIP_DIRS:
            continue
        target = dst / item.name
        if item.is_dir():
            shutil.copytree(item, target, ignore=shutil.ignore_patterns(*_SKIP_DIRS))
        else:
            shutil.copy2(item, target)


def parse_project(project_dir: str | Path, timeout: int = 120) -> dict[str, Any]:
    """Run `dbt parse` in an isolated temp copy with a throwaway duckdb profiles.yml."""
    proj = Path(project_dir)
    proj_cfg = _read_yaml_safe(proj / "dbt_project.yml")
    profile_name = str(proj_cfg.get("profile") or "fixwitness_tmp")

    with tempfile.TemporaryDirectory(prefix="fixwitness_proj_") as tmp:
        tmp_path = Path(tmp)
        work_dir = tmp_path / "project"
        target_dir = tmp_path / "target"
        work_dir.mkdir(parents=True, exist_ok=True)
        _copy_project(proj, work_dir)

        profiles_yml = (
            f"{profile_name}:\n"
            f"  target: dev\n"
            f"  outputs:\n"
            f"    dev:\n"
            f"      type: duckdb\n"
            f"      path: ':memory:'\n"
        )
        (work_dir / "profiles.yml").write_text(profiles_yml, encoding="utf-8")

        packages_yml = work_dir / "packages.yml"
        dbt_packages = work_dir / "dbt_packages"
        if packages_yml.is_file() and not dbt_packages.exists():
            deps_cmd = ["dbt", "deps", "--project-dir", str(work_dir), "--profiles-dir", str(work_dir)]
            try:
                proc = subprocess.run(deps_cmd, capture_output=True, text=True, timeout=timeout, check=False)
            except FileNotFoundError as exc:
                raise dbtrender.RenderError("NO_DBT: dbt is not installed or not on PATH") from exc
            except subprocess.TimeoutExpired as exc:
                raise dbtrender.RenderError(f"DEPS_FAILED: dbt deps timed out after {timeout}s") from exc
            if proc.returncode != 0:
                tail = (proc.stderr or proc.stdout or "").strip()[-300:]
                raise dbtrender.RenderError(f"DEPS_FAILED: {tail}")

        parse_cmd = [
            "dbt", "parse",
            "--project-dir", str(work_dir),
            "--profiles-dir", str(work_dir),
            "--profile", profile_name,  # packages and library projects often have no `profile:` line
            "--target-path", str(target_dir),
        ]
        try:
            proc = subprocess.run(parse_cmd, capture_output=True, text=True, timeout=timeout, check=False)
        except FileNotFoundError as exc:
            raise dbtrender.RenderError("NO_DBT: dbt is not installed or not on PATH") from exc
        except subprocess.TimeoutExpired as exc:
            raise dbtrender.RenderError(f"PARSE_FAILED: dbt parse timed out after {timeout}s") from exc
        if proc.returncode != 0:
            tail = (proc.stderr or proc.stdout or "").strip()[-300:]
            raise dbtrender.RenderError(f"PARSE_FAILED: {tail}")

        manifest_file = target_dir / "manifest.json"
        if not manifest_file.is_file():
            raise dbtrender.RenderError("PARSE_FAILED: manifest.json not produced")
        return json.loads(manifest_file.read_text(encoding="utf-8"))


def _profile_target_info(project_dir: str | Path | None) -> dict[str, str] | None:
    """target.name / target.database / target.schema of the project's own profiles.yml, each only when it is a literal
    string. Templated values (env_var, Jinja) and missing keys stay unknown: nothing is invented."""
    if project_dir is None:
        return None
    proj = Path(project_dir)
    profile_name = _read_yaml_safe(proj / "dbt_project.yml").get("profile")
    cfg = _read_yaml_safe(proj / "profiles.yml")
    prof = cfg.get(profile_name) if profile_name else None
    if not isinstance(prof, dict):
        return None
    target = prof.get("target")
    outputs = prof.get("outputs")
    if not isinstance(target, str) or "{" in target or not isinstance(outputs, dict):
        return None
    out = outputs.get(target)
    if not isinstance(out, dict):
        return None
    info = {"name": target}
    for key in ("database", "schema"):
        val = out.get(key)
        if isinstance(val, str) and val.strip() and "{" not in val:
            info[key] = val
    return info


def _render_manifest_models(
    manifest: dict[str, Any],
    project_dir: Path | None,
    adapter: str,
    columns_by_relation: dict[str, list[dict[str, Any]]] | None = None,
    target_info: dict[str, str] | None = None,
) -> tuple[dict[str, Any], dict[str, str], list[str]]:
    rendered_manifest = copy.deepcopy(manifest)
    nodes = rendered_manifest.get("nodes")
    render_failed: dict[str, str] = {}
    rendered_names: list[str] = []
    if not isinstance(nodes, dict):
        return rendered_manifest, render_failed, rendered_names

    proj = dbtrender.Project(project_dir, manifest=rendered_manifest, adapter=adapter,
                             columns_by_relation=columns_by_relation, target_info=target_info)
    for uid, node in nodes.items():
        if not isinstance(node, dict) or node.get("resource_type") != "model":
            continue
        if node.get("language", "sql") != "sql":
            continue
        name = str(node.get("name") or uid)
        raw_code = node.get("raw_code")
        if raw_code is None:
            if node.get("compiled_code") is not None:
                rendered_names.append(name)
                continue
            raw_code = ""
        try:
            compiled = dbtrender.render_model(raw_code, proj, model_name=name)
            node["compiled_code"] = compiled
            rendered_names.append(name)
        except Exception as exc:
            reason = str(exc)
            render_failed[name] = reason
            digest = hashlib.sha256(raw_code.encode("utf-8")).hexdigest()[:16]
            node["compiled_code"] = f"/* RENDER_FAILED sha256={digest} */ SELECT NULL"
    return rendered_manifest, render_failed, rendered_names


def _declared_columns(schema_text: str | None, adapter: str) -> dict[str, list[dict[str, Any]]] | None:
    """{table: [{name, data_type}]} from the user's schema (same format as --schema); None when absent or unreadable
    (dbtimpact reports an unreadable schema itself)."""
    if not schema_text or not schema_text.strip():
        return None
    try:
        from fixwitness import sqlequiv
        parsed = sqlequiv.parse_schema(schema_text, adapter)
    except Exception:
        return None
    return {t: [{"name": c, "data_type": k} for c, k in cols.items()] for t, cols in parsed.items()} or None


def dbt_impact_projects(
    old_project: str | Path | None = None,
    new_project: str | Path | None = None,
    old_manifest: str | Path | dict[str, Any] | None = None,
    new_manifest: str | Path | dict[str, Any] | None = None,
    *,
    dialect: str | None = None,
    old_catalog: str | Path | dict[str, Any] | None = None,
    new_catalog: str | Path | dict[str, Any] | None = None,
    schema_text: str | None = None,
    max_cases: int = 200,
    seed: int = 1337,
    out_dir: str | None = None,
    postgres_url: str | None = None,
    warehouse_rules: bool = False,
    schema_file: str | Path | None = None,
    planner: bool = False,
    require_coverage: bool = False,
    model_timeout: float | None = None,
    target_info: dict[str, str] | None = None,
) -> dict[str, Any]:
    if schema_file is not None and not (schema_text and schema_text.strip()):
        schema_text = Path(schema_file).read_text(encoding="utf-8")
    adapter = detect_project_adapter(old_project, dialect) or detect_project_adapter(new_project, None)
    if not adapter:
        return {
            "status": "UNVERIFIED",
            "reason_code": "ADAPTER_UNKNOWN",
            "reason": "could not determine adapter from --dialect, profiles.yml, or ~/.dbt/profiles.yml",
            "models": [],
            "render": {"models": [], "render_failed": [], "adapter": None},
        }

    try:
        m0 = _load_json_or_dict(old_manifest) if old_manifest is not None else parse_project(Path(old_project))  # type: ignore[arg-type]
        m1 = _load_json_or_dict(new_manifest) if new_manifest is not None else parse_project(Path(new_project))  # type: ignore[arg-type]
    except dbtrender.RenderError as exc:
        msg = str(exc)
        code = "NO_DBT" if msg.startswith("NO_DBT") else ("DEPS_FAILED" if msg.startswith("DEPS_FAILED") else "PARSE_FAILED")
        return {
            "status": "UNVERIFIED",
            "reason_code": code,
            "reason": msg,
            "models": [],
            "render": {"models": [], "render_failed": [], "adapter": adapter},
        }

    m0 = merge_catalog(m0, old_catalog)
    m1 = merge_catalog(m1, new_catalog)

    declared_cols = _declared_columns(schema_text, adapter)
    t0 = target_info if target_info is not None else _profile_target_info(old_project)
    t1 = target_info if target_info is not None else _profile_target_info(new_project)
    r0, fail0, names0 = _render_manifest_models(m0, Path(old_project) if old_project else None, adapter, declared_cols, t0)
    r1, fail1, names1 = _render_manifest_models(m1, Path(new_project) if new_project else None, adapter, declared_cols, t1)

    combined_failed: dict[str, str] = {**fail0, **fail1}
    result = dbtimpact.dbt_impact(
        r0,
        r1,
        schema_text=schema_text,
        dialect=adapter,
        max_cases=max_cases,
        seed=seed,
        out_dir=out_dir,
        old_project=old_project,
        new_project=new_project,
        render_failed=combined_failed or None,
        postgres_url=postgres_url,
        warehouse_rules=warehouse_rules,
        planner=planner,
        require_coverage=require_coverage,
        model_timeout=model_timeout,
    )
    result["render"] = {
        "models": sorted(set(names0) | set(names1)),
        "render_failed": sorted(combined_failed.keys()),
        "adapter": adapter,
    }
    return result
