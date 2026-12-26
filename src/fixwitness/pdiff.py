from __future__ import annotations

"""Predicate atoms and deterministic candidate value generation for pdiff."""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
import math
import re

import sqlglot
from sqlglot import exp
from sqlglot.optimizer.scope import traverse_scope

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:\.\d+)?$")

_LEAF_TYPES = (
    exp.EQ,
    exp.NEQ,
    exp.GT,
    exp.GTE,
    exp.LT,
    exp.LTE,
    exp.Between,
    exp.In,
    exp.Is,
    exp.Like,
    exp.ILike,
)
_SUPPORTED_KINDS = {"integer", "number", "date", "timestamp", "boolean", "text"}
_CLAUSE_REGISTRY: dict[tuple[str, int], exp.Expression] = {}


@dataclass(frozen=True)
class Atom:
    side: str
    clause: int
    table: str
    column: str
    kind: str
    expr: exp.Expression = field(compare=False, hash=False)
    ctx: str
    clause_expr: exp.Expression = field(default=None, repr=False, compare=False, hash=False)  # type: ignore[assignment]


def _round_sig(val: float, sig: int = 12) -> float:
    if math.isnan(val) or math.isinf(val):
        return val
    if val == 0.0:
        return 0.0
    return float(f"{val:.{sig}g}")


def _parse_date_str(text: str) -> date | None:
    s = text.strip().strip("'\"")
    if len(s) >= 10 and _DATE_RE.match(s[:10]):
        try:
            return date.fromisoformat(s[:10])
        except ValueError:
            return None
    return None


def _parse_ts_str(text: str) -> datetime | None:
    s = text.strip().strip("'\"")
    if _TS_RE.match(s):
        try:
            return datetime.fromisoformat(s[:19].replace("T", " "))
        except ValueError:
            return None
    return None


def _collect_clauses(tree: exp.Expression) -> list[tuple[exp.Expression, str]]:
    clauses: list[tuple[exp.Expression, str]] = []
    for scope in traverse_scope(tree):
        sel = scope.expression
        if not isinstance(sel, exp.Select):
            continue
        where = sel.args.get("where")
        if where is not None and where.this is not None:
            clauses.append((where.this, "where"))
        for join in sel.args.get("joins") or []:
            on = join.args.get("on")
            if on is not None:
                clauses.append((on, "on"))
        for expr in sel.expressions:
            for case in expr.find_all(exp.Case):
                for branch in case.args.get("ifs") or []:
                    if branch.this is not None:
                        clauses.append((branch.this, "case"))
        having = sel.args.get("having")
        if having is not None and having.this is not None:
            clauses.append((having.this, "having"))
    return clauses


def _split_leaves(node: exp.Expression) -> list[exp.Expression]:
    if isinstance(node, exp.Paren):
        return _split_leaves(node.this)
    if isinstance(node, (exp.And, exp.Or)):
        return _split_leaves(node.left) + _split_leaves(node.right)
    if isinstance(node, exp.Not):
        return [node]
    return [node]


def _resolve_leaf_columns(
    leaf: exp.Expression,
    scope,
    low: dict[str, str],
    schema: dict[str, dict[str, str]],
    resolve_column,
    sole_owner,
) -> tuple[list[tuple[str, str]], bool]:
    resolved: list[tuple[str, str]] = []
    unresolved_any = False
    for col in leaf.find_all(exp.Column):
        if col.table:
            res = resolve_column(col, scope, low, schema)
        else:
            res = sole_owner(col, scope, low, schema)
        if res is None:
            unresolved_any = True
        else:
            resolved.append((res[0], res[1]))
    return resolved, unresolved_any


def _is_leaf_predicate(node: exp.Expression) -> bool:
    target = node.this if isinstance(node, exp.Not) else node
    if isinstance(target, exp.Paren):
        target = target.this
    if isinstance(target, _LEAF_TYPES):
        return True
    if isinstance(target, exp.Column):
        return True
    if isinstance(target, exp.Func) and not isinstance(target, exp.AggFunc):
        return True  # boolean function leaves (regexp_matches ...) reach the column checks, so text ones are reported
    return False


def _fn_name(node: exp.Expression) -> str:
    if isinstance(node, exp.Anonymous):
        return str(node.name or "").upper()
    sql_name = getattr(node, "sql_name", None)
    if callable(sql_name):
        return str(sql_name() or "").upper()
    return type(node).__name__.upper()


def _unwrap_text_wrappers(node: exp.Expression) -> exp.Expression:
    cur = node
    while isinstance(cur, exp.Paren):
        cur = cur.this
    wrapper_types = tuple(
        cls
        for cls in (
            getattr(exp, "Lower", None),
            getattr(exp, "Upper", None),
            getattr(exp, "Trim", None),
            getattr(exp, "Ltrim", None),
            getattr(exp, "Rtrim", None),
        )
        if cls is not None
    )
    while True:
        if wrapper_types and isinstance(cur, wrapper_types):
            cur = cur.this
            continue
        name = _fn_name(cur)
        if name in ("LOWER", "UPPER", "TRIM", "LTRIM", "RTRIM") and cur.args.get("this") is not None:
            cur = cur.args["this"]
            continue
        if name == "REPLACE" and len(getattr(cur, "expressions", None) or []) >= 2:
            cur = cur.expressions[0]
            continue
        break
    return cur


def _is_supported_text_leaf(leaf: exp.Expression) -> bool:
    target = leaf.this if isinstance(leaf, exp.Not) else leaf
    if isinstance(target, exp.Paren):
        target = target.this
    if isinstance(target, (exp.EQ, exp.NEQ, exp.In, exp.Like, exp.ILike)):
        if isinstance(target, (exp.Like, exp.ILike)):
            expr = target.expression
            return isinstance(expr, exp.Literal) and expr.is_string
        if isinstance(target, exp.In):
            return all(isinstance(e, exp.Literal) and e.is_string for e in (target.expressions or []))
        return any(isinstance(lit, exp.Literal) and lit.is_string for lit in target.find_all(exp.Literal))
    if isinstance(target, (exp.GT, exp.GTE, exp.LT, exp.LTE)):
        for fn in target.find_all(exp.Func):
            if _fn_name(fn) in ("STRPOS", "SUBSTR", "SUBSTRING", "LEFT", "RIGHT"):
                return True
    for fn in target.find_all(exp.Func):
        name = _fn_name(fn)
        if name in ("STARTS_WITH", "ENDS_WITH", "CONTAINS"):
            return True
        if name in ("STRPOS", "SUBSTR", "SUBSTRING", "LEFT", "RIGHT"):
            return True
    return False



def extract_atoms(
    old_sql: str,
    new_sql: str,
    schema: dict[str, dict[str, str]],
    dialect: str | None = None,
) -> tuple[list[Atom], list[dict]]:
    try:
        from fixwitness.sqlequiv import _resolve_column, _sole_owner

        low = {t.lower(): t for t in (schema or {})}
        atoms: list[Atom] = []
        unresolved: list[dict] = []
        sides = [("old", old_sql), ("new", new_sql)]
        parsed: list[tuple[str, exp.Expression]] = []
        for side, sql in sides:
            tree = sqlglot.parse_one(sql, read=dialect or None)
            if tree is None:
                return [], [{"where": side, "reason": "parse error"}]
            parsed.append((side, tree))

        for side, tree in parsed:
            scope_map: dict[int, object] = {}
            for sc in traverse_scope(tree):
                scope_map[id(sc.expression)] = sc
            clauses = _collect_clauses(tree)
            for idx, (clause_expr, ctx) in enumerate(clauses):
                _CLAUSE_REGISTRY[(side, idx)] = clause_expr
                owner_scope = None
                cur: exp.Expression | None = clause_expr
                while cur is not None:
                    if id(cur) in scope_map:
                        owner_scope = scope_map[id(cur)]
                        break
                    cur = cur.parent
                for leaf in _split_leaves(clause_expr):
                    if not _is_leaf_predicate(leaf):
                        continue
                    if leaf.find(exp.Subquery) is not None:
                        unresolved.append({"where": leaf.sql(), "reason": "subquery"})
                        continue
                    if leaf.find(exp.Window) is not None:
                        unresolved.append({"where": leaf.sql(), "reason": "window"})
                        continue
                    if leaf.find(exp.AggFunc) is not None:
                        unresolved.append({"where": leaf.sql(), "reason": "aggregate"})
                        continue
                    cols, missing = _resolve_leaf_columns(
                        leaf, owner_scope, low, schema, _resolve_column, _sole_owner
                    )
                    if not cols and not missing:
                        continue
                    if missing:
                        unresolved.append({"where": leaf.sql(), "reason": "unresolved column"})
                        continue
                    distinct_cols = list(dict.fromkeys(cols))
                    if len(distinct_cols) > 1:
                        unresolved.append({"where": leaf.sql(), "reason": "two columns"})
                        continue
                    tbl, col_name = distinct_cols[0]
                    kind = schema.get(tbl, {}).get(col_name, "")
                    if kind == "text":
                        if _is_supported_text_leaf(leaf):
                            atoms.append(Atom(side, idx, tbl, col_name, "text", leaf, ctx, clause_expr))
                            continue
                        unresolved.append({"where": leaf.sql(), "reason": "text column"})
                        continue
                    if kind not in _SUPPORTED_KINDS:
                        continue
                    atoms.append(
                        Atom(
                            side=side,
                            clause=idx,
                            table=tbl,
                            column=col_name,
                            kind=kind,
                            expr=leaf,
                            ctx=ctx,
                            clause_expr=clause_expr,
                        )
                    )
        return atoms, unresolved
    except Exception:
        return [], [{"where": "query", "reason": "parse error"}]


def _numeric_literals(atoms: list[Atom]) -> list[float]:
    out: list[float] = []
    for atom in atoms:
        for lit in atom.expr.find_all(exp.Literal):
            if lit.is_string:
                continue
            try:
                val = float(lit.this)
            except (ValueError, TypeError):
                continue
            parent = lit.parent
            if isinstance(parent, exp.Neg):
                val = -val
            out.append(val)
    return out


def candidates(kind: str, atoms: list[Atom], spec=None) -> list:
    values: list = []
    seen: set[tuple[str, object]] = set()

    def add(v) -> None:
        if isinstance(v, float) and not math.isnan(v) and not math.isinf(v):
            v = _round_sig(v)
        key = (type(v).__name__, repr(v))
        if key not in seen:
            seen.add(key)
            values.append(v)

    if kind in ("integer", "number"):
        lits = _numeric_literals(atoms)
        has_pow = any(
            a.expr.find(exp.Pow) is not None
            or any(
                isinstance(m, exp.Mul) and m.left.sql().lower() == m.right.sql().lower()
                for m in a.expr.find_all(exp.Mul)
            )
            for a in atoms
        )
        for L in lits:
            base_vals = [
                L,
                L + 1,
                L - 1,
                L + 0.01,
                L - 0.01,
                math.nextafter(L, math.inf),
                math.nextafter(L, -math.inf),
                -L,
                -L + 1,
                -L - 1,
                L / 2.0,
                2.0 * L,
            ]
            for bv in base_vals:
                add(bv)
            if has_pow:
                rt = math.sqrt(abs(L))
                for sv in (rt, -rt, rt + 1, rt - 1, -rt + 1, -rt - 1):
                    add(sv)
        add(0)
        for atom in atoms:
            for rnd in atom.expr.find_all(exp.Round):
                d = 0
                exprs = rnd.expressions or []
                dec = rnd.args.get("decimals") or (exprs[0] if exprs else None)  # sqlglot keeps it in "decimals"
                if isinstance(dec, exp.Literal) and not dec.is_string:
                    d = int(float(dec.this))
                scale = 10.0 ** d
                eps = 10.0 ** (-(d + 2))
                for L in lits:
                    k = round(L * scale)
                    for pt in ((k - 0.5) / scale, (k + 0.5) / scale):
                        add(pt)
                        add(pt - eps)
        if kind == "integer":
            int_vals: list[int] = []
            seen_i: set[int] = set()
            for v in values:
                if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
                    continue
                iv = int(v) if isinstance(v, int) else math.floor(v)
                if iv not in seen_i:
                    seen_i.add(iv)
                    int_vals.append(iv)
                cv = math.ceil(v) if isinstance(v, float) else iv
                if cv not in seen_i:
                    seen_i.add(cv)
                    int_vals.append(cv)
            values = int_vals
    elif kind == "date":
        for atom in atoms:
            for lit in atom.expr.find_all(exp.Literal):
                if not lit.is_string:
                    continue
                d = _parse_date_str(lit.this)
                if d is None:
                    continue
                first_of_month = d.replace(day=1)
                if d.month == 12:
                    last_of_month = d.replace(day=31)
                else:
                    last_of_month = d.replace(month=d.month + 1, day=1) - timedelta(days=1)
                for cand in (
                    d,
                    d - timedelta(days=1),
                    d + timedelta(days=1),
                    first_of_month,
                    last_of_month,
                ):
                    add(cand.isoformat())
    elif kind == "timestamp":
        for atom in atoms:
            for lit in atom.expr.find_all(exp.Literal):
                if not lit.is_string:
                    continue
                ts = _parse_ts_str(lit.this)
                d = ts.date() if ts is not None else _parse_date_str(lit.this)
                if d is None:
                    continue
                for hhmmss in ("00:00:00", "12:00:00", "22:00:00", "23:59:59"):
                    add(f"{d.isoformat()} {hhmmss}")
                if ts is not None:
                    for cand in (ts, ts + timedelta(seconds=1), ts - timedelta(seconds=1)):
                        add(cand.strftime("%Y-%m-%d %H:%M:%S"))
    elif kind == "boolean":
        values = [True, False]
    elif kind == "text":
        values = string_candidates(atoms, spec=spec)

    if spec is not None:
        from fixwitness.planner import clamp_pool

        clamped = clamp_pool(spec, list(values))
        if clamped:
            values = clamped
    return values[:60]


def string_candidates(atoms: list[Atom], spec=None) -> list:
    literals: list[str] = []
    patterns: list[str] = []
    for atom in atoms:
        for node in atom.expr.find_all((exp.Like, exp.ILike)):
            if isinstance(node.expression, exp.Literal) and node.expression.is_string:
                patterns.append(str(node.expression.this))
        for lit in atom.expr.find_all(exp.Literal):
            if lit.is_string:
                literals.append(str(lit.this))

    out: list[str | None] = []
    seen: set[str | None] = set()

    def add_s(s: str | None) -> None:
        if s not in seen:
            seen.add(s)
            out.append(s)

    for s in literals:
        variants = [
            s,
            " " + s,
            s + " ",
            " " + s + " ",
            s.upper(),
            s.lower(),
            s.replace("_", "-"),
            s.replace("-", "_"),
        ]
        if len(s) > 1:
            variants.append(s[:-1])
        variants.extend([s + "0", s + "1", s + "X"])
        m = re.search(r"(\d+)$", s)
        if m:
            digits = m.group(1)
            prefix = s[: m.start(1)]
            n = int(digits)
            width = len(digits)
            add_s(prefix + str(n + 1).zfill(width))
            add_s(prefix + str(max(0, n - 1)).zfill(width))
        if s:
            flipped = (s[0].swapcase() + s[1:])
            variants.append(flipped)
        for v in variants:
            add_s(v)

    for p in patterns:
        idx = min([i for i in (p.find("%"), p.find("_")) if i >= 0], default=len(p))
        prefix = p[:idx]
        for pv in (prefix, prefix + "X", prefix[:-1] if len(prefix) > 1 else prefix):
            add_s(pv)
        replaced = "".join("Z" if ch == "%" else ("Q" if ch == "_" else ch) for ch in p)
        add_s(replaced)

    add_s("")
    if spec is not None and getattr(spec, "nullable", False):
        add_s(None)

    if spec is not None:
        from fixwitness.planner import clamp_pool

        clamped = clamp_pool(spec, list(out))
        if clamped:
            out = clamped
    return out[:60]


def atoms_by_column(atoms: list[Atom]) -> dict[tuple[str, str], list[Atom]]:
    grouped: dict[tuple[str, str], list[Atom]] = {}
    for atom in atoms:
        grouped.setdefault((atom.table, atom.column), []).append(atom)
    return grouped


def _replace_leaves(node: exp.Expression, target_atoms: list[Atom], repl_expr: exp.Expression) -> exp.Expression:
    target_ids = {id(a.expr) for a in target_atoms}
    if isinstance(node, exp.Paren):
        return exp.Paren(this=_replace_leaves(node.this, target_atoms, repl_expr))
    if isinstance(node, exp.And):
        return exp.And(
            this=_replace_leaves(node.left, target_atoms, repl_expr),
            expression=_replace_leaves(node.right, target_atoms, repl_expr),
        )
    if isinstance(node, exp.Or):
        return exp.Or(
            this=_replace_leaves(node.left, target_atoms, repl_expr),
            expression=_replace_leaves(node.right, target_atoms, repl_expr),
        )
    if isinstance(node, exp.Not) and id(node) not in target_ids:
        return exp.Not(this=_replace_leaves(node.this, target_atoms, repl_expr))
    if id(node) in target_ids:
        return node.copy()
    return repl_expr.copy()


def column_predicates(atoms_on_column: list[Atom], side: str) -> list[tuple[exp.Expression, exp.Expression]]:
    side_atoms = [a for a in atoms_on_column if a.side == side]
    by_clause: dict[int, list[Atom]] = {}
    for a in side_atoms:
        by_clause.setdefault(a.clause, []).append(a)
    pairs: list[tuple[exp.Expression, exp.Expression]] = []
    for clause_idx, catoms in by_clause.items():
        clause_expr = catoms[0].clause_expr or _CLAUSE_REGISTRY.get((side, clause_idx))
        if clause_expr is None:
            continue
        pred_t = _replace_leaves(clause_expr, catoms, exp.Boolean(this=True))
        pred_f = _replace_leaves(clause_expr, catoms, exp.Boolean(this=False))
        pairs.append((pred_t, pred_f))
    return pairs


def _duckdb_literal(kind: str, val) -> str:
    if val is None:
        return "NULL"
    if kind == "integer":
        return f"CAST({int(val)} AS BIGINT)"
    if kind == "number":
        fval = float(val)
        if math.isnan(fval):
            return "CAST('nan' AS DOUBLE)"
        if math.isinf(fval):
            return "CAST('-inf' AS DOUBLE)" if fval < 0 else "CAST('inf' AS DOUBLE)"
        return f"CAST({repr(fval)} AS DOUBLE)"
    if kind == "date":
        return f"DATE '{str(val)}'"
    if kind == "timestamp":
        return f"TIMESTAMP '{str(val)}'"
    if kind == "boolean":
        return "TRUE" if bool(val) else "FALSE"
    escaped = str(val).replace("'", "''")
    return f"'{escaped}'"


def _subst_v(expr: exp.Expression, col_name: str) -> exp.Expression:
    def _tx(node: exp.Expression) -> exp.Expression:
        if isinstance(node, exp.Column) and node.name.lower() == col_name.lower():
            return exp.to_identifier("v")
        return node

    return expr.transform(_tx)


def diff_values(con, kind: str, atoms_on_column: list[Atom], values: list) -> list | None:
    if not values:
        return []
    try:
        old_pairs = column_predicates(atoms_on_column, "old")
        new_pairs = column_predicates(atoms_on_column, "new")
        col_name = atoms_on_column[0].column if atoms_on_column else "v"

        def _combine(preds: list[exp.Expression]) -> str:
            if not preds:
                return "TRUE"
            parts = [f"({_subst_v(p, col_name).sql(dialect='duckdb')}) IS TRUE" for p in preds]
            return "(" + " AND ".join(parts) + ")"

        old_t_sql = _combine([p[0] for p in old_pairs])
        new_t_sql = _combine([p[0] for p in new_pairs])
        old_f_sql = _combine([p[1] for p in old_pairs])
        new_f_sql = _combine([p[1] for p in new_pairs])

        rows_sql = ", ".join(f"({_duckdb_literal(kind, v)})" for v in values)
        sql = (
            f"SELECT v, {old_t_sql}, {new_t_sql}, {old_f_sql}, {new_f_sql} "
            f"FROM (VALUES {rows_sql}) AS t(v)"
        )
        rows = con.execute(sql).fetchall()
        kept = []
        for idx, row in enumerate(rows):
            if idx >= len(values):
                break
            _, ot, nt, of_, nf = row
            if bool(ot) != bool(nt) or bool(of_) != bool(nf):
                kept.append(values[idx])
        return kept
    except Exception:
        return None


def satisfying_values(con, kind: str, atoms_on_column: list[Atom], values: list) -> list:
    """Values of the column that make its conditions TRUE on both sides (other leaves held TRUE). Used to fill the
    other columns of a planted row so the row reaches the condition that differs."""
    if not values:
        return []
    try:
        col_name = atoms_on_column[0].column

        def _combine(preds: list) -> str:
            if not preds:
                return "TRUE"
            return "(" + " AND ".join(f"({_subst_v(p, col_name).sql(dialect='duckdb')}) IS TRUE" for p in preds) + ")"

        o = _combine([p[0] for p in column_predicates(atoms_on_column, "old")])
        n = _combine([p[0] for p in column_predicates(atoms_on_column, "new")])
        rows_sql = ", ".join(f"({i}, {_duckdb_literal(kind, v)})" for i, v in enumerate(values))
        rows = con.execute(f"SELECT i, {o}, {n} FROM (VALUES {rows_sql}) AS t(i, v) ORDER BY i").fetchall()
        return [values[i] for i, ot, nt in rows if ot and nt]
    except Exception:
        return []


def aggregate_atoms(
    old_sql: str,
    new_sql: str,
    schema: dict[str, dict[str, str]],
    dialect: str | None = None,
) -> tuple[list[dict], list[dict]]:
    agg_atoms: list[dict] = []
    unresolved: list[dict] = []
    try:
        from fixwitness.sqlequiv import _resolve_column, _sole_owner

        low = {t.lower(): t for t in (schema or {})}
        for side, sql in (("old", old_sql), ("new", new_sql)):
            tree = sqlglot.parse_one(sql, read=dialect or None)
            if tree is None:
                unresolved.append({"where": side, "reason": "parse error"})
                continue
            scope_map = {id(sc.expression): sc for sc in traverse_scope(tree)}
            for sc in traverse_scope(tree):
                sel = sc.expression
                if not isinstance(sel, exp.Select):
                    continue
                having = sel.args.get("having")
                if having is None or having.this is None:
                    continue
                for leaf in _split_leaves(having.this):
                    if leaf.find(exp.AggFunc) is None:
                        continue
                    cmp_ops = {
                        exp.EQ: "=",
                        exp.NEQ: "<>",
                        exp.GT: ">",
                        exp.GTE: ">=",
                        exp.LT: "<",
                        exp.LTE: "<=",
                    }
                    op_str = None
                    rhs = None
                    lhs = leaf
                    for cls, sym in cmp_ops.items():
                        if isinstance(leaf, cls):
                            op_str = sym
                            lhs = leaf.left
                            rhs = leaf.right
                            break
                    round_d: int | None = None
                    if isinstance(lhs, exp.Round):
                        ex = lhs.expressions or []
                        round_d = int(float(ex[0].this)) if ex and isinstance(ex[0], exp.Literal) else 0
                        lhs = lhs.this
                    if op_str is None or not isinstance(lhs, exp.AggFunc):
                        unresolved.append({"where": leaf.sql(), "reason": "aggregate form"})
                        continue
                    fn = _fn_name(lhs).lower()
                    if fn not in ("sum", "avg", "min", "max", "count"):
                        unresolved.append({"where": leaf.sql(), "reason": "aggregate form"})
                        continue
                    if isinstance(rhs, exp.Literal) and not rhs.is_string:
                        thr = float(rhs.this)
                        if isinstance(rhs.parent, exp.Neg):
                            thr = -thr
                    else:
                        unresolved.append({"where": leaf.sql(), "reason": "aggregate form"})
                        continue
                    if isinstance(lhs, exp.Count) and isinstance(lhs.this, exp.Star):
                        tbl = next(iter(schema), "")
                        col_name = "*"
                    else:
                        cols, missing = _resolve_leaf_columns(
                            lhs, scope_map.get(id(sel)), low, schema, _resolve_column, _sole_owner
                        )
                        if missing or not cols:
                            unresolved.append({"where": leaf.sql(), "reason": "aggregate form"})
                            continue
                        tbl, col_name = cols[0]
                    agg_atoms.append(
                        {
                            "side": side,
                            "table": tbl,
                            "column": col_name,
                            "fn": fn,
                            "round": round_d,
                            "op": op_str,
                            "threshold": thr,
                            "expr": leaf,
                        }
                    )
    except Exception:
        pass
    return agg_atoms, unresolved


def group_candidates(kind: str, agg_atoms: list[dict]) -> list[tuple]:
    groups: list[tuple] = []
    seen: set[tuple] = set()

    def add_g(g: tuple) -> None:
        # thresholds are parsed as floats, so 100.0 must count as an integer value here
        g = tuple(int(x) if isinstance(x, float) and x.is_integer() else x for x in g)
        if kind == "integer":
            if not all(isinstance(x, int) and not isinstance(x, bool) for x in g):
                return
        norm = tuple(_round_sig(float(x)) if isinstance(x, float) else x for x in g)
        if norm not in seen and len(groups) < 200:
            seen.add(norm)
            groups.append(norm)

    for atom in agg_atoms:
        L = atom["threshold"]
        fn = atom["fn"]
        rd = atom.get("round")
        for v in (L, L + 1, L - 1, 0):
            add_g((v,))
        if fn == "sum":
            for total in (L, L + 1, L - 1):
                add_g((total / 2.0, total / 2.0))
                add_g((total - 1, 1))
                add_g((total / 3.0, total / 3.0, total / 3.0))
        elif fn == "avg":
            for v in (L, L + 0.01, L - 0.01):
                add_g((v, v, v))
            if rd is not None:
                scale = 10.0 ** rd
                eps = 10.0 ** (-(rd + 2))
                k = round(L * scale)
                for pt in ((k - 0.5) / scale, (k + 0.5) / scale):
                    add_g((pt, pt, pt))
                    add_g((pt - eps, pt - eps, pt - eps))
        elif fn == "count":
            cnt = max(1, min(6, int(L) + 1))
            for n in range(1, cnt + 1):
                add_g((1,) * n)
        elif fn in ("min", "max"):
            add_g((L,))
            add_g((L, L + 5))
            add_g((L - 1, L + 1))
    return groups


def diff_groups(con, agg_atoms_on_column: list[dict], groups: list[tuple]) -> list[tuple] | None:
    if not groups:
        return []
    try:
        old_atoms = [a for a in agg_atoms_on_column if a["side"] == "old"]
        new_atoms = [a for a in agg_atoms_on_column if a["side"] == "new"]
        if not old_atoms or not new_atoms:
            return []

        def _agg_expr(atoms_list: list[dict]) -> str:
            parts = []
            for a in atoms_list:
                fn = a["fn"]
                op = a["op"]
                thr = a["threshold"]
                core = f"SUM(v)" if fn == "sum" else (f"AVG(v)" if fn == "avg" else (f"COUNT(v)" if fn == "count" else f"{fn.upper()}(v)"))
                if a.get("round") is not None:
                    core = f"ROUND({core}, {int(a['round'])})"
                parts.append(f"({core} {op} {_duckdb_literal('number', thr)}) IS TRUE")
            return " AND ".join(parts)

        value_rows = []
        for gid, grp in enumerate(groups):
            for v in grp:
                value_rows.append(f"({gid}, {_duckdb_literal('number', v)})")
        sql = (
            f"SELECT gid, ({_agg_expr(old_atoms)}), ({_agg_expr(new_atoms)}) "
            f"FROM (VALUES {', '.join(value_rows)}) AS t(gid, v) GROUP BY gid"
        )
        rows = con.execute(sql).fetchall()
        kept = []
        for gid, o_ok, n_ok in rows:
            if bool(o_ok) != bool(n_ok) and int(gid) < len(groups):
                kept.append(groups[int(gid)])
        return kept
    except Exception:
        return None



def literal_targets(atoms: list[Atom], limit: int = 40) -> list:
    """A string literal that only one query has, planted on its column together with the other columns its own condition needs.

    `CASE WHEN source = 'GA4' AND raw IN (..., '/new/')`: the value '/new/' only shows a difference on a row whose source is
    also 'GA4'. The per-column search above ANDs every condition of a query together, which is never true for a many-branch
    CASE, so this reads one condition at a time: its other columns' equality literals become the planting context."""
    from fixwitness.planner import Target

    def lits(a: Atom) -> list[str]:
        return [str(n.this) for n in a.expr.find_all(exp.Literal) if n.is_string and n.this]

    def eq_lit(b: Atom):
        e = b.expr
        # LOWER(col) = 'x' and UPPER/TRIM(col) = 'x' count: the literal is what the row must hold up to case
        if isinstance(e, exp.EQ):
            node = e.right if isinstance(e.right, exp.Literal) else e.left
            if isinstance(node, exp.Literal) and node.is_string:
                return str(node.this)
        elif isinstance(e, exp.In) and e.expressions and isinstance(e.expressions[0], exp.Literal):
            return str(e.expressions[0].this)
        return None

    def like_pattern(b: Atom):
        e = b.expr
        if isinstance(e, (exp.Like, exp.ILike)) and isinstance(e.expression, exp.Literal) and e.expression.is_string:
            return str(e.expression.this)
        return None

    def like_value(a: Atom, pat: str) -> str:
        """One string matching every LIKE pattern on the same column of the same condition (prefix first, suffix last)."""
        pats = []
        for b in atoms:
            if b.side == a.side and b.clause == a.clause and b.table == a.table and b.column == a.column:
                q = like_pattern(b)
                if q is not None and q not in pats:
                    pats.append(q)
        if len(pats) < 2 or pat not in pats:
            return pat
        prefix = [q for q in pats if not q.startswith("%")]
        suffix = [q for q in pats if q.startswith("%") and not q.endswith("%")]
        middle = [q for q in pats if q.startswith("%") and q.endswith("%")]
        if len(prefix) > 1 or len(suffix) > 1:
            return pat                       # two anchored prefixes (or suffixes) cannot both hold on one string
        parts = [q.strip("%") for q in prefix + middle + suffix]
        return " ".join(x.replace("%", "x").replace("_", "x") for x in parts)

    def bound_value(column_atoms: list[Atom]):
        """A date/timestamp text inside the literal bounds of one column's comparisons in one condition."""
        lo = hi = None
        for b in column_atoms:
            e = b.expr
            if not isinstance(e, (exp.GT, exp.GTE, exp.LT, exp.LTE)):
                continue
            col_left = isinstance(e.this, exp.Column)
            lit = e.expression if col_left else e.this
            if not (isinstance(lit, exp.Literal) and lit.is_string):
                continue
            greater = isinstance(e, (exp.GT, exp.GTE)) == col_left
            if greater:
                lo = str(lit.this) if isinstance(e, (exp.GTE, exp.LTE)) or lo is None else lo
            else:
                hi = str(lit.this)
        if lo is not None:
            return lo
        if hi is not None:
            d = _parse_date_str(hi)
            return (d - timedelta(days=1)).isoformat() if d else None
        return None

    def ctx_of(a: Atom) -> tuple:
        out_ctx = []
        for b in atoms:
            if b.side != a.side or b.clause != a.clause or b.table != a.table or b.column == a.column or b.kind != "text":
                continue
            v = eq_lit(b)
            if v is not None:
                out_ctx.append((b.column, v))
        seen_cols = set()
        for b in atoms:
            if b.side != a.side or b.clause != a.clause or b.table != a.table or b.column == a.column or b.kind not in ("timestamp", "date"):
                continue
            if b.column in seen_cols:
                continue
            seen_cols.add(b.column)
            v = bound_value([c for c in atoms if c.side == b.side and c.clause == b.clause and c.table == b.table and c.column == b.column])
            if v is not None:
                out_ctx.append((b.column, v))
        return tuple(sorted(dict(out_ctx).items()))

    rows: list[tuple[Atom, str, tuple]] = []
    seen: dict[tuple, set[str]] = {}
    for a in atoms:
        if a.kind != "text":
            continue
        c = ctx_of(a)
        for lit in lits(a):
            pat = like_pattern(a)
            if pat is not None and lit == pat:
                lit = like_value(a, pat)
            rows.append((a, lit, c))
            seen.setdefault((a.table, a.column, lit, c), set()).add(a.side)
    out, done = [], set()
    for a, lit, c in rows:
        key = (a.table, a.column, lit, c)
        if len(seen[key]) != 1 or key in done:
            continue
        done.add(key)
        out.append(Target(a.table, a.column, lit, "pdiff", context=c or None))
        if len(out) >= limit:
            return out
    return out


def precision_targets(old_sql: str, new_sql: str, schema: dict, dialect: str | None = None) -> list:
    """A CAST to a numeric type or a ROUND that only one query has (or has with other digits): plant values with more
    decimals than either scale keeps. Generated numbers usually have 0-2 decimals, so `numeric(18,3)` -> `numeric(28,6)`
    or dropping `round(x, 3)` showed no difference on any input (dbt_klaviyo cf75982e was PASS)."""
    from fixwitness.planner import Target
    import sqlglot

    def nodes(sql):
        try:
            tree = sqlglot.parse_one(sql, read=dialect)
        except Exception:
            return {}
        out: dict[str, list] = {}
        for n in tree.find_all(exp.Cast, exp.TryCast, exp.Round):
            if isinstance(n, exp.Round):
                key = "round:" + n.sql()
            else:
                to = n.args.get("to")
                if to is None or not to.is_type(*exp.DataType.NUMERIC_TYPES):
                    continue
                key = "cast:" + n.sql()
            out.setdefault(key, []).append(n)
        return out

    def eq_ctx(sql):
        """{column: literal}: the text equalities a CASE/WHERE needs so the changed expression is actually summed/kept."""
        try:
            tree = sqlglot.parse_one(sql, read=dialect)
        except Exception:
            return {}
        got: dict[str, str] = {}
        for e in tree.find_all(exp.EQ, exp.In):
            if isinstance(e, exp.EQ):
                col, lit = (e.left, e.right) if isinstance(e.right, exp.Literal) else (e.right, e.left)
            else:
                col, lit = e.this, (e.expressions[0] if e.expressions else None)
            while isinstance(col, (exp.Lower, exp.Upper, exp.Trim)):
                col = col.this
            if isinstance(col, exp.Column) and isinstance(lit, exp.Literal) and lit.this:
                if lit.is_string:
                    got.setdefault(col.name.lower(), str(lit.this))
                else:
                    try:
                        got.setdefault(col.name.lower(), int(lit.this))
                    except ValueError:
                        pass
        return got

    ctx_map = {**eq_ctx(old_sql), **eq_ctx(new_sql)}
    a, b = nodes(old_sql), nodes(new_sql)
    out, done = [], set()
    for key in sorted(set(a) ^ set(b)):
        for n in (a.get(key) or b.get(key)):
            for col in n.this.find_all(exp.Column) if n.this is not None else []:
                tbl_alias = col.table
                tables = [t for t, cols in schema.items() if any(c.lower() == col.name.lower() for c in cols)]
                if tbl_alias:
                    tables = [t for t in tables if t.lower() == tbl_alias.lower()] or tables
                for t in tables:
                    cname = next(c for c in schema[t] if c.lower() == col.name.lower())
                    kind = schema[t][cname]
                    if kind == "integer" and any(True for _ in n.this.find_all(exp.Avg, exp.Div)):
                        # an average or quotient of whole numbers: 1, 1, 2 gives 1.3333..., which a scale-3 and a scale-9
                        # decimal keep differently (vitalsign TRY_CAST(AVG(..) AS DECIMAL) -> CAST(.. AS DECIMAL(38,9)))
                        gk = (t, cname, "avg-123")
                        if gk not in done:
                            done.add(gk)
                            out.append(Target(t, cname, 1, "pdiff", agg={"fn": "avg", "op": ">=", "threshold": 1},
                                              values=(1, 1, 2)))
                        continue
                    if kind not in ("number", "float", "decimal", "numeric", "double", "text"):
                        continue
                    ctx = tuple(sorted((c, ctx_map[c.lower()]) for c in schema[t]
                                       if c.lower() in ctx_map and c.lower() != cname.lower()
                                       and (schema[t][c] == "text" and isinstance(ctx_map[c.lower()], str)
                                            or schema[t][c] == "integer" and isinstance(ctx_map[c.lower()], int)))) or None
                    for v in (1234.5678915, 0.1234567, 7.0004999):
                        val = str(v) if kind == "text" else v
                        for cx in ((ctx, None) if ctx else (None,)):
                            if (t, cname, val, cx) in done:
                                continue
                            done.add((t, cname, val, cx))
                            out.append(Target(t, cname, val, "pdiff", context=cx))
    return out[:18]


def discriminator_targets(old_sql: str, new_sql: str, schema: dict, dialect: str | None = None, limit: int = 24) -> list:
    """One-sided rows for a query that reads one table through several filters (`itemid = 226730` feeding h1, `itemid = 226707`
    feeding h2, FULL OUTER JOIN): each equality literal on an integer or text column is planted alone, with a few values for the
    numeric columns the WHERE compares. Needed when the changed part is a projection after an outer join: a row that exists
    on one side only is where COALESCE(h1.x, h1.x) and COALESCE(h1.x, h2.x) differ (mimic-code a817804)."""
    from fixwitness.planner import Target
    import sqlglot
    pairs: list[tuple[str, object]] = []
    cmp_cols: list[str] = []
    for sql in (old_sql, new_sql):
        try:
            tree = sqlglot.parse_one(sql, read=dialect)
        except Exception:
            return []
        for e in tree.find_all(exp.EQ):
            col, lit = (e.left, e.right) if isinstance(e.right, exp.Literal) else (e.right, e.left)
            if isinstance(col, exp.Column) and isinstance(lit, exp.Literal) and lit.this:
                v = str(lit.this) if lit.is_string else None
                if v is None:
                    try:
                        v = int(lit.this)
                    except ValueError:
                        continue
                if (col.name.lower(), v) not in pairs:
                    pairs.append((col.name.lower(), v))
        for e in tree.find_all(exp.GT, exp.GTE, exp.LT, exp.LTE):
            for c in e.find_all(exp.Column):
                if c.name.lower() not in cmp_cols:
                    cmp_cols.append(c.name.lower())
    out = []
    for t, cols in schema.items():
        low = {c.lower(): c for c in cols}
        eq_cols = {c for c, _ in pairs}
        num = [low[c] for c in cmp_cols if c in low and cols[low[c]] in ("integer", "number")]
        if not num:   # the WHERE compares an alias (`height > 120`): feed every measure-like numeric column instead
            num = [c for c in cols if cols[c] in ("integer", "number") and c.lower() not in eq_cols
                   and not c.lower().endswith("id") and not c.lower().endswith("_id")]
        for cname, v in pairs:
            if cname not in low:
                continue
            kind = cols[low[cname]]
            if (kind == "text") != isinstance(v, str) or kind not in ("integer", "text"):
                continue
            for nv in ((None,) if not num else (60, 150, 500)):
                ctx = tuple((c, nv) for c in num if c != low[cname]) if nv is not None else None
                out.append(Target(t, low[cname], v, "pdiff", context=ctx or None))
    return out[:limit]


def pattern_targets(old_sql: str, new_sql: str, schema: dict, dialect: str | None = None, limit: int = 12) -> list:
    """Text for a changed LIKE pattern: `'%foo%bar%'` -> two LIKEs differs only on a value holding bar before foo, which a
    generator that draws short strings never makes. Plants each segment alone, in order, reversed and doubled."""
    from fixwitness.planner import Target
    import sqlglot
    pats: list[tuple[str, str]] = []
    for sql in (old_sql, new_sql):
        try:
            tree = sqlglot.parse_one(sql, read=dialect)
        except Exception:
            return []
        for lk in tree.find_all(exp.Like, exp.ILike):
            col, lit = lk.this, lk.expression
            if isinstance(col, exp.Column) and isinstance(lit, exp.Literal) and lit.is_string:
                pats.append((col.name.lower(), str(lit.this)))
    out, done = [], set()
    for cname, pat in pats:
        segs = [x for x in pat.replace("_", "%").split("%") if x]
        if not segs:
            continue
        vals = [" ".join(segs), " ".join(reversed(segs)), "".join(segs), segs[0], segs[-1], segs[0] + "x"]
        for t, cols in schema.items():
            for c, kind in cols.items():
                if c.lower() != cname or kind != "text":
                    continue
                for v in vals:
                    if (t, c, v) not in done:
                        done.add((t, c, v))
                        out.append(Target(t, c, v, "pdiff"))
    return out[:limit]


def pdiff_targets(
    old_sql: str,
    new_sql: str,
    schema: dict[str, dict[str, str]],
    dialect: str | None = None,
    specs=None,
    per_column: int = 6,
) -> tuple[list, dict]:
    try:
        from fixwitness.planner import Target

        atoms, unresolved = extract_atoms(old_sql, new_sql, schema, dialect=dialect)
        if unresolved and any(u.get("reason") == "parse error" for u in unresolved):
            msg = unresolved[0].get("where", "parse error")
            return [], {
                "error": msg,
                "atoms": 0,
                "columns": 0,
                "targets": 0,
                "unresolved": unresolved,
            }
        from fixwitness import nativeengine
        engine = nativeengine.current()
        try:
            if engine is None:
                import duckdb
        except ImportError:
            return [], {
                "error": "duckdb not installed",
                "atoms": len(atoms),
                "columns": 0,
                "targets": 0,
                "unresolved": unresolved,
            }
        grouped = atoms_by_column(atoms)
        both_cols = [
            (key, catoms)
            for key, catoms in grouped.items()
            if any(a.side == "old" for a in catoms) and any(a.side == "new" for a in catoms)
        ]
        targets = []
        con = duckdb.connect() if engine is None else engine.scratch()
        try:
            # a value per constrained column that keeps both sides' conditions true (co-satisfaction context)
            sat: dict[tuple[str, str], object] = {}
            for (tbl, col), catoms in grouped.items():
                spec = specs.get(tbl, {}).get(col) if specs is not None else None
                ok = satisfying_values(con, catoms[0].kind, catoms, candidates(catoms[0].kind, catoms, spec=spec))
                if ok:
                    sat[(tbl, col)] = ok[0]
            for (tbl, col), catoms in both_cols:
                kind = catoms[0].kind
                spec = None
                if specs is not None:
                    spec = specs.get(tbl, {}).get(col)
                vals = candidates(kind, catoms, spec=spec)
                kept = diff_values(con, kind, catoms, vals)
                if kept is None:
                    unresolved.append({"where": f"{tbl}.{col}", "reason": "evaluation failed"})
                    continue
                if not kept:
                    unresolved.append(
                        {"where": f"{tbl}.{col}", "reason": f"no discriminating value in {len(vals)} candidates"}
                    )
                    continue
                lits = _numeric_literals(catoms)
                if lits and kind in ("integer", "number"):
                    kept = sorted(
                        kept,
                        key=lambda v: min(abs(float(v) - L) for L in lits),
                    )
                ctx = tuple((c2, v2) for (t2, c2), v2 in sat.items() if t2 == tbl and c2 != col)
                for v in kept[:per_column]:
                    targets.append(Target(tbl, col, v, "pdiff", context=ctx or None))
            agg_atoms, agg_unres = aggregate_atoms(old_sql, new_sql, schema, dialect=dialect)
            unresolved.extend(agg_unres)
            agg_groups_map: dict[tuple[str, str, str], list[dict]] = {}
            for aa in agg_atoms:
                # group old and new atoms by column and function only; the op and threshold are what an
                # edit changes, so keying on them never put an old and a new atom in the same group.
                key = (aa["table"], aa["column"], aa["fn"])
                agg_groups_map.setdefault(key, []).append(aa)
            for (tbl, col, fn), aatoms in agg_groups_map.items():
                if not (any(a["side"] == "old" for a in aatoms) and any(a["side"] == "new" for a in aatoms)):
                    continue
                op = next(a["op"] for a in aatoms if a["side"] == "old")
                thr = next(a["threshold"] for a in aatoms if a["side"] == "old")
                kind = "integer" if fn == "count" else schema.get(tbl, {}).get(col, "number")
                g_cands = group_candidates(kind, aatoms)
                kept_g = diff_groups(con, aatoms, g_cands) or []
                for grp in kept_g[:3]:
                    targets.append(Target(tbl, col, grp[0], "pdiff", agg={"fn": fn, "op": op, "threshold": thr}, values=grp))
        finally:
            con.close()
        have = {(t.table, t.column, t.value) for t in targets}
        targets = [t for t in literal_targets(atoms) if (t.table, t.column, t.value) not in have] + targets
        report = {
            "atoms": len(atoms),
            "string_atoms": sum(1 for a in atoms if a.kind == "text"),
            "aggregate_atoms": len(agg_atoms),
            "columns": len(both_cols),
            "targets": len(targets),
            "unresolved": unresolved,
        }
        return targets, report
    except Exception as exc:
        return [], {
            "error": str(exc),
            "atoms": 0,
            "columns": 0,
            "targets": 0,
            "unresolved": [],
        }
