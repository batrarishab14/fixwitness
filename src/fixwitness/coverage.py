"""Coverage-gap report: which changed conditions the generated inputs never exercised.

An `equivalent` verdict only means something about code that ran. For every condition that differs
between the old and the new query (a WHERE or JOIN ON term, a CASE WHEN test), this module re-runs the
condition on the same generated inputs and counts the rows on which it was true and false. A condition
that was never true, never false, or never evaluated on any row is a gap: the check could not have seen
a difference there. Each gap is reported with the reason. The report never changes the verdict.

Not covered (listed in `not_analysed`): HAVING terms, join type changes, aggregate and projection
changes, and conditions the probe query cannot run.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass


@dataclass
class _Atom:
    kind: str          # where | on | case
    expr: object
    join_index: int | None
    text: str


def _from_of(select):
    return select.args.get("from_") or select.args.get("from")


def _ordered(expr):
    """The operands of =, <>, <, >, AND and OR put in one order, comments dropped. Writing a condition the other way
    round cannot change its value, so the two spellings are the same condition. Order is decided with table names still on."""
    from sqlglot import exp
    mirror = {exp.EQ: exp.EQ, exp.NEQ: exp.NEQ, exp.GT: exp.LT, exp.LT: exp.GT, exp.GTE: exp.LTE, exp.LTE: exp.GTE}

    def text(node) -> str:
        return node.sql(comments=False).lower()

    def visit(node):
        for child in list(node.iter_expressions()):
            new = visit(child)
            if new is not child:
                child.replace(new)
        if type(node) in mirror and text(node.this) > text(node.expression):
            return mirror[type(node)](this=node.expression.copy(), expression=node.this.copy())
        if isinstance(node, (exp.And, exp.Or)) and not isinstance(node.parent, type(node)):
            kind, terms, stack = type(node), [], [node]
            while stack:
                part = stack.pop()
                if type(part) is kind:
                    stack += [part.this, part.expression]
                else:
                    terms.append(part)
            terms.sort(key=text)
            joined = terms[0].copy()
            for term in terms[1:]:
                joined = kind(this=joined, expression=term.copy())
            return joined
        return node

    plain = expr.copy()
    for node in plain.walk():
        node.comments = None
    return visit(plain)


def _strip(expr):
    from sqlglot import exp
    c = _ordered(expr)
    for col in c.find_all(exp.Column):
        col.set("table", None)
    return c


def _split_and(expr):
    from sqlglot import exp
    if isinstance(expr, exp.Paren) and isinstance(expr.this, exp.And):
        return _split_and(expr.this)
    if isinstance(expr, exp.And):
        return _split_and(expr.this) + _split_and(expr.expression)
    return [expr]


def _atoms(select) -> list[_Atom]:
    """Conditions that belong to this SELECT's own scope, in a fixed order."""
    from sqlglot import exp
    out: list[_Atom] = []
    where = select.args.get("where")
    if where is not None:
        out += [_Atom("where", a, None, _strip(a).sql().lower()) for a in _split_and(where.this)]
    for i, j in enumerate(select.args.get("joins") or []):
        on = j.args.get("on")
        if on is not None:
            out += [_Atom("on", a, i, _strip(a).sql().lower()) for a in _split_and(on)]
    for n in select.find_all(exp.If):
        if n.find_ancestor(exp.Select) is select and isinstance(n.parent, exp.Case):
            out.append(_Atom("case", n.this, None, _strip(n.this).sql().lower()))
    return out


def _probe(select, idx: int):
    """A query over the same FROM/JOINs that counts rows where atom `idx` is true, false, null."""
    from sqlglot import exp
    s = select.copy()
    atoms = _atoms(s)
    a = atoms[idx]
    joins = list(s.args.get("joins") or [])
    if a.kind == "on":
        j = joins[a.join_index]
        j.set("on", None)
        j.set("side", None)
        j.set("kind", None)
        joins = joins[: a.join_index + 1]
    cond = a.expr.copy()
    p = exp.Select()
    if _from_of(select) is None:
        raise ValueError("no FROM")
    p.set("from_" if "from_" in select.args else "from", _from_of(s).copy())
    p.set("joins", [j.copy() for j in joins])
    # WHERE terms of a plain select are probed without the other WHERE terms, so a gap in one term is not hidden by another
    p.set("expressions", [
        exp.alias_(exp.Count(this=exp.Star()), "n"),
        exp.alias_(exp.Sum(this=exp.Case(ifs=[exp.If(this=cond.copy(), true=exp.Literal.number(1))], default=exp.Literal.number(0))), "t"),
        exp.alias_(exp.Sum(this=exp.Case(ifs=[exp.If(this=exp.Not(this=exp.Paren(this=cond.copy())), true=exp.Literal.number(1))], default=exp.Literal.number(0))), "f"),
    ])
    return p


def _reached_probe(select, idx: int):
    """Like `_probe`, but only over rows that pass every other WHERE term of the same SELECT.

    The plain probe tests a term alone, so a gap in one term is not hidden by another. The cost: a term
    that the other terms make unreachable (`a > 5 and a < 3 and id = 7777`) still looks exercised
    whenever the generator happens to build a row for its literal. This probe asks the question that
    matters for the query's result: does any row that gets past the rest of the WHERE reach this term
    with it true? None for a term that is not a WHERE term or that has no sibling terms."""
    from sqlglot import exp
    atoms = _atoms(select)
    a = atoms[idx]
    if a.kind != "where":
        return None
    others = [x.expr.copy() for i, x in enumerate(atoms) if i != idx and x.kind == "where"]
    if not others:
        return None
    p = _probe(select, idx)
    cond = others[0]
    for o in others[1:]:
        cond = exp.And(this=exp.Paren(this=cond), expression=exp.Paren(this=o))
    p.set("where", exp.Where(this=exp.Paren(this=cond)))
    return p


def _leaves(expr, negated: bool = False) -> list:
    """[(node, negated)]: the conditions joined by AND, OR and NOT in `expr` (not looking into subqueries)."""
    from sqlglot import exp
    if isinstance(expr, exp.Paren):
        return _leaves(expr.this, negated)
    if isinstance(expr, exp.Not):
        return _leaves(expr.this, not negated)
    if isinstance(expr, (exp.And, exp.Or)):
        return _leaves(expr.this, negated) + _leaves(expr.expression, negated)
    return [(expr, negated)]


def _leaf_text(node) -> str:
    """The condition as text, with `b = a` written like `a = b` and `a > b` like `b < a`: swapping sides is no change."""
    from sqlglot import exp
    c = _strip(node)
    if isinstance(c, (exp.EQ, exp.NEQ)):
        return " ".join([type(c).__name__] + sorted([c.this.sql(), c.expression.sql()])).lower()
    if isinstance(c, (exp.GT, exp.GTE)):
        c = (exp.LT if isinstance(c, exp.GT) else exp.LTE)(this=c.expression, expression=c.this)
    return c.sql().lower()


def _with_leaf(cond, text: str, value: bool):
    """`cond` with every leaf written as `text` replaced by TRUE or FALSE."""
    from sqlglot import exp
    c = exp.Paren(this=cond.copy())
    for node, _ in _leaves(c.this):
        if _leaf_text(node) == text:
            node.replace(exp.Boolean(this=value))
    return c.this


def _holds(cond):
    """1 where `cond` is true, 0 where it is false or NULL."""
    from sqlglot import exp
    return exp.Case(ifs=[exp.If(this=cond.copy(), true=exp.Literal.number(1))], default=exp.Literal.number(0))


def _deciding_probe(select, idx: int, text: str, leaf):
    """Counts the rows on which the leaf decides atom `idx` (the atom gives a different answer with the leaf TRUE and
    FALSE), and on how many of them the leaf is true. Only rows that reach the atom count: those passing the other
    WHERE terms (or ON terms of the same join) and, for a CASE branch, not taken by an earlier branch."""
    from sqlglot import exp
    atoms = _atoms(select)
    a = atoms[idx]
    p = _probe(select, idx)
    context = []
    if a.kind == "on":
        context = [x.expr for i, x in enumerate(atoms) if i != idx and x.kind == "on" and x.join_index == a.join_index]
    elif a.kind == "where":
        context = [x.expr for i, x in enumerate(atoms) if i != idx and x.kind == "where"]
    else:
        branch = a.expr.parent
        case = branch.parent
        for earlier in case.args.get("ifs") or []:
            if earlier is branch:
                break
            when = earlier.this if case.this is None else exp.EQ(this=case.this.copy(), expression=earlier.this.copy())
            context.append(exp.EQ(this=_holds(when), expression=exp.Literal.number(0)))
        # a WHERE term that holds this CASE is not a filter the row passed before reaching it
        context += [x.expr for x in atoms if x.kind == "where" and not any(n is case for n in x.expr.walk())]
    decides = exp.NEQ(this=_holds(_with_leaf(a.expr, text, True)), expression=_holds(_with_leaf(a.expr, text, False)))
    cond = decides
    for c in context:
        cond = exp.And(this=exp.Paren(this=c.copy()), expression=exp.Paren(this=cond) if isinstance(cond, exp.And) else cond)
    p.set("where", exp.Where(this=cond))
    p.set("expressions", [exp.alias_(exp.Count(this=exp.Star()), "n"), exp.alias_(exp.Sum(this=_holds(leaf)), "t")])
    return p


def _dead_case(atom) -> bool:
    """The WHEN test of a CASE whose every branch and ELSE give the same expression."""
    from sqlglot import exp
    if atom.kind != "case" or not isinstance(atom.expr.parent.parent, exp.Case):
        return False
    case = atom.expr.parent.parent
    outs = [i.args.get("true") for i in case.args.get("ifs") or []] + [case.args.get("default")]
    return all(o is not None for o in outs) and len({o.sql() for o in outs}) == 1


def _deciding_gap(tree, select, idx: int, other_leaves: set, dialect, schema, inputs):
    """(gap or None, note for not_analysed or None) for the changed conditions inside a compound atom: a difference in
    one of them can show only on a row where it decides the atom, both ways."""
    from sqlglot import exp
    from fixwitness.sqlequiv import _run
    a = _atoms(select)[idx]
    leaves = _leaves(a.expr)
    if len(leaves) < 2 or _is_tautology(a.expr) or _dead_case(a):
        return None, None
    seen = set()
    for leaf, negated in leaves:
        text = _leaf_text(leaf)
        if (text, negated) in other_leaves or (text, negated) in seen:
            continue
        seen.add((text, negated))
        label = f"{a.kind.upper()} {leaf.sql(dialect=dialect)}"
        try:
            sql = _with_ctes(tree, select, _deciding_probe(select, idx, text, leaf)).sql(dialect=dialect)
        except Exception as exc:
            return None, (label, exc)
        rows = true_n = ran = 0
        err = None
        for inp in inputs:
            r = _run(sql, dialect, schema, inp.tables)
            if r[0] != "ok":
                err = r[1]
                if str(err).startswith(("BinderException", "CatalogException")):
                    break
                continue
            ran += 1
            row = r[1].rows[0] if r[1].rows else (0, 0)
            rows += int(row[0] or 0)
            true_n += int(row[1] or 0)
            if true_n and rows > true_n:
                break
        if ran == 0:
            return None, (label, f"probe failed ({err})")
        null_test = isinstance(leaf, exp.Is) and isinstance(leaf.expression, exp.Null)
        if true_n and rows > true_n or null_test and rows:
            continue   # a NULL guard the other terms already imply decides rows with one answer only
        if not rows:
            why = "never decided the condition it is part of on any generated row"
        else:
            why = f"{'never true' if not true_n else 'always true'} on the {rows} rows where it decides the condition"
        return {"label": label, "reason": why, "rows": rows, "true": true_n, "false": rows - true_n}, None
    return None, None


def _formula_key(node) -> str:
    """A leaf as text, table names kept, with swapped sides written one way."""
    from sqlglot import exp
    if isinstance(node, (exp.EQ, exp.NEQ)):
        return " ".join([type(node).__name__] + sorted([node.this.sql(), node.expression.sql()])).lower()
    if isinstance(node, (exp.GT, exp.GTE)):
        node = (exp.LT if isinstance(node, exp.GT) else exp.LTE)(this=node.expression.copy(), expression=node.this.copy())
    return node.sql().lower()


def _same_logic(old, new) -> bool | None:
    """Whether two AND/OR/NOT formulas over the same leaves are true for the same leaf values (each true, false or NULL).
    None when their leaves differ: that is a changed leaf, measured on its own."""
    from itertools import product
    from sqlglot import exp
    keys = sorted({_formula_key(n) for n, _ in _leaves(old)})
    if keys != sorted({_formula_key(n) for n, _ in _leaves(new)}):
        return None
    if len(keys) > 8:
        return False

    def value(e, env):
        if isinstance(e, exp.Paren):
            return value(e.this, env)
        if isinstance(e, exp.Not):
            v = value(e.this, env)
            return None if v is None else not v
        if isinstance(e, (exp.And, exp.Or)):
            a, b = value(e.this, env), value(e.expression, env)
            decisive = isinstance(e, exp.Or)
            if a is decisive or b is decisive:
                return decisive
            return None if a is None or b is None else not decisive
        return env[_formula_key(e)]

    return all((value(old, env) is True) == (value(new, env) is True)
               for env in (dict(zip(keys, v)) for v in product((True, False, None), repeat=len(keys))))


def _count_probe(select, cond, rows_where):
    """Counts the rows (groups, for a grouped SELECT) passing `rows_where`, and those on which `cond` is true."""
    from sqlglot import exp
    if _from_of(select) is None:
        raise ValueError("no FROM")
    inner = exp.Select()
    inner.set("from_" if "from_" in select.args else "from", _from_of(select).copy())
    inner.set("joins", [j.copy() for j in select.args.get("joins") or []])
    group = select.args.get("group")
    grouped = group is not None or select.args.get("having") is not None or any(
        e.find(exp.AggFunc) for e in select.expressions)
    aliases = {e.alias.lower(): e.this for e in select.expressions if isinstance(e, exp.Alias)}

    def inline(e):
        e = exp.Paren(this=e.copy())
        for col in list(e.find_all(exp.Column)):
            if not col.table and col.name.lower() in aliases and grouped:
                col.replace(aliases[col.name.lower()].copy())
        return e.this

    cond = inline(cond)
    rows_where = [inline(w) for w in rows_where]
    if select.args.get("where") is not None:
        inner.set("where", select.args["where"].copy())
    if group is not None:
        if group.args.get("all"):
            raise ValueError("GROUP BY ALL")
        group = group.copy()
        outputs = [e.unalias() for e in select.expressions]
        group.set("expressions", [outputs[int(g.this) - 1].copy() if isinstance(g, exp.Literal) and not g.is_string else g
                                  for g in group.expressions])
        inner.set("group", group)
    test = None
    for w in rows_where:
        test = exp.Paren(this=w) if test is None else exp.And(this=test, expression=exp.Paren(this=w))
    if grouped:
        if test is not None:
            inner.set("having", exp.Having(this=test))
    elif test is not None:
        where = inner.args.get("where")
        inner.set("where", exp.Where(this=test if where is None else
                                     exp.And(this=exp.Paren(this=where.this), expression=test)))
    inner.set("expressions", [exp.alias_(_holds(cond), "t")])
    return exp.select(exp.alias_(exp.Count(this=exp.Star()), "n"), exp.alias_(exp.Sum(this=exp.column("t")), "t")) \
        .from_(inner.subquery("fw_c"))


def _count(tree, select, cond, rows_where, dialect, schema, inputs, enough, drop=()):
    """(rows, rows on which cond is true) over the inputs, stopping once `enough(rows, true)`; None when it cannot run.
    `drop` names clauses of the SELECT to leave out; without its WHERE and GROUP BY the rows of its FROM are counted."""
    from sqlglot import exp
    from fixwitness.sqlequiv import _run
    try:
        source = select.copy()
        for key in drop:
            source.set(key, None)
        if "group" in drop:
            source.set("expressions", [exp.Literal.number(1)])
        sql = _with_ctes(tree, select, _count_probe(source, cond, rows_where)).sql(dialect=dialect)
    except Exception:
        return None
    rows = true_n = ran = 0
    for inp in inputs:
        r = _run(sql, dialect, schema, inp.tables)
        if r[0] != "ok":
            if str(r[1]).startswith(("BinderException", "CatalogException")):
                break
            continue
        ran += 1
        row = r[1].rows[0] if r[1].rows else (0, 0)
        rows += int(row[0] or 0)
        true_n += int(row[1] or 0)
        if enough(rows, true_n):
            break
    return (rows, true_n) if ran else None


def _own_cases(select) -> list:
    from sqlglot import exp
    return [c for c in select.find_all(exp.Case) if c.find_ancestor(exp.Select) is select]


def _has_logic(select) -> bool:
    return bool(select.args.get("where") is not None or select.args.get("having") is not None or _own_cases(select)
                or any(j.args.get("on") is not None for j in select.args.get("joins") or []))


def _case_tests(case) -> tuple:
    """What picks a CASE's branch: its operand and WHEN tests."""
    return (_strip(case.this).sql() if case.this is not None else None,
            tuple(_strip(b.this).sql() for b in case.args.get("ifs") or []))


def _unpaired_gaps(old_selects, new_selects) -> list:
    """When the SELECTs cannot be matched: a CASE, HAVING or regrouped condition that is not on the old side as
    written cannot be measured, so it is a gap."""
    from sqlglot import exp

    def formulas(selects):
        out = []
        for s in selects:
            out += [("WHERE", s.args["where"].this)] if s.args.get("where") is not None else []
            out += [("ON", j.args["on"]) for j in s.args.get("joins") or [] if j.args.get("on") is not None]
            out += [("HAVING", s.args["having"].this)] if s.args.get("having") is not None else []
        return out

    old_formulas, old_cases = formulas(old_selects), [c for s in old_selects for c in _own_cases(s)]
    old_text = {(k, _strip(f).sql()) for k, f in old_formulas}
    old_case_text = {_strip(c).sql() for c in old_cases}
    odd = []
    for kind, f in formulas(new_selects):
        if (kind, _strip(f).sql()) in old_text:
            continue
        if kind == "HAVING" or any(k == kind and _same_logic(o, f) is False for k, o in old_formulas):
            odd.append((kind, f))
    old_tests = {_case_tests(c) for c in old_cases}
    odd += [("CASE", c) for s in new_selects for c in _own_cases(s)
            if _strip(c).sql() not in old_case_text and _case_tests(c) in old_tests]
    new_text = {(k, _strip(f).sql()) for k, f in formulas(new_selects)}
    dropped = [(k, f) for k, f in old_formulas if k == "HAVING" and (k, _strip(f).sql()) not in new_text]
    return [{"where": f"{side} query, {kind} {node.sql()}",
             "reason": "could not be measured: the two queries' SELECTs do not match up", "rows": 0, "true": 0, "false": 0}
            for side, found in (("new", odd), ("old", dropped)) for kind, node in found]


def _pair_gaps(old, new, old_select, new_select, dialect, schema, inputs) -> list:
    """Changes between two matching SELECTs that no single changed condition shows: AND/OR regrouped over the same
    conditions, a CASE result under a branch no row reaches, and a HAVING term no group exercises."""
    from sqlglot import exp
    out: list = []

    def gap(label, result, why):
        rows, true_n = result or (0, 0)
        out.append({"where": f"new query, {label}", "reason": why if result else "could not be measured",
                    "rows": rows, "true": true_n, "false": rows - true_n})

    def regrouped(kind, o, n, drop=()):
        if o is None or n is None or o.sql() == n.sql() or _same_logic(o, n) is not False:
            return
        differ = exp.NEQ(this=_holds(o), expression=_holds(n))
        result = _count(old, old_select, differ, [], dialect, schema, inputs, lambda r, t: t, drop)
        if not result or not result[1]:
            gap(f"{kind} {n.sql(dialect=dialect)}", result,
                "no generated row on which the old and the new combination of these conditions differ")

    def body(select, key):
        return select.args[key].this if select.args.get(key) is not None else None

    every_row = ("where", "group", "having")
    regrouped("WHERE", body(old_select, "where"), body(new_select, "where"), every_row)
    for oj, nj in zip(old_select.args.get("joins") or [], new_select.args.get("joins") or []):
        regrouped("ON", oj.args.get("on"), nj.args.get("on"), every_row)
    regrouped("HAVING", body(old_select, "having"), body(new_select, "having"), ("having",))

    old_cases, new_cases = _own_cases(old_select), _own_cases(new_select)
    if len(old_cases) == len(new_cases):
        case_pairs = list(zip(old_cases, new_cases))
    else:   # a CASE was added or dropped: match the others by what picks their branch
        texts = {_strip(c).sql() for c in old_cases}
        case_pairs = [(o, n) for n in new_cases if _strip(n).sql() not in texts
                      for o in [c for c in old_cases if _case_tests(c) == _case_tests(n)][:1]]
    for o, n in case_pairs:
        oi, ni = o.args.get("ifs") or [], n.args.get("ifs") or []
        if len(oi) != len(ni) or (o.this is None) != (n.this is None):
            continue

        def when(case, branch):
            return branch.this if case.this is None else exp.EQ(this=case.this.copy(), expression=branch.this.copy())

        for a, b in zip(oi, ni):
            regrouped("CASE", when(o, a), when(n, b), ("having",))
        if [when(o, a).sql() for a in oi] != [when(n, b).sql() for b in ni]:
            continue
        results = [(_strip(a.args["true"]).sql(), _strip(b.args["true"]).sql()) for a, b in zip(oi, ni)]
        results.append(tuple(_strip(c.args.get("default") or exp.Null()).sql() for c in (o, n)))
        earlier: list = []
        for i, (x, y) in enumerate(results):
            reached = list(earlier)
            if i < len(oi):
                reached.append(when(o, oi[i]))
                earlier.append(exp.EQ(this=_holds(when(o, oi[i])), expression=exp.Literal.number(0)))
            if x == y or not reached:
                continue
            cond = reached[0]
            for c in reached[1:]:
                cond = exp.And(this=exp.Paren(this=cond), expression=exp.Paren(this=c))
            grouped = old_select.args.get("group") is not None or any(e.find(exp.AggFunc) for e in old_select.expressions)
            if grouped and not cond.find(exp.AggFunc):
                # the rows are read by an aggregate: a changed result shows for certain in a group whose every row
                # takes this branch (SUM over only NULLs is NULL, over zeros is 0), so one such group has to exist
                cond = exp.EQ(this=exp.Min(this=_holds(cond)), expression=exp.Literal.number(1))
            result = _count(old, old_select, cond, [], dialect, schema, inputs, lambda r, t: t, ("having",))
            if not result or not result[1]:
                gap(f"CASE RESULT {y}", result, "no generated row reaches the branch whose result changed")
    o_having, n_having = body(old_select, "having"), body(new_select, "having")
    for side, tree, select, having, other in (("old", old, old_select, o_having, n_having),
                                              ("new", new, new_select, n_having, o_having)):
        if having is None:
            continue
        seen = {(_leaf_text(n), neg) for n, neg in _leaves(other)} if other is not None else set()
        terms = _split_and(having)
        for i, term in enumerate(terms):
            for leaf, negated in _leaves(term):
                text = _leaf_text(leaf)
                if (text, negated) in seen or _is_tautology(term):
                    continue
                decides = exp.NEQ(this=_holds(_with_leaf(term, text, True)), expression=_holds(_with_leaf(term, text, False)))
                result = _count(tree, select, leaf, [t for j, t in enumerate(terms) if j != i] + [decides],
                                dialect, schema, inputs, lambda r, t: t and r > t)
                null_test = isinstance(leaf, exp.Is) and isinstance(leaf.expression, exp.Null)
                if result and (0 < result[1] < result[0] or null_test and result[0]):
                    continue
                out.append({"where": f"{side} query, HAVING {leaf.sql(dialect=dialect)}",
                            "reason": "could not be measured" if not result else
                            f"one answer only on the {result[0]} groups where it decides the HAVING",
                            "rows": (result or (0, 0))[0], "true": (result or (0, 0))[1],
                            "false": result[0] - result[1] if result else 0})
    return out


def _is_tautology(e) -> bool:
    """`x IS NOT NULL OR x IS NULL`, TRUE, 1 = 1: a term that cannot be false, so "never false" says nothing about reach."""
    from sqlglot import exp
    if isinstance(e, exp.Paren):
        return _is_tautology(e.this)
    if isinstance(e, exp.Boolean):
        return bool(e.this)
    if isinstance(e, exp.EQ) and isinstance(e.left, exp.Literal) and e.left == e.right:
        return True
    if isinstance(e, exp.Or):
        def split(n):
            n = n.this if isinstance(n, exp.Paren) else n
            if isinstance(n, exp.Not) and isinstance(n.this, exp.Is):
                return ("notnull", n.this.this)
            if isinstance(n, exp.Is) and isinstance(n.expression, exp.Null):
                return ("null", n.this)
            return None
        l, r = split(e.left), split(e.right)
        return bool(l and r and l[0] != r[0] and l[1] == r[1])
    return False


def _visible_withs(select) -> list:
    """[(CTEs, recursive)] of every WITH the SELECT can see, innermost first: its own, then those of each query around it.
    A SELECT inside a CTE body sees only the CTEs written before that one."""
    from sqlglot import exp
    path = []
    node = select
    while node is not None:
        path.append(node)
        node = node.parent
    above = {id(n) for n in path}
    levels = []
    for node in path:
        w = node.args.get("with_") or node.args.get("with")
        if not isinstance(w, exp.With):
            continue
        ctes = list(w.expressions)
        recursive = bool(w.args.get("recursive"))
        inside = next((i for i, c in enumerate(ctes) if id(c) in above), None)
        if inside is not None:
            name = ctes[inside].alias_or_name.lower()
            if recursive and any(t.name.lower() == name and not t.db for t in ctes[inside].this.find_all(exp.Table)):
                raise ValueError("inside a recursive CTE")
            ctes = ctes[:inside]
        if ctes:
            levels.append((ctes, recursive))
    return levels


def _with_ctes(tree, select, probe):
    """Give a probe the CTEs its SELECT can see (a SELECT that reads a CTE cannot run without them). Each WITH stays on
    its own level, so a name defined twice resolves as it does in the query."""
    from sqlglot import exp
    from fixwitness.covgate import _set_arg
    for i, (ctes, recursive) in enumerate(_visible_withs(select)):
        if i:
            probe = exp.select("*").from_(probe.subquery(f"fw_w{i}"))
        _set_arg(probe, "with", exp.With(expressions=[c.copy() for c in ctes], recursive=recursive))
    return probe


def _selects(tree):
    from sqlglot import exp
    return [s for s in tree.find_all(exp.Select)]


def _unmeasured(label: str, err) -> dict:
    """A gap for a changed condition whose probe could not run: nothing shows a difference in it could have been seen."""
    return {"where": label, "reason": f"could not be measured ({str(err)[:200]})", "rows": 0, "true": 0, "false": 0}


def _aggregate_measured(tree, select, idx: int, other_leaves: set, dialect, schema, inputs) -> bool:
    """Whether a CASE WHEN test over aggregates, which the row-by-row probe cannot run, holds and fails on some group
    where it decides the branch."""
    from sqlglot import exp
    a = _atoms(select)[idx]
    if a.kind != "case" or not a.expr.find(exp.AggFunc):
        return False
    branch = a.expr.parent
    case = branch.parent
    context = []
    if select.args.get("having") is not None:
        context.append(select.args["having"].this)
    for earlier in case.args.get("ifs") or []:
        if earlier is branch:
            break
        when = earlier.this if case.this is None else exp.EQ(this=case.this.copy(), expression=earlier.this.copy())
        context.append(exp.EQ(this=_holds(when), expression=exp.Literal.number(0)))
    leaves = _leaves(a.expr)
    changed = [(leaf, neg) for leaf, neg in leaves if (_leaf_text(leaf), neg) not in other_leaves] or leaves
    for leaf, _ in changed:
        text = _leaf_text(leaf)
        decides = exp.NEQ(this=_holds(_with_leaf(a.expr, text, True)), expression=_holds(_with_leaf(a.expr, text, False)))
        where = context + ([decides] if len(leaves) > 1 else [])
        result = _count(tree, select, leaf, where, dialect, schema, inputs, lambda r, t: t and r > t, ("having",))
        if not result or not 0 < result[1] < result[0]:
            return False
    return True


def _seeing_outer(select):
    """A correlated subquery reads columns of the query around it, so its probes need those sources too: the SELECT with
    them cross joined on, or the SELECT itself when it names nothing from outside."""
    from sqlglot import exp

    def sources(sel):
        fc = _from_of(sel)
        return ([fc.this] if fc is not None else []) + [j.this for j in sel.args.get("joins") or []]

    named = {s.alias_or_name.lower() for s in sources(select)}
    wanted = {c.table.lower() for c in select.find_all(exp.Column) if c.table} - named
    extra = []
    outer = select.parent_select
    while outer is not None and wanted:
        for src in sources(outer):
            name = src.alias_or_name.lower()
            if name in wanted and not any(n is select for n in src.walk()):
                extra.append(src)
                wanted.discard(name)
        outer = outer.parent_select
    if not extra or _from_of(select) is None:
        return select
    copy = select.copy()
    copy.set("joins", list(copy.args.get("joins") or []) + [exp.Join(this=src.copy(), kind="CROSS") for src in extra])
    copy.parent = select.parent   # it still sees the same CTEs
    return copy


def changed_set_ops(old_tree, new_tree) -> list:
    """(old node, new node) for each UNION / INTERSECT / EXCEPT whose ALL flag differs between the two queries."""
    from sqlglot import exp
    olds = list(old_tree.find_all(exp.Union, exp.Intersect, exp.Except))
    news = list(new_tree.find_all(exp.Union, exp.Intersect, exp.Except))
    if len(olds) != len(news):
        return []
    return [(a, b) for a, b in zip(olds, news) if bool(a.args.get("distinct")) != bool(b.args.get("distinct"))]


def _set_op_gaps(old_tree, new_tree, dialect, schema, inputs) -> list:
    """A change between ALL and DISTINCT shows only where the two forms return different rows. No such input, no answer."""
    from sqlglot import exp
    from fixwitness.sqlequiv import _run
    gaps = []
    for old_node, new_node in changed_set_ops(old_tree, new_tree):
        word = type(old_node).__name__.upper()
        label = f"old query, {word}{'' if old_node.args.get('distinct') else ' ALL'}"
        key = "with_" if "with_" in exp.Select.arg_types else "with"
        probes = []
        for distinct in (False, True):
            q = old_node.copy()
            q.set("distinct", distinct)
            if old_node is not old_tree and old_tree.args.get(key) is not None:
                q.set(key, old_tree.args[key].copy())
            probes.append(q.sql(dialect=dialect))
        shown, ran, err = False, 0, None
        for inp in inputs:
            both = [_run(p, dialect, schema, inp.tables) for p in probes]
            bad = [r for r in both if r[0] != "ok"]
            if bad:
                err = bad[0][1]
                continue
            ran += 1
            if sorted(map(repr, both[0][1].rows)) != sorted(map(repr, both[1][1].rows)):
                shown = True
                break
        if not shown:
            why = (f"no generated input produced a duplicate row, so ALL against DISTINCT was never exercised" if ran
                   else f"ALL against DISTINCT could not be measured ({str(err)[:200]})")
            gaps.append({"where": label, "reason": why, "rows": 0, "true": 0, "false": 0})
    return gaps


def _merge_keys(select):
    """What makes two rows of this SELECT count as one: its GROUP BY keys, DISTINCT [ON] columns, or the whole input for an
    aggregate without GROUP BY. None: no rows are merged. Constants and table names are left out."""
    from sqlglot import exp
    shown = list(select.expressions)
    named = {e.alias.lower(): e.unalias() for e in shown if isinstance(e, exp.Alias)}

    def key(node):
        if isinstance(node, exp.Literal) and not node.is_string and node.this.isdigit() and 0 < int(node.this) <= len(shown):
            node = shown[int(node.this) - 1].unalias()
        elif isinstance(node, exp.Column) and not node.table and node.name.lower() in named:
            node = named[node.name.lower()]
        node = node.unnest()   # parentheses round a key change nothing
        if node.find(exp.Column) is None and not isinstance(node, exp.Star):
            return None
        node = node.copy()
        for column in node.find_all(exp.Column):
            for part in ("table", "db", "catalog"):
                column.set(part, None)
        return node.sql().lower()

    distinct, group = select.args.get("distinct"), select.args.get("group")
    keys: list = []
    if group is not None:
        if any(group.args.get(k) for k in ("rollup", "cube", "grouping_sets", "all", "totals")):
            return frozenset([group.sql().lower()])
        keys += [key(g) for g in group.expressions]
    if distinct is not None:
        on = distinct.args.get("on")
        nodes = (list(on.expressions) if isinstance(on, exp.Tuple) else [on]) if on is not None else [e.unalias() for e in shown]
        keys += [key(n) for n in nodes]
    if group is None and distinct is None:
        own = [a for e in shown for a in e.find_all(exp.AggFunc)
               if a.find_ancestor(exp.Select) is select and a.find_ancestor(exp.Window) is None]
        return frozenset() if own else None
    return frozenset(k for k in keys if k is not None)


def _members_only(select) -> bool:
    """A list behind IN or EXISTS holds the same members however often each one appears."""
    from sqlglot import exp
    p = select.parent
    behind = isinstance(p, (exp.In, exp.Exists)) or isinstance(p, exp.Subquery) and isinstance(p.parent, exp.In)
    return behind and not select.args.get("limit") and not any(select.find_all(exp.AggFunc))


def _declared_keys(constraints) -> dict:
    """{table: [(columns, never null)]} for each declared primary key and unique constraint."""
    out: dict = {}
    for table, info in (constraints or {}).items():
        solid = {c.lower() for c in info.get("not_null") or []}
        keys = [(frozenset(c.lower() for c in u), {c.lower() for c in u} <= solid) for u in info.get("unique") or [] if u]
        if info.get("primary_key"):
            keys.append((frozenset(c.lower() for c in info["primary_key"]), True))
        out.setdefault(table.lower(), []).extend(keys)
    return out


def _adds_no_rows(select, join, ctes: dict, declared: dict) -> str:
    """How a LEFT JOIN leaves the rows as they were. "unread": no column of it is used and it repeats nothing that could show,
    so it can be left out altogether. "once": it matches each row at most once and its columns are only shown. "": neither."""
    from sqlglot import exp
    item, on = join.this, join.args.get("on")
    if str(join.args.get("side") or "").upper() != "LEFT" or join.args.get("method") or join.args.get("kind") not in (None, "", "OUTER"):
        return ""
    if on is None or not isinstance(item, (exp.Table, exp.Subquery)) or not item.alias_or_name:
        return ""
    alias = item.alias_or_name.lower()

    def outside(node):
        for child in node.iter_expressions():
            if child is not join and not isinstance(child, exp.With):
                yield child
                yield from outside(child)

    shown = {id(n) for e in select.expressions for n in e.walk()}
    read = False
    for node in outside(select):
        if isinstance(node, exp.Column) and (not node.table or node.table.lower() == alias):
            if id(node) not in shown:
                return ""   # a filter, a key or another join may depend on it
            read = True
        if isinstance(node, exp.Star) and not isinstance(node.parent, (exp.Count, exp.Column)):
            return ""
    # each row matches at most once
    matched = set()
    for term in _split_and(on):
        term = term.unnest()
        if isinstance(term, exp.EQ):
            for a, b in ((term.this, term.expression), (term.expression, term.this)):
                if isinstance(a, exp.Column) and a.table.lower() == alias and not (isinstance(b, exp.Column) and b.table.lower() == alias):
                    matched.add(a.name.lower())
    body, once = item.this if isinstance(item, exp.Subquery) else None, "unread" if not read else "once"
    if isinstance(item, exp.Table) and not item.args.get("db"):
        if item.name.lower() in ctes:
            body = ctes[item.name.lower()][0]
        elif any(key <= matched for key, _ in declared.get(item.name.lower(), [])):
            return once
    if isinstance(body, exp.Select) and not any(isinstance(e, exp.Star) or e.find(exp.Explode, exp.Unnest) for e in body.expressions):
        group, distinct = body.args.get("group"), body.args.get("distinct")
        if distinct is not None and distinct.args.get("on") is None and {n.lower() for n in body.named_selects} <= matched:
            return once
        if group is not None and group.expressions and all(isinstance(g, exp.Column) for g in group.expressions):
            names = {e.unalias().name.lower(): e.alias_or_name.lower() for e in body.expressions
                     if isinstance(e.unalias(), exp.Column)}
            if {names.get(g.name.lower()) for g in group.expressions} <= matched:
                return once
    # or a repeated row cannot show: everything is DISTINCT, grouped, or counted in ways that ignore repeats
    own = [a for a in select.find_all(exp.AggFunc) if a.find_ancestor(exp.Select) is select]
    if read or select.find(exp.Window, exp.Anonymous) or not (own or select.args.get("distinct") or select.args.get("group")):
        return ""
    return "unread" if all(isinstance(a, (exp.Min, exp.Max)) or isinstance(a.this, exp.Distinct) for a in own) else ""


def _keyed_entry(select, joins: list, ctes: dict, declared: dict, quiet: set):
    """(the DISTINCT / GROUP BY keys that matter, whether they merge anything). A column of a table whose declared key is
    already among the keys splits no group; DISTINCT over one table's declared key merges no rows."""
    from sqlglot import exp
    frm = _from_of(select)
    sources = ([frm.this] if frm is not None else []) + [j.this for j in joins]
    tables = {t.alias_or_name.lower(): t.name.lower() for t in sources
              if isinstance(t, exp.Table) and not t.args.get("db") and t.name.lower() not in ctes}
    group, distinct, shown = select.args.get("group"), select.args.get("distinct"), list(select.expressions)
    if not declared or not tables or distinct is not None and distinct.args.get("on") is not None:
        return _merge_keys(select), True
    named = {e.alias.lower(): e.unalias() for e in shown if isinstance(e, exp.Alias)}

    def column(node):
        if isinstance(node, exp.Literal) and not node.is_string and node.this.isdigit() and 0 < int(node.this) <= len(shown):
            node = shown[int(node.this) - 1]
        node = node.unalias().unnest()
        if not isinstance(node, exp.Column):
            return None
        if not node.table and node.name.lower() in named and node.name.lower() != named[node.name.lower()].sql().lower():
            node = named[node.name.lower()]
            if not isinstance(node, exp.Column):
                return None
        alias = node.table.lower() or (next(iter(tables)) if len(sources) == 1 else "")
        return (alias, node.name.lower()) if alias in tables else None

    items = list(group.expressions) if group is not None else shown
    have = {c for c in map(column, items) if c}
    fixed = {}   # alias -> the declared key found among the keys
    for alias, table in tables.items():
        for key, never_null in declared.get(table, []):
            if never_null and all((alias, c) in have for c in key):
                fixed[alias] = key
                break
    if group is not None and fixed:   # MAX or MIN of a column the keys determine is just that column
        for e in shown:
            for a in e.find_all(exp.Max, exp.Min):
                found = column(a.this) if isinstance(a.this, exp.Column) else None
                if found and found[0] in fixed:
                    quiet.add(id(a))
    aggregates = any(a.find_ancestor(exp.Select) is select and a.find_ancestor(exp.Window) is None
                     for e in shown for a in e.find_all(exp.AggFunc))
    if len(sources) == 1 and fixed and not aggregates and not any(e.find(exp.Explode, exp.Unnest) for e in shown):
        return None, False
    if group is not None and fixed and not any(group.args.get(k) for k in ("rollup", "cube", "grouping_sets", "all", "totals")):
        trimmed = select.copy()
        trimmed.args["group"].set("expressions", [g.copy() for g in items
                                                  if not (column(g) and column(g)[0] in fixed and column(g)[1] not in fixed[column(g)[0]])])
        return _merge_keys(trimmed), True
    return _merge_keys(select), True


def _bare(node) -> str:
    """An expression's text without table names or outer parentheses."""
    from sqlglot import exp
    node = node.unnest().copy()
    for column in node.find_all(exp.Column):
        for part in ("table", "db", "catalog"):
            column.set(part, None)
    return node.sql().lower()


def _is_number(node, value: str) -> bool:
    from sqlglot import exp
    return isinstance(node, exp.Literal) and not node.is_string and node.this == value


def _aggregate(node) -> str:
    """Which aggregate this is. SUM(1) counts rows, and SUM of 1 or else 0 is a COUNT of the matching rows."""
    from sqlglot import exp
    arg = node.this
    if isinstance(node, exp.Sum):
        if _is_number(arg, "1"):
            return "Count of rows"
        if isinstance(arg, exp.Case) and _is_number(arg.args.get("default"), "0") \
                and all(_is_number(i.args.get("true"), "1") for i in arg.args.get("ifs") or []):
            return "Count"
    whole = isinstance(node, exp.Count) and isinstance(arg, (exp.Star, exp.Literal))
    return type(node).__name__ + (" of rows" if whole else "") + (" DISTINCT" if isinstance(arg, exp.Distinct) else "")


def _sorted_by(node) -> str:
    """One ORDER BY item, the same whether or not the default direction is written out."""
    first = " nulls first" if node.args.get("nulls_first") else ""
    return f"{_bare(node.this)} {'desc' if node.args.get('desc') else 'asc'}{first}"


def shape(trees, constraints=None) -> Counter:
    """The parts of a query that merge, pick or multiply rows: set operators with ALL, DISTINCT, DISTINCT ON and GROUP BY
    keys, LIMIT and OFFSET, join kinds, aggregate functions, window partitions, orders and frames, and the ORDER BY that
    decides which rows LIMIT or DISTINCT ON keep, each counted with every CTE written out where it is read."""
    from sqlglot import exp
    found: Counter = Counter()
    declared = _declared_keys(constraints)
    quiet: set = set()   # joins that repeat no row, aggregates of one value

    def visit(node, ctes: dict, open_: frozenset) -> None:
        with_ = node.args.get("with_") or node.args.get("with")
        if with_ is not None:
            ctes = dict(ctes)
            for cte in with_.expressions:
                name, seen = cte.alias.lower(), dict(ctes)
                ctes[name] = (cte.this, ctes if with_.args.get("recursive") else seen, cte)
        if isinstance(node, (exp.Union, exp.Intersect, exp.Except)):
            found["set operator", type(node).__name__.upper() + ("" if node.args.get("distinct") else " ALL")] += 1
        elif isinstance(node, exp.Select):
            joins = node.args.get("joins") or []
            how = [_adds_no_rows(node, j, ctes, declared) for j in joins]
            idle = [j for j, h in zip(joins, how) if h == "unread"]
            quiet.update(id(j) for j, h in zip(joins, how) if h == "once")
            distinct = node.args.get("distinct")
            if (distinct is not None or node.args.get("group") is not None) and not _members_only(node):
                on = distinct is not None and distinct.args.get("on") is not None
                keys, merges = _keyed_entry(node, [j for j in joins if not any(j is i for i in idle)], ctes, declared, quiet)
                if merges:
                    found["DISTINCT ON" if on else "DISTINCT or GROUP BY keys", ", ".join(sorted(keys or ()))] += 1
        elif isinstance(node, (exp.Limit, exp.Offset, exp.Fetch)):
            found["LIMIT or OFFSET", node.sql().lower()] += 1
        elif isinstance(node, exp.Window):
            order = node.args.get("order")
            found["window partition or order", "|".join(sorted(map(_bare, node.args.get("partition_by") or [])))
                  + " / " + ", ".join(map(_sorted_by, order.expressions if order is not None else []))] += 1
        elif isinstance(node, exp.AggFunc) and not isinstance(node, exp.AnyValue) and id(node) not in quiet:
            found["aggregate function", _aggregate(node)] += 1
        elif isinstance(node, exp.WindowSpec):
            found["window frame", node.sql().lower()] += 1
        elif isinstance(node, exp.Lateral):
            found["join kind", f"lateral {node.args.get('cross_apply')}"] += 1
        elif isinstance(node, exp.Join):
            method, side, kind = (str(node.args.get(k) or "").upper() for k in ("method", "side", "kind"))
            if kind in ("INNER", "OUTER", "CROSS", "STRAIGHT_JOIN"):   # a comma, CROSS or inner join differs only by condition
                kind = ""
            if (method or side or kind) and id(node) not in quiet:
                found["join kind", " ".join(w for w in (method, side, kind) if w)] += 1
        order, distinct = node.args.get("order"), node.args.get("distinct")
        if isinstance(node, exp.Query) and isinstance(order, exp.Order) and (
                node.args.get("limit") or node.args.get("offset") or isinstance(distinct, exp.Distinct) and distinct.args.get("on")):
            found["ORDER BY that picks rows", ", ".join(map(_sorted_by, order.expressions))] += 1
        if isinstance(node, exp.Table) and not node.args.get("db"):
            name = node.name.lower()
            if name in ctes:
                body, seen, cte = ctes[name]
                if id(cte) not in open_:
                    visit(body, seen, open_ | {id(cte)})
        skip = idle if isinstance(node, exp.Select) else []
        for child in node.iter_expressions():
            if not isinstance(child, exp.With) and not any(child is j for j in skip):
                visit(child, ctes, open_)

    for tree in trees:
        if tree is not None:
            visit(tree, {}, frozenset())
    return found


def _merge_gaps(old_selects, new_selects) -> list:
    """Which rows count as duplicates changed (GROUP BY a, b turned into DISTINCT ON (a), a dropped DISTINCT). Inputs that
    show it need rows alike on some keys and unlike on others, matched through every join above, so not finding a
    difference is no evidence."""
    gaps = []
    for number, (a, b) in enumerate(zip(old_selects, new_selects), 1):
        if not any(x.args.get("group") or x.args.get("distinct") for x in (a, b)):
            continue
        if _members_only(a) and _members_only(b):
            continue
        if _merge_keys(a) != _merge_keys(b):
            gaps.append({"where": f"SELECT #{number}, rows merged into one",
                         "reason": "which rows count as duplicates changed (GROUP BY or DISTINCT keys)",
                         "rows": 0, "true": 0, "false": 0})
    return gaps


def coverage_gaps(old_sql: str, new_sql: str, schema, old_dialect, new_dialect, inputs) -> dict:
    """`inputs`: list of objects with .tables ({table: rows}) as made by sqlequiv.generate_inputs."""
    import sqlglot
    from fixwitness.sqlequiv import _coming, _run
    trees = {}
    for side, sql, d in (("old", old_sql, old_dialect), ("new", new_sql, new_dialect)):
        try:
            trees[side] = (sqlglot.parse_one(sql.strip().rstrip(";"), read=d), d)
        except Exception as exc:
            differs = bool(inputs) and old_sql.split() != new_sql.split()
            return {"changed": int(differs), "gaps": [_unmeasured(f"{side} query", exc)] if differs else [],
                    "not_analysed": [f"{side} query not read for coverage: {exc}"], "inputs": len(inputs)}
    texts = {s: {a.text for sel in _selects(t) for a in _atoms(sel)} for s, (t, _) in trees.items()}
    leaves = {s: {(_leaf_text(n), neg) for sel in _selects(t) for a in _atoms(sel) for n, neg in _leaves(a.expr)}
              for s, (t, _) in trees.items()}
    other = {"old": "new", "new": "old"}
    gaps, not_analysed, changed = [], [], 0

    def unmeasured(label: str, err) -> None:
        not_analysed.append(f"{label}: {err}")
        if inputs:   # with no inputs this is only a report on a static proof
            gaps.append(_unmeasured(label, err))

    for side, (tree, dialect) in trees.items():
        for own in _selects(tree):
            one_row = _from_of(own) is None
            if one_row:
                if not _atoms(own):
                    continue
                from sqlglot import exp   # a test in a SELECT with no FROM is still true or false: read it over one row
                own.from_(exp.select(exp.alias_(exp.Literal.number(1), "fw_one")).subquery("fw_one"), copy=False)
            sel = _seeing_outer(own)
            for idx, a in enumerate(_atoms(sel)):
                if a.text in texts[other[side]]:
                    continue
                changed += 1
                label = f"{side} query, {a.kind.upper()} {a.expr.sql(dialect=dialect)}"
                try:
                    probe_sql = _with_ctes(tree, sel, _probe(sel, idx)).sql(dialect=dialect)
                except Exception as exc:
                    unmeasured(label, exc)
                    continue
                rows = true_n = false_n = ran = 0
                err = None
                for inp in _coming(inputs, lambda i: i.tables, [(probe_sql, dialect)], schema):
                    r = _run(probe_sql, dialect, schema, inp.tables)
                    if r[0] != "ok":
                        err = r[1]
                        if str(err).startswith(("BinderException", "CatalogException")):
                            break   # the probe names something that is not there: no row changes that
                        continue
                    ran += 1
                    row = r[1].rows[0] if r[1].rows else (0, 0, 0)
                    rows += int(row[0] or 0)
                    true_n += int(row[1] or 0)
                    false_n += int(row[2] or 0)
                    if rows and true_n and false_n:   # later inputs cannot turn this into a gap
                        break
                if ran == 0:
                    if not _aggregate_measured(tree, sel, idx, leaves[other[side]], dialect, schema, inputs):
                        unmeasured(label, err)
                    continue
                why = None
                if rows == 0:
                    why = "evaluated on no rows (the joined tables never produced a row for it)"
                elif true_n == 0:
                    why = f"never true on {rows} evaluated rows"
                elif false_n == 0:
                    why = f"never false on {rows} evaluated rows (it filtered nothing)"
                if why is None:
                    try:
                        rp = _reached_probe(sel, idx)
                        rp_sql = _with_ctes(tree, sel, rp).sql(dialect=dialect) if rp is not None else None
                    except Exception:
                        rp_sql = None   # the reached-rows check is an extra; the plain probe above already ran
                    if rp_sql:
                        r_rows = r_true = r_false = r_ran = 0
                        for inp in inputs:
                            r = _run(rp_sql, dialect, schema, inp.tables)
                            if r[0] != "ok":
                                break   # the answer below needs every input to run
                            r_ran += 1
                            row = r[1].rows[0] if r[1].rows else (0, 0, 0)
                            r_rows += int(row[0] or 0)
                            r_true += int(row[1] or 0)
                            r_false += int(row[2] or 0)
                            if r_true and r_false:
                                break
                        if r_ran == len(inputs) and r_rows and r_false == 0 and r_true:
                            # the term was never what decided a row: every row that passed the other terms passed this one too, so
                            # a query that adds, drops or changes it returns the same rows on these inputs
                            why = (f"never false on the {r_rows} rows that pass the other WHERE terms "
                                   f"(it filtered nothing there)")
                            rows, true_n, false_n = r_rows, r_true, 0
                        elif r_ran == len(inputs) and r_true == 0:
                            why = (f"never true on the {r_rows} rows that pass the other WHERE terms "
                                   f"(they make this term unreachable)" if r_rows else
                                   "never true: no generated row passes the other WHERE terms, so this term is never reached")
                            rows, true_n, false_n = r_rows, 0, 0
                if why:
                    gaps.append({"where": label, "reason": why, "rows": rows, "true": true_n, "false": false_n})
                    continue
                gap, note = _deciding_gap(tree, sel, idx, leaves[other[side]], dialect, schema, inputs)
                if note:
                    unmeasured(f"{side} query, {note[0]}", note[1])
                if gap:
                    gaps.append({"where": f"{side} query, {gap.pop('label')}", **gap})
            if one_row:
                own.set("from_" if "from_" in own.args else "from", None)
    # a QUALIFY that is new or different must have removed a row on some input; a dedupe nothing was duplicated for is untested
    q_texts = {s: {_strip(sel.args["qualify"].this).sql().lower() for sel in _selects(t) if sel.args.get("qualify") is not None}
               for s, (t, _) in trees.items()}
    for side, (tree, dialect) in trees.items():
        for sel in _selects(tree):
            q = sel.args.get("qualify")
            if q is None or _from_of(sel) is None or _strip(q.this).sql().lower() in q_texts[other[side]]:
                continue
            changed += 1
            label = f"{side} query, QUALIFY {q.this.sql(dialect=dialect)}"
            try:
                from sqlglot import exp
                from fixwitness.covgate import _clear_with
                full = sel.copy()
                _clear_with(full)   # _with_ctes puts it back outside; a second copy would apply a shadowing CTE twice
                bare = full.copy()
                bare.set("qualify", None)
                sqls = []
                for part in (bare, full):
                    probe = exp.select(exp.alias_(exp.Count(this=exp.Star()), "n")).from_(part.subquery("fw_q"))
                    sqls.append(_with_ctes(tree, sel, probe).sql(dialect=dialect))
            except Exception as exc:
                unmeasured(label, exc)
                continue
            removed = ran = 0
            for inp in inputs:
                rb, rw = (_run(x, dialect, schema, inp.tables) for x in sqls)
                if rb[0] != "ok" or rw[0] != "ok":
                    continue
                ran += 1
                removed += int((rb[1].rows[0][0] if rb[1].rows else 0) or 0) - int((rw[1].rows[0][0] if rw[1].rows else 0) or 0)
            if ran == 0:
                unmeasured(label, "probe failed on every input")
            elif removed == 0:
                gaps.append({"where": label, "reason": f"removed no rows on any of {ran} inputs (no input repeated the key it keeps one row for), so a difference there could not show", "rows": 0, "true": 0, "false": 0})
    (old_tree, old_dialect_), (new_tree, _) = trees["old"], trees["new"]
    flags = changed_set_ops(old_tree, new_tree)
    if flags:
        changed += len(flags)
        gaps += _set_op_gaps(old_tree, new_tree, old_dialect_, schema, inputs)
    old_selects, new_selects = _selects(old_tree), _selects(new_tree)
    if len(old_selects) != len(new_selects):
        # an added or dropped wrapper (a CTE that only selects) has no condition, CASE or HAVING of its own: leave it out
        old_selects, new_selects = ([s for s in side if _has_logic(s)] for side in (old_selects, new_selects))
    if len(old_selects) == len(new_selects):
        found = _merge_gaps(old_selects, new_selects)
        changed += len(found)
        gaps += found
        for a, b in zip(old_selects, new_selects):
            try:
                found = _pair_gaps(old_tree, new_tree, a, b, old_dialect_, schema, inputs)
            except Exception as exc:
                changed += 1
                unmeasured("changed structure", exc)
                continue
            changed += len(found)
            gaps += found
    else:
        found = _unpaired_gaps(old_selects, new_selects)
        changed += len(found)
        gaps += found
    return {"changed": changed, "gaps": gaps, "not_analysed": not_analysed, "inputs": len(inputs)}


def render_gaps(cov: dict) -> list[str]:
    if not cov or not cov.get("changed"):
        return ["coverage: no changed WHERE/JOIN/CASE condition to measure (the change is elsewhere, e.g. aggregates or join type)."]
    n = cov["changed"]
    if not cov["gaps"]:
        return [f"coverage: all {n} changed condition(s) were true and false on some generated input."]
    lines = [f"coverage gap: {len(cov['gaps'])} of {n} changed condition(s) were not fully exercised, so a difference there could not show:"]
    lines += [f"  - {g['where']}: {g['reason']}" for g in cov["gaps"]]
    return lines
