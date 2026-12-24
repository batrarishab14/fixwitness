"""A schema for `verify --project` read from the dbt catalog (`dbt docs generate` writes target/catalog.json).

The catalog lists every column of every model, seed and source as the warehouse has it. Without it the schema is
inferred from the SQL, which fails for a model that selects unqualified columns from several tables. Only the tables
the two queries read are written out, so the generated inputs stay small. Nothing is guessed: if one table the
queries read is not in the catalog (or has a column without a type), the caller falls back to inference and says why.
"""
from __future__ import annotations

import json
from pathlib import Path

NO_CATALOG_HINT = ("run `dbt docs generate` in the project (it writes target/catalog.json with every column of the tables "
                   "the model reads) or pass --catalog FILE, and fixwitness builds the schema itself")


def find_catalog(explicit: str | None, projects=(), manifests=()) -> Path | None:
    """--catalog FILE, else catalog.json next to a given manifest, else <project>/target/catalog.json."""
    if explicit:
        p = Path(explicit)
        return p if p.is_file() else None
    for m in manifests:
        if m and not isinstance(m, dict) and (Path(m).parent / "catalog.json").is_file():
            return Path(m).parent / "catalog.json"
    for proj in projects:
        if proj and (Path(proj) / "target" / "catalog.json").is_file():
            return Path(proj) / "target" / "catalog.json"
    return None


def _tables_read(texts, dialect) -> list[tuple[str | None, str]]:
    import sqlglot
    from sqlglot import exp
    found: dict[tuple[str | None, str], None] = {}
    for text in texts:
        for tree in sqlglot.parse(text, read=dialect or None):
            if tree is None:
                continue
            ctes = {c.alias.lower() for c in tree.find_all(exp.CTE)}
            for t in tree.find_all(exp.Table):
                if not t.name:
                    continue
                schema = (t.db or "").lower() or None
                if schema is None and t.name.lower() in ctes:
                    continue
                found[(schema, t.name.lower())] = None
    return list(found)


def schema_from_catalog(catalog: Path, texts, dialect: str | None) -> tuple[str | None, str]:
    """(CREATE TABLE text for the tables `texts` read, a note) or (None, why not)."""
    try:
        cat = json.loads(Path(catalog).read_text(encoding="utf-8"))
        wanted = _tables_read(texts, dialect)
    except Exception as exc:
        return None, f"{Path(catalog).name} could not be used ({type(exc).__name__}: {str(exc)[:120]})"
    if not wanted:
        return None, "the queries read no table"
    by_rel: dict[tuple[str, str], dict] = {}
    by_name: dict[str, list[dict]] = {}
    for section in ("nodes", "sources"):
        for node in (cat.get(section) or {}).values():
            meta = node.get("metadata") or {}
            name = str(meta.get("name") or "").lower()
            if not name or not node.get("columns"):
                continue
            by_rel[(str(meta.get("schema") or "").lower(), name)] = node
            by_name.setdefault(name, []).append(node)
    ddl: list[str] = []
    for schema, name in wanted:
        node = by_rel.get((schema, name)) if schema else None
        if node is None and schema is None and len(by_name.get(name, [])) == 1:
            node = by_name[name][0]
        if node is None:
            return None, f"{name} is not in {Path(catalog).name} (or is ambiguous there)"
        cols = []
        for cname, meta in sorted(node["columns"].items(), key=lambda kv: (kv[1] or {}).get("index", 0)):
            ctype = str((meta or {}).get("type") or "").strip()
            if not ctype:
                return None, f"column {name}.{cname} has no type in {Path(catalog).name}"
            cols.append(f'"{(meta or {}).get("name") or cname}" {ctype}')
        qual = f"{schema}." if schema else ""
        ddl.append(f"CREATE TABLE {qual}{name} ({', '.join(cols)});")
    return "\n".join(ddl), f"schema read from {Path(catalog).name}: {', '.join(n for _, n in wanted)}"
