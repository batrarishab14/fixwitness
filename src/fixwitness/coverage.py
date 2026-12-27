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

from dataclasses import dataclass


@dataclass
class _Atom:
    kind: str          # where | on | case
    expr: object
    join_index: int | None
    text: str


def _from_of(select):
    return select.args.get("from_") or select.args.get("from")


def _strip(expr):
    from sqlglot import exp
    c = expr.copy()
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


def coverage_gaps(old_sql: str, new_sql: str, schema, old_dialect, new_dialect, inputs) -> dict:
    """`inputs`: list of objects with .tables ({table: rows}) as made by sqlequiv.generate_inputs."""
    import sqlglot
    from fixwitness.sqlequiv import _run
    trees = {}
    for side, sql, d in (("old", old_sql, old_dialect), ("new", new_sql, new_dialect)):
        try:
            trees[side] = (sqlglot.parse_one(sql.strip().rstrip(";"), read=d), d)
        except Exception as exc:
            return {"changed": 0, "gaps": [], "not_analysed": [f"{side} query not read for coverage: {exc}"], "inputs": len(inputs)}
    texts = {s: {a.text for sel in _selects(t) for a in _atoms(sel)} for s, (t, _) in trees.items()}
    other = {"old": "new", "new": "old"}
    gaps, not_analysed, changed = [], [], 0
    for side, (tree, dialect) in trees.items():
        for sel in _selects(tree):
            if _from_of(sel) is None:
                continue
            for idx, a in enumerate(_atoms(sel)):
                if a.text in texts[other[side]]:
                    continue
                changed += 1
                label = f"{side} query, {a.kind.upper()} {a.expr.sql(dialect=dialect)}"
                try:
                    probe_sql = _with_ctes(tree, sel, _probe(sel, idx)).sql(dialect=dialect)
                except Exception as exc:
                    not_analysed.append(f"{label}: {exc}")
                    continue
                rows = true_n = false_n = ran = 0
                err = None
                for inp in inputs:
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
                    not_analysed.append(f"{label}: probe failed ({err})")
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
                not_analysed.append(f"{label}: {exc}")
                continue
            removed = ran = 0
            for inp in inputs:
                rb, rw = (_run(x, dialect, schema, inp.tables) for x in sqls)
                if rb[0] != "ok" or rw[0] != "ok":
                    continue
                ran += 1
                removed += int((rb[1].rows[0][0] if rb[1].rows else 0) or 0) - int((rw[1].rows[0][0] if rw[1].rows else 0) or 0)
            if ran == 0:
                not_analysed.append(f"{label}: probe failed on every input")
            elif removed == 0:
                gaps.append({"where": label, "reason": f"removed no rows on any of {ran} inputs (no input repeated the key it keeps one row for), so a difference there could not show", "rows": 0, "true": 0, "false": 0})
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
