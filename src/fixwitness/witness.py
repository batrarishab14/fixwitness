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

import calendar
import copy
import datetime
import itertools
import json
import re

MAX_WITNESS = 24
MAX_ROWS = 6
MAX_EXTRA = 12
MAX_B1 = 6
MAX_B2 = 4
MAX_B3 = 2
_FORMAT_DATES = ((2024, 4, 7), (2024, 12, 3), (2024, 4, 25), (2024, 1, 31))
_STRFTIME_CODES = set("aAwdbBmyYHIpMSfzZjUWcxX%GuVe")
_FMT_TOKEN_RE = re.compile(r"%([-_0^#]?[A-Za-z%]?)")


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
        self.rel_dates: dict[str, tuple[str, str]] = {}   # table -> first (T, D) column-relative date pair
        self.parse_formats: dict[tuple[str, str], list[str]] = {}  # (table, col) -> strftime format literals
        self.anti_joins: list[tuple[str, str, str, str]] = []      # [(U, c, O, x)]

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


def _parse_base_date(raw) -> datetime.date:
    if isinstance(raw, datetime.datetime):
        return raw.date()
    if isinstance(raw, datetime.date):
        return raw
    if raw is not None:
        text = str(raw).strip()
        if len(text) >= 10:
            try:
                return datetime.date.fromisoformat(text[:10])
            except ValueError:
                pass
    return datetime.date(2024, 1, 15)


def _fmt_temporal(dt_date: datetime.date, hms: str, kind: str) -> str:
    if kind == "date":
        return dt_date.isoformat()
    return f"{dt_date.isoformat()} {hms}"


def _boundary_values(raw, t_kind: str, d_kind: str):
    """Return (t_vals, mid_d_val, mid_t_val) for column-relative date boundaries."""
    d = _parse_base_date(raw)
    last_dom = calendar.monthrange(d.year, d.month)[1]
    last_day = datetime.date(d.year, d.month, last_dom)
    first_day = datetime.date(d.year, d.month, 1)
    next_first = last_day + datetime.timedelta(days=1)
    prev_last = first_day - datetime.timedelta(days=1)
    specs = (
        (last_day, "14:30:00"),
        (last_day, "23:59:59"),
        (last_day, "00:00:00"),
        (first_day, "00:00:00"),
        (next_first, "00:00:00"),
        (prev_last, "23:59:59"),
    )
    t_vals = list(dict.fromkeys(_fmt_temporal(day, hms, t_kind) for day, hms in specs))
    mid_day = datetime.date(d.year, d.month, 15)
    mid_hms = "00:00:00"
    if d_kind == "timestamp" and isinstance(raw, str) and len(raw.strip()) >= 19 and raw.strip()[10] in (" ", "T"):
        mid_hms = raw.strip()[11:19]
    mid_d_val = _fmt_temporal(mid_day, mid_hms, d_kind)
    mid_t_val = _fmt_temporal(last_day, "14:30:00", t_kind)
    return t_vals, mid_d_val, mid_t_val


def _render_format_samples(fmts: list[str], limit: int = 4) -> list[str]:
    """Render fixed probe dates across collected strftime formats, interleaved by date."""
    valid: list[tuple[str, bool]] = []
    for fmt in fmts:
        if not fmt or "%" not in fmt:
            continue
        tokens = _FMT_TOKEN_RE.findall(fmt)
        if not tokens or any(not tok or tok[-1] not in _STRFTIME_CODES for tok in tokens):
            continue
        has_time = any(tok[-1] in ("H", "I", "M", "S") for tok in tokens if tok)
        valid.append((fmt, has_time))
    out: list[str] = []
    for y, m, d in _FORMAT_DATES:
        for fmt, has_time in valid:
            dt = datetime.datetime(y, m, d, 10, 15, 0) if has_time else datetime.datetime(y, m, d, 0, 0, 0)
            try:
                rendered = dt.strftime(fmt)
            except (ValueError, TypeError):
                continue
            if not rendered or rendered == fmt:
                continue
            if rendered not in out:
                out.append(rendered)
                if len(out) >= limit:
                    return out
    return out


def _nonnull_diff(kind: str):
    if kind == "integer":
        return 2
    if kind == "text":
        return "k2"
    if kind == "number":
        return 2.5
    if kind == "date":
        return "2024-02-02"
    if kind == "timestamp":
        return "2024-02-02 00:00:00"
    if kind == "boolean":
        return True
    return None


def _take_round_robin(streams: list[list[tuple[str, dict]]], limit: int, seen: set[str]) -> list[tuple[str, dict]]:
    out: list[tuple[str, dict]] = []
    iters = [iter(s) for s in streams]
    active = True
    while active and len(out) < limit:
        active = False
        for it in iters:
            if len(out) >= limit:
                break
            while True:
                item = next(it, None)
                if item is None:
                    break
                active = True
                label, tables = item
                key = json.dumps(tables, sort_keys=True, default=str)
                if key not in seen:
                    seen.add(key)
                    out.append((label, tables))
                    break
    return out


_AGG_OK = ("Max", "Min", "Avg", "Sum")


_SIDES: dict[tuple, "_Side | None"] = {}


def _read_side(sql: str, schema, dialect) -> _Side | None:
    """What the query demands of each column, remembered: the planner asks for the same two queries for every row
    skeleton, and on a large inlined model each walk takes seconds. Callers only read the result."""
    key = (sql, dialect, repr(schema))
    if key not in _SIDES:
        if len(_SIDES) >= 8:
            _SIDES.clear()
        _SIDES[key] = _read_side_uncached(sql, schema, dialect)
    return _SIDES[key]


def _read_side_uncached(sql: str, schema, dialect) -> _Side | None:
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
    scope_by_expr = {id(sc.expression): sc for sc in scopes}
    visited_parse: set[int] = set()
    visited_not: set[int] = set()

    provided: dict[tuple, list] = {}

    def provide(name, src, depth=0):
        """Base (table, column) pairs that a source (table or CTE / subquery scope) hands out under `name` as a plain column.
        Each source is walked once per name: with models inlined into each other the same CTEs are reached over and over,
        and walking them again each time took minutes and gigabytes on a 12-model chain."""
        key = (name.lower(), id(src), depth)
        if key not in provided:
            provided[key] = list(dict.fromkeys(_provide(name, src, depth)))
        return provided[key]

    def _provide(name, src, depth):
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

    def column_of_ext(node):
        while isinstance(node, (exp.Paren, exp.Cast, exp.TryCast)):
            node = node.this
        return node if isinstance(node, exp.Column) else None

    def unwrap_parse_col(node):
        while isinstance(node, (exp.Paren, exp.Cast, exp.TryCast, exp.Trim, exp.Upper, exp.Lower)):
            node = node.this
        return node if isinstance(node, exp.Column) else None

    def check_rel_date(a_node, b_node, scope):
        if a_node is None or b_node is None:
            return
        col_t = column_of_ext(a_node)
        if col_t is None:
            return
        if any(True for _ in b_node.find_all(exp.Subquery, exp.Select)):
            return
        try:
            t_hits = list(dict.fromkeys(resolve_in(col_t, scope)))
        except Exception:
            return
        if len(t_hits) != 1:
            return
        t, col_t_name = t_hits[0]
        if schema[t][col_t_name] not in ("date", "timestamp") or t in side.rel_dates:
            return
        b_cols = list(b_node.find_all(exp.Column))
        if not b_cols:
            return
        d_hits = set()
        for bc in b_cols:
            try:
                bh = list(dict.fromkeys(resolve_in(bc, scope)))
            except Exception:
                return
            if len(bh) != 1:
                return
            d_hits.add(bh[0])
        if len(d_hits) != 1:
            return
        dt, col_d_name = next(iter(d_hits))
        if dt != t or col_d_name == col_t_name or schema[t][col_d_name] not in ("date", "timestamp"):
            return
        side.rel_dates[t] = (col_t_name, col_d_name)

    def add_anti_join(u, c, o, x):
        if (o, x) == (u, c):
            return
        tup = (u, c, o, x)
        if tup not in side.anti_joins:
            side.anti_joins.append(tup)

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
    rel_ops = (exp.LT, exp.LTE, exp.GT, exp.GTE)
    parse_types = (exp.TsOrDsToDate, exp.StrToDate, exp.StrToTime)
    for scope in scopes:
        sel = scope.expression
        if not isinstance(sel, exp.Select):
            continue
        conj = []
        where = sel.args.get("where")
        where_conj = _flatten_and(where.this) if where is not None else []
        conj += where_conj
        having = sel.args.get("having")
        if having is not None:
            conj += _flatten_and(having.this)
        for j in sel.args.get("joins") or []:
            if j.args.get("on") is not None:
                conj += _flatten_and(j.args["on"])
        for c in conj:
            if isinstance(c, comparators):
                visit_compare(c, scope, True)
            if isinstance(c, rel_ops):
                check_rel_date(c.left, c.right, scope)
                check_rel_date(c.right, c.left, scope)
            elif isinstance(c, exp.Between):
                check_rel_date(c.this, c.args.get("low"), scope)
                check_rel_date(c.this, c.args.get("high"), scope)
                check_rel_date(c.args.get("low"), c.this, scope)
                check_rel_date(c.args.get("high"), c.this, scope)
        # every other comparison with a literal (CASE WHEN, FILTER, OR branches): literals only, not required
        for node in sel.find_all(*comparators):
            if any(node is c for c in conj):
                continue
            visit_compare(node, scope, False)
        for node in sel.find_all(exp.EQ):
            visit_equal_cols(node, scope)
        # B2: parse-format strings in either query
        for node in sel.find_all(*parse_types):
            if id(node) in visited_parse:
                continue
            visited_parse.add(id(node))
            fmt_node = node.args.get("format")
            while isinstance(fmt_node, exp.Paren):
                fmt_node = fmt_node.this
            if not (isinstance(fmt_node, exp.Literal) and fmt_node.is_string):
                continue
            col = unwrap_parse_col(node.this)
            if col is None:
                continue
            try:
                hits = list(dict.fromkeys(resolve_in(col, scope)))
            except Exception:
                hits = []
            for tc in hits:
                if schema[tc[0]][tc[1]] == "text":
                    _Side._add(side.parse_formats, tc, fmt_node.name)
        # B3(i): x NOT IN (SELECT c FROM src ...)
        for not_node in sel.find_all(exp.Not):
            if id(not_node) in visited_not:
                continue
            visited_not.add(id(not_node))
            inner = not_node.this
            while isinstance(inner, exp.Paren):
                inner = inner.this
            if not isinstance(inner, exp.In):
                continue
            query = inner.args.get("query")
            while isinstance(query, (exp.Paren, exp.Subquery)):
                query = query.this
            if not isinstance(query, exp.Select) or len(query.expressions) != 1:
                continue
            proj = query.expressions[0]
            target = proj.this if isinstance(proj, exp.Alias) else proj
            while isinstance(target, exp.Paren):
                target = target.this
            if not isinstance(target, exp.Column) or isinstance(target.this, exp.Star):
                continue
            sub_scope = scope_by_expr.get(id(query))
            if sub_scope is None:
                continue
            x_col = column_of(inner.this)
            if x_col is None:
                continue
            try:
                u_hits = list(dict.fromkeys(resolve_in(target, sub_scope)))
                o_hits = list(dict.fromkeys(resolve_in(x_col, scope)))
            except Exception:
                continue
            if len(u_hits) == 1 and len(o_hits) == 1:
                add_anti_join(u_hits[0][0], u_hits[0][1], o_hits[0][0], o_hits[0][1])
        # B3(ii): LEFT JOIN r ON l.x = r.c ... WHERE r.c IS NULL
        for j in sel.args.get("joins") or []:
            if (j.side or "").upper() != "LEFT" or (j.kind or "").upper() not in ("", "OUTER"):
                continue
            if j.args.get("on") is None or not where_conj:
                continue
            r_alias = j.this.alias_or_name
            r_src = scope.sources.get(r_alias) or next((v for k, v in scope.sources.items() if k.lower() == r_alias.lower()), None)
            if r_src is None:
                continue
            is_null_cols: set[str] = set()
            for wc in where_conj:
                if not (isinstance(wc, exp.Is) and isinstance(wc.expression, exp.Null)):
                    continue
                nc = column_of(wc.this)
                if nc is None:
                    continue
                if nc.table:
                    if nc.table.lower() == r_alias.lower():
                        is_null_cols.add(nc.name.lower())
                else:
                    try:
                        if provide(nc.name, r_src):
                            is_null_cols.add(nc.name.lower())
                    except Exception:
                        pass
            if not is_null_cols:
                continue
            for on_c in _flatten_and(j.args["on"]):
                if not isinstance(on_c, exp.EQ):
                    continue
                for r_side, l_side in ((on_c.right, on_c.left), (on_c.left, on_c.right)):
                    r_col = column_of(r_side)
                    l_col = column_of(l_side)
                    if r_col is None or l_col is None:
                        continue
                    if r_col.name.lower() not in is_null_cols:
                        continue
                    if r_col.table and r_col.table.lower() != r_alias.lower():
                        continue
                    if l_col.table and l_col.table.lower() == r_alias.lower():
                        continue
                    try:
                        u_hits = list(dict.fromkeys(provide(r_col.name, r_src)))
                        o_hits = list(dict.fromkeys(resolve_in(l_col, scope)))
                    except Exception:
                        continue
                    if len(u_hits) == 1 and len(o_hits) == 1:
                        add_anti_join(u_hits[0][0], u_hits[0][1], o_hits[0][0], o_hits[0][1])
                        break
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
    start_rows: dict[str, dict] = {}

    def push(label, tables):
        key = json.dumps(tables, sort_keys=True, default=str)
        if key not in seen:
            seen.add(key)
            out.append((label, tables))

    for sname, side in sides.items():
        touched = [t for t in schema if any(tt == t for tt, _ in list(side.required) + list(side.literals)) or t in side.keys]
        if not touched:
            continue
        base_tables = {t: table_rows(t, side) for t in schema}
        start_rows[sname] = base_tables
        push(f"witness rows ({sname} filters satisfied, shared key)", base_tables)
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
    base = out[:MAX_WITNESS]
    extra_seen = {json.dumps(t, sort_keys=True, default=str) for _, t in base}

    def starting_for(sname):
        if sname in start_rows:
            return start_rows[sname]
        rows = {t: table_rows(t, sides[sname]) for t in schema}
        start_rows[sname] = rows
        return rows

    # B1: column-relative date boundaries
    b1_streams: list[list[tuple[str, dict]]] = []
    for sname, side in sides.items():
        if not side.rel_dates:
            continue
        starting = starting_for(sname)
        for t, (col_t, col_d) in side.rel_dates.items():
            if not starting.get(t):
                continue
            t_kind = schema[t][col_t]
            d_kind = schema[t][col_d]
            raw_d = starting[t][0].get(col_d)
            t_vals, mid_d_val, mid_t_val = _boundary_values(raw_d, t_kind, d_kind)
            stream: list[tuple[str, dict]] = []
            for tv in t_vals:
                tbls = copy.deepcopy(starting)
                for row in tbls[t]:
                    row[col_t] = tv
                stream.append((f"witness rows ({sname} date boundary {t}.{col_t} relative to {col_d} = {tv})", tbls))
            tbls = copy.deepcopy(starting)
            for row in tbls[t]:
                row[col_d] = mid_d_val
                row[col_t] = mid_t_val
            stream.append((f"witness rows ({sname} date boundary {t}.{col_d} = {mid_d_val}, {col_t} = {mid_t_val})", tbls))
            b1_streams.append(stream)

    # B2: parse-format strings collected from both queries
    merged_fmts: dict[tuple[str, str], list[str]] = {}
    fmt_sides: dict[tuple[str, str], list[str]] = {}
    for sname, side in sides.items():
        for tc, fmts in side.parse_formats.items():
            lst = merged_fmts.setdefault(tc, [])
            for f in fmts:
                if f not in lst:
                    lst.append(f)
            sl = fmt_sides.setdefault(tc, [])
            if sname not in sl:
                sl.append(sname)
    b2_streams: list[list[tuple[str, dict]]] = []
    for (t, c), fmts in merged_fmts.items():
        samples = _render_format_samples(fmts, limit=MAX_B2)
        if not samples:
            continue
        pref_sides = fmt_sides.get((t, c)) or list(sides)
        stream = []
        for idx, val in enumerate(samples):
            sname = pref_sides[idx % len(pref_sides)]
            starting = starting_for(sname)
            if not starting.get(t):
                continue
            tbls = copy.deepcopy(starting)
            for row in tbls[t]:
                row[c] = val
            stream.append((f"witness rows ({sname} parse format string {t}.{c} = {val})", tbls))
        if stream:
            b2_streams.append(stream)

    # B3: NULL in the column an anti-join reads
    b3_streams: list[list[tuple[str, dict]]] = []
    for sname, side in sides.items():
        if not side.anti_joins:
            continue
        starting = starting_for(sname)
        for u, c, o, x in side.anti_joins:
            if not starting.get(u) or not starting.get(o):
                continue
            x_val = _nonnull_diff(schema[o][x])
            if x_val is None:
                continue
            stream = []
            tbls1 = copy.deepcopy(starting)
            for row in tbls1[u]:
                row[c] = None
            for row in tbls1[o]:
                row[x] = x_val
            stream.append((f"witness rows ({sname} anti-join NULL in {u}.{c}, {o}.{x} = {x_val})", tbls1))
            tbls2 = copy.deepcopy(starting)
            ox = tbls2[o][0].get(x)
            if ox is None:
                ox = x_val
                tbls2[o][0][x] = ox
            u0 = copy.deepcopy(tbls2[u][0])
            u0[c] = None
            u1 = copy.deepcopy(tbls2[u][0])
            u1[c] = ox
            tbls2[u] = [u0, u1]
            stream.append((f"witness rows ({sname} anti-join NULL and matching {u}.{c} = {ox})", tbls2))
            b3_streams.append(stream)

    b1_extra = _take_round_robin(b1_streams, MAX_B1, extra_seen)
    b2_extra = _take_round_robin(b2_streams, MAX_B2, extra_seen)
    b3_extra = _take_round_robin(b3_streams, MAX_B3, extra_seen)
    extra = (b1_extra + b2_extra + b3_extra)[:MAX_EXTRA]
    return base + extra
