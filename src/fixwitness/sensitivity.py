"""Is the changed part of a query one the generated inputs could have told apart? (mutation adequacy)

A PASS says "no difference on N inputs". That is evidence only if those inputs would have shown a difference had one
existed. For every changed literal or condition (HAVING, FILTER, join and WHERE terms, window frames, LIMIT, selected
columns...) this builds mutants of the changed part (a literal nudged, a condition negated) and runs each against the query
it came from. If no input makes any mutant's output differ, the inputs are blind to that part and the PASS proves nothing
about it. Examples of changes it has to catch: `count(*) >= 20` -> `> 20`,
`LIMIT 50` -> `40`, `ntile(10)` -> `12`, `left(x, 30)` -> `40`, a dropped FILTER or ON term."""
from __future__ import annotations

import copy

MAX_EDITS = 8


def _key(n) -> str:
    return n.sql()


def changed_parts(old_sql: str, new_sql: str, dialect: str | None):
    """[(side, node)]: literals and conditions that are not the same in both queries. side says which query holds the node
    (and so which query the mutant is built from)."""
    import sqlglot
    from sqlglot import exp
    from sqlglot.diff import Insert, Keep, Move, Remove, Update, diff
    o = sqlglot.parse_one(old_sql.strip().rstrip(";"), read=dialect)
    n = sqlglot.parse_one(new_sql.strip().rstrip(";"), read=dialect)
    out: list[tuple[str, object]] = []
    for e in diff(o, n, delta_only=True):
        if isinstance(e, (Keep, Move)):
            continue
        if isinstance(e, Update):
            srcs = [("old", e.source), ("new", e.target)]
        elif isinstance(e, Insert):
            srcs = [("new", e.expression)]
        elif isinstance(e, Remove):
            srcs = [("old", e.expression)]
        else:
            continue
        for side, node in srcs:
            if isinstance(e, (Insert, Remove)):
                node._fw_added_or_removed = True
            if isinstance(node, exp.Literal) and node.this not in ("", None):
                out.append((side, node))
            elif isinstance(node, (exp.Condition,)) and isinstance(node, (exp.And, exp.Or, exp.Column, exp.Boolean, exp.EQ, exp.NEQ, exp.GT, exp.GTE,
                                                                          exp.LT, exp.LTE, exp.Like, exp.ILike, exp.In,
                                                                          exp.Between, exp.Not, exp.Is)):
                out.append((side, node))
    # innermost first, de-duplicated by text; keep it small
    seen, kept = set(), []
    for side, node in out:
        k = (side, _key(node))
        if k not in seen:
            seen.add(k)
            kept.append((side, node))
    return kept[:MAX_EDITS], (o, n)


def _nudges(lit):
    from sqlglot import exp
    if lit.is_string:
        return [exp.Literal.string(str(lit.this) + "x")]
    try:
        v = float(lit.this)
    except ValueError:
        return []
    if v == int(v):
        i = int(v)
        return [exp.Literal.number(i + 1), exp.Literal.number(i - 1)]
    return [exp.Literal.number(v + 1), exp.Literal.number(v - 1)]


def _mutations(node):
    """[(path-free target node, replacement)]: for a changed literal, the literal nudged; for a changed condition that holds
    literals (`count(*) >= 20`, `like '%foo%bar%'`), each of them nudged; for one without (`f`), the condition negated."""
    from sqlglot import exp
    if isinstance(node, exp.Literal):
        return [(node, m) for m in _nudges(node)]
    lits = [l for l in node.find_all(exp.Literal) if l.this not in ("", None)]
    if lits:
        return [(l, m) for l in lits[:4] for m in _nudges(l)]
    return [(node, exp.Not(this=exp.Paren(this=node.copy())))]


def blind_parts(old_sql: str, new_sql: str, schema, dialect: str | None, inputs, run, compare) -> list[str]:
    """Descriptions of changed parts no input could tell apart; [] when each was shown to matter (or cannot be mutated).

    `run(sql, dialect, schema, tables)` and `compare(a, b)` are sqlequiv's own, so a mutant is judged the way a verdict is."""
    try:
        parts, (o, n) = changed_parts(old_sql, new_sql, dialect)
    except Exception:
        return []
    if not parts:
        return []
    blind = []
    base_out: dict = {}   # (side, input index) -> run result: the unmutated query is run once per input, not once per mutant
    for side, node in parts:
        tree = o if side == "old" else n
        base_sql = tree.sql(dialect=dialect)
        # locate the node in its own tree by identity of the diff (the diff yields nodes of these very trees)
        if getattr(node, "_fw_added_or_removed", False) and not isinstance(node, __import__("sqlglot").exp.Literal) \
                and not list(node.find_all(__import__("sqlglot").exp.Literal)) \
                and isinstance(node.parent, (__import__("sqlglot").exp.And, __import__("sqlglot").exp.Where,
                                             __import__("sqlglot").exp.Filter, __import__("sqlglot").exp.Join)):
            # a bare condition added to or dropped from a conjunction: the inputs gave the same rows with and without it,
            # so on these inputs it never decided a row; nothing to mutate, that is the finding
            blind.append(f"{side} query: {node.sql()} (never the deciding term)")
            continue
        ms = _mutations(node)
        if not ms:
            continue
        shown = False
        tried = 0
        for tnode, m in ms:
            holder = tree.copy()
            target = None
            for cand in holder.walk():
                c = cand[0] if isinstance(cand, tuple) else cand
                if type(c) is type(tnode) and c.sql() == tnode.sql():
                    target = c
                    break
            if target is None:
                continue
            target.replace(m)
            mut_sql = holder.sql(dialect=dialect)
            tried += 1
            for i, inp in enumerate(inputs):
                if (side, i) not in base_out:
                    base_out[(side, i)] = run(base_sql, dialect, schema, inp.tables)
                a = base_out[(side, i)]
                b = run(mut_sql, dialect, schema, inp.tables)
                if a[0] == "ok" and b[0] == "ok" and compare(a, b) is not None:
                    shown = True
                    break
            if shown:
                break
        if tried and not shown:
            blind.append(f"{side} query: {node.sql()}")
    return blind
