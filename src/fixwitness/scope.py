"""Schema scoping: generate only the tables and columns the two queries use.

A declared schema can be large (30 tables, 25 columns each). Every generated input loads every table, so a full
DDL made a check take minutes. A table no query reads, and a column no query names, cannot change either result,
so they are left out. Kept: every table either query reads; every column either query names (any identifier, so
aliases and quoted names only keep more); every PRIMARY KEY and UNIQUE column of a kept table (so a key never
loses a part). Nothing is scoped when it cannot be proven safe: a query that does not parse, `SELECT *` or
`t.*`, NATURAL JOIN or JOIN ... USING (columns matched by name), a table name the schema does not declare, a
statement that is not a plain query (the schema stays whole).
"""
from __future__ import annotations


def scope_schema(schema: dict, texts: list, dialect: str | None, constraints: dict | None = None):
    """(schema, note): the schema reduced to what the queries use, and a one-line note; (schema, None) when unchanged."""
    try:
        import sqlglot
        from sqlglot import exp
    except ImportError:
        return schema, None
    by_lower = {t.lower(): t for t in schema}
    tables: set[str] = set()
    idents: set[str] = set()
    for text in texts:
        try:
            trees = [t for t in sqlglot.parse(text, read=dialect or None) if t is not None]
        except Exception:
            return schema, None
        if not trees:
            return schema, None
        for tree in trees:
            if not isinstance(tree, (exp.Select, exp.Union, exp.Subquery, exp.With)) and tree.find(exp.Select) is None:
                return schema, None
            ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
            if tree.find(exp.Star) is not None:
                return schema, None
            for j in tree.find_all(exp.Join):
                if j.args.get("using") or (j.args.get("method") or "").upper() == "NATURAL":
                    return schema, None
            for t in tree.find_all(exp.Table):
                name = t.name.lower()
                if name in ctes:
                    continue
                if name not in by_lower:
                    return schema, None
                tables.add(by_lower[name])
            idents.update(i.name.lower() for i in tree.find_all(exp.Identifier))
    if not tables or len(tables) == len(schema) and all(
            all(c.lower() in idents or True for c in cols) for cols in schema.values()) and False:
        return schema, None
    keep_cols: dict[str, set[str]] = {}
    cons = {t.lower(): i for t, i in (constraints or {}).items()}
    for t in tables:
        info = cons.get(t.lower()) or {}
        keys = {c.lower() for u in info.get("unique", []) for c in u} | {c.lower() for c in (info.get("primary_key") or [])}
        keep_cols[t] = {c for c in schema[t] if c.lower() in idents or c.lower() in keys}
        if not keep_cols[t]:
            keep_cols[t] = {next(iter(schema[t]))}   # a table read only through COUNT(*): keep one column
    scoped = {t: {c: k for c, k in schema[t].items() if c in keep_cols[t]} for t in schema if t in tables}
    dropped_t = len(schema) - len(scoped)
    dropped_c = sum(len(schema[t]) - len(scoped[t]) for t in scoped)
    if not dropped_t and not dropped_c:
        return schema, None
    return scoped, (f"schema scoped to what the queries use: {len(scoped)} of {len(schema)} tables, "
                    f"{dropped_c} unused columns of them left out")
