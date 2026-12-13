"""Standalone checks: `fixwitness verify old.sql new.sql` with no dbt project, no schema file and no warehouse.

The input schema is INFERRED from the two queries (tables, columns, column kinds). An inferred schema is a
default, never a proof of the user's real schema, so anything that cannot be inferred with confidence is
reported as UNVERIFIED (exit code 2) and never as a pass:
  - a table that is only read with SELECT * (its columns are unknown),
  - an unqualified column that more than one table could own,
  - no table at all.
A wrong kind guess makes a query fail on the generated inputs, which is also an error verdict, never a pass.
Pass --schema FILE to override the inference.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

_DATE_LIT = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TS_LIT = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}")
_NUMBER_NAME = re.compile(r"(amount|price|total|cost|revenue|rate|balance|fee|tax|discount|sales|score|ratio|pct|percent|weight)", re.I)
_INT_NAME = re.compile(r"(^id$|_id$|^id_|count|qty|quantity|^n$|num)", re.I)
_DATE_NAME = re.compile(r"(date|^day$|_day$)", re.I)
_TS_NAME = re.compile(r"(_at$|timestamp|_ts$|^ts$|datetime)", re.I)
_BOOL_NAME = re.compile(r"(^is_|^has_|flag$|^active$)", re.I)


class InferenceError(Exception):
    """The schema cannot be inferred with confidence: the result is UNVERIFIED, never a pass."""


_SAFE_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_SAFE_VAR_STR = re.compile(r"^[A-Za-z0-9_ .:\-]*$")   # a var() default is pasted as text: no quotes, no SQL punctuation


def _eval_safe_jinja_expr(inner: str) -> str:
    """Render only trivially safe dbt expressions: ref('t'), source('s', 't'), var('k', literal). Never evaluates code."""
    import ast
    nope = f"Jinja expression {{{{ {inner} }}}} cannot be rendered without dbt context"
    try:
        tree = ast.parse(inner, mode="eval").body
    except (SyntaxError, ValueError) as exc:
        raise InferenceError(nope) from exc
    if not isinstance(tree, ast.Call) or not isinstance(tree.func, ast.Name):
        raise InferenceError(nope)

    def strs(n):
        return all(isinstance(a, ast.Constant) and isinstance(a.value, str) for a in tree.args) and len(tree.args) == n

    fn = tree.func.id
    if fn in ("ref", "source"):
        if tree.keywords or not (strs(1) or strs(2) if fn == "ref" else strs(2)):
            raise InferenceError(nope)
        tbl = tree.args[-1].value
        if not _SAFE_IDENT.match(tbl):
            raise InferenceError(f"Jinja {fn} target {tbl!r} is not a simple table name")
        return tbl
    if fn == "var":
        if not tree.args or not (isinstance(tree.args[0], ast.Constant) and isinstance(tree.args[0].value, str)):
            raise InferenceError(nope)
        if len(tree.args) == 2 and not tree.keywords:
            node = tree.args[1]
        elif len(tree.args) == 1 and len(tree.keywords) == 1 and tree.keywords[0].arg == "default":
            node = tree.keywords[0].value
        else:
            raise InferenceError(f"Jinja expression {{{{ {inner} }}}} has no default value")
        try:
            val = ast.literal_eval(node)
        except (ValueError, TypeError, SyntaxError) as exc:
            raise InferenceError(f"Jinja expression {{{{ {inner} }}}} default is not a literal") from exc
        if val is None:
            return "NULL"
        if isinstance(val, bool):
            return "TRUE" if val else "FALSE"
        if isinstance(val, (int, float)) and val == val and val not in (float("inf"), float("-inf")):
            return repr(val)
        if isinstance(val, str) and _SAFE_VAR_STR.match(val):
            return val
        raise InferenceError(f"Jinja expression {{{{ {inner} }}}} default cannot be rendered safely")
    raise InferenceError(nope)


def _render_jinja(text: str) -> str:
    """Render safe dbt constructs and comments; any control flow or other expression is refused (InferenceError)."""
    if "{{" not in text and "{%" not in text and "{#" not in text:
        return text
    out: list = []
    pos = 0
    while pos < len(text):
        found = [(i, t) for i, t in ((text.find(t, pos), t) for t in ("{#", "{%", "{{")) if i != -1]
        if not found:
            out.append(text[pos:])
            break
        idx, tok = min(found)
        out.append(text[pos:idx])
        if tok == "{#":
            end = text.find("#}", idx + 2)
            if end == -1:
                raise InferenceError("unclosed Jinja comment {# ... #}")
            out.append(" ")
            pos = end + 2
        elif tok == "{%":
            raise InferenceError("Jinja control flow or tag ({% ... %}) cannot be rendered without dbt context")
        else:
            end = text.find("}}", idx + 2)
            if end == -1:
                raise InferenceError("unclosed Jinja expression {{ ... }}")
            out.append(_eval_safe_jinja_expr(text[idx + 2:end].strip().strip("-").strip()))
            pos = end + 2
    return "".join(out)


@dataclass
class _Facts:
    votes: dict = field(default_factory=dict)   # (table, column) -> {kind: weight}
    links: list = field(default_factory=list)   # ((table, col), (table, col)) must share a kind
    star: set = field(default_factory=set)       # tables read with SELECT *
    tables: set = field(default_factory=set)
    problems: list = field(default_factory=list)
    scopes: list = field(default_factory=list)
    sourceless: list = field(default_factory=list)   # columns whose scope has no source at all (only used for table-less queries)
    params: set = field(default_factory=set)     # function parameters in scope: not columns

    def vote(self, key, kind, weight=1):
        self.votes.setdefault(key, {}).setdefault(kind, 0)
        self.votes[key][kind] += weight


def _col_text(col) -> str:
    """A column as SQL text for a message: without the SQL comment sqlglot attaches to the node."""
    c = col.copy()
    for n in c.walk():
        n = n[0] if isinstance(n, tuple) else n
        n.comments = None
    return c.sql()


def _lit_kind(node):
    """Kind a literal-like expression implies, or None."""
    from sqlglot import exp
    while isinstance(node, (exp.Paren, exp.Neg)):
        node = node.this
    if isinstance(node, exp.Literal):
        if node.is_string:
            if _DATE_LIT.match(node.this):
                return "date"
            return "timestamp" if _TS_LIT.match(node.this) else "text"
        return "number" if "." in node.this or "e" in node.this.lower() else "numeric"
    if isinstance(node, exp.Cast):
        t = node.args.get("to")
        s = t.sql().upper() if t is not None else ""
        if s.startswith("DATE"):
            return "date" if s == "DATE" else "timestamp"
        if s.startswith("TIMESTAMP"):
            return "timestamp"
        if s.startswith(("INT", "BIGINT", "SMALLINT")):
            return "numeric"
        if s.startswith(("DECIMAL", "NUMERIC", "DOUBLE", "FLOAT", "REAL")):
            return "number"
        if s.startswith(("VARCHAR", "TEXT", "CHAR", "STRING")):
            return "text"
    if isinstance(node, (exp.CurrentDate,)):
        return "date"
    if isinstance(node, (exp.CurrentTimestamp,)):
        return "timestamp"
    if isinstance(node, exp.Boolean):
        return "boolean"
    return None


def _resolve(col, scope, facts: _Facts, depth: int = 0):
    """[(table, column)] the column reads, tracing through CTEs and derived tables; records problems."""
    from sqlglot import exp
    if depth > 8:
        return []
    srcs = scope.sources
    if col.table:
        sc = scope
        while sc is not None and col.table not in sc.sources:   # correlated subquery: the alias lives in an outer scope
            sc = sc.parent
        src = sc.sources.get(col.table) if sc is not None else None
        if src is None:
            facts.problems.append(f"column {_col_text(col)} names an unknown table alias")
            return []
        cands = [(col.table, src)]
    else:
        # only sources the SELECT reads: `sources` also lists CTEs that are merely defined in its WITH
        cands = [(n, src) for n, (_, src) in scope.selected_sources.items()]
    if cands and not col.table and (len(cands) > 1 or col.name in facts.params):
        owners = _possible_owners(col.name, cands, scope)
        if owners is None:
            facts.problems.append(f"column {col.name} is not qualified and more than one table is in scope")
            return []
        if not owners:
            if col.name in facts.params:
                return []   # a function parameter, not a column
            facts.problems.append(f"column {col.name} is not qualified and no table in scope shows it")
            return []
        if len(owners) > 1:   # a name shared through USING (...) exists on both sides of that join
            keys = []
            for o in owners:
                keys.append(_resolve_in(col, o, scope, facts, depth))
            for a, b in zip(keys, keys[1:]):
                facts.links.extend((x, y) for x in a[:1] for y in b[:1])
            return [k for ks in keys for k in ks]
        cands = owners
    elif not cands and not col.table and col.name in facts.params:
        return []
    if not cands:
        facts.sourceless.append(_col_text(col))
        return []
    return _resolve_in(col, cands[0], scope, facts, depth) if cands else []


def _resolve_in(col, cand, scope, facts: _Facts, depth: int):
    from sqlglot import exp
    n, s = cand
    if isinstance(s, exp.Table):
        facts.tables.add(s.name)
        return [(s.name, col.name)]
    # derived table / CTE: follow the projection of that name, or pass through SELECT *
    sel = s.expression
    if isinstance(sel, exp.Unnest):
        # UNNEST(arr) AS x: x is an element of the array column(s), which are resolved on their own
        if col.name.lower() in (_unnest_names(sel) or ()):
            return []
        facts.problems.append(f"column {col.name} not found in unnest {n}")
        return []
    while isinstance(sel, exp.Subquery):
        sel = sel.this
    if isinstance(sel, exp.SetOperation):
        branches = _branch_scopes(s)
        if not branches:
            facts.problems.append(f"column {col.name} not found in set operation {n}")
            return []
        keys = [_resolve_in(col, (n, b), b, facts, depth + 1) for b in branches]
        for a, b in zip(keys, keys[1:]):
            facts.links.extend((x, y) for x in a[:1] for y in b[:1])   # branches line up by position: same kind
        return [k for ks in keys for k in ks]
    alias_cols = _alias_columns(s)
    if alias_cols is not None:
        for idx, ac in enumerate(alias_cols):
            if ac.lower() == col.name.lower() and idx < len(getattr(sel, "expressions", [])):
                res = []
                for c in [c for c in sel.expressions[idx].find_all(exp.Column) if c.parent is not None]:
                    res += _resolve(c, s, facts, depth + 1)
                return res
        facts.problems.append(f"column {col.name} not found in derived table {n}")
        return []
    # Check explicit projections before SELECT * so window/computed aliases (e.g. `SELECT *, ROW_NUMBER() ... AS rn`)
    # resolve to their own expressions rather than being misattributed to the underlying table (dev-set fix: P-B11).
    has_star = False
    for proj in getattr(sel, "expressions", []):
        if isinstance(proj, exp.Star):
            has_star = True
            continue
        if proj.alias_or_name == col.name:
            inner = [c for c in proj.find_all(exp.Column) if c.parent is not None]
            res = []
            for c in inner:
                res += _resolve(c, s, facts, depth + 1)
            return res
    if has_star:
        return _resolve(exp.column(col.name), s, facts, depth + 1)
    facts.problems.append(f"column {col.name} not found in derived table {n}")
    return []


def _unnest_names(u):
    """Column names an UNNEST with an explicit alias exposes, or None when unknown (no alias: struct fields)."""
    from sqlglot import exp
    alias = u.args.get("alias")
    cols = [c.name for c in (alias.columns if alias is not None else [])]
    if not cols:
        return None
    off = u.args.get("offset")
    if off:
        cols.append(off.name if isinstance(off, exp.Identifier) else "offset")
    return {c.lower() for c in cols}


def _branch_scopes(scope) -> list:
    """Scopes of the branches of a set operation (`union_scopes` in older sqlglot, `set_operation_scopes` in newer)."""
    return list(getattr(scope, "set_operation_scopes", None) or getattr(scope, "union_scopes", None) or [])


def _alias_columns(scope):
    """Explicit column list on a CTE or derived table (`WITH c(a, b) AS (...)`), else None."""
    parent = getattr(scope.expression, "parent", None)
    alias = parent.args.get("alias") if parent is not None else None
    cols = [c.name for c in (alias.columns if alias is not None else [])]
    return cols or None


def _known_projection(scope):
    """Lower-cased output names of a derived table whose projection list is fully known, else None."""
    from sqlglot import exp
    alias_cols = _alias_columns(scope)
    if alias_cols is not None:
        return {c.lower() for c in alias_cols}
    sel = scope.expression
    while isinstance(sel, exp.Subquery):
        sel = sel.this
    if isinstance(sel, exp.Unnest):
        return _unnest_names(sel)
    if isinstance(sel, exp.SetOperation):   # UNION etc: the names are those of the branches, when all are known
        branches = _branch_scopes(scope)
        knowns = [_known_projection(b) for b in branches]
        if not branches or any(k is None for k in knowns):
            return None
        return set().union(*knowns)
    if not isinstance(sel, exp.Select):
        return None
    names = set()
    for proj in sel.expressions:
        if any(not isinstance(x.parent, exp.Count) for x in proj.find_all(exp.Star)):
            return None   # *, t.*, x[0].*, * EXCEPT (...): the names are not known
        names.add(proj.alias_or_name.lower())
    return names


def _join_on_owner(name: str, maybe: list, joins: list):
    """`JOIN t ON <unqualified name> = x.col` where x is another source: the unqualified name is t's (valid SQL has no
    ambiguous names, and the qualified side is not t). Returns [(alias, src)] only when exactly one join decides it."""
    from sqlglot import exp
    low = name.lower()
    by_alias = {n.lower(): (n, src) for n, src in maybe}
    matches = []
    for j in joins:
        on = j.args.get("on")
        ja = j.this.alias_or_name if j.this is not None else None
        if on is None or not ja or ja.lower() not in by_alias:
            continue
        stack = [on]
        while stack:
            cur = stack.pop()
            if isinstance(cur, exp.Paren):
                stack.append(cur.this)
            elif isinstance(cur, exp.And):
                stack.extend([cur.this, cur.expression])
            elif isinstance(cur, exp.EQ):
                for lhs, rhs in ((cur.this, cur.expression), (cur.expression, cur.this)):
                    if (isinstance(lhs, exp.Column) and not lhs.table and lhs.name.lower() == low
                            and isinstance(rhs, exp.Column) and rhs.table and rhs.table.lower() != ja.lower()):
                        matches.append(by_alias[ja.lower()])
    unique = list(dict.fromkeys(matches))
    return unique if len(unique) == 1 else None


def _possible_owners(name, cands, scope):
    """The sources that own the unqualified `name`, or None when that cannot be decided.

    A source is excluded only when provable: a CTE / derived table with a fully known projection list that lacks the
    name, or an UNNEST with an explicit alias (it exposes only that alias). A physical table, SELECT *, a set
    operation or an UNNEST without alias could own anything. A source that provably shows the name owns it: valid SQL
    cannot have an unqualified name that two sources own (except through USING, handled by the caller)."""
    from sqlglot import exp
    low = name.lower()
    shows, maybe = [], []
    for n, src in cands:
        if isinstance(src, exp.Table):
            maybe.append((n, src))
            continue
        known = _known_projection(src)
        if known is None:
            maybe.append((n, src))
        elif low in known:
            shows.append((n, src))
    sel = scope.expression
    joins = sel.args.get("joins") or [] if isinstance(sel, exp.Select) else []
    if any(j.args.get("method") for j in joins):   # NATURAL JOIN: names merge implicitly
        return None
    if low in {u.lower() for u in _using_names(joins)}:
        # a USING column exists on both sides of that join; only the simple two-source join is decided
        frm = sel.args.get("from_") or sel.args.get("from")   # the key is "from_" in recent sqlglot
        left = frm.this.alias_or_name if frm is not None else None
        j = joins[0] if len(joins) == 1 else None
        if j is not None and len(cands) == 2 and {n for n, _ in cands} == {left, j.this.alias_or_name}:
            return list(cands)
        return None
    if len(shows) == 1:
        return shows
    if len(shows) > 1 or len(maybe) > 1:
        if not shows:
            by_on = _join_on_owner(name, maybe, joins)
            if by_on is not None:
                return by_on
        return None
    return maybe


def _using_names(joins):
    return [u.name for j in joins for u in (j.args.get("using") or [])]


def _projection_names(scope) -> set:
    from sqlglot import exp
    names = set()
    for proj in getattr(scope.expression, "expressions", []):
        if isinstance(proj, exp.Star):
            return {"*"}  # unknown: handled by the caller as "could be anything"
        names.add(proj.alias_or_name)
    return names


def _names(node):
    return {n.name for n in node.find_all(__import__("sqlglot").exp.Column)}


def _collect(tree, facts: _Facts):
    from sqlglot import exp
    from sqlglot.optimizer.scope import build_scope
    facts.params = set()
    if isinstance(tree, exp.Create) and isinstance(tree.this, exp.UserDefinedFunction):
        facts.params = {p.name for p in tree.this.expressions if isinstance(p, exp.ColumnDef)}
    root = build_scope(tree)
    if root is None:
        return
    facts.scopes.extend(root.traverse())
    for scope in root.traverse():
        # SELECT * (or t.*) over a physical table: columns unknown
        for star in scope.expression.find_all(exp.Star) if isinstance(scope.expression, exp.Select) else []:
            if star.find_ancestor(exp.Select) is not scope.expression or isinstance(star.parent, exp.Count):
                continue
            tbls = [s for s in scope.sources.values() if isinstance(s, exp.Table)]
            for t in tbls:
                facts.tables.add(t.name)
                facts.star.add(t.name)
        for col in scope.columns:
            keys = _resolve(col, scope, facts)
            for key in keys:
                facts.tables.add(key[0])
                facts.votes.setdefault(key, {})
                _evidence(col, key, scope, facts)


def _evidence(col, key, scope, facts: _Facts):
    from sqlglot import exp
    p = col.parent
    while isinstance(p, exp.Paren):
        col, p = p, p.parent
    if isinstance(p, (exp.Sum, exp.Avg, exp.Stddev, exp.Variance)):
        facts.vote(key, "number", 3)
    elif isinstance(p, (exp.Lower, exp.Upper, exp.Trim, exp.Length, exp.Substring, exp.Concat, exp.Like, exp.ILike)):
        facts.vote(key, "text", 3)
    elif isinstance(p, (exp.Add, exp.Sub, exp.Mul, exp.Div, exp.Mod)):
        other = p.expression if p.this is col else p.this
        k = _lit_kind(other)
        facts.vote(key, "number" if k in (None, "numeric", "number") else k, 2)
    elif isinstance(p, (exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE)):
        other = p.expression if p.this is col else p.this
        _vs(other, key, scope, facts)
    elif isinstance(p, exp.Between):
        for o in (p.args.get("low"), p.args.get("high")):
            _vs(o, key, scope, facts)
    elif isinstance(p, exp.In):
        for e in p.expressions:
            _vs(e, key, scope, facts)
        q = p.args.get("query")
        if q is not None:
            from sqlglot.optimizer.scope import build_scope
            sub = build_scope(q.this if isinstance(q, exp.Subquery) else q)
            if sub is not None and sub.expression.expressions:
                for c in sub.expression.expressions[0].find_all(exp.Column):
                    for k2 in _resolve(c, sub, facts):
                        facts.links.append((key, k2))
    elif isinstance(p, exp.Coalesce):
        for a in [p.this, *p.expressions]:
            if a is not col:
                _vs(a, key, scope, facts)
        # the coalesce itself compared with a literal, handled by its own parent
        gp = p.parent
        if isinstance(gp, (exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE)):
            _vs(gp.expression if gp.this is p else gp.this, key, scope, facts)
    elif isinstance(p, (exp.Extract, exp.DateTrunc, exp.Year, exp.Month, exp.Day)) or type(p).__name__ in ("Hour", "Minute", "Second"):
        # Sub-day EXTRACT / DATE_TRUNC proves timestamp even if another expression casts to DATE (dev-set fix: P-B15).
        if _is_subday_temporal(p):
            facts.vote(key, "timestamp", 5)
        else:
            facts.vote(key, "date", 3)
    elif isinstance(p, exp.Case):
        pass


_SUBDAY_UNITS = {"HOUR", "MINUTE", "SECOND", "MILLISECOND", "MICROSECOND", "NANOSECOND", "EPOCH", "TIMEZONE", "TIMEZONE_HOUR", "TIMEZONE_MINUTE"}


def _is_subday_temporal(node) -> bool:
    from sqlglot import exp
    if type(node).__name__ in ("Hour", "Minute", "Second"):
        return True
    unit = node.args.get("unit") if isinstance(node, exp.DateTrunc) else node.this
    uname = (unit.this if isinstance(unit, exp.Literal) else getattr(unit, "name", "") or "").upper()
    return uname in _SUBDAY_UNITS


def _vs(other, key, scope, facts: _Facts):
    """`other` is compared with (or combined with) the column `key`."""
    from sqlglot import exp
    if other is None:
        return
    k = _lit_kind(other)
    if k:
        facts.vote(key, k, 5 if k == "timestamp" else 3)
        return
    if isinstance(other, exp.Column):
        # a correlated column is listed by the outer scope too: take the scope that owns its alias
        for sc in [scope, *facts.scopes]:
            quiet = _Facts()
            quiet.params = facts.params
            keys = _resolve(other, sc, quiet)
            if not quiet.problems:
                facts.links.extend((key, k2) for k2 in keys)
                return
        facts.problems.append(f"column {other.sql()} could not be resolved")
    # subqueries and expressions: no evidence either way


def _decide(name: str, votes: dict) -> str:
    """Pick a column kind from the votes; names only break ties and fill gaps."""
    v = dict(votes)
    num = v.pop("numeric", 0)
    if num:
        v["number" if (_NUMBER_NAME.search(name) and not _INT_NAME.search(name)) else "integer"] = \
            v.get("number" if _NUMBER_NAME.search(name) else "integer", 0) + num
    if v:
        best = max(v.values())
        winners = [k for k, w in v.items() if w == best]
        if len(winners) == 1:
            return winners[0]
        for pref in ("date", "timestamp", "number", "integer", "text"):
            if pref in winners:
                return pref
    if _TS_NAME.search(name):
        return "timestamp"
    if _DATE_NAME.search(name):
        return "date"
    if _BOOL_NAME.search(name):
        return "boolean"
    if _INT_NAME.search(name):
        return "integer"
    if _NUMBER_NAME.search(name):
        return "number"
    return "text"


_NONDETERMINISTIC_NAMES = {"random", "rand", "uuid", "gen_random_uuid", "generate_uuid", "now", "current_date", "current_time",
                           "current_timestamp", "current_datetime", "localtimestamp", "today", "getdate", "sysdate"}


def _tableless_problem(trees: list, facts: _Facts) -> str:
    """Why a query with no table cannot simply be run with no inputs ('' when it can). A table-less query is a
    pure expression: it is run once. Anything that is not provably that (a table we did not see, a column
    with no source, a clock or a random function, a statement that is not a query) is refused."""
    from sqlglot import exp
    if not trees:
        return "no statement"
    for tree in trees:
        if not isinstance(tree, exp.Query):
            return f"{type(tree).__name__.upper()} statement is not a query"
        ctes = {c.alias for c in tree.find_all(exp.CTE)}
        for t in tree.find_all(exp.Table):
            if t.db or t.catalog or not t.name or t.name not in ctes:
                return f"it names {t.sql()}, which is not a CTE"
        for node in tree.walk():
            node = node[0] if isinstance(node, tuple) else node
            names = [type(node).__name__.lower()]
            if isinstance(node, exp.Anonymous):
                names.append(str(node.name).lower())
            if isinstance(node, (exp.Rand, exp.Uuid, exp.CurrentDate, exp.CurrentTimestamp, exp.CurrentTime)) or \
                    (isinstance(node, exp.Anonymous) and names[-1] in _NONDETERMINISTIC_NAMES):
                return f"{node.sql()} is not deterministic"
    if facts.sourceless:
        return "column " + ", ".join(dict.fromkeys(facts.sourceless)) + " has no source"
    return ""


def infer_sql_schema(*sqls: str, dialect: str | None = None, declared: dict | None = None) -> tuple[dict, list]:
    """({table: {column: kind}}, notes). Raises InferenceError when the schema cannot be inferred with confidence.
    `declared` ({table: {column: kind}}) pins tables whose columns are KNOWN (function parameters with their declared
    types): those kinds are never inferred, and a query reading another column of such a table is refused."""
    try:
        import sqlglot
    except ImportError as exc:
        raise InferenceError("inferring a schema needs sqlglot (pip install sqlglot), or pass --schema FILE") from exc
    sqls = tuple(_render_jinja(x) for x in sqls)
    facts = _Facts()
    facts.tables.update(declared or {})
    all_trees: list = []
    for sql in sqls:
        try:
            trees = [t for t in sqlglot.parse(sql, read=dialect) if t is not None]
        except Exception as exc:
            raise InferenceError(f"could not read the SQL: {exc}") from exc
        for tree in trees:
            _collect(tree, facts)
        all_trees.extend(trees)
    if facts.problems:
        raise InferenceError("; ".join(dict.fromkeys(facts.problems)) + ". Pass --schema FILE (CREATE TABLE statements).")
    if not facts.tables:
        why = _tableless_problem(all_trees, facts)
        if why:
            raise InferenceError(f"no table is read by the SQL and it cannot be run on its own ({why}). Pass --schema FILE.")
        return {}, ["the SQL reads no table: it was run once with no inputs"]
    # union-find over linked columns (join keys, IN subqueries) so both sides get one kind
    parent: dict = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for a, b in facts.links:
        parent[find(a)] = find(b)
    groups: dict = {}
    for key in set(facts.votes) | {x for l in facts.links for x in l}:
        groups.setdefault(find(key), []).append(key)
    kind_of = {}
    for members in groups.values():
        votes: dict = {}
        for m in members:
            for k, w in facts.votes.get(m, {}).items():
                votes[k] = votes.get(k, 0) + w
        # name hints from every member decide ties and gaps (e.g. orders.customer_id = customers.id)
        kind = _decide(max((m[1] for m in members), key=lambda n: bool(_INT_NAME.search(n) or _DATE_NAME.search(n))), votes)
        for m in members:
            kind_of[m] = kind
    schema: dict = {}
    for (t, c) in set(facts.votes) | set(kind_of):
        schema.setdefault(t, {})[c] = kind_of.get((t, c)) or _decide(c, facts.votes.get((t, c), {}))
    for t, cols in (declared or {}).items():
        extra = sorted(set(schema.get(t, {})) - set(cols))
        if extra:
            raise InferenceError(f"the function body reads {', '.join(extra)}, which is not a declared parameter")
        schema[t] = dict(cols)   # declared types only: never an inferred or guessed kind
    bare = sorted(t for t in facts.tables if not schema.get(t))
    if bare:
        raise InferenceError(f"table(s) {', '.join(bare)} are read only with SELECT * or without named columns, "
                             "so their columns cannot be inferred. Pass --schema FILE (CREATE TABLE statements).")
    notes = [f"schema INFERRED from the SQL (not from your real tables): "
             + "; ".join(f"{t}({', '.join(f'{c} {k}' for c, k in sorted(cols.items()))})" for t, cols in sorted(schema.items()))]
    starred = sorted(facts.star)
    if starred:
        notes.append(f"SELECT * on {', '.join(starred)}: only the columns the queries name are generated")
    return schema, notes


# ---------------------------------------------------------------- files that are not a plain query
#
# A file given to `verify` is one of: a query (the normal case), ONE scalar SQL function definition
# (`CREATE FUNCTION f(p T, ...) AS (expr)`, optionally followed by test SELECTs that call it), or something that
# has no result to compare (DDL, ALTER, INSERT, SET, a script of several statements, an empty file).

_UDF_TABLE = "fw_udf_args"
_UDF_RESULT = "udf_result"


class NotAQuery(Exception):
    """The file holds no query to compare (DDL, ALTER, a script...): nothing is run and no verdict is given."""


class NotComparable(Exception):
    """A function definition that cannot be compared (changed signature, a type or body kind we cannot run): no verdict."""


def _param_kind(dtype) -> str | None:
    """The generator kind of a DECLARED parameter type, or None when the type has no kind (never guessed)."""
    from sqlglot import exp
    T = exp.DataType.Type
    if not isinstance(dtype, exp.DataType) or dtype.args.get("nested") or dtype.args.get("expressions") and \
            dtype.this in (getattr(T, n, None) for n in ("ARRAY", "STRUCT", "MAP", "OBJECT")):
        return None
    table = {
        "integer": ("TINYINT", "SMALLINT", "INT", "BIGINT", "MEDIUMINT"),
        "number": ("FLOAT", "DOUBLE", "DECIMAL", "BIGDECIMAL", "REAL"),
        "text": ("TEXT", "VARCHAR", "CHAR", "NVARCHAR", "NCHAR"),
        "boolean": ("BOOLEAN",),
        "date": ("DATE",),
        "timestamp": ("TIMESTAMP", "DATETIME"),
    }
    for kind, names in table.items():
        if any(dtype.this == getattr(T, n, object()) for n in names):
            return kind
    return None


def _reads_no_table(stmt) -> bool:
    from sqlglot import exp
    ctes = {c.alias for c in stmt.find_all(exp.CTE)}
    return all(not t.db and not t.catalog and t.name in ctes for t in stmt.find_all(exp.Table))


def _calls(stmt, fname: str) -> bool:
    """The statement calls a function named `fname` (the last part of a qualified name; a column of that name is not a call)."""
    from sqlglot import exp
    return any(str(n.name).lower() == fname for n in stmt.find_all(exp.Anonymous))


def _classify(text: str, dialect: str | None):
    """('query', None) | ('udf', info) | raises NotAQuery or NotComparable. A file that cannot be parsed is a 'query' here so the
    normal path reports the parse error."""
    try:
        import sqlglot
        from sqlglot import exp
        stmts = [t for t in sqlglot.parse(text, read=dialect) if t is not None]
    except Exception:
        return "query", None
    if not stmts:
        raise NotAQuery("the file has no statement")
    funcs = [t for t in stmts if isinstance(t, exp.Create) and str(t.args.get("kind") or "").upper() == "FUNCTION"]
    if not funcs:
        if any(t.find(exp.Query) is not None for t in stmts):
            return "query", None      # unchanged behaviour: a query, or a statement that wraps one
        kinds = ", ".join(dict.fromkeys(
            (type(t).__name__.upper() + (" " + str(t.args["kind"]).upper() if t.args.get("kind") else "")) for t in stmts))
        raise NotAQuery(f"the file holds only {kinds}, which has no result to compare")
    if len(funcs) > 1:
        raise NotComparable(f"the file defines {len(funcs)} functions; one function per file can be compared")
    fn = funcs[0]
    if len(stmts) > 1 and fn.args.get("properties") and fn.args["properties"].find(exp.TemporaryProperty):
        # CREATE TEMP FUNCTION f ...; SELECT ... f(...) is a QUERY that uses a helper: the SELECT is the thing to compare
        return "query", None
    udf = fn.this
    if not isinstance(udf, exp.UserDefinedFunction) or not isinstance(udf.this, exp.Table):
        raise NotComparable("the function definition could not be read")
    fname = udf.this.name.lower()
    props = fn.args.get("properties")
    returns, lang = None, None
    for pr in (props.expressions if props else []):
        if isinstance(pr, exp.ReturnsProperty):
            returns = pr.args.get("this") or pr
            if pr.args.get("is_table") or pr.args.get("table") or isinstance(returns, exp.Schema):
                raise NotComparable("a table function returns rows; only scalar functions can be compared")
        elif isinstance(pr, exp.LanguageProperty) and str(pr.this.name if hasattr(pr.this, "name") else pr.this).lower() != "sql":
            raise NotComparable(f"function language {pr.this.name if hasattr(pr.this, 'name') else pr.this}: only SQL function bodies can be run")
    for other in stmts:
        if other is fn:
            continue
        if isinstance(other, exp.Query) and _calls(other, fname) and _reads_no_table(other):
            continue   # a test call (`SELECT assert.equals(.., f(..))`, bigquery-etl style): reads no table, calls f; not part of the definition
        raise NotComparable(f"the file also holds a {type(other).__name__.upper()} statement that is not a table-less test call of "
                            f"{fname}; a script cannot be compared as one function")
    body = fn.expression
    if isinstance(body, exp.Paren):
        inner = body.this
    elif isinstance(body, exp.Subquery) and isinstance(body.this, exp.Subquery):
        inner = body.this              # AS ((SELECT ...)): a scalar subquery
    else:
        raise NotComparable("the function body is not a parenthesised SQL expression (a table function, a script or another "
                        "language cannot be told apart from a scalar function)")
    params, seen = [], set()
    for cd in udf.expressions:
        if not isinstance(cd, exp.ColumnDef) or cd.args.get("kind") is None:
            raise NotComparable("a parameter has no declared type")
        pname = cd.name
        kind = _param_kind(cd.args["kind"])
        if kind is None:
            raise NotComparable(f"parameter {pname} has declared type {cd.args['kind'].sql(dialect=dialect)}, which has no "
                            "input generator (only scalar string, number, date, timestamp and boolean types are supported)")
        if pname.lower() in seen:
            raise NotComparable(f"parameter {pname} is declared twice")
        seen.add(pname.lower())
        params.append((pname, kind, cd.args["kind"].sql(dialect=dialect)))
    ntests = len(stmts) - 1
    return "udf", {"name": udf.this.sql(dialect=dialect).lower(), "params": params, "inner": inner, "tests": ntests,
                   "returns": returns.sql(dialect=dialect) if returns is not None else None}


def _udf_query(info: dict, dialect: str | None) -> str:
    from sqlglot import exp
    inner = info["inner"].copy()
    if isinstance(inner, exp.Query) and not isinstance(inner, exp.Subquery):
        inner = exp.Subquery(this=inner)
    sel = exp.select(exp.alias_(inner, _UDF_RESULT))
    if info["params"]:
        sel = sel.from_(_UDF_TABLE)
    return sel.sql(dialect=dialect)


def _prepare(old_text: str, new_text: str, dialect: str | None):
    """None for ordinary queries; otherwise (old_query, new_query, pinned_schema, notes, udf_info).
    Raises NotAQuery or NotComparable."""
    (ko, io), (kn, i_n) = _classify(old_text, dialect), _classify(new_text, dialect)
    if ko == kn == "query":
        return None
    if ko != kn:
        raise NotAQuery(f"old is {'a function definition' if ko == 'udf' else 'a query'} and new is "
                        f"{'a function definition' if kn == 'udf' else 'a query'}: they cannot be compared with each other")
    sig = lambda i: (i["name"], [(n.lower(), t) for n, _, t in i["params"]], i["returns"])
    if sig(io) != sig(i_n):
        raise NotComparable(f"the function signature changed (old {io['name']}({', '.join(f'{n} {t}' for n, _, t in io['params'])}) "
                                f"returns {io['returns']}; new {i_n['name']}({', '.join(f'{n} {t}' for n, _, t in i_n['params'])}) "
                                f"returns {i_n['returns']}): a changed interface is not an equivalent-behaviour question")
    pinned = {_UDF_TABLE: {n: k for n, k, _ in io["params"]}} if io["params"] else {}
    notes = [f"the files define the SQL function {io['name']}; its body was compared as `SELECT <body> AS {_UDF_RESULT}`"
             + (f" over one input row per generated parameter set (parameter types are the DECLARED ones: "
                + ", ".join(f"{n} {t}" for n, _, t in io["params"]) + ")" if io["params"] else " with no parameters")]
    if io["tests"] or i_n["tests"]:
        notes.append(f"{io['tests']} old / {i_n['tests']} new test statement(s) that call the function are neither run nor "
                     "compared: only the function definitions are")
    return _udf_query(io, dialect), _udf_query(i_n, dialect), pinned, notes, io


# ---------------------------------------------------------------- CREATE/INSERT ... SELECT, time-travel clauses, same-name tables
#
# Applied to ordinary queries only (not function definitions). A side that needs none of the three rewrites keeps its
# text exactly as given. A rewritten side is the SELECT part regenerated by sqlglot in the file's own dialect.

CTAS_NOTE = "compared the SELECT of the CREATE/INSERT; the target table and its column order were not compared"


def _query_of(tree):
    """(query, target_sql) for a lone CREATE [TEMP|OR REPLACE] TABLE/VIEW ... AS SELECT or INSERT ... SELECT, else None."""
    from sqlglot import exp
    if isinstance(tree, exp.Create):
        if str(tree.args.get("kind") or "").upper() not in ("TABLE", "VIEW"):
            return None
    elif not isinstance(tree, exp.Insert):
        return None
    q = tree.args.get("expression")
    if not isinstance(q, exp.Query):
        return None
    q = q.copy()
    w = tree.args.get("with_")
    if w is not None:
        if q.args.get("with_") is not None:
            return None
        q.set("with_", w.copy())
    return q, tree.this.sql() if tree.this is not None else ""


def _table_key(tbl) -> str:
    return "__".join(p for p in (tbl.catalog, tbl.db, tbl.name) if p).lower()


def _normalize_queries(old_text: str, new_text: str, dialect: str | None):
    """(old_text, new_text, notes, unsure_reason). unsure_reason is a plain sentence when the pair cannot be compared as written."""
    try:
        import sqlglot
        from sqlglot import exp
        sides = []
        for text in (old_text, new_text):
            trees = [t for t in sqlglot.parse(text, read=dialect) if t is not None]
            sides.append(trees[0] if len(trees) == 1 else None)
    except Exception:
        return old_text, new_text, [], None
    if None in sides:
        return old_text, new_text, [], None
    notes: list = []
    changed = [False, False]
    # 1. CREATE/INSERT ... SELECT: the SELECT is what is compared
    targets = []
    for i, tree in enumerate(sides):
        got = _query_of(tree)
        if got:
            sides[i], target = got
            changed[i] = True
            targets.append(target)
    if any(changed):
        notes.append(CTAS_NOTE)
        if len(targets) == 2 and targets[0] != targets[1]:
            notes.append(f"the target names differ (old {targets[0]}, new {targets[1]}); they were not compared")
        elif len(targets) == 1:
            notes.append("one file is a CREATE/INSERT and the other a plain SELECT: the SELECTs were compared")
    # 2. time-travel clauses: dropped only when identical on both sides, table by table
    versions = []
    for tree in sides:
        ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
        per: dict = {}
        for tbl in tree.find_all(exp.Table):
            if tbl.name.lower() in ctes and not (tbl.db or tbl.catalog):
                continue
            ver = tbl.args.get("version")
            per.setdefault(_table_key(tbl), []).append(ver.sql(dialect=dialect) if ver is not None else None)
        versions.append(per)
    keys = {k for per in versions for k, v in per.items() if any(x is not None for x in v)}
    for k in sorted(keys):
        o, n = sorted(map(str, versions[0].get(k, []))), sorted(map(str, versions[1].get(k, [])))
        if o != n or len({*versions[0][k]}) != 1:
            return old_text, new_text, [], ("time-travel clause differs between old and new, or the table is read both with and "
                                           f"without it or at two points in time ({k}): not comparable")
    if keys:
        for i, tree in enumerate(sides):
            for tbl in tree.find_all(exp.Table):
                if tbl.args.get("version") is not None:
                    tbl.set("version", None)
                    changed[i] = True
        notes.append("time-travel clause on " + ", ".join(sorted(keys)) + " was ignored identically on both sides: the input table is a plain table")
    # 3. one bare table name under several project/dataset paths: keep them apart by their full path
    paths: dict = {}
    for i, tree in enumerate(sides):
        ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
        for tbl in tree.find_all(exp.Table):
            if tbl.name.lower() in ctes and not (tbl.db or tbl.catalog):
                continue
            paths.setdefault(tbl.name.lower(), set()).add(_table_key(tbl))
    clash = sorted(n for n, ps in paths.items() if len(ps) > 1)
    if clash:
        bare = [n for n in clash if n in paths[n]]
        if bare:
            return old_text, new_text, [], (f"table {bare[0]} is read both unqualified and with a project or dataset path: "
                                           "cannot tell whether they are the same table")
        for i, tree in enumerate(sides):
            for tbl in tree.find_all(exp.Table):
                if tbl.name.lower() in clash:
                    tbl.set("this", exp.to_identifier(_table_key(tbl)))
                    tbl.set("db", None)
                    tbl.set("catalog", None)
                    changed[i] = True
        notes.append("tables named " + ", ".join(clash) + " under different project/dataset paths are kept apart (one table per full path)")
    if not any(changed):
        return old_text, new_text, [], None
    out = [tree.sql(dialect=dialect) if c else text for tree, c, text in zip(sides, changed, (old_text, new_text))]
    return out[0], out[1], notes, None


# ---------------------------------------------------------------- the `verify` command

_SAFE_DIALECTS = (None, "", "duckdb")


def _round_trips(texts, dialect) -> bool:
    """True when sqlglot maps every statement of every text from `dialect` to DuckDB with nothing unsupported."""
    import sqlglot
    from sqlglot.errors import ErrorLevel
    try:
        for t in texts:
            sqlglot.transpile(t, read=dialect, write="duckdb", unsupported_level=ErrorLevel.RAISE)
        return True
    except Exception:
        return False


_WAIVABLE_TRANSFER_KEYS = frozenset({"div", "sum", "offset"})


def _norm_sql(node, dialect: str | None) -> str:
    cloned = node.copy()
    for sub in cloned.walk():
        sub = sub[0] if isinstance(sub, tuple) else sub
        sub.comments = None
    return cloned.sql(dialect=dialect or None)


def _visible_ctes(node) -> dict:
    ctes: dict = {}
    cur = node
    while cur is not None:
        w = cur.args.get("with_") or cur.args.get("with")
        if w is not None:
            for cte in getattr(w, "expressions", None) or []:
                name = cte.alias_or_name.lower() if hasattr(cte, "alias_or_name") else ""
                if name and name not in ctes:
                    ctes[name] = cte
        cur = cur.parent
    return ctes


def _collect_cte_closure(root_expr, dialect: str | None, visited: frozenset = frozenset()) -> tuple:
    from sqlglot import exp
    deps: set = set()
    for tbl in root_expr.find_all(exp.Table):
        if tbl.db or tbl.catalog or not tbl.name:
            continue
        cte = _visible_ctes(tbl).get(tbl.name.lower())
        if cte is None or cte.this is None:
            continue
        deps.add((cte.alias_or_name.lower(), _norm_sql(cte.this, dialect)))
        if id(cte) not in visited:
            deps.update(_collect_cte_closure(cte.this, dialect, visited | {id(cte)}))
    return tuple(sorted(deps))


def _innermost_select(node):
    from sqlglot import exp
    cur = node.parent
    while cur is not None and not isinstance(cur, exp.Select):
        cur = cur.parent
    return cur


def _build_scope_matcher(old_trees: list, new_trees: list, dialect: str | None):
    from collections import Counter
    from sqlglot import exp

    def sigs_for(trees: list) -> dict:
        out = {}
        for tree in trees:
            for sel in tree.find_all(exp.Select):
                out[id(sel)] = (_norm_sql(sel, dialect), _collect_cte_closure(sel, dialect))
        return out

    old_sigs = sigs_for(old_trees)
    new_sigs = sigs_for(new_trees)
    old_counts = Counter(old_sigs.values())
    new_counts = Counter(new_sigs.values())
    matched_ids = {sid for sid, sig in {**old_sigs, **new_sigs}.items() if old_counts[sig] == new_counts[sig] > 0}
    return lambda node: (sel := _innermost_select(node)) is not None and id(sel) in matched_ids


def dialect_gate(texts: list, dialect: str | None, schema: dict, scope: dict | None = None) -> list:
    """Reasons a DuckDB verdict may not transfer to the warehouse. Any reason makes the status UNSURE: no verdict.
    Strict on purpose (0 false alarms matters more than recall): QUALIFY, JSON and array functions, integer
    division, LIMIT or window ORDER BY on a NULLable key without NULLS FIRST/LAST, any dialect but DuckDB with a
    transfer note, and dialects with no transfer evidence at all."""
    reasons: list = []
    try:
        import sqlglot
        from sqlglot import exp
    except ImportError:
        return ["sqlglot is missing, so dialect-specific constructs cannot be checked"]
    parsed_per_text: list[list] = []
    parse_ok = True
    for text in texts:
        try:
            trees = [t for t in sqlglot.parse(text, read=dialect or None) if t is not None]
            parsed_per_text.append(trees)
            if not trees:
                parse_ok = False
        except Exception:
            parsed_per_text.append([])
            parse_ok = False
    in_matched = None
    if scope is not None and len(texts) == 2 and parse_ok:
        in_matched = _build_scope_matcher(parsed_per_text[0], parsed_per_text[1], dialect)
    waived: list = []
    if dialect not in _SAFE_DIALECTS:
        from fixwitness.transfer import PREFIX, WAREHOUSES, _rules, transfer_notes
        if dialect in WAREHOUSES:
            notes = transfer_notes(list(texts), dialect)
            only_head = len(notes) == 1 and notes[0].endswith("no construct known to differ was found in the SQL")
            round_trips = _round_trips(texts, dialect)
            if only_head and round_trips:
                pass   # every construct maps to DuckDB through sqlglot and none is a known difference: run (the verdict keeps its transfer note)
            elif in_matched is not None and not only_head:
                unwaived_notes: list = []
                cand_waived: list = []
                for key, cls, pred, msg, probes in _rules(dialect):
                    matches = [n for trees in parsed_per_text for tree in trees for n in tree.find_all(cls) if pred(n)]
                    if not matches:
                        continue
                    note_str = f"{PREFIX}{msg} [probes: {', '.join(probes)}]"
                    if key in _WAIVABLE_TRANSFER_KEYS and all(in_matched(n) for n in matches):
                        cand_waived.append(note_str)
                    else:
                        unwaived_notes.append(note_str)
                if not round_trips:
                    reasons += notes + ["sqlglot could not map every construct to DuckDB"]
                    waived.extend(cand_waived)
                elif unwaived_notes:
                    reasons += notes
                    waived.extend(cand_waived)
                else:
                    waived.extend(cand_waived)
            else:
                reasons += notes + (["sqlglot could not map every construct to DuckDB"] if only_head else [])
        else:
            reasons.append(f"dialect {dialect}: a DuckDB result has not been measured against it")
    int_cols = {c for cols in schema.values() for c, k in cols.items() if k == "integer"}
    float_cols = {c for cols in schema.values() for c, k in cols.items() if k == "number"}
    for text, trees in zip(texts, parsed_per_text):
        for tree in trees:
            for node in tree.walk():
                node = node[0] if isinstance(node, tuple) else node
                if isinstance(node, exp.Qualify):
                    r = "QUALIFY: tie and NULL handling differ between warehouses"
                    if in_matched is not None and in_matched(node):
                        waived.append(r)
                    else:
                        reasons.append(r)
                elif isinstance(node, exp.Explode):
                    reasons.append("Explode: array/JSON semantics differ between engines")
                elif isinstance(node, (exp.JSONExtract, exp.JSONExtractScalar, exp.ParseJSON, exp.JSONObject, exp.JSONArray,
                                       exp.Array, exp.Unnest, exp.ArrayAgg)) or isinstance(node, exp.Bracket):
                    r = f"{type(node).__name__}: array/JSON semantics differ between engines"
                    if in_matched is not None and in_matched(node):
                        waived.append(r)
                    else:
                        reasons.append(r)
                elif isinstance(node, exp.Div):
                    def floaty(n):
                        if isinstance(n, exp.Paren):
                            return floaty(n.this)
                        if isinstance(n, exp.Literal):
                            return not n.is_string and not n.this.lstrip("-").isdigit()
                        if isinstance(n, exp.Cast):
                            return str(n.args.get("to")).upper().startswith(("DOUBLE", "FLOAT", "DECIMAL", "NUMERIC", "REAL"))
                        if isinstance(n, exp.Column):
                            return n.name in float_cols and n.name not in int_cols
                        return False
                    if not (floaty(node.this) or floaty(node.expression)):
                        r = "integer division: the result type of `/` on integers differs between engines"
                        if in_matched is not None and in_matched(node):
                            waived.append(r)
                        else:
                            reasons.append(r)
                elif isinstance(node, exp.Order):
                    owner = node.parent
                    if isinstance(owner, (exp.Window, exp.Select)) and (isinstance(owner, exp.Window) or owner.args.get("limit")):
                        for o in node.expressions:
                            # sqlglot fills in nulls_first from the dialect, so the user's own text is what counts
                            if isinstance(o, exp.Ordered) and not re.search(r"nulls\s+(first|last)", text, re.I) and \
                                    not isinstance(o.this, exp.Literal):
                                r = ("ORDER BY in a window or with LIMIT without NULLS FIRST/LAST: "
                                     "NULL ordering differs between engines")
                                if in_matched is not None and in_matched(node):
                                    waived.append(r)
                                else:
                                    reasons.append(r)
    unwaived = list(dict.fromkeys(reasons))
    waived_unique = list(dict.fromkeys(waived))
    if scope is not None:
        scope["waived"] = waived_unique
    if unwaived:
        return list(dict.fromkeys(unwaived + waived_unique))
    return []


def verify_sql(old_text: str, new_text: str, schema_text: str | None = None, dialect: str | None = None,
               max_cases: int = 200, seed: int = 1337, ordered: bool = False, prove: bool = True) -> dict:
    """Old vs new standalone SQL. Without `schema_text` the schema is inferred; if that is not possible the
    record's verdict is "unverified" and nothing was run."""
    from fixwitness import sqlequiv
    try:
        old_text, new_text = _render_jinja(old_text), _render_jinja(new_text)
    except InferenceError as exc:
        return {"verdict": "unverified", "status": "NEEDS_SCHEMA", "detail": f"nothing was run: {exc}", "notes": [],
                "schema_source": "none", "warnings": []}
    inferred_notes: list = []
    try:
        prep = _prepare(old_text, new_text, dialect)
    except NotAQuery as exc:
        return {"verdict": "unverified", "status": "UNSURE", "not_a_query": str(exc), "schema_source": "none", "notes": [],
                "detail": f"nothing was run: not a query, nothing to compare ({exc})"}
    except NotComparable as exc:
        return {"verdict": "unverified", "status": "UNSURE", "schema_source": "none", "notes": [],
                "detail": f"nothing was run: {exc}"}
    pinned: dict = {}
    gate_texts = [old_text, new_text]     # the gate also reads the files as given (a rewrite must never hide a construct from it)
    norm_notes: list = []
    if prep:
        old_text, new_text, pinned, udf_notes, _ = prep
    else:
        old_text, new_text, norm_notes, why = _normalize_queries(old_text, new_text, dialect)
        if why:
            return {"verdict": "unverified", "status": "UNSURE", "schema_source": "none", "notes": [],
                    "detail": f"nothing was run: {why}", "warnings": []}
    try:
        if schema_text:
            schema = {**sqlequiv.parse_schema(schema_text, dialect), **pinned}
        else:
            schema, inferred_notes = infer_sql_schema(old_text, new_text, dialect=dialect, declared=pinned)
        if prep:
            inferred_notes = udf_notes + [n for n in inferred_notes if not n.startswith("schema INFERRED")]
    except (InferenceError, sqlequiv.EquivError) as exc:
        return {"verdict": "unverified", "status": "NEEDS_SCHEMA", "detail": f"nothing was run: {exc}", "notes": [],
                "schema_source": "none", "warnings": []}
    gate_scope: dict | None = None
    try:
        import sqlglot
        if all(sqlglot.parse(t, read=dialect or None) for t in (old_text, new_text)):
            gate_scope = {"waived": []}
    except Exception:
        gate_scope = None
    reasons = dialect_gate([old_text, new_text], dialect, schema, scope=gate_scope)
    waived = gate_scope["waived"] if gate_scope else []
    if not prep and norm_notes:
        # the files as given are gated without any waiver: a rewrite must never hide a construct from the gate
        reasons = list(dict.fromkeys(reasons + dialect_gate(gate_texts, dialect, schema)))
    if reasons:
        out = {"verdict": "unverified", "status": "UNSURE", "schema_source": "given" if schema_text else "inferred",
               "detail": "nothing was run (dialect gate, no verdict on purpose): " + "; ".join(reasons),
               "notes": inferred_notes, "dialect_gate": reasons, "warnings": []}
        if waived:
            out["dialect_gate_waived"] = waived
        return out
    from fixwitness.constraints import parse_constraints
    constraints = parse_constraints(schema_text, dialect) if schema_text else None
    rec = sqlequiv.check_equivalence(old_text, new_text, schema, dialect, dialect, max_cases, seed, ordered, None, prove, constraints or None)
    rec["schema_source"] = "given" if schema_text else ("declared" if prep else "inferred")
    rec.setdefault("notes", []).extend(norm_notes + inferred_notes)
    if waived:
        rec["dialect_gate_waived"] = waived
        rec["confidence"] = "reduced"
        rec["notes"].append(
            "REDUCED CONFIDENCE: dialect gate waived for constructs in selects identical in old and new and not downstream "
            "of any change; the verdict does not cover those constructs' behaviour on the warehouse"
        )
    if rec["verdict"] == "error":
        rec["verdict"] = "unverified"
        rec["detail"] = str(rec.get("detail", ""))
    # additive: `verdict` keeps its existing names; `status` is the explicit four-state label
    if rec["verdict"] == "equivalent" and rec.get("order_divergence"):
        rec["status"] = "ORDER_DIVERGENCE"
    else:
        rec["status"] = {"equivalent": "PASS", "different": "FAIL_DIVERGENCE", "illegal_input": "ILLEGAL_INPUT"}.get(rec["verdict"], "UNSURE")
    if rec["status"] in ("FAIL_DIVERGENCE", "ORDER_DIVERGENCE"):
        rec["repro_sql"] = repro_sql(rec)
    if rec["status"] not in ("UNSURE", "NEEDS_SCHEMA"):
        from fixwitness.finops import finops_warnings
        san_old = sqlequiv.sanitize_refs(old_text, schema, dialect)
        san_new = sqlequiv.sanitize_refs(new_text, schema, dialect)
        keys = sqlequiv.join_key_classes(schema, san_old, san_new, dialect=dialect)
        inputs = sqlequiv.generate_inputs(
            schema,
            seed,
            max_cases,
            sqlequiv.harvest_dates(san_old, san_new),
            sqlequiv.harvest_strings(san_old, san_new, dialect=dialect),
            keys,
            None,
            sqlequiv.harvest_bounds(san_old, san_new, dialect=dialect),
        )
        rec["warnings"] = finops_warnings(old_text, new_text, schema, dialect, dialect, inputs, rec["notes"])
    else:
        rec["warnings"] = []
    return rec


_DUCK = {"integer": "BIGINT", "number": "DOUBLE", "text": "VARCHAR", "date": "DATE", "timestamp": "TIMESTAMP", "boolean": "BOOLEAN"}


def _csv_cells(text: str) -> list:
    """Rows of a fixwitness CSV; a bare empty field is None (NULL), a quoted empty field is '' (the empty string)."""
    rows, row, cell, quoted, in_q, i = [], [], [], False, False, 0
    while i < len(text):
        ch = text[i]
        if in_q:
            if ch == '"':
                if text[i + 1:i + 2] == '"':
                    cell.append('"')
                    i += 1
                else:
                    in_q = False
            else:
                cell.append(ch)
        elif ch == '"':
            in_q, quoted = True, True
        elif ch == ",":
            row.append("".join(cell) if (cell or quoted) else None)
            cell, quoted = [], False
        elif ch == "\n":
            row.append("".join(cell) if (cell or quoted) else None)
            rows.append(row)
            row, cell, quoted = [], [], False
        else:
            cell.append(ch)
        i += 1
    if cell or quoted or row:
        row.append("".join(cell) if (cell or quoted) else None)
        rows.append(row)
    return rows


def _lit(v, kind: str) -> str:
    if v is None or (v == "" and kind != "text"):   # an empty field in a non-text column is NULL
        return "NULL"
    if kind in ("integer", "number"):
        return v
    if kind == "boolean":
        return v.upper()
    return "'" + v.replace("'", "''") + "'"


def repro_sql(rec: dict) -> str:
    """A self-contained DuckDB script (`duckdb < repro.sql`): DDL, the smallest counterexample rows, both queries
    and the EXCEPT ALL diff (or row-numbered order diff). It needs no fixwitness."""
    from fixwitness import sqlequiv
    ce = rec.get("counterexample") or rec["order_divergence"]
    schema = rec["schema"]
    out = ["-- fixwitness reproducer: runs in plain DuckDB (duckdb < repro.sql); fixwitness is not needed.",
           f"-- smallest input found: {ce['label']}"]
    if rec.get("dialect_gate_waived"):
        out.append("-- dialect gate waived: " + "; ".join(rec["dialect_gate_waived"]))
    out.append("")
    for t, cols in schema.items():
        out.append(f"CREATE TABLE {t} (" + ", ".join(f'"{c}" {_DUCK.get(k, "VARCHAR")}' for c, k in cols.items()) + ");")
        rows = _csv_cells(ce["tables"].get(t, "")) if t in ce["tables"] else []
        header, body = (rows[0], rows[1:]) if rows else ([], [])
        for r in body:
            by = dict(zip(header, r))
            out.append(f"INSERT INTO {t} VALUES (" + ", ".join(_lit(by.get(c), k) for c, k in cols.items()) + ");")
    texts = []
    for side in ("old", "new"):
        q = rec[side]["sql"]
        dia = rec[side].get("dialect")
        q = sqlequiv.sanitize_refs(q, schema, dia)
        if dia and dia not in ("duckdb",):
            try:
                import sqlglot
                q = sqlglot.transpile(q, read=dia, write="duckdb")[0]
            except Exception:
                pass
        texts.append(q.strip().rstrip(";"))
    out += ["", f"CREATE VIEW old_query AS {texts[0]};", f"CREATE VIEW new_query AS {texts[1]};", ""]
    if rec.get("status") == "ORDER_DIVERGENCE":
        out += ["SELECT 'old result' AS side; SELECT row_number() OVER () AS row_num, * FROM old_query;",
                "SELECT 'new result' AS side; SELECT row_number() OVER () AS row_num, * FROM new_query;",
                "", "SELECT 'row positions only in old' AS side;",
                "SELECT * FROM (SELECT row_number() OVER () AS row_num, * FROM old_query) EXCEPT ALL SELECT * FROM (SELECT row_number() OVER () AS row_num, * FROM new_query);",
                "SELECT 'row positions only in new' AS side;",
                "SELECT * FROM (SELECT row_number() OVER () AS row_num, * FROM new_query) EXCEPT ALL SELECT * FROM (SELECT row_number() OVER () AS row_num, * FROM old_query);"]
    else:
        out += ["SELECT 'old result' AS side; SELECT * FROM old_query;",
                "SELECT 'new result' AS side; SELECT * FROM new_query;"]
        ncols = lambda csv_text: len(_csv_cells(csv_text)[0]) if csv_text.strip() else 0
        if ncols(ce["old_result"]) == ncols(ce["new_result"]) and ncols(ce["old_result"]):
            out += ["", "SELECT 'rows only in old' AS side; SELECT * FROM old_query EXCEPT ALL SELECT * FROM new_query;",
                    "SELECT 'rows only in new' AS side; SELECT * FROM new_query EXCEPT ALL SELECT * FROM old_query;"]
    return "\n".join(out) + "\n"


def verify_command(args) -> int:
    """`fixwitness verify OLD NEW`: .sql files run here; .py files go to the equivalence engine."""
    import json
    import sys
    from pathlib import Path
    old, new = Path(args.old), Path(args.new)
    for p in (old, new):
        if not p.is_file():
            print(f"fixwitness verify: {p} is not a file", file=sys.stderr)
            return 2
    if old.suffix.lower() != new.suffix.lower():
        print("fixwitness verify: OLD and NEW must be the same kind of file (.sql or .py)", file=sys.stderr)
        return 2
    if new.suffix.lower() == ".sql":
        from fixwitness import sqlequiv
        schema_text = Path(args.schema).read_text(encoding="utf-8") if args.schema else None
        rec = verify_sql(old.read_text(encoding="utf-8"), new.read_text(encoding="utf-8"), schema_text, args.dialect,
                         args.max_cases or 200, args.seed if args.seed is not None else 1337, args.ordered, not args.no_prove)
        if args.proof and rec.get("format"):
            from fixwitness.proofenvelope import add
            Path(args.proof).write_text(json.dumps(add(rec, proof_path=args.proof), indent=2), encoding="utf-8")
        if getattr(args, "emit_repro", None) and rec.get("repro_sql"):
            Path(args.emit_repro).write_text(rec["repro_sql"], encoding="utf-8")
        if args.json:
            print(json.dumps(rec, indent=2))
        else:
            rendered = sqlequiv.render(rec).replace("fixwitness sql-equiv:", f"fixwitness verify [{rec.get('status', '')}]:", 1)
            head, *rest = rendered.splitlines()
            print(head)
            for w in rec.get("warnings", []):
                print(f"WARN_FINOPS {w['code']}: {w['message']} (old={w['old_measure']}, new={w['new_measure']}, input={w['input_label']})")
            if rest:
                print("\n".join(rest))
            if getattr(args, "emit_repro", None) and rec.get("repro_sql"):
                print(f"reproducer written to {args.emit_repro}: run `duckdb < {args.emit_repro}`")
            print("\n".join("note: " + n for n in rec.get("notes", [])
                            if n.startswith("schema INFERRED") or n.startswith("SELECT *") or n == "order not defined by the query"))
        if rec.get("status") == "ORDER_DIVERGENCE":
            return 1
        return {"equivalent": 0, "different": 1, "illegal_input": 3}.get(rec["verdict"], 2)
    if new.suffix.lower() == ".py":
        from fixwitness.equiv.engine import EquivError, dump_record, summary_text, verify_change
        from fixwitness.equiv.repro import repro_py
        try:
            res = verify_change(str(new), None, str(old), args.schema, None, 3, args.ordered, None)
        except EquivError as exc:
            print(f"fixwitness verify: {exc}", file=sys.stderr)
            return 2
        if args.proof:
            dump_record(res, args.proof)
        emit_repro = getattr(args, "emit_repro", None)
        if emit_repro and res.get("status") == "FAIL_DIVERGENCE":
            try:
                script = repro_py(res, old.read_text(encoding="utf-8"), new.read_text(encoding="utf-8"))
            except ValueError as exc:
                script = None
                print(f"fixwitness verify: no reproducer written: {exc}", file=sys.stderr)
            if script is not None:
                Path(emit_repro).write_text(script, encoding="utf-8")
                res["repro_py"] = script
        if args.json:
            print(json.dumps({k: v for k, v in res.items() if k != "record"}, indent=2, default=repr))
        else:
            print(f"fixwitness verify [{res.get('status', '')}]: {summary_text(res)}")
            if emit_repro and res.get("repro_py"):
                print(f"reproducer written to {emit_repro}: run `python {emit_repro}`")
        return {"PASS": 0, "FAIL": 1, "ILLEGAL_INPUT": 3}.get(res["verdict"], 2)
    print("fixwitness verify: give two .sql files or two .py files", file=sys.stderr)
    return 2
