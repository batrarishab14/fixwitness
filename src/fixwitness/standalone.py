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


@dataclass
class _Facts:
    votes: dict = field(default_factory=dict)   # (table, column) -> {kind: weight}
    links: list = field(default_factory=list)   # ((table, col), (table, col)) must share a kind
    star: set = field(default_factory=set)       # tables read with SELECT *
    tables: set = field(default_factory=set)
    problems: list = field(default_factory=list)
    scopes: list = field(default_factory=list)

    def vote(self, key, kind, weight=1):
        self.votes.setdefault(key, {}).setdefault(kind, 0)
        self.votes[key][kind] += weight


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


def _check_real_table(src, facts: _Facts) -> bool:
    """True when `src` is a plain named table (not EXTERNAL_QUERY, table function, parameter, or empty name)."""
    from sqlglot import exp
    if not isinstance(src, exp.Table) or src.this is None or not isinstance(src.this, exp.Identifier):
        facts.problems.append(f"source {src.sql()} is not a plain table")
        return False
    name = (src.name or "").strip()
    if not name or name.startswith(("$", ":", "@", "?")):
        facts.problems.append("empty or parameterized table name")
        return False
    return True


def _find_source_scope(alias: str, scope):
    """Find (owning_scope, source) for `alias` in `scope` or an outer correlated scope."""
    sc = scope
    while sc is not None and alias not in sc.sources:
        sc = sc.parent
    if sc is None:
        return None, None
    return sc, sc.sources.get(alias)


def _unnest_cols(unnest) -> list[str]:
    alias = unnest.args.get("alias")
    if alias is None:
        return []
    return [c.name for c in getattr(alias, "columns", []) if getattr(c, "name", "")]


def _can_own(name: str, src) -> bool:
    """True when `src` could possibly expose a column named `name`."""
    from sqlglot import exp
    if isinstance(src, exp.Table):
        return True
    if isinstance(src, exp.Unnest):
        cols = _unnest_cols(src)
        if cols:
            return name in cols
        return bool(src.alias) and name == src.alias
    pnames = _projection_names(src)
    return "*" in pnames or name in pnames


def _is_struct_field(col, scope) -> bool:
    """True when `col` accesses a nested field on a struct column rather than a top-level column."""
    from sqlglot import exp
    parts = getattr(col, "parts", None) or []
    if len(parts) >= 3:
        return True
    if col.table:
        _, src = _find_source_scope(col.table, scope)
        if src is None:
            return True
        if isinstance(src, exp.Unnest) and not _unnest_cols(src):
            return True
    return False


def _resolve_unnest(col_name: str, alias_name: str, unnest, owner_scope, facts: _Facts, depth: int,
                    allow_struct_field: bool = False):
    from sqlglot import exp
    cols = _unnest_cols(unnest)
    if cols:
        if col_name not in cols:
            facts.problems.append(f"column {col_name} not found in UNNEST alias {alias_name}")
            return []
    elif not (allow_struct_field or col_name == alias_name):
        facts.problems.append(f"column {col_name} not found in UNNEST alias {alias_name}")
        return []
    res = []
    for expr in unnest.expressions:
        for c in expr.find_all(exp.Column):
            res += _resolve(c, owner_scope, facts, depth + 1)
    return res


def _resolve(col, scope, facts: _Facts, depth: int = 0):
    """[(table, column)] the column reads, tracing through CTEs, structs and UNNEST; records problems."""
    from sqlglot import exp
    if depth > 8:
        return []
    srcs = scope.sources
    parts = getattr(col, "parts", None) or []
    if len(parts) >= 3:
        root_alias, struct_col = parts[0].name, parts[1].name
        sc, src = _find_source_scope(root_alias, scope)
        if src is None:
            facts.problems.append(f"column {col.sql()} names an unknown table alias")
            return []
        if isinstance(src, exp.Table):
            if not _check_real_table(src, facts):
                return []
            facts.tables.add(src.name)
            return [(src.name, struct_col)]
        if isinstance(src, exp.Unnest):
            return _resolve_unnest(struct_col, root_alias, src, sc, facts, depth, allow_struct_field=True)
        return _resolve(exp.column(struct_col), src, facts, depth + 1)
    if col.table:
        sc, src = _find_source_scope(col.table, scope)
        if src is None:
            struct_owners = [(n, s) for n, s in srcs.items() if _can_own(col.table, s)]
            if len(struct_owners) == 1:
                n, s = struct_owners[0]
                if isinstance(s, exp.Table):
                    if not _check_real_table(s, facts):
                        return []
                    facts.tables.add(s.name)
                    return [(s.name, col.table)]
                if isinstance(s, exp.Unnest):
                    return _resolve_unnest(col.table, n, s, scope, facts, depth, allow_struct_field=True)
                return _resolve(exp.column(col.table), s, facts, depth + 1)
            facts.problems.append(f"column {col.sql()} names an unknown table alias")
            return []
        cands = [(col.table, src)]
        owner_scope = sc
    else:
        if not srcs:
            facts.problems.append(f"column {col.sql()} has no table source")
            return []
        cands = list(srcs.items())
        owner_scope = scope
        if len(cands) > 1:
            owners = [(n, s) for n, s in cands if _can_own(col.name, s)]
            if len(owners) == 1:
                cands = owners
            elif len(owners) > 1:
                unnest_owners = [(n, s) for n, s in owners if isinstance(s, exp.Unnest)]
                other_owners = [s for _, s in owners if not isinstance(s, exp.Unnest)]
                if len(unnest_owners) == 1 and all(isinstance(s, exp.Table) for s in other_owners):
                    cands = unnest_owners
                else:
                    facts.problems.append(f"column {col.name} is not qualified and more than one table is in scope")
                    return []
            else:
                facts.problems.append(f"column {col.name} not found in any source in scope")
                return []
    n, s = cands[0] if cands else (None, None)
    if s is None:
        return []
    if isinstance(s, exp.Table):
        if not _check_real_table(s, facts):
            return []
        facts.tables.add(s.name)
        return [(s.name, col.name)]
    if isinstance(s, exp.Unnest):
        return _resolve_unnest(col.name, n, s, owner_scope, facts, depth, allow_struct_field=bool(col.table))
    if not hasattr(s, "expression"):
        facts.problems.append(f"source {n} is not a plain table")
        return []
    if getattr(s, "union_scopes", None):
        res = []
        for u_sc in s.union_scopes:
            res += _resolve(exp.column(col.name), u_sc, facts, depth + 1)
        for k1, k2 in zip(res, res[1:]):
            facts.links.append((k1, k2))
        return res
    # derived table / CTE: follow the projection of that name, or pass through SELECT *
    sel = s.expression
    while isinstance(sel, exp.Subquery):
        sel = sel.this
    for proj in getattr(sel, "expressions", []):
        if isinstance(proj, exp.Star):
            return _resolve(exp.column(col.name), s, facts, depth + 1)
        if isinstance(proj, exp.Column) and isinstance(proj.this, exp.Star):
            return _resolve(exp.column(col.name, table=proj.table or None), s, facts, depth + 1)
        if proj.alias_or_name == col.name:
            inner = [c for c in proj.find_all(exp.Column)
                     if c.parent is not None and c.find_ancestor(exp.Select) is sel]
            res = []
            for c in inner:
                res += _resolve(c, s, facts, depth + 1)
            return res
    facts.problems.append(f"column {col.name} not found in derived table {n}")
    return []


def _projection_names(scope) -> set:
    from sqlglot import exp
    if getattr(scope, "union_scopes", None):
        return _projection_names(scope.union_scopes[0])
    names = set()
    sel = scope.expression
    while isinstance(sel, exp.Subquery):
        sel = sel.this
    for proj in getattr(sel, "expressions", []):
        if isinstance(proj, exp.Star) or (isinstance(proj, exp.Column) and isinstance(proj.this, exp.Star)):
            return {"*"}  # unknown: handled by the caller as "could be anything"
        names.add(proj.alias_or_name)
    return names


def _names(node):
    return {n.name for n in node.find_all(__import__("sqlglot").exp.Column)}


def _collect(tree, facts: _Facts):
    from sqlglot import exp
    from sqlglot.optimizer.scope import build_scope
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
                if _check_real_table(t, facts):
                    facts.tables.add(t.name)
                    facts.star.add(t.name)
        for src in scope.sources.values():
            if isinstance(src, exp.Table):
                if _check_real_table(src, facts):
                    facts.tables.add(src.name)
            elif not isinstance(src, exp.Unnest) and not hasattr(src, "expression"):
                facts.problems.append(f"source {src.sql()} is not a plain table")
        for col in scope.columns:
            keys = _resolve(col, scope, facts)
            for key in keys:
                facts.tables.add(key[0])
                facts.votes.setdefault(key, {})
                if not _is_struct_field(col, scope):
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
    elif isinstance(p, (exp.Extract, exp.DateTrunc, exp.Year, exp.Month, exp.Day)):
        facts.vote(key, "date", 3)
    elif isinstance(p, exp.Case):
        pass


def _vs(other, key, scope, facts: _Facts):
    """`other` is compared with (or combined with) the column `key`."""
    from sqlglot import exp
    if other is None:
        return
    k = _lit_kind(other)
    if k:
        facts.vote(key, k, 3)
        return
    if isinstance(other, exp.Column):
        # a correlated column is listed by the outer scope too: take the scope that owns its alias
        for sc in [scope, *facts.scopes]:
            quiet = _Facts()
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


def infer_sql_schema(*sqls: str, dialect: str | None = None) -> tuple[dict, list]:
    """({table: {column: kind}}, notes). Raises InferenceError when the schema cannot be inferred with confidence."""
    try:
        import sqlglot
        from sqlglot import exp
    except ImportError as exc:
        raise InferenceError("inferring a schema needs sqlglot (pip install sqlglot), or pass --schema FILE") from exc
    facts = _Facts()
    for sql in sqls:
        try:
            trees = [t for t in sqlglot.parse(sql, read=dialect) if t is not None]
        except Exception as exc:
            raise InferenceError(f"could not read the SQL: {exc}") from exc
        if len(trees) != 1 or not isinstance(trees[0], (exp.Select, exp.Union, exp.Intersect, exp.Except, exp.Subquery)):
            raise InferenceError("only single SELECT queries can have their schema inferred. Pass --schema FILE.")
        _collect(trees[0], facts)
    if facts.problems:
        raise InferenceError("; ".join(dict.fromkeys(facts.problems)) + ". Pass --schema FILE (CREATE TABLE statements).")
    if not facts.tables:
        raise InferenceError("no table is read by the SQL. Pass --schema FILE.")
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


def dialect_gate(texts: list, dialect: str | None, schema: dict) -> list:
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
    if dialect not in _SAFE_DIALECTS:
        from fixwitness.transfer import WAREHOUSES, transfer_notes
        if dialect in WAREHOUSES:
            notes = transfer_notes(list(texts), dialect)
            only_head = len(notes) == 1 and notes[0].endswith("no construct known to differ was found in the SQL")
            if only_head and _round_trips(texts, dialect):
                pass   # every construct maps to DuckDB through sqlglot and none is a known difference: run (the verdict keeps its transfer note)
            else:
                reasons += notes + (["sqlglot could not map every construct to DuckDB"] if only_head else [])
        else:
            reasons.append(f"dialect {dialect}: a DuckDB result has not been measured against it")
    int_cols = {c for cols in schema.values() for c, k in cols.items() if k == "integer"}
    float_cols = {c for cols in schema.values() for c, k in cols.items() if k == "number"}
    for text in texts:
        try:
            trees = [t for t in sqlglot.parse(text, read=dialect or None) if t is not None]
        except Exception:
            continue
        for tree in trees:
            for node in tree.walk():
                node = node[0] if isinstance(node, tuple) else node
                if isinstance(node, exp.Qualify):
                    reasons.append("QUALIFY: tie and NULL handling differ between warehouses")
                elif isinstance(node, (exp.JSONExtract, exp.JSONExtractScalar, exp.ParseJSON, exp.JSONObject, exp.JSONArray,
                                       exp.Array, exp.Unnest, exp.ArrayAgg, exp.Explode)) or isinstance(node, exp.Bracket):
                    reasons.append(f"{type(node).__name__}: array/JSON semantics differ between engines")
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
                        reasons.append("integer division: the result type of `/` on integers differs between engines")
                elif isinstance(node, exp.Order):
                    owner = node.parent
                    if isinstance(owner, (exp.Window, exp.Select)) and (isinstance(owner, exp.Window) or owner.args.get("limit")):
                        for o in node.expressions:
                            # sqlglot fills in nulls_first from the dialect, so the user's own text is what counts
                            if isinstance(o, exp.Ordered) and not re.search(r"nulls\s+(first|last)", text, re.I) and \
                                    not isinstance(o.this, exp.Literal):
                                reasons.append("ORDER BY in a window or with LIMIT without NULLS FIRST/LAST: "
                                               "NULL ordering differs between engines")
    return list(dict.fromkeys(reasons))


def verify_sql(old_text: str, new_text: str, schema_text: str | None = None, dialect: str | None = None,
               max_cases: int = 200, seed: int = 1337, ordered: bool = False, prove: bool = True) -> dict:
    """Old vs new standalone SQL. Without `schema_text` the schema is inferred; if that is not possible the
    record's verdict is "unverified" and nothing was run."""
    from fixwitness import sqlequiv
    inferred_notes: list = []
    try:
        if schema_text:
            schema = sqlequiv.parse_schema(schema_text, dialect)
        else:
            schema, inferred_notes = infer_sql_schema(old_text, new_text, dialect=dialect)
    except (InferenceError, sqlequiv.EquivError) as exc:
        return {"verdict": "unverified", "status": "NEEDS_SCHEMA", "detail": f"nothing was run: {exc}", "notes": [],
                "schema_source": "none"}
    reasons = dialect_gate([old_text, new_text], dialect, schema)
    if reasons:
        return {"verdict": "unverified", "status": "UNSURE", "schema_source": "given" if schema_text else "inferred",
                "detail": "nothing was run (dialect gate, no verdict on purpose): " + "; ".join(reasons),
                "notes": inferred_notes, "dialect_gate": reasons}
    rec = sqlequiv.check_equivalence(old_text, new_text, schema, dialect, dialect, max_cases, seed, ordered, None, prove)
    rec["schema_source"] = "given" if schema_text else "inferred"
    rec.setdefault("notes", []).extend(inferred_notes)
    if rec["verdict"] == "error":
        rec["verdict"] = "unverified"
        rec["detail"] = str(rec.get("detail", ""))
    # additive: `verdict` keeps its existing names; `status` is the explicit four-state label
    rec["status"] = {"equivalent": "PASS", "different": "FAIL_DIVERGENCE"}.get(rec["verdict"], "UNSURE")
    if rec["status"] == "FAIL_DIVERGENCE":
        rec["repro_sql"] = repro_sql(rec)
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
    and the EXCEPT ALL diff. It needs no fixwitness. Only for a record whose verdict is `different`."""
    from fixwitness import sqlequiv
    ce = rec["counterexample"]
    schema = rec["schema"]
    out = ["-- fixwitness reproducer: runs in plain DuckDB (duckdb < repro.sql); fixwitness is not needed.",
           f"-- smallest input found: {ce['label']}", ""]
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
    out += ["", f"CREATE VIEW old_query AS {texts[0]};", f"CREATE VIEW new_query AS {texts[1]};", "",
            "SELECT 'old result' AS side; SELECT * FROM old_query;", "SELECT 'new result' AS side; SELECT * FROM new_query;"]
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
            Path(args.proof).write_text(json.dumps(rec, indent=2), encoding="utf-8")
        if getattr(args, "emit_repro", None) and rec.get("repro_sql"):
            Path(args.emit_repro).write_text(rec["repro_sql"], encoding="utf-8")
        if args.json:
            print(json.dumps(rec, indent=2))
        else:
            print(sqlequiv.render(rec).replace("fixwitness sql-equiv:", f"fixwitness verify [{rec.get('status', '')}]:", 1))
            if getattr(args, "emit_repro", None) and rec.get("repro_sql"):
                print(f"reproducer written to {args.emit_repro}: run `duckdb < {args.emit_repro}`")
            print("\n".join("note: " + n for n in rec.get("notes", []) if n.startswith("schema INFERRED") or n.startswith("SELECT *")))
        return {"equivalent": 0, "different": 1}.get(rec["verdict"], 2)
    if new.suffix.lower() == ".py":
        from fixwitness.equiv.engine import EquivError, dump_record, summary_text, verify_change
        try:
            res = verify_change(str(new), None, str(old), args.schema, None, 3, args.ordered, None)
        except EquivError as exc:
            print(f"fixwitness verify: {exc}", file=sys.stderr)
            return 2
        if args.proof:
            dump_record(res, args.proof)
        print(json.dumps({k: v for k, v in res.items() if k != "record"}, indent=2, default=repr) if args.json else summary_text(res))
        return {"PASS": 0, "FAIL": 1}.get(res["verdict"], 2)
    print("fixwitness verify: give two .sql files or two .py files", file=sys.stderr)
    return 2
