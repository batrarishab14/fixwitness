"""Inputs that recombine values across columns.

The shared generator varies one thing at a time around a base row, so a change that needs two or three columns to take
particular values together (`low48 <= 3.7` -> `creat >= low48 + 0.3`, mimic-code kdigo_stages) is never reached and the
two queries look the same. Each input here draws every cell on its own from the values already generated for that column,
plus, for numeric columns, the queries' numeric literals and their sums, differences and products. These inputs only add
chances to see a difference.
"""
from __future__ import annotations

import random
from decimal import Decimal

_MAX_LITERALS = 8
# text the shared pool lacks: accents (bytes != characters; case mapping), and white space other than the plain space
_EDGE_TEXT = ("é", "Éa", "a\tb", "\tx", "x\n", "ß")


def _literals(sqls, dialect) -> list[float]:
    import sqlglot
    from sqlglot import exp
    found: list[float] = []
    for sql in sqls:
        try:
            trees = [t for t in sqlglot.parse(sql, read=dialect) if t is not None]
        except Exception:
            continue
        for tree in trees:
            for lit in tree.find_all(exp.Literal):
                if lit.is_string:
                    continue
                try:
                    v = float(lit.this)
                except ValueError:
                    continue
                if abs(v) < 1e9 and v not in found:
                    found.append(v)
    return found[:_MAX_LITERALS]


def _derived(literals: list[float]) -> list[float]:
    out = set()
    for a in literals:
        out.update((a, a + 0.1, a - 0.1, a + 1, a - 1))
        for b in literals:
            out.update((a + b, a - b, a * b))
    return sorted({round(v, 6) for v in out if abs(v) < 1e9})


def mixed_inputs(inputs: list, schema, sqls, dialect: str | None, count: int = 150, seed: int = 1337) -> list:
    """`count` extra inputs for `schema` ({table: {column: kind}}); [] when nothing was generated to draw from."""
    from fixwitness.sqlequiv import Input
    seen: dict = {(t, c): {} for t in schema for c in schema[t]}
    for inp in inputs:
        for t in schema:
            for row in inp.tables.get(t, []):
                for c in schema[t]:
                    seen[(t, c)].setdefault(repr(row[c]), row[c])
    if not all(seen.values()):
        return []
    derived = _derived(_literals(sqls, dialect))
    pools: dict = {}
    for (t, c), values in seen.items():
        pool = list(values.values())
        kind = schema[t][c]
        sample = next((v for v in pool if v is not None and not isinstance(v, bool)), None)
        if kind in ("integer", "number") and isinstance(sample, (int, float, Decimal)):
            make = type(sample)
            extra = [v for v in derived if kind == "number" or v == int(v)]
            made = [make(int(v)) if make is int else make(str(v)) if make is Decimal else make(v) for v in extra]
            pool += [v for v in made if repr(v) not in values]
        # a join key, or any id, has to meet the same value in another table: draw it from a few values only
        if c.lower() == "id" or c.lower().endswith("_id"):
            small = [v for v in pool if v is not None][:2]
            pool = small + ([None] if None in pool else []) if small else pool
        pools[(t, c)] = pool
    rnd = random.Random(seed)
    out = []
    for n in range(count):
        rows = 1 + n % 3
        tables = {t: [{c: rnd.choice(pools[(t, c)]) for c in schema[t]} for _ in range(rows)] for t in schema}
        out.append(Input(f"mixed values #{n}", tables))
    # edge text goes into otherwise ordinary generated rows: random cells would often not fit the declared types
    for t, c in [(t, c) for t, c in pools if schema[t][c] in ("text", "str")]:
        bases = [inp for inp in inputs if inp.tables.get(t)][:len(_EDGE_TEXT)]
        for k, edge in enumerate(_EDGE_TEXT if bases else ()):
            tables = {u: [dict(r) for r in rows] for u, rows in bases[k % len(bases)].tables.items()}
            for row in tables[t]:
                row[c] = edge
            out.append(Input(f"edge text {t}.{c} #{k}", tables))
    return out
