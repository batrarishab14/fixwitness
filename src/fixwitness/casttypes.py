"""A new cast to text does nothing on generated inputs that already hold text. Where the column's type is only a guess,
the two queries are compared once more with that column as an integer."""

from __future__ import annotations

import sqlglot
from sqlglot import exp

_TEXT_KINDS = {"text", "str", "string", "varchar"}
_TEXT_USES = (exp.Like, exp.ILike, exp.Trim, exp.Lower, exp.Upper, exp.Substring, exp.Split)


def _parsed(sql: str, dialect: str | None):
    try:
        return sqlglot.parse_one(sql.strip().rstrip(";"), read=dialect)
    except (sqlglot.errors.SqlglotError, ValueError):
        return None


def _new_casts(old: exp.Expression, new: exp.Expression) -> set[str]:
    def casts(tree):
        return {c.this.name.lower() for c in tree.find_all(exp.Cast)
                if isinstance(c.this, exp.Column) and c.to.is_type(*exp.DataType.TEXT_TYPES)}
    return casts(new) - casts(old)


def _used_as_text(tree: exp.Expression) -> set[str]:
    """Columns the query itself treats as text: in a string function, or compared with a string."""
    shown: set[str] = set()
    for node in tree.walk():
        if isinstance(node, _TEXT_USES) or (isinstance(node, (exp.EQ, exp.NEQ, exp.In))
                                            and any(x.is_string for x in node.find_all(exp.Literal))):
            shown |= {c.name.lower() for c in node.find_all(exp.Column)}
    return shown


def retyped_schema(old_sql: str, new_sql: str, schema: dict, dialect: str | None,
                   stated: set | None = None) -> tuple[dict, list[str]]:
    """(schema with each newly cast, guessed text column as an integer, ["table.column", ...]). The list is empty when
    there is nothing to try. `stated` holds (table, column) pairs, lower case, whose type someone wrote down."""
    old, new = _parsed(old_sql, dialect), _parsed(new_sql, dialect)
    if old is None or new is None:
        return schema, []
    added = _new_casts(old, new)
    if not added:
        return schema, []
    names = set(added)
    for node in new.find_all(exp.Alias):
        if node.alias.lower() in added and isinstance(node.this, exp.Column):
            names.add(node.this.name.lower())
    names -= _used_as_text(old) | _used_as_text(new)
    other = {t: dict(cols) for t, cols in schema.items()}
    changed: list[str] = []
    for table, cols in schema.items():
        for col, kind in cols.items():
            if col.lower() in names and str(kind).lower() in _TEXT_KINDS \
                    and (table.lower(), col.lower()) not in (stated or set()):
                other[table][col] = "integer"
                changed.append(f"{table}.{col}")
    return other, changed


def unsettled(columns: list[str], reason) -> str:
    names = ", ".join(columns)
    return (f"same result while {names} holds text, but its type is not stated, and as an integer column the two "
            f"versions do not match ({reason}). State the type (--schema, or data_type in a dbt project) to settle it.")
