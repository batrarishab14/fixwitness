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

import os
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


@dataclass
class _JinjaContext:
    var_defaults: dict = field(default_factory=dict)     # var_name -> default_value
    table_sources: dict = field(default_factory=dict)    # tbl_lower -> set of source names
    table_packages: dict = field(default_factory=dict)   # tbl_lower -> set of ref package names
    table_raw_name: dict = field(default_factory=dict)   # tbl_lower -> first seen table name


def _strip_jinja_delims(raw: str) -> str:
    s = raw.strip()
    if s.startswith("-"):
        s = s[1:].lstrip()
    if s.endswith("-"):
        s = s[:-1].rstrip()
    return s


def _is_safe_literal_node(node) -> bool:
    import ast
    if isinstance(node, ast.Constant):
        v = node.value
        if isinstance(v, float) and not (v == v and v not in (float("inf"), float("-inf"))):
            return False
        return isinstance(v, (str, int, float, bool, type(None)))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        return (isinstance(node.operand, ast.Constant)
                and isinstance(node.operand.value, (int, float))
                and not isinstance(node.operand.value, bool))
    if isinstance(node, (ast.List, ast.Tuple)):
        return all(_is_safe_literal_node(elt) for elt in node.elts)
    if isinstance(node, ast.Dict):
        return all(k is not None and _is_safe_literal_node(k) and _is_safe_literal_node(v)
                   for k, v in zip(node.keys, node.values))
    return False


def _extract_var_default(tree, inner: str, ctx: _JinjaContext | None, no_default_msg: str, bad_default_msg: str):
    import ast
    if not tree.args or not (isinstance(tree.args[0], ast.Constant) and isinstance(tree.args[0].value, str)):
        raise InferenceError(no_default_msg)
    var_name = tree.args[0].value
    if len(tree.args) == 2 and not tree.keywords:
        node = tree.args[1]
    elif len(tree.args) == 1 and len(tree.keywords) == 1 and tree.keywords[0].arg == "default":
        node = tree.keywords[0].value
    else:
        raise InferenceError(no_default_msg)
    try:
        val = ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError) as exc:
        raise InferenceError(bad_default_msg) from exc
    if val is None or isinstance(val, bool):
        pass
    elif isinstance(val, (int, float)) and val == val and val not in (float("inf"), float("-inf")):
        pass
    elif isinstance(val, str) and _SAFE_VAR_STR.match(val):
        pass
    else:
        raise InferenceError(bad_default_msg)
    if ctx is not None:
        if var_name in ctx.var_defaults:
            prev = ctx.var_defaults[var_name]
            if prev != val or (isinstance(prev, bool) != isinstance(val, bool)):
                raise InferenceError(f"Jinja var {var_name} has different defaults in old and new")
        else:
            ctx.var_defaults[var_name] = val
    return val


def _eval_safe_jinja_cond(cond: str, ctx: _JinjaContext | None = None) -> bool:
    """Evaluate a restricted boolean Jinja condition over literals and defaulted var() calls only."""
    import ast
    nope = "Jinja control flow or tag ({% ... %}) cannot be rendered without dbt context"
    if not cond:
        raise InferenceError(nope)
    try:
        tree = ast.parse(cond, mode="eval").body
    except (SyntaxError, ValueError) as exc:
        raise InferenceError(nope) from exc

    def eval_node(node):
        if isinstance(node, ast.Constant):
            v = node.value
            if isinstance(v, float) and not (v == v and v not in (float("inf"), float("-inf"))):
                raise InferenceError(nope)
            if isinstance(v, (str, int, float, bool, type(None))):
                return v
            raise InferenceError(nope)
        if isinstance(node, ast.UnaryOp):
            if isinstance(node.op, ast.Not):
                return not bool(eval_node(node.operand))
            if isinstance(node.op, (ast.UAdd, ast.USub)) and isinstance(node.operand, ast.Constant) \
                    and isinstance(node.operand.value, (int, float)) and not isinstance(node.operand.value, bool):
                return +node.operand.value if isinstance(node.op, ast.UAdd) else -node.operand.value
            raise InferenceError(nope)
        if isinstance(node, ast.BoolOp):
            if isinstance(node.op, ast.And):
                vals = [bool(eval_node(v)) for v in node.values]
                return all(vals)
            if isinstance(node.op, ast.Or):
                vals = [bool(eval_node(v)) for v in node.values]
                return any(vals)
            raise InferenceError(nope)
        if isinstance(node, ast.Compare):
            if not all(isinstance(op, (ast.Eq, ast.NotEq)) for op in node.ops):
                raise InferenceError(nope)
            left = eval_node(node.left)
            res = True
            for op, comp in zip(node.ops, node.comparators):
                right = eval_node(comp)
                eq = (left == right) and (isinstance(left, bool) == isinstance(right, bool))
                res = res and (eq if isinstance(op, ast.Eq) else not eq)
                left = right
            return res
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "var":
            return _extract_var_default(node, cond, ctx, nope, nope)
        raise InferenceError(nope)

    return bool(eval_node(tree))


_CONFIG_RISKY = ("sql_header", "pre_hook", "post_hook", "unique_key", "incremental_strategy", "partitions",
                 "partition_by", "cluster_by", "materialized", "enabled", "schema", "alias", "on_schema_change")


def _config_kwargs(text: str) -> dict:
    """{kwarg: ast.dump or source text} for each `{{ config(...) }}` call in text (arguments never evaluated)."""
    import ast, re
    out: dict = {}
    for m in re.finditer(r"\{\{-?\s*config\s*\((.*?)\)\s*-?\}\}", text, re.S):
        body = m.group(1)
        try:
            call = ast.parse("config(" + body + ")", mode="eval").body
            for kw in call.keywords:
                if kw.arg:
                    out[kw.arg] = ast.dump(kw.value)
            if call.args:
                out["(positional)"] = ast.dump(ast.Tuple(call.args, ast.Load()))
        except SyntaxError:
            out["(unparsed config)"] = re.sub(r"\s+", " ", body).strip()
    return out


def _config_change_note(old_text: str, new_text: str) -> str | None:
    o, n = _config_kwargs(old_text), _config_kwargs(new_text)
    changed = sorted(k for k in set(o) | set(n) if o.get(k) != n.get(k))
    if not changed:
        return None
    risky = [k for k in changed if k in _CONFIG_RISKY]
    msg = "config changed, not checked: " + ", ".join(changed) + "; the verdict covers the SELECT only"
    if risky:
        msg += " (" + ", ".join(risky) + " can change the built table)"
    return msg


def _eval_safe_jinja_expr(inner: str, ctx: _JinjaContext | None = None) -> str:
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
    if fn == "config":
        # config() renders to an empty string in dbt: its arguments (macro calls, lowercase true/false,
        # nested dicts) never reach the SELECT body, so they are not evaluated. Changes between old and new
        # are reported as a note by _config_change_note.
        return ""
    if fn in ("ref", "source"):
        if tree.keywords or not (strs(1) or strs(2) if fn == "ref" else strs(2)):
            raise InferenceError(nope)
        tbl = tree.args[-1].value
        if not _SAFE_IDENT.match(tbl):
            raise InferenceError(f"Jinja {fn} target {tbl!r} is not a simple table name")
        if ctx is not None:
            low = tbl.lower()
            ctx.table_raw_name.setdefault(low, tbl)
            if fn == "source":
                ctx.table_sources.setdefault(low, set()).add(tree.args[0].value)
            elif len(tree.args) == 2:
                ctx.table_packages.setdefault(low, set()).add(tree.args[0].value)
            if len(ctx.table_sources.get(low, ())) > 1 or len(ctx.table_packages.get(low, ())) > 1:
                raise InferenceError(f"ambiguous table name {ctx.table_raw_name[low]} from different sources")
        return tbl
    if fn == "var":
        val = _extract_var_default(
            tree,
            inner,
            ctx,
            f"Jinja expression {{{{ {inner} }}}} has no default value",
            f"Jinja expression {{{{ {inner} }}}} default is not a literal",
        )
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


def _find_if_branches(text: str, start_pos: int, first_cond: str):
    """Locate [(cond_or_None, body_start, body_end), ...] and the position after {% endif %}, or None if unclosed."""
    depth = 1
    branches: list[tuple[str | None, int, int]] = []
    cur_cond: str | None = first_cond
    cur_start = start_pos
    seen_else = False
    pos = start_pos
    while pos < len(text):
        found = [(i, t) for i, t in ((text.find(t, pos), t) for t in ("{#", "{%", "{{")) if i != -1]
        if not found:
            return None
        idx, tok = min(found)
        if tok == "{#":
            end = text.find("#}", idx + 2)
            if end == -1:
                return None
            pos = end + 2
        elif tok == "{{":
            end = text.find("}}", idx + 2)
            if end == -1:
                return None
            pos = end + 2
        else:
            end = text.find("%}", idx + 2)
            if end == -1:
                return None
            inner = _strip_jinja_delims(text[idx + 2:end])
            m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\b(.*)$", inner, re.S)
            kw = m.group(1) if m else ""
            rest = m.group(2).strip() if m else ""
            if kw == "if":
                depth += 1
            elif kw == "endif":
                depth -= 1
                if depth == 0:
                    branches.append((cur_cond, cur_start, idx))
                    return branches, end + 2
            elif depth == 1 and kw == "elif":
                if seen_else:
                    return None
                branches.append((cur_cond, cur_start, idx))
                cur_cond = rest
                cur_start = end + 2
            elif depth == 1 and kw == "else":
                if seen_else or rest:
                    return None
                branches.append((cur_cond, cur_start, idx))
                cur_cond = None
                cur_start = end + 2
                seen_else = True
            pos = end + 2
    return None


def _render_block(text: str, ctx: _JinjaContext | None = None, errors: list | None = None, best_effort: bool = False) -> str:
    if "{{" not in text and "{%" not in text and "{#" not in text:
        return text
    out: list = []
    pos = 0
    tag_nope = "Jinja control flow or tag ({% ... %}) cannot be rendered without dbt context"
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
                msg = "unclosed Jinja comment {# ... #}"
                if not best_effort:
                    raise InferenceError(msg)
                if errors is not None:
                    errors.append(msg)
                out.append(" ")
                break
            out.append(" ")
            pos = end + 2
        elif tok == "{%":
            end = text.find("%}", idx + 2)
            if end == -1:
                if not best_effort:
                    raise InferenceError(tag_nope)
                if errors is not None:
                    errors.append(tag_nope)
                out.append(" ")
                break
            inner = _strip_jinja_delims(text[idx + 2:end])
            m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\b(.*)$", inner, re.S)
            kw = m.group(1) if m else ""
            rest = m.group(2).strip() if m else ""
            if kw == "if":
                parsed_if = _find_if_branches(text, end + 2, rest)
                if parsed_if is None:
                    if not best_effort:
                        raise InferenceError(tag_nope)
                    if errors is not None:
                        errors.append(tag_nope)
                    out.append(" ")
                    pos = end + 2
                    continue
                branches, after_endif = parsed_if
                try:
                    chosen: tuple[int, int] | None = None
                    for cond, bstart, bend in branches:
                        if cond is None:
                            if chosen is None:
                                chosen = (bstart, bend)
                        elif _eval_safe_jinja_cond(cond, ctx) and chosen is None:
                            chosen = (bstart, bend)
                    if chosen is not None:
                        out.append(_render_block(text[chosen[0]:chosen[1]], ctx, errors, best_effort))
                except InferenceError as exc:
                    if not best_effort:
                        raise
                    if errors is not None:
                        errors.append(str(exc))
                    _render_block(text[end + 2:after_endif - 2], ctx, errors, True)
                    out.append(" ")
                pos = after_endif
            else:
                if not best_effort:
                    raise InferenceError(tag_nope)
                if errors is not None:
                    errors.append(tag_nope)
                out.append(" ")
                pos = end + 2
        else:
            end = text.find("}}", idx + 2)
            if end == -1:
                msg = "unclosed Jinja expression {{ ... }}"
                if not best_effort:
                    raise InferenceError(msg)
                if errors is not None:
                    errors.append(msg)
                out.append(" ")
                break
            try:
                out.append(_eval_safe_jinja_expr(_strip_jinja_delims(text[idx + 2:end]), ctx))
            except InferenceError as exc:
                if not best_effort:
                    raise
                if errors is not None:
                    errors.append(str(exc))
                out.append(" ")
            pos = end + 2
    return "".join(out)


def _render_jinja(text: str) -> str:
    """Render safe dbt constructs and comments; any control flow or other expression is refused (InferenceError)."""
    return _render_block(text, _JinjaContext())


def _render_jinja_pair(old_text: str, new_text: str) -> tuple[str, str]:
    ctx = _JinjaContext()
    return _render_block(old_text, ctx), _render_block(new_text, ctx)


def _collect_jinja_blockers(old_text: str, new_text: str) -> tuple[list[str], str, str]:
    """Collect all unrenderable Jinja reasons across old and new, plus best-effort rendered SQL texts."""
    ctx = _JinjaContext()
    errors: list[str] = []
    best_old = _render_block(old_text, ctx, errors, best_effort=True)
    best_new = _render_block(new_text, ctx, errors, best_effort=True)
    return list(dict.fromkeys(errors)), best_old, best_new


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
    struct_fields: dict = field(default_factory=dict)  # (table, col) -> set of field path tuples
    declared: dict = field(default_factory=dict)       # {table: {column: kind}}
    lateral_alias: bool = True   # the dialect may name a SELECT alias in WHERE / ON / the SELECT list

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
        if s.startswith("BOOL"):
            return "boolean"
    if isinstance(node, (exp.CurrentDate,)):
        return "date"
    if isinstance(node, (exp.CurrentTimestamp,)):
        return "timestamp"
    if isinstance(node, exp.Boolean):
        return "boolean"
    return None


def _extend_field_keys(base_keys: list, path: tuple, facts: _Facts) -> list:
    out = []
    for k in base_keys:
        if k[0] == "_derived":
            continue
        full_path = (k[2] if len(k) == 3 else ()) + path
        facts.tables.add(k[0])
        facts.struct_fields.setdefault((k[0], k[1]), set()).add(full_path)
        out.append((k[0], k[1], full_path))
    return out


def _element_of_unaliased_unnest(col, scope):
    """(scope, UNNEST) when `col.field` is written in `SELECT .. FROM UNNEST(arr)` with no alias and `col` names no
    source: `col` is then a field of the array's element, not a column of an outer table."""
    from sqlglot import exp
    select = col.find_ancestor(exp.Select)
    source = select.args.get("from_") or select.args.get("from") if select is not None else None
    unnest = source.this if source is not None else None
    if not isinstance(unnest, exp.Unnest) or unnest.args.get("alias") or select.args.get("joins"):
        return None
    sc = scope
    while sc is not None:
        if col.table in sc.sources:
            return None
        sc = sc.parent
    inner = next((c for c in scope.traverse() if c.expression is select), None)
    return (inner or scope, unnest)


def _resolve(col, scope, facts: _Facts, depth: int = 0):
    """[(table, column)] the column reads, tracing through CTEs and derived tables; records problems."""
    from sqlglot import exp
    if depth > 8:
        return []
    parts = [p.name for p in col.parts]
    if col.table:
        element = _element_of_unaliased_unnest(col, scope)
        if element is not None:
            inner_scope, unnest = element
            base_keys = _unnest_array_keys(unnest, "", inner_scope, facts, depth)
            return _extend_field_keys(base_keys, ("[]", *parts), facts) if base_keys else []
        sc = scope
        while sc is not None and col.table not in sc.sources:   # correlated subquery: the alias lives in an outer scope
            sc = sc.parent
        src = sc.sources.get(col.table) if sc is not None else None
        if src is not None:
            cands = [(col.table, src)]
        elif col.table == _QP_TABLE and not col.db:
            # our own rewrite of a @parameter: sqlglot can list it under an outer scope that does not see the table
            return [(_QP_TABLE, col.name)]
        else:
            # head.field[.field]: the head may be a STRUCT column that exactly one table in scope owns
            head = parts[0]
            sc2 = scope
            while sc2 is not None and head not in sc2.sources:
                sc2 = sc2.parent
            if sc2 is not None and len(parts) >= 3:   # source.column.field.field, or element.field.field of an UNNEST
                head_src = sc2.sources[head]
                if isinstance(getattr(head_src, "expression", None), exp.Unnest):
                    base_keys = _unnest_array_keys(head_src.expression, head, sc2, facts, depth)
                    return _extend_field_keys(base_keys, ("[]", *parts[1:]), facts) if base_keys else []
                base_keys = _resolve_in(exp.column(parts[1]), (head, head_src), sc2, facts, depth)
                return _extend_field_keys(base_keys, tuple(parts[2:]), facts) if base_keys else []
            owners = None
            if sc2 is None and len(parts) >= 2:
                hcands = [(n, s) for n, (_, s) in scope.selected_sources.items()]
                if len(hcands) == 1:
                    owners = hcands
                elif len(hcands) > 1:
                    owners = _possible_owners(head, hcands, scope, facts.declared)
            if owners and len(owners) == 1:
                base_keys = _resolve_in(exp.column(head), owners[0], scope, facts, depth)
                if base_keys:
                    return _extend_field_keys(base_keys, tuple(parts[1:]), facts)
                return []
            facts.problems.append(f"column {_col_text(col)} names an unknown table alias")
            return []
    else:
        # only sources the SELECT reads: `sources` also lists CTEs that are merely defined in its WITH
        cands = [(n, src) for n, (_, src) in scope.selected_sources.items()]
    if cands and not col.table and (len(cands) > 1 or col.name in facts.params):
        owners = _possible_owners(col.name, cands, scope, facts.declared)
        if owners is None and not col.name in facts.params:
            from fixwitness.sqlreadings import owner_of
            assumed = owner_of(col.name, cands)
            owners = [assumed] if assumed else None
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


def _own_scope(col, s, facts: _Facts):
    """The scope of the SELECT the column is written in: a projection can hold a scalar subquery, whose columns read
    its FROM and not the one around it."""
    from sqlglot import exp
    select = col.find_ancestor(exp.Select)
    if select is None or select is s.expression:
        return s
    return next((x for x in facts.scopes if x.expression is select), s)


def _legacy_projected(proj, s, facts: _Facts, depth: int):
    """Older behaviour: follow every column the projected expression reads (kind comes from other evidence)."""
    from sqlglot import exp
    # a CASE/IF condition column is read but its value never comes out: comparing the result must not type it
    tests = []
    for node in proj.find_all(exp.Case, exp.If):
        if isinstance(node, exp.Case):
            tests.append(node.this)
        elif not isinstance(node.parent, exp.Case) or node.arg_key != "ifs":
            tests.append(node.this)
        tests.extend(i.this for i in node.args.get("ifs") or [])
    conditions = {id(c) for t in tests if t is not None for c in t.find_all(exp.Column)}
    res = []
    for c in [c for c in proj.find_all(exp.Column) if c.parent is not None]:
        keys = _resolve(c, _own_scope(c, s, facts), facts, depth + 1)
        if id(c) not in conditions:
            res += keys
    return res


def _resolve_projected_expr(proj, s, n: str, col_name: str, facts: _Facts, depth: int):
    """Resolve a CTE/derived-table projection item when its kind is provable, else record refusal."""
    from sqlglot import exp
    expr = proj.this if isinstance(proj, exp.Alias) else proj
    while isinstance(expr, exp.Paren):
        expr = expr.this
    if isinstance(expr, exp.Column):
        return _resolve(expr, s, facts, depth + 1)
    if isinstance(expr, exp.Cast):
        for c in expr.this.find_all(exp.Column):
            if c.parent is not None:
                _resolve(c, _own_scope(c, s, facts), facts, depth + 1)
        k = _lit_kind(expr)
        if k is not None:
            dkey = ("_derived", id(proj))
            facts.vote(dkey, k, 3)
            return [dkey]
        return _legacy_projected(proj, s, facts, depth)
    if isinstance(expr, exp.Count):
        for c in expr.find_all(exp.Column):
            if c.parent is not None:
                _resolve(c, _own_scope(c, s, facts), facts, depth + 1)
        dkey = ("_derived", id(proj))
        facts.vote(dkey, "integer", 3)
        return [dkey]
    if isinstance(expr, (exp.Sum, exp.Avg)):
        arg = expr.this
        while isinstance(arg, exp.Paren):
            arg = arg.this
        if _lit_kind(arg) in ("integer", "number", "numeric"):
            for c in arg.find_all(exp.Column):
                if c.parent is not None:
                    _resolve(c, _own_scope(c, s, facts), facts, depth + 1)
            dkey = ("_derived", id(proj))
            facts.vote(dkey, "number", 3)
            return [dkey]
        if isinstance(arg, exp.Column):
            akeys = _resolve(arg, s, facts, depth + 1)
            if akeys and not any(
                len(k) == 2 and facts.declared.get(k[0], {}).get(k[1]) not in (None, "integer", "number")
                for k in akeys
            ):
                dkey = ("_derived", id(proj))
                facts.vote(dkey, "number", 3)
                return [dkey]
        return _legacy_projected(proj, s, facts, depth)
    lit_k = _lit_kind(expr)
    if lit_k is not None:
        dkey = ("_derived", id(proj))
        facts.vote(dkey, lit_k, 3)
        return [dkey]
    if isinstance(expr, (exp.Min, exp.Max)):
        arg = expr.this
        while isinstance(arg, exp.Paren):
            arg = arg.this
        if isinstance(arg, exp.Column):
            return _resolve(arg, s, facts, depth + 1)
        arg_k = _lit_kind(arg)
        if arg_k is not None:
            for c in arg.find_all(exp.Column):
                if c.parent is not None:
                    _resolve(c, _own_scope(c, s, facts), facts, depth + 1)
            dkey = ("_derived", id(proj))
            facts.vote(dkey, arg_k, 3)
            return [dkey]
    return _legacy_projected(proj, s, facts, depth)


def _usage_infer() -> bool:
    ctx = _STAR_CTX.get()
    return bool(ctx and ctx.get("usage_infer"))


def _unnest_array_keys(sel, n, scope, facts: _Facts, depth: int) -> list:
    """The array column key(s) an `UNNEST(col)` reads ([] when it is not a single plain column)."""
    from sqlglot import exp
    if not (len(sel.expressions) == 1 and isinstance(sel.expressions[0], exp.Column)):
        return []
    ucol = sel.expressions[0]
    if ucol.table:
        return _resolve(ucol, scope, facts, depth + 1)
    other_cands = [(cn, cs) for cn, (_, cs) in scope.selected_sources.items() if cn != n]
    if not other_cands and scope.parent is not None:   # (SELECT .. FROM UNNEST(col)): col belongs to the outer query
        return _resolve(ucol, scope.parent, facts, depth + 1)
    if len(other_cands) == 1:
        return _resolve_in(ucol, other_cands[0], scope, facts, depth + 1)
    if len(other_cands) > 1:
        owners = _possible_owners(ucol.name, other_cands, scope, facts.declared)
        return _resolve_in(ucol, owners[0], scope, facts, depth + 1) if owners and len(owners) == 1 else []
    return []


def _lists_column(scope, source: str, name: str) -> bool:
    """True when the CTE / derived table `source` of `scope` names column `name` in its select list."""
    found = scope.selected_sources.get(source)
    sel = getattr(found[1], "expression", None) if found else None
    return any(p.alias_or_name.lower() == name.lower() for p in getattr(sel, "expressions", []) or [])


def _resolve_in(col, cand, scope, facts: _Facts, depth: int):
    from sqlglot import exp
    n, s = cand
    if isinstance(s, exp.Table):
        facts.tables.add(s.name)
        return [(s.name, col.name)]
    # derived table / CTE: follow the projection of that name, or pass through SELECT *
    sel = s.expression
    if isinstance(sel, exp.Unnest) and scope.parent is not None and not col.table \
            and any(e is col for e in sel.expressions):   # the array being unnested is not one of its own fields
        return _resolve(col, scope.parent, facts, depth + 1)
    if isinstance(sel, exp.Unnest):
        # UNNEST(arr) AS x: x is an element of the array column(s), which are resolved on their own
        if col.name.lower() in (_unnest_names(sel) or ()):
            off = sel.args.get("offset")
            off_name = (off.name if isinstance(off, exp.Identifier) else "offset").lower() if off else None
            if off_name and col.name.lower() == off_name:
                dkey = ("_derived", ("unnest_offset", id(sel)))
                facts.vote(dkey, "integer", 3)
                return [dkey]
            arr_keys = _unnest_array_keys(sel, n, scope, facts, depth)
            if arr_keys:
                return _extend_field_keys(arr_keys, ("[]",), facts)
            return []
        _names_u = _unnest_names(sel)
        if (col.table and _names_u and col.table.lower() in _names_u) or (_usage_infer() and _names_u is None):
            # UNNEST(arr) AS e: `e.field` reads a field of the array's element struct (without an alias: opt-in)
            arr_keys = _unnest_array_keys(sel, n, scope, facts, depth)
            if arr_keys:
                return _extend_field_keys(arr_keys, ("[]", col.name), facts)
        facts.problems.append(f"column {col.name} not found in unnest {n}")
        return []
    while isinstance(sel, exp.Subquery):
        sel = sel.this
    if isinstance(sel, exp.SetOperation):
        branches = _branch_scopes(s)
        if not branches:
            facts.problems.append(f"column {col.name} not found in set operation {n}")
            return []
        # a set operation takes its column names from the first branch; the others line up by position
        pos = None if sel.args.get("by_name") else _set_column_position(sel, col.name)
        keys = [_resolve_in(col, (n, b), b, facts, depth + 1) if pos is None
                else _resolve_at(pos, col, n, b, facts, depth + 1) for b in branches]
        for a, b in zip(keys, keys[1:]):
            facts.links.extend((x, y) for x in a[:1] for y in b[:1])   # branches line up by position: same kind
        return [k for ks in keys for k in ks]
    alias_cols = _alias_columns(s)
    if alias_cols is not None:
        for idx, ac in enumerate(alias_cols):
            if ac.lower() == col.name.lower() and idx < len(getattr(sel, "expressions", [])):
                return _resolve_projected_expr(sel.expressions[idx], s, n, col.name, facts, depth)
        facts.problems.append(f"column {col.name} not found in derived table {n}")
        return []
    # Check explicit projections before SELECT * so window/computed aliases (e.g. `SELECT *, ROW_NUMBER() ... AS rn`)
    # resolve to their own expressions rather than being misattributed to the underlying table.
    has_star = False
    star_tables: list[str] = []
    for proj in getattr(sel, "expressions", []):
        if isinstance(proj, exp.Star):
            has_star = True
            continue
        if isinstance(proj, exp.Column) and isinstance(proj.this, exp.Star):
            if proj.table:
                star_tables.append(proj.table)
            else:
                has_star = True
            continue
        if proj.alias_or_name == col.name:
            return _resolve_projected_expr(proj, s, n, col.name, facts, depth)
    # unquoted names are case-insensitive in SQL: `SELECT id AS id` is read back as `Id`
    for proj in getattr(sel, "expressions", []):
        if not isinstance(proj, exp.Star) and proj.alias_or_name.lower() == col.name.lower():
            return _resolve_projected_expr(proj, s, n, col.name, facts, depth)
    if has_star:
        return _resolve(exp.column(col.name), s, facts, depth + 1)
    if star_tables:
        if len(star_tables) == 1:
            return _resolve(exp.column(col.name, table=star_tables[0]), s, facts, depth + 1)
        # `a.*, b.*`: the column belongs to whichever lists it; the others are not asked
        owners = [st for st in star_tables if _lists_column(s, st, col.name)] or star_tables
        keys = []
        for st in owners:
            keys.extend(_resolve(exp.column(col.name, table=st), s, facts, depth + 1))
        if keys or owners != star_tables:
            return keys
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


def _set_column_position(sel, name: str) -> int | None:
    """Position of `name` in the first branch of a set operation, or None when positions cannot be trusted (a star)."""
    from sqlglot import exp
    while isinstance(sel, (exp.SetOperation, exp.Subquery)):
        sel = sel.this
    projections = getattr(sel, "expressions", [])
    if any(isinstance(p, exp.Star) or (isinstance(p, exp.Column) and isinstance(p.this, exp.Star)) for p in projections):
        return None
    return next((i for i, p in enumerate(projections) if p.alias_or_name.lower() == name.lower()), None)


def _resolve_at(pos: int, col, n: str, branch, facts: _Facts, depth: int):
    """Resolve the column at `pos` of one set operation branch, which may be a set operation itself."""
    from sqlglot import exp
    sel = branch.expression
    while isinstance(sel, exp.Subquery):
        sel = sel.this
    if isinstance(sel, exp.SetOperation):
        return [k for b in _branch_scopes(branch) for k in _resolve_at(pos, col, n, b, facts, depth + 1)]
    projections = getattr(sel, "expressions", [])
    if pos >= len(projections) or any(isinstance(p, exp.Star) or (isinstance(p, exp.Column) and isinstance(p.this, exp.Star))
                                      for p in projections[:pos + 1]):
        return _resolve_in(col, (n, branch), branch, facts, depth)
    return _resolve_projected_expr(projections[pos], branch, n, col.name, facts, depth)


def _branch_scopes(scope) -> list:
    """Scopes of the branches of a set operation (`union_scopes` in older sqlglot, `set_operation_scopes` in newer)."""
    return list(getattr(scope, "set_operation_scopes", None) or getattr(scope, "union_scopes", None) or [])


def _alias_columns(scope):
    """Explicit column list on a CTE or derived table (`WITH c(a, b) AS (...)`), else None."""
    parent = getattr(scope.expression, "parent", None)
    alias = parent.args.get("alias") if parent is not None else None
    cols = [c.name for c in (alias.columns if alias is not None else [])]
    return cols or None


def _star_names(sel, scope, declared: dict, depth: int):
    """Lower-cased names a `*` / `t.*` projection of `sel` expands to, when every source it covers is a table whose
    columns are all declared or a derived table with a known projection; else None."""
    from sqlglot import exp
    if depth > 8 or scope is None:
        return None
    srcs = getattr(scope, "selected_sources", None) or {}
    names: set = set()
    for proj in sel.expressions:
        stars = [x for x in proj.find_all(exp.Star) if not isinstance(x.parent, exp.Count)]
        if not stars:
            names.add(proj.alias_or_name.lower())
            continue
        if any(proj.args.get(k) or (isinstance(proj, exp.Column) and isinstance(proj.this, exp.Star)
                                     and proj.this.args.get(k))
               for k in ("except", "except_", "replace", "replace_", "rename", "rename_")):
            return None
        if isinstance(proj, exp.Star):
            wanted = list(srcs.items())
        elif isinstance(proj, exp.Column) and isinstance(proj.this, exp.Star) and proj.table and proj.table in srcs:
            wanted = [(proj.table, srcs[proj.table])]
        else:
            return None
        if not wanted:
            return None
        for _, (_, src) in wanted:
            if isinstance(src, exp.Table):
                cols = declared.get(src.name) if src.name in declared else declared.get(src.name.lower())
                if not cols:
                    return None
                names.update(c.lower() for c in cols)
            else:
                sub = _known_projection(src, declared, depth + 1)
                if sub is None:
                    return None
                names.update(sub)
    return names


def _known_projection(scope, declared: dict | None = None, depth: int = 0):
    """Lower-cased output names of a derived table whose projection list is fully known, else None.
    With `declared` ({table: {column: kind}}, tables whose columns are all known), `SELECT *` over such tables, or over
    derived tables whose names are known, is expanded too."""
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
        knowns = [_known_projection(b, declared, depth + 1) for b in branches]
        if not branches or any(k is None for k in knowns):
            return None
        return set().union(*knowns)
    if not isinstance(sel, exp.Select):
        return None
    names = set()
    for proj in sel.expressions:
        if any(not isinstance(x.parent, exp.Count) for x in proj.find_all(exp.Star)):
            # *, t.*: known when every covered source is a derived table with known names, or a declared table
            return _star_names(sel, scope, declared or {}, depth)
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


def _possible_owners(name, cands, scope, declared: dict | None = None):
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
            if declared and src.name in declared:
                if low in {c.lower() for c in declared[src.name]}:
                    shows.append((n, src))
            else:
                maybe.append((n, src))
            continue
        known = _known_projection(src, declared)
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


def _subquery_fields(scope, facts: _Facts) -> None:
    """`(SELECT value FROM ..).string_value`: the field is read from what the subquery returns, so it belongs to
    that column's type."""
    from sqlglot import exp
    if not isinstance(scope.expression, exp.Select):
        return
    inner_scopes = {id(c.expression): c for c in scope.subquery_scopes}
    for dot in scope.expression.find_all(exp.Dot):
        if isinstance(dot.parent, exp.Dot) or dot.find_ancestor(exp.Select) is not scope.expression:
            continue
        fields, node = [], dot
        while isinstance(node, exp.Dot):
            fields.insert(0, node.expression.name)
            node = node.this
        while isinstance(node, (exp.Paren, exp.Subquery)):
            node = node.this
        inner = inner_scopes.get(id(node))
        if inner is None or len(node.expressions) != 1:
            continue
        col = node.expressions[0]
        col = col.this if isinstance(col, exp.Alias) else col
        if not isinstance(col, exp.Column):
            continue
        _extend_field_keys(_resolve(col, inner, facts), tuple(fields), facts)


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
    # sqlglot can list a column of a derived table nested in a WHERE subquery (EXISTS / IN) under the outer scopes
    # too, where it is then resolved against the wrong FROM ("column reason not found in derived table claims").
    # A column whose own SELECT is some scope's expression is resolved in that scope only.
    owner: dict = {}
    for scope in facts.scopes:
        for col in scope.columns:
            if col.find_ancestor(exp.Select) is scope.expression:
                owner[id(col)] = scope
    for scope in root.traverse():
        # SELECT * (or t.*) over a physical table: columns unknown
        for star in scope.expression.find_all(exp.Star) if isinstance(scope.expression, exp.Select) else []:
            if star.find_ancestor(exp.Select) is not scope.expression or isinstance(star.parent, exp.Count):
                continue
            tbls = [s for s in scope.sources.values() if isinstance(s, exp.Table)]
            for t in tbls:
                facts.tables.add(t.name)
                facts.star.add(t.name)
        _subquery_fields(scope, facts)
        for col in scope.columns:
            if owner.get(id(col), scope) is not scope or _names_output(col, scope, facts.declared):
                continue
            if _names_select_alias(col, scope, facts):
                continue   # GROUP BY k / HAVING k / ORDER BY k after `expr AS k`: not an input column
            keys = _resolve(col, scope, facts)
            if facts.lateral_alias and any(k[0] != "_derived" for k in keys) and _may_be_select_alias(col, scope) \
                    and not _a_source_has(col.name, scope, facts):
                # a source column wins when there is one, else the SELECT's own alias: the SQL cannot say which,
                # and inventing the column made two different queries agree
                facts.problems.append(f"column {col.name} is also a SELECT alias, so it may not be an input column")
                continue
            for key in keys:
                if key[0] != "_derived":
                    facts.tables.add(key[0])
                facts.votes.setdefault(key, {})
                _evidence(col, key, scope, facts)


# dialects whose WHERE/ON/SELECT list cannot name a SELECT alias: a bare name there is always an input column
_NO_LATERAL_ALIAS = ("bigquery", "postgres", "mysql", "tsql", "oracle", "trino", "presto", "hive")


def _names_output(col, scope, declared: dict | None) -> bool:
    """A bare name in GROUP BY, HAVING, QUALIFY, ORDER BY or a window that is the alias of a SELECT item, while no
    source of the SELECT has a column of that name: `select date_trunc('week', d) as wk ... group by wk`. A table
    whose columns are not known could have it, so only sources known in full count."""
    from sqlglot import exp
    select = scope.expression
    if col.table or not isinstance(select, exp.Select) or col.find_ancestor(exp.Select) is not select:
        return False
    node = col
    while node.parent is not None and node.parent is not select:
        node = node.parent
    if node.arg_key not in ("group", "having", "qualify", "order", "windows"):
        return False
    low = col.name.lower()
    aliased = any(isinstance(p, exp.Alias) and p.alias.lower() == low for p in select.expressions)
    if not aliased or not scope.selected_sources:
        return False
    for _, (_, src) in scope.selected_sources.items():
        if isinstance(src, exp.Table):
            known = {c.lower() for c in declared[src.name]} if declared and src.name in declared else None
        else:
            known = _known_projection(src, declared)
        if known is None or low in known:
            return False
    return True


def _may_be_select_alias(col, scope) -> bool:
    """A bare name in WHERE, a JOIN condition or the SELECT list that is also the alias of a DIFFERENT expression."""
    from sqlglot import exp
    select = scope.expression
    if col.table or not isinstance(select, exp.Select) or col.find_ancestor(exp.Select) is not select:
        return False
    node = col
    while node.parent is not None and node.parent is not select:
        node = node.parent
    if node.arg_key not in ("where", "joins", "expressions"):
        return False   # GROUP BY, HAVING, ORDER BY are resolved as aliases already
    name = col.name.lower()
    return any(isinstance(e, exp.Alias) and e is not node and e.alias.lower() == name
               and not any(c.name.lower() == name for c in e.this.find_all(exp.Column))
               for e in select.expressions)


def _names_select_alias(col, scope, facts: _Facts) -> bool:
    """A bare name in GROUP BY, HAVING, QUALIFY or ORDER BY that is this SELECT's alias for something else.
    It is an input column only when a declared table in scope really has that name; otherwise inventing one would
    make the database group by the made-up column instead of the alias."""
    from sqlglot import exp
    select = scope.expression
    if col.table or not isinstance(select, exp.Select):
        return False
    node = col
    while node.parent is not None and node.parent is not select:
        node = node.parent
    if node.parent is not select or node.arg_key not in ("group", "having", "qualify", "order"):
        return False
    name = col.name.lower()
    if not any(isinstance(e, exp.Alias) and e.alias.lower() == name
               and not any(c.name.lower() == name for c in e.this.find_all(exp.Column))
               for e in select.expressions):
        return False
    return not _a_source_has(name, scope, facts)


def _a_source_has(name: str, scope, facts: _Facts) -> bool:
    """A declared table, CTE or subquery in scope has a column of this name, which the database takes before an alias."""
    from sqlglot import exp
    low = name.lower()
    for _, src in scope.selected_sources.values():
        if isinstance(src, exp.Table):
            if any(c.lower() == low for c in (facts.declared or {}).get(src.name, {})):
                return True
        elif any(n.lower() == low for n in getattr(src.expression, "named_selects", [])):
            return True
    return False


def _evidence(col, key, scope, facts: _Facts):
    from sqlglot import exp
    if key[0] == _QP_TABLE and isinstance(col.parent, exp.Min) and isinstance(col.parent.parent, exp.Select) \
            and isinstance(col.parent.parent.parent, exp.Subquery):
        col = col.parent.parent.parent    # the parameter's own place in the query decides its type
        outer = col.find_ancestor(exp.Select)
        scope = next((sc for sc in facts.scopes if sc.expression is outer), scope)
    p = col.parent
    while isinstance(p, exp.Paren):
        col, p = p, p.parent
    if isinstance(p, (exp.StrToDate, exp.StrToTime)) and p.this is col:
        facts.vote(key, "text", 6)   # PARSE_DATE(fmt, col) reads text, whatever the column's name suggests
    elif isinstance(p, (exp.Sum, exp.Avg, exp.Stddev, exp.Variance)):
        facts.vote(key, "number", 3)
    elif isinstance(p, (exp.Lower, exp.Upper, exp.Trim, exp.Length, exp.Substring, exp.Concat, exp.Like, exp.ILike, exp.DPipe,
                        exp.RegexpLike, exp.RegexpExtract)):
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
    elif isinstance(p, exp.Cast):
        k = _lit_kind(p)
        if k:
            facts.vote(key, k, 3)
    elif isinstance(p, (exp.Extract, exp.DateTrunc, exp.Year, exp.Month, exp.Day)) or type(p).__name__ in ("Hour", "Minute", "Second"):
        # Sub-day EXTRACT / DATE_TRUNC proves timestamp even if another expression casts to DATE.
        if _is_subday_temporal(p):   # a proof, not a vote: repeated CAST(x AS DATE) in both queries must not outweigh it
            facts.vote(key, "timestamp", 50)
        else:
            facts.vote(key, "date", 3)
    elif isinstance(p, exp.Timestamp) or type(p).__name__ == "TsOrDsToDatetime":
        facts.vote(key, "timestamp", 3)    # TIMESTAMP(x) / DATETIME(x): random text would only make both queries fail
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
        # A qualified name may belong to whichever scope defines its alias. A bare one can only come from this SELECT
        # or an enclosing one: trying unrelated scopes attributed CTE columns to whichever source table came first.
        candidates = [scope, *facts.scopes]
        if not other.table:
            candidates, outer = [scope], scope.parent
            while outer is not None and scope.is_correlated_subquery:
                candidates.append(outer)
                outer = outer.parent
        for sc in candidates:
            quiet = _Facts()
            quiet.params, quiet.declared = facts.params, facts.declared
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


def _build_struct_type(field_kinds: dict[tuple[str, ...], str], dialect: str | None = None) -> str | None:
    """Build a DuckDB nested type string from proven field paths, or None if invalid/conflicting."""
    from sqlglot import exp

    def render(mapping: dict[tuple[str, ...], str]) -> str | None:
        if () in mapping:
            if len(mapping) == 1:
                return _duck_type(mapping[()])
            # read whole in one place and by field in another: it is the struct the fields describe
            mapping = {p: k for p, k in mapping.items() if p}
        if list(mapping) == [("[]",)]:
            return f"{_duck_type(mapping[('[]',)])}[]"
        if any(p[0] == "[]" for p in mapping):
            sub = {p[1:]: k for p, k in mapping.items()}
            inner = render(sub)
            return f"{inner}[]" if inner else None
        grouped: dict[str, dict[tuple[str, ...], str]] = {}
        for path, kind in mapping.items():
            grouped.setdefault(path[0], {})[path[1:]] = kind
        parts = []
        for fname, sub in grouped.items():
            ty = render(sub)
            if ty is None:
                return None
            parts.append(f"{fname} {ty}")
        return f"STRUCT({', '.join(parts)})"

    duck_str = render(field_kinds)
    if not duck_str:
        return None
    try:
        exp.DataType.build(duck_str, dialect="duckdb")
    except Exception:
        return None
    return f"nested:{duck_str}"


def _infer_sql_schema_collect(*sqls: str, dialect: str | None = None, declared: dict | None = None) -> tuple[dict | None, list, list[str]]:
    """Return (schema_or_none, notes, problems_list) without stopping on the first inference problem."""
    try:
        import sqlglot
    except ImportError as exc:
        return None, [], ["inferring a schema needs sqlglot (pip install sqlglot), or pass --schema FILE"]
    try:
        if len(sqls) == 2:
            sqls = _render_jinja_pair(sqls[0], sqls[1])
        else:
            sqls = tuple(_render_jinja(x) for x in sqls)
    except InferenceError as exc:
        return None, [], [str(exc)]
    facts = _Facts()
    facts.tables.update(declared or {})
    facts.declared = dict(declared or {})
    facts.lateral_alias = dialect not in _NO_LATERAL_ALIAS
    all_trees: list = []
    parse_errors: list[str] = []
    for sql in sqls:
        try:
            trees = [t for t in sqlglot.parse(sql, read=dialect) if t is not None]
        except Exception as exc:
            parse_errors.append(f"could not read the SQL: {exc}")
            continue
        for tree in trees:
            try:
                _collect(tree, facts)
            except sqlglot.errors.OptimizeError as exc:
                # e.g. two unaliased subqueries in one FROM: sqlglot cannot tell the sources apart
                facts.problems.append(f"sqlglot could not resolve the sources of a SELECT ({exc.args[0] if exc.args else exc}); alias each subquery or pass --schema FILE")
        if not declared and any(t.find(sqlglot.exp.Pivot) is not None for t in trees):
            # the columns PIVOT/UNPIVOT produce would be taken for input columns and hide the real output: a wrong PASS
            facts.problems.append("the query uses PIVOT or UNPIVOT, so the input columns cannot be inferred safely")
        all_trees.extend(trees)
    if parse_errors:
        return None, [], list(dict.fromkeys(parse_errors + facts.problems))
    if facts.problems:
        return None, [], list(dict.fromkeys(facts.problems))
    if not facts.tables:
        why = _tableless_problem(all_trees, facts)
        if why:
            return None, [], [f"no table is read by the SQL and it cannot be run on its own ({why}). Pass --schema FILE."]
        return {}, ["the SQL reads no table: it was run once with no inputs"], []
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
    # first-appearance order, never set order: table and column order decide which inputs are generated
    for key in dict.fromkeys([*facts.votes, *(x for l in facts.links for x in l)]):
        groups.setdefault(find(key), []).append(key)
    kind_of = {}
    for members in groups.values():
        votes: dict = {}
        for m in members:
            for k, w in facts.votes.get(m, {}).items():
                votes[k] = votes.get(k, 0) + w
        if any(len(m) == 3 for m in members) and not votes:
            continue   # nested struct field / array element without evidence must not be guessed by name
        # name hints from every member decide ties and gaps (e.g. orders.customer_id = customers.id)
        kind = _decide(max((str(m[1]) for m in members), key=lambda n: bool(_INT_NAME.search(n) or _DATE_NAME.search(n))), votes)
        for m in members:
            kind_of[m] = kind
    nested_problems: list[str] = []
    usage_guesses: list[str] = []
    nested_kinds: dict[tuple[str, str], str] = {}
    for (t, c), paths in facts.struct_fields.items():
        if declared and t in declared and c in declared[t]:
            continue
        if paths == {("[]",)}:
            elem_kind = kind_of.get((t, c, ("[]",)))
            if elem_kind is not None:
                nested_kinds[(t, c)] = f"nested:{_duck_type(elem_kind)}[]"
            continue
        field_kinds: dict[tuple[str, ...], str] = {}
        missing = False
        for p in sorted(paths):
            fk = kind_of.get((t, c, p))
            if fk is None:
                if p == ("[]",):
                    missing = True
                    break
                field_name = ".".join(x for x in p if x != "[]")
                if _usage_infer():
                    fk = _decide(p[-1], {})   # opt-in: no evidence, so the field name decides (text when it says nothing)
                    usage_guesses.append(f"{t}.{c}.{field_name} {fk}")
                    field_kinds[p] = fk
                    continue
                from fixwitness.sqlreadings import only_passed_through
                if only_passed_through(sqls, dialect, p[-1]):   # carried to the output: any type gives the same answer
                    field_kinds[p] = _decide(p[-1], {})
                    continue
                nested_problems.append(f"struct field {c}.{field_name} has no provable type")
                missing = True
            else:
                field_kinds[p] = fk
        if not missing and field_kinds:
            built = _build_struct_type(field_kinds, dialect)
            if built is None:
                nested_problems.append(f"struct column {c} has conflicting field accesses")
            else:
                nested_kinds[(t, c)] = built
    if nested_problems:
        return None, [], list(dict.fromkeys(nested_problems))
    schema: dict = {}
    spellings: dict = {}   # a table holds one column per name whatever its case: merge what each spelling was used as
    for key in dict.fromkeys([*facts.votes, *kind_of]):
        if key[0] == "_derived" or len(key) != 2:
            continue
        spellings.setdefault((key[0], key[1].lower()), []).append(key)
    for keys in spellings.values():
        t, c = keys[0]
        votes: dict = {}
        for k in keys:
            for kind, n in facts.votes.get(k, {}).items():
                votes[kind] = votes.get(kind, 0) + n
        schema.setdefault(t, {})[c] = next((nested_kinds.get(k) or kind_of.get(k) for k in keys
                                            if nested_kinds.get(k) or kind_of.get(k)), None) or _decide(c, votes)
    for (t, c), nk in nested_kinds.items():
        schema.setdefault(t, {})[c] = nk
    for t, cols in (declared or {}).items():
        extra = sorted(set(schema.get(t, {})) - set(cols))
        if extra:
            return None, [], [f"the function body reads {', '.join(extra)}, which is not a declared parameter"]
        schema[t] = dict(cols)   # declared types only: never an inferred or guessed kind
    star_notes: list[str] = []
    expanded_tables: set[str] = set()
    ctx = _STAR_CTX.get()
    if not declared and facts.star and ctx is not None and ctx.get("star_active"):
        from fixwitness import starcols
        ctx["inferred_star"].clear()
        ctx["star_unresolved_msg"] = None
        parts = [q.strip().rstrip(";") for q in ctx.get("sqls", ()) if q and q.strip()]
        joined = ";\n".join(parts)
        manifest = ctx.get("manifest_new") if ctx.get("manifest_new") is not None else ctx.get("manifest_old")
        exp_map = starcols.expand(ctx.get("project_old"), ctx.get("project_new"), manifest, ctx.get("model_name"), joined, dialect=dialect)
        exp_low = {k.lower(): v for k, v in exp_map.items()}
        unresolved: list[str] = []
        for t in sorted(facts.star):
            cols = exp_low.get(t.lower())
            if cols:
                expanded_tables.add(t)
                old_tbl = schema.get(t, {})
                old_low = {k.lower(): (k, v) for k, v in old_tbl.items()}
                new_tbl: dict[str, str] = {}
                used_low: set[str] = set()
                for c in cols:
                    cl = c.lower()
                    if cl in old_low:
                        orig_k, kind = old_low[cl]
                        new_tbl[orig_k] = kind
                        used_low.add(cl)
                    else:
                        new_tbl[c] = "text"
                        star_notes.append(f"column {t}.{c} passes through SELECT * and is not read by any query: generated as text")
                for orig_k, kind in old_tbl.items():
                    if orig_k.lower() not in used_low:
                        new_tbl[orig_k] = kind
                schema[t] = new_tbl
            elif not schema.get(t):
                unresolved.append(t)
            else:
                ctx["inferred_star"].add(t)
        if unresolved:
            tlist = ", ".join(unresolved)
            tmpl = ctx.get("emit_schema_template")
            if tmpl:
                starcols.write_schema_template(tmpl, schema, unresolved)
                tail = f"(a template with the names you do know is at {tmpl})"
            else:
                tail = "(a template with the names you do know is available with --emit-schema-template FILE)"
            msg = (f"SELECT * over {tlist} and its columns are not documented in the manifest "
                   f"or readable from its model. Fix: add the columns to the model's yml or pass --schema FILE {tail}")
            ctx["star_unresolved_msg"] = msg
            return None, [], [msg]
    bare = sorted(t for t in facts.tables if not schema.get(t))
    if bare:
        return None, [], [f"table(s) {', '.join(bare)} are read only with SELECT * or without named columns, "
                          "so their columns cannot be inferred. Pass --schema FILE (CREATE TABLE statements)."]
    notes = [f"schema INFERRED from the SQL (not from your real tables): "
             + "; ".join(f"{t}({', '.join(f'{c} {k}' for c, k in sorted(cols.items()))})" for t, cols in sorted(schema.items()))]
    starred = sorted(facts.star - expanded_tables)
    if starred:
        notes.append(f"SELECT * on {', '.join(starred)}: only the columns the queries name are generated")
    notes.extend(star_notes)
    if usage_guesses:
        notes.append("--infer-from-usage: types GUESSED from field names, no evidence in the SQL: " + "; ".join(usage_guesses)
                     + ". A PASS holds only for these assumed types.")
    # Table/column order must not depend on set iteration (PYTHONHASHSEED): the generator draws
    # inputs in schema order, so an unordered schema gave a different verdict on each run.
    schema = {t: dict(sorted(cols.items())) for t, cols in sorted(schema.items())}
    return schema, notes, []


def infer_sql_schema(*sqls: str, dialect: str | None = None, declared: dict | None = None) -> tuple[dict, list]:
    """({table: {column: kind}}, notes). Raises InferenceError when the schema cannot be inferred with confidence.
    `declared` ({table: {column: kind}}) pins tables whose columns are KNOWN (function parameters with their declared
    types): those kinds are never inferred, and a query reading another column of such a table is refused."""
    schema, notes, problems = _infer_sql_schema_collect(*sqls, dialect=dialect, declared=declared)
    if problems:
        if len(problems) == 1 and (
            problems[0].startswith(("inferring a schema", "could not read the SQL:", "no table is read", "the function body reads", "table(s) ", "SELECT * over "))
            or problems[0].startswith("Jinja ")
            or problems[0].startswith("unclosed Jinja ")
            or problems[0].startswith("ambiguous table name ")
        ):
            raise InferenceError(problems[0])
        raise InferenceError("; ".join(problems) + ". Pass --schema FILE (CREATE TABLE statements).")
    return schema, notes


# ---------------------------------------------------------------- files that are not a plain query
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


_QP_TABLE = "fw_query_params"


def _is_named_param(prm) -> bool:
    from sqlglot import exp
    return isinstance(prm.this, exp.Var) and bool(prm.this.name) and not isinstance(prm.parent, exp.Parameter)


def _param_subquery(name: str):
    """`(SELECT MIN(<name>) FROM fw_query_params)`: a scalar that is NULL when the table is empty and never an error."""
    from sqlglot import exp
    col = exp.column(exp.to_identifier(name), table=exp.to_identifier(_QP_TABLE))
    sel = exp.select(exp.Min(this=col)).from_(exp.to_table(_QP_TABLE))
    return exp.Subquery(this=sel)


def _table_key(tbl) -> str:
    return "__".join(p for p in (tbl.catalog, tbl.db, tbl.name) if p).lower()


def _normalize_queries(old_text: str, new_text: str, dialect: str | None):
    """(old_text, new_text, notes, unsure_reason). unsure_reason is a plain sentence when the pair cannot be compared as written."""
    old_text, new_text, external = _replace_external_queries(old_text, new_text, dialect)
    old_text, new_text, safe = _drop_safe_prefix(old_text, new_text, dialect)
    external += safe
    old_text, new_text, notes, why = _normalize_parsed(old_text, new_text, dialect)
    return old_text, new_text, external + notes, why


_EXTERNAL_QUERY = re.compile(
    r"""\bEXTERNAL_QUERY\s*\(\s*(?P<conn>"[^"]*"|'[^']*')\s*,\s*""" + "(?P<q>\"\"\"|'''|\"|')" + r"""(?P<sql>.*?)(?P=q)\s*\)""",
    re.I | re.S)


def _replace_external_queries(old_text: str, new_text: str, dialect: str | None):
    """BigQuery EXTERNAL_QUERY(connection, "sql") runs on another server. When both versions send the same text to the
    same connection, what it returns is an input like any table, so it becomes one. A changed remote query is left as is."""
    if (dialect or "").lower() != "bigquery":
        return old_text, new_text, []
    calls = [[(m["conn"][1:-1], " ".join(m["sql"].split())) for m in _EXTERNAL_QUERY.finditer(t)]
             for t in (old_text, new_text)]
    if not calls[0] or sorted(calls[0]) != sorted(calls[1]):
        return old_text, new_text, []
    names = {call: f"external_query_{i + 1}" for i, call in enumerate(dict.fromkeys(calls[0]))}
    out = [_EXTERNAL_QUERY.sub(lambda m: names[(m["conn"][1:-1], " ".join(m["sql"].split()))], t)
           for t in (old_text, new_text)]
    return out[0], out[1], ["EXTERNAL_QUERY was not run: both versions send the same remote query, so its result is a "
                            "generated input table (" + ", ".join(names.values()) + ")"]


_SAFE_PREFIX = re.compile(r"\bSAFE\.(?=([A-Za-z_]\w*)\s*\()", re.I)


def _drop_safe_prefix(old_text: str, new_text: str, dialect: str | None):
    """BigQuery SAFE.fn(...) is fn(...) with errors turned into NULL, and it does not translate. It is dropped unless
    one version calls a function with it and the other without: that difference is what SAFE is for, so it stays."""
    if (dialect or "").lower() != "bigquery":
        return old_text, new_text, []
    safe = [{n.lower() for n in _SAFE_PREFIX.findall(t)} for t in (old_text, new_text)]
    if not safe[0] | safe[1]:
        return old_text, new_text, []
    for mine, theirs, text in ((safe[0], safe[1], new_text), (safe[1], safe[0], old_text)):
        for name in mine - theirs:
            if re.search(rf"(?<!\.)\b{name}\s*\(", text, re.I):
                return old_text, new_text, []
    out = [_SAFE_PREFIX.sub("", t) for t in (old_text, new_text)]
    return out[0], out[1], ["the SAFE. prefix was dropped from both versions: an input that makes BigQuery return NULL "
                            "there is not reproduced"]


def _normalize_parsed(old_text: str, new_text: str, dialect: str | None):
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
    # 4. named query parameters (@name): one value per input, shared by old and new, read from a generated one-row-or-more table
    params = sorted({prm.this.name for tree in sides for prm in tree.find_all(exp.Parameter) if _is_named_param(prm)})
    if params:
        for i, tree in enumerate(sides):
            for prm in list(tree.find_all(exp.Parameter)):
                if _is_named_param(prm):
                    prm.replace(_param_subquery(prm.this.name))
            changed[i] = True
        notes.append("query parameter(s) " + ", ".join("@" + n for n in params) + " are generated like a column and varied across "
                     "inputs; old and new always get the same value (the value type is inferred from how the parameter is used)")
    if not any(changed):
        return old_text, new_text, [], None
    out = [tree.sql(dialect=dialect) if c else text for tree, c, text in zip(sides, changed, (old_text, new_text))]
    return out[0], out[1], notes, None


# ---------------------------------------------------------------- the `verify` command

# The wording of `fixwitness verify --help` lives here, in one place. When a status changes, change it here and in
# the "Check one change" table of README.md (the only two places that list the statuses).
VERIFY_HELP_DESCRIPTION = (
    "Compare OLD and NEW, two standalone .sql files or two standalone .py files, on generated inputs. "
    "No dbt project and no git repository are needed. SQL runs on DuckDB (inputs from --schema or inferred from "
    "the queries); Python compares the old and new functions on inputs built from --schema."
)
VERIFY_HELP_EPILOG = (
    "SQL status and exit code: PASS 0 | FAIL_DIVERGENCE 1 | ORDER_DIVERGENCE 1 | NEEDS_SCHEMA 2 | UNSURE 2 | usage error 2.\n"
    "Python verdict and exit code: PASS 0 | FAIL 1 | anything else (INCONCLUSIVE, error) 2.\n"
    "ORDER_DIVERGENCE: the same rows, in a different order. WARN_FINOPS lines (CROSS_PRODUCT, FAN_OUT, "
    "DROPPED_PARTITION_FILTER) are advisory and never change the status or the exit code.\n"
    "PASS means no difference on the generated inputs, not a formal proof. NEEDS_SCHEMA and UNSURE mean nothing "
    "was run or no verdict was given on purpose; they are neither a pass nor a fail.\n"
    "SQL options --dialect, --max-cases, --seed, --no-prove and --emit-repro apply to .sql only; --schema, --ordered, "
    "--proof and --json apply to both. Replay a SQL proof with `fixwitness sql-equiv --replay FILE`."
)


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


_NULL_ORDER_REASON = ("ORDER BY in a window or with LIMIT without NULLS FIRST/LAST: "
                      "NULL ordering differs between engines")
# sqlglot's names for the three ways engines sort NULLs when the SQL does not say
_NULL_ORDERINGS = {
    "nulls_are_small": "NULLs first when ascending, last when descending (BigQuery, MySQL, SQL Server, Spark, Databricks)",
    "nulls_are_large": "NULLs last when ascending, first when descending (Postgres, Snowflake, Redshift, Oracle)",
    "nulls_are_last": "NULLs always last (DuckDB)",
}


def _null_order_variants(old_text: str, new_text: str, dialect: str | None) -> list | None:
    """(convention, old, new) with every ORDER BY key given an explicit NULL position, one per convention that
    can apply: only the warehouse's own when a dialect is named, all three otherwise (duplicates dropped).
    None when either query does not parse."""
    import sqlglot
    from sqlglot import exp
    from sqlglot.dialects.dialect import Dialect
    if any(re.search(r"nulls\s+(first|last)", t, re.I) for t in (old_text, new_text)):
        return None   # a NULL position the user wrote is kept as written: never overwrite it, so no run
    try:
        trees = [sqlglot.parse_one(t, read=dialect or None) for t in (old_text, new_text)]
        convs = [Dialect.get_or_raise(dialect).NULL_ORDERING] if dialect else list(_NULL_ORDERINGS)
    except Exception:
        return None
    out, seen = [], set()
    for conv in convs:
        if conv not in _NULL_ORDERINGS:
            return None
        texts = []
        for tree in trees:
            t = tree.copy()
            for o in list(t.find_all(exp.Ordered)):
                desc = bool(o.args.get("desc"))
                first = (not desc) if conv == "nulls_are_small" else (desc if conv == "nulls_are_large" else False)
                # written out in full: sqlglot leaves out a NULL position equal to the dialect's default, and the
                # engine that runs the check may have another default
                o.replace(exp.Var(this=f"{o.this.sql(dialect=dialect or None)} {'DESC' if desc else 'ASC'} "
                                       f"NULLS {'FIRST' if first else 'LAST'}"))
            texts.append(t.sql(dialect=dialect or None))
        if tuple(texts) not in seen:
            seen.add(tuple(texts))
            out.append((conv, texts[0], texts[1]))
    return out


def _run_null_orders(variants: list, check, strict: bool = False) -> tuple:
    """Run `check(old, new)` per convention. A difference under any convention is the verdict (it is real on the
    engines that sort NULLs that way); a pass needs every convention to pass; otherwise the first other result.
    With strict=True and more than one convention, "different" needs every convention to differ."""
    results = [(conv, o, n, check(o, n)) for conv, o, n in variants]
    runs = [{"convention": conv, "verdict": r.get("verdict")} for conv, _, _, r in results]
    diff = [x for x in results if x[3].get("verdict") == "different"]
    if diff and strict and len(results) > 1 and len(diff) < len(results):
        conv, o, n, rec = diff[0]
        rec = _strip_counterexample(rec)
        rec["verdict"] = "unverified"
        desc = ", ".join(re.sub(r"^NULLs\s+", "", _NULL_ORDERINGS[x[0]]) for x in diff)
        note = f"NULL ordering: differs only when NULLs sort {desc}; name --dialect to settle it"
    elif diff:
        conv, o, n, rec = diff[0]
        note = (f"NULL ordering: differs with {_NULL_ORDERINGS[conv]}; ran each way engines sort NULLs: "
                + ", ".join(f"{r['convention']}={r['verdict']}" for r in runs))
    elif all(x[3].get("verdict") == "equivalent" for x in results):
        conv, o, n, rec = results[-1]
        note = "NULL ordering: same result under each way checked: " + "; ".join(_NULL_ORDERINGS[r["convention"]] for r in runs)
    else:
        conv, o, n, rec = next(x for x in results if x[3].get("verdict") != "equivalent")
        note = "NULL ordering: no verdict under " + _NULL_ORDERINGS[conv]
    rec = dict(rec)
    rec["null_order_runs"] = runs
    rec["notes"] = list(rec.get("notes") or []) + [note]
    return rec, o, n


_CE_KEYS = ("old_rows", "new_rows", "old_result", "new_result", "witness", "witness_rows", "diff")


def _strip_counterexample(rec: dict) -> dict:
    out = dict(rec)
    for k in list(out):
        if k.startswith("counterexample") or k in _CE_KEYS:
            out.pop(k, None)
    return out


def _tie_sensitive(texts: list, dialect: str | None) -> bool:
    """Window ORDER BY, QUALIFY, or any SELECT with both ORDER BY and LIMIT (parse errors -> True)."""
    import sqlglot
    from sqlglot import exp
    from fixwitness import whrules
    if whrules.tie_sensitive(texts, dialect):
        return True
    for t in texts:
        try:
            trees = [tr for tr in sqlglot.parse(t, read=dialect or None) if tr is not None]
        except Exception:
            return True
        for tree in trees:
            for sel in tree.find_all(exp.Select):
                if sel.args.get("order") is not None and sel.args.get("limit") is not None:
                    return True
    return False


def _two_orders(check):
    """Wrap `check(old, new)` to run once as generated and once with rows reversed."""
    from fixwitness import whrules

    def _run(o: str, n: str) -> dict:
        f = check(o, n)
        with whrules.reversed_rows():
            b = check(o, n)
        fv = f.get("verdict")
        bv = b.get("verdict")
        runs = [f"as generated: {fv}", f"reversed: {bv}"]
        if fv == bv and fv in ("equivalent", "different"):
            rec = dict(f)
            rec["tie_order_runs"] = runs
            return rec
        if {fv, bv} == {"equivalent", "different"}:
            rec = _strip_counterexample(f)
            rec["verdict"] = "unverified"
            rec["detail"] = (
                f"tie order: {fv} with rows as generated but {bv} with rows reversed, "
                "so the result depends on how the warehouse breaks ties"
            )
            rec["tie_order_runs"] = runs
            return rec
        chosen = f if fv not in ("equivalent", "different") else b
        rec = dict(chosen)
        rec["tie_order_runs"] = runs
        return rec

    return _run


def _project_integer_columns(graph: dict | None, root, schema: dict) -> dict[str, set[str]]:
    """Columns per schema table that hold integers per dbt yml data_type, seed types/CSV, or model integer casts."""
    try:
        if not isinstance(graph, dict) or not isinstance(schema, dict):
            return {}
        import csv
        from pathlib import Path
        from fixwitness import sqlequiv
        nodes = graph.get("nodes") or {}
        sources = graph.get("sources") or {}
        if not isinstance(nodes, dict) or not isinstance(sources, dict):
            return {}
        tmap = {t.lower(): t for t in schema if isinstance(t, str)}
        if not tmap:
            return {}
        int_val_re = re.compile(r"[+-]?\d{1,18}")
        int_type_end_re = re.compile(r"\bas\s+(?:big|small|tiny)?int(?:eger)?\s*$", re.I)
        as_col_re = re.compile(r'\s+as\s+(?:"([A-Za-z_]\w*)"|([A-Za-z_]\w*)\b)', re.I)
        cast_start_re = re.compile(r"\bcast\s*\(", re.I)
        pg_cast_re = re.compile(
            r'::\s*(?:big|small|tiny)?int(?:eger)?\s+as\s+(?:"([A-Za-z_]\w*)"|([A-Za-z_]\w*)\b)',
            re.I,
        )
        out: dict[str, set[str]] = {}

        def _scan_raw_code(code: str, cmap: dict[str, str], found: set[str]) -> None:
            for m in pg_cast_re.finditer(code):
                cname = m.group(1) or m.group(2)
                actual = cmap.get(cname.lower())
                if actual is not None:
                    found.add(actual)
            n = len(code)
            for m in cast_start_re.finditer(code):
                open_idx = m.end() - 1
                depth = 1
                i = open_idx + 1
                in_sq = False
                while i < n and depth > 0:
                    ch = code[i]
                    if in_sq:
                        if ch == "'":
                            if i + 1 < n and code[i + 1] == "'":
                                i += 2
                                continue
                            in_sq = False
                    elif ch == "'":
                        in_sq = True
                    elif ch == "(":
                        depth += 1
                    elif ch == ")":
                        depth -= 1
                    i += 1
                if depth != 0:
                    continue
                close_idx = i - 1
                inner = code[open_idx + 1:close_idx]
                if not int_type_end_re.search(inner):
                    continue
                mc = as_col_re.match(code, close_idx + 1)
                if mc is None:
                    continue
                cname = mc.group(1) or mc.group(2)
                actual = cmap.get(cname.lower())
                if actual is not None:
                    found.add(actual)

        def _handle(node: dict, is_source: bool) -> None:
            if is_source:
                t_name = node.get("identifier") or node.get("name")
                rtype = "source"
            else:
                rtype = node.get("resource_type")
                if rtype not in ("model", "seed", "snapshot"):
                    return
                t_name = node.get("alias") or node.get("name")
            if not isinstance(t_name, str) or not t_name:
                return
            t_key = tmap.get(t_name.lower())
            if t_key is None:
                return
            cols_schema = schema.get(t_key) or {}
            cmap = {c.lower(): c for c in cols_schema if isinstance(c, str)}
            if not cmap:
                return
            found = out.setdefault(t_key, set())
            cols_meta = node.get("columns") or {}
            if isinstance(cols_meta, dict):
                for ck, meta in cols_meta.items():
                    if not isinstance(meta, dict):
                        continue
                    cname = meta.get("name") or ck
                    dt = meta.get("data_type")
                    if isinstance(cname, str) and isinstance(dt, str) and dt.strip():
                        actual = cmap.get(cname.lower())
                        if actual is not None and sqlequiv._kind_of_type(dt.strip()) == "integer":
                            found.add(actual)
            if rtype == "seed":
                typed: set[str] = set()
                cfg = node.get("config") or {}
                col_types = cfg.get("column_types") if isinstance(cfg, dict) else None
                if isinstance(col_types, dict):
                    for ck, dt in col_types.items():
                        if isinstance(ck, str):
                            typed.add(ck.lower())
                            if isinstance(dt, str) and dt.strip():
                                actual = cmap.get(ck.lower())
                                if actual is not None and sqlequiv._kind_of_type(dt.strip()) == "integer":
                                    found.add(actual)
                orig = node.get("original_file_path")
                if root is not None and isinstance(orig, str) and orig:
                    try:
                        csv_path = Path(root) / orig
                        if csv_path.is_file():
                            with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
                                reader = csv.DictReader(fh)
                                headers = reader.fieldnames or []
                                alive: dict[str, str] = {}
                                for h in headers:
                                    if isinstance(h, str):
                                        actual = cmap.get(h.strip().lower())
                                        if actual is not None and actual.lower() not in typed:
                                            alive[h] = actual
                                saw: set[str] = set()
                                for row_idx, row in enumerate(reader):
                                    if row_idx >= 20000 or not alive:
                                        break
                                    for h in list(alive):
                                        val = row.get(h)
                                        if val is None:
                                            continue
                                        s = val.strip()
                                        if not s:
                                            continue
                                        if int_val_re.fullmatch(s):
                                            saw.add(h)
                                        else:
                                            del alive[h]
                                for h in saw:
                                    if h in alive:
                                        found.add(alive[h])
                    except Exception:
                        pass
            elif rtype == "model":
                raw_code = node.get("raw_code")
                if isinstance(raw_code, str) and raw_code:
                    _scan_raw_code(raw_code, cmap, found)

        for node in nodes.values():
            if isinstance(node, dict):
                _handle(node, False)
        for snode in sources.values():
            if isinstance(snode, dict):
                _handle(snode, True)
        return {t: cols for t, cols in out.items() if cols}
    except Exception:
        return {}


# BigQuery array constructs whose DuckDB translation was checked against BigQuery's documented results
# UNNEST in FROM / CROSS JOIN / comma / LEFT JOIN (rows with an
# empty or NULL array drop out, or give one NULL row on LEFT JOIN, in both), array literals, GENERATE_ARRAY, and element
# access. Not covered, still gated: WITH OFFSET (0-based there, 1-based here), ARRAY_AGG (NULL elements error and the
# order is unspecified on BigQuery), JSON. Out-of-range OFFSET()/ORDINAL() is still caught by the transfer note.
BQ_TRANSLATE_ARRAYS = os.environ.get("FW_BQ_ARRAYS", "1") != "0"   # FW_BQ_ARRAYS=0 restores the strict gate


def _bq_array_translatable(node, schema: dict | None = None) -> bool:
    from sqlglot import exp
    if isinstance(node, exp.Unnest):
        if not node.args.get("offset"):
            return True
        from fixwitness.sql import shift_unnest_offsets
        top = node.root().copy()   # the check must not rewrite the tree being walked
        return shift_unnest_offsets(top, schema)
    return isinstance(node, (exp.Array, exp.Bracket))


def _bq_array_notes(texts: list) -> list:
    """One note when BigQuery array constructs were run through the translation instead of being gated."""
    try:
        import sqlglot
        from sqlglot import exp
        names = set()
        for text in texts:
            for tree in sqlglot.parse(text, read="bigquery"):
                for n in (tree.walk() if tree is not None else ()):
                    n = n[0] if isinstance(n, tuple) else n
                    if _bq_array_translatable(n):
                        names.add("UNNEST" if isinstance(n, exp.Unnest) else "array literal" if isinstance(n, exp.Array) else "array index")
        if names:
            return ["translated, not run on BigQuery: " + ", ".join(sorted(names)) + " mapped to DuckDB (checked against BigQuery's documented array behaviour by probes in benchmark/transfer)"]
    except Exception:
        pass
    return []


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
            if dialect == "bigquery" and len(notes) > 1:   # what bqexact emulates no longer keeps a verdict back
                from fixwitness import bqexact
                from fixwitness.transfer import PREFIX
                notes = bqexact.unhandled(notes, PREFIX) or [notes[0].rsplit("; ", 1)[0] + "; no construct known to differ was found in the SQL"]
            only_head = len(notes) == 1 and notes[0].endswith("no construct known to differ was found in the SQL")
            if only_head and _round_trips(texts, dialect):
                pass   # every construct maps to DuckDB through sqlglot and none is a known difference: run (the verdict keeps its transfer note)
            else:
                reasons += notes + (["sqlglot could not map every construct to DuckDB"] if only_head else [])
        elif dialect == "sqlite":
            from fixwitness import sqlite_rules
            reasons += sqlite_rules.gate_reasons(list(texts), schema)
        else:
            reasons.append(f"dialect {dialect}: a DuckDB result has not been measured against it")
    from fixwitness import semantics
    _kinds_by_name = semantics._kinds(schema)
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
                elif (dialect or "").lower() == "bigquery" and BQ_TRANSLATE_ARRAYS and _bq_array_translatable(node, schema):
                    continue   # proven equivalent in translation: noted, not gated
                elif (dialect or "").lower() == "bigquery" and isinstance(node, exp.Unnest) and node.args.get("offset"):
                    reasons.append("UNNEST ... WITH OFFSET: BigQuery offsets start at 0 and the offset name could not be shifted safely "
                                   "(it is also a column, an alias, repeated or qualified)")
                elif (dialect or "").lower() != "duckdb" and (
                        isinstance(node, (exp.JSONExtract, exp.JSONExtractScalar, exp.ParseJSON, exp.JSONObject, exp.JSONArray,
                                          exp.Array, exp.Unnest, exp.ArrayAgg, exp.Explode)) or isinstance(node, exp.Bracket)):
                    # (dialect duckdb: both sides run on the engine that produces the data, as for integer division below)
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
                    # A real division on every engine when either side is surely float (`100.0 * x / y`, AVG(x) / y,
                    # a float column ...); for SQLite, two known integers are translated to `//` instead (semantics.py).
                    def surely_float(n):
                        return floaty(n) or semantics.float_valued(n, _kinds_by_name)
                    translated = (dialect or "").lower() == "sqlite" and semantics.division_translatable(node, _kinds_by_name)
                    if (dialect or "").lower() != "duckdb" and not (surely_float(node.this) or surely_float(node.expression)
                                                                    or translated):
                        reasons.append("integer division: the result type of `/` on integers differs between engines")
                elif isinstance(node, exp.Order) and (dialect or "").lower() != "sqlite":   # sqlite: translated, see sqlite_rules
                    owner = node.parent
                    if isinstance(owner, (exp.Window, exp.Select)) and (isinstance(owner, exp.Window) or owner.args.get("limit")):
                        for o in node.expressions:
                            # sqlglot fills in nulls_first from the dialect, so the user's own text is what counts
                            if isinstance(o, exp.Ordered) and not re.search(r"nulls\s+(first|last)", text, re.I) and \
                                    not isinstance(o.this, exp.Literal):
                                reasons.append("ORDER BY in a window or with LIMIT without NULLS FIRST/LAST: "
                                               "NULL ordering differs between engines")
    return list(dict.fromkeys(reasons))


def _replays_clean_in_duckdb(script: str, counterexample: dict | None = None) -> bool:
    """Every statement runs, except that a query recorded as failing on these rows must fail the same way."""
    recorded = [str((counterexample or {}).get(k, "")) for k in ("old_result", "new_result")]
    try:
        import duckdb
        con = duckdb.connect()
        statements = duckdb.extract_statements(script)
    except Exception:
        return False
    for statement in statements:
        try:
            con.execute(statement).fetchall()
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"[:300]
            if error not in recorded:
                return False
    return True


import contextvars

_STAR_CTX: contextvars.ContextVar[dict | None] = contextvars.ContextVar("_star_ctx", default=None)


def _is_star_expr(expr) -> bool:
    from sqlglot import exp
    return isinstance(expr, exp.Star) or (isinstance(expr, exp.Column) and isinstance(expr.this, exp.Star))


def _output_order_uses_inferred_star(sql_text: str, dialect: str | None, inferred_star_tables: set[str]) -> bool:
    """True when the outermost SELECT's column order depends on `*` or `t.*` over an inferred star table."""
    if not inferred_star_tables:
        return False
    from sqlglot import exp, parse_one
    from sqlglot.optimizer.scope import build_scope
    try:
        root = build_scope(parse_one(sql_text, read=dialect))
    except Exception:
        return False
    if root is None:
        return False
    targets = {t.lower() for t in inferred_star_tables}

    def scope_uses(scope, seen: set[int]) -> bool:
        if id(scope) in seen:
            return False
        seen = seen | {id(scope)}
        sel = scope.expression
        while isinstance(sel, exp.Subquery):
            sel = sel.this
        if isinstance(sel, exp.SetOperation):
            return any(scope_uses(b, seen) for b in _branch_scopes(scope))
        if not isinstance(sel, exp.Select):
            return False
        for proj in sel.expressions:
            if not _is_star_expr(proj):
                continue
            if isinstance(proj, exp.Column) and proj.table:
                src = scope.selected_sources.get(proj.table)
                if src is None:
                    for k, v in scope.selected_sources.items():
                        if k.lower() == proj.table.lower():
                            src = v
                            break
                if src is None:
                    continue
                nodes = [src[1]]
            else:
                nodes = [v[1] for v in scope.selected_sources.values()]
            for node in nodes:
                if isinstance(node, exp.Table):
                    if node.name.lower() in targets:
                        return True
                elif scope_uses(node, seen):
                    return True
        return False

    return scope_uses(root, set())


def verify_sql(old_text: str, new_text: str, schema_text: str | None = None, dialect: str | None = None,
               max_cases: int = 200, seed: int = 1337, ordered: bool = False, prove: bool = True,
               project_old: str | None = None, project_new: str | None = None, model_name: str | None = None,
               manifest_old: str | None = None, manifest_new: str | None = None,
               dbt_parse: bool = False,
               emit_schema_template: str | None = None, shared_lineage: bool = False,
               null_order_runs: bool = False,
               window_runs: bool | None = None,
               usage_infer: bool = False, catalog: str | None = None,
               time_budget_seconds: float | None = None) -> dict:
    """Old vs new standalone SQL. Without `schema_text` the schema is inferred; if that is not possible the
    record's verdict is "unverified" and nothing was run."""
    ctx = {
        "project_old": project_old, "project_new": project_new,
        "manifest_old": manifest_old, "manifest_new": manifest_new or manifest_old,
        "model_name": model_name, "emit_schema_template": emit_schema_template,
        "sqls": (old_text, new_text), "star_active": False,
        "inferred_star": set(), "star_unresolved_msg": None, "usage_infer": usage_infer,
    }
    from fixwitness import sqlreadings
    pairs = sqlreadings.function_pairs(old_text, new_text, dialect)
    if pairs:
        per_function = sqlreadings.combined(pairs, lambda a, b: verify_sql(
            a, b, schema_text, dialect, max_cases, seed, ordered, prove, project_old, project_new, model_name, manifest_old,
            manifest_new, dbt_parse, emit_schema_template, shared_lineage, null_order_runs, window_runs, usage_infer,
            catalog, time_budget_seconds))
        if per_function is not None:
            return per_function
    ambiguous: dict = {}
    seen_token = sqlreadings.AMBIGUOUS.set(ambiguous)
    token = _STAR_CTX.set(ctx)
    try:
        from fixwitness.equiv.sql_adapter import time_budget
        with time_budget(time_budget_seconds):   # None or 0: no limit (the default for library callers)
            rec = _verify_sql_impl(old_text, new_text, schema_text, dialect, max_cases, seed, ordered, prove,
                                   project_old, project_new, model_name, manifest_old, manifest_new, dbt_parse,
                                   shared_lineage, null_order_runs, window_runs, catalog)
    finally:
        _STAR_CTX.reset(token)
        sqlreadings.AMBIGUOUS.reset(seen_token)
    _downgrade_vacuous_pass(rec)
    if rec.get("status") == "NEEDS_SCHEMA" and ambiguous and sqlreadings.OWNERS.get() is None and not schema_text:
        again = sqlreadings.every_owner(lambda: verify_sql(
            old_text, new_text, schema_text, dialect, max_cases, seed, ordered, prove, project_old, project_new, model_name,
            manifest_old, manifest_new, dbt_parse, emit_schema_template, shared_lineage, null_order_runs, window_runs,
            usage_infer, catalog, time_budget_seconds), rec, ambiguous)
        if again is not rec:
            return again
    if ctx.get("star_unresolved_msg") and rec.get("verdict") == "unverified":
        rec["status"] = "NEEDS_SCHEMA"
        rec["detail"] = f"nothing was run: {ctx['star_unresolved_msg']}"
    if rec.get("status") == "NEEDS_SCHEMA" and not (project_old or project_new or manifest_old or manifest_new):
        from fixwitness.outcolumns import changed_columns, only_layout_changed
        renamed = changed_columns(old_text, new_text, dialect)
        if only_layout_changed(old_text, new_text, dialect):
            rec.update(verdict="equivalent", status="PASS",
                       detail="only spacing or comments changed (read from the SQL; nothing was run)")
        elif renamed:
            rec.update(verdict="different", status="FAIL_DIVERGENCE", detail=renamed)
    return rec


VACUOUS_SHARE = 0.5


def _downgrade_vacuous_pass(rec: dict) -> None:
    """A PASS where most generated inputs made BOTH queries fail (a type clash in the inferred schema, an unsatisfiable
    constraint) rests on the few inputs that ran, and the inputs that reach a changed condition are often among the failed
    ones (found on real mimic-code: `age <= 50` -> `age < 50` read PASS with 283 of 335 inputs failed on both sides).
    That is no evidence: report UNSURE and say why. A proof (no inputs run) is not affected."""
    if rec.get("status") != "PASS":
        return
    try:
        run, failed = int(rec.get("inputs_run") or 0), int(rec.get("inputs_both_failed") or 0)
    except (TypeError, ValueError):
        return
    if run and failed > VACUOUS_SHARE * run:
        rec["status"] = "UNSURE"
        rec["verdict"] = "unverified"
        rec["detail"] = (f"nothing is proven: {failed} of {run} generated inputs made both queries fail (often a column "
                         "type the schema inference guessed wrong; pass --schema FILE), so the {} that ran may not reach "
                         "the changed code".format(run - failed))
        rec.setdefault("blockers", []).append({"stage": "vacuous", "reason": rec["detail"]})


def _lineage_projects(project_old, project_new, manifest_old, manifest_new, dbt_parse, dialect=None):
    """The dbt projects (with graph) for --shared-lineage when the render step did not need them."""
    from fixwitness import dbtrender
    mo = manifest_old
    mn = manifest_new or manifest_old
    try:
        if dbt_parse:
            if mo is None and project_old:
                mo = dbtrender.run_dbt_parse(project_old)
            if mn is None and project_new and project_new != project_old:
                mn = dbtrender.run_dbt_parse(project_new)
            elif mn is None:
                mn = mo
        po = dbtrender.Project(project_old, manifest=mo, sql_dialect=dialect) if (project_old or mo is not None) else None
        pn = (dbtrender.Project(project_new, manifest=mn, sql_dialect=dialect) if (project_new or mn is not None) else po) or po
    except Exception:  # unreadable manifest, no dbt: no graph, the caller reports UNSURE
        return None, None
    return po, pn


def _project_duckdb_dialect(project_old, project_new, manifest_old, manifest_new, dbt_parse) -> str | None:
    """"duckdb" when the dbt project's own warehouse is DuckDB (manifest adapter_type, else the profile's), else None.
    Only DuckDB is returned: a project on DuckDB runs its models on the engine that runs the check, so its SQL is read
    as DuckDB (`//`, `position(x in y)`) and no transfer to another warehouse is in question. Other adapters stay
    opt-in through --dialect."""
    if not (project_old or project_new or manifest_old or manifest_new):
        return None
    from pathlib import Path
    adapter = None
    try:
        for m in (manifest_old, manifest_new):
            if isinstance(m, dict):
                adapter = (m.get("metadata") or {}).get("adapter_type")
            elif m:
                import json
                adapter = (json.loads(Path(m).read_text(encoding="utf-8")).get("metadata") or {}).get("adapter_type")
            if adapter:
                break
        if not adapter:
            from fixwitness.dialect import profile_adapter
            from fixwitness.dbtmode import project_settings
            for proj in (project_old, project_new):
                if proj:
                    adapter, _ = profile_adapter(project_settings(Path(proj)).get("profile"), [Path(proj)])
                    if adapter:
                        break
    except Exception:
        return None
    return "duckdb" if (adapter or "").lower() == "duckdb" else None


def _verify_sql_impl(old_text: str, new_text: str, schema_text: str | None = None, dialect: str | None = None,
                     max_cases: int = 200, seed: int = 1337, ordered: bool = False, prove: bool = True,
                     project_old: str | None = None, project_new: str | None = None, model_name: str | None = None,
                     manifest_old: str | None = None, manifest_new: str | None = None,
                     dbt_parse: bool = False, shared_lineage: bool = False, null_order_runs: bool = False,
                     window_runs: bool | None = None, catalog: str | None = None) -> dict:
    """Inner implementation of verify_sql."""
    from fixwitness import focus, sqlequiv
    old_text, new_text, focus_note = focus.focus(old_text, new_text)
    from fixwitness.outcolumns import pipe_rename
    old_text, new_text = pipe_rename(old_text, dialect), pipe_rename(new_text, dialect)
    raw_old, raw_new = old_text, new_text
    if schema_text is not None and not schema_text.strip():
        schema_text = None   # a blank --schema file (a model that reads no table has nothing to declare): infer, as without it
    dialect_note = None
    if not dialect:
        dialect = _project_duckdb_dialect(project_old, project_new, manifest_old, manifest_new, dbt_parse)
        if dialect:
            dialect_note = "SQL read as DuckDB: the dbt project's adapter is duckdb (pass --dialect to override)"
    jinja_reasons, best_old, best_new = _collect_jinja_blockers(raw_old, raw_new)
    blockers: list[dict] = [{"stage": "jinja", "reason": r} for r in jinja_reasons]

    def best_effort_downstream(skip_inference: bool = False, schema_for_gate: dict | None = None):
        nonlocal blockers
        if not skip_inference and not schema_text and schema_for_gate is None:
            _, _, inf_probs = _infer_sql_schema_collect(best_old, best_new, dialect=dialect)
            blockers.extend({"stage": "inference", "reason": r} for r in inf_probs)
        g_schema = schema_for_gate or {}
        g_reasons = dialect_gate([best_old, best_new], dialect, g_schema)
        for r in g_reasons:
            if schema_for_gate is None and r.startswith("integer division:"):
                r = r + " (schema unknown)"
            blockers.append({"stage": "gate", "reason": r})

    render_notes: list = [dialect_note] if dialect_note else []
    if focus_note:
        render_notes.append(focus_note)
    _cfg_note = _config_change_note(raw_old, raw_new)
    if _cfg_note:
        render_notes.append(_cfg_note)
    render_fail = None
    lineage_projects = None
    from fixwitness import scriptunwrap
    _uo, _no = scriptunwrap.unwrap(old_text, dialect)
    _un, _nn = scriptunwrap.unwrap(new_text, dialect)
    if _no and _nn:
        old_text, new_text = _uo, _un
        render_notes.append(_nn)
    try:
        old_text, new_text = _render_jinja_pair(old_text, new_text)
    except InferenceError as exc:
        # opt-in second chance (--project): the dbt render step (project macros, vars, built-in type macros)
        from fixwitness import dbtrender
        try:
            if not (project_old or project_new):
                raise dbtrender.RenderError("")
            mo = manifest_old
            mn = manifest_new or manifest_old
            if dbt_parse:
                if mo is None and project_old:
                    mo = dbtrender.run_dbt_parse(project_old)
                if mn is None and project_new and project_new != project_old:
                    mn = dbtrender.run_dbt_parse(project_new)
                elif mn is None:
                    mn = mo
            _ctx = _STAR_CTX.get()
            if _ctx is not None:
                _ctx["manifest_old"] = mo
                _ctx["manifest_new"] = mn
            po = dbtrender.Project(project_old, manifest=mo, sql_dialect=dialect)
            pn = dbtrender.Project(project_new, manifest=mn, sql_dialect=dialect) if project_new else po
            lineage_projects = (po, pn)
            old_text, new_text = dbtrender.render_pair(raw_old, raw_new, po, pn, model_name)
            render_notes.append("rendered by the dbt render step (project macros and vars, no dbt run)")
            if po.manifest_path:
                render_notes.append(f"rendered with graph from {po.manifest_path} (no dbt run)")
            elif pn.manifest_path and pn.manifest_path != po.manifest_path:
                render_notes.append(f"rendered with graph from {pn.manifest_path} (no dbt run)")
        except dbtrender.RenderError as r_exc:
            if project_old or project_new:
                msg = str(r_exc)
                blocker = {"stage": "render", "reason": msg}
                if msg.startswith(("the dbt render step needs ", "dbt is not installed in this environment:")):
                    import re
                    m_fix = re.search(r"pip install 'fixwitness-data\[[^\]]+\]'", msg)
                    if m_fix:
                        blocker["kind"] = "missing_dependency"
                        blocker["fix"] = m_fix.group(0)
                blockers.append(blocker)
                render_fail = f"render step: {r_exc} (the built-in renderer said: {exc})"
            else:
                render_fail = str(exc)
    if render_fail is not None:
        try:
            _prepare(best_old, best_new, dialect)
            best_effort_downstream(skip_inference=False, schema_for_gate=None)
        except (NotAQuery, NotComparable) as c_exc:
            blockers.append({"stage": "classify", "reason": str(c_exc)})
            best_effort_downstream(skip_inference=True, schema_for_gate=None)
        return {"verdict": "unverified", "status": "UNSURE" if (project_old or project_new) else "NEEDS_SCHEMA",
                "detail": f"nothing was run: {render_fail}", "notes": [],
                "schema_source": "none", "warnings": [], "blockers": blockers}
    lineage_roots: list | None = []
    lineage_note = ""
    if shared_lineage:
        from fixwitness import sharedlineage
        if lineage_projects is None:
            lineage_projects = _lineage_projects(project_old, project_new, manifest_old, manifest_new, dbt_parse, dialect)
        old_text, new_text, lineage_roots, why = sharedlineage.inline_lineage(
            old_text, new_text, lineage_projects[0], lineage_projects[1], dialect, model_name)
        if why:
            return {"verdict": "unverified", "status": "UNSURE", "detail": why, "notes": [], "schema_source": "none",
                    "warnings": [], "blockers": [{"stage": "lineage", "reason": why}], "shared_lineage": True}
        if lineage_roots is None:
            lineage_roots, lineage_note = [], sharedlineage.NOTE_NOT_NEEDED
        else:
            lineage_note = sharedlineage.NOTE.format(roots=", ".join(lineage_roots))
    auto_schema = False
    _has_project = bool(project_old or project_new or manifest_old or manifest_new)
    if not schema_text and _has_project:
        from fixwitness import dbtschema
        _cat = dbtschema.find_catalog(catalog, (project_old, project_new), (manifest_old, manifest_new))
        if _cat is None:
            render_notes.append("no schema given and no catalog.json found: " + dbtschema.NO_CATALOG_HINT)
        else:
            try:
                _ddl, _why = dbtschema.schema_from_catalog(_cat, [old_text, new_text], dialect)
                if _ddl:
                    sqlequiv.parse_schema(_ddl, dialect)   # a type the check cannot read: fall back to inference
                    schema_text, auto_schema = _ddl, True
            except Exception as _exc:
                _ddl, _why = None, f"catalog.json types could not be read ({str(_exc)[:100]})"
            render_notes.append(_why + ("" if _ddl else "; the schema is inferred from the SQL instead"))
    _ctx = _STAR_CTX.get()
    if _ctx is not None:
        _ctx["sqls"] = (old_text, new_text)
        _ctx["star_active"] = True
    inferred_notes: list = []
    try:
        prep = _prepare(old_text, new_text, dialect)
    except NotAQuery as exc:
        blockers.append({"stage": "classify", "reason": str(exc)})
        if _ctx is not None:
            _ctx["star_active"] = False
        best_effort_downstream(skip_inference=True, schema_for_gate=None)
        return {"verdict": "unverified", "status": "UNSURE", "not_a_query": str(exc), "schema_source": "none", "notes": [],
                "detail": f"nothing was run: not a query, nothing to compare ({exc})", "blockers": blockers}
    except NotComparable as exc:
        blockers.append({"stage": "classify", "reason": str(exc)})
        if _ctx is not None:
            _ctx["star_active"] = False
        best_effort_downstream(skip_inference=True, schema_for_gate=None)
        return {"verdict": "unverified", "status": "UNSURE", "schema_source": "none", "notes": [],
                "detail": f"nothing was run: {exc}", "blockers": blockers}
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
        if schema_text:
            blockers.append({"stage": "inference", "reason": str(exc)})
        else:
            _, _, inf_probs = _infer_sql_schema_collect(old_text, new_text, dialect=dialect, declared=pinned)
            blockers.extend({"stage": "inference", "reason": r} for r in (inf_probs or [str(exc)]))
        best_effort_downstream(skip_inference=True, schema_for_gate=None)
        _hint = ""
        if _has_project and not schema_text:
            from fixwitness import dbtschema
            _hint = " Or " + dbtschema.NO_CATALOG_HINT + "."
        return {"verdict": "unverified", "status": "NEEDS_SCHEMA", "detail": f"nothing was run: {exc}{_hint}", "notes": [],
                "schema_source": "none", "warnings": [], "blockers": blockers}
    _scope_constraints = None
    if schema_text and not prep:
        from fixwitness.constraints import parse_constraints as _pc
        from fixwitness.scope import scope_schema
        _scope_constraints = _pc(schema_text, dialect)
        schema, _scope_note = scope_schema(schema, [old_text, new_text], dialect, _scope_constraints)
        if _scope_note:
            inferred_notes.append(_scope_note)
        if dialect == "sqlite":
            from fixwitness import sqlite_rules
            old_text, _n1 = sqlite_rules.rewrite(old_text, schema, _scope_constraints)
            new_text, _n2 = sqlite_rules.rewrite(new_text, schema, _scope_constraints)
            gate_texts = [sqlite_rules.rewrite(t, schema, _scope_constraints)[0] for t in gate_texts]
            inferred_notes.extend(dict.fromkeys(_n1 + _n2))
    _rule_projects = None
    if _has_project and not schema_text:
        try:
            _lp = lineage_projects
            if isinstance(_lp, tuple) and len(_lp) == 2 and (_lp[0] is not None or _lp[1] is not None):
                _rule_projects = _lp
            else:
                _rule_projects = _lineage_projects(project_old, project_new, manifest_old, manifest_new, dbt_parse)
            _po, _pn = _rule_projects
            if _po is not None and _pn is not None and getattr(_po, "graph", None) and getattr(_pn, "graph", None):
                _io = _project_integer_columns(_po.graph, project_old or getattr(_po, "root", None), schema)
                _in = _project_integer_columns(_pn.graph, project_new or project_old or getattr(_pn, "root", None), schema)
                _int_both = {t: (_io.get(t, set()) & _in.get(t, set())) for t in (_io.keys() & _in.keys())}
                _changed = []
                _new_schema = None
                for _t, _cols in sorted(_int_both.items()):
                    for _c in sorted(_cols):
                        if schema.get(_t, {}).get(_c) == "number":
                            if _new_schema is None:
                                _new_schema = {k: dict(v) for k, v in schema.items()}
                            _new_schema[_t][_c] = "integer"
                            _changed.append(f"{_t}.{_c}")
                if _new_schema is not None and set(dialect_gate([old_text, new_text], dialect, _new_schema)) - \
                        set(dialect_gate([old_text, new_text], dialect, schema)):
                    _new_schema = None   # integer types would add a gate reason (integer division): keep the old kinds
                if _new_schema is not None:
                    schema = _new_schema
                    _shown = ", ".join(_changed[:12]) + (f", ... (+{len(_changed) - 12} more)" if len(_changed) > 12 else "")
                    inferred_notes.append(
                        "these columns hold whole numbers in the project (seed values, declared types or an integer cast), "
                        f"so inputs use integers: {_shown}"
                    )
        except Exception:
            pass
    reasons = dialect_gate([old_text, new_text], dialect, schema)
    if (dialect or '').lower() == 'bigquery' and BQ_TRANSLATE_ARRAYS and not reasons:
        inferred_notes.extend(_bq_array_notes([old_text, new_text]))
    if not prep and norm_notes:
        reasons = list(dict.fromkeys(reasons + dialect_gate(gate_texts, dialect, schema)))
    # a named warehouse (or DuckDB itself) says how NULLs sort, so its own order is run and ties are run both ways
    _win_eff = window_runs if window_runs is not None else bool(project_old or project_new or dialect)
    _win_lifted = False
    variants = None
    if reasons and _win_eff:
        from fixwitness import whrules
        if set(reasons) <= {_NULL_ORDER_REASON, whrules.QUALIFY_REASON}:
            if _NULL_ORDER_REASON in reasons:
                variants = _null_order_variants(old_text, new_text, dialect)
                if variants:
                    reasons = []
                    _win_lifted = True
            else:
                reasons = []
                _win_lifted = True
    elif reasons and null_order_runs and set(reasons) == {_NULL_ORDER_REASON}:

        variants = _null_order_variants(old_text, new_text, dialect)
        if variants:
            reasons = []
    if reasons:
        blockers.extend({"stage": "gate", "reason": r} for r in reasons)
        return {"verdict": "unverified", "status": "UNSURE", "schema_source": "given" if schema_text else "inferred",
                "detail": "nothing was run (dialect gate, no verdict on purpose): " + "; ".join(reasons),
                "notes": inferred_notes, "dialect_gate": reasons, "warnings": [], "blockers": blockers}
    from fixwitness.constraints import parse_constraints
    constraints = (_scope_constraints if _scope_constraints is not None else parse_constraints(schema_text, dialect)) if schema_text else None
    if _has_project and (not schema_text or auto_schema):
        try:
            from fixwitness.constraints import for_schema, from_manifest_tests, intersect, merge
            if _rule_projects is None:
                _rule_projects = _lineage_projects(project_old, project_new, manifest_old, manifest_new, dbt_parse)
            _po, _pn = _rule_projects
            if _po is not None and _pn is not None and getattr(_po, "graph", None) and getattr(_pn, "graph", None):
                _tbls = list(schema)
                _rules = for_schema(
                    intersect(from_manifest_tests(_po.graph, _tbls), from_manifest_tests(_pn.graph, _tbls)),
                    schema,
                )
                _rules = {_t: _rules[_t] for _t in sorted(_rules)}   # set order in intersect: keep runs repeatable
                if _rules:
                    constraints = merge(constraints or {}, _rules)
                    _items = []
                    for _t, _info in _rules.items():
                        for _c in _info.get("not_null", []):
                            _items.append(f"{_t}.{_c} not_null")
                        for _cols in _info.get("unique", []):
                            _items.append(f"{_t}.({', '.join(_cols)}) unique" if len(_cols) > 1 else f"{_t}.{_cols[0]} unique")
                        for _c in _info.get("accepted", {}):
                            _items.append(f"{_t}.{_c} accepted_values")
                    _shown = ", ".join(_items[:12]) + (f", ... (+{len(_items) - 12} more)" if len(_items) > 12 else "")
                    inferred_notes.append(
                        f"the project's dbt tests on the input tables are used as rules ({len(_items)}): {_shown}"
                    )
        except Exception:
            pass
    _ctx = _STAR_CTX.get()
    columns_by_name = False
    if not schema_text and not prep and _ctx is not None and _ctx.get("inferred_star"):
        columns_by_name = (
            _output_order_uses_inferred_star(old_text, dialect, _ctx["inferred_star"])
            or _output_order_uses_inferred_star(new_text, dialect, _ctx["inferred_star"])
        )
    if columns_by_name:
        inferred_notes.append("column order not compared: it comes from SELECT * over an inferred table")
    extra = {"columns_by_name": True} if columns_by_name else {}
    extra["literal_gate"] = True
    if _win_lifted:
        _win_ties = _tie_sensitive([old_text, new_text], dialect)
        _chk = lambda o, n: sqlequiv.check_equivalence(
            o, n, schema, dialect, dialect, max_cases, seed, ordered, None, prove, constraints or None, **extra
        )
        if _win_ties:
            _chk = _two_orders(_chk)
        if variants:
            rec, old_text, new_text = _run_null_orders(variants, _chk, strict=dialect is None)
        else:
            rec = _chk(old_text, new_text)
        _win_note = "window gate lifted: each way engines sort NULLs was run"
        if _win_ties:
            _win_note += ", and ties were checked with rows as generated and reversed"
        inferred_notes.append(_win_note)
    elif variants:
        rec, old_text, new_text = _run_null_orders(variants, lambda o, n: sqlequiv.check_equivalence(
            o, n, schema, dialect, dialect, max_cases, seed, ordered, None, prove, constraints or None, **extra))
    else:
        rec = sqlequiv.check_equivalence(old_text, new_text, schema, dialect, dialect, max_cases, seed, ordered, None, prove, constraints or None, **extra)
    rec["schema_source"] = "given" if schema_text else ("declared" if prep else "inferred")
    if rec["verdict"] == "equivalent" and not rec.get("static") and rec["schema_source"] == "inferred":
        from fixwitness import casttypes   # needs sqlglot, which is optional
        other, retyped = casttypes.retyped_schema(old_text, new_text, schema, dialect)
        if retyped:
            again = sqlequiv.check_equivalence(old_text, new_text, other, dialect, dialect, max_cases, seed, ordered,
                                               None, prove, constraints or None, **extra)
            if again["verdict"] != "equivalent":
                rec["verdict"] = "unverified"
                rec["detail"] = casttypes.unsettled(retyped, again.get("detail"))
    rec.setdefault("notes", []).extend(render_notes + norm_notes + inferred_notes)
    if shared_lineage:
        from fixwitness import sharedlineage
        rec["shared_lineage"] = True
        rec["notes"].append(lineage_note)
    if rec["verdict"] == "error":
        rec["verdict"] = "unverified"
        rec["detail"] = str(rec.get("detail", ""))
    # additive: `verdict` keeps its existing names; `status` is the explicit four-state label
    if rec["verdict"] == "equivalent" and rec.get("order_divergence"):
        rec["status"] = "ORDER_DIVERGENCE"
    else:
        rec["status"] = {"equivalent": "PASS", "different": "FAIL_DIVERGENCE", "illegal_input": "ILLEGAL_INPUT"}.get(rec["verdict"], "UNSURE")
    if rec["status"] == "PASS" and "no difference on" in str(rec.get("detail", "")) and \
            any(str(n).startswith("translated, not run on BigQuery") for n in rec["notes"]):
        # generated inputs rarely fill arrays so a filter on elements is not exercised (measured: id > 3 vs id >= 3 over an
        # UNNEST with an element filter passed on 215 inputs): a witness is concrete, "no difference found" is not evidence
        rec["verdict"] = "unverified"
        rec["status"] = "UNSURE"
        rec["detail"] = ("no divergence found on generated inputs, but arrays are translated and rarely populated enough to exercise "
                         "element filters, so this is not reported as PASS: " + str(rec.get("detail", "")))
    if rec["status"] in ("FAIL_DIVERGENCE", "ORDER_DIVERGENCE"):
        rec["repro_sql"] = repro_sql(rec)
        if rec["schema_source"] == "inferred" and any(k.startswith("nested:") for cols in schema.values() for k in cols.values()):
            if not _replays_clean_in_duckdb(rec["repro_sql"], rec.get("counterexample")):
                rec["verdict"] = "unverified"
                rec["status"] = "UNSURE"
                rec["detail"] = "nothing was run: divergence on inferred nested type did not replay cleanly in DuckDB"
                rec.pop("repro_sql", None)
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
    rec["blockers"] = []
    return rec


_DUCK = {"integer": "BIGINT", "number": "DOUBLE", "text": "VARCHAR", "date": "DATE", "timestamp": "TIMESTAMP", "boolean": "BOOLEAN"}


def _duck_type(kind: str) -> str:
    return kind[len("nested:"):] if kind.startswith("nested:") else _DUCK.get(kind, "VARCHAR")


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


def _duck_literal(value) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (int, float)):
        return repr(value) if value == value and abs(value) != float("inf") else f"'{value}'"
    if isinstance(value, list):
        return "[" + ", ".join(_duck_literal(v) for v in value) + "]"
    if isinstance(value, dict):
        return "{" + ", ".join(f"{_duck_literal(str(k))}: {_duck_literal(v)}" for k, v in value.items()) + "}"
    return "'" + str(value).replace("'", "''") + "'"


def _lit(v, kind: str) -> str:
    if v is None or (v == "" and kind != "text"):   # an empty field in a non-text column is NULL
        return "NULL"
    if kind.startswith("nested:"):
        import json
        try:   # DuckDB's text cast does not read JSON's \uXXXX escapes, so write a struct/list literal instead
            v = _duck_literal(json.loads(v))
        except ValueError:
            v = "'" + v.replace("'", "''") + "'"
        return f"CAST({v} AS {kind[len('nested:'):]})"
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
           f"-- smallest input found: {ce['label']}", ""]
    for t, cols in schema.items():
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", t):
            t = '"' + t.replace('"', '""') + '"'   # a BigQuery wildcard table such as events_*
        out.append(f"CREATE TABLE {t} (" + ", ".join(f'"{c}" {_duck_type(k)}' for c, k in cols.items()) + ");")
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
                _t = sqlglot.parse_one(q, read=dia)
                if dia == "bigquery":
                    from fixwitness.sql import shift_unnest_offsets
                    shift_unnest_offsets(_t, schema)   # same rewrite the run used, so the repro replays the same rows
                    from fixwitness.bqexact import emulate
                    _t = emulate(_t)
                q = _t.sql(dialect="duckdb")
            except Exception:
                pass
        texts.append(q.strip().rstrip(";"))
    out += ["", f"CREATE VIEW old_query AS {texts[0]};", f"CREATE VIEW new_query AS {texts[1]};", ""]
    # The diff compares each row as JSON text: DuckDB's EXCEPT can return NO rows for DECIMAL(38,s) columns
    # whose scales differ (22.98 vs 23), which would print an empty diff for a real divergence.
    row_json = lambda src: f"SELECT to_json(t)::VARCHAR AS row FROM ({src}) AS t"
    if rec.get("status") == "ORDER_DIVERGENCE":
        o = "SELECT row_number() OVER () AS row_num, * FROM old_query"
        n = "SELECT row_number() OVER () AS row_num, * FROM new_query"
        out += ["SELECT 'old result' AS side; SELECT row_number() OVER () AS row_num, * FROM old_query;",
                "SELECT 'new result' AS side; SELECT row_number() OVER () AS row_num, * FROM new_query;",
                "", "SELECT 'row positions only in old' AS side;",
                f"{row_json(o)} EXCEPT ALL {row_json(n)};",
                "SELECT 'row positions only in new' AS side;",
                f"{row_json(n)} EXCEPT ALL {row_json(o)};"]
    else:
        out += ["SELECT 'old result' AS side; SELECT * FROM old_query;",
                "SELECT 'new result' AS side; SELECT * FROM new_query;"]
        ncols = lambda csv_text: len(_csv_cells(csv_text)[0]) if csv_text.strip() else 0
        if ncols(ce["old_result"]) == ncols(ce["new_result"]) and ncols(ce["old_result"]):
            o, n = "SELECT * FROM old_query", "SELECT * FROM new_query"
            out += ["", f"SELECT 'rows only in old' AS side; {row_json(o)} EXCEPT ALL {row_json(n)};",
                    f"SELECT 'rows only in new' AS side; {row_json(n)} EXCEPT ALL {row_json(o)};"]
    return "\n".join(out) + "\n"


def _print_run(rec: dict, as_json: bool) -> int:
    """Print the record of a run on a real server and return the exit code."""
    import json
    if as_json:
        print(json.dumps(rec, indent=2, default=str))
    else:
        print(f"fixwitness verify [{rec['status']}]: {rec['detail']}")
        ce = rec.get("counterexample")
        if ce:
            for t, rows in ce["tables"].items():
                print(f"--- input {t}\n{rows.rstrip()}")
            print(f"--- old result\n{ce['old_result'].rstrip()}\n--- new result\n{ce['new_result'].rstrip()}")
        for n in rec.get("notes", []):
            print("note: " + n)
    return {"equivalent": 0, "different": 1}.get(rec["verdict"], 2)


def _verify_on_engine(args, old_sql: str, new_sql: str, schema_text: str | None) -> int:
    from pathlib import Path

    from fixwitness.engineverify import verify_engine
    rec = verify_engine(old_sql, new_sql, args.engine, schema_text, args.max_cases or 40,
                        args.seed if args.seed is not None else 1337, args.ordered, int(args.time_budget or 3600),
                        args.engine_url, dict(v.split("=", 1) for v in (args.var or []) if "=" in v))
    if args.emit_repro and rec.get("repro_sql"):
        Path(args.emit_repro).write_text(rec["repro_sql"], encoding="utf-8")
    return _print_run(rec, args.json)


def verify_command(args) -> int:
    """`fixwitness verify OLD NEW`: .sql files run here; .py files go to the equivalence engine."""
    import json
    import sys
    from pathlib import Path
    old, new = Path(args.old), Path(args.new)
    targets = {}
    for side, given in (("old", old), ("new", new)):   # FILE.py:FUNCTION names one function of a file
        file, sep, func = str(given).rpartition(":")
        if sep and file.lower().endswith(".py"):
            targets[side] = ":" + func
            old, new = (Path(file), new) if side == "old" else (old, Path(file))
    for p in (old, new):
        if not p.is_file():
            print(f"fixwitness verify: {p} is not a file", file=sys.stderr)
            return 2
    if old.suffix.lower() != new.suffix.lower():
        print("fixwitness verify: OLD and NEW must be the same kind of file (.sql or .py)", file=sys.stderr)
        return 2
    if new.suffix.lower() == ".sql":
        from fixwitness import sqlequiv
        folder = args.schema if args.schema and getattr(args, "postgres_local", False) and Path(args.schema).is_dir() else None
        schema_text = Path(args.schema).read_text(encoding="utf-8") if args.schema and not folder else None
        if getattr(args, "spark_local", False) and (args.dialect or "databricks").lower() not in ("databricks", "spark"):
            print("fixwitness verify: --spark-local needs --dialect databricks or spark", file=sys.stderr)
            return 2
        if not getattr(args, "engine", None) and schema_text:
            from fixwitness import serverdb
            found = serverdb.engine_for(args.dialect, getattr(args, "engine_url", None))
            if found:                       # DuckDB has not been measured against T-SQL: ask the real server
                args.engine, args.engine_url = found
        if getattr(args, "engine", None):
            return _verify_on_engine(args, old.read_text(encoding="utf-8"), new.read_text(encoding="utf-8"), schema_text)
        if getattr(args, "postgres_local", False) or getattr(args, "spark_local", False):
            if getattr(args, "spark_local", False):
                from fixwitness.sparkverify import verify_spark as verify_native
            else:
                from fixwitness.pgverify import verify_postgres as verify_native
            options = {}
            if getattr(args, "postgres_local", False):
                options = {"setup": getattr(args, "postgres_setup", None), "search_path": [
                    n.strip() for n in (getattr(args, "search_path", None) or "").split(",") if n.strip()],
                    "tables_from": folder,
                    "freeze_clock": getattr(args, "freeze_clock", False),
                    "ignore_array_order": getattr(args, "ignore_array_order", False),
                    "variables": dict(v.split("=", 1) for v in (getattr(args, "var", None) or []) if "=" in v)}
            rec = verify_native(old.read_text(encoding="utf-8"), new.read_text(encoding="utf-8"), schema_text,
                                  args.max_cases or 200, args.seed if args.seed is not None else 1337, args.ordered,
                                  **options)
            return _print_run(rec, args.json)
        from fixwitness.udfs import expand
        old_sql, old_udfs = expand(old.read_text(encoding="utf-8"), old, args.dialect)
        new_sql, new_udfs = expand(new.read_text(encoding="utf-8"), new, args.dialect)
        rec = verify_sql(old_sql, new_sql, schema_text, args.dialect,
                         args.max_cases or 200, args.seed if args.seed is not None else 1337, args.ordered, not args.no_prove,
                         getattr(args, "project_old", None) or getattr(args, "project", None),
                         getattr(args, "project_new", None) or getattr(args, "project", None),
                         getattr(args, "model_name", None) or new.stem,
                         manifest_old=getattr(args, "manifest_old", None) or getattr(args, "manifest", None),
                         manifest_new=getattr(args, "manifest_new", None) or getattr(args, "manifest", None),
                         dbt_parse=bool(getattr(args, "dbt_parse", False)),
                         emit_schema_template=getattr(args, "emit_schema_template", None),
                         shared_lineage=bool(getattr(args, "shared_lineage", False)),
                         null_order_runs=bool(getattr(args, "null_order_runs", False)),
                         window_runs=getattr(args, "window_runs", None),
                         usage_infer=bool(getattr(args, "infer_from_usage", False)),
                         catalog=getattr(args, "catalog", None),
                         time_budget_seconds=getattr(args, "time_budget", None))
        if old_udfs or new_udfs:
            rec["notes"] = [*rec.get("notes", []), "functions defined in this repository were written out from their "
                            "current definitions: " + ", ".join(sorted({*old_udfs, *new_udfs}))]
        if rec.get("status") == "FAIL_DIVERGENCE" and not getattr(args, "no_legality", False):
            from fixwitness import legality
            _po = getattr(args, "project_old", None) or getattr(args, "project", None)
            _mo = getattr(args, "manifest_old", None) or getattr(args, "manifest", None)
            rec = legality.annotate(rec, legality.graph_for(_po, _mo, bool(getattr(args, "dbt_parse", False))),
                                    getattr(args, "model_name", None) or new.stem, types=legality.catalog_types(_po, getattr(args, "catalog", None)))
        if args.proof and rec.get("format"):
            from fixwitness.proofenvelope import add
            Path(args.proof).write_text(json.dumps(add(rec, proof_path=args.proof), indent=2), encoding="utf-8")
        if getattr(args, "emit_repro", None) and rec.get("repro_sql"):
            Path(args.emit_repro).write_text(rec["repro_sql"], encoding="utf-8")
        if args.json:
            print(json.dumps(rec, indent=2))
        else:
            if rec.get("verdict") == "different" and "counterexample" not in rec:   # read from the SQL: nothing was run
                rendered = f"fixwitness sql-equiv: DIFFERENT - {rec.get('detail', '')}"
            else:
                rendered = sqlequiv.render(rec)
            rendered = rendered.replace("fixwitness sql-equiv:", f"fixwitness verify [{rec.get('status', '')}]:", 1)
            head, *rest = rendered.splitlines()
            print(head)
            for w in rec.get("warnings", []):
                print(f"WARN_FINOPS {w['code']}: {w['message']} (old={w['old_measure']}, new={w['new_measure']}, input={w['input_label']})")
            if rest:
                print("\n".join(rest))
            from fixwitness import legality as _lg
            _line = _lg.summary_line(rec)
            if _line:
                print("note: " + _line)
            if getattr(args, "emit_repro", None) and rec.get("repro_sql"):
                print(f"reproducer written to {args.emit_repro}: run `duckdb < {args.emit_repro}`")
            if (args.dialect or "").lower() in ("postgres", "postgresql") and rec.get("status") == "UNSURE":
                print("note: with a local Postgres installed, --postgres-local runs both queries on a throwaway server instead")
            print("\n".join("note: " + n for n in rec.get("notes", [])
                            if n.startswith(("schema INFERRED", "SELECT *", "config changed")) or n == "order not defined by the query"))
        if rec.get("status") == "ORDER_DIVERGENCE":
            return 1
        return {"equivalent": 0, "different": 1, "illegal_input": 3}.get(rec["verdict"], 2)
    if new.suffix.lower() == ".py":
        from fixwitness.equiv.engine import EquivError, dump_record, summary_text, verify_change
        from fixwitness.equiv.repro import repro_py
        try:
            _spec = args.schema
            if isinstance(_spec, str) and _spec.startswith("pandera:"):
                from fixwitness.equiv.pyconstraints import from_pandera
                _spec = from_pandera(_spec)
            res = verify_change(str(new) + targets.get("new", ""), None, str(old) + targets.get("old", ""), _spec, None, 3,
                                args.ordered, None)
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
