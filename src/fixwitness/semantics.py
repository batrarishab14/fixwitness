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

ENABLED = True  # off: compare what a check that only translates would answer
CASE_INSENSITIVE = {"mysql", "tsql"}
_NOT_MODELLED = ("case-insensitive collation is modelled for =, <> and IN only; GROUP BY, DISTINCT, ORDER BY, "
                 "JOIN keys, LIKE and trailing-space rules are not")
_INT_TYPES = {"INT", "INTEGER", "BIGINT", "SMALLINT", "TINYINT", "INT2", "INT4", "INT8"}
_NUM_TYPES = {"DECIMAL", "NUMERIC", "FLOAT", "DOUBLE", "REAL"}


def _kinds(schema: dict | None) -> dict[str, str]:
    """{column name: kind} across tables; a name with two different kinds is dropped (ambiguous)."""
    out: dict[str, str | None] = {}
    for cols in (schema or {}).values():
        for c, k in cols.items():
            key = c.lower()
            out[key] = k if out.get(key, k) == k else None
    return {k: v for k, v in out.items() if v}


def _common_numeric_kind(exprs, kinds: dict[str, str]) -> str | None:
    from sqlglot import exp
    saw = set()
    for e in exprs:
        if e is None or isinstance(e, exp.Null):
            continue
        k = _kind(e, kinds)
        if k not in ("integer", "number"):
            return None
        saw.add(k)
    if not saw:
        return None
    return "number" if "number" in saw else "integer"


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
    if isinstance(node, (exp.Sum, exp.Min, exp.Max, exp.Abs)):
        arg = node.this
        if isinstance(arg, exp.Distinct) and len(arg.expressions) == 1:
            arg = arg.expressions[0]
        return _kind(arg, kinds)
    if isinstance(node, exp.Case):
        vals = [i.args.get("true") for i in (node.args.get("ifs") or [])]
        vals.append(node.args.get("default"))
        return _common_numeric_kind(vals, kinds)
    if isinstance(node, exp.If):
        return _common_numeric_kind([node.args.get("true"), node.args.get("false")], kinds)
    if isinstance(node, exp.Coalesce):
        return _common_numeric_kind([node.this] + list(node.expressions), kinds)
    if hasattr(exp, "Nullif") and isinstance(node, exp.Nullif):
        return _common_numeric_kind([node.this, node.expression], kinds)
    if isinstance(node, (exp.Cast, exp.TryCast)):
        dt = node.to
        if isinstance(dt, exp.DataType):
            tn = (dt.this.name if hasattr(dt.this, "name") else str(dt.this)).upper()
            if tn in _INT_TYPES:
                return "integer"
            if tn in _NUM_TYPES:
                return "number"
        return None
    if isinstance(node, (exp.Add, exp.Sub, exp.Mul, exp.Mod)):
        a, b = _kind(node.this, kinds), _kind(node.expression, kinds)
        if a == b == "integer":
            return "integer"
        if a in ("integer", "number") and b in ("integer", "number"):
            return "number"
        return None
    if isinstance(node, exp.Div):
        a, b = _kind(node.this, kinds), _kind(node.expression, kinds)
        return "number" if "number" in (a, b) else None
    if isinstance(node, exp.Round):
        return "number"
    return None


def float_valued(node, kinds: dict[str, str]) -> bool:
    """True when the expression is a floating-point (or decimal) number on every engine, so `x / y` with it on either
    side is a real division everywhere (SQLite, Postgres, SQL Server, DuckDB, BigQuery ...): a decimal literal, a
    float cast, a column the schema declares float, AVG, and arithmetic (+ - * /) or SUM/MIN/MAX/ABS/ROUND/CASE
    of those. `100.0 * x` is float whatever x is. Unknown operands never make an expression float on their own,
    and a CASE or COALESCE is float only when every branch is."""
    from sqlglot import exp
    if isinstance(node, (exp.Paren, exp.Neg)):
        return float_valued(node.this, kinds)
    if isinstance(node, exp.Window):
        return float_valued(node.this, kinds)
    if isinstance(node, exp.Literal):
        return not node.is_string and not node.name.lstrip("-").isdigit()
    if isinstance(node, exp.Column):
        return kinds.get(node.name.lower()) == "number"
    if isinstance(node, exp.Avg):
        return True
    if isinstance(node, (exp.Sum, exp.Min, exp.Max, exp.Abs, exp.Round)):
        arg = node.this
        if isinstance(arg, exp.Distinct) and len(arg.expressions) == 1:
            arg = arg.expressions[0]
        return float_valued(arg, kinds)
    if isinstance(node, (exp.Cast, exp.TryCast)):
        dt = node.to
        if isinstance(dt, exp.DataType):
            tn = (dt.this.name if hasattr(dt.this, "name") else str(dt.this)).upper()
            return tn in _NUM_TYPES
        return False
    if isinstance(node, (exp.Add, exp.Sub, exp.Mul, exp.Div)):
        return float_valued(node.this, kinds) or float_valued(node.expression, kinds)
    if isinstance(node, exp.Case):
        vals = [i.args.get("true") for i in (node.args.get("ifs") or [])] + [node.args.get("default")]
        vals = [v for v in vals if v is not None and not isinstance(v, exp.Null)]
        return bool(vals) and all(float_valued(v, kinds) for v in vals)
    if isinstance(node, exp.If):
        vals = [node.args.get("true"), node.args.get("false")]
        vals = [v for v in vals if v is not None and not isinstance(v, exp.Null)]
        return bool(vals) and all(float_valued(v, kinds) for v in vals)
    if isinstance(node, exp.Coalesce):
        return all(float_valued(v, kinds) for v in [node.this] + list(node.expressions))
    return False


def division_translatable(div, kinds: dict[str, str]) -> bool:
    """True when `adjust` turns this `/` into an integer division (both operands known integers)."""
    return _kind(div.this, kinds) == "integer" and _kind(div.expression, kinds) == "integer"


def adjust(tree, dialect: str | None, schema: dict | None):
    """Return (tree, notes). The tree is changed in place."""
    from sqlglot import exp
    notes: list[str] = []
    if not ENABLED:
        return tree, notes
    if not schema:
        return tree, notes
    d = (dialect or "").lower()
    kinds = _kinds(schema)
    if d == "sqlite":
        # SQLite: x / 0 and x / 0.0 are NULL; DuckDB gives inf for a float. Guard every real division the same way.
        # (An integer division by zero is NULL on both; the `//` below handles it.)
        for div in list(tree.find_all(exp.Div)):
            if div.args.get("typed") and not division_translatable(div, kinds) and (
                    float_valued(div.this, kinds) or float_valued(div.expression, kinds)):
                div.set("expression", exp.Anonymous(this="NULLIF", expressions=[div.expression.copy(), exp.Literal.number(0)]))
                if "sqlite: a float division by zero is NULL (as in SQLite), not inf" not in notes:
                    notes.append("sqlite: a float division by zero is NULL (as in SQLite), not inf")
    for div in list(tree.find_all(exp.Div)):
        if div.args.get("typed") and _kind(div.this, kinds) == "integer" and _kind(div.expression, kinds) == "integer":
            right = div.expression
            if div.args.get("safe"):
                right = exp.Anonymous(this="NULLIF", expressions=[right.copy(), exp.Literal.number(0)])
            div.replace(exp.IntDiv(this=div.this.copy(), expression=right.copy()))
            notes.append(f"integer division: {d or 'source'} integer / integer truncates, translated to //")
    for div in tree.find_all(exp.Div):
        if div.args.get("typed"):
            a, b = _kind(div.this, kinds), _kind(div.expression, kinds)
            if "number" not in (a, b) and (a is None or b is None):
                notes.append(
                    f"integer division not modelled: {d or 'source'} may truncate {div.sql()} "
                    "but its operand types are unknown"
                )
                break
    if kinds and d in CASE_INSENSITIVE:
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
