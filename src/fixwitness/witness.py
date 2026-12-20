"""Witness rows: inputs built so that the filters of a query are TRUE together, with the harvested literal in each position.

A change of one literal in a WHERE / HAVING / JOIN condition (`child_type = 'model'` -> `'seed'`, `having max(d) = 0` -> `= 1`) only
changes the output on rows that satisfy every OTHER condition of the same query at once, and that share the join / group key with
the rows the aggregate or the join needs. Random and single-column inputs almost never draw that combination, so the mutation
passes as "no difference".

For each side (old and new) and each table this module builds a small group of rows that
  * satisfy every equality / comparison / IN conjunct of the WHERE, HAVING and JOIN ON conditions that reads the table
    (a HAVING on max/min/avg/sum of a column puts the target value in that column),
  * share the join / group key (and, for `a.x = b.y` inside one table, form a chain row1.y = row2.x),
  * differ in the columns the query tests against several literals (one row per literal: parent type 'model' and 'source'),
and then, as separate inputs, add one row that violates a conjunct.
Everything is deterministic: no random draws, fixed values from the literals and the type pools. The inputs are appended after all
other inputs (see sqlequiv.generate_inputs), so no earlier input changes.
"""
from __future__ import annotations

import itertools

MAX_WITNESS = 24
MAX_ROWS = 6


def _lit_value(node):
    """Python value of a literal-like node (`0`, `'seed'`, `cast(0 as boolean)`, `-1`, TRUE), else _NO."""
    from sqlglot import exp
    neg = False
    while isinstance(node, (exp.Paren, exp.Cast, exp.Neg)):
        if isinstance(node, exp.Neg):
            neg = not neg
        node = node.this
    if isinstance(node, exp.Boolean):
        return bool(node.this)
    if isinstance(node, exp.Literal):
        if node.is_string:
            return node.name
        try:
            v = float(node.name)
        except ValueError:
            return _NO
        v = int(v) if v.is_integer() and "." not in node.name else v
        return -v if neg else v
    return _NO


class _No:
    pass


_NO = _No()


def _coerce(kind: str, v):
    try:
        if kind == "boolean":
            if isinstance(v, str):
                return v.lower() in ("true", "t", "1")
            return bool(v)
        if kind == "integer":
            if isinstance(v, str):
                return None
            return int(v) if float(v).is_integer() else None
        if kind == "number":
            return None if isinstance(v, str) else float(v)
        if kind in ("text", "date", "timestamp"):
            return str(v) if isinstance(v, str) else None
    except (TypeError, ValueError):
        return None
    return None


def _flatten_and(node):
    from sqlglot import exp
    while isinstance(node, exp.Paren):
        node = node.this
    if isinstance(node, exp.And):
        return _flatten_and(node.left) + _flatten_and(node.right)
    return [node]


class _Side:
    """What one query demands of each (table, column)."""

    def __init__(self):
        self.required: dict[tuple[str, str], list] = {}   # conjunctive filter values, in order
        self.literals: dict[tuple[str, str], list] = {}   # every literal the column is compared with, anywhere
        self.keys: dict[str, set] = {}                    # table -> group / partition / join-equated columns
        self.count_need = 0                               # rows a HAVING count(...) threshold needs in one group
        self.chains: dict[str, list] = {}                 # table -> [(col_a, col_b)] for `x.a = y.b` inside one table

    @staticmethod
    def _add(d, k, v):
        lst = d.setdefault(k, [])
        if v not in lst:
            lst.append(v)


def _satisfying(op: str, v, kind: str):
    """A value of the column that makes `col <op> v` true."""
    if op in ("EQ", "IN", "GTE", "LTE"):
        return v
    if kind == "boolean":
        return (not v) if op == "NEQ" else v
    if isinstance(v, str):
        return v + "~" if op == "NEQ" else None
    if op == "GT":
        return v + 1
    if op == "LT":
        return v - 1
    if op == "NEQ":
        return v + 1
    return None


_AGG_OK = ("Max", "Min", "Avg", "Sum")


def _read_side(sql: str, schema, dialect) -> _Side | None:
    try:
        import sqlglot
        from sqlglot import exp
        from sqlglot.optimizer.scope import traverse_scope
        tree = sqlglot.parse_one(sql.strip().rstrip(";"), read=dialect)
        scopes = traverse_scope(tree)
    except Exception:
        return None
    low = {t.lower(): t for t in schema}
    by_name: dict[str, list[tuple[str, str]]] = {}
    for t, cols in schema.items():
        for c in cols:
            by_name.setdefault(c.lower(), []).append((t, c))
    side = _Side()

    def provide(name, src, depth=0):
        """Base (table, column) pairs that a source (table or CTE / subquery scope) hands out under `name` as a plain column."""
        if depth > 8:
            return []
        if isinstance(src, exp.Table):
            t = low.get(src.name.lower())
            c = next((c for c in schema.get(t, {}) if c.lower() == name.lower()), None) if t else None
            return [(t, c)] if t and c else []
        inner = getattr(src, "expression", None)
        if not isinstance(inner, exp.Select):
            return []
        out = []
        for proj in inner.expressions:
            if isinstance(proj, exp.Star) or (isinstance(proj, exp.Column) and isinstance(proj.this, exp.Star)):
                qual = proj.table if isinstance(proj, exp.Column) else ""
                for k, s2 in src.sources.items():
                    if not qual or k.lower() == qual.lower():
                        out += provide(name, s2, depth + 1)
                continue
            if proj.alias_or_name.lower() != name.lower():
                continue
            target = proj.this if isinstance(proj, exp.Alias) else proj
            if isinstance(target, exp.Column):
                out += resolve_in(target, src, depth + 1)
        return out

    def resolve_in(col, scope, depth=0):
        if col.table:
            src = scope.sources.get(col.table) or next((v for k, v in scope.sources.items() if k.lower() == col.table.lower()), None)
            return provide(col.name, src, depth) if src is not None else []
        hits = []
        for src in scope.sources.values():
            hits += provide(col.name, src, depth)
        return hits

    def resolve(col, scope):
        try:
            r = resolve_in(col, scope)
        except Exception:
            r = []
        return list(dict.fromkeys(r)) or list(by_name.get(col.name.lower(), []))

    def column_of(node):
        while isinstance(node, (exp.Paren, exp.Cast)):
            node = node.this
        return node if isinstance(node, exp.Column) else None

    def visit_compare(node, scope, required: bool):
        op = type(node).__name__.upper()
        if isinstance(node, exp.In):
            col = column_of(node.this)
            vals = [_lit_value(e) for e in node.expressions]
            vals = [v for v in vals if v is not _NO]
            if col is None or not vals:
                return
            for tc in resolve(col, scope):
                kind = schema[tc[0]][tc[1]]
                for i, v in enumerate(vals):
                    cv = _coerce(kind, v)
                    if cv is not None:
                        _Side._add(side.literals, tc, cv)
                        if required and i == 0 and len(vals) >= 1:
                            _Side._add(side.required, tc, cv)
            return
        l, r = node.left, node.right
        for a, b, o in ((l, r, op), (r, l, {"GT": "LT", "GTE": "LTE", "LT": "GT", "LTE": "GTE"}.get(op, op))):
            v = _lit_value(b)
            if v is _NO:
                continue
            target = a
            agg = None
            while isinstance(target, (exp.Paren, exp.Cast)):
                target = target.this
            if isinstance(target, exp.Count) and required and isinstance(cvn := _lit_value(b), (int, float)):
                need = {"EQ": cvn, "GTE": cvn, "GT": cvn + 1}.get(o)
                if need is not None:
                    side.count_need = max(side.count_need, min(int(need), 12))
                return
            if type(target).__name__ in _AGG_OK:
                agg = target
                target = target.this
            col = column_of(target)
            if col is None:
                continue
            for tc in resolve(col, scope):
                kind = schema[tc[0]][tc[1]]
                cv = _coerce(kind, v)
                if cv is None:
                    continue
                if o in ("EQ", "NEQ"):
                    _Side._add(side.literals, tc, cv)
                if required:
                    sat = _satisfying(o, cv, kind)
                    if sat is not None:
                        _Side._add(side.required, tc, sat)
                elif agg is not None:
                    pass
            return

    def visit_equal_cols(node, scope):
        l, r = column_of(node.left), column_of(node.right)
        if l is None or r is None:
            return
        for a in resolve(l, scope):
            for b in resolve(r, scope):
                if a[0] != b[0]:
                    side.keys.setdefault(a[0], set()).add(a[1])
                    side.keys.setdefault(b[0], set()).add(b[1])
                elif a[1] == b[1]:
                    side.keys.setdefault(a[0], set()).add(a[1])
                else:
                    pair = (a[1], b[1])
                    if pair not in side.chains.setdefault(a[0], []):
                        side.chains[a[0]].append(pair)

    comparators = (exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE, exp.In)
    for scope in scopes:
        sel = scope.expression
        if not isinstance(sel, exp.Select):
            continue
        conj = []
        where = sel.args.get("where")
        if where is not None:
            conj += _flatten_and(where.this)
        having = sel.args.get("having")
        if having is not None:
            conj += _flatten_and(having.this)
        for j in sel.args.get("joins") or []:
            if j.args.get("on") is not None:
                conj += _flatten_and(j.args["on"])
        for c in conj:
            if isinstance(c, comparators):
                visit_compare(c, scope, True)
        # every other comparison with a literal (CASE WHEN, FILTER, OR branches): literals only, not required
        for node in sel.find_all(*comparators):
            if any(node is c for c in conj):
                continue
            visit_compare(node, scope, False)
        for node in sel.find_all(exp.EQ):
            visit_equal_cols(node, scope)
        grp = sel.args.get("group")
        if grp is not None:
            for e in grp.expressions:
                col = column_of(e)
                if col is not None:
                    for tc in resolve(col, scope):
                        side.keys.setdefault(tc[0], set()).add(tc[1])
        for w in sel.find_all(exp.Window):
            for pe in w.args.get("partition_by") or []:
                col = column_of(pe)
                if col is not None:
                    for tc in resolve(col, scope):
                        side.keys.setdefault(tc[0], set()).add(tc[1])
    return side


def _vary(kind, i, dflt, col="w"):
    if kind == "integer":
        return i + 1
    if kind == "number":
        return float(i + 1)
    if kind == "text":
        return f"{col}{i}"  # column name inside: `dir not like %src%` needs different text in two columns
    return dflt


def _distinct_nonnull(vals, n):
    out = []
    for v in vals:
        if v is not None and v != "" and v not in out and v is not False and v != 0:
            out.append(v)
    return out[:n]


def witness_inputs(schema, pools, classes, old_sql: str, new_sql: str, dialect: str | None = None) -> list[tuple[str, dict]]:
    """[(label, tables)] witness inputs for the filters of both queries. Empty when nothing can be read."""
    sides = {s: _read_side(q, schema, dialect) for s, q in (("old", old_sql), ("new", new_sql))}
    sides = {s: v for s, v in sides.items() if v is not None}
    if not sides:
        return []
    in_class: dict[tuple[str, str], int] = {}
    for gi, g in enumerate(classes or []):
        for x in g:
            in_class[x] = gi

    def key_values(k):
        vals = _distinct_nonnull(pools[k], 3)
        if k == "boolean":
            vals = [True, False]
        return vals or [None]

    def plain(k):
        vals = [v for v in pools[k] if v is not None and v not in ("", 0, 0.0, False)] or [v for v in pools[k] if v is not None]
        return vals[0] if vals else None

    def alt(k, avoid):
        for v in pools[k]:
            if v is not None and v not in avoid and v != "":
                return v
        return None

    def table_rows(t, side, only_keys=None, violate=None, chain=False, vary_all=False):
        cols = schema[t]
        req = {c: side.required[(t, c)][0] for c in cols if (t, c) in side.required and len(side.required[(t, c)]) == 1}
        # columns tested against several literals, or a literal outside the required conjuncts: one row per literal
        spread = {}
        for c, k in cols.items():
            lits = side.literals.get((t, c), []) + [v for v in side.required.get((t, c), []) if v not in side.literals.get((t, c), [])]
            if c in req and len(side.required[(t, c)]) == 1 and len(lits) <= 1:
                continue
            if c in req:
                continue
            if len(lits) >= 2:
                spread[c] = lits[:3]
            elif len(lits) == 1:
                other = alt(k, lits)
                spread[c] = [lits[0]] + ([other] if other is not None and other != lits[0] else [])
            elif (t, c) in side.required:
                spread[c] = side.required[(t, c)][:3]
        # a column that only shares its NAME with another table's column is a key; one the query tests against literals is data
        keycols = set(side.keys.get(t, ())) | {c for c in cols if (t, c) in in_class and (t, c) not in side.literals
                                                and (t, c) not in side.required}
        for c in list(spread):
            if c in keycols:
                del spread[c]
        spread_cols = list(spread)[:2]
        combos = list(itertools.product(*[spread[c] for c in spread_cols]))[:MAX_ROWS] if spread_cols else [()]
        chain_pairs = side.chains.get(t, [])
        n = len(combos)
        if chain and chain_pairs:
            n = max(n, 2)
        vary = side.count_need >= 2 or vary_all
        if vary:
            n = max(n, side.count_need, 2)
        rows = []
        for i in range(n):
            row = {}
            for c, k in cols.items():
                if c in req:
                    row[c] = req[c]
                elif c in spread_cols:
                    row[c] = combos[i % len(combos)][spread_cols.index(c)]
                elif c in keycols:
                    row[c] = key_values(k)[0]
                elif vary:
                    row[c] = _vary(k, i, plain(k), c)
                else:
                    row[c] = plain(k)
            if chain:
                for a, b in chain_pairs:
                    ka, kb = key_values(cols[a]), key_values(cols[b])
                    row[a] = ka[min(i, len(ka) - 1)]
                    row[b] = kb[min(i + 1, len(kb) - 1)]
                    keycols_local = True  # noqa: F841
            rows.append(row)
        if violate is not None and violate in req:
            bad = alt(cols[violate], [req[violate]])
            if bad is not None:
                rows.append({**rows[0], violate: bad})
        return rows

    out: list[tuple[str, dict]] = []
    seen = set()

    def push(label, tables):
        import json
        key = json.dumps(tables, sort_keys=True, default=str)
        if key not in seen:
            seen.add(key)
            out.append((label, tables))

    for sname, side in sides.items():
        touched = [t for t in schema if any(tt == t for tt, _ in list(side.required) + list(side.literals)) or t in side.keys]
        if not touched:
            continue
        push(f"witness rows ({sname} filters satisfied, shared key)", {t: table_rows(t, side) for t in schema})
        push(f"witness rows ({sname} filters satisfied, shared key, other columns differ)",
             {t: table_rows(t, side, vary_all=True) for t in schema})
        if any(side.chains.get(t) for t in schema):
            push(f"witness rows ({sname} filters satisfied, chained key)", {t: table_rows(t, side, chain=True) for t in schema})
            push(f"witness rows ({sname} filters satisfied, chained key, other columns differ)",
                 {t: table_rows(t, side, chain=True, vary_all=True) for t in schema})
    for sname, side in sides.items():
        for (t, c), vals in list(side.required.items()):
            if len(vals) != 1:
                continue
            tables = {u: table_rows(u, side, violate=(c if u == t else None)) for u in schema}
            push(f"witness rows ({sname} filters satisfied, plus a row violating {t}.{c})", tables)
            if any(side.chains.get(u) for u in schema):
                tables = {u: table_rows(u, side, violate=(c if u == t else None), chain=True) for u in schema}
                push(f"witness rows ({sname} chained key, plus a row violating {t}.{c})", tables)
    return out[:MAX_WITNESS]
