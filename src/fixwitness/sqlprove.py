"""Optional proof stage for sql-equiv: a small, sound-only prover that runs before sampling.

It answers "proved equivalent" only when both queries become the *same syntax tree* after a short list of
rewrite rules, each of which is valid on every input under SQL's three-valued (NULL) logic. Everything else
returns None and the caller falls through to sampling. There is no "different" answer here and no guessing:
a rule that is not on the list is simply not applied, so an unknown change can never be proved.

Rules (name -> why it is always valid):
  identical          comments, whitespace, keyword case, `<>` vs `!=`, `ifnull`/`nvl`/`coalesce`
                     (these come from parsing; see sqlglot) - same statement
  group-order-ordinal  `GROUP BY 1` / `ORDER BY 1` -> the select item it points at
  parentheses        redundant brackets are dropped (the tree already encodes precedence), except in un-aliased select items
  compare-flip       `a > b` -> `b < a`, `a = b` -> `b = a` (same truth value, NULL included)
  not-eq             `NOT (a = b)` -> `a <> b` (both are NULL when either side is NULL)
  between            `x BETWEEN a AND b` -> `a <= x AND x <= b` (same 3-valued result; operands are simple and deterministic)
  in-list-order      `x IN (3, 1)` -> `x IN (1, 3)`
  and-or-order       AND/OR operands sorted - only when every operand is a plain predicate (columns, literals,
                     comparisons, IS NULL, IN, BETWEEN, NOT): no division, cast or function call, so no
                     evaluation-order or error difference
  double-not         `NOT (NOT p)` -> `p` (so `NOT (x IS NOT NULL)` is `x IS NULL`)
  union-order        UNION / UNION ALL branch order, only when every branch is a plain SELECT with the same output column names
  count-star         `COUNT(1)` -> `COUNT(*)`
  case-else-null     `CASE ... ELSE NULL END` -> `CASE ... END`
  drop-order-by      a top-level ORDER BY with no LIMIT/OFFSET, only when row order is not part of the result

Expression rewrites are not applied inside an un-aliased select item, because its text names the output column.
Both queries must be read in the same dialect (the same text can mean different things in two dialects).
Not modelled, so never proved: NOT IN vs NOT EXISTS (they differ on NULLs), join reordering, CTE inlining,
subquery flattening, DISTINCT vs GROUP BY, arithmetic identities.
"""
from __future__ import annotations

_MAX_DEPTH = 200


def _exp():
    import sqlglot.expressions as e
    return e


def _simple_types(e):
    # nodes allowed inside AND/OR operands that get reordered: no function calls, casts, division or subqueries
    return (e.And, e.Or, e.Not, e.Paren, e.EQ, e.NEQ, e.LT, e.LTE, e.GT, e.GTE, e.Is, e.In, e.Between, e.Column,
            e.Literal, e.Null, e.Boolean, e.Identifier, e.Tuple, e.Neg)


def _is_simple(node, e) -> bool:
    ok = _simple_types(e)
    return all(isinstance(n, ok) for n in node.walk())


def _in_bare_projection(node, e) -> bool:
    """True inside an un-aliased, non-column select item (its text names the output column)."""
    child = node
    while child.parent is not None:
        p = child.parent
        if isinstance(p, e.Select) and child.arg_key == "expressions" and not isinstance(child, (e.Alias, e.Column, e.Star)):
            return True
        child = p
    return False


def _flatten(n, kind, e, out):
    if isinstance(n, kind):
        _flatten(n.this, kind, e, out)
        _flatten(n.expression, kind, e, out)
    else:
        out.append(n)


def _normalise(tree, dialect, ordered, fired: set):
    e = _exp()

    # --- ordinals (GROUP BY n / ORDER BY n) and top-level ORDER BY
    for sel in list(tree.find_all(e.Select)):
        items = sel.expressions
        if not items or any(isinstance(i, e.Star) or (isinstance(i, e.Column) and isinstance(i.this, e.Star)) for i in items):
            continue
        for key, node_cls in (("group", None), ("order", e.Ordered)):
            clause = sel.args.get(key)
            if not clause:
                continue
            for ref in list(clause.expressions):
                target = ref.this if isinstance(ref, e.Ordered) else ref
                if not (isinstance(target, e.Literal) and not target.is_string and target.name.isdigit()):
                    continue
                n = int(target.name)
                if not 1 <= n <= len(items):
                    continue
                item = items[n - 1]
                inner = item.this if isinstance(item, e.Alias) else item
                if key == "group" and (inner.find(e.AggFunc) or inner.find(e.Window)):
                    continue
                target.replace(inner.copy())
                fired.add("group-order-ordinal")
    if not ordered and isinstance(tree, e.Select) and tree.args.get("order") \
            and not any(tree.args.get(k) for k in ("limit", "offset", "fetch")):
        tree.args.pop("order", None)
        fired.add("drop-order-by")

    # --- parentheses only group; the tree already encodes precedence, so drop them (except where the text names a column)
    tree = tree.transform(lambda n: n.this if isinstance(n, e.Paren) and not _in_bare_projection(n, e) else n, copy=True)

    # --- pass A: local rewrites
    def rule_a(node):
        if _in_bare_projection(node, e):
            return node
        if isinstance(node, (e.GT, e.GTE)):
            fired.add("compare-flip")
            return (e.LT if isinstance(node, e.GT) else e.LTE)(this=node.expression.copy(), expression=node.this.copy())
        if isinstance(node, (e.EQ, e.NEQ)):
            a, b = node.this.sql(dialect=dialect), node.expression.sql(dialect=dialect)
            if a > b:
                fired.add("compare-flip")
                return type(node)(this=node.expression.copy(), expression=node.this.copy())
        if isinstance(node, e.Not) and isinstance(node.this, e.Not):
            fired.add("double-not")
            return node.this.this.copy()
        if isinstance(node, e.Not):
            inner = node.this
            if isinstance(inner, (e.EQ, e.NEQ)):
                fired.add("not-eq")
                return (e.NEQ if isinstance(inner, e.EQ) else e.EQ)(this=inner.this.copy(), expression=inner.expression.copy())
        if isinstance(node, e.Between) and all(_is_simple(x, e) for x in (node.this, node.args.get("low"), node.args.get("high"))):
            fired.add("between")
            x, lo, hi = node.this, node.args["low"], node.args["high"]
            return e.And(this=e.LTE(this=lo.copy(), expression=x.copy()),
                         expression=e.LTE(this=x.copy(), expression=hi.copy()))
        if isinstance(node, e.In) and node.expressions and not node.args.get("query") and not node.args.get("unnest") \
                and all(isinstance(x, (e.Literal, e.Column)) for x in node.expressions):
            ordered_items = sorted(node.expressions, key=lambda x: x.sql(dialect=dialect))
            if [x.sql(dialect=dialect) for x in ordered_items] != [x.sql(dialect=dialect) for x in node.expressions]:
                fired.add("in-list-order")
                node = node.copy()
                node.set("expressions", [x.copy() for x in ordered_items])
            return node
        if isinstance(node, e.Count) and isinstance(node.this, e.Literal) and not node.this.is_string \
                and node.this.name not in ("", "NULL") and not node.args.get("distinct"):
            fired.add("count-star")
            node = node.copy()
            node.set("this", e.Star())
            return node
        if isinstance(node, e.Case) and isinstance(node.args.get("default"), e.Null):
            fired.add("case-else-null")
            node = node.copy()
            node.args.pop("default", None)
            return node
        return node

    for _ in range(6):  # replaced nodes are not re-visited, so repeat until nothing changes
        again = tree.transform(rule_a, copy=True)
        if again == tree:
            break
        tree = again

    # --- pass B: AND/OR operand order, only over plain predicates
    def rule_b(node):
        if _in_bare_projection(node, e):
            return node
        for kind in (e.And, e.Or):
            if isinstance(node, kind) and _is_simple(node, e):
                leaves: list = []
                _flatten(node, kind, e, leaves)
                keyed = sorted(leaves, key=lambda x: x.sql(dialect=dialect))
                if [x.sql(dialect=dialect) for x in keyed] != [x.sql(dialect=dialect) for x in leaves]:
                    fired.add("and-or-order")
                out = keyed[0].copy()
                for nxt in keyed[1:]:
                    out = kind(this=out, expression=nxt.copy())
                return out
        return node

    tree = tree.transform(rule_b, copy=True)

    # --- pass C: UNION / UNION ALL operand order (set and multiset union are commutative), only when every branch is a
    # plain SELECT with the same output column names (the first branch names the result columns)
    def rule_c(node):
        if not isinstance(node, e.Union) or {k for k, v in node.args.items() if v} - {"this", "expression", "distinct"}:
            return node
        distinct = node.args.get("distinct")
        branches: list = []

        def walk(n):
            if isinstance(n, e.Union) and n.args.get("distinct") == distinct \
                    and not ({k for k, v in n.args.items() if v} - {"this", "expression", "distinct"}):
                walk(n.this); walk(n.expression)
            else:
                branches.append(n)
        walk(node)
        names = None
        for b in branches:
            if not isinstance(b, e.Select) or any(b.args.get(k) for k in ("order", "limit", "offset", "with_", "with")) \
                    or any(isinstance(x, e.Star) or (isinstance(x, e.Column) and isinstance(x.this, e.Star)) for x in b.expressions):
                return node
            n = [x.alias_or_name for x in b.expressions]
            if not all(n) or (names is not None and n != names):
                return node
            names = n
        keyed = sorted(branches, key=lambda x: x.sql(dialect=dialect))
        if [x.sql(dialect=dialect) for x in keyed] != [x.sql(dialect=dialect) for x in branches]:
            fired.add("union-order")
        out = keyed[0].copy()
        for nxt in keyed[1:]:
            out = e.Union(this=out, expression=nxt.copy(), distinct=distinct)
        return out

    return tree.transform(rule_c, copy=True)


def prove(old_sql: str, new_sql: str, old_dialect: str | None, new_dialect: str | None, ordered: bool = False) -> dict | None:
    """Return {"stage": ..., "rules": [...]} when the two queries are proved equivalent, else None (never raises)."""
    if (old_dialect or None) != (new_dialect or None):
        return None
    d = old_dialect or None
    try:
        import sqlglot
        a = sqlglot.parse(old_sql, read=d)
        b = sqlglot.parse(new_sql, read=d)
        if len(a) != 1 or len(b) != 1 or a[0] is None or b[0] is None:
            return None
        if a[0].sql(dialect=d, comments=False) == b[0].sql(dialect=d, comments=False):
            return {"stage": "identical after parsing", "rules": []}
        fa: set = set()
        fb: set = set()
        na = _normalise(a[0].copy(), d, ordered, fa)
        nb = _normalise(b[0].copy(), d, ordered, fb)
        if na == nb:  # structural equality of the trees, not of printed text (printing can hide a missing bracket)
            return {"stage": "canonical form", "rules": sorted(fa | fb)}
    except RecursionError:
        return None
    except Exception:
        return None
    return None
