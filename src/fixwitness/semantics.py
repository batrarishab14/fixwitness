"""Source-dialect semantics that DuckDB (the local engine) does not share, applied before translation.

Two differences that translation alone hides, because the SQL text is identical on both sides:

* Integer division. Postgres, SQL Server and SQLite give 7 / 2 = 3 for two integers; DuckDB, BigQuery,
  Snowflake and MySQL give 3.5. sqlglot marks such a division `typed`; here, when both operands are
  known integers, it becomes an integer division (`//`, which truncates toward zero like Postgres).
* Case-insensitive comparison. MySQL and SQL Server compare strings case-insensitively by default;
  DuckDB, BigQuery and Postgres do not. `=`, `<>` and `IN` on text are compared as lower(...).

Both are applied only when the operand kinds are known from the schema (a column the schema says is
integer or text, or a literal). What is not modelled is returned as notes, so a verdict never claims
more than was checked: GROUP BY, DISTINCT, ORDER BY, JOIN keys and LIKE under a case-insensitive
collation; trailing-space rules; a column declared with a non-default collation.
"""
from __future__ import annotations

ENABLED = True  # the benchmark baselines switch this off: they stand for a check that only translates
CASE_INSENSITIVE = {"mysql", "tsql"}
_NOT_MODELLED = ("case-insensitive collation is modelled for =, <> and IN only; GROUP BY, DISTINCT, ORDER BY, "
                 "JOIN keys, LIKE and trailing-space rules are not")


def _kinds(schema: dict | None) -> dict[str, str]:
    """{column name: kind} across tables; a name with two different kinds is dropped (ambiguous)."""
    out: dict[str, str | None] = {}
    for cols in (schema or {}).values():
        for c, k in cols.items():
            key = c.lower()
            out[key] = k if out.get(key, k) == k else None
    return {k: v for k, v in out.items() if v}


def _kind(node, kinds: dict[str, str]) -> str | None:
    from sqlglot import exp
    if isinstance(node, (exp.Paren, exp.Neg)):
        return _kind(node.this, kinds)
    if isinstance(node, exp.Literal):
        if node.is_string:
            return "text"
        return "integer" if node.name.lstrip("-").isdigit() else "number"
    if isinstance(node, exp.Column):
        return kinds.get(node.name.lower())
    if isinstance(node, exp.Count):
        return "integer"
    if isinstance(node, (exp.Add, exp.Sub, exp.Mul, exp.Mod)):
        a, b = _kind(node.this, kinds), _kind(node.expression, kinds)
        return "integer" if a == b == "integer" else None
    return None


def adjust(tree, dialect: str | None, schema: dict | None):
    """Return (tree, notes). The tree is changed in place."""
    from sqlglot import exp
    notes: list[str] = []
    if not ENABLED:
        return tree, notes
    d = (dialect or "").lower()
    kinds = _kinds(schema)
    if not kinds:
        return tree, notes
    for div in list(tree.find_all(exp.Div)):
        if div.args.get("typed") and _kind(div.this, kinds) == "integer" and _kind(div.expression, kinds) == "integer":
            right = div.expression
            if div.args.get("safe"):
                right = exp.Anonymous(this="NULLIF", expressions=[right.copy(), exp.Literal.number(0)])
            div.replace(exp.IntDiv(this=div.this.copy(), expression=right.copy()))
            notes.append(f"integer division: {d or 'source'} integer / integer truncates, translated to //")
    if d in CASE_INSENSITIVE:
        changed = False
        for node in list(tree.find_all(exp.EQ, exp.NEQ)):
            if "text" in (_kind(node.this, kinds), _kind(node.expression, kinds)):
                node.set("this", exp.Lower(this=node.this.copy()))
                node.set("expression", exp.Lower(this=node.expression.copy()))
                changed = True
        for node in list(tree.find_all(exp.In)):
            if _kind(node.this, kinds) == "text" and node.expressions:
                node.set("this", exp.Lower(this=node.this.copy()))
                node.set("expressions", [exp.Lower(this=e.copy()) for e in node.expressions])
                changed = True
        if changed:
            notes.append(f"{d}: text comparison treated as case-insensitive (default collation); " + _NOT_MODELLED)
    return tree, notes
