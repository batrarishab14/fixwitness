"""Opt-in coverage gate: never answer "equivalent" unless every changed part was exercised.

With require_coverage=True, fixwitness calls blockers() before returning "equivalent". A non-empty
list turns the verdict into the existing "unverified" verdict with plain-English reasons. This module
reuses coverage_gaps() results rather than recomputing them and never raises on internal errors.
"""
from __future__ import annotations

_KIND_ORDER = {
    "coverage_gap": 0,
    "unresolved_condition": 1,
    "changed_part": 2,
    "dialect": 3,
    "not_analysed": 4,
}


def _from_of(select):
    return select.args.get("from_") or select.args.get("from")


def _with_of(node):
    return node.args.get("with_") or node.args.get("with")


def _set_arg(node, base_name: str, value) -> None:
    alt = base_name + "_"
    node.set(alt if alt in getattr(node, "arg_types", {}) else base_name, value)


def _clear_with(node) -> None:
    if "with_" in node.args:
        node.set("with_", None)
    if "with" in node.args:
        node.set("with", None)


def _strip(expr):
    from sqlglot import exp
    from fixwitness.coverage import _ordered
    c = _ordered(expr)
    for col in c.find_all(exp.Column):
        col.set("table", None)
    return c


def _unwrap_parens(expr):
    from sqlglot import exp
    cur = expr
    while isinstance(cur, exp.Paren):
        cur = cur.this
    return cur


def _split_and(expr):
    from sqlglot import exp
    cur = _unwrap_parens(expr)
    if isinstance(cur, exp.And):
        return _split_and(cur.this) + _split_and(cur.expression)
    return [cur]


def _collapse_ws(text: str) -> str:
    return " ".join(text.lower().split())


def _norm_expr(expr) -> str:
    return _collapse_ws(_strip(_unwrap_parens(expr)).sql())


def _norm_text(text: str, dialect: str | None) -> str:
    import sqlglot
    raw = text.strip()
    for read in (dialect, None):
        try:
            node = sqlglot.parse_one(raw, read=read)
            if node is not None:
                return _norm_expr(node)
        except Exception:
            continue
    return _collapse_ws(raw)


def _selects(tree):
    from sqlglot import exp
    return [s for s in tree.find_all(exp.Select)]


def _leaf_set(tree) -> set[str]:
    from sqlglot import exp
    out: set[str] = set()
    for sel in _selects(tree):
        where = sel.args.get("where")
        if where is not None:
            for atom in _split_and(where.this):
                out.add(_norm_expr(atom))
        for j in sel.args.get("joins") or []:
            on = j.args.get("on")
            if on is not None:
                for atom in _split_and(on):
                    out.add(_norm_expr(atom))
        for n in sel.find_all(exp.If):
            if n.find_ancestor(exp.Select) is sel and isinstance(n.parent, exp.Case) and n.this is not None:
                for atom in _split_and(n.this):
                    out.add(_norm_expr(atom))
    return out


def _plain_source(query):
    """(table, WHERE or None) when `query` only picks columns (or *) from one table and filters it, else None."""
    from sqlglot import exp
    if not isinstance(query, exp.Select) or _from_of(query) is None:
        return None
    if any(query.args.get(k) for k in ("joins", "group", "having", "distinct", "limit", "offset", "order", "qualify",
                                       "laterals", "pivots", "windows", "sample")) or _with_of(query) is not None:
        return None
    table = _from_of(query).this
    if not isinstance(table, exp.Table) or not isinstance(table.this, exp.Identifier) or \
            any(table.args.get(k) for k in ("joins", "pivots", "sample", "laterals", "version", "hints")):
        return None
    if table.args.get("alias") is not None and table.args["alias"].columns:
        return None
    for e in query.expressions:
        if isinstance(e, exp.Star):
            if len(query.expressions) != 1 or any(e.args.values()):
                return None
            continue
        inner = e.unalias()
        if not isinstance(inner, exp.Column) or isinstance(inner.this, exp.Star) or e.alias_or_name.lower() != inner.name.lower():
            return None
    where = query.args.get("where")
    if where is not None:
        names = {table.alias_or_name.lower(), ""}
        if where.find(exp.Subquery, exp.Exists, exp.Select, exp.Window, exp.AggFunc) is not None or \
                any((c.table or "").lower() not in names for c in where.find_all(exp.Column)):
            return None
    return table, where


def _using_to_on(select) -> None:
    """`a JOIN b USING (k)` written as ON, for the first join and an inner one only: there `k` has one reading."""
    from sqlglot import exp
    joins, source = select.args.get("joins") or [], _from_of(select)
    if not joins or source is None or not joins[0].args.get("using") or joins[0].args.get("side") or joins[0].args.get("method"):
        return
    left, right = source.this.alias_or_name, joins[0].this.alias_or_name
    if not left or not right:
        return
    on = None
    for key in joins[0].args["using"]:
        eq = exp.EQ(this=exp.column(key.name, table=left), expression=exp.column(key.name, table=right))
        on = eq if on is None else exp.And(this=on, expression=eq)
    joins[0].set("using", None)
    joins[0].set("on", on)


def _inline_sources(tree):
    """A copy of `tree` where a derived table, or a CTE read once, that only filters one table is folded into the query
    that reads it (its WHERE moves up). Only where that keeps the result: an inner source, with no RIGHT or FULL join
    beside a filter. Used to pair the parts of two queries, never to run them in place of what the user wrote."""
    from sqlglot import exp
    out = tree.copy()
    for _ in range(16):
        reads: dict = {}
        for t in out.find_all(exp.Table):
            if not t.db:
                reads.setdefault(t.name.lower(), []).append(t)
        ctes = {c.alias_or_name.lower(): c for c in out.find_all(exp.CTE)}
        changed = False
        for select in list(out.find_all(exp.Select)):
            joins = select.args.get("joins") or []
            source = _from_of(select)
            if source is None:
                continue
            for join, src in [(None, source.this)] + [(j, j.this) for j in joins]:
                cte = None
                if isinstance(src, exp.Subquery):
                    found = _plain_source(src.this)
                elif isinstance(src, exp.Table) and not src.db and src.name.lower() in ctes:
                    cte = ctes[src.name.lower()]
                    columns = cte.args.get("alias") is not None and cte.args["alias"].columns
                    recursive = cte.parent.args.get("recursive")
                    found = None if columns or recursive or len(reads.get(src.name.lower(), [])) != 1 else _plain_source(cte.this)
                    if found and found[0].name.lower() in ctes and ctes[found[0].name.lower()] is not cte:
                        found = None   # its own source is a CTE: fold that one first
                else:
                    continue
                if not found:
                    continue
                table, where = found
                name = src.alias_or_name
                if not name or (join is not None and (join.args.get("side") or join.args.get("method")) and where is not None):
                    continue
                if where is not None and any((j.args.get("side") or "").upper() in ("RIGHT", "FULL") for j in joins):
                    continue
                if where is not None:
                    cond = where.this.copy()
                    for col in cond.find_all(exp.Column):
                        col.set("table", exp.to_identifier(name))
                    outer = select.args.get("where")
                    select.set("where", exp.Where(this=cond if outer is None else
                                                  exp.and_(outer.this.copy(), cond, copy=False)))
                alias = exp.TableAlias(this=exp.to_identifier(name)) if name.lower() != table.name.lower() else None
                src.replace(exp.Table(this=table.this.copy(), db=table.args.get("db"), catalog=table.args.get("catalog"),
                                      alias=alias))
                if cte is not None:
                    clause = cte.parent
                    cte.pop()
                    if not clause.expressions:
                        clause.pop()
                changed = True
                break
            if changed:
                break
        if not changed:
            break
    for select in out.find_all(exp.Select):
        _using_to_on(select)
    return out


def _with_for(tree, select):
    from sqlglot import exp
    chain = []
    cur = select
    while cur is not None:
        anc_cte = cur.find_ancestor(exp.CTE)
        if anc_cte is None:
            break
        w = anc_cte.parent
        if not isinstance(w, exp.With):
            break
        ctes = list(w.expressions or [])
        idx = ctes.index(anc_cte) if anc_cte in ctes else 0
        chain.append((w, ctes[:idx]))
        cur = w
    root_w = _with_of(tree)
    if not chain:
        return root_w.copy() if root_w is not None else None
    merged, template, recursive = [], None, False
    for w, preceding in reversed(chain):
        template = template or w
        recursive = recursive or bool(w.args.get("recursive"))
        merged.extend(cte.copy() for cte in preceding)
    if root_w is not None and all(w is not root_w for w, _ in chain):
        merged = [c.copy() for c in (root_w.expressions or [])] + merged
        template = root_w
        recursive = recursive or bool(root_w.args.get("recursive"))
    if not merged or template is None:
        return None
    out = template.copy()
    out.set("expressions", merged)
    out.set("recursive", recursive)
    return out


def _attach_with(tree, select, query):
    w = _with_for(tree, select)
    if w is not None:
        _set_arg(query, "with", w)
    return query


def _base_probe(tree, select, include_where: bool = True):
    from sqlglot import exp
    fc = _from_of(select)
    if fc is None:
        raise ValueError("no FROM")
    p = exp.Select()
    _attach_with(tree, select, p)
    _set_arg(p, "from", fc.copy())
    joins = select.args.get("joins") or []
    if joins:
        p.set("joins", [j.copy() for j in joins])
    if include_where and select.args.get("where") is not None:
        p.set("where", select.args["where"].copy())
    return p


def _table_aliases(select) -> dict[str, str]:
    from sqlglot import exp
    out: dict[str, str] = {}
    fc = _from_of(select)
    sources = ([fc.this] if fc is not None and fc.this is not None else []) + [j.this for j in (select.args.get("joins") or []) if j.this is not None]
    for src in sources:
        if isinstance(src, exp.Table) and src.name:
            out[src.name.lower()] = src.name
            if src.alias:
                out[src.alias.lower()] = src.name
    return out


def _schema_lookup(schema: dict | None) -> dict[str, tuple[str, dict[str, tuple[str, str]]]]:
    return {
        str(tbl).lower(): (str(tbl), {str(c).lower(): (str(c), str(t)) for c, t in cols.items()})
        for tbl, cols in (schema or {}).items() if isinstance(cols, dict)
    }


def _col_is_not_null(col, select, schema_low: dict, constraints: dict | None) -> bool:
    aliases = _table_aliases(select)
    col_low = col.name.lower()
    tbl_name = None
    if col.table:
        entry = schema_low.get(aliases.get(col.table.lower(), col.table).lower())
        tbl_name = entry[0] if entry is not None else None
    else:
        matches = {schema_low[t.lower()][0] for t in aliases.values() if t.lower() in schema_low and col_low in schema_low[t.lower()][1]}
        if len(matches) == 1:
            tbl_name = next(iter(matches))
    if tbl_name is None:
        return False
    entry = schema_low.get(tbl_name.lower())
    if entry is not None and col_low in entry[1]:
        ctype_low = entry[1][col_low][1].lower()
        if "not null" in ctype_low or "primary key" in ctype_low:
            return True
    if isinstance(constraints, dict):
        tc = next((v for k, v in constraints.items() if str(k).lower() == tbl_name.lower()), None)
        if isinstance(tc, dict):
            for key in ("not_null", "primary_key", "pk"):
                vals = tc.get(key)
                if not isinstance(vals, (list, tuple, set)):
                    continue
                for v in vals:
                    if isinstance(v, str) and v.lower() == col_low:
                        return True
                    if key in ("primary_key", "pk") and isinstance(v, (list, tuple)) and any(isinstance(x, str) and x.lower() == col_low for x in v):
                        return True
                    if isinstance(v, (list, tuple)) and len(v) == 1 and isinstance(v[0], str) and v[0].lower() == col_low:
                        return True
    return False


def _expr_columns(expr, owner_select) -> list:
    from sqlglot import exp
    cols, seen = [], set()
    for col in expr.find_all(exp.Column):
        if col.is_star or isinstance(col.this, exp.Star) or col.find_ancestor(exp.Select) is not owner_select:
            continue
        key = ((col.table or "").lower(), col.name.lower())
        if key not in seen:
            seen.add(key)
            cols.append(col)
    return cols


def _is_star(expr) -> bool:
    from sqlglot import exp
    return isinstance(expr, exp.Star) or (isinstance(expr, exp.Column) and (expr.is_star or isinstance(expr.this, exp.Star)))


def _resolve_key_expr(expr, select, aliases: dict[str, str], schema_low: dict):
    from sqlglot import exp
    if isinstance(expr, exp.Literal) and not expr.is_string and expr.name.isdigit():
        idx = int(expr.name) - 1
        exprs = list(select.expressions or [])
        if 0 <= idx < len(exprs) and not _is_star(exprs[idx]):
            return exprs[idx].unalias().copy()
        raise ValueError(f"positional key {expr.name} out of range")
    if isinstance(expr, exp.Column) and not expr.table:
        amap = {e.alias.lower(): e.this for e in (select.expressions or []) if isinstance(e, exp.Alias) and e.alias}
        low = expr.name.lower()
        in_tbl = any(t.lower() in schema_low and low in schema_low[t.lower()][1] for t in aliases.values())
        if low in amap and not in_tbl:
            return amap[low].copy()
    return expr.copy()


def _short_sql(expr, dialect: str | None, limit: int = 80) -> str:
    s = " ".join(expr.sql(dialect=dialect).split())
    return s if len(s) <= limit else s[: limit - 3] + "..."


def _run_probe_rows(probe_sql: str, dialect: str | None, schema, inputs) -> tuple[int, list[tuple], str | None]:
    from fixwitness.sqlequiv import _run
    ran, rows_out, last_err = 0, [], None
    for inp in inputs:
        r = _run(probe_sql, dialect, schema, inp.tables)
        if r[0] != "ok":
            last_err = str(r[1])
            continue
        ran += 1
        rows_out.append(tuple(r[1].rows[0]) if getattr(r[1], "rows", None) else ())
    return ran, rows_out, last_err


def _has_nonempty_result(sql: str, dialect: str | None, schema, inputs) -> tuple[bool, int, str | None]:
    from fixwitness.sqlequiv import _run
    clean_sql, ran, last_err = sql.strip().rstrip(";"), 0, None
    for inp in inputs:
        r = _run(clean_sql, dialect, schema, inp.tables)
        if r[0] != "ok":
            last_err = str(r[1])
            continue
        ran += 1
        if getattr(r[1], "rows", None):
            return True, ran, None
    return False, ran, last_err


def _join_kind(j) -> str:
    side = (j.args.get("side") or "").strip().lower()
    kind = (j.args.get("kind") or "").strip().lower()
    method = (j.args.get("method") or "").strip().lower()
    kind = "" if kind == "outer" else kind
    if side in ("left", "right", "full") and not kind:
        base = side
    elif kind == "cross":
        base = "cross"
    elif not side and (not kind or kind == "inner"):
        base = "inner"
    else:
        base = " ".join(x for x in (side, kind) if x)
    return f"{method} {base}".strip() if method else base


def _set_join_kind(j, target: str):
    jc = j.copy()
    jc.set("method", None)
    mapping = {"inner": (None, None), "left": ("LEFT", None), "right": ("RIGHT", None), "full": ("FULL", "OUTER")}
    if target not in mapping:
        raise ValueError(f"unsupported join kind {target}")
    jc.set("side", mapping[target][0])
    jc.set("kind", mapping[target][1])
    return jc


def _distinct_sig(select) -> tuple[bool, tuple[str, ...]]:
    d = select.args.get("distinct")
    if d is None:
        return (False, ())
    on = d.args.get("on")
    if on is None:
        return (True, ())
    exprs = on.expressions if hasattr(on, "expressions") else [on]
    return (True, tuple(_norm_expr(e) for e in exprs))


def _group_sig(select) -> tuple[tuple[str, ...], tuple[str, ...]]:
    g = select.args.get("group")
    if g is None:
        return ((), ())
    exprs = tuple(sorted(_norm_expr(e) for e in (g.expressions or [])))
    mods = tuple(k for k in ("cube", "rollup", "grouping_sets", "totals", "all") if g.args.get(k))
    return (exprs, mods)


def _norm_order(order_node) -> tuple[tuple[str, bool, object], ...]:
    if order_node is None:
        return ()
    return tuple((_norm_expr(o.this), bool(o.args.get("desc")), o.args.get("nulls_first")) for o in (order_node.expressions or []))


def _norm_limit(select) -> tuple[str | None, str | None]:
    lim, off = select.args.get("limit"), select.args.get("offset")
    return (
        _collapse_ws(lim.expression.sql()) if lim is not None and lim.expression is not None else None,
        _collapse_ws(off.expression.sql()) if off is not None and off.expression is not None else None,
    )


def _limit_threshold(osel, nsel) -> int:
    vals = []
    for sel in (osel, nsel):
        lim = sel.args.get("limit")
        if lim is not None and lim.expression is not None and not getattr(lim.expression, "is_string", False) and lim.expression.name.isdigit():
            v = int(lim.expression.name)
            off = sel.args.get("offset")
            if off is not None and off.expression is not None and not getattr(off.expression, "is_string", False) and off.expression.name.isdigit():
                v += int(off.expression.name)
            vals.append(v)
    return min(vals) if vals else 1


def _has_dup_output_names(exprs: list) -> bool:
    names = [e.alias.lower() if e.alias else (e.name.lower() if getattr(e, "name", "") else e.sql().lower()) for e in exprs]
    return len(names) != len(set(names))


def _tie_probe_sql(tree, select, key_exprs: list, dialect: str | None, schema_low: dict) -> str:
    from sqlglot import exp
    aliases = _table_aliases(select)
    if select.args.get("group") or select.args.get("having"):
        inner = select.copy()
        _clear_with(inner)
        for k in ("order", "limit", "offset"):
            inner.set(k, None)
        new_exprs, resolved_keys = list(inner.expressions or []), []
        for idx, ke in enumerate(key_exprs):
            alias = f"_cg_k{idx}"
            new_exprs.append(exp.alias_(_resolve_key_expr(ke, select, aliases, schema_low), alias))
            resolved_keys.append(exp.column(alias))
        inner.set("expressions", new_exprs)
        grp = exp.Select()
        grp.set("expressions", [exp.Literal.number(1)])
        _set_arg(grp, "from", exp.From(this=exp.Subquery(this=inner, alias=exp.TableAlias(this=exp.to_identifier("_cg_g")))))
        grp.set("group", exp.Group(expressions=resolved_keys))
        grp.set("having", exp.Having(this=exp.GT(this=exp.Count(this=exp.Star()), expression=exp.Literal.number(1))))
    else:
        resolved = [_resolve_key_expr(ke, select, aliases, schema_low) for ke in key_exprs]
        grp = _base_probe(tree, select, include_where=True)
        _clear_with(grp)
        grp.set("expressions", [exp.Literal.number(1)])
        grp.set("group", exp.Group(expressions=resolved))
        grp.set("having", exp.Having(this=exp.GT(this=exp.Count(this=exp.Star()), expression=exp.Literal.number(1))))
    outer = exp.Select()
    _attach_with(tree, select, outer)
    outer.set("expressions", [exp.Literal.number(1)])
    _set_arg(outer, "from", exp.From(this=exp.Subquery(this=grp, alias=exp.TableAlias(this=exp.to_identifier("_cg_t")))))
    outer.set("limit", exp.Limit(expression=exp.Literal.number(1)))
    return outer.sql(dialect=dialect)


def _check_ties(tree, select, key_exprs, dialect, schema, schema_low, inputs, where_label, reason, out) -> None:
    if not key_exprs:
        out.append({"kind": "not_analysed", "where": where_label, "reason": "no order or grouping key could be extracted"})
        return
    try:
        probe_sql = _tie_probe_sql(tree, select, key_exprs, dialect, schema_low)
    except Exception as exc:
        out.append({"kind": "not_analysed", "where": where_label, "reason": f"probe could not be built ({exc})"})
        return
    ran, rows, err = _run_probe_rows(probe_sql, dialect, schema, inputs)
    if ran == 0:
        out.append({"kind": "not_analysed", "where": where_label, "reason": f"probe failed ({err})"})
    elif not any(bool(r) for r in rows):
        out.append({"kind": "changed_part", "where": where_label, "reason": reason})


def _check_distinct_probe(tree, select, new_distinct_node, dialect, schema, inputs, where_label, out) -> None:
    from sqlglot import exp
    try:
        q_all = select.copy()
        _clear_with(q_all)
        for k in ("distinct", "order", "limit", "offset"):
            q_all.set(k, None)
        exprs = list(q_all.expressions or [])
        if not any(_is_star(e) for e in exprs) and _has_dup_output_names(exprs) and not any(q_all.args.get(k) for k in ("group", "having", "qualify")):
            q_all.set("expressions", [exp.alias_(e.unalias().copy(), f"_cg_c{i}") for i, e in enumerate(exprs)])
        q_dist = q_all.copy()
        q_dist.set("distinct", new_distinct_node.copy() if new_distinct_node is not None else exp.Distinct())
        c_all, c_dist, outer = exp.Select(), exp.Select(), exp.Select()
        c_all.set("expressions", [exp.Count(this=exp.Star())])
        _set_arg(c_all, "from", exp.From(this=exp.Subquery(this=q_all, alias=exp.TableAlias(this=exp.to_identifier("_cg_a")))))
        c_dist.set("expressions", [exp.Count(this=exp.Star())])
        _set_arg(c_dist, "from", exp.From(this=exp.Subquery(this=q_dist, alias=exp.TableAlias(this=exp.to_identifier("_cg_b")))))
        _attach_with(tree, select, outer)
        outer.set("expressions", [exp.alias_(exp.Subquery(this=c_all), "_n"), exp.alias_(exp.Subquery(this=c_dist), "_nd")])
        probe_sql = outer.sql(dialect=dialect)
    except Exception as exc:
        out.append({"kind": "not_analysed", "where": where_label, "reason": f"probe could not be built ({exc})"})
        return
    ran, rows, err = _run_probe_rows(probe_sql, dialect, schema, inputs)
    if ran == 0:
        out.append({"kind": "not_analysed", "where": where_label, "reason": f"probe failed ({err})"})
    elif not any(r and int(r[0] or 0) > int(r[1] or 0) for r in rows):
        out.append({"kind": "changed_part", "where": where_label, "reason": "no input repeats the key, so de-duplication was never exercised"})


def _check_projection_pair(old_tree, new_tree, osel, nsel, old_sql, new_sql, old_dialect, new_dialect, schema, schema_low, constraints, inputs, nonempty_cache, out) -> None:
    from sqlglot import exp
    oexprs, nexprs = list(osel.expressions or []), list(nsel.expressions or [])
    if any(_is_star(e) for e in oexprs) or any(_is_star(e) for e in nexprs):
        if [_norm_expr(e.unalias()) for e in oexprs] != [_norm_expr(e.unalias()) for e in nexprs]:
            out.append({"kind": "not_analysed", "where": "SELECT projection", "reason": "SELECT * changed and cannot be matched positionally"})
        return
    if len(oexprs) != len(nexprs):
        out.append({"kind": "changed_part", "where": "SELECT projection", "reason": "number of output columns changed"})
        return
    from fixwitness.coverage import _seeing_outer
    for pos, (oe, ne) in enumerate(zip(oexprs, nexprs)):
        oe_u, ne_u = oe.unalias(), ne.unalias()
        if _norm_expr(oe_u) == _norm_expr(ne_u):
            continue
        for side, tree, sel, expr, sql, dialect in (("old", old_tree, osel, oe_u, old_sql, old_dialect), ("new", new_tree, nsel, ne_u, new_sql, new_dialect)):
            if isinstance(sel.parent, exp.Exists) and isinstance(expr, (exp.Literal, exp.Column, exp.Star, exp.Null)):
                continue   # EXISTS asks only whether a row is there: a plain value it selects cannot change the answer
            sel = _seeing_outer(sel)
            short = _short_sql(expr, dialect)
            where_label = f"{side} query, projection #{pos + 1} ({short})"
            if side not in nonempty_cache:
                nonempty_cache[side] = _has_nonempty_result(sql, dialect, schema, inputs)
            has_rows, q_ran, q_err = nonempty_cache[side]
            if q_ran == 0:
                out.append({"kind": "not_analysed", "where": where_label, "reason": f"query probe failed ({q_err})"})
                continue
            if _from_of(sel) is None:
                continue
            cols = _expr_columns(expr, sel)
            try:
                p = _base_probe(tree, sel, include_where=True)
                p_exprs = [exp.alias_(exp.Count(this=exp.Star()), "_n")]
                for k, col in enumerate(cols):
                    is_null = exp.Is(this=col.copy(), expression=exp.Null())
                    p_exprs.append(exp.alias_(exp.Sum(this=exp.Case(ifs=[exp.If(this=is_null.copy(), true=exp.Literal.number(1))], default=exp.Literal.number(0))), f"_null_{k}"))
                    p_exprs.append(exp.alias_(exp.Sum(this=exp.Case(ifs=[exp.If(this=exp.Not(this=exp.Paren(this=is_null)), true=exp.Literal.number(1))], default=exp.Literal.number(0))), f"_nn_{k}"))
                p.set("expressions", p_exprs)
                probe_sql = p.sql(dialect=dialect)
            except Exception as exc:
                out.append({"kind": "not_analysed", "where": where_label, "reason": f"probe could not be built ({exc})"})
                continue
            ran, rows, err = _run_probe_rows(probe_sql, dialect, schema, inputs)
            if ran == 0:
                out.append({"kind": "not_analysed", "where": where_label, "reason": f"probe failed ({err})"})
                continue
            if sum(int(r[0] or 0) for r in rows if r) == 0 or not has_rows:
                out.append({"kind": "changed_part", "where": where_label, "reason": f"no input gives a non-empty row that reaches `{short}`"})
                continue
            for k, col in enumerate(cols):
                null_n = sum(int(r[1 + 2 * k] or 0) for r in rows if len(r) > 2 + 2 * k)
                nn_n = sum(int(r[2 + 2 * k] or 0) for r in rows if len(r) > 2 + 2 * k)
                col_txt = col.sql(dialect=dialect)
                if not _col_is_not_null(col, sel, schema_low, constraints) and null_n == 0:
                    out.append({"kind": "changed_part", "where": where_label, "reason": f"column {col_txt} is never NULL on a row that reaches `{short}`"})
                if nn_n == 0:
                    out.append({"kind": "changed_part", "where": where_label, "reason": f"column {col_txt} is never non-NULL on a row that reaches `{short}`"})


def _check_join_pair(old_tree, new_tree, osel, nsel, old_dialect, new_dialect, schema, inputs, out) -> None:
    from sqlglot import exp
    ojoins, njoins = list(osel.args.get("joins") or []), list(nsel.args.get("joins") or [])
    if len(ojoins) != len(njoins):
        out.append({"kind": "not_analysed", "where": "JOIN count", "reason": "the number of JOINs changed"})
        return
    supported = {"inner", "left", "right", "full"}
    for i, (oj, nj) in enumerate(zip(ojoins, njoins)):
        ok, nk = _join_kind(oj), _join_kind(nj)
        if ok == nk:
            continue
        where_label = f"JOIN #{i + 1} ({ok} vs {nk})"
        if ok not in supported or nk not in supported:
            out.append({"kind": "not_analysed", "where": where_label, "reason": f"join type change {ok} vs {nk} is not analysed"})
            continue
        pair = {ok, nk}
        hi, lo = (("left", "inner") if pair == {"inner", "left"} else ("right", "inner") if pair == {"inner", "right"} else ("full", "left") if pair == {"left", "full"} else ("full", "right") if pair == {"right", "full"} else ("full", "inner"))
        use_new = (nk == hi) or (ok != hi and nk != "inner")
        tree, sel, dialect, joins_src = (new_tree, nsel, new_dialect, njoins) if use_new else (old_tree, osel, old_dialect, ojoins)
        try:
            q_hi = _base_probe(tree, sel, include_where=(i == len(joins_src) - 1))
            _clear_with(q_hi)
            q_hi.set("expressions", [exp.Count(this=exp.Star())])
            hi_joins = [j.copy() for j in joins_src[: i + 1]]
            hi_joins[i] = _set_join_kind(joins_src[i], hi)
            q_hi.set("joins", hi_joins)
            q_lo = q_hi.copy()
            lo_joins = list(q_lo.args.get("joins") or [])
            lo_joins[i] = _set_join_kind(joins_src[i], lo)
            q_lo.set("joins", lo_joins)
            outer = exp.Select()
            _attach_with(tree, sel, outer)
            outer.set("expressions", [exp.alias_(exp.Subquery(this=q_hi), "_hi"), exp.alias_(exp.Subquery(this=q_lo), "_lo")])
            probe_sql = outer.sql(dialect=dialect)
        except Exception as exc:
            out.append({"kind": "not_analysed", "where": where_label, "reason": f"probe could not be built ({exc})"})
            continue
        ran, rows, err = _run_probe_rows(probe_sql, dialect, schema, inputs)
        if ran == 0:
            out.append({"kind": "not_analysed", "where": where_label, "reason": f"probe failed ({err})"})
        elif not any(r and int(r[0] or 0) > int(r[1] or 0) for r in rows):
            out.append({"kind": "changed_part", "where": where_label, "reason": "every row found a match, so the join type made no difference on these inputs"})


def _check_changed_parts(old_tree, new_tree, old_sql, new_sql, old_dialect, new_dialect, schema, schema_low, constraints, inputs, out) -> None:
    from sqlglot import exp
    osels, nsels = _selects(old_tree), _selects(new_tree)
    if len(osels) != len(nsels):
        out.append({"kind": "not_analysed", "where": "query shape", "reason": "the number of SELECT blocks changed"})
        return
    nonempty_cache: dict = {}
    for s_idx, (osel, nsel) in enumerate(zip(osels, nsels)):
        _check_projection_pair(old_tree, new_tree, osel, nsel, old_sql, new_sql, old_dialect, new_dialect, schema, schema_low, constraints, inputs, nonempty_cache, out)
        od, nd = _distinct_sig(osel), _distinct_sig(nsel)
        if od != nd and _from_of(nsel if nd[0] else osel) is not None:
            tree_d, sel_d, d_d = (new_tree, nsel, new_dialect) if nd[0] else (old_tree, osel, old_dialect)
            _check_distinct_probe(tree_d, sel_d, sel_d.args.get("distinct"), d_d, schema, inputs, f"SELECT #{s_idx + 1} DISTINCT", out)
        og_keys, og_mods = _group_sig(osel)
        ng_keys, ng_mods = _group_sig(nsel)
        if (og_keys, og_mods) != (ng_keys, ng_mods):
            where_label = f"SELECT #{s_idx + 1} GROUP BY"
            if og_mods or ng_mods:
                out.append({"kind": "not_analysed", "where": where_label, "reason": "GROUP BY modifier changed (ALL/ROLLUP/CUBE/GROUPING SETS)"})
            else:
                ng, og = nsel.args.get("group"), osel.args.get("group")
                g_tree, g_sel, g_dialect, g_exprs = (new_tree, nsel, new_dialect, list(ng.expressions)) if ng is not None and ng.expressions else (old_tree, osel, old_dialect, list(og.expressions)) if og is not None and og.expressions else (None, None, None, [])
                if g_sel is not None and _from_of(g_sel) is not None:
                    sel_no_grp = g_sel.copy()
                    sel_no_grp.set("group", None)
                    sel_no_grp.set("having", None)
                    _check_ties(g_tree, sel_no_grp, g_exprs, g_dialect, schema, schema_low, inputs, where_label, "no input repeats the key, so de-duplication was never exercised", out)
        _check_join_pair(old_tree, new_tree, osel, nsel, old_dialect, new_dialect, schema, inputs, out)
        oo, no, ol, nl = _norm_order(osel.args.get("order")), _norm_order(nsel.args.get("order")), _norm_limit(osel), _norm_limit(nsel)
        if oo != no or ol != nl:
            o_tree, o_sel, o_dialect, o_exprs = (old_tree, osel, old_dialect, [x.this for x in osel.args["order"].expressions]) if oo else (new_tree, nsel, new_dialect, [x.this for x in nsel.args["order"].expressions]) if no else (None, None, None, [])
            part_label = f"SELECT #{s_idx + 1} " + ("ORDER BY" if oo != no else "LIMIT")
            if o_exprs and _from_of(o_sel) is not None:
                _check_ties(o_tree, o_sel, o_exprs, o_dialect, schema, schema_low, inputs, part_label, "no ties on the order key", out)
            elif ol != nl and _from_of(osel) is not None:
                thresh = _limit_threshold(osel, nsel)
                try:
                    if any(osel.args.get(k) for k in ("group", "having", "distinct")):
                        inner = osel.copy()
                        _clear_with(inner)
                        for k in ("order", "limit", "offset"):
                            inner.set(k, None)
                        p = exp.Select()
                        _attach_with(old_tree, osel, p)
                        p.set("expressions", [exp.alias_(exp.Count(this=exp.Star()), "_n")])
                        _set_arg(p, "from", exp.From(this=exp.Subquery(this=inner, alias=exp.TableAlias(this=exp.to_identifier("_cg_l")))))
                    else:
                        p = _base_probe(old_tree, osel, include_where=True)
                        p.set("expressions", [exp.alias_(exp.Count(this=exp.Star()), "_n")])
                    ran, rows, err = _run_probe_rows(p.sql(dialect=old_dialect), old_dialect, schema, inputs)
                    if ran == 0:
                        out.append({"kind": "not_analysed", "where": part_label, "reason": f"probe failed ({err})"})
                    elif not any(r and int(r[0] or 0) > thresh for r in rows):
                        out.append({"kind": "changed_part", "where": part_label, "reason": "no ties on the order key"})
                except Exception as exc:
                    out.append({"kind": "not_analysed", "where": part_label, "reason": f"probe could not be built ({exc})"})
        owins = [w for w in osel.find_all(exp.Window) if w.find_ancestor(exp.Select) is osel]
        nwins = [w for w in nsel.find_all(exp.Window) if w.find_ancestor(exp.Select) is nsel]
        if len(owins) != len(nwins):
            out.append({"kind": "not_analysed", "where": f"SELECT #{s_idx + 1} window", "reason": "the number of window expressions changed"})
        else:
            for wi, (ow, nw) in enumerate(zip(owins, nwins)):
                op = tuple(_norm_expr(e) for e in (ow.args.get("partition_by") or []))
                np_ = tuple(_norm_expr(e) for e in (nw.args.get("partition_by") or []))
                owo, nwo = _norm_order(ow.args.get("order")), _norm_order(nw.args.get("order"))
                if op == np_ and owo == nwo:
                    continue
                where_label = f"SELECT #{s_idx + 1} window #{wi + 1}"
                w_tree, w_sel, w_dialect, w_keys = (old_tree, osel, old_dialect, list(ow.args.get("partition_by") or []) + [x.this for x in ow.args["order"].expressions]) if owo else (new_tree, nsel, new_dialect, list(nw.args.get("partition_by") or []) + [x.this for x in nw.args["order"].expressions]) if nwo else (new_tree, nsel, new_dialect, list(nw.args.get("partition_by") or [])) if np_ else (old_tree, osel, old_dialect, list(ow.args.get("partition_by") or []))
                if _from_of(w_sel) is not None:
                    _check_ties(w_tree, w_sel, w_keys, w_dialect, schema, schema_low, inputs, where_label, "no ties on the order key", out)


def _check_dialect(old_tree, new_tree, old_dialect, new_dialect, native, out) -> None:
    if native:
        return
    from fixwitness import transfer
    dialects = []
    for d in (old_dialect, new_dialect):
        low = (d or "").lower()
        if low in transfer.WAREHOUSES and low not in dialects:
            dialects.append(low)
    seen = set()
    for d in dialects:
        for key, cls, pred, text, _probes in transfer._rules(d):
            o_nodes = sorted(_norm_expr(n) for n in old_tree.find_all(cls) if pred(n))
            n_nodes = sorted(_norm_expr(n) for n in new_tree.find_all(cls) if pred(n))
            if o_nodes != n_nodes and (key, text) not in seen:
                seen.add((key, text))
                out.append({"kind": "dialect", "where": key, "reason": text})


def _single_column(where: str, dialect) -> bool:
    """True when the condition reads exactly one column (a relation between two columns stays a blocker)."""
    import sqlglot
    from sqlglot import exp
    try:
        node = sqlglot.parse_one(where, read=dialect or None)
    except Exception:
        return False
    if node is None or any(True for _ in node.find_all(exp.Subquery, exp.Exists)):
        return False
    return len({c.name.lower() for c in node.find_all(exp.Column)}) == 1


def _is_null_test(where: str, dialect) -> bool:
    """True when the condition is `column IS NULL` (or IS NOT NULL) and nothing else."""
    import sqlglot
    from sqlglot import exp
    try:
        node = sqlglot.parse_one(where, read=dialect or None)
    except Exception:
        return False
    while isinstance(node, (exp.Not, exp.Paren)):
        node = node.this
    return isinstance(node, exp.Is) and isinstance(node.expression, exp.Null) and isinstance(node.this, exp.Column)


def _subquery_exercised(where: str, trees: dict, dialect, schema, constraints, inputs: list) -> bool:
    """An EXISTS or IN (SELECT ...) condition the probe report saw both true and false also has to have met the rows
    that tell its rewrites apart: every column it reads was NULL on some input (unless declared NOT NULL) and, for IN,
    a NULL on the left met a non-empty list and a NULL in the list met a row of the outer query."""
    from sqlglot import exp
    key, found = _norm_text(where, dialect), []
    for tree in trees.values():
        for node in tree.find_all(exp.Exists, exp.In):
            if isinstance(node, exp.In) and node.args.get("query") is None:
                continue
            if _norm_expr(node) == key:
                found.append((tree, node))
    if not found:
        return False
    schema_low = _schema_lookup(schema)
    for tree, node in found:
        outer = node.find_ancestor(exp.Select)
        if outer is None or _from_of(outer) is None:
            return False
        inner = list(node.find_all(exp.Select))
        scopes = inner + [outer]
        skip = {id(c) for s in inner if isinstance(s.parent, exp.Exists) for e in s.expressions for c in e.find_all(exp.Column)}
        for col in node.find_all(exp.Column):
            if id(col) in skip:
                continue
            owner = col.find_ancestor(exp.Select)
            chain = [s for s in [owner] + scopes if s is not None]
            table = None
            for sel in chain:
                aliases = _table_aliases(sel)
                if col.table:
                    table = aliases.get(col.table.lower())
                else:
                    holders = {t for t in aliases.values() if col.name.lower() in schema_low.get(t.lower(), ("", {}))[1]}
                    table = next(iter(holders)) if len(holders) == 1 else None
                if table:
                    break
            if table is None or table.lower() not in schema_low or col.name.lower() not in schema_low[table.lower()][1]:
                return False
            real_table, columns = schema_low[table.lower()]
            if _col_is_not_null(col, sel, schema_low, constraints):
                continue
            real = columns[col.name.lower()][0]
            if not any(row.get(real) is None for i in inputs for row in i.tables.get(real_table, [])):
                return False
        if isinstance(node, exp.In) and not _in_saw_nulls(tree, outer, node, dialect, schema, constraints, schema_low, inputs):
            return False
    return True


def _in_saw_nulls(tree, outer, node, dialect, schema, constraints, schema_low, inputs) -> bool:
    from sqlglot import exp
    left, query = node.this, node.args["query"]
    query = query.this if isinstance(query, exp.Subquery) else query
    if not isinstance(left, exp.Column) or not isinstance(query, exp.Select) or len(query.expressions) != 1:
        return False
    try:
        listed = exp.Subquery(this=query.copy(), alias=exp.TableAlias(this=exp.to_identifier("_cg_s"),
                                                                      columns=[exp.to_identifier("_cg_v")]))
        null_in_list = exp.Exists(this=exp.select("1").from_(listed).where("_cg_s._cg_v IS NULL", copy=False))
        null_left = exp.and_(exp.Is(this=left.copy(), expression=exp.Null()), exp.Exists(this=query.copy()))
        tests = [] if _col_is_not_null(left, outer, schema_low, constraints) else [null_left]
        inner_col = query.expressions[0].unalias()
        if not (isinstance(inner_col, exp.Column) and _col_is_not_null(inner_col, query, schema_low, constraints)):
            tests.append(null_in_list)
        for test in tests:
            probe = _base_probe(tree, outer, include_where=False)
            probe.set("expressions", [exp.alias_(exp.Count(this=exp.Star()), "_n")])
            probe.set("where", exp.Where(this=test))
            ran, rows, _ = _run_probe_rows(probe.sql(dialect=dialect), dialect, schema, inputs)
            if not ran or not any(r and r[0] for r in rows):
                return False
    except Exception:
        return False
    return True


def _covered(where: str, dialect, coverage) -> bool:
    """True when the coverage report measured changed conditions and none of its gaps is this condition."""
    if not isinstance(coverage, dict) or not coverage.get("changed"):
        return False
    key = _norm_text(where, dialect)
    for gap in coverage.get("gaps") or []:
        label = str(gap.get("where", ""))
        text = label.split(" ", 3)[-1] if label.count(" ") >= 3 else label   # "old query, WHERE <expr>"
        if key and (key in _collapse_ws(label) or _norm_text(text, dialect) == key):
            return False
    return True


def blockers(old_sql, new_sql, schema, old_dialect, new_dialect, inputs, coverage: dict | None, native: bool = False, constraints: dict | None = None) -> list[dict]:
    try:
        out: list[dict] = []
        if isinstance(coverage, dict):
            for gap in coverage.get("gaps") or []:
                out.append({"kind": "coverage_gap", "where": str(gap.get("where", "coverage")), "reason": str(gap.get("reason", "condition not exercised"))})
            for entry in coverage.get("not_analysed") or []:
                text = str(entry)
                where = text.split(":", 1)[0].strip() if ":" in text else "coverage"
                out.append({"kind": "not_analysed", "where": where, "reason": text})
        import sqlglot
        trees, parse_failed = {}, False
        for side, sql, d in (("old", old_sql, old_dialect), ("new", new_sql, new_dialect)):
            try:
                tree = sqlglot.parse_one(sql.strip().rstrip(";"), read=d or None)
                if tree is None:
                    raise ValueError("empty query")
                trees[side] = tree
            except Exception as exc:
                parse_failed = True
                out.append({"kind": "not_analysed", "where": f"{side} query", "reason": f"query could not be parsed: {exc}"})
        if not parse_failed:
            old_tree, new_tree = trees["old"], trees["new"]
            if len(_selects(old_tree)) != len(_selects(new_tree)):
                flat_old, flat_new = _inline_sources(old_tree), _inline_sources(new_tree)
                if len(_selects(flat_old)) == len(_selects(flat_new)):
                    old_tree, new_tree = flat_old, flat_new
            from fixwitness import pdiff
            pd_dialect = old_dialect or new_dialect
            _, unresolved = pdiff.extract_atoms(old_sql, new_sql, schema, pd_dialect)
            changed_leaves = _leaf_set(old_tree) ^ _leaf_set(new_tree)
            seen_u = set()
            for item in unresolved or []:
                where, reason = str(item.get("where", "")), str(item.get("reason", ""))
                if reason.startswith("no discriminating value"):
                    continue
                if _norm_text(where, pd_dialect) not in changed_leaves:
                    continue
                # "unresolved column" only means pdiff could not map the column to a base table (a CTE or an inlined
                # model in between). The probe-based coverage report above still measured the condition on reached
                # rows; when it found no gap for this condition, the condition was exercised and does not block.
                if (reason == "unresolved column" or _is_null_test(where, pd_dialect)) and _single_column(where, pd_dialect) \
                        and _covered(where, pd_dialect, coverage):
                    continue   # IS NULL has two answers, and the report saw both
                if _covered(where, pd_dialect, coverage) and \
                        _subquery_exercised(where, trees, pd_dialect, schema, constraints, list(inputs or [])):
                    continue
                pair = (where, reason)
                if pair in seen_u:
                    continue
                seen_u.add(pair)
                out.append({"kind": "unresolved_condition", "where": where, "reason": reason})
            schema_low = _schema_lookup(schema)
            _check_changed_parts(old_tree, new_tree, old_sql, new_sql, old_dialect, new_dialect, schema, schema_low, constraints, list(inputs or []), out)
            _check_dialect(old_tree, new_tree, old_dialect, new_dialect, bool(native), out)
        out.sort(key=lambda x: (_KIND_ORDER.get(x["kind"], 99), x["where"], x["reason"]))
        return out
    except Exception as exc:
        return [{"kind": "not_analysed", "where": "coverage gate", "reason": f"gate failed: {type(exc).__name__}: {exc}"}]
