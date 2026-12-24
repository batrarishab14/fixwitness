"""Drop the housekeeping around a single statement that the checker already understands.

Many SQL repos keep each model as `DROP TABLE IF EXISTS t; CREATE TABLE t AS SELECT ...` (or BEGIN/COMMIT, SET around
one statement). The DROP, SET and transaction statements compute nothing. When exactly one statement is left and it is
a query, a CREATE TABLE/VIEW ... AS SELECT or an INSERT ... SELECT, that statement is returned and the existing
CREATE/INSERT handling compares its SELECT. Anything else (UPDATE, DDL with columns, GRANT, functions, several
queries) is left alone, so the file is still refused as before.
"""
from __future__ import annotations

_HARMLESS = ("Drop", "Set", "Commit", "Transaction", "Use")


def unwrap(sql: str, dialect: str | None) -> tuple[str, str | None]:
    """(sql to compare, note) -- the input unchanged and no note when the file is not such a script."""
    try:
        import sqlglot
        from sqlglot import exp
        trees = [t for t in sqlglot.parse(sql, read=dialect or None) if t is not None]
    except Exception:
        return sql, None
    keep, wrapped = [], False
    for t in trees:
        name = type(t).__name__
        if isinstance(t, exp.Drop) or name in _HARMLESS or isinstance(t, exp.Command) and name == "Command" and \
                str(t.this).upper() in ("BEGIN", "COMMIT", "SET"):
            wrapped = True
            continue
        if (isinstance(t, exp.Create) and str(t.args.get("kind") or "").upper() in ("TABLE", "VIEW")
                and isinstance(t.expression, exp.Query)) or isinstance(t, (exp.Query, exp.Insert)) and \
                isinstance(getattr(t, "expression", None), exp.Query) or isinstance(t, exp.Query):
            keep.append(t)
        else:
            return sql, None
    if len(keep) != 1 or not wrapped:
        return sql, None
    return keep[0].sql(dialect=dialect or None), "DROP/SET/transaction statements around the query were ignored"
