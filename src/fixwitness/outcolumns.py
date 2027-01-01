"""What the SQL text alone settles, for a change that nothing can run.

A query that returns differently named columns changes its result whatever the data is, so it needs no table
definitions. Only explicit names count: with a `*`, or an expression without an alias, nothing is said.
"""
from __future__ import annotations


def pipe_rename(sql: str, dialect: str | None) -> str:
    """BigQuery's `|> RENAME a AS b` written as `|> SELECT * RENAME (a AS b)`, which sqlglot reads. Anything else, or a
    list that is not plain `old [AS] new` pairs, is left as written."""
    if (dialect or "").lower() != "bigquery" or "|>" not in sql:
        return sql
    try:
        import sqlglot
        tokens = sqlglot.tokenize(sql, read="bigquery")
    except Exception:
        return sql
    ends = ("|>", ";", ")")

    def name(i):
        if i >= len(tokens) or not (tokens[i].text.replace("_", "a").isalnum() or tokens[i].token_type.name == "IDENTIFIER"):
            return None
        return sql[tokens[i].start:tokens[i].end + 1]

    edits = []
    for at, token in enumerate(tokens):
        if token.text != "|>" or at + 1 >= len(tokens) or tokens[at + 1].text.upper() != "RENAME":
            continue
        i, pairs = at + 2, []
        while i < len(tokens) and tokens[i].text not in ends:
            old, j = name(i), i + 1
            if j < len(tokens) and tokens[j].text.upper() == "AS":
                j += 1
            new = name(j)
            if old is None or new is None or (j + 1 < len(tokens) and tokens[j + 1].text not in (",", *ends)):
                pairs = []
                break
            pairs.append(f"{old} AS {new}")
            last, i = tokens[j].end, j + 1
            if i < len(tokens) and tokens[i].text == ",":
                last, i = tokens[i].end, i + 1
        if pairs:
            edits.append((tokens[at + 1].start, last + 1, f"SELECT * RENAME ({', '.join(pairs)})"))
    for start, end, text in reversed(edits):
        sql = sql[:start] + text + sql[end:]
    return sql


def _without_js_comments(body: str) -> str:
    """A JavaScript body without the lines that are only a `//` comment, up to its first backtick (after that a line
    may be inside a template string). Left whole where a block comment or a line continued with a backslash could hold
    such a line."""
    lines = body.split("\n")
    if "/*" in body or any(line.rstrip().endswith("\\") for line in lines):
        return body
    plain = next((i for i, line in enumerate(lines) if "`" in line), len(lines))
    kept = [line.rstrip() for line in lines[:plain] if line.strip() and not line.strip().startswith("//")]
    return "\n".join(kept + lines[plain:])


def _tokens(sql: str, dialect: str | None) -> list:
    """(type, text) of every token; the body of a `LANGUAGE js AS` function without its comment lines."""
    import sqlglot
    out, javascript, after_language = [], False, False
    for t in sqlglot.tokenize(sql, read=dialect):
        word, text = t.text.upper(), t.text
        if word in ("CREATE", ";"):
            javascript = False
        elif after_language and word == "JS":
            javascript = True
        elif javascript and "STRING" in t.token_type.name and out and out[-1][1].upper() == "AS":
            text = _without_js_comments(text)
        after_language = word == "LANGUAGE"
        out.append((t.token_type, text))
    return out


def output_columns(sql: str, dialect: str | None = None) -> list[str] | None:
    """The names of the columns a single query returns, lower-case, or None when the text does not fix them."""
    try:
        import sqlglot
        from sqlglot import exp
        statements = [s for s in sqlglot.parse(pipe_rename(sql, dialect), read=dialect) if s is not None]
    except Exception:
        return None
    # a function the file defines does not name the columns its query returns
    statements = [s for s in statements if not (isinstance(s, exp.Create) and s.args.get("kind") == "FUNCTION")]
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
        before, after = (_tokens(text, dialect) for text in (old, new))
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
