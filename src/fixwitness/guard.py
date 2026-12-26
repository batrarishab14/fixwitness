"""Translation guard: find constructs sqlglot dropped or turned into opaque text.

fixwitness runs warehouse SQL by translating it with sqlglot, so a clause sqlglot silently loses (the
sqlglot #1902 class) is invisible to the check: both sides run without it and look equal. This module
compares what went in with what came out and returns one sentence per suspected loss. Callers must not say
"equivalent" while the list is non-empty.

Three independent checks, all cheap and conservative (a false report only downgrades a verdict to
"unverified"; a missed loss is the failure we are guarding against):
  1. parse loss: keywords/numbers in the source text that the parsed tree cannot print back in the SAME dialect;
  2. translation loss: clause nodes (WHERE, GROUP BY, HAVING, ORDER BY, LIMIT, OFFSET, QUALIFY, DISTINCT, joins,
     window functions, set operations ...) present in the source tree but fewer in the target-dialect tree;
  3. opaque statements: anything sqlglot kept only as raw text (exp.Command).
"""
from __future__ import annotations

import re

# keywords whose absence after a round trip is harmless (optional or implied by the parser)
_BENIGN = {"AS", "INNER", "OUTER", "ASC", "ELSE", "THEN", "WHEN", "END", "CASE", "BY", "ON", "USING", "ALL",
           "OF", "TO", "FROM", "ROW", "ROWS", "RANGE", "UNBOUNDED", "PRECEDING", "FOLLOWING", "CURRENT",
           "NULL", "NOT", "IS", "IN", "AND", "OR", "TRUE", "FALSE", "WITH", "SELECT", "GROUP", "ORDER",
           "WHERE", "HAVING", "LIMIT", "JOIN", "LEFT", "RIGHT", "FULL", "CROSS", "UNION", "OVER", "PARTITION",
           "DISTINCT", "BETWEEN", "LIKE", "EXISTS", "CAST", "INTERVAL", "OFFSET", "FETCH", "NEXT", "FIRST",
           "ONLY", "TOP", "DESC", "NULLS", "LAST", "FILTER", "WITHIN", "EXCEPT", "INTERSECT", "QUALIFY",
           "ILIKE", "SIMILAR", "ESCAPE", "RECURSIVE", "LATERAL", "UNNEST", "VALUES", "OTHERS"}
# of those, the ones that change results when lost: checked as clauses by node, not by keyword text
_CLAUSE_NODES = ("Where", "Group", "Having", "Order", "Limit", "Offset", "Qualify", "Distinct", "Join", "Window",
                 "Filter", "Union", "Intersect", "Except", "With", "Fetch", "Lateral", "Unnest", "WithinGroup",
                 "IgnoreNulls", "RespectNulls", "Pivot", "Values", "Subquery", "In", "Exists", "Between", "Case")
# keywords that are NOT in _CLAUSE_NODES and not harmless: if the source has them the output must too
_MUST_SURVIVE = {"FOR", "UPDATE", "LOCK", "TABLESAMPLE", "SAMPLE", "INTO", "WINDOW", "NATURAL", "ROLLUP", "CUBE",
                 "GROUPING", "SETS", "DISTINCT", "RECURSIVE", "FILTER", "WITHIN"}


def _numbers(text: str, dialect: str | None) -> set[float]:
    import sqlglot
    from sqlglot.tokens import TokenType
    out = set()
    for t in sqlglot.tokenize(text, read=dialect):
        if t.token_type == TokenType.NUMBER:
            try:
                out.add(float(t.text))
            except ValueError:
                pass
        elif t.token_type == TokenType.STRING:   # INTERVAL 6 DAY is printed INTERVAL '6 day' or '6' DAY
            out.update(float(m) for m in re.findall(r"(?<![\w.])\d+(?:\.\d+)?", t.text))
    return out


def _source_numbers(text: str, dialect: str | None) -> set[float]:
    import sqlglot
    from sqlglot.tokens import TokenType
    out = set()
    for t in sqlglot.tokenize(text, read=dialect):
        if t.token_type == TokenType.NUMBER:
            try:
                out.add(float(t.text))
            except ValueError:
                pass
    return out


def _words(text: str, dialect: str | None) -> set[str]:
    import sqlglot
    from sqlglot.tokens import TokenType
    skip = {TokenType.VAR, TokenType.IDENTIFIER, TokenType.STRING, TokenType.NUMBER, TokenType.COMMA}
    return {t.text.upper() for t in sqlglot.tokenize(text, read=dialect)
            if t.token_type not in skip and t.text.isalpha()}


def translation_drops(sql: str, dialect: str | None, target: str = "duckdb") -> list[str]:
    """Sentences describing what looks lost when `sql` (in `dialect`) is translated to `target`.
    Empty when nothing is suspected, or when no translation happens (dialect is None / same as target)."""
    if not dialect or dialect == target:
        return []
    try:
        import sqlglot
        from sqlglot import exp
    except ImportError:
        return []
    import logging
    logging.getLogger("sqlglot").setLevel(logging.ERROR)   # its "unsupported" warnings are reported by us instead
    found: list[str] = []
    try:
        trees = [t for t in sqlglot.parse(sql, read=dialect) if t is not None]
    except Exception as exc:
        return [f"the query could not be parsed as {dialect}: {exc}"]
    for tree in trees:
        if isinstance(tree, exp.Command):
            found.append(f"sqlglot kept this statement as opaque text ({tree.name}); it was not understood")
            continue
        for node in tree.find_all(exp.Command):
            found.append(f"sqlglot kept part of the query as opaque text ({node.name}); it was not understood")
        try:
            same = tree.sql(dialect=dialect)
            out = tree.sql(dialect=target)
        except Exception as exc:
            found.append(f"sqlglot could not print the query back: {exc}")
            continue
        # 1. parse loss: words and numbers of the source the parsed tree cannot print back in its own dialect
        lost_words = (_words(sql, dialect) & _MUST_SURVIVE) - _words(same, dialect)
        if lost_words:
            found.append("the parser dropped " + ", ".join(sorted(lost_words)) + " (present in your SQL, absent after parsing)")
        lost_nums = _source_numbers(sql, dialect) - _numbers(same, dialect)
        if lost_nums:
            found.append("the parser dropped the number(s) " + ", ".join(f"{n:g}" for n in sorted(lost_nums)))
        # 2. translation loss: clause nodes, window functions and numbers that vanish on the way to the target
        try:
            out_tree = sqlglot.parse_one(out, read=target)
        except Exception as exc:
            found.append(f"the translated query does not parse as {target}: {exc}")
            continue
        for name in _CLAUSE_NODES:
            cls = getattr(exp, name, None)
            if cls is None:
                continue
            a, b = len(list(tree.find_all(cls))), len(list(out_tree.find_all(cls)))
            if b < a and not _rewritten(name, tree, out_tree, exp):
                found.append(f"{a} {name.upper()} clause(s) in your SQL but {b} after translation to {target}")
        lost_nums = _source_numbers(sql, dialect) - _numbers(out, target)
        # an array index counted from 0 (OFFSET(3)) is written counted from 1 ([4]) in the target
        indexes = {float(b.expressions[0].name) for b in tree.find_all(exp.Bracket)
                   if len(b.expressions) == 1 and isinstance(b.expressions[0], exp.Literal) and b.expressions[0].is_int}
        lost_nums -= {n for n in lost_nums if n in indexes and n + 1 in _numbers(out, target)}
        if lost_nums:
            found.append("number(s) " + ", ".join(f"{n:g}" for n in sorted(lost_nums)) + f" are not in the {target} translation")
        lost_words = (_words(same, dialect) & _MUST_SURVIVE) - _words(out, target)
        if lost_words:
            found.append("the translation to " + target + " dropped " + ", ".join(sorted(lost_words)))
    return list(dict.fromkeys(found))


def _rewritten(name: str, src, out, exp) -> bool:
    """Known legitimate rewrites that change a node count without losing meaning."""
    if name == "Subquery":   # a CTE-to-subquery or parenthesised-query rewrite
        return True
    if name in ("In", "Exists", "Between", "Case"):  # IN-list <-> ANY, COALESCE <-> CASE, etc.
        return _other_exists(src, out, exp)
    return False


def _other_exists(src, out, exp) -> bool:
    # one of these forms can legitimately become another (x IN (..) -> ANY, BETWEEN -> two comparisons,
    # CASE -> IF): accept when the target still has a comparable construct count in total
    kinds = (exp.In, exp.Exists, exp.Between, exp.Case, exp.If, exp.Coalesce, exp.GTE, exp.LTE, exp.Any, exp.EQ, exp.NullIf)
    return sum(len(list(out.find_all(k))) for k in kinds) >= sum(len(list(src.find_all(k))) for k in kinds[:4])
