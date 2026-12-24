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


def parse_constraints(text: str, dialect: str | None = None, extended: bool = False) -> dict[str, dict]:
    """{table: {"not_null": [col], "unique": [[col, ...]], "primary_key": [col] | None}} from CREATE TABLE statements.
    A JSON schema declares none. Keys are the table's bare name and its schema-qualified name (as sqlequiv.parse_schema).
    `extended` (the input planner only): also "foreign_keys" {col: [parent_table, parent_col]}, "min" / "max" {col: number}
    from a one-column CHECK against a numeric literal, and "int_bits" {col: 16 | 32 | 64} from SMALLINT / INT / BIGINT.
    Without it the result is exactly what it always was."""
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
        ext: dict[str, dict] = {"foreign_keys": {}, "min": {}, "max": {}, "int_bits": {}}
        not_null: list[str] = []
        unique: list[list[str]] = []
        pk: list[str] | None = None

        def idents(node) -> list[str]:
            return [i.name for i in node.find_all(exp.Identifier)] if node is not None else []

        for item in tree.this.expressions:
            if extended:
                _extended_item(item, ext, exp)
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
        if extended:
            info.update({k: v for k, v in ext.items() if v})
        if info["not_null"] or info["unique"] or any(k in info for k in EXTENDED_KEYS):
            for name in {tbl.name, sanitize_name([p for p in (tbl.catalog, tbl.db, tbl.name) if p])}:
                out[name] = info
    return out


EXTENDED_KEYS = ("foreign_keys", "min", "max", "int_bits", "accepted")
_INT_BITS = {"SMALLINT": 16, "INT": 32, "BIGINT": 64}


def _extended_item(item, ext: dict, exp) -> None:
    """Fill the planner's keys (see parse_constraints) from one item of a CREATE TABLE body."""
    def ref_of(r):
        if r is None or not isinstance(r.this, exp.Schema):
            return None
        cols = [i.name for i in r.this.expressions]
        return [r.this.this.name, cols[0]] if r.this.this is not None and cols else None

    def check_of(node, col_hint=None):
        cond = node.this if node is not None else None
        ops = {exp.GTE: ("min", 0), exp.GT: ("min", 1), exp.LTE: ("max", 0), exp.LT: ("max", -1)}
        if type(cond) not in ops or not isinstance(cond.this, exp.Column) or not isinstance(cond.expression, exp.Literal):
            return
        if cond.expression.is_string or (col_hint and cond.this.name != col_hint):
            return
        key, step = ops[type(cond)]
        try:
            v = float(cond.expression.this)
        except ValueError:
            return
        col = cond.this.name
        integer = ext["int_bits"].get(col) is not None
        if step and integer:
            v += step
        ext[key][col] = int(v) if v.is_integer() else v

    if isinstance(item, exp.ColumnDef):
        dt = item.args.get("kind")
        bits = _INT_BITS.get(dt.this.name) if isinstance(dt, exp.DataType) else None
        if bits:
            ext["int_bits"][item.name] = bits
        for c in item.args.get("constraints") or []:
            kind = c.args.get("kind")
            if isinstance(kind, exp.Reference) and ref_of(kind):
                ext["foreign_keys"][item.name] = ref_of(kind)
            elif isinstance(kind, exp.CheckColumnConstraint):
                check_of(kind, item.name)
    elif isinstance(item, exp.ForeignKey):
        cols = [i.name for i in item.expressions]
        ref = ref_of(item.args.get("reference"))
        if len(cols) == 1 and ref:
            ext["foreign_keys"][cols[0]] = ref
    elif isinstance(item, exp.CheckColumnConstraint):
        check_of(item)


def _carry(i: dict, cl: dict | None = None) -> dict:
    """The planner's keys of one table's info, copied (column names mapped through `cl` when given; unknown ones dropped)."""
    out = {}
    for k in EXTENDED_KEYS:
        if k not in i:
            continue
        v = {(cl[c.lower()] if cl else c): x for c, x in i[k].items() if cl is None or c.lower() in cl}
        if v:
            out[k] = v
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
        for c, (pt, pc) in info.get("foreign_keys", {}).items():
            if pt not in tables:
                continue
            parent = {_cell(r.get(pc)) for r in tables.get(pt, []) if r.get(pc) is not None}
            if any(r.get(c) is not None and _cell(r[c]) not in parent for r in rows if c in r):
                found.append(f"{t}.{c} FOREIGN KEY")
        for key, bad in (("min", lambda v, b: v < b), ("max", lambda v, b: v > b)):
            for c, b in info.get(key, {}).items():
                if any(_num(r.get(c)) is not None and bad(_num(r[c]), b) for r in rows if c in r):
                    found.append(f"{t}.{c} CHECK {key}")
        for c, bits in info.get("int_bits", {}).items():
            lim = 2 ** (bits - 1)
            if any(isinstance(r.get(c), int) and not -lim <= r[c] < lim for r in rows if c in r):
                found.append(f"{t}.{c} INT{bits}")
        for c, allowed in info.get("accepted", {}).items():
            if not allowed:
                continue
            allowed_s = {str(v) for v in allowed}
            if any(r.get(c) is not None and str(r[c]) not in allowed_s for r in rows if c in r):
                found.append(f"{t}.{c} ACCEPTED_VALUES")
    return found


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and not (isinstance(v, float) and math.isnan(v)) else None


_DEFAULT = {"integer": 1, "number": 1.0, "text": "a", "date": "2024-01-01", "timestamp": "2024-01-01 00:00:00", "boolean": True}


def _bump(v, kind: str, step: int):
    """A different value of the same kind, or None when the kind has none to offer."""
    if kind == "integer" and isinstance(v, int) and not isinstance(v, bool):
        # at the top of the 64-bit range step down instead of overflowing the BIGINT column
        return v + step if v + step < 2 ** 63 else v - step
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
        _repair_extended(out, constraints)
        return out if not breaks(out, constraints) else None
    except Exception:
        return None


def _repair_extended(out: dict[str, list[dict]], constraints: dict[str, dict]) -> None:
    """The planner's keys (parse_constraints(extended=True)): values clamped into CHECK bounds and integer widths, an
    orphan foreign key moved to an existing parent key. Nothing happens for constraints without those keys."""
    for t, info in (constraints or {}).items():
        rows = out.get(t) or []
        for c, b in info.get("min", {}).items():
            for r in rows:
                if _num(r.get(c)) is not None and r[c] < b:
                    r[c] = type(r[c])(b)
        for c, b in info.get("max", {}).items():
            for r in rows:
                if _num(r.get(c)) is not None and r[c] > b:
                    r[c] = type(r[c])(b)
        for c, bits in info.get("int_bits", {}).items():
            lim = 2 ** (bits - 1)
            for r in rows:
                if isinstance(r.get(c), int) and not isinstance(r[c], bool):
                    r[c] = max(-lim, min(lim - 1, r[c]))
        for c, allowed in info.get("accepted", {}).items():
            if not allowed:
                continue
            allowed_s = {str(v) for v in allowed}
            first = str(allowed[0])
            for r in rows:
                if c not in r or r[c] is None:
                    continue
                val = r[c]
                if str(val) in allowed_s:
                    continue
                try:
                    if isinstance(val, int) and not isinstance(val, bool):
                        r[c] = int(first)
                    elif isinstance(val, float):
                        r[c] = float(first)
                    else:
                        r[c] = first
                except (ValueError, TypeError):
                    pass
        for c, (pt, pc) in info.get("foreign_keys", {}).items():
            if pt not in out:
                continue
            keys = [r[pc] for r in out[pt] if r.get(pc) is not None]
            have = {_cell(k) for k in keys}
            for r in rows:
                if r.get(c) is not None and _cell(r[c]) not in have:
                    if not keys:
                        return
                    r[c] = keys[0]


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


def from_manifest_tests(graph: dict | None, tables) -> dict[str, dict]:
    """Read dbt manifest tests (unique, not_null, accepted_values, unique_combination_of_columns) on `tables`."""
    try:
        if not isinstance(graph, dict) or tables is None:
            return {}
        import re
        nodes = graph.get("nodes") or {}
        sources = graph.get("sources") or {}
        if not isinstance(nodes, dict) or not isinstance(sources, dict):
            return {}
        tmap = {t.lower(): t for t in tables if isinstance(t, str)}
        if not tmap:
            return {}
        ident_re = re.compile(r"[A-Za-z_]\w*")
        keep = {"unique", "not_null", "accepted_values", "unique_combination_of_columns"}
        raw: dict[str, dict] = {}
        for node in nodes.values():
            if not isinstance(node, dict) or node.get("resource_type") != "test":
                continue
            cfg = node.get("config") or {}
            if not isinstance(cfg, dict) or cfg.get("where") or cfg.get("enabled") is False:
                continue
            meta = node.get("test_metadata")
            if not isinstance(meta, dict):
                continue
            name = meta.get("name")
            if name not in keep:
                continue
            kwargs = meta.get("kwargs") or {}
            if not isinstance(kwargs, dict):
                continue
            if name == "unique_combination_of_columns":
                raw_cols = kwargs.get("combination_of_columns")
                if not isinstance(raw_cols, (list, tuple)) or not raw_cols:
                    continue
                cols = list(raw_cols)
            else:
                col = kwargs.get("column_name") or node.get("column_name")
                if not col:
                    continue
                cols = [col]
            if not all(isinstance(c, str) and ident_re.fullmatch(c) for c in cols):
                continue
            target_id = node.get("attached_node")
            if not target_id:
                dep = node.get("depends_on") or {}
                dep_nodes = dep.get("nodes") if isinstance(dep, dict) else None
                target_id = dep_nodes[0] if isinstance(dep_nodes, (list, tuple)) and dep_nodes else None
            if not isinstance(target_id, str) or not target_id:
                continue
            t_name = None
            if target_id in nodes:
                tnode = nodes[target_id]
                if isinstance(tnode, dict) and tnode.get("resource_type") in ("model", "seed", "snapshot"):
                    t_name = tnode.get("alias") or tnode.get("name")
            elif target_id in sources:
                snode = sources[target_id]
                if isinstance(snode, dict):
                    t_name = snode.get("identifier") or snode.get("name")
            if not isinstance(t_name, str) or not t_name:
                continue
            t_key = tmap.get(t_name.lower())
            if t_key is None:
                continue
            entry = raw.setdefault(t_key, {"not_null": [], "unique": [], "primary_key": None})
            if name == "not_null":
                c = cols[0]
                if c not in entry["not_null"]:
                    entry["not_null"].append(c)
            elif name in ("unique", "unique_combination_of_columns"):
                if cols not in entry["unique"]:
                    entry["unique"].append(cols)
            elif name == "accepted_values":
                vals = kwargs.get("values")
                if not isinstance(vals, (list, tuple)) or not vals:
                    continue
                str_vals = [str(v) for v in vals]
                c = cols[0]
                acc = entry.setdefault("accepted", {})
                if c in acc:
                    both = [v for v in acc[c] if v in str_vals]
                    if both:
                        acc[c] = both
                    else:
                        del acc[c]
                else:
                    acc[c] = str_vals
        out = {}
        for t, entry in raw.items():
            if "accepted" in entry and not entry["accepted"]:
                del entry["accepted"]
            if entry["not_null"] or entry["unique"] or entry.get("accepted"):
                out[t] = entry
        return out
    except Exception:
        return {}


def intersect(a: dict[str, dict], b: dict[str, dict]) -> dict[str, dict]:
    """Constraints both sides promise (a constraint only one side declares is not relied on)."""
    out = {}
    for t in a.keys() & b.keys():
        nn = [c for c in a[t]["not_null"] if c in b[t]["not_null"]]
        uq = [u for u in a[t]["unique"] if u in b[t]["unique"]]
        ext = {k: {c: v for c, v in a[t][k].items() if b[t].get(k, {}).get(c) == v}
               for k in EXTENDED_KEYS if k in a[t] and k in b[t]}
        ext = {k: v for k, v in ext.items() if v}
        if nn or uq or ext:
            out[t] = {"not_null": nn, "unique": uq, "primary_key": None, **ext}
    return out


def merge(a: dict[str, dict], b: dict[str, dict]) -> dict[str, dict]:
    """Union; keys are matched case-insensitively and take the first spelling."""
    out = {t: {"not_null": list(i["not_null"]), "unique": [list(u) for u in i["unique"]], "primary_key": i.get("primary_key"), **_carry(i)}
           for t, i in a.items()}
    low = {t.lower(): t for t in out}
    for t, i in b.items():
        k = low.get(t.lower())
        if k is None:
            out[t] = {"not_null": list(i["not_null"]), "unique": [list(u) for u in i["unique"]], "primary_key": i.get("primary_key"),
                      **_carry(i)}
            low[t.lower()] = t
            continue
        have_nn = {c.lower() for c in out[k]["not_null"]}
        out[k]["not_null"] += [c for c in i["not_null"] if c.lower() not in have_nn]
        have_u = {tuple(x.lower() for x in u) for u in out[k]["unique"]}
        out[k]["unique"] += [list(u) for u in i["unique"] if tuple(x.lower() for x in u) not in have_u]
        for key, v in _carry(i).items():
            have = {c.lower() for c in out[k].get(key, {})}
            out[k].setdefault(key, {}).update({c: x for c, x in v.items() if c.lower() not in have})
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
        ext = _carry(i, cl)
        if nn or uq or ext:
            out[st] = {"not_null": nn, "unique": uq, "primary_key": None, **ext}
    return out
