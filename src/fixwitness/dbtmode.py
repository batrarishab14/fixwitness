"""dbt projects with no setup: dbt itself renders the models, fixwitness runs them on generated data.

1. Compile. For each version of the project, fixwitness runs `dbt seed`, `dbt run` and
   `dbt compile` with the dbt-duckdb adapter in a private DuckDB file, so macros, packages,
   `var()` and `is_incremental()` are rendered by dbt itself, for DuckDB, and macros that read a
   model's columns (dbt_utils.star, adapter.get_columns_in_relation) see the real columns. Or it
   reads the manifest.json files your CI already produced (`--manifest`, `--base-manifest`),
   compiled for your warehouse, and translates them with sqlglot.
   A dbt package is compiled through its integration-test project (integration_tests/, which
   installs the package from ../ and holds the seeds), and when the sources point at the seeds
   through a schema variable, the private target schema is set to that schema.
2. Read the manifest: every SQL model's compiled code, the dependency graph, the seeds and the
   sources. Relation names such as "memory"."main"."stg_orders" become the bare table name.
3. Find what changed: the models whose compiled SQL differs. The models compared are the final
   models downstream of a change (no other model reads them), so a staging change is judged by
   what it does to the marts.
4. Tables: the seeds, and a sample for each source (found by name in the project's data folders,
   or given with --table).
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import uuid
from dataclasses import dataclass, field
from pathlib import Path

SEED_ROWS = 200      # seeds are samples: the first rows are enough, and keep every case small
ORDER_FILE = "fixwitness_order.txt"
RUN_RENDERED_KEY = "fixwitness_rendered_by"  # on a manifest node whose compiled SQL came from `dbt run`
SEED_TYPES_FILE = "fixwitness_seed_types.json"  # beside manifest.json: the column types dbt gave each seed
DEPS_FILE = "fixwitness_deps.json"    # each model's models, from dbt's graph: only what an output needs runs


class DbtError(Exception):
    pass


@dataclass
class Graph:
    adapter: str
    models: dict[str, str] = field(default_factory=dict)          # name -> compiled SQL
    depends: dict[str, set[str]] = field(default_factory=dict)    # model -> models it reads
    relations: dict[str, str] = field(default_factory=dict)       # relation name -> bare table name
    seeds: dict[str, Path] = field(default_factory=dict)          # seed name -> CSV file
    sources: dict[str, tuple[str, str]] = field(default_factory=dict)  # table name -> (source, table)
    skipped: list[str] = field(default_factory=list)
    # the same models by name: (file path, names of the models it reads), so a change to one is never passed over
    skipped_models: dict[str, tuple[str, set[str]]] = field(default_factory=dict)
    paths: dict[str, str] = field(default_factory=dict)            # model -> its file in the project
    # The project's own dbt tests, as rules on the input tables: {"table", "columns", "test", "values",
    # "from"}. A generated input that breaks one is reviewed instead of failed: the project says such
    # data does not occur.
    contracts: list[dict] = field(default_factory=list)
    # Models that branch on the dbt command (flags.WHICH) and whose SQL is the one `dbt run` rendered (see
    # RUN_RENDERED_KEY), so it is the SQL a real run builds rather than the `dbt compile` rendering.
    run_rendered: set[str] = field(default_factory=set)


def find_project(path: Path, stop: Path) -> Path | None:
    """The folder holding dbt_project.yml at or above path (not above stop)."""
    cur = path if path.is_dir() else path.parent
    stop = stop.resolve()
    while True:
        if (cur / "dbt_project.yml").is_file():
            return cur
        if cur.resolve() == stop or cur.parent == cur:
            return None
        cur = cur.parent


def project_settings(project: Path) -> dict:
    text = (project / "dbt_project.yml").read_text(encoding="utf-8")
    try:
        import yaml
        data = yaml.safe_load(text) or {}
    except Exception:  # no PyYAML: the two keys needed are simple
        data = {}
        for key in ("name", "profile"):
            m = re.search(rf"^{key}\s*:\s*['\"]?([\w-]+)", text, re.M)
            if m:
                data[key] = m.group(1)
    return data


ADAPTER_PIP = {"duckdb": "dbt-duckdb", "postgres": "dbt-postgres", "snowflake": "dbt-snowflake",
               "bigquery": "dbt-bigquery"}


def dbt_exe() -> str | None:
    """The dbt command: on PATH, else the one installed next to this Python. The second case is a virtual
    environment that was not activated (`.venv/bin/fixwitness check`), where `dbt` is not on PATH."""
    found = shutil.which("dbt")
    if found:
        return found
    sibling = Path(sys.executable).parent / ("dbt.exe" if os.name == "nt" else "dbt")
    return str(sibling) if sibling.is_file() else None


def dbt_available(adapter: str = "duckdb") -> bool:
    try:
        found = importlib.util.find_spec(f"dbt.adapters.{adapter}") is not None
    except ModuleNotFoundError:
        found = False
    return dbt_exe() is not None and found


def _has_seeds(project: Path) -> bool:
    paths = project_settings(project).get("seed-paths") or ["seeds"]
    return any((project / p).is_dir() and any((project / p).rglob("*.csv")) for p in paths)


def runnable_project(project: Path) -> Path:
    """The project to compile for a change to `project`: itself, or, for a dbt package with no seeds
    of its own, the integration-test project inside it that installs it from a local path."""
    if _has_seeds(project):
        return project
    for child in sorted(project.iterdir()) if project.is_dir() else []:
        if not child.is_dir() or child.name.startswith((".", "dbt_packages", "target")):
            continue
        if not (child / "dbt_project.yml").is_file() or not _has_seeds(child):
            continue
        for name in ("packages.yml", "dependencies.yml"):
            f = child / name
            if f.is_file() and re.search(r"^\s*-?\s*local\s*:\s*['\"]?\.\.[/\\]?['\"]?\s*$",
                                         f.read_text(encoding="utf-8"), re.M):
                return child
    return project


_ANSI = re.compile(r"\x1b\[[0-9;]*m")
_CLOCK = re.compile(r"^\d{2}:\d{2}:\d{2}(\.\d+)?\s+")


def _clean(line: str) -> str:
    return _CLOCK.sub("", _ANSI.sub("", line)).rstrip()


def error_lines(output: str, limit: int = 4) -> list[str]:
    """dbt's own explanation of a failure: what follows "Completed with N errors" (the summary dbt
    prints at the end), else the first error line and the lines after it."""
    lines = [_clean(l) for l in output.splitlines()]
    lines = [l for l in lines if l.strip()]
    for i, l in enumerate(lines):
        if re.search(r"Completed with \d+ errors?", l):
            after = [x.strip() for x in lines[i + 1:] if not x.lstrip().startswith("Done.")]
            if after:
                return after[:limit]
    for i, l in enumerate(lines):
        if re.search(r"\b(Error|error|ERROR|Failure|exception)\b", l) and "ERROR=" not in l \
                and not l.lstrip().startswith(("Finished running", "Done.")):
            return [x.strip() for x in lines[i:i + limit]]
    return [x.strip() for x in lines[-limit:]]


_NETWORK_DOWN = re.compile(r"ConnectionError|Max retries exceeded|Name or service not known|Temporary failure in name resolution|ProxyError")


def _run(args: list[str], project: Path, env: dict, timeout: int) -> None:
    try:
        proc = subprocess.run(args, cwd=project, env=env, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise DbtError(f"`{' '.join(args[:2])}` took longer than {timeout}s") from None
    if proc.returncode != 0:
        out = proc.stdout + proc.stderr
        if args[1:2] == ["deps"] and _NETWORK_DOWN.search(out):
            raise DbtError(f"`dbt deps` could not download the packages of {project.name}: no network, or the "
                           "package hub (hub.getdbt.com) is blocked from this machine. Allow that host. Run `dbt deps` "
                           "in your own project folder on a machine that can reach it, and check there.")
        lines = [_clean(l) for l in out.strip().splitlines()]
        if any(l.startswith("Traceback (most recent call last)") for l in lines):
            # a Python stack trace is noise to the reader: keep dbt's own lines and the final exception line
            lines = [l for l in lines if l and not l.startswith(("  ", "Traceback"))][-6:]
            out = "\n".join(lines)
        why = " / ".join(error_lines(out)) or f"exit code {proc.returncode}"
        tail = "\n".join(lines[-30:])
        raise DbtError(f"`{' '.join(args[:2])}` failed in {project.name}: {why}\n{tail}")


def _profile(path: Path, name: str, db: Path, schema: str) -> None:
    # The target is named after the adapter, as dbt packages' own CI names it: their configs test
    # target.name ("{{ 'varchar' if target.name == 'postgres' else 'string' }}") as well as target.type.
    path.write_text(
        f"{name}:\n  target: duckdb\n  outputs:\n    duckdb:\n      type: duckdb\n"
        f"      path: {json.dumps(str(db))}\n      schema: {json.dumps(schema)}\n      threads: 1\n",
        encoding="utf-8")


def _warehouse_profile(path: Path, name: str, url: str, schema: str) -> str:
    """A dbt profile for your warehouse, with a private schema. Secrets come from the environment
    variables the drivers read (never from the URL, which is recorded in the proof)."""
    from fixwitness.warehouse import parse_url
    i = parse_url(url)
    k, q = i["kind"], i["query"]
    env = lambda var: "\"{{ env_var('" + var + "', '') }}\""  # noqa: E731
    if k == "postgres":
        lines = ["type: postgres", f"host: {json.dumps(i['host'] or 'localhost')}", f"port: {i['port'] or 5432}",
                 f"user: {json.dumps(i['user'] or '')}", f"password: {env('PGPASSWORD')}",
                 f"dbname: {json.dumps(i['path'] or 'postgres')}", f"schema: {json.dumps(schema)}", "threads: 4"]
    elif k == "snowflake":
        lines = ["type: snowflake", f"account: {json.dumps(i['host'] or '')}", f"user: {json.dumps(i['user'] or '')}",
                 f"database: {json.dumps(i['path'] or '')}", f"warehouse: {json.dumps(q.get('warehouse') or '')}",
                 f"schema: {json.dumps(schema)}", "threads: 4"]
        if q.get("role"):
            lines.append(f"role: {json.dumps(q['role'])}")
        if os.environ.get("SNOWFLAKE_PRIVATE_KEY_PATH"):
            lines += [f"private_key_path: {env('SNOWFLAKE_PRIVATE_KEY_PATH')}",
                      f"private_key_passphrase: {env('SNOWFLAKE_PRIVATE_KEY_PASSPHRASE')}"]
        elif os.environ.get("SNOWFLAKE_AUTHENTICATOR"):
            lines.append(f"authenticator: {env('SNOWFLAKE_AUTHENTICATOR')}")
        else:
            lines.append(f"password: {env('SNOWFLAKE_PASSWORD')}")
    else:
        keyfile = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
        lines = ["type: bigquery", f"method: {'service-account' if keyfile else 'oauth'}",
                 f"project: {json.dumps(i['host'] or os.environ.get('GOOGLE_CLOUD_PROJECT', ''))}",
                 f"dataset: {json.dumps(schema)}", "threads: 4"]
        if keyfile:
            lines.append(f"keyfile: {env('GOOGLE_APPLICATION_CREDENTIALS')}")
        if q.get("location"):
            lines.append(f"location: {json.dumps(q['location'])}")
    body = "".join(f"      {l}\n" for l in lines)
    path.write_text(f"{name}:\n  target: {k}\n  outputs:\n    {k}:\n{body}", encoding="utf-8")
    return k


def schema_variables(project: Path, schema: str) -> list[str]:
    """The variables that set the schema the sources read: in dbt_project.yml
    (zendesk_schema: zendesk_integration_tests; several may hold it), or, when the project sets
    none, the variable whose default is that schema in an installed package
    (var('klaviyo_schema', 'klaviyo')). A private schema can then be put in their place."""
    text = (project / "dbt_project.yml").read_text(encoding="utf-8")
    hits = re.findall(rf"^\s*([A-Za-z_][\w]*)\s*:\s*['\"]?{re.escape(schema)}['\"]?\s*(?:#.*)?$", text, re.M)
    hits = sorted({h for h in hits if h not in ("schema", "+schema", "name", "profile")})
    if hits:
        return hits
    pattern = re.compile(rf"var\(\s*['\"]([A-Za-z_]\w*)['\"]\s*,\s*['\"]{re.escape(schema)}['\"]\s*\)")
    roots = [project / "dbt_packages", project / "models"]
    if (project.parent / "dbt_project.yml").is_file():  # a package's integration tests install ../
        roots += [project.parent / "models", project.parent / "macros"]
    found: set[str] = set()
    for root in roots:
        for f in (root.rglob("*") if root.is_dir() else []):
            if f.suffix in (".yml", ".yaml", ".sql") and f.is_file():
                try:
                    found |= set(pattern.findall(f.read_text(encoding="utf-8", errors="ignore")))
                except OSError:
                    pass
    return sorted(found)


def source_schema(manifest: Path) -> str | None:
    """The one schema that the sources reading seeds point at (a package's integration tests set it
    with a variable), when it is not the default; None otherwise."""
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    seeds = set()
    for n in (data.get("nodes") or {}).values():
        if n.get("resource_type") == "seed":
            seeds |= {n.get("alias") or n["name"], n["name"]}
    schemas = {src.get("schema") for src in (data.get("sources") or {}).values()
               if (src.get("identifier") or src.get("name")) in seeds and src.get("schema")}
    return schemas.pop() if len(schemas) == 1 and schemas != {"main"} else None


PRIVATE_SCHEMA = "fw_compiled"  # how the private schema is named in compiled SQL kept by fixwitness
CACHE_ENV = "FIXWITNESS_CACHE_DIR"     # where compiled manifests are kept; "off" turns the cache off
_SKIP_DIRS = {".git", "target", "logs", "dbt_packages", "dbt_modules", "__pycache__", ".venv", "venv",
              "node_modules", ".fixwitness"}


def cache_dir() -> Path | None:
    where = os.environ.get(CACHE_ENV)
    if where and where.lower() in ("off", "0", "no", "false"):
        return None
    base = Path(where) if where else Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "fixwitness"
    return base / "dbt"


def tree_key(tree: Path, project: Path, warehouse: str | None, enable: dict | None = None) -> str:
    """What a compile depends on: every file of the tree (the project and the package it installs
    from ../), the project's place in it, the adapter, the warehouse and the dbt version."""
    import hashlib
    from importlib.metadata import PackageNotFoundError, version
    h = hashlib.sha256()
    for path in sorted(tree.rglob("*")):
        rel = path.relative_to(tree)
        if any(part in _SKIP_DIRS for part in rel.parts) or not path.is_file():
            continue
        h.update(rel.as_posix().encode() + b"\0")
        h.update(hashlib.sha256(path.read_bytes()).digest())
    try:
        dbt_version = version("dbt-core")
    except PackageNotFoundError:
        dbt_version = "?"
    h.update(b"\0run-render-1")  # manifests from before flags.WHICH models took their `dbt run` SQL
    h.update(f"\0{project.relative_to(tree).as_posix()}\0{warehouse or 'duckdb'}\0{dbt_version}\0{json.dumps(enable or {}, sort_keys=True)}".encode())
    for name in sorted(os.environ):  # env_var() in the project can read these (only their hash is kept)
        if name.startswith("DBT_") and name not in ("DBT_PROFILES_DIR", "DBT_TARGET_PATH", "DBT_LOG_PATH"):
            h.update(f"\0{name}={os.environ[name]}".encode())
    return h.hexdigest()[:32]


_CONFIG = re.compile(r"\{\{-?\s*config\s*\(.*?\)\s*-?\}\}", re.S)
_ENABLED = re.compile(r"\benabled\s*=\s*([^\n]*)")
_FLAG = re.compile(r"""var\(\s*['"]([A-Za-z0-9_]+)['"]\s*(?:,\s*(?:false|False)\s*)?\)""")


def gated_vars(tree0: Path, tree1: Path) -> dict:
    """Variables that switch on the models the change edited: a model written `config(enabled=var('x',
    False))` is not in the manifest unless x is true, so a fix to it would compile to nothing. The
    variables read in the `enabled` of every model file that differs between the two trees are set true."""
    out: dict = {}
    for a in sorted(tree1.rglob("*.sql")):
        rel = a.relative_to(tree1)
        if any(part in _SKIP_DIRS for part in rel.parts) or {"tests", "integration_tests", "analyses"} & set(rel.parts):
            continue
        b = tree0 / rel
        try:
            new = a.read_text(encoding="utf-8", errors="replace")
            old = b.read_text(encoding="utf-8", errors="replace") if b.is_file() else None
        except OSError:
            continue
        if old == new:
            continue
        for text in (new, old or ""):
            block = _CONFIG.search(text[:3000])  # only the model's own config(...) call
            m = _ENABLED.search(block.group(0)) if block else None
            if m:
                expr = m.group(1)
                # only plain on/off switches: var('x') or var('x', false), not a list or a comparison
                if not any(tok in expr for tok in ("!=", "==", "[", "{", " not ", "<", ">")):
                    for name in _FLAG.findall(expr):
                        out[name] = True
    return out


_ENV_VAR_CALL = re.compile(r"""env_var\(\s*(['"])([A-Za-z_][A-Za-z0-9_]*)\1\s*(,|\))""")
LENIENT_PLACEHOLDER = "fixwitness_placeholder"


def env_placeholders(project: Path, env: dict) -> dict[str, str]:
    """--lenient-dbt: env_var('NAME') calls with no default in the project's files whose NAME is not set:
    {NAME: placeholder}, for the dbt subprocess only (dbt stops parsing on such a call)."""
    files = [project / "dbt_project.yml", project / "profiles.yml", project / "packages.yml"]
    for sub in ("models", "macros", "seeds", "snapshots"):
        if (project / sub).is_dir():
            files += [f for f in (project / sub).rglob("*") if f.suffix in (".sql", ".yml", ".yaml")]
    out: dict[str, str] = {}
    for f in files:
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for _, name, after in _ENV_VAR_CALL.findall(text):
            if after == ")" and name not in env:
                out[name] = LENIENT_PLACEHOLDER
    return out


def duckdb_type(value: str, dialects: tuple[str, ...] = ("snowflake", "bigquery")) -> str | None:
    """A warehouse column type written for another adapter, as DuckDB names it; None when sqlglot can't read it."""
    try:
        from sqlglot import exp
    except ImportError:
        return None
    for d in dialects:
        try:
            return exp.DataType.build(value, dialect=d).sql("duckdb")
        except Exception:
            continue
    return None


def _duckdb_knows(type_text: str) -> bool:
    """True when DuckDB itself accepts the type as written (then it is left alone)."""
    try:
        import duckdb
    except ImportError:
        return False
    if not re.fullmatch(r"[A-Za-z0-9_ (),]+", type_text):
        return False
    try:
        duckdb.connect().execute(f"select cast(null as {type_text})")
        return True
    except Exception:
        return False


def translate_seed_types(project: Path) -> list[str]:
    """--lenient-dbt, in fixwitness's own copy of a project: column_types of seeds written for a warehouse
    (timestamp_ntz, number(38,0) ...) rewritten as DuckDB types. Returns "old -> new" for each change."""
    import yaml
    files = [project / "dbt_project.yml"] + [f for d in ("seeds", "data") if (project / d).is_dir()
                                              for f in (project / d).rglob("*") if f.suffix in (".yml", ".yaml")]
    changes: dict[str, str] = {}

    def walk(node) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                if str(k).lstrip("+") == "column_types" and isinstance(v, dict):
                    for t in v.values():
                        if isinstance(t, str) and "{" not in t:
                            new = duckdb_type(t)
                            if new and new.lower() != t.strip().lower() and not _duckdb_knows(t):
                                changes[t] = new
                else:
                    walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    for f in files:
        try:
            walk(yaml.safe_load(f.read_text(encoding="utf-8")))
        except Exception:
            continue
    if not changes:
        return []
    for f in files:
        try:
            text = f.read_text(encoding="utf-8")
        except OSError:
            continue
        new_text = text
        for old, new in changes.items():
            new_text = re.sub(r"(:\s*['\"]?)" + re.escape(old) + r"(['\"]?\s*(?:#.*)?$)",
                              lambda m: m.group(1) + new + m.group(2), new_text, flags=re.M)
        if new_text != text:
            f.write_text(new_text, encoding="utf-8")
    return [f"{o} -> {n}" for o, n in sorted(changes.items())]


def quote_seed_columns(project: Path) -> None:
    """In fixwitness's own copy of a project: load seeds with quoted column names, so a column called `end` or
    `order` (fine on the warehouse the package is written for) is not a DuckDB syntax error. DuckDB matches
    identifiers without regard to case even when quoted, so the models read the columns as before."""
    import yaml
    f = project / "dbt_project.yml"
    cfg = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
    seeds = cfg.get("seeds") or {}
    seeds["+quote_columns"] = True
    cfg["seeds"] = seeds
    f.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")


def _seed_again(error: Exception, dbt: str, common: list[str], project: Path, env: dict, timeout: int,
                lenient: bool, notes: list[str] | None) -> None:
    """`dbt seed` failed in a private DuckDB copy: repair what is known and seed again, or raise the error."""
    done: set[str] = set()
    while True:
        text = str(error)
        if "quoting" not in done and "Parser Error: syntax error at or near" in text:
            done.add("quoting")
            quote_seed_columns(project)
            note = ("dbt: seed column names quoted in fixwitness's copy of " + project.name
                    + " (one is a reserved word in DuckDB)")
        elif "types" not in done and lenient and "Type with name" in text and "does not exist" in text \
                and (translated := translate_seed_types(project)):
            done.add("types")
            note = ("dbt: seed column types translated to DuckDB in fixwitness's copy of the project: "
                    + ", ".join(translated))
        else:
            raise error
        try:
            _run([dbt, "seed", "--full-refresh", *common], project, dict(env, DBT_PARTIAL_PARSE="false"), timeout)
        except DbtError as again:
            error = again
            continue
        if notes is not None:
            notes.append(note)
        return


def compile_cached(tree: Path, project: Path, out: Path, notes: list[str] | None = None,
                   warehouse: str | None = None, timeout: int = 900, enable: dict | None = None,
                   lenient: bool = False) -> Path:
    """compile_project, reusing the manifest of an identical earlier compile (same files, adapter,
    warehouse and dbt version), so checking again after a small change rebuilds only what changed."""
    root = cache_dir()
    key = tree_key(tree, project, warehouse, enable) if root is not None else None
    if key is not None and lenient:   # --lenient-dbt can change the manifest (placeholders, translated seed types)
        import hashlib
        key = hashlib.sha256((key + "\0lenient-1").encode()).hexdigest()[:32]
    hit = root / key if root is not None else None
    if hit is not None and (hit / "manifest.json").is_file():
        (out / "target").mkdir(parents=True, exist_ok=True)
        for f in hit.iterdir():
            shutil.copy2(f, out / "target" / f.name)
        if notes is not None:
            notes.append(f"dbt: reused an identical earlier compile of {project.name} (cache {key[:12]}; "
                         f"set {CACHE_ENV}=off to rebuild)")
        return out / "target" / "manifest.json"
    manifest = compile_project(project, out, timeout, notes, warehouse, enable, lenient=lenient)
    if hit is not None:
        try:
            tmp = hit.with_name(hit.name + f".tmp{os.getpid()}")
            tmp.mkdir(parents=True, exist_ok=True)
            for name in ("manifest.json", SEED_TYPES_FILE):
                if (manifest.parent / name).is_file():
                    shutil.copy2(manifest.parent / name, tmp / name)
            os.replace(tmp, hit)
        except OSError:
            shutil.rmtree(tmp, ignore_errors=True)  # another check stored it first, or the disk is full
    return manifest


def _py(dbt_bin: Path | None) -> Path | None:
    if dbt_bin is None:
        return None
    return dbt_bin / ("python.exe" if os.name == "nt" else "python")


_DBT_OWN = {"dbt", "dbt_duckdb", "dbt_postgres", "dbt_redshift", "dbt_snowflake", "dbt_bigquery", "dbt_spark",
            "dbt_databricks"}


def command_dependent_source(node: dict, macros: dict) -> str:
    """The source of the model and of the project and package macros it calls, when any of it branches on
    `flags.WHICH`, else "". dbt's own macros are left out."""
    texts = [str(node.get("raw_code") or node.get("raw_sql") or "")]
    todo, seen = list((node.get("depends_on") or {}).get("macros") or []), set()
    while todo:
        uid = todo.pop()
        macro = macros.get(uid)
        if macro is None or uid in seen or uid.split(".")[1] in _DBT_OWN:
            continue
        seen.add(uid)
        texts.append(str(macro.get("macro_sql") or ""))
        todo += (macro.get("depends_on") or {}).get("macros") or []
    text = "\n".join([texts[0], *sorted(texts[1:])])
    return text if "flags.WHICH" in text else ""


def _command_dependent_sql(manifest: Path) -> dict[str, str]:
    """The SQL `dbt run` rendered for each model that branches on the dbt command (`flags.WHICH`), read from
    the manifest `dbt run` just wrote. `dbt compile` renders such a model through its other branch, so its
    compiled SQL is not what a run builds; the run's own SQL is."""
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    nodes, macros = data.get("nodes", {}), data.get("macros", {})
    out = {}
    for uid, n in nodes.items():
        code = n.get("compiled_code") or n.get("compiled_sql")
        if (n.get("resource_type") == "model" and code and command_dependent_source(n, macros)
                and (n.get("config") or {}).get("materialized") != "ephemeral"):
            out[uid] = code
    return out


def _use_run_sql(manifest: Path, run_sql: dict[str, str], project_name: str, notes: list[str] | None) -> None:
    """Put the `dbt run` SQL of the models that branch on flags.WHICH into the compiled manifest, and mark them."""
    data = json.loads(manifest.read_text(encoding="utf-8"))
    used = []
    for uid, code in run_sql.items():
        n = data.get("nodes", {}).get(uid)
        if not n or not (n.get("compiled_code") or n.get("compiled_sql")):
            continue  # left out of the compile: it stays left out
        n["compiled_code" if "compiled_code" in n else "compiled_sql"] = code
        n[RUN_RENDERED_KEY] = "run"
        used.append(n.get("name") or uid)
    if not used:
        return
    manifest.write_text(json.dumps(data), encoding="utf-8")
    if notes is not None:
        notes.append(f"dbt: {', '.join(sorted(used))} in {project_name} branch on the dbt command (flags.WHICH); their "
                     "SQL is the one `dbt run` rendered on the sample data, not the `dbt compile` rendering")


def compile_project(project: Path, out: Path, timeout: int = 900, notes: list[str] | None = None,
                    warehouse: str | None = None, enable: dict | None = None, dbt_bin: Path | None = None,
                    lenient: bool = False) -> Path:
    """dbt seed, dbt run and dbt compile, in a private DuckDB file or, with a warehouse URL, in a
    private schema of your warehouse with its own dbt adapter (dropped afterwards); return the
    manifest path."""
    adapter = "duckdb"
    if warehouse:
        from fixwitness.warehouse import parse_url
        adapter = parse_url(warehouse)["kind"]
    if dbt_bin is None and not dbt_available(adapter):
        raise DbtError(f"compiling a dbt project needs dbt-core and the {ADAPTER_PIP[adapter]} adapter: "
                       f"pip install dbt-core {ADAPTER_PIP[adapter]} (or pass --manifest and --base-manifest)")
    settings = project_settings(project)
    profile = settings.get("profile") or settings.get("name") or "default"
    out.mkdir(parents=True, exist_ok=True)
    profiles = out / "profiles"
    profiles.mkdir(exist_ok=True)
    db = out / "fixwitness.duckdb"
    schema = "fw_" + uuid.uuid4().hex[:10]
    if warehouse:
        _warehouse_profile(profiles / "profiles.yml", profile, warehouse, schema)
    else:
        _profile(profiles / "profiles.yml", profile, db, "main")
    env = dict(os.environ, DBT_PROFILES_DIR=str(profiles), DBT_SEND_ANONYMOUS_USAGE_STATS="false",
               DBT_TARGET_PATH=str(out / "target"), DBT_LOG_PATH=str(out / "logs"))
    if lenient:
        placeholders = env_placeholders(project, env)
        if placeholders:
            env.update(placeholders)
            if notes is not None:
                notes.append("dbt: env vars set to a placeholder so the project parses: " + ", ".join(sorted(placeholders)))
    dbt = dbt_exe() or "dbt"
    if dbt_bin is None and os.path.isabs(dbt):  # dbt starts its own helpers: keep its folder on PATH
        env["PATH"] = str(Path(dbt).parent) + os.pathsep + env.get("PATH", "")
    if dbt_bin is not None:  # a dbt upgrade check: the dbt (and DuckDB) of that virtual environment
        env["PATH"] = str(dbt_bin) + os.pathsep + env.get("PATH", "")
        env.pop("PYTHONPATH", None)
        env.pop("VIRTUAL_ENV", None)
        dbt = str(dbt_bin / "dbt")
    # --profile: a package's own dbt_project.yml may name no profile at all.
    # --no-version-check: a project may pin require-dbt-version to a dbt that is not installed (a jaffle-shop
    # that asks for dbt 2); fixwitness only renders and compiles, so the pin is not a reason to stop.
    common = ["--project-dir", str(project), "--profiles-dir", str(profiles), "--profile", profile, "--target", adapter,
              "--no-version-check"]
    flags = dict(enable or {})  # variables that switch on the models the change edited
    if flags:
        common += ["--vars", json.dumps(flags)]
    if ((project / "packages.yml").exists() or (project / "dependencies.yml").exists()) \
            and not (project / "dbt_packages").exists():
        from fixwitness import depsfallback
        if not depsfallback.hub_reachable():
            # hub.getdbt.com is blocked: every hub package is a git repository, so fetch them from GitHub
            try:
                done = depsfallback.vendor(project, cache_dir())
            except depsfallback.DepsError as exc:
                raise DbtError(f"`dbt deps` could not download the packages of {project.name}: hub.getdbt.com cannot be "
                               f"reached from this machine, and fetching them from GitHub failed too ({exc}). Allow "
                               "hub.getdbt.com, or run `dbt deps` in your own project folder on a machine that can "
                               "reach it, and check there.") from None
            if notes is not None:
                notes.append("dbt: hub.getdbt.com cannot be reached, so the packages were fetched from their GitHub "
                             "repositories (" + "; ".join(done) + ")")
        else:
            _run([dbt, "deps", *common], project, env, timeout)
    manifest = out / "target" / "manifest.json"
    run_sql: dict[str, str] = {}
    try:
        if _has_seeds(project):
            # Sources that read the seeds through a schema variable: in DuckDB the target schema is
            # set to it; in a warehouse the variable is set to the private schema instead.
            _run([dbt, "parse", *common], project, env, timeout)
            src = source_schema(manifest)
            if src and src != schema:
                if warehouse:
                    names = schema_variables(project, src)
                    if not names:
                        raise DbtError(f"the sources read the seeds from schema {src}, which no variable sets (in "
                                       f"{project.name}/dbt_project.yml or as a package default), so they can't "
                                       f"be pointed at a private schema in your warehouse")
                    common = common[:common.index("--vars")] + common[common.index("--vars") + 2:] if "--vars" in common else common
                    common += ["--vars", json.dumps({**flags, **{n: schema for n in names}})]
                else:
                    _profile(profiles / "profiles.yml", profile, db, src)
            try:
                _run([dbt, "seed", *common], project, env, timeout)
            except DbtError as exc:
                own_copy = project.resolve().is_relative_to((out.resolve().parent.parent / "trees"))
                if warehouse or not own_copy:
                    raise
                _seed_again(exc, dbt, common, project, env, timeout, lenient, notes)
            if warehouse:
                write_warehouse_seed_types(warehouse, schema, manifest, out / "target" / SEED_TYPES_FILE)
            else:
                write_seed_types(db, manifest, out / "target" / SEED_TYPES_FILE,
                                 python=_py(dbt_bin))
            # Built once on the seeds, so macros that read a model's columns or query a model while
            # compiling see the real tables. A model that fails to build here is still compiled.
            try:
                _run([dbt, "run", *common], project, env, timeout)
            except DbtError as exc:
                if notes is not None:
                    first = str(exc).splitlines()[0].split(": ", 1)[-1]
                    notes.append(f"dbt: `dbt run` on the seeds failed in {project.name} ({first.strip()[:200]}); "
                                 f"models were still compiled, but macros that read a model's columns may "
                                 f"not have seen them")
            run_sql = _command_dependent_sql(manifest)
        # --full-refresh: the models were just built, so without it is_incremental() is true and
        # incremental models would compile as an update of themselves ({{ this }}).
        # fixwitness reads models, not tests: a generic test that cannot compile on the sample data, or a model
        # whose macro introspects the database, must not stop the other models from being compiled. Each
        # failing node is left out and the compile is retried (at most 12 times); every omission is reported.
        excluded: list[str] = []
        def compile_with(extra: list[str]) -> None:
            try:
                _run([dbt, "compile", "--full-refresh", *extra, *common], project, env, timeout)
            except DbtError as exc:
                if "full-refresh" not in str(exc) and "No such option" not in str(exc):
                    raise
                _run([dbt, "compile", *extra, *common], project, env, timeout)  # a dbt without the option
        while True:
            try:
                compile_with(["--exclude", *excluded] if excluded else [])
                break
            except DbtError as exc:
                bad = re.search(r"(?:Compilation )?Error in (test|model) (\S+)", str(exc))
                if not bad or len(excluded) >= 12:
                    raise
                node = bad.group(2) if bad.group(1) == "model" else "resource_type:test"
                if node in excluded:
                    raise
                excluded.append(node)
        if run_sql:
            _use_run_sql(manifest, run_sql, project.name, notes)
        if excluded and notes is not None:
            notes.append(f"dbt: {project.name} did not fully compile on the sample data; left out of the compile: "
                         + ", ".join(e.replace("resource_type:test", "data tests") for e in excluded)
                         + " (fixwitness compares models, so only a change to a left-out model is not checked)")
    finally:
        if warehouse:
            from fixwitness.warehouse import drop_schemas
            try:
                drop_schemas(warehouse, schema)
            except Exception as exc:  # reported, never hidden: the schemas would be left behind
                if notes is not None:
                    notes.append(f"dbt: could not drop the private schemas {schema}*: {exc}")
    if not manifest.is_file():
        raise DbtError(f"dbt compile wrote no manifest for {project.name}")
    if warehouse:  # the private schema's name is random: the same name in both versions' SQL
        text = manifest.read_text(encoding="utf-8")
        manifest.write_text(text.replace(schema, PRIVATE_SCHEMA), encoding="utf-8")
    meta = out / "target" / SEED_TYPES_FILE
    if meta.is_file():  # the adapter the types come from, so they are used only in that database
        data = json.loads(meta.read_text(encoding="utf-8"))
        # tables sorted, columns left in table order (the seed loader uses that order)
        meta.write_text(json.dumps({"adapter": adapter, "types": dict(sorted(data.items()))}, indent=1) + "\n",
                        encoding="utf-8")
    return manifest


_COLUMNS_QUERY = ("select table_schema, table_name, column_name, data_type from information_schema.columns "
                  "order by table_schema, table_name, ordinal_position")


def _columns_with(python: Path, db: Path) -> list:
    """The column rows read by another environment's DuckDB: the file was written by that version."""
    code = ("import duckdb, json, sys\nc = duckdb.connect(sys.argv[1], read_only=True)\n"
            f"print(json.dumps(c.execute({_COLUMNS_QUERY!r}).fetchall()))")
    proc = subprocess.run([str(python), "-I", "-c", code, str(db)], capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        raise DbtError(f"could not read the seed column types from {db.name}: {proc.stderr.strip()[-200:]}")
    return json.loads(proc.stdout)


def write_seed_types(db: Path, manifest: Path, dest: Path, python: Path | None = None) -> None:
    """The column types dbt gave each seed in the DuckDB file (from column_types, or inferred by
    dbt), so the generated tables are loaded with the same types. Nothing is written if DuckDB's
    Python module is missing; the types are then inferred from the values."""
    try:
        if python is None:
            import duckdb
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (ImportError, OSError, ValueError):
        return
    seeds = {}
    for n in (data.get("nodes") or {}).values():
        if n.get("resource_type") == "seed":
            seeds[(str(n.get("schema") or "").lower(), str(n.get("alias") or n["name"]).lower())] = n["name"]
    try:
        if python is not None:
            rows = _columns_with(python, db)
        else:
            con = duckdb.connect(str(db), read_only=True)
            try:
                rows = con.execute(_COLUMNS_QUERY).fetchall()
            finally:
                con.close()
    except Exception:
        if python is not None:
            raise
        return
    out: dict[str, dict[str, str]] = {}
    for schema, table, column, data_type in rows:
        name = seeds.get((str(schema).lower(), str(table).lower()))
        if name is not None:
            out.setdefault(name, {})[column] = data_type
    if out:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")  # columns in table order


def write_warehouse_seed_types(url: str, schema: str, manifest: Path, dest: Path) -> None:
    """The column types your warehouse gave each seed (in the private schemas)."""
    from fixwitness.warehouse import columns
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
        rows = columns(url, schema)
    except Exception:
        return
    seeds = {}
    for n in (data.get("nodes") or {}).values():
        if n.get("resource_type") == "seed":
            seeds[str(n.get("alias") or n["name"]).lower()] = n["name"]
    out: dict[str, dict[str, str]] = {}
    for _schema, table, column, data_type in rows:
        name = seeds.get(str(table).lower())
        if name is not None:
            out.setdefault(name, {})[column] = data_type
    if out:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")  # columns in table order


def seed_types(manifest: Path) -> tuple[str | None, dict[str, dict[str, str]]]:
    """(adapter, {seed: {column: type}}) written beside a manifest fixwitness compiled."""
    f = manifest.parent / SEED_TYPES_FILE
    try:
        data = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    except (OSError, ValueError):
        return None, {}
    if "types" in data and "adapter" in data:
        return data["adapter"], data["types"]
    return "duckdb", data


def _remember_skipped(g: "Graph", node: dict) -> None:
    reads = {str(d).split(".")[-1] for d in (node.get("depends_on") or {}).get("nodes", [])
             if str(d).startswith("model.")}
    g.skipped_models[node["name"]] = (node.get("original_file_path") or node.get("path") or "", reads)


def unchecked_models(g0: "Graph", g1: "Graph", changed: list[str], edited) -> list[str]:
    """Models that could not be run (not compiled, or not SQL) although the change can reach them: their own
    file was edited (`edited(name, old_path, new_path)`), or they read a changed model. A check that left one of
    these out has not seen the whole change."""
    skipped = {**g0.skipped_models, **g1.skipped_models}
    reached = set(changed)
    out = set()
    for name, (path, _) in skipped.items():
        if edited(name, g0.skipped_models.get(name, ("", set()))[0] or g0.paths.get(name, ""),
                  g1.skipped_models.get(name, ("", set()))[0] or g1.paths.get(name, "")):
            out.add(name)
    reached |= out
    reads: dict[str, set[str]] = {}
    for g in (g0, g1):
        for name, deps in g.depends.items():
            reads.setdefault(name, set()).update(deps)
        for name, (_, deps) in g.skipped_models.items():
            reads.setdefault(name, set()).update(deps)
    while True:
        more = {n for n, deps in reads.items() if n not in reached and deps & reached}
        if not more:
            break
        reached |= more
    return sorted(out | (reached & set(skipped)))


def read_manifest(manifest_path: Path, project: Path | None) -> Graph:
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    meta = data.get("metadata", {})
    g = Graph(adapter=meta.get("adapter_type") or "duckdb")
    nodes = data.get("nodes", {})
    project_name = (data.get("metadata") or {}).get("project_name")
    by_id = {}
    ephemeral: dict[str, list[str]] = {}
    for uid, n in nodes.items():
        kind = n.get("resource_type")
        if kind == "seed":
            root = project or Path(n.get("root_path") or ".")
            if project is not None and n.get("package_name") not in (None, project_name):
                root = project / "dbt_packages" / n["package_name"]
            g.seeds[n["name"]] = root / n["original_file_path"]
            by_id[uid] = n["name"]
            if n.get("relation_name"):
                g.relations[n["relation_name"]] = n["name"]
        elif kind == "model":
            mat = (n.get("config") or {}).get("materialized")
            if n.get("language", "sql") != "sql":
                g.skipped.append(f"{n['name']} ({n.get('language')} model)")
                _remember_skipped(g, n)
                continue
            if mat == "ephemeral":  # inlined by dbt into the models that use it
                ephemeral[uid] = list((n.get("depends_on") or {}).get("nodes", []))
                continue
            code = n.get("compiled_code") or n.get("compiled_sql")
            if code is None:
                if any((m.get("compiled_code") or m.get("compiled_sql")) for m in nodes.values()
                       if m.get("resource_type") == "model"):
                    # fixwitness left this model out of the compile because it failed on the sample data
                    g.skipped.append(f"{n['name']} (did not compile on the sample data)")
                    _remember_skipped(g, n)
                    continue
                raise DbtError(f"the manifest has no compiled SQL for {n['name']}: run `dbt compile`, not `dbt parse`")
            g.models[n["name"]] = code
            g.paths[n["name"]] = n.get("original_file_path") or n.get("path") or ""
            if n.get(RUN_RENDERED_KEY) == "run":
                g.run_rendered.add(n["name"])
            by_id[uid] = n["name"]
            if n.get("relation_name"):
                g.relations[n["relation_name"]] = n["name"]
    by_relation = {r: t for r, t in g.relations.items() if t in g.seeds}
    for uid, src in (data.get("sources") or {}).items():
        rel = src.get("relation_name")
        if rel and rel in by_relation:  # a source that reads a seed (a package's integration tests)
            by_id[uid] = by_relation[rel]
            continue
        table = src.get("identifier") or src["name"]
        if table in g.models or table in g.seeds or table in g.sources:
            table = f"{src['source_name']}__{src['name']}"  # a source named like a model or another source
        g.sources[table] = (src["source_name"], src["name"])
        by_id[uid] = table
        if src.get("relation_name"):
            g.relations[src["relation_name"]] = table

    def resolve(ids: list[str], seen: set[str]) -> set[str]:
        out = set()
        for d in ids:
            if d in ephemeral and d not in seen:
                out |= resolve(ephemeral[d], seen | {d})
            elif d in by_id and by_id[d] in g.models:
                out.add(by_id[d])
        return out

    for uid, n in nodes.items():
        if n.get("resource_type") == "model" and n.get("name") in g.models:
            g.depends[n["name"]] = resolve(list((n.get("depends_on") or {}).get("nodes", [])), set())
    g.contracts = _contracts(nodes, by_id, g)
    return g


_TESTS = {"unique", "not_null", "accepted_values", "unique_combination_of_columns"}
# A model that does any of these can make a test true of its output and false of its input.
_CHANGES_ROWS = re.compile(r"\b(where|group\s+by|distinct|qualify|join|union|having|limit|row_number|rank|"
                           r"dense_rank|unnest|lateral|pivot|intersect|except)\b", re.I)
_SQL_COMMENT = re.compile(r"--[^\n]*|/\*.*?\*/", re.S)


def _renamed_from(sql: str, column: str) -> str | None:
    """The column a model's SQL renames to `column` (`id as ticket_id`, `cast(id as bigint) as
    ticket_id`), or None."""
    col = re.escape(column)
    m = re.search(rf'(?:cast\s*\(\s*)?"?([A-Za-z_]\w*)"?(?:\s*(?:as|::)\s*[\w ]+?(?:\([\d,\s]*\))?\s*\)?)?'
                  rf'\s+as\s+"?{col}"?(?![\w"])', sql, re.I)
    return m.group(1) if m else None


def _contracts(nodes: dict, by_id: dict, g: Graph) -> list[dict]:
    """The project's unique, not_null, accepted_values and dbt_utils.unique_combination_of_columns
    tests, traced back to the input table column they are about: directly (a test on a seed or a
    source), or through a chain of models that each read one other model or table and rename the
    column at most (Fivetran-style staging: stg_x <- stg_x_tmp <- source)."""
    parents: dict[str, list[str]] = {}
    for uid, n in nodes.items():
        if n.get("resource_type") == "model" and uid in by_id:
            parents[by_id[uid]] = [by_id[d] for d in (n.get("depends_on") or {}).get("nodes", []) if d in by_id]
    headers: dict[str, list[str]] = {}

    def header(table: str) -> list[str]:
        if table not in headers:
            path = g.seeds.get(table)
            try:
                with path.open(encoding="utf-8-sig") as fh:
                    headers[table] = [c.strip() for c in fh.readline().strip().split(",")]
            except (OSError, AttributeError):
                headers[table] = []
        return headers[table]

    def passed_through(sql: str, col: str) -> str | None:
        """The parent's column that this model passes through unchanged as `col`, or None."""
        found = _renamed_from(sql, col)
        if found:
            return found
        q = re.escape(col)
        if re.search(rf'(?:\bselect\b|,)\s*(?:\w+\.)?"?{q}"?\s*(?=,|\bfrom\b)', sql, re.I) \
                or re.search(r"\bselect\s+\*\s+from\b", sql, re.I) and not re.search(rf"\bas\s+\"?{q}\"?(?![\w\"])", sql, re.I):
            return col
        return None

    def trace(name: str, cols: list[str]) -> tuple[str, list[str]] | None:
        for _ in range(6):
            if name in g.seeds or name in g.sources:
                have = {c.lower(): c for c in header(name)}
                if not have and name in g.sources:  # a source has no file to read: the test names its column
                    return (name, list(cols))
                if not have:
                    return None
                got = [have.get(c.lower()) for c in cols]
                return (name, got) if all(got) else None
            if name not in g.models or len(parents.get(name, [])) != 1:
                return None
            sql = _SQL_COMMENT.sub(" ", g.models[name])
            if _CHANGES_ROWS.search(sql):  # filters, joins, dedup: the test says nothing about the input
                return None
            cols = [passed_through(sql, c) for c in cols]
            if None in cols:
                return None
            name = parents[name][0]
        return None

    out, seen = [], set()
    for n in nodes.values():
        if n.get("resource_type") != "test":
            continue
        meta = n.get("test_metadata") or {}
        test, kwargs, config = meta.get("name"), meta.get("kwargs") or {}, n.get("config") or {}
        if test not in _TESTS or config.get("where") or config.get("enabled") is False:
            continue
        if test == "unique_combination_of_columns":
            cols = list(kwargs.get("combination_of_columns") or [])
        else:
            cols = [kwargs.get("column_name") or n.get("column_name")]
        if not cols or not all(isinstance(c, str) and re.fullmatch(r"[A-Za-z_]\w*", c) for c in cols):
            continue  # an expression, not a column
        attached = n.get("attached_node") or next(iter((n.get("depends_on") or {}).get("nodes", [])), None)
        if attached not in by_id:
            continue
        found = trace(by_id[attached], cols)
        if found is None:
            continue
        table, columns = found
        values = [str(v) for v in kwargs.get("values") or []] if test == "accepted_values" else None
        key = (table, tuple(columns), test, tuple(values or ()))
        if key in seen:
            continue
        seen.add(key)
        out.append({"table": table, "columns": columns, "test": "unique" if test.startswith("unique") else test,
                    "values": values, "from": f"{by_id[attached]}: {test}({', '.join(cols)})"})
    return out


def bare_sql(g: Graph, name: str) -> str:
    """A model's compiled SQL with every relation name replaced by its bare, quoted table name."""
    sql = g.models[name]
    for rel in sorted(g.relations, key=len, reverse=True):
        sql = sql.replace(rel, '"' + g.relations[rel].replace('"', '""') + '"')
    return sql


def order(g: Graph) -> list[str]:
    done, out = set(), []
    while len(out) < len(g.models):
        ready = sorted(m for m in g.models if m not in done and g.depends.get(m, set()) <= done)
        if not ready:
            raise DbtError("the models depend on each other in a cycle: " + ", ".join(sorted(set(g.models) - done)))
        out += ready
        done |= set(ready)
    return out


def write_models(g: Graph, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    for name in g.models:
        (dest / f"{name}.sql").write_text(bare_sql(g, name).strip() + "\n", encoding="utf-8")
    (dest / ORDER_FILE).write_text("\n".join(order(g)) + "\n", encoding="utf-8")
    (dest / DEPS_FILE).write_text(json.dumps({m: sorted(d) for m, d in g.depends.items()}, indent=1) + "\n",
                                  encoding="utf-8")


def upstream(g: Graph, names: list[str]) -> set[str]:
    """The models the given models read, directly or not, and themselves."""
    seen, todo = set(), [n for n in names if n in g.models]
    while todo:
        m = todo.pop()
        if m not in seen:
            seen.add(m)
            todo += list(g.depends.get(m, ()))
    return seen


def _norm(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip()


def changed_models(g0: Graph, g1: Graph) -> list[str]:
    names = set(g0.models) | set(g1.models)
    return sorted(n for n in names if n not in g0.models or n not in g1.models
                  or _norm(bare_sql(g0, n)) != _norm(bare_sql(g1, n)))


def compared_models(g: Graph, changed: list[str]) -> list[str]:
    """The models to compare for a change: every changed model and everything downstream of one,
    staging and intermediate included (their tables are in the warehouse and people query them; a
    column dropped or a unit changed there need not reach any mart). A model that reads nothing
    changed has the same SQL over the same inputs, so it is left out."""
    readers: dict[str, set[str]] = {m: set() for m in g.models}
    for m, deps in g.depends.items():
        for d in deps:
            readers.setdefault(d, set()).add(m)
    reach, todo = set(), [c for c in changed if c in g.models]
    while todo:
        m = todo.pop()
        if m not in reach:
            reach.add(m)
            todo += list(readers.get(m, ()))
    return sorted(reach | set(final_downstream(g, changed)))


def final_downstream(g: Graph, changed: list[str]) -> list[str]:
    """The original's final models (no model reads them) that depend on a changed model, or are one."""
    readers: dict[str, set[str]] = {m: set() for m in g.models}
    for m, deps in g.depends.items():
        for d in deps:
            readers.setdefault(d, set()).add(m)
    reach, todo = set(), [c for c in changed if c in g.models]
    while todo:
        m = todo.pop()
        if m in reach:
            continue
        reach.add(m)
        todo += list(readers.get(m, ()))
    finals = sorted(m for m in reach if not readers.get(m))
    if not finals:  # a removed model: compare what read it in the original
        finals = sorted({r for c in changed for r in readers.get(c, ())})
    return finals


# What dbt's seed loader (agate) reads as NULL, in any column: these cells, after trimming and
# ignoring case.
AGATE_NULLS = {"", "na", "n/a", "none", "null", "."}


def seed_table(paths: list[Path], dest: Path, stored: list[str] | None = None) -> Path:
    """The sample table for a seed, as dbt loads it: its first SEED_ROWS rows; cells dbt reads as
    NULL written empty; a header with empty or repeated names given the names dbt stored; and,
    when the two versions' seed files have different columns, the columns of both (the second
    version's rows, with the other version's extra columns empty), so either version's models run.
    `paths`: the seed file in the version whose rows are used, then the other version's."""
    import csv
    import itertools
    with paths[0].open(encoding="utf-8-sig", newline="") as fh:
        rows = list(itertools.islice(csv.reader(fh), SEED_ROWS + 1))
    if not rows:
        return paths[0]
    header, data = rows[0], rows[1:]
    if stored and len(stored) == len(header) and (len(set(header)) != len(header) or "" in header):
        header = list(stored)
    for other in paths[1:]:
        try:
            with other.open(encoding="utf-8-sig", newline="") as fh:
                extra = [c for c in next(csv.reader(fh), []) if c and c not in header]
        except OSError:
            extra = []
        header += extra
    width = len(header)
    data = [[("" if c.strip().lower() in AGATE_NULLS else c) for c in (r + [""] * (width - len(r)))[:width]]
            for r in data]
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(header)
        w.writerows(data)
    return dest


_SEED_KINDS = (("bigint", re.compile(r"[+-]?\d+")),
               ("double", re.compile(r"[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?")),
               ("date", re.compile(r"\d{4}-\d\d-\d\d")),
               ("timestamp", re.compile(r"\d{4}-\d\d-\d\d([ T]\d\d:\d\d(:\d\d(\.\d+)?)?)?")),
               ("boolean", re.compile(r"(?i)true|false")))


def seed_column_types(path: Path) -> dict[str, str]:
    """{column: SQL type} of a seed file: the header, each typed by the values below it. A column with no value, or
    with values of mixed shapes, is text."""
    import csv
    import itertools
    try:
        with path.open(encoding="utf-8-sig", newline="") as fh:
            rows = list(itertools.islice(csv.reader(fh), 10001))
    except (OSError, UnicodeDecodeError, csv.Error):
        return {}
    if not rows:
        return {}
    out: dict[str, str] = {}
    for i, name in enumerate(rows[0]):
        values = [r[i].strip() for r in rows[1:] if i < len(r) and r[i].strip().lower() not in AGATE_NULLS]
        kind = next((k for k, shape in _SEED_KINDS if values and all(shape.fullmatch(v) for v in values)), "varchar")
        if name:
            out[name] = kind
    return out


def seed_sample(path: Path, dest: Path) -> Path:
    """The seed itself, or its header and first SEED_ROWS rows when it is longer."""
    import csv
    import itertools
    with path.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(itertools.islice(csv.reader(fh), SEED_ROWS + 2))
    if len(rows) <= SEED_ROWS + 1:
        return path
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("w", encoding="utf-8", newline="") as fh:
        csv.writer(fh, lineterminator="\n").writerows(rows[: SEED_ROWS + 1])
    return dest
