"""What can still be decided about two queries when no table definitions are given.

Three cases: a file of several functions is compared function by function; in BigQuery SQL, an unqualified column that
more than one table could own is tried with each owner, and a difference is reported only if every reading shows one;
a struct field that both BigQuery queries only pass through needs no proven type, because its type cannot change the
result."""

from __future__ import annotations

import contextvars
import itertools

OWNERS: contextvars.ContextVar = contextvars.ContextVar("fixwitness_assumed_owners", default=None)
AMBIGUOUS: contextvars.ContextVar = contextvars.ContextVar("fixwitness_ambiguous_columns", default=None)
_MAX_READINGS = 8


def owner_of(name: str, candidates: list):
    """The (alias, source) assumed to own `name` in this reading, else None. Remembers what could not be decided."""
    seen = AMBIGUOUS.get()
    if seen is not None:
        seen.setdefault(name.lower(), set()).update(alias for alias, _ in candidates)
    assumed = (OWNERS.get() or {}).get(name.lower())
    return next((c for c in candidates if c[0] == assumed), None)


def every_owner(run, first: dict, ambiguous: dict) -> dict:
    """`run()` again under each way of giving the ambiguous columns an owner. A difference under every one of them is
    reported; anything else leaves `first` standing, since "no difference" under assumed owners proves nothing."""
    names = sorted(ambiguous)
    options = [sorted(ambiguous[n]) for n in names]
    total = 1
    for o in options:
        total *= len(o)
    if not names or total < 2 or total > _MAX_READINGS:
        return first
    records = []
    for picked in itertools.product(*options):
        token = OWNERS.set(dict(zip(names, picked)))
        try:
            records.append(run())
        finally:
            OWNERS.reset(token)
        if records[-1].get("status") != "FAIL_DIVERGENCE":
            return first
    which = ", ".join(names)
    rec = records[0]
    rec.setdefault("notes", []).append(
        f"no table definitions: which table holds {which} is not written, so every reading was run ({total}) and each differs")
    return rec


def function_pairs(old_text: str, new_text: str, dialect: str | None) -> list | None:
    """[(name, old statement, new statement)] when both files hold only CREATE FUNCTION statements, two or more, with the
    same names. Each statement keeps its own text."""
    old, new = _functions(old_text, dialect), _functions(new_text, dialect)
    if old is None or new is None or len(old) < 2 or set(old) != set(new):
        return None
    return [(name, old[name], new[name]) for name in old]


def _functions(text: str, dialect: str | None) -> dict | None:
    try:
        import sqlglot
        from sqlglot import exp
        from sqlglot.tokens import TokenType
        read = sqlglot.Dialect.get_or_raise(dialect)
        cuts = [t.start for t in read.tokenize(text) if t.token_type == TokenType.SEMICOLON]
        out: dict = {}
        for a, b in zip([0, *[c + 1 for c in cuts]], [*cuts, len(text)]):
            piece = text[a:b].strip()
            if not read.tokenize(piece):
                continue   # nothing but space and comments
            stmt = sqlglot.parse_one(piece, read=dialect)
            if not (isinstance(stmt, exp.Create) and str(stmt.args.get("kind") or "").upper() == "FUNCTION"):
                return None
            name = stmt.this.this.sql().lower()
            if name in out:
                return None
            out[name] = piece
        return out
    except Exception:
        return None


def combined(pairs: list, run) -> dict | None:
    """One record for a file of functions: `run(old, new)` on each function whose text changed."""
    from .outcolumns import only_layout_changed
    changed = [(n, a, b) for n, a, b in pairs if a != b and not only_layout_changed(a, b)]
    if not changed:
        return None
    records = [(n, run(a, b)) for n, a, b in changed]
    for wanted in (lambda r: r.get("status") == "FAIL_DIVERGENCE", lambda r: r.get("status") != "PASS"):
        for name, rec in records:
            if wanted(rec):
                rec["detail"] = f"function {name}: {rec.get('detail', '')}"
                return rec
    name, rec = records[0]
    rec["detail"] = f"every changed function ({', '.join(n for n, _ in records)}): {rec.get('detail', '')}"
    return rec


def only_passed_through(sqls, dialect: str | None, field: str) -> bool:
    """True when every use of a field named `field`, in every query, only carries it to the output (or groups, counts or
    null-tests it): no function, comparison or ordering reads its value, so its type cannot change what differs."""
    try:
        import sqlglot
        from sqlglot import exp
        low = field.lower()
        for sql in sqls:
            for tree in sqlglot.parse(sql, read=dialect):
                if tree is None:
                    continue
                if any(isinstance(o.this, exp.Literal) for o in tree.find_all(exp.Ordered)):
                    return False   # ORDER BY 2 sorts by a position, which may be this field
                refs = [n for n in tree.find_all(exp.Column, exp.Dot)
                        if not isinstance(n.parent, exp.Dot) and _last_name(n) == low]
                mine = {id(n) for n in refs}
                if not all(_carried(tree, ref, mine) for ref in refs):
                    return False
        return True
    except Exception:
        return False


def _last_name(node) -> str:
    from sqlglot import exp
    return (node.expression.name if isinstance(node, exp.Dot) else node.name).lower()


def _carried(tree, ref, mine: set) -> bool:
    from sqlglot import exp
    node, out = ref, _last_name(ref)
    if isinstance(node.parent, exp.Alias):
        node, out = node.parent, node.parent.alias.lower()
    parent = node.parent
    if isinstance(parent, (exp.Group, exp.Count, exp.Distinct)):
        return True
    if isinstance(parent, exp.Is):
        return isinstance(parent.expression, exp.Null)
    if not (isinstance(parent, exp.Select) and node.arg_key == "expressions"):
        return False
    return not any(c.name.lower() == out and id(c) not in mine and c.find_ancestor(exp.Group) is None
                   for c in tree.find_all(exp.Column))
