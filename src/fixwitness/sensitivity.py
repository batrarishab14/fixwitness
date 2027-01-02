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


def _logical():
    from sqlglot import exp
    return (exp.And, exp.Or, exp.Not, exp.Paren, exp.Where, exp.Having, exp.Filter, exp.Join, exp.If, exp.Qualify)


def changed_parts(old_sql: str, new_sql: str, dialect: str | None):
    """[(side, node)]: literals and conditions that are not the same in both queries. side says which query holds the node
    (and so which query the mutant is built from)."""
    import sqlglot
    from sqlglot import exp
    from sqlglot.diff import Insert, Keep, Move, Remove, Update, diff
    o = sqlglot.parse_one(old_sql.strip().rstrip(";"), read=dialect)
    n = sqlglot.parse_one(new_sql.strip().rstrip(";"), read=dialect)
    from fixwitness.coverage import _ordered
    o, n = _ordered(o), _ordered(n)   # a condition written the other way round is not a changed part
    out: list[tuple[str, object]] = []
    _LOGICAL = _logical()   # a bare column is a changed condition only where it is used as one (`and f`, `on b.f`)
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
            if isinstance(node, exp.Column) and not isinstance(node.parent, _LOGICAL):
                continue   # a column inside a comparison, a function or the select list: the condition holding it is tested
            if isinstance(e, (Insert, Remove)):
                node._fw_added_or_removed = True
            if isinstance(node, exp.Literal) and node.this not in ("", None):
                if not _inert(node):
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


def _inert(node) -> bool:
    """A literal whose value cannot change any output: the select list of an EXISTS subquery (`exists (select 1 ...)`),
    the argument of COUNT (`count(1)`) and the outermost ORDER BY of a query with no LIMIT (`order by 1` -> `order by 2`). Nudging it proves nothing, so it is not a changed part to test."""
    from sqlglot import exp
    if not isinstance(node, exp.Literal):
        return False
    if isinstance(node.parent, exp.Count):
        return True
    p = node
    while p.parent is not None:   # the outermost ORDER BY without LIMIT: only the order changes, which ORDER_DIVERGENCE
        if isinstance(p.parent, exp.Order) and p.parent.parent is not None and p.parent.parent.parent is None \
                and not any(p.parent.parent.args.get(k) for k in ("limit", "offset", "fetch")):
            return True   # reports, not the unordered comparison a mutant is judged by
        if isinstance(p.parent, exp.Window):
            break
        p = p.parent
    p = node
    while p.parent is not None:
        if isinstance(p.parent, exp.Select) and p.arg_key == "expressions" and isinstance(p.parent.parent, exp.Exists):
            return True
        p = p.parent
    return False


def _whole_number_round(lit, schema) -> bool:
    """`round(x, 2)` over a whole-number column (`x` typed integer in every table that has it) equals `x` for any digits
    >= 0: its digits literal can never change the output (project rules: seed amounts are whole numbers)."""
    from sqlglot import exp
    r = lit.parent
    if not (isinstance(r, exp.Round) and lit.arg_key == "decimals" and isinstance(r.this, exp.Column)):
        return False
    try:
        if float(lit.this) < 0:
            return False
    except (TypeError, ValueError):
        return False
    name = r.this.name.lower()
    kinds = {str(k).lower() for cols in (schema or {}).values() for c, k in cols.items() if c.lower() == name}
    return bool(kinds) and kinds <= {"integer", "int", "bigint", "smallint", "tinyint", "hugeint"}


def _dead_case_condition(node) -> bool:
    """`node` sits in the condition of a CASE whose every branch and ELSE give the same expression
    (`case when hour >= 0 then d else d end`): no value of it can change the output."""
    from sqlglot import exp
    p = node
    while p.parent is not None:
        if isinstance(p.parent, exp.If) and p.arg_key == "this" and isinstance(p.parent.parent, exp.Case):
            case = p.parent.parent
            outs = [i.args.get("true") for i in case.args.get("ifs") or []] + [case.args.get("default")]
            if all(o is not None for o in outs) and len({o.sql() for o in outs}) == 1:
                return True
        p = p.parent
    return False


def _conjuncts(cond) -> set[str]:
    from sqlglot import exp
    if isinstance(cond, exp.Paren):
        return _conjuncts(cond.this)
    if isinstance(cond, exp.And):
        return _conjuncts(cond.left) | _conjuncts(cond.right)
    return {cond.sql()}


def _plain_add_or_drop(node, other_tree) -> bool:
    """True when `node` is a term added to or dropped from a conjunction that the other query holds otherwise unchanged
    (old `x AND y AND f`, new `x AND y`), so the PASS means only that no input ever had f decide a row. A term that came
    with a rewritten condition (IN -> EXISTS, WHERE rk = 1 -> HAVING ...) is not that: it is tested by negating it."""
    from sqlglot import exp
    top = node
    while isinstance(top.parent, (exp.And, exp.Paren)):
        top = top.parent
    if top is node:
        return False
    rest = _conjuncts(top) - {node.sql()}
    if not rest:
        return False
    for cand in other_tree.find_all(exp.Condition):
        if isinstance(cand.parent, (exp.And, exp.Paren)):
            continue   # only whole conditions (a WHERE, ON, FILTER or HAVING body), not parts of one
        if _conjuncts(cand) == rest:
            return True
    return False


def _date_text(v: str):
    import datetime
    for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.datetime.strptime(v, fmt), fmt
        except ValueError:
            pass
    return None


def _nudges(lit):
    from sqlglot import exp
    if lit.is_string:
        dt = _date_text(str(lit.this))
        if dt:   # a date literal: a day either side (a text suffix would only make the cast fail)
            import datetime
            d, fmt = dt
            return [exp.Literal.string((d + datetime.timedelta(days=k)).strftime(fmt)) for k in (1, -1)]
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
    """[(target node, replacement)]: for a changed literal, the literal nudged; for a changed condition that holds
    literals (`count(*) >= 20`, `like '%foo%bar%'`), each of them nudged; for one without, nothing."""
    from sqlglot import exp
    if isinstance(node, exp.Literal):
        return [(node, m) for m in _nudges(node)]
    lits = [l for l in node.find_all(exp.Literal) if l.this not in ("", None) and not _inert(l)]
    # No literal: nothing to nudge. Negating the whole condition is no test of the inputs: when even that changes no
    # output, the condition does not matter in this query (a LEFT JOIN no column is read from, under COUNT(DISTINCT)),
    # which is not an untested change. A bare term added to or dropped from a conjunction is
    # handled before this, in blind_parts.
    return [(l, m) for l in lits[:4] for m in _nudges(l)]


def _path(node, root):
    """[(arg_key, index)] from root down to node, so the same node can be found again in a copy of root (two literals
    with the same text, such as the 1 in `limit 1` and in `x = 1`, are told apart)."""
    out = []
    while node is not None and node is not root:
        out.append((node.arg_key, node.index))
        node = node.parent
    return None if node is None else out[::-1]


def _follow(root, path):
    if path is None:
        return None
    cur = root
    for key, idx in path:
        v = cur.args.get(key)
        if isinstance(v, list):
            if idx is None or idx >= len(v):
                return None
            v = v[idx]
        cur = v
        if cur is None:
            return None
    return cur


def _live_sql(sql: str, schema, dialect: str | None) -> str | None:
    """The query with every column the result never uses removed (sqlglot qualify + pushdown_projections), or None.
    A literal in such a column (`select 1` vs `select *` under `count(*)`, `coalesce(count_a, 0)` when only diff_count is
    summed) changes nothing however the inputs look, so it is not an untested change."""
    try:
        import sqlglot
        from sqlglot.optimizer.qualify import qualify
        from sqlglot.optimizer.pushdown_projections import pushdown_projections
        sch = {t: {c: "TEXT" for c in cols} for t, cols in (schema or {}).items()}
        tree = sqlglot.parse_one(sql.strip().rstrip(";"), read=dialect)
        tree = qualify(tree, schema=sch, dialect=dialect, validate_qualify_columns=False, quote_identifiers=False)
        return pushdown_projections(tree, schema=sch).sql(dialect=dialect)
    except Exception:
        return None


def _boundary_swaps(o, n) -> list:
    """[(old node, new node)]: a comparison whose operator only moved the boundary (`>=` <-> `>`, `<=` <-> `<`) with the
    same two sides. The queries differ only on a row where both sides are equal, so a PASS means no input was on the
    boundary (price * 0.0825 >= 100 -> > 100; a nudged 100 shows a difference without ever testing it)."""
    from sqlglot import exp
    pairs = {(exp.GTE, exp.GT), (exp.GT, exp.GTE), (exp.LTE, exp.LT), (exp.LT, exp.LTE)}
    news = [c for c in n.find_all(exp.GT, exp.GTE, exp.LT, exp.LTE)]
    old_text = {c.sql() for c in o.find_all(exp.GT, exp.GTE, exp.LT, exp.LTE)}
    new_text = {c.sql() for c in news}
    out = []
    for a in o.find_all(exp.GT, exp.GTE, exp.LT, exp.LTE):
        if a.sql() in new_text:
            continue
        for b in news:
            if b.sql() in old_text or (type(a), type(b)) not in pairs:
                continue
            if a.left.sql() == b.left.sql() and a.right.sql() == b.right.sql():
                out.append((a, b))
                break
    return out


def blind_parts(old_sql: str, new_sql: str, schema, dialect: str | None, inputs, run, compare,
                coming=None) -> list[str]:
    """Descriptions of changed parts no input could tell apart; [] when each was shown to matter (or cannot be mutated).

    `run(sql, dialect, schema, tables)` and `compare(a, b)` are sqlequiv's own, so a mutant is judged the way a verdict is.
    `coming(inputs, tables_of, queries, schema)`, also sqlequiv's, runs the next inputs' queries ahead on idle cores."""
    lo, ln = _live_sql(old_sql, schema, dialect), _live_sql(new_sql, schema, dialect)
    if lo is not None and ln is not None:
        if lo == ln:
            return []   # the change sits only in columns the result never uses
        old_sql, new_sql = lo, ln
    try:
        parts, (o, n) = changed_parts(old_sql, new_sql, dialect)
    except Exception:
        return []
    parts = [(sd, nd) for sd, nd in parts if not _whole_number_round(nd, schema) and not _dead_case_condition(nd)]
    if not parts:
        return []
    blind = []
    swapped = set()
    for a, b in _boundary_swaps(o, n):
        blind.append(f"old query: {a.sql()}; new query: {b.sql()} (no input on the boundary)")
        swapped.update((id(a), id(b)))
    parts = [(sd, nd) for sd, nd in parts if id(nd) not in swapped]
    base_out: dict = {}   # (side, input index) -> run result: the unmutated query is run once per input, not once per mutant
    for side, node in parts:
        tree = o if side == "old" else n
        base_sql = tree.sql(dialect=dialect)
        # locate the node in its own tree by identity of the diff (the diff yields nodes of these very trees)
        from sqlglot import exp as _exp
        if getattr(node, "_fw_added_or_removed", False) and not isinstance(node, _exp.Literal) \
                and not [l for l in node.find_all(_exp.Literal) if not _inert(l)] \
                and _plain_add_or_drop(node, n if side == "old" else o):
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
            target = _follow(holder, _path(tnode, tree))
            if target is None:
                continue
            target.replace(m)
            mut_sql = holder.sql(dialect=dialect)
            ran = False
            ahead_of = [(mut_sql, dialect)] + ([] if (side, 0) in base_out else [(base_sql, dialect)])
            for i, inp in enumerate(coming(inputs, lambda x: x.tables, ahead_of, schema) if coming else inputs):
                if (side, i) not in base_out:
                    base_out[(side, i)] = run(base_sql, dialect, schema, inp.tables)
                a = base_out[(side, i)]
                b = run(mut_sql, dialect, schema, inp.tables)
                ran = ran or (a[0] == "ok" and b[0] == "ok")
                if a[0] == "ok" and b[0] == "ok" and compare(a, b) is not None:
                    shown = True
                    break
            if ran:
                tried += 1   # a mutant that never runs (NOT over a text column) tests nothing
            if shown:
                break
        if tried and not shown:
            blind.append(f"{side} query: {node.sql()}")
    return blind
