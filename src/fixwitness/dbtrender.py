"""dbt render step: turn a templated dbt model into plain SQL using only what the project itself defines.

No dbt install, no warehouse, no network. Jinja runs in a sandbox; every name that is not defined here or in the
project's own macros is an error, and an error is reported as UNSURE (never guessed). Rules:
  - ref('m') / ref('pkg', 'm') and source('s', 't') become the bare table name.
  - config(...) is ignored; var('k', default) uses the project's `vars:` or the default, no value is an error.
  - project macros (the macro-paths of dbt_project.yml) are loaded and callable by bare name and as project.name;
    adapter.dispatch('m') resolves to duckdb__m or default__m in the project. Package macros that are not on disk
    (dbt_utils, ...) are unknown and make the model UNSURE.
  - a small built-in `dbt` namespace gives the type_* macros as DuckDB type names, and dbt's cross-database macros
    (datediff, date_trunc ...) in the dialect the caller reads the SQL in (Project.sql_dialect, see dbtdialects).
  - `target` only knows `type` (duckdb); target.name, target.schema ... are errors (the real value is unknown).
  - is_incremental() is False.
  - Any Jinja token left in the output is an error.
"""
from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


class RenderError(Exception):
    """The model cannot be rendered with what the project defines."""


_NO_DBT_MSG = (
    "dbt is not installed in this environment: "
    "pip install 'fixwitness-data[dbt]' (or run fixwitness from the environment that has dbt)"
)


def _need(module: str, extra_hint: str = "dbt-render"):
    """Import module or raise RenderError naming the extra that installs it."""
    try:
        return __import__(module, fromlist=("__name__",))
    except ImportError as exc:
        base = module.split(".", 1)[0]
        pkg = {"yaml": "pyyaml"}.get(base, base)
        raise RenderError(
            f"the dbt render step needs {pkg} and it is not installed: pip install 'fixwitness-data[{extra_hint}]'"
        ) from exc


def _find_dbt() -> str | None:
    """Locate the dbt executable next to sys.executable first, then on PATH."""
    exe_dir = Path(sys.executable).parent
    for name in ("dbt", "dbt.exe"):
        cand = exe_dir / name
        if cand.is_file() and os.access(cand, os.X_OK):
            return str(cand)
    return shutil.which("dbt")


_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_MACRO_BLOCK = re.compile(r"{%-?\s*macro\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(.*?{%-?\s*endmacro\s*-?%}", re.S)
_COMMENT = re.compile(r"{#.*?#}", re.S)
_LEFTOVER = re.compile(r"{{|{%|{#")

BUILTIN_TYPES = {
    "type_string": "VARCHAR", "type_int": "INTEGER", "type_bigint": "BIGINT", "type_boolean": "BOOLEAN",
    "type_float": "DOUBLE", "type_numeric": "DECIMAL(28,6)", "type_timestamp": "TIMESTAMP",
}


# Top-level manifest keys that dbt exposes on `graph`.
_GRAPH_KEYS = ("nodes", "sources", "exposures", "metrics", "groups", "semantic_models", "saved_queries", "macros")


def load_graph(manifest_path: str | Path) -> dict:
    """Load dbt's `graph` dict from a target/manifest.json. Only keys present in the file are copied, so a
    missing key is an undefined-name error (StrictUndefined), never a guess."""
    path = Path(manifest_path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise RenderError(f"manifest {path} cannot be read: {exc}") from exc
    if not isinstance(data, dict):
        raise RenderError(f"manifest {path} is not a JSON object")
    return {k: data[k] for k in _GRAPH_KEYS if k in data}


def run_dbt_parse(project_dir: str | Path, timeout: int = 120) -> dict:
    """Run `dbt parse` into a fresh temporary target directory and return the loaded graph (no shell).
    Raises RenderError on a missing dbt, a timeout or a non-zero exit."""
    dbt = _find_dbt() or "dbt"     # not found: let the run fail below with the same install message
    proj = Path(project_dir)
    with tempfile.TemporaryDirectory(prefix="fixwitness_dbt_parse_") as tmp_dir:
        cmd = [dbt, "parse", "--project-dir", str(proj), "--target-path", tmp_dir]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
        except FileNotFoundError as exc:
            raise RenderError(_NO_DBT_MSG) from exc
        except subprocess.TimeoutExpired as exc:
            raise RenderError(f"dbt parse timed out after {timeout}s") from exc
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip()[:300]
            raise RenderError(f"dbt parse failed (exit {proc.returncode}): {err}")
        manifest_path = Path(tmp_dir) / "manifest.json"
        if not manifest_path.is_file():
            raise RenderError(f"dbt parse did not write {manifest_path.name}")
        return load_graph(manifest_path)


class Project:
    """Macros and vars of one dbt project directory (or just the built-ins when root is None).
    `manifest` (a path or an already-loaded dict) adds dbt's `graph` and the manifest node of each model."""

    def __init__(self, root: str | Path | None = None, manifest: str | Path | dict | None = None, adapter: str | None = None,
                 target_info: dict | None = None, columns_by_relation: dict | None = None,
                 sql_dialect: str | None = None):
        self.root = Path(root) if root else None
        # relation (quotes stripped, lower case) or bare table name -> [{"name":..., "data_type":...}] declared by the caller
        self.columns_by_relation: dict[str, list[dict]] = {_norm_rel(k): list(v) for k, v in (columns_by_relation or {}).items() if v}
        self.target_info: dict = {k: v for k, v in (target_info or {}).items() if k in ("database", "schema", "name")}
        self.name = ""
        self.vars: dict = {}
        self.macros: dict[str, str] = {}      # macro name -> the {% macro %} ... {% endmacro %} source
        self.package_macros: dict[str, dict[str, str]] = {}  # pkg -> {macro_name: macro_sql}
        self.manifest_path: str | None = None
        self.graph: dict | None = None
        self.adapter: str = (adapter or "duckdb").lower()
        # the dialect the caller reads the rendered SQL in (default: the adapter's): dbt's cross-database macros are
        # written in it, since DuckDB text read as another dialect can mean something else (see dbtdialects)
        self.sql_dialect: str = (sql_dialect or self.adapter).lower()
        if self.root is not None:
            self._load()
        if manifest is not None:
            if isinstance(manifest, dict):
                self.graph = manifest
            else:
                self.manifest_path = str(manifest)
                self.graph = load_graph(manifest)
            if not self.name and isinstance(self.graph.get("metadata"), dict):
                self.name = str(self.graph["metadata"].get("project_name") or "")
            self._load_manifest_macros()

    def _load_manifest_macros(self) -> None:
        if not isinstance(self.graph, dict):
            return
        macros = self.graph.get("macros")
        if not isinstance(macros, dict):
            return
        for m in macros.values():
            if not isinstance(m, dict):
                continue
            pkg = str(m.get("package_name") or "")
            name = str(m.get("name") or "")
            sql = m.get("macro_sql")
            if not name or not isinstance(sql, str):
                continue
            if pkg in ("", "dbt") or (self.name and pkg == self.name):
                self.macros.setdefault(name, sql)
                continue
            self.package_macros.setdefault(pkg, {})[name] = sql

    def _load(self) -> None:
        cfg = self.root / "dbt_project.yml"
        paths = ["macros"]
        if cfg.is_file():
            yaml = _need("yaml", "dbt-render")
            try:
                data = yaml.safe_load(cfg.read_text(encoding="utf-8")) or {}
            except Exception as exc:                      # unreadable config: say so rather than guess
                raise RenderError(f"dbt_project.yml cannot be read: {exc}") from exc
            self.name = str(data.get("name") or "")
            raw_vars = data.get("vars")
            if isinstance(raw_vars, dict):
                scoped = raw_vars.get(self.name) if self.name else None
                self.vars = {
                    k: v for k, v in raw_vars.items()
                    if not (self.name and k == self.name and isinstance(v, dict))
                }
                if isinstance(scoped, dict):
                    self.vars.update(scoped)
            else:
                self.vars = {}
            paths = data.get("macro-paths") or data.get("macro_paths") or paths
        for p in paths:
            for f in sorted((self.root / str(p)).rglob("*.sql")):
                try:
                    text = f.read_text(encoding="utf-8")
                except OSError:
                    continue
                for m in _MACRO_BLOCK.finditer(_COMMENT.sub("", text)):
                    self.macros.setdefault(m.group(1), m.group(0))
        self._load_installed_packages()

    def _load_installed_packages(self) -> None:
        """Package macros from dbt_packages/, at any depth (transitive packages are nested under their parent).
        Shallower folders are read first and a name already registered is never replaced, so a flat package wins a
        clash and a nested one never shadows. Manifest macros are loaded later and take precedence."""
        base = self.root / "dbt_packages"
        if not base.is_dir():
            return
        pkg_dirs: set[Path] = set()
        for cfg in base.rglob("dbt_project.yml"):
            pkg_dirs.add(cfg.parent)
        for mdir in base.rglob("macros"):     # a package folder without dbt_project.yml: its macros/ sits in a package root
            if mdir.is_dir() and (mdir.parent.parent == base or mdir.parent.parent.name == "dbt_packages"):
                pkg_dirs.add(mdir.parent)
        found = []
        for pkg_dir in pkg_dirs:
            depth = len(pkg_dir.relative_to(base).parts)
            if depth <= 4:
                found.append((depth, str(pkg_dir), pkg_dir))
        for _depth, _key, pkg_dir in sorted(found):
            data: dict = {}
            try:
                loaded = _need("yaml", "dbt-render").safe_load((pkg_dir / "dbt_project.yml").read_text(encoding="utf-8"))
                data = loaded if isinstance(loaded, dict) else {}
            except Exception:                     # unreadable package config: fall back to the folder name
                data = {}
            name = str(data.get("name") or pkg_dir.name)
            if name == self.name:
                continue
            paths = data.get("macro-paths") or data.get("macro_paths") or ["macros"]
            mapping = self.package_macros.setdefault(name, {})
            for p in paths:
                for f in sorted((pkg_dir / str(p)).rglob("*.sql")):
                    try:
                        text = f.read_text(encoding="utf-8")
                    except OSError:
                        continue
                    for m in _MACRO_BLOCK.finditer(_COMMENT.sub("", text)):
                        mapping.setdefault(m.group(1), m.group(0))


class _Locked:
    """An object that only exposes the attributes it was given; anything else is an error."""

    def __init__(self, label: str, **attrs):
        object.__setattr__(self, "_label", label)
        object.__setattr__(self, "_attrs", attrs)

    def __getattr__(self, item):
        attrs = object.__getattribute__(self, "_attrs")
        if item in attrs:
            return attrs[item]
        raise RenderError(f"{object.__getattribute__(self, '_label')}.{item} is not known without a real dbt run")

    def __getitem__(self, item):
        return self.__getattr__(item)


class _Return(Exception):
    def __init__(self, value):
        self.value = value


class _ConfigProxy:
    """Like dbt's model.config / node.config: missing keys are None (falsy), not StrictUndefined."""

    def __init__(self, data: dict | None):
        self._data = data if isinstance(data, dict) else {}

    def __getattr__(self, item: str):
        if item.startswith("_"):
            raise AttributeError(item)
        return self._data.get(item)

    def __getitem__(self, item: str):
        return self._data.get(item)

    def get(self, key: str, default=None):
        return self._data.get(key, default)


def _norm_rel(rel) -> str:
    return str(rel).replace('"', "").replace("`", "").replace("[", "").replace("]", "").strip().lower()


class _Relation:
    """What adapter.get_relation returns for a relation the manifest declares. Only declared facts: the name, and
    is_table / is_view when the manifest's materialization says so (otherwise None)."""

    def __init__(self, database, schema, identifier, rendered, is_table, is_view):
        self.database = database
        self.schema = schema
        self.identifier = identifier
        self.name = identifier
        self.is_table = is_table
        self.is_view = is_view
        self._rendered = rendered

    def render(self):
        return self._rendered

    def __str__(self):
        return self._rendered

    def __repr__(self):
        return f"<Relation {self._rendered}>"


class _Column:
    """What dbt's Column offers to macros (name, data_type, is_string() ...). Types are only what was declared."""

    def __init__(self, name: str, data_type=None):
        self.name = name
        self.column = name                    # dbt's Column.column is the name too
        self.quoted = f'"{name}"'
        self.data_type = data_type
        self.dtype = data_type
        self.char_size = None
        self.numeric_precision = None
        self.numeric_scale = None

    def _t(self) -> str:
        if self.data_type is None:            # a name-only column: answering is_string() etc. would be a guess
            raise RenderError(f"the type of column {self.name} is not declared, so is_string()/is_number() cannot be answered")
        return str(self.data_type).lower()

    def is_string(self):
        return any(k in self._t() for k in ("char", "text", "string"))

    def is_integer(self):
        return any(k in self._t() for k in ("int", "serial"))

    def is_float(self):
        return any(k in self._t() for k in ("float", "double", "real"))

    def is_number(self):
        return self.is_integer() or self.is_float() or self.is_numeric()

    def is_numeric(self):
        return any(k in self._t() for k in ("numeric", "decimal"))

    def __repr__(self):
        return f"<Column {self.name} {self.data_type}>"


_PASSTHROUGH = re.compile(
    r"^\s*select\s+\*\s+from\s+\{\{\s*(ref|source)\s*\(\s*(['\"][^)]*)\)\s*\}\}\s*;?\s*$", re.I | re.S)


_LEADING_NOISE = re.compile(r"^(?:\s+|--[^\n]*(?:\n|$)|/\*.*?\*/)*", re.S)


def _starts_with_recursive(sql: str) -> bool:
    rest = sql[_LEADING_NOISE.match(sql).end():]
    return bool(re.match(r"with\s+recursive\b", rest, re.I))


def _prepend_ctes(out: str, ctes: dict[str, str]) -> str:
    """What dbt compiles: `with <ephemeral CTEs>` before the model; a model that starts with `with` is merged."""
    head = ",\n".join(f"{n} as (\n{sql}\n)" for n, sql in ctes.items())
    start = _LEADING_NOISE.match(out).end()
    rest = out[start:]
    if _starts_with_recursive(out):
        raise RenderError("a model that starts with WITH RECURSIVE cannot be merged with ephemeral CTEs offline")
    m = re.match(r"with\b", rest, re.I)
    if m:
        return f"with {head},\n{rest[m.end():].lstrip()}"
    return f"with {head}\n{out}"


def _dbt_version(project: "Project") -> str:
    meta = project.graph.get("metadata") if isinstance(project.graph, dict) else None
    ver = meta.get("dbt_version") if isinstance(meta, dict) else None
    return str(ver) if ver else "1.12.8"


def _make_env(project: Project, model_name: str | None = None, force_shims: bool = False):
    jinja2 = _need("jinja2", "dbt-render")
    StrictUndefined = jinja2.StrictUndefined
    TemplateError = _need("jinja2.exceptions", "dbt-render").TemplateError
    SandboxedEnvironment = _need("jinja2.sandbox", "dbt-render").SandboxedEnvironment

    import json  # needed for tojson and fromjson sandbox globals
    import re  # exposed on modules.re for regex matching in macros

    # Enable Jinja do extension so macros can mutate lists/dicts via {% do ... %}
    class _Env(SandboxedEnvironment):
        def is_safe_attribute(self, obj, attr, value):
            # dbt macros keep state on `namespace()` objects, sometimes under `_name` (dbt_utils union_relations uses
            # ns._is_relation). That is plain data, so allow it; everything else stays under the sandbox rule.
            if isinstance(obj, jinja2.utils.Namespace) and not attr.startswith("__"):
                return True
            # Package namespaces (dbt_utils._is_relation(...)) are macro calls, not state: a macro whose name starts with
            # an underscore is still a macro of that package. Allow it; dunder access stays blocked.
            if getattr(type(obj), "_fixwitness_macro_namespace", False) and not attr.startswith("__"):
                return True
            return super().is_safe_attribute(obj, attr, value)

    env = _Env(undefined=StrictUndefined, autoescape=False, keep_trailing_newline=True, extensions=["jinja2.ext.do"])
    glb = env.globals

    def _resolve_ref(args, kwargs):
        if not args or len(args) > 2 or not all(isinstance(a, str) for a in args):
            raise RenderError("ref() needs 1 or 2 string arguments")
        _ = kwargs  # v= / version= accepted and ignored offline
        pkg = args[0] if len(args) == 2 else None
        name = args[-1]
        graph = project.graph or {}
        nodes = graph.get("nodes") or {}
        for node in nodes.values():
            if not isinstance(node, dict) or node.get("resource_type") not in ("model", "seed", "snapshot"):
                continue
            if node.get("name") != name:
                continue
            if pkg and node.get("package_name") != pkg:
                continue
            mat = (node.get("config") or {}).get("materialized")
            if mat == "ephemeral":
                return _inline_ephemeral(name, node)
            rel = node.get("relation_name")
            if rel:
                return rel
            if _IDENT.match(name):
                return name
        if graph:
            raise RenderError(
                f"ref({name!r}) not found in manifest: no model, seed or snapshot of that name is declared "
                "(a package or var may name it differently; this is not guessed)")
        if not _IDENT.match(name):
            raise RenderError(f"ref target {name!r} is not a simple table name")
        return name

    eph_ctes: dict[str, str] = {}      # cte name -> rendered SQL, dependencies first (dbt's emit order)
    eph_stack: list[str] = []
    env.globals["_fixwitness_eph_ctes"] = eph_ctes

    def _inline_ephemeral(name, node):
        cte = f"__dbt__cte__{name}"
        if cte in eph_ctes:
            return cte
        if name in eph_stack:
            raise RenderError(f"ephemeral cycle: {' -> '.join(eph_stack + [name])}")
        if len(eph_stack) >= 20:
            raise RenderError(f"ephemeral chain deeper than 20 at {name!r}")
        raw = node.get("raw_code")
        if not isinstance(raw, str):
            raise RenderError(f"ephemeral model {name} failed to render: the manifest has no raw_code for it")
        eph_stack.append(name)
        try:
            body = _MACRO_BLOCK.sub("", raw)
            try:
                sql = env.from_string(body).render() if _LEFTOVER.search(body) else body
            except RenderError as exc:
                raise RenderError(f"ephemeral model {name} failed to render: {exc}") from exc
            except Exception as exc:
                raise RenderError(f"ephemeral model {name} failed to render: {type(exc).__name__}: {exc}") from exc
            if _LEFTOVER.search(sql):
                raise RenderError(f"ephemeral model {name} failed to render: Jinja token left after rendering")
            if _starts_with_recursive(sql):
                raise RenderError(f"ephemeral model {name} uses WITH RECURSIVE, which is not inlined offline")
        finally:
            eph_stack.pop()
        eph_ctes[cte] = sql.strip().rstrip(";").rstrip()
        return cte

    def _resolve_source(args):
        if len(args) != 2 or not all(isinstance(a, str) for a in args):
            raise RenderError("source() needs two string arguments")
        src_name, tbl_name = args
        graph = project.graph or {}
        sources = graph.get("sources") or {}
        for src in sources.values():
            if isinstance(src, dict) and src.get("source_name") == src_name and src.get("name") == tbl_name:
                rel = src.get("relation_name")
                if rel:
                    return rel
                ident = src.get("identifier") or tbl_name
                if _IDENT.match(ident):
                    return ident
        if graph:
            raise RenderError(f"source({src_name!r}, {tbl_name!r}) not found in manifest")
        if not _IDENT.match(tbl_name):
            raise RenderError(f"source target {tbl_name!r} is not a simple table name")
        return tbl_name

    def var(name, *default):
        if name in project.vars:
            val = project.vars[name]
        elif default:
            val = default[0]
        else:
            raise RenderError(f"var({name!r}) has no value in dbt_project.yml and no default")
        if isinstance(val, str) and ("{{" in val or "{%" in val):
            # dbt renders a var's value as Jinja too (e.g. "{{ 5 if target.type in [...] else 4 }}")
            try:
                val = env.from_string(val).render()
            except Exception as exc:
                raise RenderError(f"var({name!r}) value is a Jinja expression that cannot be rendered: {exc}") from exc
        return val

    def raise_error(msg="", *_):
        raise RenderError(f"macro raised: {msg}")

    def do_return(value):
        raise _Return(value)

    def wrap(name: str, source: str):
        tpl = env.from_string(source)
        mod = tpl.module                  # free names inside the macro resolve through env.globals at call time
        fn = getattr(mod, name, None)
        if fn is None:
            # Jinja's module export skips names that start with "_", but dbt private helpers such as
            # dbt_utils._is_relation are ordinary macros. Read them from the template context instead.
            ctx = tpl.new_context()
            for _ in tpl.root_render_func(ctx):
                pass
            fn = ctx.vars.get(name)
            if fn is None:
                raise AttributeError(name)

        def call(*a, **kw):
            try:
                out = fn(*a, **kw)
            except _Return as r:
                return r.value
            except RenderError:
                raise
            except TemplateError as exc:
                raise RenderError(f"macro {name}: {exc}") from exc
            return str(out)
        call.__name__ = name
        return call

    def tojson(x):  # serialize Python values to JSON text for dbt macros
        try:
            return json.dumps(x)
        except (TypeError, ValueError, OverflowError) as exc:
            raise RenderError(f"tojson() failed: {exc}") from exc

    def fromjson(s):  # parse JSON text into Python values for dbt macros
        try:
            return json.loads(s)
        except (TypeError, ValueError) as exc:
            raise RenderError(f"fromjson() failed: {exc}") from exc

    glb.update(
        ref=lambda *a, **kw: _resolve_ref(a, kw),
        source=lambda *a: _resolve_source(a),
        var=var, config=lambda *a, **k: "", log=lambda *a, **k: "", print=lambda *a, **k: "",
        is_incremental=lambda: False, execute=True,
        target=_Locked("target", type=project.adapter, **project.target_info),
        dbt_version=_dbt_version(project),
        flags=_Locked("flags", WHICH="compile"),  # dbt macros inspect flags.WHICH during compilation
        modules=_Locked("modules", re=re, datetime=_datetime, pytz=_PytzShim),  # dbt exposes re, datetime, pytz via modules
        run_started_at=_RUN_STARTED_AT,  # fixed instant: old and new render with the same run time, so it cannot cause a difference
        tojson=tojson,  # global JSON serializer helper called by dbt macros
        fromjson=fromjson,  # global JSON parser helper called by dbt macros
        exceptions=_Locked("exceptions", raise_compiler_error=raise_error, warn=lambda *a, **k: ""),
        this=_Locked("this"),
        run_query=lambda *a, **k: (_ for _ in ()).throw(RenderError("run_query needs a warehouse; cannot execute during offline render")),
    )
    glb["return"] = do_return                 # `return` is a Python keyword: expose it under its dbt name

    def set_strict(value):                    # dbt context function: set(value), but fails on a non-iterable
        try:
            return set(value)
        except TypeError as exc:
            raise RenderError(f"set_strict() needs an iterable, got {type(value).__name__}") from exc
    glb["set_strict"] = set_strict

    compiled: dict = {}

    def resolve(n: str, source_map: dict[str, str] | None = None, cache_key: str | None = None):
        mapping = source_map if source_map is not None else project.macros
        key = cache_key or n
        if key not in compiled:
            if n not in mapping:
                raise RenderError(f"macro {key} is not defined")
            compiled[key] = wrap(n, mapping[n])
        return compiled[key]

    def stub(n: str, source_map: dict[str, str] | None = None, pkg: str | None = None):
        cache_key = f"{pkg}.{n}" if pkg else n

        def call(*a, **kw):
            return resolve(n, source_map=source_map, cache_key=cache_key)(*a, **kw)
        call.__name__ = cache_key
        return call
    for n in project.macros:                  # project macros take precedence for bare names
        glb[n] = stub(n)

    def dispatch(name, package=None):
        prefixes = (f"{project.adapter}__", "default__")
        if package == "dbt":                  # dbt's own package: only through the registered (oracle-verified) shims
            short = name
            for prefix in prefixes:
                if name.startswith(prefix):
                    short = name[len(prefix):]
            if short in dbt_ns:
                return dbt_ns[short]
            raise RenderError(f"adapter.dispatch({name!r}, package='dbt') is not known without a real dbt run")
        if package and project.name and package == project.name:
            package = None                    # the root project's own macros live in project.macros
        if package:
            pkg_macros = project.package_macros.get(package)
            if not pkg_macros:
                raise RenderError(f"adapter.dispatch({name!r}, package={package!r}) has no macros")
            for prefix in prefixes:
                if prefix + name in pkg_macros:
                    return stub(prefix + name, source_map=pkg_macros, pkg=package)
            raise RenderError(f"adapter.dispatch({name!r}, package={package!r}) has no {project.adapter}__ or default__ macro")
        for prefix in prefixes:
            if prefix + name in project.macros:
                return stub(prefix + name)
        raise RenderError(f"adapter.dispatch({name!r}) has no {project.adapter}__ or default__ macro in the project")
    def _nodes_by_relation() -> dict:
        idx: dict = {}
        g = project.graph or {}
        for section in ("nodes", "sources"):
            for node in (g.get(section) or {}).values():
                if isinstance(node, dict) and node.get("relation_name"):
                    idx.setdefault(_norm_rel(node["relation_name"]), node)
        return idx

    def _declared_columns(rel: str, depth: int, seen: set) -> list | None:
        key = _norm_rel(rel)
        if key in seen or depth > 5:
            return None
        seen.add(key)
        cols = project.columns_by_relation.get(key)
        if cols is None:
            bare = key.split(".")[-1]
            if bare != key:
                cols = project.columns_by_relation.get(bare)
        if cols:
            return cols
        node = _nodes_by_relation().get(key)
        if node is None:
            return None
        declared = node.get("columns")
        if isinstance(declared, dict) and declared:
            return [{"name": c.get("name") or n, "data_type": c.get("data_type")} for n, c in declared.items() if isinstance(c, dict)]
        raw = node.get("raw_code")
        if node.get("resource_type") == "model" and isinstance(raw, str):
            body = re.sub(r"\{#.*?#\}", "", re.sub(r"\{\{\s*config\(.*?\)\s*\}\}", "", raw, flags=re.S), flags=re.S)
            m = _PASSTHROUGH.match(body)
            if m:
                try:
                    args = ast.literal_eval("(" + m.group(2) + ",)")
                    parent = _resolve_ref(args, {}) if m.group(1).lower() == "ref" else _resolve_source(args)
                except (ValueError, SyntaxError, RenderError):
                    return None
                return _declared_columns(parent, depth + 1, seen)
        if node.get("resource_type") == "model" and isinstance(raw, str):
            return _columns_from_rendered(node, depth, seen)
        return None

    col_stack: list[str] = []

    def _columns_from_rendered(node, depth: int, seen: set) -> list | None:
        """Column names of a model whose yml declares none: render its SQL and read the outermost select list. Names
        only (no types). A `*` is expanded only when it selects from one relation whose columns are declared; any
        other case returns None, so the caller reports the columns as undeclared instead of guessing."""
        name = node.get("name")
        if name in col_stack or len(col_stack) >= 5:
            return None
        try:
            import sqlglot
            from sqlglot import exp
        except ImportError:
            return None
        col_stack.append(name)
        try:
            body = _MACRO_BLOCK.sub("", node["raw_code"])
            sql = env.from_string(body).render() if _LEFTOVER.search(body) else body
            if _LEFTOVER.search(sql):
                return None
            from fixwitness.dialect import sqlglot_dialect
            tree = sqlglot.parse_one(sql, read=sqlglot_dialect(project.sql_dialect) or "duckdb")
        except Exception:
            return None
        finally:
            col_stack.pop()
        if not isinstance(tree, exp.Select):
            return None
        out: list = []
        for item in tree.expressions:
            if isinstance(item, exp.Star) or (isinstance(item, exp.Column) and isinstance(item.this, exp.Star)):
                tables = list(tree.find_all(exp.Table))
                if len(tables) != 1 or tree.args.get("joins") or tree.find(exp.CTE) or item.args.get("replace") or item.args.get("except"):
                    return None
                got = _declared_columns(tables[0].sql(dialect="duckdb"), depth + 1, seen)
                if not got:
                    return None
                out.extend(got)
                continue
            col = item.alias_or_name
            if not col:
                return None
            out.append({"name": col, "data_type": None})
        return out or None

    def get_columns_in_relation(relation):
        rel = relation if isinstance(relation, str) else getattr(relation, "render", lambda: None)() or str(relation)
        cols = _declared_columns(rel, 0, set())
        if not cols:
            raise RenderError(f"columns of {rel} are not declared (yml columns:, catalog, or --schema)")
        return [_Column(c["name"], c.get("data_type")) for c in cols if c.get("name")]

    def get_relation(database=None, schema=None, identifier=None, **_kw):
        """dbt returns None for a table absent from the warehouse; that is unknowable offline. Answer only when the
        manifest declares exactly one relation matching the given parts (None matches anything); else RenderError."""
        given = {"database": database, "schema": schema, "identifier": identifier}
        wanted = {k: (_norm_rel(v) if v is not None else None) for k, v in given.items()}
        label = ".".join(str(v) if v is not None else "*" for v in (database, schema, identifier))
        hits = []
        for key, node in _nodes_by_relation().items():
            parts = key.split(".")
            cand = {
                "identifier": parts[-1],
                "schema": parts[-2] if len(parts) >= 2 else None,
                "database": parts[-3] if len(parts) >= 3 else None,
            }
            if all(wanted[k] is None or cand[k] == wanted[k] for k in wanted):
                hits.append((key, node, cand))
        if not hits:
            raise RenderError(f"adapter.get_relation({label}) cannot be answered offline: "
                              "not declared in the manifest")
        if len(hits) > 1:
            raise RenderError(f"adapter.get_relation({label}) is ambiguous offline: matches "
                              + ", ".join(sorted(h[0] for h in hits)))
        _key, node, cand = hits[0]
        cfg = node.get("config") if isinstance(node.get("config"), dict) else {}
        mat = cfg.get("materialized")
        if node.get("resource_type") == "seed" or mat == "table":
            is_table, is_view = True, False
        elif mat == "view":
            is_table, is_view = False, True
        else:
            is_table, is_view = None, None
        return _Relation(cand["database"], cand["schema"], cand["identifier"],
                         str(node.get("relation_name")), is_table, is_view)

    glb["adapter"] = _Locked("adapter", dispatch=dispatch, get_columns_in_relation=get_columns_in_relation,
                             get_relation=get_relation)
    dbt_ns = {k: (lambda v=v: v) for k, v in BUILTIN_TYPES.items()}

    def listagg(measure, delimiter_text="','", order_by_clause=None, limit_num=None):
        if limit_num:
            raise RenderError("dbt.listagg with limit_num is not available")
        return f"string_agg({measure}, {delimiter_text}{' ' + order_by_clause if order_by_clause else ''})"
    dbt_ns["listagg"] = listagg

    def concat(fields):  # dbt default__concat: join with ' || ' (no dbt-duckdb override exists)
        if not isinstance(fields, (list, tuple)) or not all(isinstance(f, str) for f in fields):
            raise RenderError("dbt.concat() needs a list of SQL strings")
        return " || ".join(fields)
    dbt_ns["concat"] = concat

    def current_timestamp():  # dbt-duckdb duckdb__current_timestamp
        return "now()"
    dbt_ns["current_timestamp"] = current_timestamp

    def escape_single_quotes(s):  # escape single quotes for SQL string literals
        if not isinstance(s, str):
            raise RenderError("dbt.escape_single_quotes() needs a string argument")
        return s.replace("'", "''")
    dbt_ns["escape_single_quotes"] = escape_single_quotes

    def sql_replace(field, old, new):  # render cross-db SQL replace(field, old, new) expression
        if not all(isinstance(a, str) for a in (field, old, new)):
            raise RenderError("dbt.replace() needs string arguments")
        return f"replace({field}, {old}, {new})"
    dbt_ns["replace"] = sql_replace
    from fixwitness import dbtdialects, dbtshims
    own_dialect = dbtdialects.macros(project.sql_dialect)
    dbt_ns.update({k: own_dialect[k] for k in dbt_ns if k in own_dialect})
    shims_used: list[str] = []
    for full_name, fn in dbtshims.SHIMS.items():
        if not (force_shims or dbtshims.active(full_name)):
            continue
        if full_name.startswith("dbt."):
            short = full_name.split(".", 1)[1]
            if short not in dbt_ns:               # `dbt.` always means dbt's own package: project macros never shadow it
                def _make_shim(f, n):
                    def _call(*a, **kw):
                        if n not in shims_used:
                            shims_used.append(n)
                        return f(*a, **kw)
                    return _call
                dbt_ns[short] = _make_shim(own_dialect.get(short, fn), full_name)
    if model_name:
        node_dict = None
        if project.graph is not None:
            for node in project.graph.get("nodes", {}).values():
                if isinstance(node, dict) and node.get("resource_type") == "model" and node.get("name") == model_name:
                    node_dict = node
                    break
        if node_dict is not None:
            attrs = dict(node_dict)
            attrs["config"] = _ConfigProxy(attrs.get("config"))
            glb["model"] = _Locked("model", **attrs)
        else:
            glb["model"] = _Locked("model", name=model_name, alias=model_name, identifier=model_name, config=_ConfigProxy({}))
    if project.graph is not None:
        glb["graph"] = project.graph
    glb["dbt"] = _Locked("dbt", **dbt_ns)
    dbt_utils_ns: dict = {}
    for full_name, fn in dbtshims.SHIMS.items():
        if not (force_shims or dbtshims.active(full_name)):
            continue
        if full_name.startswith("dbt_utils."):
            short = full_name.split(".", 1)[1]

            def _make_utils_shim(f, n):
                def _call(*a, **kw):
                    if n not in shims_used:
                        shims_used.append(n)
                    return f(*a, **kw)
                return _call
            dbt_utils_ns[short] = _make_utils_shim(own_dialect.get(short, fn), full_name)
    if dbt_utils_ns:
        glb["dbt_utils"] = _Locked("dbt_utils", **dbt_utils_ns)
    env.globals["_fixwitness_shims_used"] = shims_used

    class Ns:
        _fixwitness_macro_namespace = True

        def __init__(self, pkg_name: str, mapping: dict[str, str]):
            self._pkg_name = pkg_name
            self._mapping = mapping

        def __getattr__(self, item):
            if item in self._mapping:
                return stub(item, source_map=self._mapping, pkg=self._pkg_name)
            raise RenderError(f"macro {item} is not defined in {self._pkg_name}")
    for pkg in {project.name} - {""}:
        glb[pkg] = Ns(pkg, project.macros)
    for pkg, mapping in project.package_macros.items():
        if pkg not in glb:
            glb[pkg] = Ns(pkg, mapping)
    return env


import datetime as _datetime

_RUN_STARTED_AT = _datetime.datetime(2000, 1, 1, 0, 0, 0, tzinfo=_datetime.timezone.utc)


class _PytzShim:
    """modules.pytz for offline render: timezone(name) via zoneinfo (UTC without it)."""
    @staticmethod
    def timezone(name):
        if name in ("UTC", "utc"):
            return _datetime.timezone.utc
        try:
            from zoneinfo import ZoneInfo
            return ZoneInfo(name)
        except Exception as exc:
            raise RenderError(f"modules.pytz.timezone({name!r}) is not known without a real dbt run") from exc

    utc = _datetime.timezone.utc


_CONFIG_OPEN = re.compile(r"\{\{-?\s*config\s*\(")


def _strip_config_calls(text: str) -> str:
    """Remove `{{ config(...) }}` blocks before rendering. config() renders to an empty string and its arguments
    (macro calls, vars without defaults) cannot change the SELECT, but Jinja would evaluate them first and fail.
    Parentheses are matched outside quoted strings; a block that does not end as `) }}` is left alone."""
    out, pos = [], 0
    for m in _CONFIG_OPEN.finditer(text):
        if m.start() < pos:
            continue
        i, depth, quote = m.end(), 1, None
        while i < len(text) and depth:
            ch = text[i]
            if quote:
                if ch == "\\":
                    i += 1
                elif ch == quote:
                    quote = None
            elif ch in "'\"":
                quote = ch
            elif ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            i += 1
        tail = re.match(r"\s*-?\}\}", text[i:]) if depth == 0 else None
        if not tail:
            continue
        out.append(text[pos:m.start()])
        pos = i + tail.end()
    out.append(text[pos:])
    return "".join(out)


def render_model(text: str, project: Project | None = None, model_name: str | None = None,
                 force_shims: bool = False, notes: list[str] | None = None) -> str:
    """Plain SQL for one model, or RenderError. A text with no Jinja is returned unchanged."""
    if not _LEFTOVER.search(text):
        return text
    project = project or Project(None)
    env = _make_env(project, model_name, force_shims=force_shims)
    body = _strip_config_calls(_MACRO_BLOCK.sub("", text))   # macros defined in the model file are dropped; the project copy is used
    TemplateError = _need("jinja2.exceptions", "dbt-render").TemplateError
    try:
        out = env.from_string(body).render()
    except _Return as exc:
        raise RenderError("return() used outside a macro") from exc
    except RenderError:
        raise
    except TemplateError as exc:
        raise RenderError(f"{type(exc).__name__}: {exc}") from exc
    except (KeyError, TypeError, AttributeError, ValueError) as exc:
        raise RenderError(f"{type(exc).__name__}: {exc}") from exc
    m = _LEFTOVER.search(out)
    if m:
        raise RenderError(f"Jinja token left after rendering: {out[m.start():m.start() + 40]!r}")
    if not out.strip():
        raise RenderError("rendered to nothing (a macro definition, not a model)")
    eph = env.globals.get("_fixwitness_eph_ctes")
    if eph:
        out = _prepend_ctes(out, eph)
    used = env.globals.get("_fixwitness_shims_used") or []
    if used and notes is not None:
        from fixwitness import dbtshims
        notes.append(dbtshims.render_note(used, project.sql_dialect))
    return out


def render_pair(old_text: str, new_text: str, old_project: Project | None = None, new_project: Project | None = None,
                model_name: str | None = None, force_shims: bool = False) -> tuple[str, str]:
    return (render_model(old_text, old_project, model_name, force_shims=force_shims),
            render_model(new_text, new_project or old_project, model_name, force_shims=force_shims))
