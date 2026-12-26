"""A .sql file of several statements where one query changed (a script of data checks, say): compare that query.

The other statements are left out only when they appear unchanged in both files and only read: a query, or a line
that is one `{{ macro(...) }}` call standing on its own. A read changes nothing another statement can see, so the
changed query computes the same with or without them. Anything else in the file keeps the file whole."""

from __future__ import annotations

import re
from collections import Counter

_TOKEN = re.compile(
    r"""(?P<comment>--[^\n]*|\#[^\n{}]*(?=\n|$)|/\*.*?\*/|\{\#.*?\#\})"""
    r"""|(?P<string>'''.*?'''|\"\"\".*?\"\"\"|'(?:\\.|''|[^'\\])*'|"(?:\\.|""|[^"\\])*"|`[^`]*`)"""
    r"""|(?P<jinja>\{\{(?:'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|[^'"}]|\}(?!\}))*\}\})"""
    r"""|(?P<end>;)|(?P<newline>\n)|(?P<space>[^\S\n]+)|(?P<word>\w+)|(?P<other>.)""", re.S)
_WRITES = {"insert", "update", "delete", "merge", "create", "drop", "alter", "truncate", "grant", "revoke", "call",
           "execute", "declare", "set", "export", "load", "begin", "commit", "rollback", "into"}
_STANDS_ALONE = re.compile(r"[^\S\n]*(?:\n[^\S\n]*(?:--|\#)[^\n]*)*(?:\n[^\S\n]*(?=\n|$)|$)")


def _statements(text: str) -> list[tuple[str, tuple, bool]] | None:
    """[(source text, comparable tokens, only reads)], or None when the file cannot be split safely."""
    if "{%" in text:
        return None   # a tag may span statements
    out: list = []
    start = 0
    tokens: list[tuple[str, str]] = []
    ended_by_semicolon = 0

    def close(end: int, call: bool = False):
        nonlocal start, tokens
        if tokens:
            words = [v.lower() for k, v in tokens if k == "word"]
            first = tokens[0][1].lower()
            reads = call or (first in ("select", "with", "(") and not _WRITES.intersection(words))
            out.append((text[start:end].strip(), tuple(v for _, v in tokens), reads))
        start, tokens = end, []

    for m in _TOKEN.finditer(text):
        kind = m.lastgroup
        if kind in ("comment", "space", "newline"):
            continue
        if kind == "end":
            ended_by_semicolon += 1
            close(m.start())
            start = m.end()
            continue
        if kind == "jinja" and not tokens:
            line_start = text.rfind("\n", 0, m.start()) + 1
            rest = text[m.end():]
            # alone on its line(s) with a blank line (comment lines may come first) or nothing after it
            if not text[line_start:m.start()].strip() and _STANDS_ALONE.match(rest):
                tokens = [(kind, m.group())]
                close(m.end(), call=True)
                continue
        tokens.append((kind, m.group()))
    close(len(text))
    return out if ended_by_semicolon else None


def focus(old_text: str, new_text: str) -> tuple[str, str, str | None]:
    """(old, new, note): the one changed query of each file, or both texts as given and no note."""
    old, new = _statements(old_text), _statements(new_text)
    if not old or not new:
        return old_text, new_text, None
    shared = Counter(t for _, t, reads in old if reads) & Counter(t for _, t, reads in new if reads)

    def rest(statements):
        left, kept = Counter(shared), []
        for source, tokens, reads in statements:
            if reads and left[tokens]:
                left[tokens] -= 1
            else:
                kept.append((source, reads))
        return kept

    kept_old, kept_new = rest(old), rest(new)
    if not shared or len(kept_old) != 1 or len(kept_new) != 1 or not (kept_old[0][1] and kept_new[0][1]):
        return old_text, new_text, None
    n = sum(shared.values())
    note = (f"the files hold several statements; compared the one query that changed, {n} unchanged read-only "
            f"statement{'s were' if n != 1 else ' was'} not run")
    return kept_old[0][0], kept_new[0][0], note
