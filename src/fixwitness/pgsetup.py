"""`verify --postgres-local --postgres-setup PATH`: give the throwaway server the project's own helper functions.

Real queries call functions their repository defines (`datetime_diff`, `clean_text`, ...). Only CREATE FUNCTION,
TYPE and DOMAIN statements are taken from the files; everything else in them (tables, grants, inserts, SET) is
ignored. They run as the same restricted role as the queries, on the server that is deleted afterwards. A function
whose body names something that changes between runs is not loaded, so a query that calls it gets no verdict.
"""
from __future__ import annotations

import contextlib
import re
from pathlib import Path

_DEFINES = re.compile(r"create\s+(?:or\s+replace\s+)?(function|type|domain)\s+(?:if\s+not\s+exists\s+)?"
                      r"((?:\"[^\"]+\"|\w+)(?:\s*\.\s*(?:\"[^\"]+\"|\w+))?)", re.I)
_CHANGES = re.compile(r"\b(now\s*\(|random\s*\(|clock_timestamp|statement_timestamp|transaction_timestamp|timeofday|"
                      r"current_date|current_time|current_timestamp|localtime|localtimestamp|gen_random_uuid|"
                      r"uuid_generate_v4|nextval\s*\(|age\s*\()", re.I)
_PIECE = re.compile(r"--[^\n]*|/\*.*?\*/|'(?:[^']|'')*'|\"(?:[^\"]|\"\")*\"|(\$(?:[A-Za-z_]\w*)?\$).*?\1|;|.", re.S)


def statements(text: str) -> list[str]:
    """`text` split at the semicolons outside strings, comments and $$ bodies; comments and psql `\\` lines dropped."""
    text = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("\\"))
    out, cur = [], []
    for m in _PIECE.finditer(text):
        piece = m.group(0)
        if piece.startswith(("--", "/*")):
            cur.append(" ")
        elif piece == ";":
            out.append("".join(cur).strip())
            cur = []
        else:
            cur.append(piece)
    out.append("".join(cur).strip())
    return [s for s in out if s]


def read_setup(paths: list[str]) -> list[str]:
    """The function, type and domain definitions in the given .sql files and folders. Raises OSError."""
    found = []
    for given in paths:
        path = Path(given)
        if not path.exists():
            raise FileNotFoundError(f"--postgres-setup: {given} does not exist")
        for file in sorted(path.rglob("*.sql")) if path.is_dir() else [path]:
            text = file.read_text(encoding="utf-8", errors="replace")
            found += [s for s in statements(text) if _DEFINES.match(s)]
    return found


_TABLE = re.compile(r"create\s+(?:or\s+replace\s+)?(?:unlogged\s+|foreign\s+)?table\b", re.I)


def tables_for(folder: str, refs: list, search_path: list) -> str | None:
    """CREATE TABLE statements, column names and types only, for the (schema, table) names in `refs`, taken from the
    .sql files under `folder`. A table that is not there, or is defined more than once with different columns, is left
    out, so the check reports it instead of choosing. Raises OSError."""
    import sqlglot
    from sqlglot import exp
    if not Path(folder).is_dir():
        raise FileNotFoundError(f"--schema: {folder} is not a folder")
    wanted = {table for _, table in refs}
    found: dict = {}
    for file in sorted(Path(folder).rglob("*.sql")):
        text = file.read_text(encoding="utf-8", errors="replace")
        for sql in statements(text):
            if not _TABLE.match(sql) or not any(t in sql.lower() for t in wanted):
                continue
            try:
                tree = sqlglot.parse_one(sql, read="postgres")
            except Exception:
                continue
            if not isinstance(tree, exp.Create) or not isinstance(tree.this, exp.Schema):
                continue
            name = tree.this.this
            if name.name.lower() not in wanted:
                continue
            cols = tuple(f"{c.this.sql(dialect='postgres')} {c.args['kind'].sql(dialect='postgres')}"
                         for c in tree.this.expressions if isinstance(c, exp.ColumnDef) and c.args.get("kind"))
            if cols:
                found.setdefault(name.name.lower(), {}).setdefault(name.db.lower(), set()).add(cols)
    out = []
    for table in sorted(wanted):
        homes = found.get(table, {})
        asked = {db for db, t in refs if t == table and db} or {s for s in search_path if s in homes} or set(homes)
        columns = {c for db in asked for c in homes.get(db, ())}
        if len(columns) == 1:
            out.append(f'CREATE TABLE "{table}" ({", ".join(columns.pop())});')
    return "\n".join(out) or None


def install(con, definitions: list[str]) -> str:
    """Create them on `con`, retrying while that helps (one may need another). Returns a note of what happened."""
    pending, skipped = [], []
    for sql in definitions:
        kind, name = _DEFINES.match(sql).group(1).lower(), _DEFINES.match(sql).group(2)
        if kind == "function" and _CHANGES.search(sql):
            skipped.append(f"{name} (its result can change between runs)")
        else:
            pending.append((name, sql))
    loaded, errors = 0, {}
    with con.cursor() as cur:   # as pg_dump does: a body may read tables that exist only while a query runs
        cur.execute("SET check_function_bodies = off")
    con.commit()
    while pending:
        failed = []
        for name, sql in pending:
            try:
                with con.cursor() as cur:
                    schema = name.rpartition(".")[0].strip()
                    if schema:
                        cur.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
                    cur.execute(sql, prepare=True)   # extended protocol: one statement only
                con.commit()
                loaded += 1
            except Exception as exc:
                con.rollback()
                failed.append((name, sql))
                errors[name] = (str(exc).strip().splitlines() or [type(exc).__name__])[0][:120]
        if len(failed) == len(pending):
            break
        pending = failed
    else:
        failed = []
    skipped += [f"{name} ({errors[name]})" for name, _ in failed]
    with contextlib.suppress(Exception):
        con.rollback()
    note = f"{loaded} of your definitions were created on the test server"
    if skipped:
        note += f"; {len(skipped)} were not, first: {skipped[0]}"
    return note
