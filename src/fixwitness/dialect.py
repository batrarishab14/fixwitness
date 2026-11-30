"""Which SQL dialect a project is written for, found without being told, and always said.

Sources, in order: the dbt manifest's adapter, the dbt profile's adapter (profiles.yml), and, for plain SQL,
words only one dialect has. Every source must name exactly one dialect: two adapters in one profile, or a
file with markers of two dialects, find nothing (and the report says so). The result is translated with
sqlglot to the engine that runs the check, as `--dialect` does; a dialect found here is checked on the
original's SQL first, and dropped (with a note) when sqlglot cannot translate it.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

# dbt adapter type -> sqlglot dialect (None: the check's own engine already speaks it)
ADAPTER_DIALECT = {
    "snowflake": "snowflake", "bigquery": "bigquery", "postgres": "postgres", "redshift": "redshift",
    "databricks": "databricks", "spark": "spark", "sqlserver": "tsql", "fabric": "tsql", "synapse": "tsql",
    "trino": "trino", "athena": "athena", "presto": "presto", "mysql": "mysql", "clickhouse": "clickhouse",
    "oracle": "oracle", "starrocks": "starrocks", "doris": "doris", "teradata": "teradata", "duckdb": None,
    "sqlite": None,
}

# Words only one dialect has. `::` casts, ILIKE, QUALIFY and the like are shared by several and are not here.
MARKERS: dict[str, list[tuple[str, str]]] = {
    "snowflake": [(r"\blateral\s+flatten\s*\(", "LATERAL FLATTEN"), (r"\bobject_construct\s*\(", "OBJECT_CONSTRUCT"),
                  (r"\b(?:zeroifnull|nullifzero)\s*\(", "ZEROIFNULL"), (r"\btry_to_(?:number|date|timestamp|decimal)\s*\(",
                                                                   "TRY_TO_*"), (r"\bto_varchar\s*\(", "TO_VARCHAR"),
                  (r"\bsplit_part\s*\([^)]*\)\s*::", "SPLIT_PART(...)::"), (r"\bparse_json\s*\([^)]*\)\s*:\s*\w", "col:path")],
    "bigquery": [(r"`[\w-]+\.[\w-]+\.[\w-]+`", "`project.dataset.table`"), (r"\bsafe_cast\s*\(", "SAFE_CAST"),
                 (r"\bsafe_divide\s*\(", "SAFE_DIVIDE"), (r"\bstruct\s*<", "STRUCT<"), (r"\bformat_date\s*\(", "FORMAT_DATE"),
                 (r"\bcurrent_date\s*\(\s*['\"]", "CURRENT_DATE('tz')"), (r"\bgenerate_date_array\s*\(", "GENERATE_DATE_ARRAY")],
    "tsql": [(r"\bselect\s+(?:distinct\s+)?top\s*\(?\s*\d+", "SELECT TOP n"), (r"\bgetdate\s*\(\s*\)", "GETDATE()"),
             (r"\bcross\s+apply\b", "CROSS APPLY"), (r"\bwith\s*\(\s*nolock\s*\)", "WITH (NOLOCK)"),
             (r"\[[A-Za-z_][\w ]*\]\s*\.\s*\[", "[schema].[table]"), (r"\bnvarchar\s*\(", "NVARCHAR(n)")],
    "databricks": [(r"\busing\s+delta\b", "USING DELTA"), (r"\bdelta\.`", "delta.`path`"), (r"\bzorder\s+by\b", "ZORDER BY")],
}


def sqlglot_dialect(adapter: str | None) -> str | None:
    """The sqlglot dialect for a dbt adapter type, or None (the engine's own SQL, or unknown)."""
    if not adapter:
        return None
    name = ADAPTER_DIALECT.get(adapter.lower(), adapter.lower())
    if name is None:
        return None
    try:
        from sqlglot.dialects.dialect import Dialect
    except ImportError:  # the caller says sqlglot is needed
        return name
    try:
        Dialect.get_or_raise(name)
    except Exception:
        return None
    return name


def _yaml(path: Path) -> dict | None:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    try:
        import yaml
        data = yaml.safe_load(text)
        return data if isinstance(data, dict) else None
    except ImportError:
        pass
    except Exception:
        return None
    # No PyYAML: read the one profile's `type:` lines (the layout dbt documents).
    data: dict = {}
    top = None
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = re.match(r"^([\w.-]+)\s*:", line)
        if m and not line.startswith((" ", "\t")):
            top = m.group(1)
            data[top] = {"outputs": {}}
            continue
        m = re.match(r"^\s+.*?\btype\s*:\s*['\"]?([\w-]+)", line)  # `type: x` or `dev: {type: x, ...}`
        if m and top:
            data[top]["outputs"][f"output{len(data[top]['outputs'])}"] = {"type": m.group(1)}
    return data


def profile_adapter(profile: str | None, dirs: list[Path]) -> tuple[str | None, str | None]:
    """(adapter type, where it came from), or (None, why none was found) from the first profiles.yml that has the
    profile: in the given folders, then DBT_PROFILES_DIR, then ~/.dbt. None, None: no profiles.yml names it."""
    if not profile:
        return None, None
    places = [d / "profiles.yml" for d in dirs]
    if os.environ.get("DBT_PROFILES_DIR"):
        places.append(Path(os.environ["DBT_PROFILES_DIR"]) / "profiles.yml")
    places.append(Path.home() / ".dbt" / "profiles.yml")
    for path in places:
        data = _yaml(path)
        if not data or not isinstance(data.get(profile), dict):
            continue
        outputs = data[profile].get("outputs") or {}
        types = {n: (o or {}).get("type") for n, o in outputs.items() if isinstance(o, dict)}
        found = {str(t).lower() for t in types.values() if t}
        where = f"profile '{profile}' in {path.name}"
        if len(found) == 1:
            return found.pop(), where + (f" (its {len(types)} targets all use it)" if len(types) > 1 else "")
        if len(found) > 1:
            return None, (f"{where} has targets on different adapters ({', '.join(sorted(found))}), so the dialect "
                          "was not guessed; pass --dialect NAME")
        return None, None
    return None, None


def detect_from_sql(texts: list[str]) -> tuple[str | None, str | None]:
    """(dialect, evidence) when the SQL has words of exactly one dialect (and none of another), else (None, why)."""
    hits: dict[str, list[str]] = {}
    for dialect, markers in MARKERS.items():
        for pattern, label in markers:
            if any(re.search(pattern, t, re.I) for t in texts):
                hits.setdefault(dialect, []).append(label)
    if len(hits) == 1:
        d, labels = next(iter(hits.items()))
        return d, f"the SQL uses {', '.join(labels[:3])}, which only {d} has"
    if len(hits) > 1:
        return None, ("the SQL has words of more than one dialect (" + "; ".join(f"{d}: {', '.join(l[:2])}"
                                                                                 for d, l in hits.items())
                      + "), so the dialect was not guessed; pass --dialect NAME")
    return None, None


def probe(texts: list[str], dialect: str, engine: str, tables: set[str]) -> str | None:
    """None when sqlglot translates every text from the dialect to the engine; else the first error."""
    from fixwitness.sql import SqlError, translate, strip_sql
    for text in texts[:200]:
        try:
            translate(strip_sql(text), dialect, engine, tables)
        except SqlError as exc:
            return str(exc)[:300]
        except Exception as exc:  # a statement fixwitness cannot read at all is not a reason to drop the dialect
            return f"{type(exc).__name__}: {exc}"[:300]
    return None
