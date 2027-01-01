"""Make DuckDB do what BigQuery does where the two are known to differ, so a verdict does not have to be withheld.

Applied to the parsed BigQuery statement before it is written as DuckDB SQL:
- `/`, MOD and DIV raise on a zero divisor;
- a decimal literal such as 0.1 is FLOAT64, not an exact DECIMAL;
- an integer SUM that leaves INT64 raises;
- an array index out of range raises, unless SAFE_OFFSET or SAFE_ORDINAL is written."""

from __future__ import annotations

# the transfer notes (see transfer.py) that no longer apply once this has run
HANDLED = ("division: a zero divisor", "decimal literal:", "SUM of integers:", "array OFFSET/ORDINAL out of range",
           "MOD / DIV by zero")
INT64_MAX = 9223372036854775807


def unhandled(notes: list, prefix: str) -> list:
    """The notes that still apply, with the count in the heading set to them; [] when none is left."""
    head, rest = notes[0], [n for n in notes[1:] if not n.startswith(tuple(prefix + h for h in HANDLED))]
    return [head.rsplit("; ", 1)[0] + f"; {len(rest)} construct(s) known to differ", *rest] if rest else []


def emulate(tree):
    """The statement with BigQuery's behaviour written out. The result's column names stay as they were."""
    from sqlglot import exp
    tree = tree.copy()
    _keep_names(tree)
    for node in reversed(list(tree.walk())):   # inner nodes first: a wrapper copies what is already rewritten
        node = node[0] if isinstance(node, tuple) else node
        new = _exact(node)
        if new is None:
            continue
        if node is tree:
            tree = new
        else:
            node.replace(new)
    return tree


def _changes(node) -> bool:
    from sqlglot import exp
    return isinstance(node, (exp.Div, exp.Mod, exp.IntDiv, exp.Sum, exp.Bracket)) or _decimal(node)


def _decimal(node) -> bool:
    from sqlglot import exp
    return isinstance(node, exp.Literal) and not node.is_string and any(c in node.name.lower() for c in ".e")


def _keep_names(tree) -> None:
    """An unnamed output column is named after its text: give it the name it had before the text changes."""
    from sqlglot import exp
    for select in list(tree.find_all(exp.Select)):
        for item in list(select.expressions):
            if not isinstance(item, (exp.Alias, exp.Column, exp.Star, exp.Dot)) and any(
                    _changes(n) for n in item.find_all(exp.Expression)):
                item.replace(exp.alias_(item.copy(), item.sql(dialect="duckdb"), quoted=True))


def _fail(message: str):
    from sqlglot import exp
    return exp.Anonymous(this="error", expressions=[exp.Literal.string(message)])


def _case(condition, then, otherwise):
    from sqlglot import exp
    return exp.Paren(this=exp.Case(ifs=[exp.If(this=condition, true=then)], default=otherwise))


def _zero(value):
    from sqlglot import exp
    return exp.EQ(this=exp.Paren(this=value.copy()), expression=exp.Literal.number(0))


def _exact(node):
    from sqlglot import exp
    if _decimal(node):
        if isinstance(node.parent, exp.DataTypeParam):
            return None
        return exp.Cast(this=exp.Literal.string(node.name), to=exp.DataType.build("DOUBLE"))
    if isinstance(node, (exp.Div, exp.Mod, exp.IntDiv)) and not node.args.get("safe"):
        if isinstance(node.expression, exp.Literal) and not node.expression.is_string \
                and node.expression.name.strip("0."):
            return None   # a non-zero constant divisor
        return _case(_zero(node.expression), _fail("division by zero"), node.copy())
    if isinstance(node, exp.Sum) and not isinstance(node.parent, exp.Window):
        return _in_int64(node)
    if isinstance(node, exp.Window) and isinstance(node.this, exp.Sum):
        return _in_int64(node)
    if isinstance(node, exp.Bracket) and node.args.get("offset") is not None and not node.args.get("safe") \
            and len(node.expressions) == 1 and not node.expressions[0].is_string:
        at = exp.Sub(this=exp.Paren(this=node.expressions[0].copy()),
                     expression=exp.Literal.number(int(node.args["offset"])))
        size = exp.Anonymous(this="len", expressions=[node.this.copy()])
        outside = exp.Or(this=exp.LT(this=at, expression=exp.Literal.number(0)),
                         expression=exp.GTE(this=at.copy(), expression=size))
        return _case(outside, _fail("array index is out of bounds"), node.copy())
    return None


def _in_int64(value):
    """DuckDB sums integers as HUGEINT; BigQuery raises when the total leaves INT64. Other types are left alone."""
    from sqlglot import exp
    huge = exp.EQ(this=exp.Anonymous(this="typeof", expressions=[value.copy()]), expression=exp.Literal.string("HUGEINT"))
    outside = exp.Or(this=exp.GT(this=value.copy(), expression=exp.Literal.number(INT64_MAX)),
                     expression=exp.LT(this=value.copy(), expression=exp.Neg(this=exp.Literal.number(INT64_MAX))))
    return _case(exp.And(this=huge, expression=exp.Paren(this=outside)), _fail("int64 overflow in SUM"), value.copy())
