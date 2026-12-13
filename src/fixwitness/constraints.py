"""Declared table constraints (PRIMARY KEY, UNIQUE, NOT NULL) and the one legality check every generated input goes through.

Why: a counterexample that breaks a constraint the schema itself declares (a NULL in a NOT NULL column, two rows with the
same primary key) is not a bug in the change, it is data the table cannot hold. Inputs are split into legal ones (the
primary track, full budget) and illegal ones (an extra, separate run). A divergence found only on illegal inputs is
reported as ILLEGAL_INPUT, never as a silent PASS and never as a plain FAIL.

Semantics (each has a unit test in tests/test_constraints.py):
  * PRIMARY KEY implies NOT NULL on every key column; a composite key (a, b) means the PAIR is unique.
  * UNIQUE allows several NULLs: a key with any NULL in it never collides (SQL standard, DuckDB, Postgres).
  * NOT NULL forbids NULL only. NaN in a DOUBLE NOT NULL column stays legal and stays generated.
"""
from __future__ import annotations

import json
import math
from datetime import date, datetime, timedelta


def parse_constraints(text: str, dialect: str | None = None) -> dict[str, dict]:
    """{table: {"not_null": [col], "unique": [[col, ...]], "primary_key": [col] | None}} from CREATE TABLE statements.
    A JSON schema declares none. Keys are the table's bare name and its schema-qualified name (as sqlequiv.parse_schema)."""
    stripped = text.strip()
    if stripped.startswith("{"):
        return {}
    try:
        import sqlglot
        from sqlglot import exp
        trees = sqlglot.parse(stripped, read=dialect)
    except Exception:
        return {}   # parse_schema reports an unreadable schema; here no constraints are known
    from fixwitness.sqlequiv import sanitize_name
    out: dict[str, dict] = {}
    for tree in trees:
        if not isinstance(tree, exp.Create) or not isinstance(tree.this, exp.Schema):
            continue
        tbl = tree.this.this
        not_null: list[str] = []
        unique: list[list[str]] = []
        pk: list[str] | None = None

        def idents(node) -> list[str]:
            return [i.name for i in node.find_all(exp.Identifier)] if node is not None else []

        for item in tree.this.expressions:
            if isinstance(item, exp.ColumnDef):
                for c in item.args.get("constraints") or []:
                    kind = c.args.get("kind")
                    if isinstance(kind, exp.NotNullColumnConstraint) and not kind.args.get("allow_null"):
                        not_null.append(item.name)
                    elif isinstance(kind, exp.PrimaryKeyColumnConstraint):
                        pk = [item.name]
                    elif isinstance(kind, exp.UniqueColumnConstraint):
                        unique.append([item.name])
            elif isinstance(item, exp.PrimaryKey):
                pk = idents(item) or pk
            elif isinstance(item, exp.UniqueColumnConstraint):
                cols = idents(item.this)
                if cols:
                    unique.append(cols)
            elif isinstance(item, exp.Constraint):
                for sub in item.expressions:
                    if isinstance(sub, exp.PrimaryKey):
                        pk = idents(sub) or pk
                    elif isinstance(sub, exp.UniqueColumnConstraint):
                        cols = idents(sub.this)
                        if cols:
                            unique.append(cols)
        if pk:
            not_null.extend(pk)
        info = {"not_null": list(dict.fromkeys(not_null)), "unique": unique + ([pk] if pk else []), "primary_key": pk}
        if info["not_null"] or info["unique"]:
            for name in {tbl.name, sanitize_name([p for p in (tbl.catalog, tbl.db, tbl.name) if p])}:
                out[name] = info
    return out


def _cell(v):
    """A hashable key part; NaN equals NaN and -0.0 equals 0.0 (as in the engines)."""
    if isinstance(v, float):
        return "nan" if math.isnan(v) else (0.0 if v == 0 else v)
    if isinstance(v, (dict, list)):
        return json.dumps(v, sort_keys=True, default=str)
    return v


def breaks(tables: dict[str, list[dict]], constraints: dict[str, dict]) -> list[str]:
    """The declared constraints these rows break (empty list = legal input)."""
    found: list[str] = []
    for t, info in (constraints or {}).items():
        rows = tables.get(t)
        if not rows:
            continue
        for c in info.get("not_null", []):
            if any(r.get(c) is None for r in rows if c in r):
                found.append(f"{t}.{c} NOT NULL")
        for cols in info.get("unique", []):
            seen = set()
            for r in rows:
                if any(c not in r for c in cols):
                    break
                key = tuple(_cell(r[c]) for c in cols)
                if any(v is None for v in key):
                    continue   # NULLs never collide
                if key in seen:
                    label = "PRIMARY KEY" if info.get("primary_key") == cols else "UNIQUE"
                    found.append(f"{t}({', '.join(cols)}) {label}")
                    break
                seen.add(key)
    return found


_DEFAULT = {"integer": 1, "number": 1.0, "text": "a", "date": "2024-01-01", "timestamp": "2024-01-01 00:00:00", "boolean": True}


def _bump(v, kind: str, step: int):
    """A different value of the same kind, or None when the kind has none to offer."""
    if kind == "integer" and isinstance(v, int) and not isinstance(v, bool):
        return v + step
    if kind == "number" and isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v) + step if not math.isnan(v) else float(step)
    if kind == "text" and isinstance(v, str):
        return f"{v}_{step}"
    if kind == "date":
        return (date.fromisoformat(str(v)[:10]) + timedelta(days=step)).isoformat()
    if kind == "timestamp":
        return (datetime.fromisoformat(str(v)) + timedelta(days=step)).isoformat(sep=" ")
    return None


def repair(tables: dict[str, list[dict]], schema: dict[str, dict[str, str]], constraints: dict[str, dict]):
    """The same input made legal: a NULL in a NOT NULL column takes an ordinary value, a repeated key gets a new key.
    None when it cannot be done (the input stays in the illegal track). Never touches nullable columns."""
    try:
        out = {t: [dict(r) for r in rows] for t, rows in tables.items()}
        for t, info in (constraints or {}).items():
            rows = out.get(t)
            if not rows:
                continue
            kinds = schema.get(t, {})
            for c in info.get("not_null", []):
                if c not in kinds:
                    continue
                fill = next((r[c] for r in rows if r.get(c) is not None), _DEFAULT.get(kinds[c]))
                if fill is None:
                    return None
                for r in rows:
                    if r.get(c) is None:
                        r[c] = fill
            for cols in info.get("unique", []):
                if any(c not in kinds for c in cols):
                    continue
                last = cols[-1]
                seen: set = set()
                for r in rows:
                    for step in range(1, 50):
                        key = tuple(_cell(r[c]) for c in cols)
                        if any(v is None for v in key) or key not in seen:
                            break
                        new = _bump(r[last], kinds[last], step)
                        if new is None:
                            return None
                        r[last] = new
                    else:
                        return None
                    key = tuple(_cell(r[c]) for c in cols)
                    if not any(v is None for v in key):
                        seen.add(key)
        return out if not breaks(out, constraints) else None
    except Exception:
        return None


def split_inputs(inputs: list, schema: dict, constraints: dict, make):
    """(legal inputs, [(illegal input, breaks)], repaired count). Legal inputs keep their order; an illegal one is
    kept in the legal track as a repaired copy when it can be repaired and that copy is not already present, and always
    kept (as given) in the illegal track. `make(label, tables)` builds an input object."""
    seen = {json.dumps(i.tables, sort_keys=True, default=str) for i in inputs if not breaks(i.tables, constraints)}
    legal, illegal, repaired = [], [], 0
    for i in inputs:
        why = breaks(i.tables, constraints)
        if not why:
            legal.append(i)
            continue
        illegal.append((i, why))
        fixed = repair(i.tables, schema, constraints)
        if fixed is not None:
            key = json.dumps(fixed, sort_keys=True, default=str)
            if key not in seen:
                seen.add(key)
                legal.append(make(f"{i.label} (repaired to satisfy declared constraints)", fixed))
                repaired += 1
    return legal, illegal, repaired


def from_contracts(contracts: list[dict]) -> dict[str, dict]:
    """The project's own dbt tests (see dbtmode.Graph.contracts: not_null, unique, unique_combination_of_columns) as
    constraints, keyed by the input table. accepted_values is not a constraint this module can generate against."""
    out: dict[str, dict] = {}
    for c in contracts or []:
        info = out.setdefault(c["table"], {"not_null": [], "unique": [], "primary_key": None})
        cols = list(c["columns"])
        if c["test"] == "not_null":
            info["not_null"].extend(x for x in cols if x not in info["not_null"])
        elif c["test"] in ("unique", "unique_combination_of_columns") and cols not in info["unique"]:
            info["unique"].append(cols)
    return {t: i for t, i in out.items() if i["not_null"] or i["unique"]}


def intersect(a: dict[str, dict], b: dict[str, dict]) -> dict[str, dict]:
    """Constraints both sides promise (a constraint only one side declares is not relied on)."""
    out = {}
    for t in a.keys() & b.keys():
        nn = [c for c in a[t]["not_null"] if c in b[t]["not_null"]]
        uq = [u for u in a[t]["unique"] if u in b[t]["unique"]]
        if nn or uq:
            out[t] = {"not_null": nn, "unique": uq, "primary_key": None}
    return out


def merge(a: dict[str, dict], b: dict[str, dict]) -> dict[str, dict]:
    """Union; keys are matched case-insensitively and take the first spelling."""
    out = {t: {"not_null": list(i["not_null"]), "unique": [list(u) for u in i["unique"]], "primary_key": i.get("primary_key")} for t, i in a.items()}
    low = {t.lower(): t for t in out}
    for t, i in b.items():
        k = low.get(t.lower())
        if k is None:
            out[t] = {"not_null": list(i["not_null"]), "unique": [list(u) for u in i["unique"]], "primary_key": i.get("primary_key")}
            low[t.lower()] = t
            continue
        have_nn = {c.lower() for c in out[k]["not_null"]}
        out[k]["not_null"] += [c for c in i["not_null"] if c.lower() not in have_nn]
        have_u = {tuple(x.lower() for x in u) for u in out[k]["unique"]}
        out[k]["unique"] += [list(u) for u in i["unique"] if tuple(x.lower() for x in u) not in have_u]
    return out


def for_schema(constraints: dict[str, dict], schema: dict[str, dict[str, str]]) -> dict[str, dict]:
    """Restrict to the schema's tables (case-insensitive table and column names), renamed to the schema's spelling."""
    out = {}
    tl = {t.lower(): t for t in schema}
    for t, i in (constraints or {}).items():
        st = tl.get(t.lower())
        if st is None:
            continue
        cl = {c.lower(): c for c in schema[st]}
        nn = list(dict.fromkeys(cl[c.lower()] for c in i["not_null"] if c.lower() in cl))
        uq = []
        for u in i["unique"]:
            if all(c.lower() in cl for c in u) and [cl[c.lower()] for c in u] not in uq:
                uq.append([cl[c.lower()] for c in u])
        if nn or uq:
            out[st] = {"not_null": nn, "unique": uq, "primary_key": None}
    return out
