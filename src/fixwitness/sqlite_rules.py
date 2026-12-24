"""SQL written for SQLite (`--dialect sqlite`), run on DuckDB: what is translated and what is refused.

Both versions of a query are translated with sqlglot and run on DuckDB, so a verdict is only as good as the
translation. SQLite differs from DuckDB in many small ways (dynamic typing, ASCII-only case folding, its own
rounding, a lax GROUP BY). A construct is therefore allowed only when it was measured to give the same result on
both engines (tests/test_sqlite_dialect.py runs each one on a real SQLite); every other function or construct is a
reason, and any reason makes the verdict "no verdict" (UNSURE), never a PASS.

Translated (each has a test where old and new differ only under SQLite's rules):
  * integer / integer: SQLite truncates (7 / 2 = 3), DuckDB `/` is a float. Both operands known integers (from
    the schema, a literal, COUNT, a cast): `//`. Either operand surely float (`100.0 * x / y`): a real division
    on both. Anything else: a reason (operand types unknown).
  * float division by zero: SQLite gives NULL, DuckDB inf. The divisor is wrapped in NULLIF(.., 0) (semantics.py).
  * iif(c, a, b): CASE WHEN (sqlglot).
  * ORDER BY without NULLS FIRST/LAST: SQLite sorts NULL as the smallest value; sqlglot writes NULLS FIRST (ASC).
  * a bare column in a GROUP BY query (SQLite takes it from an arbitrary row): when the column's table has its
    PRIMARY KEY among the GROUP BY columns the value is the same on every row of the group, so it becomes
    ANY_VALUE(col) (named as before). Otherwise a reason: SQLite's choice of row is not reproduced.

Refused (reason): LIKE / GLOB (SQLite: ASCII case-insensitive), ROUND with digits (SQLite rounds the binary value,
DuckDB the decimal text: 2.675 -> 2.67 against 2.68), `%` on a non-integer, CAST to INTEGER from a float (SQLite
truncates, DuckDB rounds) or from text, date and time functions (SQLite works on text), TOTAL, GROUP_CONCAT,
TYPEOF, ROWID, `||` on non-text, a comparison between a text and a numeric column or literal (SQLite type
affinity), and any function not in ALLOWED_FUNCTIONS.
"""
from __future__ import annotations

import re

ALLOWED_FUNCTIONS = {
    "COUNT", "SUM", "AVG", "MIN", "MAX", "ABS", "ROUND", "COALESCE", "IFNULL", "NULLIF", "IIF",
    "ROW_NUMBER", "RANK", "DENSE_RANK", "LAG", "LEAD", "FIRST_VALUE", "LAST_VALUE", "NTILE", "CUME_DIST",
    "PERCENT_RANK", "ANY_VALUE",
}
_DATE_FUNCS = re.compile(r"\b(strftime|julianday|unixepoch|datetime|date|time|timediff|current_(?:date|time|timestamp))\b",
                         re.I)
_STRINGS = re.compile(r"'(?:[^']|'')*'")


def _strip(text: str) -> str:
    return _STRINGS.sub("''", text)


def gate_reasons(texts: list, schema: dict) -> list:
    """Reasons a DuckDB run of SQLite SQL may not match SQLite. Empty: every construct was measured to agree."""
    import sqlglot
    from sqlglot import exp
    from fixwitness.semantics import _kind, _kinds, float_valued
    kinds = _kinds(schema)
    reasons: list[str] = []

    def add(r: str) -> None:
        if r not in reasons:
            reasons.append(r)

    for text in texts:
        if _DATE_FUNCS.search(_strip(text)):
            add("sqlite: date and time functions work on text dates in SQLite; not reproduced on DuckDB")
        try:
            trees = [t for t in sqlglot.parse(text, read="sqlite") if t is not None]
        except Exception:
            continue
        for tree in trees:
            for node in tree.walk():
                node = node[0] if isinstance(node, tuple) else node
                if isinstance(node, (exp.Like, exp.ILike, exp.Glob)):
                    add("sqlite: LIKE/GLOB are ASCII case-insensitive in SQLite and case-sensitive in DuckDB")
                elif isinstance(node, exp.Round):
                    if node.args.get("decimals") is not None:
                        add("sqlite: ROUND with digits rounds the binary value in SQLite and the decimal text in DuckDB "
                            "(2.675 gives 2.67 against 2.68)")
                elif isinstance(node, exp.Mod):
                    if _kind(node.this, kinds) != "integer" or _kind(node.expression, kinds) != "integer":
                        add("sqlite: % on a value not known to be an integer (SQLite casts to integer first)")
                elif isinstance(node, (exp.Cast, exp.TryCast)):
                    dt = node.to
                    tn = (dt.this.name if isinstance(dt, exp.DataType) and hasattr(dt.this, "name") else str(dt)).upper()
                    if not (tn in ("REAL", "DOUBLE", "FLOAT") and _kind(node.this, kinds) in ("integer", "number")):
                        add(f"sqlite: CAST AS {tn} is not reproduced (SQLite truncates a float and reads leading digits "
                            "of text; DuckDB rounds or raises)")
                elif isinstance(node, exp.DPipe):
                    if not (_kind(node.this, kinds) == "text" and _kind(node.expression, kinds) == "text"):
                        add("sqlite: || on a value not known to be text")
                elif isinstance(node, exp.Pseudocolumn) or (isinstance(node, exp.Column) and node.name.lower() == "rowid"):
                    add("sqlite: ROWID is not reproduced")
                elif isinstance(node, (exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE)):
                    a, b = _kind(node.this, kinds), _kind(node.expression, kinds)
                    if {a, b} & {"text"} and {a, b} & {"integer", "number"}:
                        add("sqlite: a text value compared with a number (SQLite type affinity decides, DuckDB casts)")
                elif isinstance(node, exp.Func) and not isinstance(node, (exp.Binary, exp.Unary, exp.Exists)):
                    name = (node.sql_name() if not isinstance(node, exp.Anonymous) else node.name).upper()
                    if isinstance(node, (exp.Case, exp.If, exp.Coalesce, exp.Nullif, exp.Window, exp.Cast, exp.TryCast,
                                         exp.Round, exp.Mod, exp.DPipe)):
                        pass
                    elif isinstance(node, (exp.Min, exp.Max)) and node.expressions:
                        add(f"sqlite: {name} with several arguments is a scalar function in SQLite, an aggregate in DuckDB")
                    elif name not in ALLOWED_FUNCTIONS and type(node).__name__.upper() not in ALLOWED_FUNCTIONS:
                        add(f"sqlite: function {name} has not been checked against SQLite")
            reasons.extend(r for r in bare_column_reasons(tree, schema, None, rewrite=False) if r not in reasons)
    return reasons


# ---------------------------------------------------------------------------- bare columns in GROUP BY

def _agg_free(node):
    """Columns of `node` that are not inside an aggregate function (nor in a nested SELECT)."""
    from sqlglot import exp
    out = []

    def walk(n, in_agg):
        if isinstance(n, exp.Select) or isinstance(n, exp.Subquery):
            return
        if isinstance(n, exp.Column) and not in_agg:
            out.append(n)
        agg = in_agg or isinstance(n, exp.AggFunc)
        for child in n.iter_expressions():
            walk(child, agg)

    walk(node, False)
    return out


def bare_column_reasons(tree, schema: dict, primary_keys: dict | None, rewrite: bool) -> list:
    """Find (and, with `rewrite`, wrap in ANY_VALUE) the bare columns of every aggregate SELECT in the tree."""
    from sqlglot import exp
    reasons: list[str] = []
    pks = {t.lower(): [c.lower() for c in (i.get("primary_key") or [])] for t, i in (primary_keys or {}).items()}
    tcols = {t.lower(): {c.lower() for c in cols} for t, cols in (schema or {}).items()}
    ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    for select in list(tree.find_all(exp.Select)):
        group = select.args.get("group")
        has_agg = any(_own_scope(n, select) for n in select.find_all(exp.AggFunc))
        if group is None and not has_agg:
            continue
        # sources of this SELECT: alias -> real table name (None for a CTE, subquery or unknown source)
        sources: dict[str, str | None] = {}
        frm = select.args.get("from_") or select.args.get("from")   # the key differs between sqlglot versions
        froms = [frm.this] if frm is not None else []
        froms += [j.this for j in select.args.get("joins") or []]
        for src in froms:
            if isinstance(src, exp.Table):
                real = src.name.lower()
                sources[(src.alias or src.name).lower()] = real if real in tcols and real not in ctes else None
            else:
                sources[(getattr(src, "alias", "") or "").lower()] = None
        projections = select.expressions
        aliases = {p.alias.lower(): p.this for p in projections if isinstance(p, exp.Alias)}
        keys = []   # group expressions, resolved through ordinals and output aliases
        for g in (group.expressions if group is not None else []):
            if isinstance(g, exp.Literal) and not g.is_string and g.name.isdigit() and 0 < int(g.name) <= len(projections):
                p = projections[int(g.name) - 1]
                g = p.this if isinstance(p, exp.Alias) else p
            elif isinstance(g, exp.Column) and not g.table and g.name.lower() in aliases:
                g = aliases[g.name.lower()]
            keys.append(g)
        key_sql = {k.sql() for k in keys}

        def owner(col):
            """The alias of the source a column belongs to, or None when that cannot be told."""
            if col.table:
                return col.table.lower() if col.table.lower() in sources else None
            owners = [a for a, t in sources.items() if t and col.name.lower() in tcols.get(t, ())]
            return owners[0] if len(owners) == 1 and not any(t is None for t in sources.values()) else None

        key_cols = {(owner(k), k.name.lower()) for k in keys if isinstance(k, exp.Column)}

        def determined(col) -> bool:
            a = owner(col)
            t = sources.get(a) if a is not None else None
            return bool(t and pks.get(t) and all((a, c) in key_cols for c in pks[t]))

        def grouped(col) -> bool:
            a = owner(col)
            if a is not None and (a, col.name.lower()) in key_cols:
                return True
            n = col   # inside a GROUP BY expression, e.g. COALESCE(a, b) grouped and selected as is
            while n is not None and n is not select:
                if n.sql() in key_sql:
                    return True
                n = n.parent
            return False

        scopes = [(p.this if isinstance(p, exp.Alias) else p, p, True) for p in projections]
        for clause in ("having", "order"):
            c = select.args.get(clause)
            if c is not None:
                scopes.append((c, c, False))
        for expr, holder, projected in scopes:
            for col in _agg_free(expr):
                if not projected and not col.table and col.name.lower() in aliases:
                    continue   # HAVING / ORDER BY naming an output column
                if grouped(col):
                    continue
                if determined(col):
                    if rewrite:
                        _wrap_any_value(col, expr, holder if projected else None)
                    continue
                reasons.append("sqlite: a column that is neither grouped nor aggregated (" + col.sql() + "): SQLite "
                               "takes it from an arbitrary row of the group, which is not reproduced "
                               "(it is only safe when the table's PRIMARY KEY is in the GROUP BY)")
    return list(dict.fromkeys(reasons))


def _own_scope(agg, select) -> bool:
    from sqlglot import exp
    n = agg.parent
    while n is not None and n is not select:
        if isinstance(n, (exp.Select, exp.Subquery)):
            return False
        n = n.parent
    return n is select


def _wrap_any_value(col, expr, holder) -> None:
    from sqlglot import exp
    wrapped = exp.AnyValue(this=col.copy())
    if col is expr and holder is not None and not isinstance(holder, exp.Alias):   # a plain output column keeps its name
        holder.replace(exp.Alias(this=wrapped, alias=exp.to_identifier(col.name)))
    else:
        col.replace(wrapped)


def rewrite(text: str, schema: dict, primary_keys: dict | None) -> tuple[str, list]:
    """(text, notes): the query with every PRIMARY-KEY-determined bare column wrapped in ANY_VALUE (see the module doc)."""
    import sqlglot
    try:
        trees = [t for t in sqlglot.parse(text, read="sqlite") if t is not None]
    except Exception:
        return text, []
    if len(trees) != 1:
        return text, []
    tree = trees[0]
    before = tree.sql(dialect="sqlite")
    bare_column_reasons(tree, schema, primary_keys, rewrite=True)
    after = tree.sql(dialect="sqlite")
    if after == before:
        return text, []
    return after, ["sqlite: columns that are not grouped are taken as ANY_VALUE because the table's PRIMARY KEY is in the "
                   "GROUP BY (the value is the same on every row of the group)"]
