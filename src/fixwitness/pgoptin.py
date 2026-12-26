"""`verify --postgres-local --freeze-clock / --ignore-array-order`: two opt-ins for queries that are otherwise refused
because their result changes between runs. Both rewrite the query text before it is checked, and every answer that
used one says so. Neither is on by default.
"""
from __future__ import annotations

# A PASS with a frozen clock needs the same answer at all of these: an ordinary moment, the first second of a year,
# the last second of a leap day and of a year, and a Sunday that ends a quarter.
INSTANTS = ("2024-03-15 12:00:00", "2024-01-01 00:00:00", "2024-02-29 23:59:59", "2024-06-30 05:00:00",
            "2024-12-31 23:59:59")

# name: (needs brackets, may take a precision, SQL for the value at instant {0})
_CLOCKS = {
    "now": (True, False, "TIMESTAMPTZ '{0}+00'"),
    "transaction_timestamp": (True, False, "TIMESTAMPTZ '{0}+00'"),
    "statement_timestamp": (True, False, "TIMESTAMPTZ '{0}+00'"),
    "current_timestamp": (False, True, "TIMESTAMPTZ '{0}+00'"),
    "localtimestamp": (False, True, "TIMESTAMP '{0}'"),
    "current_date": (False, False, "CAST(TIMESTAMP '{0}' AS DATE)"),
}
_ARRAYS = ("array_agg", "string_agg", "json_agg", "jsonb_agg")


class NotSafe(Exception):
    """The option cannot be used on this query without risking a wrong answer."""


def _closing(tokens, opening: int) -> int:
    depth = 0
    for i in range(opening, len(tokens)):
        kind = tokens[i].token_type.name
        depth += (kind == "L_PAREN") - (kind == "R_PAREN")
        if depth == 0:
            return i
    raise NotSafe("unbalanced brackets")


def _spliced(sql: str, edits: list) -> str:
    for start, end, text in sorted(edits, reverse=True):
        sql = sql[:start] + text + sql[end:]
    return sql


def _is_a_column(sql: str, tokens, first: int, last: int) -> bool:
    """Whether tokens first..last are a whole item of a SELECT list with no alias, so their name is a column name."""
    after = sql[tokens[last + 1].start:tokens[last + 1].end + 1].lower() if last + 1 < len(tokens) else ""
    if after not in ("", ",", "from", ")", "union", "where"):
        return False
    before = sql[tokens[first - 1].start:tokens[first - 1].end + 1].lower() if first else ""
    if before not in ("select", "distinct", "all", ","):
        return False
    depth = 0
    for tok in reversed(tokens[:first]):
        kind, word = tok.token_type.name, sql[tok.start:tok.end + 1].lower()
        depth += (kind == "R_PAREN") - (kind == "L_PAREN")
        if depth < 0:
            return False
        if depth == 0 and word in ("select", "from", "where", "having"):
            return word == "select"
    return False


def freeze_clock(sql: str, tokens, instant: str) -> str:
    """`sql` with each reading of the clock replaced by the value at `instant` (UTC), under the column name it had."""
    edits = []
    for i, tok in enumerate(tokens):
        word = sql[tok.start:tok.end + 1].lower()
        if word not in _CLOCKS or (i and tokens[i - 1].token_type.name == "DOT"):
            continue
        brackets, precision, value = _CLOCKS[word]
        value, end, last = value.format(instant), tok.end + 1, i
        called = i + 1 < len(tokens) and tokens[i + 1].token_type.name == "L_PAREN"
        if called:
            close = _closing(tokens, i + 1)
            inside = sql[tokens[i + 1].end + 1:tokens[close].start].strip()
            if inside and not (precision and inside.isdigit()):
                continue
            if inside:
                value = f"CAST({value} AS {'TIMESTAMP' if word == 'localtimestamp' else 'TIMESTAMPTZ'}({inside}))"
            end, last = tokens[close].end + 1, close
        elif brackets:
            continue
        name = f' AS "{word}"' if _is_a_column(sql, tokens, i, last) else ""
        edits.append((tok.start, end, (value if value.startswith("CAST(") else f"({value})") + name))
    return _spliced(sql, edits)


def _array_calls(tree):
    from sqlglot import exp
    return [n for n in tree.walk() if isinstance(n, (exp.ArrayAgg, exp.GroupConcat))
            or (isinstance(n, exp.Anonymous) and str(n.this).lower() in _ARRAYS)]


def array_shape(sql: str) -> tuple[int, int]:
    """(aggregates with no ORDER BY, aggregates with one). NotSafe unless every one without is a column of the
    outermost SELECT, where nothing else in the query can depend on the order it happened to have."""
    import sqlglot
    from sqlglot import exp
    try:
        tree = sqlglot.parse_one(sql, read="postgres")
    except Exception as exc:
        raise NotSafe(f"could not read the SQL: {str(exc).splitlines()[0][:100]}") from exc
    columns, todo = set(), [tree]
    while todo:
        node = todo.pop()
        if isinstance(node, exp.SetOperation):
            todo += [node.left, node.right]
        elif isinstance(node, exp.Subquery):
            todo.append(node.this)
        elif isinstance(node, exp.Select):
            for item in node.expressions:
                while isinstance(item, (exp.Alias, exp.Cast, exp.Coalesce, exp.Paren, exp.Filter)):
                    item = item.this
                columns.add(id(item))
    calls = _array_calls(tree)
    loose = [n for n in calls if not n.find(exp.Order)]
    if any(id(n) not in columns for n in loose):
        raise NotSafe("an array or string built in no set order is used inside the query, so its order can matter")
    return len(loose), len(calls) - len(loose)


def order_arrays(sql: str, tokens) -> str:
    """`sql` with `ORDER BY <the value>` added to each aggregate that has none, so both versions build it the same way."""
    edits = []
    for i, tok in enumerate(tokens):
        if sql[tok.start:tok.end + 1].lower() not in _ARRAYS or i + 1 >= len(tokens) \
                or tokens[i + 1].token_type.name != "L_PAREN":
            continue
        close = _closing(tokens, i + 1)
        depth, comma, ordered = 0, None, False
        for j in range(i + 1, close):
            kind = tokens[j].token_type.name
            depth += (kind == "L_PAREN") - (kind == "R_PAREN")
            if kind == "L_BRACKET" or kind == "R_BRACKET":
                depth += 1 if kind == "L_BRACKET" else -1
            if depth == 1 and kind == "ORDER_BY":
                ordered = True
            if depth == 1 and kind == "COMMA" and comma is None:
                comma = j
        if ordered:
            continue
        if close + 1 < len(tokens) and sql[tokens[close + 1].start:tokens[close + 1].end + 1].lower() == "over":
            raise NotSafe("an array built over a window in no set order")
        first = i + 2
        distinct = sql[tokens[first].start:tokens[first].end + 1].lower()
        if distinct in ("distinct", "all"):
            first += 1
        value = sql[tokens[first].start:tokens[comma if comma is not None else close].start].strip()
        key = value if distinct == "distinct" else f"({value})::text"
        edits.append((tokens[close].start, tokens[close].start, f" ORDER BY {key}"))
    return _spliced(sql, edits)
