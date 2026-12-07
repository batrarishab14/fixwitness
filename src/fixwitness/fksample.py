"""Foreign-key-aware samples: cut large source tables to a few hundred rows that still join.

A real project's source tables hold tens of thousands of rows (jaffle-shop: 62,000 orders, 90,000 order
items). Running every generated case on all of them is slow, and cutting each table to its first rows
separately leaves orders whose items are somewhere else, so every join comes back empty and a change to
a join can not show.

This module finds the keys by value (a column of one table whose values are almost all values of a
unique column in another table), picks the most connected table, takes its first rows, and then keeps
only the rows of the other tables that join to the rows already kept (children capped at CHILD_FACTOR
times the rows of the parent).
"""

from __future__ import annotations

import csv
import itertools
from dataclasses import dataclass
from pathlib import Path

ROOT_ROWS = 150          # rows of the table the sample starts from
CHILD_FACTOR = 6         # a table that refers to a kept table keeps at most this many rows per kept row
MIN_OVERLAP = 0.9        # share of a column's values that must exist in the other table's unique column
MAX_ROWS_SEEN = 200_000  # a table is read at most this far
BIG = 400                # tables with at most this many rows are kept whole


@dataclass
class Edge:
    child: str
    child_col: int
    parent: str
    parent_col: int


def _read(path: Path) -> tuple[list[str], list[list[str]]]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(itertools.islice(csv.reader(fh), MAX_ROWS_SEEN + 1))
    if not rows:
        return [], []
    width = len(rows[0])
    return rows[0], [(r + [""] * (width - len(r)))[:width] for r in rows[1:]]


def find_edges(tables: dict[str, tuple[list[str], list[list[str]]]]) -> list[Edge]:
    """Keys by value: child column values are (nearly) all among a parent column's unique values."""
    uniques: dict[tuple[str, int], set[str]] = {}
    for name, (header, rows) in tables.items():
        for i in range(len(header)):
            vals = [r[i] for r in rows if r[i] != ""]
            if len(vals) >= 2 and len(set(vals)) == len(vals):
                uniques[(name, i)] = set(vals)
    edges = []
    for cname, (cheader, crows) in tables.items():
        for ci in range(len(cheader)):
            if cheader[ci].lower() == "id":  # a table's own key often equals another table's (1, 2, 3 ...)
                continue
            vals = {r[ci] for r in crows if r[ci] != ""}
            if len(vals) < 2:
                continue
            best = None
            for (pname, pi), pvals in uniques.items():
                if pname == cname:
                    continue
                share = len(vals & pvals) / len(vals)
                if share >= MIN_OVERLAP and (best is None or share > best[0]):
                    best = (share, pname, pi)
            if best is not None:
                edges.append(Edge(cname, ci, best[1], best[2]))
    return edges


def sample_tables(paths: dict[str, Path], dest: Path, root_rows: int = ROOT_ROWS) -> tuple[dict[str, Path], list[str]]:
    """(table -> file to use, notes). Tables that are small are returned as they are."""
    loaded = {n: _read(p) for n, p in paths.items()}
    if all(len(rows) <= BIG for _, rows in loaded.values()):
        return dict(paths), []
    edges = find_edges(loaded)
    degree = {n: 0 for n in loaded}
    for e in edges:
        degree[e.child] += 1
        degree[e.parent] += 1
    big = [n for n, (_, rows) in loaded.items() if len(rows) > BIG]
    root = max(big, key=lambda n: (degree[n], len(loaded[n][1])))
    kept: dict[str, list[list[str]]] = {root: loaded[root][1][:root_rows]}
    queue = [root]
    while queue:
        cur = queue.pop(0)
        for e in edges:
            if e.parent == cur and e.child not in kept:        # rows that refer to kept rows
                keys = {r[e.parent_col] for r in kept[cur]}
                rows = [r for r in loaded[e.child][1] if r[e.child_col] in keys]
                kept[e.child] = rows[: max(len(kept[cur]), 1) * CHILD_FACTOR]
                queue.append(e.child)
            elif e.child == cur and e.parent not in kept:      # rows that kept rows refer to
                keys = {r[e.child_col] for r in kept[cur]}
                kept[e.parent] = [r for r in loaded[e.parent][1] if r[e.parent_col] in keys]
                queue.append(e.parent)
    dest.mkdir(parents=True, exist_ok=True)
    out, notes = {}, []
    for name, path in paths.items():
        header, rows = loaded[name]
        if len(rows) <= BIG:
            out[name] = path
            continue
        use = kept.get(name, rows[:root_rows])
        target = dest / f"{name}.csv"
        with target.open("w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(header)
            w.writerows(use)
        out[name] = target
        notes.append(f"{name}: {len(use)} of {len(rows)} rows")
    keys = ", ".join(f"{e.child}.{loaded[e.child][0][e.child_col]} -> {e.parent}.{loaded[e.parent][0][e.parent_col]}"
                     for e in edges)
    notes.insert(0, "large source tables cut to rows that still join" + (f" (keys found: {keys})" if keys else ""))
    return out, notes
