"""What the SQL text alone settles, for a change that nothing can run.

A query that returns differently named columns changes its result whatever the data is, so it needs no table
definitions. Only explicit names count: with a `*`, or an expression without an alias, nothing is said.
"""
from __future__ import annotations


def output_columns(sql: str, dialect: str | None = None) -> list[str] | None:
    """The names of the columns a single query returns, lower-case, or None when the text does not fix them."""
    try:
        import sqlglot
        from sqlglot import exp
        statements = [s for s in sqlglot.parse(sql, read=dialect) if s is not None]
    except Exception:
        return None
    if len(statements) != 1:
        return None
    tree = statements[0]
    if isinstance(tree, exp.Create) and tree.args.get("kind") in ("TABLE", "VIEW"):
        tree = tree.expression
    while isinstance(tree, exp.SetOperation):
        if tree.args.get("by_name"):
            return None
        tree = tree.this
    if not isinstance(tree, exp.Select) or tree.args.get("kind"):   # SELECT AS STRUCT / VALUE
        return None
    names = []
    for item in tree.expressions:
        named = isinstance(item, exp.Alias) or (isinstance(item, exp.Column) and not isinstance(item.this, exp.Star))
        if not named or not item.alias_or_name:
            return None
        names.append(item.alias_or_name.lower())
    return names or None


def only_layout_changed(old: str, new: str, dialect: str | None = None) -> bool:
    """True when the texts differ only in spacing, line breaks or comments.

    Identical texts are not an edit and get the usual check. Templated text never counts, nor do comments that a
    database reads (`/*!`, `/*+`).
    """
    if old == new or any(mark in text for text in (old, new) for mark in ("{{", "{%", "{#", "/*!", "/*+")):
        return False
    try:
        import sqlglot
        before, after = ([(t.token_type, t.text) for t in sqlglot.tokenize(text, read=dialect)] for text in (old, new))
    except Exception:
        return False
    return bool(before) and before == after


def changed_columns(old: str, new: str, dialect: str | None = None, new_dialect: str | None = None) -> str | None:
    """A sentence naming the change, or None when the columns are the same or cannot be read."""
    before, after = output_columns(old, dialect), output_columns(new, new_dialect or dialect)
    if before is None or after is None or before == after:
        return None
    gone, came = [c for c in before if c not in after], [c for c in after if c not in before]
    parts = ([f"removed {', '.join(gone)}"] if gone else []) + ([f"added {', '.join(came)}"] if came else [])
    what = "; ".join(parts) or f"reordered from {', '.join(before)} to {', '.join(after)}"
    return f"the query returns different columns: {what} (read from the SQL; nothing was run)"
