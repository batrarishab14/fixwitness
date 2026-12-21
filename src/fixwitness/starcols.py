"""Learn column names and order for SELECT * tables from a dbt manifest or model SQL."""
from __future__ import annotations

import json
import re
from pathlib import Path

_JINJA_COMMENT_RE = re.compile(r"\{#.*?#\}", re.DOTALL)
_JINJA_REF_RE = re.compile(r"\{\{-?\s*ref\s*\(([^)]*)\)\s*-?\}\}")
_JINJA_SOURCE_RE = re.compile(r"\{\{-?\s*source\s*\(([^)]*)\)\s*-?\}\}")
_JINJA_EXPR_RE = re.compile(r"\{\{.*?\}\}|\{%.*?%\}", re.DOTALL)
_STR_LIT_RE = re.compile(r"""['"]([^'"]+)['"]""")

_KIND_TO_SQL = {
    "integer": "INTEGER",
    "int": "INTEGER",
    "number": "DOUBLE",
    "numeric": "DOUBLE",
    "float": "DOUBLE",
    "boolean": "BOOLEAN",
    "bool": "BOOLEAN",
    "date": "DATE",
    "timestamp": "TIMESTAMP",
    "text": "TEXT",
    "string": "TEXT",
}


def _project_root(proj) -> Path | None:
    if proj is None:
        return None
    root = getattr(proj, "root", proj)
    return Path(root) if root else None


def _load_manifest(manifest, project_old, project_new) -> dict | None:
    if isinstance(manifest, dict):
        return manifest
    if isinstance(manifest, (str, Path)):
        try:
            data = json.loads(Path(manifest).read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else None
        except (OSError, ValueError):
            return None
    for proj in (project_new, project_old):
        graph = getattr(proj, "graph", None)
        if isinstance(graph, dict):
            return graph
    return None


def _find_manifest_node(manifest_dict: dict | None, table_name: str) -> dict | None:
    if not isinstance(manifest_dict, dict):
        return None
    target = table_name.lower()
    nodes = manifest_dict.get("nodes") or {}
    if isinstance(nodes, dict):
        for node in nodes.values():
            if not isinstance(node, dict) or node.get("resource_type") != "model":
                continue
            if str(node.get("alias") or "").lower() == target or str(node.get("name") or "").lower() == target:
                return node
        for node in nodes.values():
            if not isinstance(node, dict) or node.get("resource_type") in ("model", "test", "analysis"):
                continue
            if str(node.get("alias") or "").lower() == target or str(node.get("name") or "").lower() == target:
                return node
    sources = manifest_dict.get("sources") or {}
    if isinstance(sources, dict):
        for node in sources.values():
            if not isinstance(node, dict):
                continue
            if str(node.get("identifier") or "").lower() == target or str(node.get("name") or "").lower() == target:
                return node
    return None


def _manifest_columns(node: dict | None) -> list[str] | None:
    if not isinstance(node, dict):
        return None
    cols = node.get("columns")
    if not isinstance(cols, dict) or not cols:
        return None
    names: list[str] = []
    for key, val in cols.items():
        if isinstance(val, dict) and val.get("name"):
            names.append(str(val["name"]))
        elif key:
            names.append(str(key))
    return names or None


def _ref_or_source_name(match: re.Match[str]) -> str:
    pos = [part for part in match.group(1).split(",") if "=" not in part]
    lits = _STR_LIT_RE.findall(",".join(pos))
    return lits[-1] if lits else "NULL"


def _replace_jinja_with_null(text: str, ref_placeholder: str | None = None) -> str:
    out = _JINJA_COMMENT_RE.sub("", text)
    if ref_placeholder is not None:
        out = _JINJA_REF_RE.sub(ref_placeholder, out)
        out = _JINJA_SOURCE_RE.sub(ref_placeholder, out)
    return _JINJA_EXPR_RE.sub(" NULL ", out)


def _sanitize_query_for_star_tables(sql_text: str) -> str:
    out = _JINJA_COMMENT_RE.sub("", sql_text)
    out = _JINJA_REF_RE.sub(_ref_or_source_name, out)
    out = _JINJA_SOURCE_RE.sub(_ref_or_source_name, out)
    return _JINJA_EXPR_RE.sub(" NULL ", out)


def _is_star_expr(expr) -> bool:
    from sqlglot import exp
    return isinstance(expr, exp.Star) or (isinstance(expr, exp.Column) and isinstance(expr.this, exp.Star))


def _star_tables(sql_text: str, dialect: str | None = None) -> list[str]:
    if not sql_text or not sql_text.strip():
        return []
    try:
        import sqlglot
        from sqlglot import exp
        from sqlglot.optimizer.scope import build_scope
    except ImportError:
        return []
    sanitized = _sanitize_query_for_star_tables(sql_text)
    try:
        trees = sqlglot.parse(sanitized, read=dialect)
    except Exception:
        return []
    found: list[str] = []
    seen: set[str] = set()

    def add_name(name: str) -> None:
        if name and name.lower() not in seen:
            seen.add(name.lower())
            found.append(name)

    for tree in trees:
        if tree is None:
            continue
        try:
            root = build_scope(tree)
        except Exception:
            continue
        if root is None:
            continue
        for scope in root.traverse():
            if not isinstance(scope.expression, exp.Select):
                continue
            for star in scope.expression.find_all(exp.Star):
                if star.find_ancestor(exp.Select) is not scope.expression or isinstance(star.parent, exp.Count):
                    continue
                if isinstance(star.parent, exp.Column) and star.parent.table:
                    src = scope.selected_sources.get(star.parent.table)
                    if src is None:
                        for k, v in scope.selected_sources.items():
                            if k.lower() == star.parent.table.lower():
                                src = v
                                break
                    if src is not None and isinstance(src[1], exp.Table):
                        add_name(src[1].name)
                else:
                    for s in scope.sources.values():
                        if isinstance(s, exp.Table):
                            add_name(s.name)
    return found



def _find_model_sql(table_name: str, node: dict | None, project_dirs: list[Path], model_name: str | None) -> str | None:
    if model_name and table_name.lower() == model_name.lower():
        return None
    if node is not None:
        if node.get("resource_type") != "model":
            return None
        raw = node.get("raw_code") or node.get("raw_sql")
        if isinstance(raw, str) and raw.strip():
            return raw
        rel = node.get("original_file_path")
        if rel:
            for root in project_dirs:
                cand = root / str(rel)
                if cand.is_file():
                    try:
                        return cand.read_text(encoding="utf-8")
                    except OSError:
                        continue
        return None
    for root in project_dirs:
        models_dir = root / "models"
        if not models_dir.is_dir():
            continue
        for cand in sorted(models_dir.rglob(f"{table_name}.sql")):
            if cand.is_file():
                try:
                    return cand.read_text(encoding="utf-8")
                except OSError:
                    continue
    return None



def _match_source_in_select(sel, target_name: str):
    target = target_name.lower()
    cands = []
    from_ = sel.args.get("from_") or sel.args.get("from")
    if from_ is not None and from_.this is not None:
        cands.append(from_.this)
    for join in (sel.args.get("joins") or []):
        if join.this is not None:
            cands.append(join.this)
    for cand in cands:
        if str(cand.alias_or_name or "").lower() == target:
            return cand
        if getattr(cand, "name", "") and str(cand.name).lower() == target:
            return cand
    return None




def _extract_final_columns(sql_text: str, dialect: str | None = None, max_depth: int = 4) -> list[str] | None:
    try:
        import sqlglot
        from sqlglot import exp
    except ImportError:
        return None
    tree = None
    for placeholder in (None, "_fw_jinja_src"):
        cleaned = _replace_jinja_with_null(sql_text, ref_placeholder=placeholder)
        try:
            tree = sqlglot.parse_one(cleaned, read=dialect)
            break
        except Exception:
            tree = None
    if tree is None:
        return None
    ctes: dict[str, object] = {}
    with_ = tree.args.get("with_") or tree.args.get("with")
    if with_ is not None:
        for cte in (with_.expressions or []):
            if isinstance(cte, exp.CTE) and cte.alias_or_name:
                ctes[cte.alias_or_name.lower()] = cte

    def follow(sel, depth: int) -> list[str] | None:
        if depth > max_depth:
            return None
        while isinstance(sel, (exp.Subquery, exp.Paren)):
            sel = sel.this
        if isinstance(sel, exp.SetOperation):
            return follow(sel.this, depth + 1)
        if not isinstance(sel, exp.Select):
            return None
        exprs = list(sel.expressions or [])
        if not exprs:
            return None
        if len(exprs) == 1 and _is_star_expr(exprs[0]):
            proj = exprs[0]
            src = None
            if isinstance(proj, exp.Column) and proj.table:
                src = _match_source_in_select(sel, proj.table)
            else:
                if sel.args.get("joins"):
                    return None
                from_ = sel.args.get("from_") or sel.args.get("from")
                src = from_.this if from_ is not None else None
            if isinstance(src, exp.Subquery):
                return follow(src.this, depth + 1)
            if isinstance(src, exp.Table):
                cte = ctes.get(src.name.lower())
                if cte is None:
                    return None
                if cte.alias_column_names:
                    return list(cte.alias_column_names)
                return follow(cte.this, depth + 1)
            return None
        if any(_is_star_expr(p) for p in exprs):
            return None
        names: list[str] = []
        for p in exprs:
            name = p.alias_or_name
            if not name:
                return None
            names.append(name)
        if len({n.lower() for n in names}) != len(names):
            return None
        return names

    return follow(tree, 0)



def expand(project_old, project_new, manifest, model_name: str | None, sql_text: str,
           dialect: str | None = None) -> dict[str, list[str] | None]:
    """Return {table_name: [column names in order] | None} for tables read with SELECT * in sql_text."""
    tables = _star_tables(sql_text, dialect=dialect)
    if not tables:
        return {}
    manifest_dict = _load_manifest(manifest, project_old, project_new)
    project_dirs: list[Path] = []
    for proj in (project_new, project_old):
        root = _project_root(proj)
        if root is not None and root not in project_dirs:
            project_dirs.append(root)
    result: dict[str, list[str] | None] = {}
    for tbl in tables:
        node = _find_manifest_node(manifest_dict, tbl)
        cols = _manifest_columns(node)
        if cols is not None:
            result[tbl] = cols
            continue
        model_sql = _find_model_sql(tbl, node, project_dirs, model_name)
        if model_sql is not None:
            result[tbl] = _extract_final_columns(model_sql, dialect=dialect, max_depth=4)
        else:
            result[tbl] = None
    return result



def format_schema_template(schema: dict[str, dict[str, str]], unresolved: list[str]) -> str:
    """Build a CREATE TABLE template listing known columns with /* kind */ placeholders."""
    blocks: list[str] = []
    names = sorted(set(unresolved) | set(schema))
    for tbl in names:
        cols = schema.get(tbl) or {}
        if cols:
            lines = [f"  {c} {_KIND_TO_SQL.get(str(k).lower(), 'TEXT')} /* kind */" for c, k in cols.items()]
            blocks.append(f"CREATE TABLE {tbl} (\n" + ",\n".join(lines) + "\n);")
        else:
            blocks.append(f"-- TODO: replace with real columns for {tbl}\nCREATE TABLE {tbl} (\n  col_1 TEXT /* kind */\n);")
    return "\n\n".join(blocks) + "\n"



def write_schema_template(path: str | Path, schema: dict[str, dict[str, str]], unresolved: list[str]) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(format_schema_template(schema, unresolved), encoding="utf-8")
    return out
