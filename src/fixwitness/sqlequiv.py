"""SQL equivalence check from a schema alone: old SQL (one dialect) against new SQL (maybe another).

No sample data and no warehouse are needed. From the table schema this module builds inputs that
are known to break SQL rewrites (NULLs, duplicate rows, empty tables, ties, zero and negative
numbers, case and whitespace variants, joinable keys), translates each query from its own dialect
to DuckDB with sqlglot, runs both locally and compares the results.

The answer is one of:
  equivalent  - "proved equivalent (stage, rules used)" when the optional proof stage (sqlprove.py) shows both
                queries reduce to the same statement, else "no difference on N generated inputs" (evidence, not a proof)
  different   - the smallest input found on which the two queries return different results
  error       - a query could not be read, translated or run on every input

The record (`proof`) holds the queries, schema, seed, versions and verdict, and `replay` re-runs it.
"""
from __future__ import annotations

import contextvars
import csv
import datetime
import hashlib
import io
import datetime as _dt
import itertools
import json
import math
import random
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from fixwitness.sql import SqlError, make_bundle, run_query
from fixwitness.equiv.sql_adapter import TimeBudgetExceeded, budget_left, clear_prepared, time_budget

PROOF_FORMAT = "fixwitness.equiv/1"

# Values per kind. None is NULL. Small pools so joins, groups and duplicates collide often.
_POOLS: dict[str, list] = {
    "integer": [None, 0, 1, 2, -1, 10, 2147483647],
    "number": [None, 0.0, 1.0, 2.5, -1.5, 0.1, 100.0],
    # "" is in the pool because Oracle (and engines that map '' to NULL) differ from the rest exactly there
    "text": [None, "", "a", "A", "b", " a", "a ", "ab", "x"],
    # one date in every month and on every weekday (Sun 03-31, Sat 04-06, Fri 05-10, ...), month ends included:
    # rewrites that only differ on a Sunday, in July or on a quarter boundary are otherwise never exercised
    "date": [None, "2024-01-01", "2024-01-31", "2024-02-29", "2024-03-31", "2024-04-06", "2024-05-10", "2024-06-18",
             "2024-07-15", "2024-08-21", "2024-09-30", "2024-10-01", "2024-11-15", "2024-12-31", "1970-01-01",
             # same day of the month in consecutive months (lag/self-join on `month - interval 1 month` only matches then)
             "2024-02-01", "2024-03-01"],
    "timestamp": [None, "2024-01-01 00:00:00", "2024-01-01 23:59:59", "2024-03-31 12:00:00", "2024-06-15 12:30:00",
                  "2024-09-30 23:59:59", "2023-12-31 23:59:59"],
    "boolean": [None, True, False],
}


RANDOM_RESERVE = 50


class EquivError(SqlError):
    pass


# ---------------------------------------------------------------- schema

def _kind_of_type(sql_type: str) -> str:
    t = sql_type.upper()
    if re.match(r"(BIG|SMALL|TINY)?INT|INTEGER|LONG|SERIAL|BIGSERIAL", t) or re.match(r"(NUMBER|NUMERIC|DECIMAL)\s*\(\s*\d+\s*,\s*0\s*\)", t):
        return "integer"
    if re.match(r"(DOUBLE|FLOAT|REAL|DECIMAL|NUMERIC|NUMBER|BIGNUMERIC)", t):
        return "number"
    if t.startswith("BOOL"):
        return "boolean"
    if t == "DATE":
        return "date"
    if t.startswith(("TIMESTAMP", "DATETIME")):
        return "timestamp"
    return "text"


# A STRUCT or LIST/ARRAY column keeps its exact DuckDB type as its kind: "nested:STRUCT(region TEXT, qty INT)".
# Its values are Python dicts and lists (see nested_pool); the flat kinds above cannot hold them.
NESTED = "nested:"


def _nested_kind(sql_type: str, dialect: str | None) -> str:
    t = sql_type.upper().strip()
    if t.startswith(("STRUCT", "ARRAY", "LIST")) or t.endswith("]"):
        try:
            from sqlglot import exp
            dt = exp.DataType.build(sql_type, dialect=dialect)
        except Exception:
            return _kind_of_type(sql_type)
        if dt.is_type(exp.DataType.Type.STRUCT) or dt.is_type(exp.DataType.Type.ARRAY):
            return NESTED + dt.sql(dialect="duckdb")
    return _kind_of_type(sql_type)


def _dt_values(dt) -> list:
    """Edge values for one DuckDB type: NULL, empty and all-NULL containers, and rows that mix the leaf pools."""
    from sqlglot import exp
    if dt.is_type(exp.DataType.Type.STRUCT):
        fields = [(f.name, f.args["kind"]) for f in dt.expressions]
        pools = [(n, _dt_values(k)) for n, k in fields]
        out = [None, {n: None for n, _ in fields}]
        width = max((len(p) for _, p in pools), default=0)
        for i in range(min(width, 12)):
            out.append({n: p[i % len(p)] for n, p in pools})
        return out
    if dt.is_type(exp.DataType.Type.ARRAY):
        inner = [v for v in _dt_values(dt.expressions[0]) if v is not None]
        out = [None, [], [None]]
        out += [[v] for v in inner[:6]]
        out += [[v, w] for v, w in zip(inner, inner[1:] + inner[:1])][:6]
        out.append([inner[0], None] if inner else [None])
        return out
    return list(_POOLS[_kind_of_type(dt.sql(dialect="duckdb"))])


@lru_cache(maxsize=None)
def nested_pool(kind: str) -> tuple:
    from sqlglot import exp
    return tuple(_dt_values(exp.DataType.build(kind[len(NESTED):], dialect="duckdb")))


def pool_of(kind: str) -> list:
    return list(nested_pool(kind)) if kind.startswith(NESTED) else _POOLS[kind]


def _nested_value(kind: str, text: str):
    """One value of a nested kind with `text` in every text leaf (an array gets one element)."""
    from sqlglot import exp

    def fill(dt):
        if dt.is_type(exp.DataType.Type.STRUCT):
            return {f.name: fill(f.args["kind"]) for f in dt.expressions}
        if dt.is_type(exp.DataType.Type.ARRAY):
            return [fill(dt.expressions[0])]
        leaf = _kind_of_type(dt.sql(dialect="duckdb"))
        if leaf == "text":
            return text
        return next((v for v in _POOLS[leaf] if v), _POOLS[leaf][-1])

    return fill(exp.DataType.build(kind[len(NESTED):], dialect="duckdb"))


def _nested_literal_inputs(schema, base, pools, extra_text) -> list[Input]:
    """The queries' own strings inside STRUCT fields and array elements (`UNNEST(params) AS p ... p.key = 'x'`)."""
    out: list[Input] = []
    for t, cols in schema.items():
        for c, k in cols.items():
            if not k.startswith(NESTED) or not base.get(t):
                continue
            for text in extra_text[:8]:
                value = _nested_value(k, text)
                out.append(Input(f"{t}.{c} holds {text!r}", {**base, t: [{**base[t][0], c: value}] + base[t][1:]}))
    return out


_PARAMS_TABLE = "fw_query_params"


def _parameter_matches(schema, sqls, dialect: str | None) -> list[tuple[str, str, str, str | None]]:
    """(table, column, parameter, date format) for `col = @p` and `col = FORMAT_DATE(fmt, @p)` conditions."""
    from sqlglot import exp
    import sqlglot
    if _PARAMS_TABLE not in schema:
        return []
    out: list = []
    for sql in sqls or ():
        try:
            tree = sqlglot.parse_one(sql.strip().rstrip(";"), read=dialect)
        except Exception:
            continue
        for eq in tree.find_all(exp.EQ):
            for col, other in ((eq.this, eq.expression), (eq.expression, eq.this)):
                if not isinstance(col, exp.Column):
                    continue
                fmt = None
                if isinstance(other, exp.TimeToStr):
                    fmt, other = other.text("format"), other.this
                while isinstance(other, (exp.Cast, exp.TsOrDsToDate, exp.Paren)):
                    other = other.this
                if isinstance(other, exp.Parameter):
                    param = other.name
                elif isinstance(other, exp.Subquery) and any(t.name == _PARAMS_TABLE for t in other.find_all(exp.Table)):
                    param = next((c.name for c in other.find_all(exp.Column)), None)
                else:
                    continue
                if param not in schema[_PARAMS_TABLE]:
                    continue
                for t, cols in schema.items():
                    name = next((c for c in cols if c.lower() == col.name.lower()), None)
                    if name and t != _PARAMS_TABLE and (t, name, param, fmt) not in out:
                        out.append((t, name, param, fmt))
    return out


def _match_parameters(tables, matches):
    """The rows with the matched columns set from one parameter row, so that those conditions can hold."""
    if not matches or not tables.get(_PARAMS_TABLE):
        return tables
    params = dict(tables[_PARAMS_TABLE][0])
    out = {**tables, _PARAMS_TABLE: [params]}
    for t, c, p, fmt in matches:
        value = params.get(p)
        if fmt and value is not None:
            try:
                value = _dt.datetime.fromisoformat(str(value)).strftime(fmt)
            except ValueError:
                continue
        out[t] = [{**r, c: value} for r in out.get(t, [])]
    return out


_MAX_COUNT_ROWS = 1000


def _large_count_inputs(schema, base, pools, extra_text, agg_thresholds) -> list[Input]:
    """A count threshold too large for the small tables: that many equal rows, or array elements, in one group.
    COUNT thresholds up to 12 are covered by _agg_threshold_inputs."""
    lits = sorted({int(v) for f, _, _, v in (agg_thresholds or []) if f == "count" and 12 < v <= _MAX_COUNT_ROWS})[:3]
    out: list[Input] = []
    texts = [None] + list(extra_text[:3])
    for lit in lits:
        for t, cols in schema.items():
            if not base.get(t):
                continue
            arrays = [(c, k) for c, k in cols.items() if k.startswith(NESTED) and k.rstrip().endswith("]")]
            for n in (lit, lit - 1):
                out.append(Input(f"{t}: {n} equal rows (count boundary)", {**base, t: [dict(base[t][0]) for _ in range(n)]}))
                for c, k in arrays:
                    for text in texts:
                        element = _nested_value(k, "a" if text is None else text)[0]
                        row = {**base[t][0], c: [element] * n}
                        out.append(Input(f"{t}.{c}: {n} elements {text!r} (count boundary)", {**base, t: [row]}))
    return out


def sanitize_name(parts: list[str]) -> str:
    """db.schema.table -> db__schema__table, so tables of one name in different schemas never collide."""
    return "__".join(p for p in parts if p)


def sanitize_refs(sql: str, schema: dict[str, dict[str, str]], dialect: str | None) -> str:
    """Rewrite schema-qualified table references (a.orders, db.sch.orders) to the schema's own name for that
    table: the sanitized `a__orders` when the schema holds it, else the bare name. The SQL is returned
    unchanged when nothing is qualified or when sqlglot is missing or cannot read it."""
    if "." not in sql:
        return sql
    try:
        import sqlglot
        from sqlglot import exp
        trees = sqlglot.parse(sql, read=dialect)
    except Exception:
        return sql
    low = {t.lower(): t for t in schema}
    changed = False
    for tree in trees:
        if tree is None:
            continue
        for tbl in tree.find_all(exp.Table):
            # a qualified name (sch.orders) is always a real table, even when a CTE has the same bare name:
            # dbt models commonly read `with orders as (select * from db.sch.orders)`
            if not (tbl.db or tbl.catalog):
                continue
            full = sanitize_name([tbl.catalog, tbl.db, tbl.name]).lower()
            target = low.get(full) or low.get(tbl.name.lower())
            if target:
                tbl.set("catalog", None)
                tbl.set("db", None)
                tbl.set("this", exp.to_identifier(target))
                changed = True
    if not changed:
        return sql
    try:
        return ";\n".join(t.sql(dialect=dialect) for t in trees if t is not None)
    except Exception:
        return sql


def parse_schema(text: str, dialect: str | None = None) -> dict[str, dict[str, str]]:
    """{table: {column: kind}} from CREATE TABLE statements (any sqlglot dialect) or a JSON object
    {"orders": {"id": "int", "amount": "decimal(10,2)"}}."""
    stripped = text.strip()
    if stripped.startswith("{"):
        try:
            body = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise EquivError(f"schema is not valid JSON: {exc}") from exc
        schema = {sanitize_name(t.split(".")): {c: _nested_kind(str(ty), None) for c, ty in cols.items()} for t, cols in body.items()}
    else:
        try:
            import sqlglot
            from sqlglot import exp
        except ImportError as exc:
            raise EquivError("a SQL schema needs sqlglot (pip install sqlglot)") from exc
        schema = {}
        qualified: dict[str, list[tuple[str, dict]]] = {}   # bare name -> [(sanitized name, columns)]
        try:
            trees = sqlglot.parse(stripped, read=dialect)
        except Exception as exc:
            raise EquivError(f"could not read the schema as {dialect or 'generic'} SQL: {exc}") from exc
        for tree in trees:
            if not isinstance(tree, exp.Create) or not isinstance(tree.this, exp.Schema):
                continue
            tbl = tree.this.this
            name = tbl.name
            full = sanitize_name([p for p in (tbl.catalog, tbl.db, tbl.name) if p])
            cols = {}
            for col in tree.this.expressions:
                if isinstance(col, exp.ColumnDef):
                    kind = col.args.get("kind")
                    cols[col.name] = _nested_kind(kind.sql(dialect=dialect), dialect) if kind is not None else "text"
            if cols:
                qualified.setdefault(name.lower(), []).append((name, full, cols))
        for entries in qualified.values():
            if len({f for _, f, _ in entries}) > 1:   # a.orders and b.orders: one name each, never merged
                for _, full, cols in entries:
                    schema[full] = cols
            else:
                schema[entries[0][0]] = entries[-1][2]
    if not schema or not all(schema.values()):
        raise EquivError("the schema names no table with columns. Give one CREATE TABLE per table the query reads, e.g. "
                         "`create table orders (id integer, amount double);`, or JSON like {\"orders\": {\"id\": \"int\"}}")
    return schema


# ---------------------------------------------------------------- input generation

@dataclass
class Input:
    label: str
    tables: dict[str, list[dict]] = field(default_factory=dict)  # table -> rows (column -> value)
    mechanism: str = "legacy"


def _csv(schema_cols: dict[str, str], rows: list[dict]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(list(schema_cols))
    empty = "\x00empty\x00"  # the empty string is written as "" so it stays distinct from NULL (a bare empty field)
    for r in rows:
        w.writerow([("" if r[c] is None else empty if r[c] == "" else json.dumps(r[c], default=str) if isinstance(r[c], (dict, list)) else
                     "true" if r[c] is True else "false" if r[c] is False else r[c]) for c in schema_cols])
    return buf.getvalue().replace(empty, '""').encode("utf-8")


def bundle_of(schema: dict[str, dict[str, str]], tables: dict[str, list[dict]]) -> bytes:
    return make_bundle({t: _csv(schema[t], tables.get(t, [])) for t in schema},
                       {t: dict(cols) for t, cols in schema.items()})


def _typical(schema: dict[str, dict[str, str]], rnd: random.Random, rows: int = 4) -> dict[str, list[dict]]:
    out = {}
    for t, cols in schema.items():
        out[t] = [{c: rnd.choice([v for v in pool_of(k) if v is not None]) for c, k in cols.items()}
                  for _ in range(rows)]
    return out


_DATE_LITERAL = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")


class _DatesList(list):
    """List of harvested dates carrying the raw base literals for timestamp boundary expansion."""

    def __init__(self, items=(), base_dates: list[str] | None = None):
        super().__init__(items)
        self.base_dates: list[str] = list(base_dates or [])


class _BoundsList(list):
    """List of harvested numeric bounds carrying expression-inverted and cast-boundary targets."""

    def __init__(self, items=(), expr_bounds: list[tuple[str, list[float | int]]] | None = None,
                 cast_bounds: list[tuple[str, int]] | None = None, prod_bounds: list | None = None):
        super().__init__(items)
        self.prod_bounds: list[tuple[str, str, float | int]] = list(prod_bounds or [])
        self.expr_bounds: list[tuple[str, list[float | int]]] = list(expr_bounds or [])
        self.cast_bounds: list[tuple[str, int]] = list(cast_bounds or [])


class _AggList(list):
    """List of harvested aggregate thresholds carrying window-order and round-in-agg targets."""

    def __init__(self, items=(), window_specs: list[tuple[tuple[str, ...], list[str]]] | None = None,
                 round_aggs: list[tuple[tuple[str, ...], int]] | None = None):
        super().__init__(items)
        self.window_specs: list[tuple[tuple[str, ...], list[str]]] = list(window_specs or [])
        self.round_aggs: list[tuple[tuple[str, ...], int]] = list(round_aggs or [])


def harvest_dates(*sqls: str) -> list[str]:
    """Dates written in the queries, plus the day before and after each: a boundary rewrite
    (`between` vs `<`, `>=` vs `>`) only shows on exactly these days."""
    from datetime import date, timedelta
    out: list[str] = []
    base_dates: list[str] = []
    for sql in sqls:
        for lit in _DATE_LITERAL.findall(sql or ""):
            try:
                d = date.fromisoformat(lit)
            except ValueError:
                continue
            iso = d.isoformat()
            if iso not in base_dates:
                base_dates.append(iso)
            for k in (0, -1, 1):
                try:
                    v = (d + timedelta(days=k)).isoformat()
                except OverflowError:  # 9999-12-31 + 1 or 0001-01-01 - 1: open-ended sentinels in real projects
                    continue
                if v not in out:
                    out.append(v)
    if any(_NOW_RE.search(sql or "") for sql in sqls):
        # "last N days" filters (bucket_end >= current_date - 7, incremental lookbacks) drop every row dated in
        # 2024; give the generator dates around today so such rows survive both queries
        today = date.today()
        now_dates = [(today + timedelta(days=k)).isoformat() for k in (-1, 0, -2, -3, -6, -7, -8, -14, -29, -30, -31, -90, -365, 1)]
        out += [v for v in now_dates if v not in out]
        if today.isoformat() not in base_dates:
            base_dates.append(today.isoformat())
        dl = _DatesList(out, base_dates=base_dates)
        dl.now_dates = now_dates   # generate_inputs puts these first, so typical rows are recent
        return dl
    return _DatesList(out, base_dates=base_dates)


_NOW_RE = re.compile(r"\b(current_timestamp|current_date|current_datetime|now\s*\(|getdate\s*\(|sysdate|systimestamp|localtimestamp)",
                     re.IGNORECASE)


_INT_CAST_RE = re.compile(r"^(BIG|SMALL|TINY|MEDIUM)?INT(EGER|2|4|8)?\b|^(SIGNED|UNSIGNED)\b")


def _invert_single_col_expr(expr, lit: float | int, num_fn) -> tuple[str, list[float | int]] | None:
    """Closed-form inverse of a single-column expression `f(x)` for targets `L - 1, L, L + 1`."""
    from sqlglot import exp
    cols = list(expr.find_all(exp.Column))
    if not cols:
        return None
    col_ids = {((c.table or "").lower(), c.name.lower()) for c in cols}
    if len(col_ids) != 1:
        return None
    col_name = cols[0].name.lower()

    def unwrap(n):
        while isinstance(n, exp.Paren):
            n = n.this
        return n

    def is_col(n) -> bool:
        return isinstance(unwrap(n), exp.Column)

    def solve(node, targets: list[float], base_l: float | None) -> list[float] | None:
        node = unwrap(node)
        if isinstance(node, exp.Column):
            return list(targets)
        if isinstance(node, exp.Neg):
            return solve(node.this, [-t for t in targets], -base_l if base_l is not None else None)
        if isinstance(node, exp.Abs) or (isinstance(node, exp.Anonymous) and node.name.upper() == "ABS" and len(node.expressions) == 1):
            arg = node.this if isinstance(node, exp.Abs) else node.expressions[0]
            expanded = [v for t in targets if t >= 0 for v in ((-t, t) if t > 0 else (0.0,))]
            return solve(arg, expanded, None)
        if isinstance(node, exp.Add):
            for side, other in ((node.left, node.right), (node.right, node.left)):
                c = num_fn(other)
                if c is not None and not list(other.find_all(exp.Column)):
                    return solve(side, [t - c for t in targets], base_l - c if base_l is not None else None)
            return None
        if isinstance(node, exp.Sub):
            c_r = num_fn(node.right)
            if c_r is not None and not list(node.right.find_all(exp.Column)):
                return solve(node.left, [t + c_r for t in targets], base_l + c_r if base_l is not None else None)
            c_l = num_fn(node.left)
            if c_l is not None and not list(node.left.find_all(exp.Column)):
                return solve(node.right, [c_l - t for t in targets], c_l - base_l if base_l is not None else None)
            return None
        if isinstance(node, exp.Mul):
            if is_col(node.left) and is_col(node.right):
                roots: list[float] = []
                if base_l is not None and base_l >= 0:
                    r0 = math.sqrt(base_l)
                    roots.extend([-r0, -(r0 + 1.0), -(r0 - 1.0), r0, r0 - 1.0, r0 + 1.0])
                    fl, ce = float(math.floor(r0)), float(math.ceil(r0))
                    roots.extend([-ce, -fl, fl, ce])
                for t in targets:
                    if t == 0:
                        roots.extend([-1.0, 0.0, 1.0])
                    elif t > 0:
                        r = math.sqrt(t)
                        roots.extend([-r, r])
                return roots
            for side, other in ((node.left, node.right), (node.right, node.left)):
                c = num_fn(other)
                if c is not None and c != 0 and not list(other.find_all(exp.Column)):
                    next_t = [t / c for t in targets]
                    if base_l is not None:
                        q = base_l / c
                        next_t.extend([q - 1.0, q, q + 1.0])
                    return solve(side, next_t, base_l / c if base_l is not None else None)
            return None
        if isinstance(node, exp.Div):
            c = num_fn(node.right)
            if c is not None and c != 0 and not list(node.right.find_all(exp.Column)):
                return solve(node.left, [t * c for t in targets], base_l * c if base_l is not None else None)
            return None
        is_sq = (isinstance(node, exp.Pow) and is_col(node.this) and num_fn(node.expression) == 2) or (
            isinstance(node, exp.Anonymous) and (
                (node.name.upper() == "SQUARE" and len(node.expressions) == 1 and is_col(node.expressions[0]))
                or (node.name.upper() in ("POW", "POWER") and len(node.expressions) == 2 and is_col(node.expressions[0]) and num_fn(node.expressions[1]) == 2)
            )
        )
        if is_sq:
            arg = node.this if isinstance(node, exp.Pow) else node.expressions[0]
            return solve(exp.Mul(this=arg.copy(), expression=arg.copy()), targets, base_l)
        return None

    raw = solve(expr, [float(lit - 1), float(lit), float(lit + 1)], float(lit))
    if not raw:
        return None
    vals: list[float | int] = []
    for v in raw:
        if math.isnan(v) or math.isinf(v):
            continue
        rv = int(round(v)) if abs(v - round(v)) < 1e-9 else round(v, 6)
        if rv not in vals:
            vals.append(rv)
    return (col_name, vals[:8]) if vals else None


def _extract_cast_or_round_col(node, num_fn) -> str | None:
    """Column name inside CAST(col AS INT|BIGINT), FLOOR, CEIL, ROUND(col[, 0]), or TRUNC."""
    from sqlglot import exp
    while isinstance(node, exp.Paren):
        node = node.this
    if isinstance(node, (exp.Cast, exp.TryCast)) and isinstance(node.this, exp.Column):
        to = node.args.get("to")
        if to is not None and _INT_CAST_RE.match(to.sql().upper()):
            return node.this.name.lower()
    if isinstance(node, (exp.Floor, exp.Ceil)) and isinstance(node.this, exp.Column):
        return node.this.name.lower()
    if isinstance(node, exp.Round) and isinstance(node.this, exp.Column):
        dec = node.args.get("decimals")
        if dec is None or num_fn(dec) == 0:
            return node.this.name.lower()
    if isinstance(node, exp.Anonymous) and node.name.upper() in ("FLOOR", "CEIL", "CEILING", "TRUNC", "TRUNCATE", "ROUND"):
        args = node.expressions
        if len(args) == 1 and isinstance(args[0], exp.Column):
            return args[0].name.lower()
        if len(args) == 2 and isinstance(args[0], exp.Column) and node.name.upper() in ("TRUNC", "TRUNCATE", "ROUND") and num_fn(args[1]) == 0:
            return args[0].name.lower()
    if hasattr(exp, "Trunc") and isinstance(node, exp.Trunc) and isinstance(node.this, exp.Column):
        dec = node.args.get("decimals")
        if dec is None or num_fn(dec) == 0:
            return node.this.name.lower()
    return None


_INT64_MIN, _INT64_MAX = -(2 ** 63), 2 ** 63 - 1


def harvest_bounds(*sqls: str, dialect: str | None = None, limit: int = 60) -> list[tuple[str | None, float | int]]:
    """Numbers the queries compare a column with (=, <>, >, >=, <, <=, IN, BETWEEN), as (column name, value): the literal
    and its neighbours literal-1 and literal+1, plus 0. A rewrite of `x > 10` into `x >= 10` (or of a BETWEEN's end) only
    differs on exactly these values. The column is the bare column name (lower case), or a column inside a derived expression.
    NULL is already in every pool."""
    out: list[tuple[str | None, float | int]] = []
    expr_bounds: list[tuple[str, list[float | int]]] = []
    cast_bounds: list[tuple[str, int]] = []
    prod_bounds: list[tuple[str, str, float | int]] = []
    bare_int_lits: dict[str, list[int]] = {}
    cast_cols_seen: set[str] = set()

    def add(col, v):
        for x in (v - 1, v, v + 1, 0, -v, -v - 1):  # -v, -v-1: `x*x > 25` vs `x > 5` differs only on negatives
            if (col, x) not in out:
                out.append((col, x))

    def num(node):
        from sqlglot import exp
        neg = False
        while isinstance(node, (exp.Paren, exp.Neg)):
            neg ^= isinstance(node, exp.Neg)
            node = node.this
        if isinstance(node, exp.Literal) and not node.is_string:
            try:
                v = float(node.name)
            except ValueError:
                return None
            v = int(v) if v.is_integer() and "." not in node.name else v
            return -v if neg else v
        return None

    for sql in sqls:
        if not sql:
            continue
        try:
            import sqlglot
            from sqlglot import exp
            tree = sqlglot.parse_one(sql.strip().rstrip(";"), read=dialect)
        except Exception:
            continue
        for n in tree.walk():
            nd = n[0] if isinstance(n, tuple) else n
            cc = _extract_cast_or_round_col(nd, num)
            if cc:
                cast_cols_seen.add(cc)
        for node in tree.find_all(exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE, exp.In, exp.Between):
            pairs = []
            if isinstance(node, exp.Between):
                pairs = [(node.this, node.args.get("low")), (node.this, node.args.get("high"))]
            elif isinstance(node, exp.In):
                pairs = [(node.this, e) for e in node.expressions]
            else:
                pairs = [(node.left, node.right), (node.right, node.left)]
            for c, lit in pairs:
                v = num(lit) if lit is not None else None
                if v is None:
                    continue
                if isinstance(c, exp.Column):
                    add(c.name.lower(), v)
                    if float(v).is_integer():
                        bare_int_lits.setdefault(c.name.lower(), []).append(int(v))
                elif num(c) is None:
                    # derived expressions such as round(amount) >= 1000
                    for col_name in dict.fromkeys(col.name.lower() for col in c.find_all(exp.Column)):
                        add(col_name, v)
                    if isinstance(c, exp.Mul) and isinstance(c.left, exp.Column) and isinstance(c.right, exp.Column):
                        pb = (c.left.name.lower(), c.right.name.lower(), v)  # a * b >= 1000: needs a row where the product is 999, 1000, 1001
                        if pb[0] != pb[1] and pb not in prod_bounds:
                            prod_bounds.append(pb)
                    inv = _invert_single_col_expr(c, v, num)
                    if inv is not None and inv not in expr_bounds:
                        expr_bounds.append(inv)
                    cast_col = _extract_cast_or_round_col(c, num)
                    if cast_col is not None and float(v).is_integer() and (cast_col, int(v)) not in cast_bounds:
                        cast_bounds.append((cast_col, int(v)))
    for cc in sorted(cast_cols_seen):
        for iv in bare_int_lits.get(cc, []):
            if (cc, iv) not in cast_bounds:
                cast_bounds.append((cc, iv))
    return _BoundsList(out[:limit], expr_bounds=expr_bounds[:4], cast_bounds=cast_bounds[:4], prod_bounds=prod_bounds[:4])


def harvest_agg_thresholds(*sqls: str, dialect: str | None = None, limit: int = 24) -> list[tuple[str, str | None, str, float | int]]:
    """(aggregate, column, operator, literal) for comparisons of SUM/AVG/MIN/MAX/COUNT with a number, in HAVING or against a
    scalar subquery, so that generate_inputs can make tables whose aggregate lands on literal-1, literal and literal+1."""
    from sqlglot import exp
    out: list[tuple[str, str | None, str, float | int]] = []
    win_by_part: dict[tuple[str, ...], list[str]] = {}
    round_aggs: list[tuple[tuple[str, ...], int]] = []
    flip = {"GT": "LT", "GTE": "LTE", "LT": "GT", "LTE": "GTE", "EQ": "EQ", "NEQ": "NEQ"}
    agg_types = {exp.Sum: "sum", exp.Avg: "avg", exp.Min: "min", exp.Max: "max", exp.Count: "count"}

    def num(node):
        neg = False
        while isinstance(node, (exp.Paren, exp.Neg)):
            neg ^= isinstance(node, exp.Neg)
            node = node.this
        if isinstance(node, exp.Literal) and not node.is_string:
            try:
                v = float(node.name)
            except ValueError:
                return None
            v = int(v) if v.is_integer() and "." not in node.name else v
            return -v if neg else v
        return None

    def unwrap(node):
        while isinstance(node, exp.Paren):
            node = node.this
        return node

    for sql in sqls:
        if not sql:
            continue
        try:
            import sqlglot
            tree = sqlglot.parse_one(sql.strip().rstrip(";"), read=dialect)
        except Exception:
            continue
        # window/ranking functions with PARTITION BY and ORDER BY
        for w in tree.find_all(exp.Window):
            w_ord = w.args.get("order")
            if w_ord is None or not getattr(w_ord, "expressions", None):
                continue
            p_cols = [c.name.lower() for pe in (w.args.get("partition_by") or []) for c in pe.find_all(exp.Column)]
            part_key = tuple(dict.fromkeys(p_cols))
            o_cols = [c.name.lower() for oe in w_ord.expressions for c in oe.find_all(exp.Column)]
            bucket = win_by_part.setdefault(part_key, [])
            for oc in o_cols:
                if oc not in bucket:
                    bucket.append(oc)
        # ROUND(expr, n) inside or feeding an aggregate, or in a select list that
        # multiplies or divides by another column (round-then-multiply vs multiply-then-round)
        if any(True for _ in tree.find_all(exp.AggFunc)) or any(True for _ in tree.find_all(exp.Round)) or any(
                n.name.upper() == "ROUND" for n in tree.find_all(exp.Anonymous)):
            for rnd_node in tree.find_all(exp.Round, exp.Anonymous):
                if isinstance(rnd_node, exp.Anonymous) and rnd_node.name.upper() != "ROUND":
                    continue
                inner = rnd_node.this if isinstance(rnd_node, exp.Round) else (rnd_node.expressions[0] if rnd_node.expressions else None)
                dec = rnd_node.args.get("decimals") if isinstance(rnd_node, exp.Round) else (rnd_node.expressions[1] if len(rnd_node.expressions) > 1 else None)
                if inner is None:
                    continue
                n_val = 0 if dec is None else num(dec)
                if n_val is None or not float(n_val).is_integer() or not (0 <= int(n_val) <= 6):
                    continue
                op_cols = tuple(dict.fromkeys(c.name.lower() for c in inner.find_all(exp.Column)))
                if 1 <= len(op_cols) <= 2 and (op_cols, int(n_val)) not in round_aggs:
                    round_aggs.append((op_cols, int(n_val)))
        for node in tree.find_all(exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE):
            op_name = type(node).__name__.upper()
            for lhs, rhs, op in ((node.left, node.right, op_name), (node.right, node.left, flip.get(op_name, op_name))):
                v = num(rhs)
                if v is None:
                    continue
                target = unwrap(lhs)
                if isinstance(target, exp.Subquery):
                    sel = target.this
                    if isinstance(sel, exp.Select) and len(sel.expressions) == 1:
                        e = sel.expressions[0]
                        target = unwrap(e.this if isinstance(e, exp.Alias) else e)
                if isinstance(target, exp.Column) and not target.table:
                    # `COUNT(*) AS n ... HAVING n >= 500`: the name stands for the aggregate
                    sel = node.find_ancestor(exp.Select)
                    named = [e.this for e in (sel.expressions if sel is not None else [])
                             if isinstance(e, exp.Alias) and e.alias.lower() == target.name.lower()]
                    if named and node.find_ancestor(exp.Having) is not None:
                        target = unwrap(named[0])
                agg_name = next((name for cls, name in agg_types.items() if isinstance(target, cls)), None)
                if agg_name is None:
                    continue
                cols = [c.name.lower() for c in target.find_all(exp.Column)]
                item = (agg_name, cols[0] if cols else None, op, v)
                if item not in out:
                    out.append(item)
    window_specs = [(pk, ocs) for pk, ocs in win_by_part.items() if len(ocs) >= 2][:2]
    return _AggList(out[:limit], window_specs=window_specs, round_aggs=round_aggs[:2])


def _expr_threshold_inputs(schema, base, pools, expr_bounds) -> list[Input]:
    """Values putting single-column expressions at L-1, L, L+1 including negative roots."""
    out: list[Input] = []
    for col_name, vals in expr_bounds or []:
        for t, cols in schema.items():
            if not base.get(t):
                continue
            for c, k in cols.items():
                if k not in ("integer", "number") or c.lower() != col_name:
                    continue
                for v in vals:
                    if k == "integer":
                        if not float(v).is_integer():
                            continue
                        typed_v: float | int = int(v)
                        if not _INT64_MIN <= typed_v <= _INT64_MAX:
                            continue
                    else:
                        typed_v = float(v)
                    if typed_v in pools[k]:
                        continue
                    out.append(Input(f"{t}.{c} = {typed_v!r} in one row (expr threshold)",
                                     {**base, t: [{**base[t][0], c: typed_v}] + base[t][1:]}))
    return out


def _product_threshold_inputs(schema, base, pools, prod_bounds) -> list[Input]:
    """One row per table where `a * b` is L-1, L and L+1 (a = target, b = 1, and the other way round)."""
    out: list[Input] = []
    for a, b, lit in prod_bounds or []:
        for t, cols in schema.items():
            low = {c.lower(): c for c in cols}
            if not base.get(t) or a not in low or b not in low:
                continue
            ca, cb = low[a], low[b]
            if cols[ca] not in ("integer", "number") or cols[cb] not in ("integer", "number"):
                continue
            for target in (lit - 1, lit, lit + 1):
                for x, y in ((target, 1), (1, target)):
                    row = {**base[t][0], ca: x, cb: y}
                    for col, kind in ((ca, cols[ca]), (cb, cols[cb])):
                        if kind == "number":
                            row[col] = float(row[col])
                    out.append(Input(f"{t}: {ca} * {cb} = {target!r} in one row (product threshold)", {**base, t: [row] + base[t][1:]}))
    return out


def _cast_boundary_inputs(schema, base, pools, cast_bounds) -> list[Input]:
    """Fractional values around integer boundary L for CAST/FLOOR/CEIL/ROUND/TRUNC."""
    out: list[Input] = []
    for col_name, lit in cast_bounds or []:
        fracs = [round(lit + d, 6) for d in (-0.5, -0.1, 0.1, 0.5, 0.9)]
        for t, cols in schema.items():
            if not base.get(t):
                continue
            for c, k in cols.items():
                if k != "number" or c.lower() != col_name:
                    continue
                for v in fracs:
                    if v in pools[k]:
                        continue
                    out.append(Input(f"{t}.{c} = {v!r} in one row (cast boundary)",
                                     {**base, t: [{**base[t][0], c: v}] + base[t][1:]}))
    return out


def _timestamp_date_inputs(schema, base, pools, dates) -> list[Input]:
    """Intra-day and day-boundary timestamps around harvested dates D."""
    from datetime import date, timedelta
    ts_cols = [(t, c) for t, cols in schema.items() if base.get(t) for c, k in cols.items() if k == "timestamp"]
    if not ts_cols or not dates:
        return []
    base_dates = getattr(dates, "base_dates", None) or list(dates)[:2]
    out: list[Input] = []
    for iso in base_dates[:2]:
        try:
            d = date.fromisoformat(iso)
        except ValueError:
            continue
        stamps = [f"{iso} 00:00:00", f"{iso} 00:00:01", f"{iso} 12:00:00", f"{iso} 23:59:59"]
        for k, hms in ((-1, "23:59:59"), (1, "00:00:00")):
            try:  # no day before 0001-01-01 or after 9999-12-31 (open-ended sentinels)
                stamps.append(f"{(d + timedelta(days=k)).isoformat()} {hms}")
            except OverflowError:
                pass
        for t, c in ts_cols:
            for ts in stamps:
                if ts in pools["timestamp"]:
                    continue
                out.append(Input(f"{t}.{c} = {ts!r} in one row (timestamp boundary)",
                                 {**base, t: [{**base[t][0], c: ts}] + base[t][1:]}))
    return out


def _ordered_domain(pools, kind: str, count: int) -> list:
    """Sorted distinct non-NULL values for `kind`, padded deterministically if the pool has fewer than `count` items."""
    vals = sorted({v for v in pools.get(kind, []) if v is not None})
    if len(vals) >= count:
        return vals[:count]
    fallbacks = {
        "integer": [1, 2, 3],
        "number": [10.0, 20.0, 30.0],
        "date": ["2024-01-01", "2024-06-15", "2024-12-31"],
        "timestamp": ["2024-01-01 00:00:00", "2024-06-15 12:00:00", "2024-12-31 23:59:59"],
        "text": ["a", "b", "c"],
    }
    for fb in fallbacks.get(kind, [1, 2, 3]):
        if fb not in vals:
            vals.append(fb)
    return sorted(vals)[:count]


def _window_order_inputs(schema, base, pools, window_specs) -> list[Input]:
    """2- and 3-row same-partition inputs with opposing ORDER BY columns and first-column tie variant."""
    orderable = {"integer", "number", "date", "timestamp", "text"}
    out: list[Input] = []
    for part_key, order_cols in window_specs or []:
        for t, cols in schema.items():
            if not base.get(t):
                continue
            by_low = {c.lower(): c for c in cols}
            if not all(pk in by_low for pk in part_key):
                continue
            p_cols = [by_low[pk] for pk in part_key]
            o_cols = [by_low[oc] for oc in order_cols if oc in by_low and cols[by_low[oc]] in orderable]
            if len(o_cols) < 2:
                continue
            for nrows in (2, 3):
                for tie_first in (False, True):
                    rows = []
                    for ri in range(nrows):
                        row = dict(base[t][0])
                        for pc in p_cols:
                            row[pc] = _ordered_domain(pools, cols[pc], 1)[0]
                        if tie_first:
                            first_vals = _ordered_domain(pools, cols[o_cols[0]], 3)
                            row[o_cols[0]] = first_vals[min(1, len(first_vals) - 1)]
                            for j, oc in enumerate(o_cols[1:]):
                                vs = _ordered_domain(pools, cols[oc], nrows)
                                row[oc] = vs[ri] if j == 0 else vs[nrows - 1 - ri]
                        else:
                            for j, oc in enumerate(o_cols):
                                vs = _ordered_domain(pools, cols[oc], nrows)
                                row[oc] = vs[ri] if j == 0 else vs[nrows - 1 - ri]
                        for other_c, other_k in cols.items():
                            if other_c not in p_cols and other_c not in o_cols and other_k in orderable:
                                ovs = _ordered_domain(pools, other_k, nrows)
                                row[other_c] = ovs[ri % len(ovs)]
                        rows.append(row)
                    mode = "tie on first order col" if tie_first else "opposing order cols"
                    out.append(Input(f"{t}: window order disagreement ({nrows} rows, {mode})", {**base, t: rows}))
    return out


def _round_agg_inputs(schema, base, round_aggs) -> list[Input]:
    """3-row same-group inputs giving (n+1)-decimal values just below and above half a unit."""
    out: list[Input] = []
    for op_cols, n in round_aggs or []:
        unit = 10 ** (-n)
        sub = 10 ** (-(n + 1))
        below = round(33 * unit + 4 * sub, n + 1)
        above = round(33 * unit + 5 * sub, n + 1)
        for t, cols in schema.items():
            if not base.get(t):
                continue
            by_low = {c.lower(): c for c in cols}
            if not all(oc in by_low for oc in op_cols):
                continue
            num_ops = [by_low[oc] for oc in op_cols if cols[by_low[oc]] == "number"]
            if not num_ops:
                continue
            primary = num_ops[0]
            secondary = next((by_low[oc] for oc in op_cols if by_low[oc] != primary), None)
            for val, tag in ((below, "below half"), (above, "above half")):
                tmpl = dict(base[t][0])
                tmpl[primary] = val
                if secondary is not None:
                    tmpl[secondary] = 1.0 if cols[secondary] == "number" else 1
                rows = [dict(tmpl) for _ in range(3)]
                out.append(Input(f"{t}.{primary}: round({n}) {tag} ({val!r} x 3 rows)", {**base, t: rows}))
                # every other numeric column set to 3: round(x, n) * k and round(x * k, n) only differ when k is not 1
                others = [c for c in cols if c != primary and cols[c] in ("number", "integer")]
                if others:
                    mult = dict(tmpl)
                    for c in others:
                        mult[c] = 3.0 if cols[c] == "number" else 3
                    out.append(Input(f"{t}.{primary}: round({n}) {tag} ({val!r}, other numeric columns 3)",
                                     {**base, t: [dict(mult) for _ in range(3)]}))
    return out


def _fanout_literal_inputs(schema, classes, pools, extra_text, dates, bounds) -> list[Input]:
    """Fan-out inputs (2 or 3 rows per shared join key) carrying a harvested filter literal in a non-key column, in every row
    or in all rows but one."""
    if not classes:
        return []
    key_vals: dict[tuple[str, str], list] = {}
    for g in classes:
        vals = [v for v in pools[schema[g[0][0]][g[0][1]]] if v is not None and v != ""][:2]
        if not vals:
            return []
        for x in g:
            key_vals[x] = vals
    lits: dict[str, list] = {"text": list(extra_text[:4]), "date": [], "integer": [], "number": []}
    if dates:
        lits["date"] = [d for d in dates if d not in _POOLS["date"]][:4]
    for _, v in bounds or []:
        if v == 0:
            continue
        if float(v).is_integer() and _INT64_MIN <= int(v) <= _INT64_MAX and int(v) not in _POOLS["integer"] and int(v) not in lits["integer"] and len(lits["integer"]) < 4:
            lits["integer"].append(int(v))
        if float(v) not in _POOLS["number"] and float(v) not in lits["number"] and len(lits["number"]) < 4:
            lits["number"].append(float(v))

    def base_val(k):
        vals = [v for v in pools[k] if v is not None and v not in ("", 0, 0.0, False)] or [v for v in pools[k] if v is not None]
        return vals[0] if vals else None

    out: list[Input] = []
    for t, cols in schema.items():
        for c, k in cols.items():
            if (t, c) in key_vals or k not in lits:
                continue
            for val in lits[k]:
                for mult in (2, 3):
                    for all_rows in (True, False):
                        tables = {}
                        for ut, ucols in schema.items():
                            rows = []
                            for ri in range(mult if ut == t else 2):
                                row = {}
                                for uc, uk in ucols.items():
                                    if (ut, uc) in key_vals:
                                        row[uc] = key_vals[(ut, uc)][0]
                                    elif ut == t and uc == c and (all_rows or ri < mult - 1):
                                        row[uc] = val
                                    else:
                                        row[uc] = base_val(uk)
                                rows.append(row)
                            tables[ut] = rows
                        mode = "all rows" if all_rows else "all but one row"
                        out.append(Input(f"fan-out with literal {t}.{c} = {val!r} ({mult} rows, {mode})", tables))
    return out


def _agg_threshold_inputs(schema, base, agg_thresholds) -> list[Input]:
    """One input per table and threshold where the aggregate lands on literal-1, literal and literal+1 (every row of the table
    carries the same value, so SUM = value * rows)."""
    out: list[Input] = []
    rounds = getattr(agg_thresholds, "round_aggs", None) or []
    for agg_func, col_name, _, lit in agg_thresholds or []:
        # `round(avg(x), 1) >= 5.0` against `avg(x) >= 5.0` differs only for an average in [4.95, 5.0): add L - 0.4 * unit
        near = [round(lit - 0.4 * 10 ** (-n), n + 3) for oc, n in rounds if col_name is None or col_name in oc]
        for target in (lit - 1, lit, lit + 1, *near):
            for t, cols in schema.items():
                nrows = len(base.get(t) or [])
                if not nrows:
                    continue
                if agg_func == "count":
                    n = int(target)
                    if 0 <= n <= 12:
                        out.append(Input(f"{t}: count = {n} rows (agg boundary)", {**base, t: [dict(base[t][0]) for _ in range(n)]}))
                    continue
                for c, k in cols.items():
                    if k not in ("integer", "number") or (col_name is not None and c.lower() != col_name):
                        continue
                    if agg_func == "sum":
                        val = int(round(target / nrows)) if k == "integer" else float(target / nrows)
                        rows = [{**r, c: val} for r in base[t]]
                        if k == "integer" and nrows > 1 and val * nrows != int(round(target)):
                            rows[-1] = {**rows[-1], c: int(round(target)) - val * (nrows - 1)}
                    else:
                        val = int(round(target)) if k == "integer" else float(target)
                        rows = [{**r, c: val} for r in base[t]]
                    out.append(Input(f"{t}.{c}: {agg_func} target {target!r} (agg boundary)", {**base, t: rows}))
                    # same again with every other column copied from the first row, so a GROUP BY puts all rows in one group
                    # and the aggregate really lands on the target
                    same = [{**base[t][0], c: r[c]} for r in rows]
                    if same != rows:
                        out.append(Input(f"{t}.{c}: {agg_func} target {target!r}, one group (agg boundary)", {**base, t: same}))
    return out


_REGEX_META = re.compile(r"\\[dDwWsSbB]|\\(.)|\[[^\]]*\]|[\^$.*+?(){}|]|[%_]")


def _fragments(lit: str) -> list[str]:
    """Literal pieces of a LIKE pattern or regex (`%g=%` -> `g=`; `[?&]g=([^&]+)` -> `g=`)."""
    pieces = _REGEX_META.sub(lambda m: m.group(1) or "\x00", lit).split("\x00")
    return [p for p in pieces if p]


def regex_example(pattern: str) -> str | None:
    """A short string the regex matches IN FULL (first choice of every branch, minimum repeats, at least one), or None.
    Text that a pattern only recognises when it is whole (or only in part) is what a full-vs-partial match change shows on."""
    try:
        try:
            from re import _parser as sre_parse    # Python 3.11+
        except ImportError:                       # pragma: no cover
            import sre_parse
    except Exception:
        return None
    try:
        tree = sre_parse.parse(pattern)
    except Exception:
        return None
    import string as _s

    def walk(items, depth=0) -> str:
        if depth > 8:
            raise ValueError
        out = []
        for op, av in items:
            name = str(op)
            if name == "LITERAL":
                out.append(chr(av))
            elif name == "NOT_LITERAL":
                out.append("a" if chr(av) != "a" else "b")
            elif name == "ANY":
                out.append("a")
            elif name == "IN":
                out.append(pick_in(av))
            elif name in ("MAX_REPEAT", "MIN_REPEAT", "POSSESSIVE_REPEAT"):
                lo, _hi, sub = av
                out.append(walk(sub, depth + 1) * max(lo, 1))
            elif name == "SUBPATTERN":
                out.append(walk(av[-1], depth + 1))
            elif name == "BRANCH":
                out.append(walk(av[1][0], depth + 1))
            elif name in ("AT", "ASSERT", "ASSERT_NOT", "GROUPREF"):
                continue
            else:
                raise ValueError(name)
        return "".join(out)

    def pick_in(av):
        neg = any(str(op) == "NEGATE" for op, _ in av)
        cands = []
        for op, v in av:
            n = str(op)
            if n == "LITERAL":
                cands.append(chr(v))
            elif n == "RANGE":
                cands.append(chr(v[0] or min(1, v[1])))   # not NUL: text columns cannot hold it everywhere
            elif n == "CATEGORY":
                cands.append({"CATEGORY_DIGIT": "0", "CATEGORY_WORD": "a", "CATEGORY_SPACE": " ",
                              "CATEGORY_NOT_DIGIT": "a", "CATEGORY_NOT_WORD": "-", "CATEGORY_NOT_SPACE": "a"}.get(str(v), "a"))
        if neg:
            for c in "a0Z-_ ":
                if c not in cands:
                    return c
        return cands[0] if cands else "a"

    try:
        ex = walk(list(tree))
    except Exception:
        return None
    try:
        return ex if ex and re.fullmatch(pattern, ex) else None
    except Exception:
        return None


_TRIM_CALL = re.compile(r"\b(?:trim|ltrim|rtrim|btrim)\s*\(", re.I)


def harvest_strings(*sqls: str, dialect: str | None = None, limit: int = 40) -> list[str]:
    """Strings the generator should produce for text columns, built from the string literals in the queries
    (comparison values, LIKE patterns, split/regex/replace arguments): each literal's text alone, inside other
    text, at the end, at the start, with a different prefix (`msg=` for `g=`), and a near-miss with one character
    changed. A rewrite that treats such a string differently only shows on exactly these values."""
    lits: list[str] = []
    exact: list[str] = []
    per_sql: list[list[str]] = []
    for sql in sqls:
        if not sql:
            continue
        try:
            import sqlglot
            from sqlglot import exp
            trees = [sqlglot.parse_one(sql.strip().rstrip(";"), read=dialect)]
            found = [n.this for t in trees for n in t.find_all(exp.Literal, exp.RawString)
                     if isinstance(n, exp.RawString) or n.is_string]
        except Exception:
            found = re.findall(r"'((?:[^']|'')*)'", sql)
        per_sql.append(found)
    if len(per_sql) == 2:
        # A literal that one query has and the other lacks is exactly what the change touched. Queries with many literals
        # (a mapping UDF, a long CASE) overflow `limit`, and a changed literal late in the text was cut: put them first.
        from collections import Counter
        a, b = Counter(per_sql[0]), Counter(per_sql[1])
        changed = {k for k in (a.keys() | b.keys()) if a[k] != b[k]}
        per_sql = [[v for v in per_sql[1] + per_sql[0] if v in changed] + [v for v in per_sql[0] + per_sql[1] if v not in changed]]
    for found in per_sql:
        for lit in found:
            if _DATE_LITERAL.fullmatch(lit) or not lit or len(lit) > 40:
                continue
            frags = _fragments(lit)
            if not re.search(r"[%\[\](){}\\^$*+?|]", lit):
                exact.append(lit)  # whole literal too: `_` and `%` are LIKE wildcards but `'credit_card'` is a plain value
            for frag in ([lit] if frags == [lit] else []) + frags:
                if frag not in lits:
                    lits.append(frag)
    out: list[str] = []

    def add(v):
        if v not in out:
            out.append(v)
    for lit in exact:  # every whole literal first, so the variants below cannot push one past `limit`
        add(lit)
    # two LIKE patterns in one value: which CASE branch wins only shows when a string matches both
    likes = list(dict.fromkeys(f for found in per_sql for lit in found if "%" in lit and len(lit) <= 40 for f in _fragments(lit) if f))[:4]
    for i, a in enumerate(likes):
        for b in likes[i + 1:]:
            add(a + " " + b)
    # a delimiter twice in one value: split_part and a regex over the same text differ only there
    if any(re.search(r"split|regexp|instr|strpos|position", q, re.I) for q in sqls if q):
        for d in list(dict.fromkeys(lit for lit in exact if len(lit) <= 2 and not any(ch.isalnum() or ch.isspace() for ch in lit)))[:3]:
            add("a" + d + "b" + d + "c")
            add("a" + d + d + "b")
    # a regex literal: a string it matches in full, and the same inside other text (a change between whole-text and
    # part-of-text matching, such as DuckDB 2.0's `~`, only shows on these)
    for found in per_sql:
        for lit in found:
            if lit and len(lit) <= 120 and re.search(r"[\[\](){}\\^$*+?|]", lit):
                ex = regex_example(lit)
                if ex:
                    add(ex)
                    add("x" + ex + "x")
    # one query trims and the other does not: they differ only on the literal with spaces around it
    trims = [len(_TRIM_CALL.findall(q)) for q in sqls if q]
    if len(trims) == 2 and trims[0] != trims[1]:
        for lit in exact:
            add(" " + lit)
            add(lit + " ")
    for lit in lits:
        add(lit)
        add("x" + lit)
        add(lit + "x")
        add("m" + lit)  # `msg=` for `g=`: ends with the literal but does not start a new token
        add("a=1&" + lit + "v&b=2")
        add("?" + lit + "v")
        add("x" + lit + "x")
        add(lit.upper() if lit.upper() != lit else lit.lower())
        if len(lit) > 1:
            add(lit[:-1])
            add(lit[1:])
            add(lit[:-1] + ("z" if lit[-1] != "z" else "y"))
    return out[:limit]


def _resolve_column(col, scope, low: dict[str, str], schema, depth: int = 0):
    """(table, column) in the schema that a Column reads, looking through subqueries and CTEs that pass it
    along as a plain column (`select o.id from raw_orders o` read as `x.id` outside). None when it is computed."""
    from sqlglot import exp
    if depth > 8 or not col.table:
        return None
    src = scope.sources.get(col.table)
    if src is None:
        src = next((v for k, v in scope.sources.items() if k.lower() == col.table.lower()), None)
    if isinstance(src, exp.Table):
        t = low.get(src.name.lower())
        c = next((c for c in schema.get(t, {}) if c.lower() == col.name.lower()), None) if t else None
        return (t, c) if t and c else None
    if src is None or not hasattr(src, "expression"):
        return None
    inner = src.expression
    if not isinstance(inner, exp.Select):
        return None
    for proj in inner.expressions:
        name = proj.alias_or_name
        if name.lower() != col.name.lower():
            continue
        target = proj.this if isinstance(proj, exp.Alias) else proj
        if isinstance(target, exp.Column):
            if target.table:
                return _resolve_column(target, src, low, schema, depth + 1)
            only = [s2 for s2 in src.sources.values() if isinstance(s2, exp.Table)]
            if len(src.sources) == 1 and len(only) == 1:
                t = low.get(only[0].name.lower())
                c = next((c for c in schema.get(t, {}) if c.lower() == target.name.lower()), None) if t else None
                return (t, c) if t and c else None
        return None
    return None


def _param_subquery_column(node):
    """The Column inside `(SELECT MIN(fw_query_params.p) FROM fw_query_params)`, else None."""
    from sqlglot import exp
    if isinstance(node, exp.Paren):
        node = node.this
    if not isinstance(node, exp.Subquery) or not isinstance(node.this, exp.Select):
        return None
    sel = node.this
    if len(sel.expressions) != 1 or not isinstance(sel.expressions[0], exp.Min):
        return None
    col = sel.expressions[0].this
    if isinstance(col, exp.Column) and col.table.lower() == "fw_query_params":
        return col
    return None


def _sole_owner(col, scope, low, schema):
    """(table, column) for an unqualified Column when exactly one table of the scope has that column; else None."""
    from sqlglot import exp
    hits = []
    for src in scope.sources.values():
        if isinstance(src, exp.Table):
            t = low.get(src.name.lower())
            c = next((c for c in schema.get(t, {}) if c.lower() == col.name.lower()), None) if t else None
            if t and c:
                hits.append((t, c))
    return hits[0] if len(hits) == 1 else None


def _equated_base_columns(tree, low, schema):
    """Pairs `a.x = b.y` where both sides trace back to columns of two different schema tables."""
    from sqlglot import exp
    from sqlglot.optimizer.scope import traverse_scope
    out = []
    try:
        scopes = traverse_scope(tree)
    except Exception:
        scopes = []
    for scope in scopes:
        for eq in scope.find_all(exp.EQ):
            l, r = eq.this, eq.expression
            # `col = @param`: the parameter is a generated value, so the column gets matching values (else the filter is never true)
            for side, other in ((l, r), (r, l)):
                pcol = _param_subquery_column(side)
                if pcol is not None and isinstance(other, exp.Column):
                    a = _resolve_column(other, scope, low, schema) if other.table else _sole_owner(other, scope, low, schema)
                    t = low.get(pcol.table.lower())
                    c = next((c for c in schema.get(t, {}) if c.lower() == pcol.name.lower()), None) if t else None
                    if a and t and c:
                        out.append((a[0], a[1], t, c))
            if not (isinstance(l, exp.Column) and isinstance(r, exp.Column) and l.table and r.table):
                continue
            a, b = _resolve_column(l, scope, low, schema), _resolve_column(r, scope, low, schema)
            if a and b and a[0] != b[0]:
                out.append((a[0], a[1], b[0], b[1]))
    return out


def join_key_classes(schema: dict[str, dict[str, str]], *sqls: str, dialect: str | None = None) -> list[list[tuple[str, str]]]:
    """Groups of (table, column) that look like one join key: same column name and kind in two or more
    tables, plus pairs equated in a query (`a.x = b.y` across two tables)."""
    parent: dict[tuple[str, str], tuple[str, str]] = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        parent[find(a)] = find(b)

    by_name: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for t, cols in schema.items():
        for c, k in cols.items():
            by_name.setdefault((c.lower(), k), []).append((t, c))
    for members in by_name.values():
        if len(members) > 1:
            for m in members[1:]:
                union(members[0], m)
    try:
        import sqlglot
        from sqlglot import exp
        for sql in sqls:
            if not sql:
                continue
            try:
                tree = sqlglot.parse_one(sql.strip().rstrip(";"), read=dialect)
            except Exception:
                continue
            low = {t.lower(): t for t in schema}
            for tl, cl, tr, cr in _equated_base_columns(tree, low, schema):
                if schema[tl][cl] == schema[tr][cr]:
                    union((tl, cl), (tr, cr))
    except ImportError:
        pass
    groups: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for x in list(parent):
        groups.setdefault(find(x), []).append(x)
    return [sorted(g) for g in groups.values() if len({t for t, _ in g}) > 1]


def _multiplicity_inputs(schema, classes, rnd, pools) -> list[Input]:
    """Inputs where tables share join keys, with one or several rows per key on each side. Random small
    pools rarely line the keys up, so a join that multiplies rows (fan-out) or a DISTINCT that hides
    it never shows. Non-key columns are non-NULL and non-zero, either varying or all equal (a tie)."""
    key_vals = {}
    for g in classes:
        vals = [v for v in pools[schema[g[0][0]][g[0][1]]] if v is not None and v != ""][:2]
        for x in g:
            key_vals[x] = vals

    def value_pool(k):
        return [v for v in pools[k] if v is not None and v not in ("", 0, 0.0, False)] or [v for v in pools[k] if v is not None]

    tie = {(t, c): rnd.choice(value_pool(k)) for t, cols in schema.items() for c, k in cols.items()}

    def build(label, per_key, ties, nkeys):
        tables = {}
        for t, cols in schema.items():
            rows = []
            for ki in range(nkeys):
                for _ in range(per_key.get(t, 2)):
                    row = {}
                    for c, k in cols.items():
                        if (t, c) in key_vals:
                            vs = key_vals[(t, c)]
                            row[c] = vs[min(ki, len(vs) - 1)]
                        else:
                            row[c] = tie[(t, c)] if ties else rnd.choice(value_pool(k))
                    rows.append(row)
            tables[t] = rows
        return Input(label, tables)

    names = list(schema)
    out = [build("join keys shared, 2 rows per key in every table (fan-out)", {}, False, 1),
           build("join keys shared, 2 keys x 2 rows, values vary", {}, False, 2),
           build("join keys shared, 2 keys x 2 rows, equal values (tie)", {}, True, 2),
           build("join keys shared, 2 keys x 1 row", {t: 1 for t in names}, False, 2),
           build("join keys shared, 2 keys x 1 row, equal values (tie)", {t: 1 for t in names}, True, 2)]
    for t in names[:4]:  # one table has many rows per key, the others one
        out.append(build(f"join keys shared, {t} has 3 rows per key, others 1", {u: (3 if u == t else 1) for u in names}, False, 2))
    return out


def _keyed_inputs(schema, classes, constraints, seed: int, literals: list[str] | None = None,
                  sql: str = "", limit: int = 40) -> list[Input]:
    """Inputs for declared single-column keys: parent rows with distinct keys, children that point at one or more of
    them, and every other column equal across rows. The fan-out inputs above repeat a key, so they are illegal here,
    and repairing them renumbers one parent without its children: two orders of one customer that both have items
    (COUNT against COUNT DISTINCT) then never happen. On top: one column NULL in the middle row (IGNORE NULLS), and a
    literal of the queries in the first row only (a filter moved past a window function)."""
    unique = {(t, u[0]) for t, i in constraints.items() for u in i.get("unique", []) if len(u) == 1 and u[0] in schema.get(t, {})}
    if not unique:
        return []
    groups = [[x for x in g if x[0] in schema] for g in classes]
    keyed = [g for g in groups if any(x in unique for x in g)]
    class_of = {x: n for n, g in enumerate(keyed) for x in g}
    every = frozenset(range(len(keyed)))
    modes = [frozenset(), every] + [frozenset([n]) for n in range(len(keyed))]

    def build(turn: int, one_parent: frozenset) -> dict:
        base = _typical(schema, random.Random(seed + turn))
        # turn 0: rows that a `> 0`, a flag or an `end >= start` filter keeps
        plain = {"integer": 2, "number": 2.5, "boolean": True, "date": "2024-03-31",
                 "timestamp": "2024-03-31 12:00:00"} if turn == 0 else {}
        tables = {}
        for t, cols in schema.items():
            rows = []
            for i in range(3):
                row = {}
                for c, k in cols.items():
                    values = [v for v in _POOLS.get(k, []) if v not in (None, "", 0, False)]
                    if (t, c) in unique and len(values) > 2:
                        row[c] = sorted(values)[i % len(values)]   # ascending, so the middle row is between the others
                    elif (t, c) in class_of and len(values) > 1:
                        row[c] = values[0 if class_of[(t, c)] in one_parent else i % 2]
                    else:
                        row[c] = plain.get(k, base[t][0][c])
                rows.append(row)
            tables[t] = rows
        return tables

    one = build(0, every)
    named = {w.lower() for w in re.findall(r"\w+", sql)}
    free = [(t, c, k) for t, cols in schema.items() for c, k in cols.items()
            if (t, c) not in unique and (t, c) not in class_of and c.lower() in named]
    nulls = [{**one, t: [one[t][0], {**one[t][1], c: None}, one[t][2]]} for t, c, _ in free]
    planted = [{**one, t: [{**one[t][0], c: v}] + one[t][1:]} for v in (literals or [])[:6] for t, c, k in free if k == "text"]
    made: list[dict] = [build(0, mode) for mode in dict.fromkeys(modes)]
    made += [x for pair in itertools.zip_longest(planted, nulls) for x in pair if x is not None]
    made += [build(turn, mode) for turn in (1, 2) for mode in dict.fromkeys(modes)]
    return [Input(f"declared keys kept distinct, shared children ({n + 1})", tables) for n, tables in enumerate(made[:limit])]


def _aligned_inputs(schema, sqls: tuple[str, str] | None, limit: int = 200) -> list[Input]:
    """Three rows per table that agree with each other: ids line up across tables (or all point at one parent), text
    columns hold the value the queries compare them with, and exactly one thing differs: a row missing from one table
    (inner against left join), one NULL in a group (a dropped CASE), a tie followed by a lower value (rank against
    dense_rank), a date or time exactly N after the others for a number N in the queries (<= against <)."""
    if not sqls:
        return []
    text = " ".join(q or "" for q in sqls)
    named = {w.lower() for w in re.findall(r"\w+", text)}
    compared: dict[str, list[str]] = {}   # the texts each column is compared with
    wanted: dict[str, str] = {}           # the one to fill it with: kept by `=` or `IN`, not thrown out by `<>`
    pattern = r"(\w+)\)*\s*(\bin\s*\(|=|<>|!=|\bis\s+(?:not\s+)?distinct\s+from)\s*('[^']*'(?:\s*,\s*'[^']*')*)"
    for col, op, literals in re.findall(pattern, text, re.I):
        for v in re.findall(r"'([^']*)'", literals):
            if not v:
                continue
            if v not in compared.setdefault(col.lower(), []):
                compared[col.lower()].append(v)
            if op == "=" or op.lower().startswith("in"):
                wanted.setdefault(col.lower(), v)
    numbers = [int(n) for n in dict.fromkeys(re.findall(r"(?<![\w.'-])\d{1,4}(?![\w.'])", text)) if int(n) > 1][:6]
    plain = {"integer": 2, "number": 2.5, "boolean": True, "date": "2024-03-01", "timestamp": "2024-03-01 08:00:00",
             "text": "a"}
    lower = {"integer": 1, "number": 1.5, "boolean": False, "date": "2024-02-01", "timestamp": "2024-02-01 08:00:00",
             "text": "b"}

    def own_key(t: str, c: str) -> bool:
        stem = c.lower()[:-3]
        return c.lower() == "id" or (c.lower().endswith("_id") and stem in t.lower())

    def build(shared: bool) -> dict:
        tables = {}
        for t, cols in schema.items():
            rows = []
            for i in range(3):
                row = {}
                for c, k in cols.items():
                    if c.lower() == "id" or c.lower().endswith("_id"):
                        n = i + 1 if own_key(t, c) or not shared else 1
                        row[c] = n if k in ("integer", "number") else str(n)
                    elif k == "text" and c.lower() in wanted:
                        row[c] = wanted[c.lower()]
                    else:
                        row[c] = plain.get(k)
                rows.append(row)
            tables[t] = rows
        return tables

    def changed(tables, t, i, c, v) -> dict:
        rows = [dict(r) for r in tables[t]]
        rows[i][c] = v
        return {**tables, t: rows}

    aligned, one = build(False), build(True)
    start = datetime.datetime(2024, 3, 1, 8)

    def key(t: str, c: str, n: int):
        return n if schema[t][c] in ("integer", "number") else str(n)

    # a table of events (a text column the queries compare with several values): one row per parent per value
    full, events = dict(aligned), []
    for t, cols in schema.items():
        several = [c for c, k in cols.items() if k == "text" and len(compared.get(c.lower(), [])) > 1
                   and any(x.lower().endswith("_id") and not own_key(t, x) for x in cols)]
        # a table others point at (shipments, by its shipment_id) is the parent, not a list of its events
        parent = any(own_key(t, x) and x in others for x in cols for u, others in schema.items() if u != t)
        if not several or parent:
            continue
        c = several[0]
        rows = []
        for i in range(3):
            for j, v in enumerate(compared[c.lower()][:6]):
                row = dict(aligned[t][i], **{c: v})
                for name, kind in cols.items():
                    if own_key(t, name):
                        row[name] = key(t, name, i * 10 + j + 1)
                    elif kind == "timestamp":
                        row[name] = str(start + datetime.timedelta(minutes=j))
                    elif kind == "date":
                        row[name] = str(start.date() + datetime.timedelta(days=j))
                rows.append(row)
        full[t] = rows
        events.append((t, c, len(rows) // 3))
    free = [(t, c, k) for t, cols in schema.items() for c, k in cols.items()
            if c.lower() in named and not (c.lower() == "id" or c.lower().endswith("_id")) and k in plain]
    made = [("aligned rows", aligned), ("one parent", one)]
    made += [(f"{t}: two rows missing", {**aligned, t: aligned[t][:1]}) for t in schema]
    # the third row takes each other value the queries compare a column with (one cancelled among delivered)
    for t, cols in schema.items():
        for c, k in cols.items():
            if k == "text":
                made += [(f"{t}.{c} = {v!r} in one row", changed(aligned, t, 2, c, v))
                         for v in [x for x in compared.get(c.lower(), []) if x != wanted.get(c.lower())][:4]]
                # and with nothing pointing at it: a cancelled order with no invoice
                made += [(f"{t}.{c} = {v!r} in one row with nothing attached",
                          {**{u: rows[:2] for u, rows in aligned.items()}, t: changed(aligned, t, 2, c, v)[t]})
                         for v in [x for x in compared.get(c.lower(), []) if x != wanted.get(c.lower())][:4]]
    if events:
        made.append(("every compared value for every parent", full))
    for t, c, per in events:
        cols = schema[t]
        stamps = [name for name, kind in cols.items() if kind == "timestamp"]
        if not stamps:
            continue
        for which, moved in (("again later", stamps), ("re-sent", stamps[1:])):
            extra = []
            for r, row in enumerate(full[t]):
                again = dict(row, **{name: str(start + datetime.timedelta(hours=3)) for name in moved})
                for name in cols:
                    if own_key(t, name):
                        again[name] = key(t, name, 100 + r)
                extra.append(again)
            made.append((f"{t}: every event {which}", {**full, t: full[t] + extra}))
    for t, c, per in events:   # one parent's event comes late, or exactly N minutes or days after the others
        for j in range(per):
            for name, kind in schema[t].items():
                if kind not in ("timestamp", "date"):
                    continue
                for delta in [datetime.timedelta(days=2)] + [datetime.timedelta(minutes=n) for n in numbers[:3]]:
                    moved = start + delta
                    made.append((f"{t}.{c} row {j + 1}: {delta} later for one parent",
                                 changed(full, t, 2 * per + j, name,
                                         str(moved if kind == "timestamp" else moved.date()))))
                break
    nulls = [(f"{t}.{c} NULL in one row", changed(aligned, t, 1, c, None)) for t, c, _ in free]
    ties = [(f"{t}.{c}: a tie, then a lower value", changed(aligned, t, 2, c, lower[k])) for t, c, k in free]
    for pair in zip(nulls, ties):
        made += pair
    for n in numbers:
        for t, c, k in free:
            if k == "timestamp":
                for delta in (datetime.timedelta(minutes=n), datetime.timedelta(days=n)):
                    made.append((f"{t}.{c}: {delta} later", changed(aligned, t, 0, c, str(start + delta))))
            elif k == "date":
                for days in (n, n + plain["integer"]):   # the second: after adding a term column to a date
                    made.append((f"{t}.{c}: {days} days later",
                                 changed(aligned, t, 0, c, str(start.date() + datetime.timedelta(days=days)))))
    return [Input(f"aligned rows ({why})", tables) for why, tables in made[:limit]]


def load_sample_rows(path: str, schema: dict[str, dict[str, str]]) -> dict[str, list[dict]]:
    """User sample rows: a JSON file {table: [{column: value}]} or a directory of <table>.csv files.
    Values are checked against the schema (unknown tables/columns are an error); CSV empty fields are NULL."""
    p = Path(path)
    raw: dict[str, list[dict]] = {}
    if p.is_dir():
        for f in sorted(p.glob("*.csv")):
            with f.open(newline="", encoding="utf-8") as fh:
                raw[f.stem] = [{k: (v if v != "" else None) for k, v in row.items()} for row in csv.DictReader(fh)]
    else:
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise EquivError(f"could not read sample rows from {path}: {exc}") from exc
    return coerce_sample_rows(raw, schema)


def coerce_sample_rows(raw: dict, schema: dict[str, dict[str, str]]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for t, rows in raw.items():
        if t not in schema:
            raise EquivError(f"sample rows name table {t!r}, which is not in the schema")
        out[t] = []
        for r in rows:
            extra = set(r) - set(schema[t])
            if extra:
                raise EquivError(f"sample rows for {t} have columns not in the schema: {sorted(extra)}")
            row = {}
            for c, k in schema[t].items():
                v = r.get(c)
                try:
                    if v is not None:
                        v = {"integer": int, "number": float}.get(k, lambda x: x)(v)
                        if k == "boolean" and isinstance(v, str):
                            v = v.strip().lower() in ("true", "1", "t")
                        elif k in ("text", "date", "timestamp"):
                            v = str(v)
                except (TypeError, ValueError) as exc:
                    raise EquivError(f"sample value {v!r} in {t}.{c} is not a valid {k}") from exc
                row[c] = v
            out[t].append(row)
    return out


_NOW_INPUT_CAP = 240   # late inputs for "relative to now" filters; each is one run of both queries


def _months_back(d, months: int):
    from datetime import date
    y, m = divmod(d.year * 12 + d.month - 1 - months, 12)
    for day in (d.day, 30, 29, 28):
        try:
            return date(y, m + 1, day)
        except ValueError:
            continue
    return d


def _now_boundary_inputs(schema, bases, dates, sqls) -> list[Input]:
    """One row dated on and beside each edge of a window relative to today (`>= now() - interval '30 days'`).

    The targeted inputs for these dates come late in a wide schema and were cut by the input limit, so two versions
    of such a filter never met a row on the edge (dbt_google_ads 08a5f5d: a cast to DATE adds the whole 30th day back,
    and the check said SAME). `bases` are starting rows, the ones whose join keys match first: the edge row only shows
    if it reaches the output. Appended after every other input, so nothing is traded away."""
    from datetime import date, timedelta
    if not getattr(dates, "now_dates", None):
        return []
    text = " ".join(q or "" for q in sqls).lower()
    nums = {0, 1, 7, 30} | {int(x) for x in re.findall(r"(?<![\w.])(\d{1,3})(?![\w.])", text)}
    today = date.today()
    days: list = []
    for n in sorted(nums, key=lambda v: (v not in (0, 1, 7, 30), v)):
        found = [today - timedelta(days=n), today - timedelta(days=n + 1), today - timedelta(days=max(n - 1, 0))]
        if "month" in text and n:
            back = _months_back(today, n)
            found += [back, back - timedelta(days=1), back + timedelta(days=1)]
        if "week" in text and n:
            found += [today - timedelta(weeks=n), today - timedelta(weeks=n, days=1)]
        if "year" in text and 0 < n <= 10:
            back = _months_back(today, 12 * n)
            found += [back, back - timedelta(days=1), back + timedelta(days=1)]
        days += [d for d in found if d not in days]
    cols = [(t, c, k) for t, cs in schema.items() for c, k in cs.items()
            if k in ("date", "timestamp") and re.search(rf"\b{re.escape(c.lower())}\b", text)]
    out: list[Input] = []
    for d in days:
        for base in bases:
            for t, c, k in cols:
                if not base.get(t):
                    continue
                v = d.isoformat() if k == "date" else f"{d.isoformat()} 00:00:00"
                rows = [{**base[t][0], c: v}] + base[t][1:]
                out.append(Input(f"{t}.{c} = {v!r} in one row (window edge)", {**base, t: rows}))
                if len(out) >= _NOW_INPUT_CAP:
                    return out
    return out


def _partition_sets(sql: str, dialect: str | None) -> set[frozenset[str]]:
    """The column sets of every PARTITION BY in a query, table qualifiers dropped."""
    import sqlglot
    from sqlglot import exp
    try:
        tree = sqlglot.parse_one(sql.strip().rstrip(";"), read=dialect)
    except Exception:
        return set()
    out: set[frozenset[str]] = set()
    for win in tree.find_all(exp.Window):
        parts = []
        for e in win.args.get("partition_by") or []:
            e = e.copy()
            for col in ([e] if isinstance(e, exp.Column) else list(e.find_all(exp.Column))):
                col.set("table", None)
                col.set("db", None)
                col.set("catalog", None)
            parts.append(e.sql().lower().replace('"', "").replace("`", ""))
        out.add(frozenset(parts))
    return out


def _partition_inputs(schema, base, pools, sqls, dialect) -> list[Input]:
    """Rows that share the partition columns both queries use and differ in the ones only one of them uses
    (dbt-data-reliability c11e511: `dimension` added to PARTITION BY, and no input had two rows of one metric with two
    dimensions, so the check said SAME)."""
    old, new = _partition_sets(sqls[0], dialect), _partition_sets(sqls[1], dialect)
    changed = old ^ new
    if not changed:
        return []
    every = old | new
    union = set().union(*changed)
    common = set.intersection(*[set(x) for x in every]) if every else set()
    differing = union - common
    now_dates = None
    out: list[Input] = []
    for t, cols in schema.items():
        if not base.get(t):
            continue
        by_low = {c.lower(): c for c in cols}
        here = [by_low[c] for c in sorted(differing) if c in by_low]
        if not here:
            continue
        shared = {by_low[c] for c in common if c in by_low}
        groups = [[c] for c in here] + ([here] if len(here) > 1 else [])
        for vary in groups:
            for distinct_time in (True, False):
                rows = []
                for i in range(4):
                    row = dict(base[t][0])
                    for c, k in cols.items():
                        if c in shared:
                            continue
                        pool = [v for v in pools[k] if v is not None]
                        if c in vary:
                            row[c] = pool[(i % 2) % len(pool)]
                        elif c not in here and k in ("number", "integer"):
                            row[c] = (1, 2, 5, 11)[i]
                        elif distinct_time and k in ("date", "timestamp"):
                            row[c] = pool[i % len(pool)]
                    rows.append(row)
                how = "other dates" if distinct_time else "same dates"
                out.append(Input(f"{t}: rows of one partition that differ in {', '.join(vary)} ({how})", {**base, t: rows}))
    return out[:40]


_CAST_KINDS = {"date": "date", "timestamp": "timestamp", "timestamptz": "timestamp", "timestampntz": "timestamp",
               "timestampltz": "timestamp", "datetime": "timestamp", "int": "integer", "bigint": "integer",
               "smallint": "integer", "tinyint": "integer", "decimal": "number", "float": "number", "double": "number"}


def _strict_casts(sql: str, dialect: str | None) -> dict[str, str]:
    """Columns a query puts through a CAST that raises on a bad value (not TRY_CAST), with the kind cast to."""
    import sqlglot
    from sqlglot import exp
    try:
        tree = sqlglot.parse_one(sql.strip().rstrip(";"), read=dialect)
    except Exception:
        return {}
    out: dict[str, str] = {}
    for cast in tree.find_all(exp.Cast):
        kind = _CAST_KINDS.get(cast.to.this.value.lower())
        if kind and not isinstance(cast, exp.TryCast) and isinstance(cast.this, exp.Column):
            out[cast.this.name.lower()] = kind
    return out


def _castable_schema(schema, old_sql, new_sql, old_dialect, new_dialect) -> dict[str, dict[str, str]]:
    """The schema with every text column that both queries strictly cast (a source loaded as text) given the cast's
    kind, to generate extra inputs from. From the text pool nearly every filled row raises in both, so only empty tables
    compare (dbt_hubspot stg_hubspot__owner: three timestamp casts, and dropping trim() was never run on a row). The
    tables are still created with the declared types."""
    old, new = _strict_casts(old_sql, old_dialect), _strict_casts(new_sql, new_dialect)
    both = {c: k for c, k in old.items() if new.get(c) == k}
    return {t: {c: both.get(c.lower(), k) if k == "text" else k for c, k in cols.items()} for t, cols in schema.items()}


def _fallback_inputs(schema, base, pools, sqls, dialect) -> list[Input]:
    """For a COALESCE that only one query has: its earlier columns NULL in every row while a later column takes every
    value of its pool. Otherwise the fallback is reached only by chance (dbt_klaviyo stg_klaviyo__campaign:
    `coalesce(status, lower(status_label))` without the lower() never met a NULL status beside a capital, and said SAME)."""
    import sqlglot
    from sqlglot import exp
    found: list[dict[str, list[str]]] = []
    for sql in sqls:
        try:
            tree = sqlglot.parse_one(sql.strip().rstrip(";"), read=dialect)
        except Exception:
            return []
        here = {}
        for node in tree.find_all(exp.Coalesce):
            here[node.sql()] = [[c.name.lower() for c in a.find_all(exp.Column)] for a in [node.this, *node.expressions]]
        found.append(here)
    out: list[Input] = []
    for key in sorted(set(found[0]) ^ set(found[1])):
        args = found[0].get(key) or found[1][key]
        for i in range(1, len(args)):
            for t, cols in schema.items():
                by_low = {c.lower(): c for c in cols}
                earlier = [by_low[c] for a in args[:i] for c in a if c in by_low]
                later = [by_low[c] for c in args[i] if c in by_low and by_low[c] not in earlier]
                if not (earlier and later and base.get(t)):
                    continue
                for c in later:
                    values = [v for v in pools[cols[c]] if v is not None]
                    rows = [{**base[t][j % len(base[t])], **{e: None for e in earlier}, c: v} for j, v in enumerate(values)]
                    out.append(Input(f"{t}.{c} takes every value while {', '.join(earlier)} is NULL", {**base, t: rows}))
                    # a soft-delete filter (`where not coalesce(deleted, false)`) must not remove the rows that matter
                    off = [{**r, **{b: False for b, k in cols.items() if k == "boolean" and b not in (c, *earlier)}} for r in rows]
                    out.append(Input(f"{t}.{c} takes every value while {', '.join(earlier)} is NULL (flags off)",
                                     {**base, t: off}))
    return out[:40]


def _grouped_inputs(schema, sqls, dialect) -> list[Input]:
    """When the aggregates, ranking windows or join kinds of the two queries differ: rows that fall in one group. Random rows rarely
    do, so these never met: a tie followed by a lower value (rank against dense_rank), or one row of a group missing a
    value the others have (a CASE dropped from the numerator of a ratio).

    Every table gets the same filled row (matching joins, a text column equal to a string the queries compare it with),
    two or three times. Columns named like keys count 1, 2, 3 across all tables together."""
    import sqlglot
    from sqlglot import exp
    trees = []
    for sql in sqls:
        try:
            trees.append(sqlglot.parse_one(sql.strip().rstrip(";"), read=dialect))
        except Exception:
            return []
    shapes = [sorted([n.sql() for n in t.find_all(exp.AggFunc, exp.Window)]
                     + [f"{j.side} {j.kind} JOIN {j.this.sql()}" for j in t.find_all(exp.Join)]) for t in trees]
    if shapes[0] == shapes[1]:
        return []
    literal: dict[str, str] = {}          # the string a column must equal to pass a filter
    others: dict[str, list[str]] = {}     # every string it is compared with, `<> 'cancelled'` included
    for tree in trees:
        for node in tree.find_all(exp.EQ, exp.NEQ, exp.In, exp.NullSafeEQ, exp.NullSafeNEQ):
            values = node.expressions if isinstance(node, exp.In) else [node.expression]
            if not isinstance(node.this, exp.Column):
                continue
            name = node.this.name.lower()
            strings = [v.this for v in values if isinstance(v, exp.Literal) and v.is_string]
            if strings and not isinstance(node, (exp.NEQ, exp.NullSafeNEQ)) and not isinstance(node.parent, exp.Not):
                literal.setdefault(name, strings[0])
            others[name] = others.get(name, []) + [v for v in strings if v not in others.get(name, [])]
    fill = {"integer": (1, 2), "number": (100.0, 1.0), "text": ("a", "b"), "date": ("2024-03-01", "2024-02-01"),
            "timestamp": ("2024-03-01 00:00:00", "2024-02-01 00:00:00"), "boolean": (True, False)}
    if any(k not in fill for cols in schema.values() for k in cols.values()):
        return []
    key = re.compile(r"(^|_)(id|key)$")
    out: list[Input] = []
    ties: list[Input] = []
    for flag in (True, False):
        good = {t: {c: (literal.get(c.lower(), fill[k][0]) if k == "text" else flag if k == "boolean" else fill[k][0])
                    for c, k in cols.items()} for t, cols in schema.items()}

        def rows(n):
            return {t: [{c: (i + 1 if k == "integer" and key.search(c.lower()) else good[t][c]) for c, k in cols.items()}
                        for i in range(n)] for t, cols in schema.items()}

        for t, cols in schema.items():
            own = next((c for c, k in cols.items() if k == "integer" and key.search(c.lower())), None)
            for c, k in cols.items():
                if k == "integer" and key.search(c.lower()):
                    continue
                pair = {u: [dict(good[u]), dict(good[u])] if u == t else [dict(good[u])] for u in schema}
                pair[t][1][c] = None
                if own:
                    pair[t][1][own] = 2   # two rows, not one row twice: a unique key stays unique
                out.append(Input(f"{t}: two rows of one group, {c} NULL in the second", pair))
                for other in [fill[k][1], None] + (others.get(c.lower(), [])[:3] if k == "text" else []):
                    three = rows(3)
                    three[t][2][c] = other
                    ties.append(Input(f"{t}: two tied rows and a third with {c} = {other!r}", three))
        # a row with no partner: one table empty, alone or while a column holds a string the queries single out
        # (`where status <> 'cancelled' or revenue > 0` keeps a row out of a joined model only with no revenue)
        for u in schema:
            lone = {v: [dict(good[v])] if v != u else [] for v in schema}
            for t, cols in schema.items():
                for c, k in cols.items():
                    if t == u or k != "text":
                        continue
                    for value in others.get(c.lower(), [])[:4]:
                        out.append(Input(f"{u} empty while {t}.{c} = {value!r}", {**lone, t: [{**good[t], c: value}]}))
    return out[:260] + ties[:200]


def generate_inputs(schema: dict[str, dict[str, str]], seed: int = 1337, max_inputs: int = 200,
                    dates: list[str] | None = None, strings: list[str] | None = None, join_keys: list[list[tuple[str, str]]] | None = None,
                    sample: dict[str, list[dict]] | None = None,
                    bounds: list[tuple[str | None, float | int]] | None = None,
                    agg_thresholds: list[tuple[str, str | None, str, float | int]] | None = None,
                    witness_sqls: tuple[str, str] | None = None, witness_dialect: str | None = None,
                    specs: dict | None = None, planner: bool = False,
                    plant_report: dict | None = None, pdiff_report: dict | None = None) -> list[Input]:
    """Targeted inputs first (each kind of edge in each column), then seeded random ones.
    `dates`: extra date values (see harvest_dates), tried in every date column after the built-in pool.
    `specs` (input planner only, see fixwitness.planner.specs_from): legal-by-construction first rows, and the
    one-value-per-column and random inputs draw only values each column may hold. None changes nothing."""
    rnd = random.Random(seed)
    pools = dict(_POOLS)
    for cols in schema.values():
        for k in cols.values():
            if k.startswith(NESTED):
                pools[k] = list(nested_pool(k))
    if dates:
        pools["date"] = _POOLS["date"] + [d for d in dates if d not in _POOLS["date"]]
        pools["timestamp"] = _POOLS["timestamp"] + [f"{d} 00:00:00" for d in dates]
        now_dates = getattr(dates, "now_dates", None)
        if now_dates:   # the query filters relative to now: typical rows must be recent or every row is dropped
            pools["date"] = now_dates + [d for d in pools["date"] if d not in now_dates]
            pools["timestamp"] = [f"{d} 12:00:00" for d in now_dates] + pools["timestamp"]
    extra_text = [v for v in (strings or []) if v not in _POOLS["text"]]
    if extra_text:  # random inputs draw from these too; the one-row targeted inputs for them come last (see below)
        pools["text"] = _POOLS["text"] + extra_text
    if specs:
        from fixwitness import planner as _planner
        base = _planner.legal_base(specs, rnd)
    else:
        base = _typical(schema, rnd)
    inputs = []
    if sample:
        # the user's own rows first, exactly as given, then with every row doubled, then each table alone
        # (tables missing from the sample are filled from the generated base), and their values join the pools
        full = {t: [dict(r) for r in sample.get(t, base[t])] for t in schema}
        inputs += [Input("your sample rows", full),
                   Input("your sample rows, every row duplicated", {t: r + [dict(x) for x in r] for t, r in full.items()})]
        for t in sample:
            inputs.append(Input(f"your sample rows, {t} empty", {**full, t: []}))
        for t, rows in sample.items():
            for c, k in schema[t].items():
                seen_vals = [r[c] for r in rows if r.get(c) is not None]
                for v in seen_vals:
                    if v not in pools[k]:
                        pools[k] = pools[k] + [v]
        base = full
    inputs += [Input("typical rows", base), Input("every table empty", {t: [] for t in schema})]
    classes = join_keys if join_keys is not None else join_key_classes(schema)
    if classes:
        mult = _multiplicity_inputs(schema, classes, rnd, pools)
        inputs += mult
        # rows that DO join, with one column NULL in every row of its table: a rewrite of `a || b` into concat(a, b), of a
        # join into a lookup, of a filter into a join condition only differs when matched rows carry a NULL
        for m in mult[:2]:
            for t, cols in schema.items():
                for c in cols:
                    inputs.append(Input(f"{m.label}; {t}.{c} NULL in every row",
                                        {**m.tables, t: [{**r, c: None} for r in m.tables[t]]}))
    for t, cols in schema.items():
        inputs.append(Input(f"{t} empty", {**base, t: []}))
        inputs.append(Input(f"{t}: every row duplicated", {**base, t: base[t] + [dict(r) for r in base[t]]}))
        inputs.append(Input(f"{t}: one row", {**base, t: base[t][:1]}))
        for c, k in cols.items():
            inputs.append(Input(f"{t}.{c} all NULL", {**base, t: [{**r, c: None} for r in base[t]]}))
            inputs.append(Input(f"{t}.{c} all equal (a tie)", {**base, t: [{**r, c: base[t][0][c]} for r in base[t]]}))
            one_pool = _POOLS["text"] if k == "text" else pools[k]
            if specs:
                one_pool = _planner.column_pool(specs, t, c, one_pool)
            for v in one_pool:
                if v is not None:
                    inputs.append(Input(f"{t}.{c} = {v!r} in one row", {**base, t: [{**base[t][0], c: v}] + base[t][1:]}))
            inputs.append(Input(f"{t}.{c} NULL in one row", {**base, t: [{**base[t][0], c: None}] + base[t][1:]}))
        # NULL in TWO columns of the same row (a filter such as `a is null and b > x` or `b > x or b is null` only misbites then),
        # and a row that is NULL in every column
        names = list(cols)
        if base[t]:
            for i, c1 in enumerate(names[:8]):
                for c2 in names[i + 1:8]:
                    inputs.append(Input(f"{t}.{c1} and {t}.{c2} NULL in one row", {**base, t: [{**base[t][0], c1: None, c2: None}] + base[t][1:]}))
            inputs.append(Input(f"{t}: one row NULL in every column", {**base, t: [{c: None for c in names}] + base[t][1:]}))
    # literals harvested from the queries: after every built-in edge, so a small --max-cases still covers those first
    for t, cols in schema.items():
        for c, k in cols.items():
            if k == "text":
                for v in extra_text:
                    inputs.append(Input(f"{t}.{c} = {v!r} in one row", {**base, t: [{**base[t][0], c: v}] + base[t][1:]}))
    # a literal in a condition and an all-NULL value column together: `sum(x) filter (where status = 'a')` and
    # `sum(case when status = 'a' then x end)` differ from `coalesce(..., 0)` only when every matching x is NULL
    for v in extra_text[:8]:  # whole literals come first in `strings` (see harvest_strings)
        for t, cols in schema.items():
            for tc, tk in cols.items():
                if tk != "text":
                    continue
                matching = [{**r, tc: v} for r in base[t]]
                for c in cols:
                    if c != tc:
                        inputs.append(Input(f"{t}.{tc} = {v!r} in every row, {t}.{c} all NULL",
                                            {**base, t: [{**r, c: None} for r in matching]}))
    def digest(i: Input) -> bytes:   # a hash, not the text: a model over 500 columns has thousands of wide inputs (gigabytes)
        _stop_if_abandoned()
        return hashlib.sha256(json.dumps(i.tables, sort_keys=True, default=str).encode("utf-8")).digest()

    seen = {digest(i) for i in inputs}
    unique = []
    for i in inputs:
        key = digest(i)
        if key in seen:
            seen.discard(key)
            unique.append(i)
    # seeded random inputs come ON TOP of the targeted ones (never instead of them: cutting targeted inputs loses cases).
    # Random tables with several rows per key and dates one month apart separate a window rewrite from a self-join.
    reserve = min(RANDOM_RESERVE, max_inputs // 4)
    inputs = unique[:max_inputs]
    total = len(inputs) + reserve if len(inputs) >= max_inputs else max_inputs
    n = 0
    while len(inputs) < total and n < total * 4:
        n += 1
        # every other random input draws each column from a tiny sub-pool (2 to 3 values, often adjacent in the pool:
        # consecutive months, equal keys), so ties, duplicate keys and neighbouring dates actually occur
        if specs:
            cp = {(t, c): _planner.column_pool(specs, t, c, pools[k]) for t, cols in schema.items() for c, k in cols.items()}
            small = {tc: rnd.sample(p, min(len(p), rnd.randint(2, 3))) if n % 2 == 0 else p for tc, p in cp.items()}
        else:
            small = {(t, c): rnd.sample(pools[k], min(len(pools[k]), rnd.randint(2, 3))) if n % 2 == 0 else pools[k]
                     for t, cols in schema.items() for c, k in cols.items()}
        tables = {t: [{c: rnd.choice(small[(t, c)]) for c, k in cols.items()} for _ in range(rnd.randint(0, 6))]
                  for t, cols in schema.items()}
        if specs:
            tables = _planner.legalize(tables, specs)
        inputs.append(Input(f"random #{n}", tables))
    # boundary values for numeric columns (K3_16: `between 10 and 20` vs `between 10 and 30` never differ on the pools above).
    # Appended AFTER the random inputs, from fixed values and no shared RNG, so every earlier input is unchanged.
    boundary = []
    for t, cols in schema.items():
        if not base.get(t):
            continue
        for c, k in cols.items():
            vals = {"number": [15.0, 20.0, 25.0, 30.0], "integer": [15, 20, 25, 30]}.get(k, [])
            for v in vals:
                boundary.append(Input(f"{t}.{c} = {v!r} in one row (boundary)",
                                      {**base, t: [{**base[t][0], c: v}] + base[t][1:]}))
    # numbers the queries compare a column with (harvest_bounds): the literal, its neighbours and 0, in the columns they are
    # compared with. Appended after the fixed values above, so every earlier input is unchanged (nothing is traded away).
    if bounds:
        have = {b.label for b in boundary}
        for t, cols in schema.items():
            if not base.get(t):
                continue
            for c, k in cols.items():
                if k not in ("number", "integer"):
                    continue
                for col, v in bounds:
                    if col not in (None, c.lower()):
                        continue
                    v = int(v) if k == "integer" and float(v).is_integer() else (float(v) if k == "number" else None)
                    if v is None or v in pools[k]:
                        continue
                    if k == "integer" and not _INT64_MIN <= v <= _INT64_MAX:
                        continue  # a threshold on a hash or a 128-bit value: no BIGINT column can hold it
                    label = f"{t}.{c} = {v!r} in one row (boundary)"
                    if label not in have:
                        have.add(label)
                        boundary.append(Input(label, {**base, t: [{**base[t][0], c: v}] + base[t][1:]}))
    # a decimal or float column has values between two integers: `amt > 40` and `amt >= 41` differ only there. The
    # literals themselves, just above and below them, and half way between neighbouring ones.
    between: list[Input] = []
    for t, cols in schema.items():
        if not base.get(t):
            continue
        for c, k in cols.items():
            if k != "number":
                continue
            lits = sorted({float(v) for col, v in (bounds or []) if col in (None, c.lower())})
            near = [x for v in lits for x in (v + 0.01, v - 0.01)]
            near += [(a + b) / 2 for a, b in zip(lits, lits[1:])]
            for v in list(dict.fromkeys(round(x, 6) for x in near))[:40]:
                if v not in pools[k]:
                    between.append(Input(f"{t}.{c} = {v!r} in one row (between literals)",
                                         {**base, t: [{**base[t][0], c: v}] + base[t][1:]}))
    # key collision (a dedupe on id keeps one row per id, which the random tables almost never exercise).
    # One extra row repeats the first row's key with the other columns changed. Appended after the random inputs, fixed values.
    collision = []
    for t, cols in schema.items():
        names = list(cols)
        if not base.get(t) or len(names) < 2:
            continue
        key, r0 = names[0], base[t][0]
        dup = {key: r0[key]}
        for c in names[1:]:
            alt = [v for v in pools[cols[c]] if v is not None and v != r0[c]]
            dup[c] = alt[0] if alt else r0[c]
        collision.append(Input(f"{t}: key {key} repeated with other values", {**base, t: base[t] + [dup]}))
    prefix = inputs[:total] + boundary + collision + between
    # appended last, fixed values, no rnd draws, at most 40
    existing = {json.dumps(i.tables, sort_keys=True, default=str) for i in prefix}
    extra: list[Input] = []
    gap_buckets = [
        _expr_threshold_inputs(schema, base, pools, getattr(bounds, "expr_bounds", None)),
        _cast_boundary_inputs(schema, base, pools, getattr(bounds, "cast_bounds", None)),
        _product_threshold_inputs(schema, base, pools, getattr(bounds, "prod_bounds", None)),
        _timestamp_date_inputs(schema, base, pools, dates),
        _window_order_inputs(schema, base, pools, getattr(agg_thresholds, "window_specs", None))
        + _round_agg_inputs(schema, base, getattr(agg_thresholds, "round_aggs", None)),
    ]
    # round-robin over every bucket, so a long fan-out list cannot push the timestamp, expression and aggregate inputs
    # past the 40 cap
    gap_buckets = [_fanout_literal_inputs(schema, classes, pools, extra_text, dates, bounds),
                   _agg_threshold_inputs(schema, base, agg_thresholds)] + gap_buckets
    interleaved = [b[idx] for idx in range(max((len(b) for b in gap_buckets), default=0)) for b in gap_buckets if idx < len(b)]
    for inp in interleaved:
        key = json.dumps(inp.tables, sort_keys=True, default=str)
        if key not in existing:
            existing.add(key)
            extra.append(inp)
            if not planner and len(extra) >= 40:
                break
    # appended on their own, after everything above, so no earlier input is displaced
    tail = _nested_literal_inputs(schema, base, pools, extra_text) + _large_count_inputs(schema, base, pools, extra_text, agg_thresholds)
    matches = _parameter_matches(schema, witness_sqls, witness_dialect) if tail else []
    for inp in tail:
        inp = Input(inp.label, _match_parameters(inp.tables, matches))
        key = json.dumps(inp.tables, sort_keys=True, default=str)
        if key not in existing:
            existing.add(key)
            extra.append(inp)
    # witness rows (see fixwitness.witness): every filter of each query true at once on rows sharing the join key, appended last
    if witness_sqls:
        from fixwitness.witness import witness_inputs
        try:
            wit = witness_inputs(schema, pools, classes, witness_sqls[0], witness_sqls[1], witness_dialect)
        except Exception:
            wit = []
        for label, tables in wit:
            key = json.dumps(tables, sort_keys=True, default=str)
            if key not in existing:
                existing.add(key)
                extra.append(Input(label, tables))
    if planner and witness_sqls:
        from fixwitness.planner import plant, targets_from_harvest
        try:
            targets = targets_from_harvest(bounds, agg_thresholds)
            from fixwitness.pdiff import pdiff_targets
            ptg, prep = pdiff_targets(witness_sqls[0], witness_sqls[1], schema, witness_dialect, specs)
            if isinstance(pdiff_report, dict):
                pdiff_report.update(prep)
            have = {((t.table or ""), (t.column or "").lower(), json.dumps(t.value, default=str)) for t in targets}
            ptg = [t for t in ptg if (t.table, t.column.lower(), json.dumps(t.value, default=str)) not in have]
            from fixwitness.planner import pad_targets
            pad = pad_targets(schema, witness_sqls[0], witness_sqls[1], witness_dialect)
            planted = plant(schema, specs, pools, classes, witness_sqls[0], witness_sqls[1], witness_dialect, base,
                            ptg + pad + targets, report=plant_report)  # PDIFF targets first: plant() caps its inputs at 60
            from fixwitness.planner import tie_inputs
            planted = tie_inputs(schema, specs, classes, witness_sqls[0], witness_sqls[1], witness_dialect,
                                 base) + planted
        except Exception:
            planted = []
        for label, tables in planted:
            key = json.dumps(tables, sort_keys=True, default=str)
            if key not in existing:
                existing.add(key)
                extra.append(Input(label, tables))
    if witness_sqls:   # with the planner too: it may only add inputs to the legacy ones, never drop them
        # even without the planner: a string literal only one query has is planted with the other columns of its own
        # condition (a new `raw IN (...)` value needs `source = 'GA4'` on the same row to change a CASE result)
        try:
            from fixwitness.pdiff import extract_atoms, literal_targets
            from fixwitness.planner import plant
            atoms, _ = extract_atoms(witness_sqls[0], witness_sqls[1], schema, witness_dialect)
            ltg = literal_targets(atoms)
            from fixwitness.pdiff import precision_targets
            ltg = ltg + precision_targets(witness_sqls[0], witness_sqls[1], schema, witness_dialect)
            from fixwitness.pdiff import discriminator_targets
            ltg = ltg + discriminator_targets(witness_sqls[0], witness_sqls[1], schema, witness_dialect)
            from fixwitness.pdiff import pattern_targets
            ltg = ltg + pattern_targets(witness_sqls[0], witness_sqls[1], schema, witness_dialect)
            lplanted = plant(schema, specs, pools, classes, witness_sqls[0], witness_sqls[1], witness_dialect, base, ltg) if ltg else []
        except Exception:
            lplanted = []
        for label, tables in lplanted:
            key = json.dumps(tables, sort_keys=True, default=str)
            if key not in existing:
                existing.add(key)
                extra.append(Input(label, tables))
    if witness_sqls:   # last of all: window edges relative to today, and rows that separate two PARTITION BY lists
        joined = [wit[0][1]] if wit else []
        for inp in (_fallback_inputs(schema, base, pools, witness_sqls, witness_dialect)
                    + _grouped_inputs(schema, witness_sqls, witness_dialect)
                    + _partition_inputs(schema, base, pools, witness_sqls, witness_dialect)
                    + _now_boundary_inputs(schema, joined + [base], dates, witness_sqls)):
            key = json.dumps(inp.tables, sort_keys=True, default=str)
            if key not in existing:
                existing.add(key)
                extra.append(inp)
    # last, so every earlier input is unchanged
    for inp in [*_half_way_inputs(schema, witness_sqls, strings), *_aligned_inputs(schema, witness_sqls)]:
        key = json.dumps(inp.tables, sort_keys=True, default=str)
        if key not in existing:
            existing.add(key)
            extra.append(inp)
    if planner:
        from fixwitness.planner import tag_inputs
        return tag_inputs(prefix + extra)
    return prefix + extra


def _half_way_inputs(schema, sqls: tuple[str, str] | None, strings: list[str] | None) -> list[Input]:
    """One query rounds and the other does not (round() swapped for a CAST): DuckDB's CAST rounds a half to even,
    round() away from zero, so they differ only on a value that divides to a half with an even whole part. For a
    division by a whole number d those are d/2 and 5d/2, in the row whose text columns hold a literal of the queries."""
    if not sqls or len({len(re.findall(r"\bround\s*\(", q or "", re.I)) for q in sqls}) < 2:
        return []
    divisors = [int(float(d)) for d in dict.fromkeys(re.findall(r"/\s*(\d+(?:\.0+)?)(?![\w.])", " ".join(sqls)))]
    values = list(dict.fromkeys(v for d in divisors if d >= 2 and d % 2 == 0 for v in (d // 2, 5 * d // 2)))[:8]
    words = [w for w in (strings or []) if w.isalpha()][:6] or ["a"]
    out = []
    for w in words:
        for v in values:
            tables = {t: [{c: v if k in ("integer", "number") else w if k == "text" else _POOLS.get(k, [None, None])[1]
                           for c, k in cols.items()}] for t, cols in schema.items()}
            out.append(Input(f"half-way value {v} with {w!r}", tables))
    return out


# ---------------------------------------------------------------- running and comparing

class _Abandoned(BaseException):
    """Raised inside a check whose time limit has passed, so its thread ends instead of taking CPU and memory from the
    checks that follow. A BaseException: the engine's own `except Exception` must not turn it into a query error."""


_STOP: contextvars.ContextVar = contextvars.ContextVar("fixwitness_check_stop", default=None)


def _stop_if_abandoned() -> None:
    stop = _STOP.get()
    if stop is not None and stop.is_set():
        raise _Abandoned()


def _nan_is_not_null(outcome):
    """In SQL, NaN is a value and not NULL; the shared comparer (made for DataFrames) treats them alike."""
    if outcome[0] != "ok":
        return outcome
    from decimal import Decimal
    from fixwitness.equiv.adapter import Table

    def cell(v):
        if (isinstance(v, float) and v != v) or (isinstance(v, Decimal) and v.is_nan()):
            return "NaN (not NULL)"
        return v

    t = outcome[1]
    if not any((isinstance(v, (float, Decimal)) and cell(v) != v) for row in t.rows for v in row):
        return outcome
    return "ok", Table(list(t.columns), [tuple(cell(v) for v in row) for row in t.rows])


def _run(sql: str, dialect: str | None, schema, tables: dict[str, list[dict]], notes: list | None = None):
    return _nan_is_not_null(_run_engine(sql, dialect, schema, tables, notes))


def _coming(items: list, tables_of, queries: list, schema):
    """The items in order, their queries run ahead on idle cores (see fixwitness.ahead) when they run on DuckDB here."""
    from fixwitness import ahead, nativeengine, pgrun
    if budget_left() is not None or any(nativeengine.current(d) is not None or pgrun.active(d) for _, d in queries):
        return items   # a real server's connection, or a budget that interrupts: one query at a time
    return ahead.over(items, tables_of, queries,
                      lambda sql, dialect, tables, notes: _run_engine(sql, dialect, schema, tables, notes))


def _run_engine(sql: str, dialect: str | None, schema, tables: dict[str, list[dict]], notes: list | None = None):
    from fixwitness.equiv.sql_adapter import execute
    from fixwitness import ahead, nativeengine, pgrun, whrules
    _stop_if_abandoned()
    done = ahead.take(sql, dialect, tables, notes)
    if done is not None:
        return done[0]
    rows = {t: [tuple(r[c] for c in schema[t]) for r in tables.get(t, [])] for t in schema}
    if whrules.rows_reversed():   # dbt-impact --warehouse-rules: the second run, ties broken the other way
        rows = {t: list(reversed(rs)) for t, rs in rows.items()}
    native = nativeengine.current(dialect)
    if native is not None:   # --spark-local: run as written on that engine, no translation
        try:
            return "ok", native.run(sql, schema, rows)
        except Exception as exc:
            return "error", f"{type(exc).__name__}: {exc}"[:300]
    if pgrun.active(dialect):   # --postgres-url: run as written on a real Postgres, no translation
        try:
            return "ok", pgrun.execute(sql, schema, rows)
        except Exception as exc:
            return "error", f"{type(exc).__name__}: {exc}"[:300]
    try:
        return "ok", execute(sql, dialect, schema, rows, notes)
    except SqlError as exc:
        return "unreadable", str(exc)
    except TimeBudgetExceeded:
        raise
    except Exception as exc:
        message = f"{type(exc).__name__}: {exc}"[:300]
        if type(exc).__name__ == "InvalidInputException" and _CALLS_ERROR.search(sql):
            message = _Raised(message)
        return "error", message


def _table_csv(t) -> str:
    return _csv({c: "text" for c in t.columns}, [dict(zip(t.columns, r)) for r in t.rows]).decode()


def _top_level_order(sql: str, dialect: str | None):
    """Return (top_query_node, exp.Order | None) for the outermost query, or (None, None) if unparseable."""
    try:
        import sqlglot
        from sqlglot import exp
        tree = sqlglot.parse_one(sql.strip().rstrip(";"), read=dialect)
    except Exception:
        return None, None
    while isinstance(tree, exp.Subquery):
        tree = tree.this
    order = tree.args.get("order") if tree is not None else None
    if order is None or not getattr(order, "expressions", None):
        return tree, None
    return tree, order


def _top_level_order_sig(sql: str, dialect: str | None) -> str:
    """Canonical string of the top-level ORDER BY clause (empty when absent) to guard static proofs."""
    _, order = _top_level_order(sql, dialect)
    if order is None:
        return ""
    try:
        return order.sql(dialect="duckdb")
    except Exception:
        return order.sql()


def _has_strict_total_order(sql: str, dialect: str | None, out_table) -> bool:
    """Order counts only when the query has a top-level ORDER BY whose sort keys are determined by the
    output columns and produce a strict total order (unique sort-key tuple per row) on `out_table`, so
    engine tie-breaking cannot affect the observed sequence."""
    if len(out_table.rows) <= 1:
        return False
    from fixwitness import nativeengine
    if nativeengine.current(dialect) is not None:
        return nativeengine.current(dialect).strict_total_order(sql, out_table)
    tree, order = _top_level_order(sql, dialect)
    if order is None:
        return False
    try:
        import sqlglot
        from sqlglot import exp
        from fixwitness.equiv.types import normalize_cell
        from fixwitness.sql import _connect
    except Exception:
        return False
    out_cols = [c.lower() for c in out_table.columns]
    out_set = set(out_cols)
    proj_map: dict[str, str] = {}
    if isinstance(tree, exp.Select):
        for idx, proj in enumerate(tree.expressions):
            if idx >= len(out_cols):
                break
            inner = proj.this if isinstance(proj, exp.Alias) else proj
            try:
                proj_map[inner.sql(dialect="duckdb").lower()] = out_cols[idx]
            except Exception:
                pass
    key_sqls: list[str] = []
    for item in order.expressions:
        expr = item.this if isinstance(item, exp.Ordered) else item
        if isinstance(expr, exp.Literal) and not expr.is_string and expr.name.isdigit():
            pos = int(expr.name)
            if pos < 1 or pos > len(out_cols):
                return False
            key_sqls.append(f'"{out_cols[pos - 1]}"')
            continue
        cloned = expr.copy()
        if any(isinstance(n, (exp.Select, exp.Subquery)) for n in cloned.walk()):
            return False
        try:
            whole_sig = cloned.sql(dialect="duckdb").lower()
        except Exception:
            whole_sig = ""
        if whole_sig in proj_map:
            key_sqls.append(f'"{proj_map[whole_sig]}"')
            continue
        for sub in list(cloned.walk()):
            if sub is cloned:
                continue
            try:
                sig = sub.sql(dialect="duckdb").lower()
            except Exception:
                sig = ""
            if sig in proj_map:
                sub.replace(exp.column(proj_map[sig]))
        for col in cloned.find_all(exp.Column):
            if col.table or col.name.lower() not in out_set:
                return False
        try:
            key_sql = sqlglot.transpile(cloned.sql(dialect=dialect), read=dialect, write="duckdb")[0]
        except Exception:
            return False
        key_sqls.append(key_sql)
    if not key_sqls:
        return False
    from datetime import date, datetime
    col_types: list[str] = []
    for j, c in enumerate(out_cols):
        vals = [r[j] for r in out_table.rows if j < len(r) and r[j] is not None]
        if not vals:
            col_types.append("VARCHAR")
        elif all(isinstance(v, bool) for v in vals):
            col_types.append("BOOLEAN")
        elif all(isinstance(v, int) and not isinstance(v, bool) for v in vals):
            col_types.append("BIGINT")
        elif all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in vals):
            col_types.append("DOUBLE")
        elif all(isinstance(v, datetime) for v in vals):
            col_types.append("TIMESTAMP")
        elif all(isinstance(v, date) for v in vals):
            col_types.append("DATE")
        else:
            col_types.append("VARCHAR")
    con = _connect("duckdb")
    try:
        ddl = ", ".join(f'"{c}" {ty}' for c, ty in zip(out_cols, col_types))
        con.execute(f"CREATE TABLE _fw_out ({ddl})")
        placeholders = ", ".join("?" for _ in out_cols)
        for r in out_table.rows:
            norm_r = [v if (v is None or isinstance(v, (bool, int, float, str, date, datetime))) else str(v) for v in r]
            con.execute(f"INSERT INTO _fw_out VALUES ({placeholders})", norm_r)
        key_rows = con.execute(f"SELECT {', '.join(key_sqls)} FROM _fw_out").fetchall()
    except Exception:
        return False
    finally:
        con.close()
    # a sort key that is only true/false has two values: on a small sample the tuples can look unique, but the
    # full data has ties, so engine tie-breaking decides the order. Not a strict total order.
    if key_rows and all(all(isinstance(v, bool) for v in kr) for kr in key_rows):
        return False
    norm_keys = [tuple(normalize_cell(v) for v in kr) for kr in key_rows]
    return len(set(norm_keys)) == len(norm_keys)


def _unordered_numbering(sql: str, dialect: str | None) -> bool:
    """A window that hands each row a position (ROW_NUMBER, NTILE, LAG ...) with nothing to order by: no ORDER BY, or
    only constants. `ORDER BY 1` inside OVER is the number one, not the first column, so the engine picks."""
    import sqlglot
    from sqlglot import exp
    try:
        tree = sqlglot.parse_one(sql.strip().rstrip(";"), read=dialect)
    except Exception:
        return False
    positional = (exp.RowNumber, exp.Ntile, exp.Lag, exp.Lead, exp.FirstValue, exp.LastValue, exp.NthValue)
    for win in tree.find_all(exp.Window):
        func = win.this
        while isinstance(func, (exp.IgnoreNulls, exp.RespectNulls)):
            func = func.this
        order = win.args.get("order")
        if isinstance(func, positional) and not any(o.find(exp.Column) for o in (order.expressions if order else [])):
            return True
    return False


def _same_but_for_numbers(old: tuple, new: tuple, sqls: tuple, dialects: tuple) -> bool:
    """The two results differ only in output columns that number rows with nothing to order by (`ROW_NUMBER() OVER ()`):
    which row gets which number is the engine's choice."""
    import sqlglot
    from sqlglot import exp
    from fixwitness.equiv.types import normalize_cell
    if old[0] != "ok" or new[0] != "ok":
        return False
    free: set = set()
    try:
        for sql, dialect in zip(sqls, dialects):
            tree = sqlglot.parse_one(sql.strip().rstrip(";"), read=dialect)
            for position, shown in enumerate(getattr(tree, "selects", [])):
                node = shown.unalias()
                if isinstance(node, exp.Window) and isinstance(node.this, (exp.RowNumber, exp.Ntile)) \
                        and not any(o.find(exp.Column) for o in (node.args["order"].expressions if node.args.get("order") else [])):
                    free.add(position)
    except Exception:
        return False
    a, b = old[1], new[1]
    if not free or len(a.columns) != len(b.columns) or max(free) >= len(a.columns):
        return False
    keep = [i for i in range(len(a.columns)) if i not in free]
    rows = [sorted(repr([normalize_cell(r[i]) for i in keep]) for r in t.rows) for t in (a, b)]
    return rows[0] == rows[1]


def _depends_on_row_order(sql: str, dialect: str | None, schema, tables) -> bool:
    """The same rows stored in another order give another answer."""
    first = _run(sql, dialect, schema, tables)
    for reorder in (lambda rows: rows[::-1], lambda rows: rows[1:] + rows[:1]):
        if compare(first, _run(sql, dialect, schema, {t: reorder(rows) for t, rows in tables.items()}), False):
            return True
    return False


def _order_by_differs_without_total_order(old_sql: str, old_dialect: str | None,
                                          new_sql: str, new_dialect: str | None) -> bool:
    """True when one side has a top-level ORDER BY and the other does not (order becomes implementation-defined)."""
    _, old_ord = _top_level_order(old_sql, old_dialect)
    _, new_ord = _top_level_order(new_sql, new_dialect)
    if (old_ord is None) != (new_ord is None):
        return True
    return False


import functools
import os

_COLUMNS_BY_NAME: contextvars.ContextVar[bool] = contextvars.ContextVar("_columns_by_name", default=False)
_LAST_INPUTS: contextvars.ContextVar = contextvars.ContextVar("_last_inputs", default=None)


class _Raised(str):
    """The message of an error the query raised itself with ERROR(): part of what it computes."""

    def parts(self):
        # order-free: a list built without a total ORDER BY may come out in either order
        return sorted(p.strip() for p in re.split(r"[,:\[\]{}()]", self)) if len(self) < 300 else []


_CALLS_ERROR = re.compile(r"(?<![\w.])error\s*\(", re.I)


def compare(old, new, ordered: bool, columns_by_name: bool = False) -> str | None:
    """None when the two runs agree (by the core's shared value rules), else a one-line difference."""
    from fixwitness.equiv import compare_tables
    if old[0] == "unreadable" or new[0] == "unreadable":
        return None  # reported once, up front, by the caller
    if old[0] != new[0]:
        side = "old" if old[0] == "error" else "new"
        return f"the {side} query fails on this input and the other does not"
    if old[0] == "error":
        if isinstance(old[1], _Raised) and isinstance(new[1], _Raised) and old[1].parts() != new[1].parts():
            return "both queries raise their own ERROR() on this input, with different messages"
        return None  # both fail: not a difference in results
    diffs = compare_tables(old[1], new[1], ordered, columns_by_name=columns_by_name or _COLUMNS_BY_NAME.get())
    return diffs[0].detail if diffs else None


_NEVER_RUNS = ("BinderException", "ParserException", "SyntaxException", "CatalogException")
_BAD_VALUE = re.compile(r"""could not convert string (?:'(?P<a>.*?)'|"(?P<b>.*?)") to """
                        r"""|(?:field format|out of range): "(?P<c>.*?)"|extract specifier "(?P<d>.*?)" not recognized""", re.I | re.S)


def _fails_whatever_the_data(error: str, sql: str, dialect: str | None, schema, tables) -> bool | None:
    """True when this DuckDB error comes from the text of the query, not from a value in the rows: the query cannot be
    bound, or it converts a constant that has no such conversion (`CAST('day' AS DATE)`, a date compared with 'xyz', an
    unknown date part). DuckDB raises the second kind only when a row reaches the expression, so the same query "runs"
    on an empty table. A conversion that fails on a value of the rows is an ordinary runtime error: False.
    None: the rows of this input hold the same text as the query, so it cannot be told from this input."""
    if error.startswith(_NEVER_RUNS):
        return True
    m = _BAD_VALUE.search(error)
    if not m or "when casting from source column" in error:
        return False
    value = next(g for g in m.groups() if g is not None)
    try:
        from fixwitness.equiv.sql_adapter import _prepared
        cannot_convert, only_direct = _uses_of_constant(_prepared(sql, dialect, schema, None), value)
    except Exception:
        return False
    if cannot_convert:
        return True
    # an implicit conversion (or a date part): from the query only if no row of this input holds the same text, and if
    # every use of the constant is in a comparison or a date function (in COALESCE(s, 'n/a') a row decides)
    cells = [v.strip().lower() for rows in tables.values() for row in rows for v in row.values() if isinstance(v, str)]
    text = value.strip().lower()
    if any(text in c if text else not c for c in cells):   # contained: the query may have trimmed or split it
        return None
    return only_direct or m.group("d") is not None


@functools.lru_cache(maxsize=256)
def _uses_of_constant(query: str, value: str) -> tuple[bool, bool]:
    """For the string constant `value` in a DuckDB query: (an explicit CAST of it always fails, it is used only in
    comparisons and date functions)."""
    import duckdb
    import sqlglot
    from sqlglot import exp
    uses = [n.parent for n in sqlglot.parse_one(query, read="duckdb").find_all(exp.Literal) if n.is_string and n.name == value]
    for cast in {u.sql(dialect="duckdb") for u in uses if type(u) is exp.Cast}:
        try:
            duckdb.sql(f"SELECT {cast}", connection=duckdb.connect(":memory:")).fetchall()
        except duckdb.Error:
            return True, False
    direct = (exp.Predicate, exp.Between, exp.In, exp.DateTrunc, exp.TimestampTrunc, exp.DateDiff, exp.Extract)
    return False, bool(uses) and all(isinstance(u, direct) for u in uses)


def _shrink(schema, tables, old_sql, new_sql, od, nd, ordered, budget: int = 60) -> dict[str, list[dict]]:
    """Drop rows one at a time while the two queries still differ."""
    tables = {t: list(r) for t, r in tables.items()}

    def differs(tb) -> bool:
        return compare(_run(old_sql, od, schema, tb), _run(new_sql, nd, schema, tb), ordered) is not None

    changed = True
    while changed and budget > 0:
        changed = False
        for t in tables:
            i = 0
            while i < len(tables[t]) and budget > 0:
                budget -= 1
                cand = {**tables, t: tables[t][:i] + tables[t][i + 1:]}
                if differs(cand):
                    tables, changed = cand, True
                else:
                    i += 1
    return tables


def _shrink_order(schema, tables, old_sql, new_sql, od, nd, budget: int = 60) -> dict[str, list[dict]]:
    """Drop rows one at a time while multiset equality, sequence divergence, and strict total order all hold."""
    from fixwitness.equiv.types import normalize_table
    tables = {t: list(r) for t, r in tables.items()}

    def order_differs(tb) -> bool:
        co = _run(old_sql, od, schema, tb)
        cn = _run(new_sql, nd, schema, tb)
        if co[0] != "ok" or cn[0] != "ok":
            return False
        if compare(co, cn, False) is not None:
            return False
        if normalize_table(co[1]).rows == normalize_table(cn[1]).rows:
            return False
        return _has_strict_total_order(old_sql, od, co[1]) and _has_strict_total_order(new_sql, nd, cn[1])

    changed = True
    while changed and budget > 0:
        changed = False
        for t in tables:
            i = 0
            while i < len(tables[t]) and budget > 0:
                budget -= 1
                cand = {**tables, t: tables[t][:i] + tables[t][i + 1:]}
                if order_differs(cand):
                    tables, changed = cand, True
                else:
                    i += 1
    return tables


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _versions() -> dict[str, str]:
    out = {}
    for mod in ("duckdb", "sqlglot"):
        try:
            out[mod] = __import__(mod).__version__
        except Exception:
            out[mod] = "unknown"
    return out


_PARAM_TABLE = "fw_query_params"


def _null_param_inputs(inputs: list, sqls: tuple, dialect: str | None) -> list:
    """Extra inputs with a NULL query parameter, only for a query that says what to do then (@p IS NULL, COALESCE(@p, ..)):
    a generated parameter always had a value, so that branch never ran and a change inside it read `equivalent`."""
    try:
        import sqlglot
        from sqlglot import exp
        tested: set = set()
        for sql in sqls:
            for tree in sqlglot.parse(sql, read=dialect):
                for sub in (tree.find_all(exp.Subquery) if tree is not None else ()):
                    cols = [c for c in sub.find_all(exp.Column) if c.table == _PARAM_TABLE]
                    node = sub.parent
                    while isinstance(node, (exp.Paren, exp.Cast, exp.TryCast, exp.Date)):
                        node = node.parent
                    if cols and (isinstance(node, exp.Coalesce) or isinstance(node, exp.Is) and isinstance(node.expression, exp.Null)):
                        tested.add(cols[0].name)
    except Exception:
        return []
    out: list = []
    for name in sorted(tested):
        for inp in [i for i in inputs if i.tables.get(_PARAM_TABLE)][:60]:
            rows = [{**r, name: None} for r in inp.tables[_PARAM_TABLE]]
            out.append(Input(f"{inp.label}, @{name} NULL", {**inp.tables, _PARAM_TABLE: rows}, inp.mechanism))
    return out


def _twin_inputs(inputs: list, schema: dict, sqls: tuple, dialect: str | None) -> list:
    """Extra inputs for a UNION / INTERSECT / EXCEPT whose ALL flag changed: two rows alike except for a column the query
    compares with literals, so the branches that filter on it can return the same row."""
    try:
        import sqlglot
        from sqlglot import exp
        from fixwitness.coverage import changed_set_ops
        trees = [sqlglot.parse_one(s.strip().rstrip(";"), read=dialect or None) for s in sqls]
        if not changed_set_ops(*trees):
            return []
        literals: dict[str, list] = {}
        for tree in trees:
            for node in tree.find_all(exp.EQ, exp.In, exp.NEQ):
                left, rest = node.this, node.args.get("expressions") or [node.args.get("expression")]
                if not isinstance(left, exp.Column):
                    left, rest = node.args.get("expression"), [node.this]
                if not isinstance(left, exp.Column):
                    continue
                for value in rest:
                    if isinstance(value, exp.Literal):
                        v = value.this if value.is_string else (float(value.this) if "." in value.this else int(value.this))
                        found = literals.setdefault(left.name.lower(), [])
                        if v not in found:
                            found.append(v)
    except Exception:
        return []
    base = next((i.tables for i in inputs if i.label == "typical rows"), None)
    if base is None:
        return []
    out: list = []
    for table, cols in schema.items():
        if not base.get(table):
            continue
        row = base[table][0]
        for column, kind in cols.items():
            values = [v for v in literals.get(column.lower(), [])
                      if isinstance(v, str) == (kind not in ("int", "float", "decimal"))][:4]
            for i, first in enumerate(values):
                for second in values[i + 1:]:
                    for name, other in (("the others NULL", {c: None for c in cols}), ("the others equal", row)):
                        pair = [{**other, column: first}, {**other, column: second}]
                        out.append(Input(f"{table}: two rows with {column} = {first!r} and {second!r}, {name}",
                                         {**base, table: pair}))
    return out


def _parsed(sqls: tuple, dialect: str | None) -> list:
    import sqlglot
    return [sqlglot.parse_one(s.strip().rstrip(";"), read=dialect or None) for s in sqls]


def _spanned_columns(schema: dict, sqls: tuple, dialect: str | None) -> list:
    """(table, column) of the date and time columns a query subtracts from one another."""
    try:
        from sqlglot import exp
        spans = (exp.Sub, exp.DateDiff, exp.TimestampDiff, exp.DatetimeDiff, exp.TimestampSub, exp.DatetimeSub)
        temporal = {(t, c) for t, cols in schema.items() for c, k in cols.items() if k in ("date", "timestamp")}
        names: set = set()
        for tree in _parsed(sqls, dialect):
            named = [n for n in tree.find_all(exp.Anonymous) if str(n.this).lower() in ("age", "datediff", "date_diff")]
            for node in list(tree.find_all(*spans)) + named:
                found = {c.name.lower() for c in node.find_all(exp.Column)} & {c.lower() for _, c in temporal}
                if len(found) > 1:
                    names |= found
    except Exception:
        return []
    return sorted((t, c) for t, c in temporal if c.lower() in names)


def _spread_date_inputs(inputs: list, schema: dict, columns: list) -> list:
    """Copies of `inputs` with dates decades apart: `admitted - born > 15 years` is never true while every generated date
    falls in the same year or two."""
    out: list = []
    for table, column in columns:
        clock = "" if schema[table][column] == "date" else " 12:00:00"
        for day in ("1950-06-15", "1994-06-15", "2008-06-15"):   # about 74, 30 and 16 years before the other dates
            for inp in inputs:
                rows = inp.tables.get(table)
                if not rows:
                    continue
                changed = [{**r, column: day + clock} if i % 2 == 0 and r.get(column) is not None else r
                           for i, r in enumerate(rows)]
                out.append(Input(f"{inp.label}, {table}.{column} = {day}", {**inp.tables, table: changed}, inp.mechanism))
    return out


def _listed_id_inputs(schema: dict, sqls: tuple, dialect: str | None, seed: int) -> list:
    """Extra inputs for a long key/value table read by listed codes (`itemid IN (220045, 220179, ...) AND value > 0`), and
    for a text column matched against many names or patterns: each table that has such a column gets two rows per code, the
    other columns drawn from the values the queries compare with, times rising, and shared small ids so rows group and join."""
    try:
        from sqlglot import exp
        ints: dict[str, list] = {}
        names: dict[str, list] = {}
        numbers: list = []
        texts: list = []
        for tree in _parsed(sqls, dialect):
            for node in tree.find_all(exp.EQ, exp.In, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE, exp.Like, exp.ILike):
                left, rest = node.this, node.args.get("expressions") or [node.args.get("expression")]
                if isinstance(left, exp.Literal):
                    left, rest = node.args.get("expression"), [node.this]
                while isinstance(left, (exp.Upper, exp.Lower, exp.Trim, exp.Paren)):
                    left = left.this
                column = left.name.lower() if isinstance(left, exp.Column) else None
                equality = isinstance(node, (exp.EQ, exp.In, exp.NEQ, exp.Like, exp.ILike))
                for value in rest:
                    if not isinstance(value, exp.Literal):
                        continue
                    if value.is_string:
                        text = value.this
                        if isinstance(node, (exp.Like, exp.ILike)):
                            text = text.strip("%").replace("%", " ").replace("_", "a")
                        texts.append(text)
                        if column and equality and text not in names.setdefault(column, []):
                            names[column].append(text)
                        continue
                    number = float(value.this)
                    if column and equality and number >= 100 and number.is_integer():
                        if int(number) not in ints.setdefault(column, []):
                            ints[column].append(int(number))
                    else:
                        numbers.append(number)
    except Exception:
        return []
    codes: dict[tuple, list] = {}
    for table, cols in schema.items():
        for column, kind in cols.items():
            found = ints.get(column.lower()) if kind == "integer" else names.get(column.lower()) if kind == "text" else None
            if found and (kind == "integer" or len(found) >= 5):
                codes[(table, column)] = found[:80]
    if not codes:
        return []
    keys = {}   # per table, the column with the longest list
    for (table, column), found in codes.items():
        if table not in keys or len(found) > len(codes[(table, keys[table])]):
            keys[table] = column
    rnd = random.Random(seed)
    numbers = sorted({x for n in numbers if abs(n) < 100000 for x in (n - 1, n, n + 1)} | {0.0, 1.0, 2.5})
    texts = sorted(set(texts)) + ["a", "b"]

    def value(table: str, column: str, kind: str, row: int, trial: int):
        if (table, column) in codes:
            return rnd.choice(codes[(table, column)] + [1 if kind == "integer" else "a"])
        if kind == "integer":
            return 1 if column.lower().endswith("id") else rnd.choice([int(n) for n in numbers])
        if rnd.random() < 0.15:
            return None
        if kind == "number":
            return rnd.choice(numbers)
        if kind == "text":
            return rnd.choice(texts)
        if kind in ("date", "timestamp"):
            # every other draw keeps all rows within one day, so that `within 24 hours of admission` joins keep them
            day = "2024-03-01" if trial % 2 == 0 else f"2024-03-{1 + row % 28:02d}"
            return day if kind == "date" else f"{day} {row % 24:02d}:{row % 60:02d}:00"
        if kind == "boolean":
            return rnd.random() < 0.5
        return None

    out: list = []
    for trial in range(12):
        tables = {}
        for table, cols in schema.items():
            key = keys.get(table)
            listed = codes[(table, key)] if key else [None, None]
            rows = []
            for _turn in range(max(2, 8 // len(listed)) if key else 1):
                for code in listed:
                    row = {c: value(table, c, k, len(rows), trial) for c, k in cols.items()}
                    if key:
                        # now and then an empty code, so that a changed part's NULL case is reached
                        row[key] = None if trial % 4 == 3 and len(rows) % 11 == 10 else code
                    rows.append(row)
            tables[table] = rows
        out.append(Input(f"two rows for each listed code, draw {trial + 1}", tables))
    for table, key in keys.items():   # one column empty in every row: max() or count() of it then shows which is read
        for column in [c for c in schema[table] if c != key][:12]:
            blank = [{**r, column: None} for r in out[0].tables[table]]
            out.append(Input(f"two rows for each listed code, {table}.{column} empty", {**out[0].tables, table: blank}))
    return out


def check_equivalence(old_sql: str, new_sql: str, schema: dict[str, dict[str, str]], old_dialect: str | None = None,
                      new_dialect: str | None = None, max_inputs: int = 200, seed: int = 1337,
                      ordered: bool = False,
                      sample_rows: dict[str, list[dict]] | None = None, prove: bool = True,
                      constraints: dict[str, dict] | None = None,
                      planner: bool = False, columns_by_name: bool = False,
                      require_coverage: bool = False, literal_gate: bool = False,
                      time_limit: float | None = None) -> dict:
    """Run both queries on generated inputs and return the proof record (see module docstring).
    `constraints` (see fixwitness.constraints.parse_constraints): inputs that break a declared constraint are run in a
    separate second track; a divergence found only there gives the verdict `illegal_input`, never `different`.
    `columns_by_name`: compare output columns by lower-cased name instead of position.
    `require_coverage`: when True, never return `equivalent` if covgate.blockers() reports any blocker.
    `time_limit`: seconds this one check may take (default: the FIXWITNESS_MODEL_TIME_LIMIT environment variable,
    else no limit). When it is reached the verdict is `unverified` with the reason, instead of waiting."""
    limit = _time_limit(time_limit)
    args = (old_sql, new_sql, schema, old_dialect, new_dialect, max_inputs, seed, ordered, sample_rows, prove,
            constraints, planner, columns_by_name, require_coverage, literal_gate)
    if limit is None:
        return _check_equivalence_unlimited(*args)
    import threading
    stop = threading.Event()
    from fixwitness import pgrun
    box: dict = {}
    with pgrun.own_connection() as (ctx, give_up):   # ctx carries --postgres-url / warehouse-rules settings
        ctx.run(_STOP.set, stop)

        def work():
            try:
                box["record"] = ctx.run(_check_equivalence_unlimited, *args)
            except BaseException as exc:   # re-raised in the caller, as if there were no limit
                box["error"] = exc

        t = threading.Thread(target=work, name="fixwitness-check", daemon=True)   # daemon: a stuck check never blocks exit
        t.start()
        t.join(limit)
        if t.is_alive():
            stop.set()
            give_up()
            _stop_thread(t)
            return {"format": PROOF_FORMAT, "old": {"sql": old_sql, "dialect": old_dialect, "sha256": _sha(old_sql)},
                    "new": {"sql": new_sql, "dialect": new_dialect, "sha256": _sha(new_sql)},
                    "schema": schema, "seed": seed, "max_inputs": max_inputs, "ordered": ordered, "prove": prove,
                    "versions": _versions(), "verdict": "unverified", "time_limit_reached": True, "time_limit": limit,
                    "detail": f"stopped after the time limit of {limit:g} seconds for one model, before the check finished; "
                              "this is NOT evidence of equivalence (raise --time-limit or FIXWITNESS_MODEL_TIME_LIMIT to wait longer)"}
    if "error" in box:
        raise box["error"]
    return box["record"]


def _stop_thread(t, wait: float = 0.5) -> None:
    """Ask an abandoned check to stop. It ends at its next Python instruction (a query already running finishes first);
    left alone it kept computing beside every later model, and large projects ran out of memory."""
    import ctypes
    if t.ident is not None:
        ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(t.ident), ctypes.py_object(_Abandoned))
    t.join(wait)


def _time_limit(value: float | None) -> float | None:
    """The per-check limit in seconds, or None for no limit (0 or a negative number also means no limit)."""
    if value is None:
        raw = os.environ.get("FIXWITNESS_MODEL_TIME_LIMIT", "").strip()
        if not raw:
            return None
        try:
            value = float(raw)
        except ValueError:
            return None
    return value if value and value > 0 else None


_WIDE: contextvars.ContextVar = contextvars.ContextVar("_wide", default=False)


def _look_wider(record: dict, args: tuple) -> dict:
    """No difference found, or no answer: look once more on long key/value rows and dates decades apart. This look can
    only turn the answer into `different`. It never feeds a gate, so it cannot turn a refusal into `equivalent`."""
    if record.get("verdict") not in ("equivalent", "unverified") or record.get("static") or record.get("time_budget_reached"):
        return record
    old_sql, new_sql, schema, old_dialect, new_dialect, _max, seed = args[:7]
    d = old_dialect or new_dialect
    if not (_listed_id_inputs(schema, (old_sql, new_sql), d, seed) or _spanned_columns(schema, (old_sql, new_sql), d)):
        return record
    token = _WIDE.set(True)
    try:
        wide = _check_equivalence_impl(*args[:11], False, require_coverage=False)
    except TimeBudgetExceeded:
        return record
    finally:
        _WIDE.reset(token)
    return wide if wide.get("verdict") == "different" else record


def _check_equivalence_unlimited(old_sql, new_sql, schema, old_dialect, new_dialect, max_inputs, seed, ordered,
                                 sample_rows, prove, constraints, planner, columns_by_name, require_coverage=False,
                                 literal_gate=False) -> dict:
    if require_coverage:
        # The gate trusts the input planner's predicate search; without it, a boundary the plain generator never
        # plants passes the gate as covered. So the gate always runs with the planner.
        planner = True
    clear_prepared()   # translations are cached for the length of one check only
    token = _COLUMNS_BY_NAME.set(bool(columns_by_name))
    try:
        record = _check_equivalence_impl(old_sql, new_sql, schema, old_dialect, new_dialect,
                                         max_inputs, seed, ordered, sample_rows, prove, constraints, planner,
                                         require_coverage=require_coverage)
    except TimeBudgetExceeded:   # the budget ran out outside the input loop (planning, the final analysis)
        record = {"format": PROOF_FORMAT, "old": {"sql": old_sql, "dialect": old_dialect, "sha256": _sha(old_sql)},
                  "new": {"sql": new_sql, "dialect": new_dialect, "sha256": _sha(new_sql)}, "schema": schema,
                  "seed": seed, "max_inputs": max_inputs, "ordered": ordered, "prove": prove, "versions": _versions(),
                  "verdict": "unverified", "time_budget_reached": True,
                  "detail": "time budget reached before the check finished; this is NOT evidence of equivalence. Raise "
                            "--time-budget, lower --max-cases, or check the query on a smaller upstream (--shared-lineage)"}
    finally:
        _COLUMNS_BY_NAME.reset(token)
    if columns_by_name:
        record["columns_by_name"] = True
    _apply_never_runs_gate(record)
    _apply_statement_gate(record, old_sql, new_sql, old_dialect, new_dialect)
    if literal_gate:
        record["gated"] = True   # replay_proof re-runs with the same gates
        _apply_literal_gate(record, old_sql, new_sql, old_dialect or new_dialect)
        _apply_evidence_gate(record, old_sql, new_sql, old_dialect or new_dialect, new_dialect or old_dialect)
        _apply_precision_gate(record, old_sql, new_sql, old_dialect or new_dialect, new_dialect or old_dialect)
        from fixwitness import pgrun
        a, b = old_sql, new_sql
        if not pgrun.is_local():   # run its mutants on the names the inputs are loaded under, as the check itself does:
            a = sanitize_refs(old_sql, schema, old_dialect)   # a db.schema.table name fails on every input, and a mutant
            b = sanitize_refs(new_sql, schema, new_dialect)   # that never runs tests nothing, so the gate said nothing
        _apply_sensitivity_gate(record, a, b, old_dialect, new_dialect)
        _apply_shape_gate(record, old_sql, new_sql, old_dialect, new_dialect, constraints)   # last: a gate above may name a closer reason
    token = _COLUMNS_BY_NAME.set(bool(columns_by_name))
    try:
        found = _look_wider(record, (old_sql, new_sql, schema, old_dialect, new_dialect, max_inputs, seed, ordered,
                                     sample_rows, prove, constraints, planner))
    finally:
        _COLUMNS_BY_NAME.reset(token)
    if found is not record:
        if columns_by_name:
            found["columns_by_name"] = True
        if literal_gate:
            found["gated"] = True
        _apply_statement_gate(found, old_sql, new_sql, old_dialect, new_dialect)
    return found


def _apply_never_runs_gate(record: dict) -> None:
    """No `equivalent` when both queries failed on some input because of the query text itself (see
    _fails_whatever_the_data). Every row that reaches that expression fails on both sides, so the inputs that did run are
    the ones that never reached it: empty tables, rows filtered out before it. Usual cause: a construct translated to
    DuckDB in a way that cannot run. Both sides failing on a value of the rows stays what it was, no difference."""
    if record.get("verdict") != "equivalent" or not record.get("never_runs"):
        return
    f = record["never_runs"]
    record["verdict"] = "unverified"
    record["detail"] = (f"no difference on {record.get('inputs_run')} generated inputs, but both queries failed on "
                        f"{record.get('inputs_both_failed')} of them and the {f['query']} query's error comes from its own "
                        f"text, not from the data ({f['error'].splitlines()[0][:200]}): the part that fails never ran, so a "
                        "difference there could not show; this is NOT evidence of equivalence")


def _apply_statement_gate(record: dict, old_sql: str, new_sql: str, old_dialect: str | None, new_dialect: str | None) -> None:
    """No `equivalent` when a file holds more than one statement and the statements before the last one differ: only the
    last statement's result is compared, so an added DELETE, UPDATE or CREATE before it was never checked."""
    if record.get("verdict") != "equivalent":
        return

    def lead(sql, d):
        import sqlglot
        try:
            trees = [t for t in sqlglot.parse(sql, read=d) if t is not None]
        except Exception:
            return None
        return [t.sql() for t in trees[:-1]]

    a, b = lead(old_sql, old_dialect or new_dialect), lead(new_sql, new_dialect or old_dialect)
    if a is None or b is None or a == b:
        return
    record["verdict"] = "unverified"
    record["detail"] = (f"no difference in the last statement on {record.get('inputs_run')} generated inputs, but the "
                        f"statements before it differ ({len(a)} in the old file, {len(b)} in the new one) and only the last "
                        "statement's result is compared; this is NOT evidence of equivalence")
    record["statement_gate"] = {"version": 1, "old": a[:5], "new": b[:5]}


def _apply_evidence_gate(record: dict, old_sql: str, new_sql: str, dialect: str | None,
                         new_dialect: str | None = None) -> None:
    """No `equivalent` when the inputs could not have shown the change: no input gave either query a single row, or the
    PARTITION BY columns changed and no input told the two apart."""
    if record.get("verdict") != "equivalent" or record.get("static"):
        return
    if record.get("inputs_run") and record.get("inputs_with_rows") == 0:
        record["verdict"] = "unverified"
        record["detail"] = (f"no difference on {record.get('inputs_run')} generated inputs, but neither query returned a row "
                            "on any input that had rows (a filter or cast no generated row passes), so this is NOT evidence "
                            "of equivalence")
        record["evidence_gate"] = {"version": 1, "no_rows": True}
        return
    old, new = _partition_sets(old_sql, dialect), _partition_sets(new_sql, new_dialect or dialect)
    if old and new and old != new:
        show = lambda sets: "; ".join(", ".join(sorted(x)) or "(none)" for x in sorted(sets, key=sorted))
        record["verdict"] = "unverified"
        record["detail"] = (f"no difference on {record.get('inputs_run')} generated inputs, but PARTITION BY changed "
                            f"({show(old)} -> {show(new)}), which changes results on real data unless the columns determine "
                            "each other; this is NOT evidence of equivalence")
        record["evidence_gate"] = {"version": 1, "partition_changed": True}


def _apply_precision_gate(record: dict, old_sql: str, new_sql: str, dialect: str | None,
                          new_dialect: str | None = None) -> None:
    """No `equivalent` while a numeric CAST changed its precision, scale or strictness: the generated numbers rarely carry
    enough digits (or a non-terminating average) to show it (mimic-code 332f0aa1 TRY_CAST(AVG(..) AS DECIMAL) ->
    CAST(.. AS DECIMAL(38,9)) was PASS on 279 inputs)."""
    if record.get("verdict") != "equivalent" or record.get("static"):
        return
    try:
        import sqlglot
        from sqlglot import exp

        def whole(e) -> bool:
            """A count, or a sum of whole-number constants: casting it to a whole-number type cannot change it."""
            if isinstance(e, (exp.Count, exp.Sum)):
                return isinstance(e, exp.Count) or whole(e.this)
            if isinstance(e, exp.Case):
                branches = [i.args.get("true") for i in e.args.get("ifs") or []] + [e.args.get("default")]
                return all(b is None or isinstance(b, exp.Null) or whole(b) for b in branches)
            return isinstance(e, exp.Literal) and not e.is_string and e.this.isdigit()

        def casts(sql, d):   # each query read in its own dialect: BigQuery div(a, b) read as Postgres is a CAST
            tree = sqlglot.parse_one(sql.strip().rstrip(";"), read=d)
            out = []
            for n in tree.find_all(exp.Cast, exp.TryCast):
                to = n.args.get("to")
                if to is not None and to.is_type(*exp.DataType.NUMERIC_TYPES) \
                        and not (to.is_type(*exp.DataType.INTEGER_TYPES) and whole(n.this)):
                    out.append((type(n).__name__, to.sql()))
            return sorted(out)

        a, b = casts(old_sql, dialect), casts(new_sql, new_dialect or dialect)
    except Exception:
        return
    if a != b:
        record["verdict"] = "unverified"
        record["detail"] = (f"no difference on {record.get('inputs_run')} generated inputs, but a numeric CAST changed its "
                            f"type or strictness ({a} -> {b}) and a difference shows only on values with enough digits; "
                            "this is NOT evidence of equivalence")
        record["precision_gate"] = {"version": 1, "old": a, "new": b}



def _apply_sensitivity_gate(record: dict, old_sql: str, new_sql: str, old_dialect: str | None, new_dialect: str | None) -> None:
    """No `equivalent` while a changed literal or condition is one no generated input could tell apart (see sensitivity.py)."""
    if record.get("verdict") != "equivalent" or record.get("static"):
        return
    last = _LAST_INPUTS.get()
    if not last or old_dialect != new_dialect and old_dialect and new_dialect:
        return
    inputs, schema, ordered = last
    from fixwitness import sensitivity
    dialect = old_dialect or new_dialect
    blind = sensitivity.blind_parts(old_sql, new_sql, schema, dialect, inputs, _run,
                                    lambda a, b: compare(a, b, ordered), _coming)
    if blind:
        record["verdict"] = "unverified"
        record["detail"] = (f"no difference on {record.get('inputs_run')} generated inputs, but no input could tell apart the "
                            f"changed part ({'; '.join(blind[:3])}): changing it there changes no output, so a difference "
                            "could not show; this is NOT evidence of equivalence")
        record["sensitivity_gate"] = {"version": 1, "blind": blind}


def _tautology_gap(gap: dict, dialect: str | None) -> bool:
    """A gap on a term that can never be false by construction (`x IS NOT NULL OR x IS NULL`): not evidence of an unexercised change."""
    from fixwitness import coverage
    where = str(gap.get("where", ""))
    m = re.search(r"query, (?:WHERE|HAVING|QUALIFY|ON|JOIN|CASE\w*|\w+) (.*)$", where)
    if not m:
        return False
    try:
        import sqlglot
        return coverage._is_tautology(sqlglot.parse_one(m.group(1), read=dialect))
    except Exception:
        return False


def _dead_case_gap(gap: dict, old_sql: str, new_sql: str, dialect: str | None) -> bool:
    """A gap on the condition of a CASE whose every branch and ELSE give the same expression
    (`case when extract(hour from ts) >= 0 then d else d end`): no row can make it change the output."""
    where = str(gap.get("where", ""))
    m = re.search(r"^(old|new) query, CASE\w* (.*)$", where)
    if not m:
        return False
    try:
        import sqlglot
        from sqlglot import exp
        tree = sqlglot.parse_one((old_sql if m.group(1) == "old" else new_sql).strip().rstrip(";"), read=dialect)
        for case in tree.find_all(exp.Case):
            outs = [i.args.get("true") for i in case.args.get("ifs") or []] + [case.args.get("default")]
            if all(o is not None for o in outs) and len({o.sql() for o in outs}) == 1 \
                    and any(i.this.sql() == m.group(2) for i in case.args.get("ifs") or []):
                return True
    except Exception:
        return False
    return False


def _apply_literal_gate(record: dict, old_sql: str, new_sql: str, dialect: str | None) -> None:
    """No `equivalent` while a changed condition was not exercised: it was never true, never false (or filtered nothing among the
    rows past the other WHERE terms), saw no row, or a new QUALIFY removed no row. A difference in such a part could not have shown.
    Narrower than require_coverage, which also blocks changes the coverage report does not measure."""
    if record.get("verdict") != "equivalent" or record.get("static"):
        return
    hit = [g for g in ((record.get("coverage") or {}).get("gaps") or []) if g.get("reason") and not _tautology_gap(g, dialect)
           and not _dead_case_gap(g, old_sql, new_sql, dialect)]
    if not hit:
        return
    record["verdict"] = "unverified"
    head = "; ".join(f"{g['where']}: {g['reason']}" for g in hit[:3])
    record["detail"] = (f"no difference on {record.get('inputs_run')} generated inputs, but a changed condition was not exercised "
                        f"(never true, never false, no row reached it, it removed nothing, or it could not be measured), so a difference "
                        f"there could not show: "
                        f"{head}; this is NOT evidence of equivalence")
    record["literal_gate"] = {"version": 2, "gaps": hit}


def _apply_shape_gate(record: dict, old_sql: str, new_sql: str, old_dialect: str | None, new_dialect: str | None,
                      constraints: dict | None = None) -> None:
    """No `equivalent` unless the parts that merge, pick or multiply rows match once CTEs are written out (coverage.shape).
    Generated inputs can miss the rows that tell two such queries apart."""
    if record.get("verdict") != "equivalent" or record.get("static"):
        return
    if old_sql.split() == new_sql.split() and old_dialect == new_dialect:
        return
    import sqlglot
    from fixwitness import coverage
    try:
        old, new = (coverage.shape(sqlglot.parse(q.strip().rstrip(";"), read=d), constraints)
                    for q, d in ((old_sql, old_dialect), (new_sql, new_dialect)))
        changed = sorted({part for part, _ in (old - new) + (new - old)})
    except Exception as exc:
        changed = [f"query structure could not be read ({type(exc).__name__})"]
    if not changed:
        return
    record["verdict"] = "unverified"
    record["detail"] = (f"no difference on {record.get('inputs_run')} generated inputs, but these are not the same in the two "
                        f"queries: {', '.join(changed)}; generated inputs can miss the rows that would show it, so this is NOT "
                        f"evidence of equivalence")
    record["shape_gate"] = {"version": 1, "changed": changed}


def _apply_coverage_gate(record: dict, old_sql: str, new_sql: str, schema: dict[str, dict[str, str]],
                         old_dialect: str | None, new_dialect: str | None, inputs: list,
                         coverage: dict | None, ran: int, constraints: dict | None = None) -> None:
    from fixwitness import covgate, nativeengine, pgrun
    native = nativeengine.current() is not None or all((not d or d.lower() == "duckdb" or pgrun.active(d)) for d in (old_dialect, new_dialect))
    b = covgate.blockers(old_sql, new_sql, schema, old_dialect, new_dialect, inputs, coverage,
                         native=native, constraints=constraints)
    record["coverage_gate"] = {"version": 1, "blockers": b}
    if b:
        record["verdict"] = "unverified"
        head = "; ".join(f"{x['where']}: {x['reason']}" for x in b[:5])
        more = "; ..." if len(b) > 5 else ""
        record["detail"] = (
            f"no difference on {ran} generated inputs, but {len(b)} changed part(s) were not exercised "
            f"or cannot be checked on this engine: {head}{more}; this is NOT evidence of equivalence"
        )


def _check_equivalence_impl(old_sql: str, new_sql: str, schema: dict[str, dict[str, str]], old_dialect: str | None = None,
                            new_dialect: str | None = None, max_inputs: int = 200, seed: int = 1337,
                            ordered: bool = False,
                            sample_rows: dict[str, list[dict]] | None = None, prove: bool = True,
                            constraints: dict[str, dict] | None = None, planner: bool = False,
                            require_coverage: bool = False) -> dict:
    """Inner implementation of check_equivalence."""
    record = {"format": PROOF_FORMAT, "old": {"sql": old_sql, "dialect": old_dialect, "sha256": _sha(old_sql)},
              "new": {"sql": new_sql, "dialect": new_dialect, "sha256": _sha(new_sql)},
              "schema": schema, "seed": seed, "max_inputs": max_inputs, "ordered": ordered, "prove": prove, "versions": _versions()}
    if planner:
        record["planner"] = {"version": 0, "mechanisms": []}
    if sample_rows:
        sample_rows = coerce_sample_rows(sample_rows, schema)
        record["sample_rows"] = sample_rows
    constraints = {t: c for t, c in (constraints or {}).items() if t in schema} or None
    if constraints:
        record["constraints"] = constraints
    # schema-qualified names (a.orders, db.sch.orders) are rewritten to the schema's names; the record keeps the user's text
    from fixwitness import nativeengine, pgrun
    engine = nativeengine.current()
    if engine is None and not pgrun.is_local():   # on the throwaway Postgres the tables are created under their own names
        old_sql = sanitize_refs(old_sql, schema, old_dialect)
        new_sql = sanitize_refs(new_sql, schema, new_dialect)
    numbering = _unordered_numbering(old_sql, old_dialect) or _unordered_numbering(new_sql, new_dialect)
    arbitrary = 0
    ran = both_failed = with_rows = 0
    notes: list[str] = []
    record["notes"] = notes  # semantics modelled or not modelled (see fixwitness.semantics)
    from fixwitness.transfer import transfer_notes
    for d in dict.fromkeys(x for x in (old_dialect, new_dialect) if x and engine is None):   # an engine runs it as written
        texts = [t for t, td in ((old_sql, old_dialect), (new_sql, new_dialect)) if td == d]
        notes.extend(n for n in transfer_notes(texts, d) if n not in notes)
    from fixwitness.guard import translation_drops
    from fixwitness import pgrun
    drops = [f"{side} query: {d}" for side, q, dl in (("old", old_sql, old_dialect), ("new", new_sql, new_dialect))
             if engine is None and not pgrun.active(dl)   # run as written on Postgres: nothing is translated, so nothing can be dropped
             for d in translation_drops(q, dl, "duckdb")]
    record["translation_dropped"] = drops   # if sqlglot lost something, a proof about the translated text proves nothing
    proof = None
    same_top_order = _top_level_order_sig(old_sql, old_dialect) == _top_level_order_sig(new_sql, new_dialect)
    # Static equivalence proof may ignore ORDER BY; when top-level ORDER BY differs, run sampling for order check.
    if prove and not drops and (ordered or same_top_order):
        from fixwitness.sqlprove import prove as _prove
        proof = _prove(old_sql, new_sql, old_dialect, new_dialect, ordered)
    if proof and all(_run(q, d, schema, _typical(schema, random.Random(seed)))[0] == "ok"
                     for q, d in ((old_sql, old_dialect), (new_sql, new_dialect))):  # both must run on the schema
        rules = ", ".join(proof["rules"]) or "none"
        record.update(verdict="equivalent", inputs_run=0, static=True, inputs_digest=None, proof=proof,
                      detail=f"proved equivalent (stage: {proof['stage']}; rules used: {rules}); no inputs needed")
        try:
            from fixwitness.coverage import coverage_gaps
            record["coverage"] = coverage_gaps(old_sql, new_sql, schema, old_dialect, new_dialect, [])
        except Exception as exc:
            record["coverage"] = {"changed": 0, "gaps": [], "not_analysed": [f"coverage report failed: {type(exc).__name__}: {exc}"]}
        return record
    keys = join_key_classes(schema, old_sql, new_sql, dialect=old_dialect or new_dialect)
    specs = None
    if planner and constraints:
        from fixwitness.planner import specs_from
        specs = specs_from(schema, constraints)
        record["planner"]["legal_base"] = True
    pr: dict = {}
    pdr: dict = {}
    inputs = generate_inputs(schema, seed, max_inputs, harvest_dates(old_sql, new_sql),
                             harvest_strings(old_sql, new_sql, dialect=old_dialect or new_dialect), keys, sample_rows,
                             harvest_bounds(old_sql, new_sql, dialect=old_dialect or new_dialect),
                             harvest_agg_thresholds(old_sql, new_sql, dialect=old_dialect or new_dialect),
                             witness_sqls=(old_sql, new_sql), witness_dialect=old_dialect or new_dialect,
                             specs=specs, planner=planner, plant_report=pr, pdiff_report=pdr)
    gen_schema = _castable_schema(schema, old_sql, new_sql, old_dialect or new_dialect, new_dialect or old_dialect)
    if gen_schema != schema:   # extra inputs on top: the declared-type ones stay, bad values included
        typed = generate_inputs(gen_schema, seed, max(max_inputs // 2, 20), harvest_dates(old_sql, new_sql),
                                harvest_strings(old_sql, new_sql, dialect=old_dialect or new_dialect), keys, sample_rows,
                                harvest_bounds(old_sql, new_sql, dialect=old_dialect or new_dialect),
                                harvest_agg_thresholds(old_sql, new_sql, dialect=old_dialect or new_dialect),
                                witness_sqls=(old_sql, new_sql), witness_dialect=old_dialect or new_dialect)
        seen = {json.dumps(i.tables, sort_keys=True, default=str) for i in inputs}
        inputs = inputs + [i for i in typed if json.dumps(i.tables, sort_keys=True, default=str) not in seen]
    if planner:
        from fixwitness.planner import budget_select
        record.setdefault("planner", {})["plant"] = {
            "targets": pr.get("targets", 0),
            "inputs": pr.get("inputs", 0),
            "unplanted": [list(u) for u in pr.get("unplanted", [])],
        }
        record["planner"]["pdiff"] = {k: v for k, v in pdr.items()}
        # the planner may add up to 60 inputs above the legacy budget, so what it adds never pushes out an input main would run
        between = [i for i in inputs if i.label.endswith("(between literals)")]
        inputs, rep = budget_select(inputs, max_inputs + 60)
        # few and decisive (`amt > 10` vs `amt >= 10.01` differ only between them): the budget never drops them
        kept = {i.label for i in inputs}
        inputs += [i for i in between if i.label not in kept]
        record.setdefault("planner", {})["budget"] = rep
    inputs += _null_param_inputs(inputs, (old_sql, new_sql), old_dialect or new_dialect)
    inputs += _twin_inputs(inputs, schema, (old_sql, new_sql), old_dialect or new_dialect)
    if _WIDE.get():   # the second look: these inputs alone, see _look_wider
        d = old_dialect or new_dialect
        listed = _listed_id_inputs(schema, (old_sql, new_sql), d, seed)
        inputs = listed + _spread_date_inputs(inputs[:40] + listed, schema, _spanned_columns(schema, (old_sql, new_sql), d))
    if engine is not None:
        inputs += engine.extra_inputs(inputs, schema)
        engine.expect(inputs, schema)
    elif require_coverage:
        # values that move together (`a >= b + 0.3`): the generator varies one column at a time
        from fixwitness.mixinputs import mixed_inputs
        inputs += mixed_inputs(inputs, schema, (old_sql, new_sql), old_dialect or new_dialect)
    if engine is None and pgrun.is_local():
        pgrun.fit_declared(inputs, schema)
    illegal: list = []
    if constraints:
        from fixwitness.constraints import split_inputs
        inputs, illegal, repaired = split_inputs(inputs, schema, constraints, Input)
        from fixwitness.constraints import breaks
        literals = harvest_strings(old_sql, new_sql, dialect=old_dialect or new_dialect)
        inputs += [i for i in _keyed_inputs(schema, keys, constraints, seed, literals, f"{old_sql} {new_sql}")
                   if not breaks(i.tables, constraints)]
        record["constraint_inputs"] = {"legal": len(inputs), "illegal": len(illegal), "repaired_into_legal": repaired}
        if planner:
            record.setdefault("planner", {})["illegal_catches"] = sum(
                1 for inp, _ in illegal[:200]
                if compare(_run(old_sql, old_dialect, schema, inp.tables),
                           _run(new_sql, new_dialect, schema, inp.tables), ordered)
            )
    record["inputs_digest"] = _sha(json.dumps([[i.label, i.tables] for i in inputs], sort_keys=True, default=str))
    first_error = ""
    data_errors: set = set()   # errors already judged to come from the rows (see _fails_whatever_the_data)
    order_candidate: dict | None = None
    unobserved_order_diff = False
    timed_out = False
    for inp in _coming(inputs, lambda i: i.tables, [(old_sql, old_dialect), (new_sql, new_dialect)], schema):
        left = budget_left()
        if ran >= 1 and left is not None and left <= 0:
            timed_out = True
            break
        try:
            o, n = _run(old_sql, old_dialect, schema, inp.tables, notes), _run(new_sql, new_dialect, schema, inp.tables, notes)
        except TimeBudgetExceeded:
            timed_out = True
            break
        for side, r in (("old", o), ("new", n)):
            if r[0] == "unreadable":
                record.update(verdict="error", detail=f"the {side} query could not be read or translated: {r[1]}")
                return record
            if r[0] == "error" and "Required module" in str(r[1]):
                # DuckDB needs an optional package (e.g. pytz for TIMESTAMPTZ) that is not installed: not a behaviour change
                record.update(verdict="error", inputs_run=ran, detail=f"the {side} query needs an optional DuckDB dependency that is "
                              f"not installed ({str(r[1]).splitlines()[0][:160]}); install it and run again")
                return record
        if ran == 0 and (o[0] == "error") != (n[0] == "error"):  # fails even on ordinary rows: invalid, not a behaviour change
            side, r = ("old", o) if o[0] == "error" else ("new", n)
            record.update(verdict="error", inputs_run=1, detail=f"the {side} query fails on ordinary rows: {r[1]}")
            return record
        ran += 1
        # a row from empty tables alone (COUNT(*), a constant branch) shows nothing about what the query does with data
        if (not schema or any(inp.tables.values())) and any(r[0] == "ok" and getattr(r[1], "rows", True) for r in (o, n)):
            with_rows += 1
        if o[0] == "error" and n[0] == "error":
            both_failed += 1
            first_error = first_error or o[1]
            if "never_runs" not in record:
                for side, r, q, d in (("old", o, old_sql, old_dialect), ("new", n, new_sql, new_dialect)):
                    if (side, r[1]) in data_errors:
                        continue
                    judged = _fails_whatever_the_data(r[1], q, d, schema, inp.tables)
                    if judged:
                        record["never_runs"] = {"query": side, "error": r[1]}
                        break
                    if judged is False:   # the same message on a later input has the same answer
                        data_errors.add((side, r[1]))
        why = compare(o, n, ordered)
        if why and numbering and (_depends_on_row_order(old_sql, old_dialect, schema, inp.tables)
                                  or _depends_on_row_order(new_sql, new_dialect, schema, inp.tables)
                                  or _same_but_for_numbers(o, n, (old_sql, new_sql), (old_dialect, new_dialect))):
            arbitrary += 1   # the engine chose which row got which number, so this difference is not evidence
            why = None
        if why:
            with time_budget(None):   # a divergence is found: shrinking it is bounded by its own step budget
                small = _shrink(schema, inp.tables, old_sql, new_sql, old_dialect, new_dialect, ordered)
                if numbering and (_depends_on_row_order(old_sql, old_dialect, schema, small)
                                  or _depends_on_row_order(new_sql, new_dialect, schema, small)):
                    small = inp.tables   # shrinking reached rows the engine may number either way
                so, sn = _run(old_sql, old_dialect, schema, small), _run(new_sql, new_dialect, schema, small)
            why = compare(so, sn, ordered) or why
            record.update(verdict="different", inputs_run=ran, detail=why,
                          counterexample={"label": inp.label,
                                          "tables": {t: _csv(schema[t], r).decode() for t, r in small.items()},
                                          "old_result": so[1] if isinstance(so[1], str) else _table_csv(so[1]),
                                          "new_result": sn[1] if isinstance(sn[1], str) else _table_csv(sn[1]),
                                          "why": why})
            if planner:
                try:
                    from fixwitness.coverage import coverage_gaps
                    record.setdefault("planner", {})["unresolved"] = coverage_gaps(
                        old_sql, new_sql, schema, old_dialect, new_dialect, inputs[:ran])["gaps"] + \
                        [dict(u, source="pdiff") for u in pdr.get("unresolved", [])]
                except Exception:
                    record.setdefault("planner", {})["unresolved"] = [dict(u, source="pdiff") for u in pdr.get("unresolved", [])]
            return record
        if not ordered and o[0] == "ok" and n[0] == "ok" and order_candidate is None:
            from fixwitness.equiv.types import normalize_table
            if normalize_table(o[1]).rows != normalize_table(n[1]).rows:
                if _has_strict_total_order(old_sql, old_dialect, o[1]) and _has_strict_total_order(new_sql, new_dialect, n[1]):
                    small = _shrink_order(schema, inp.tables, old_sql, new_sql, old_dialect, new_dialect)
                    so = _run(old_sql, old_dialect, schema, small)
                    sn = _run(new_sql, new_dialect, schema, small)
                    if (so[0] == "ok" and sn[0] == "ok" and compare(so, sn, False) is None
                            and normalize_table(so[1]).rows != normalize_table(sn[1]).rows
                            and _has_strict_total_order(old_sql, old_dialect, so[1])
                            and _has_strict_total_order(new_sql, new_dialect, sn[1])):
                        order_candidate = {"label": inp.label,
                                           "tables": {t: _csv(schema[t], r).decode() for t, r in small.items()},
                                           "old_result": _table_csv(so[1]),
                                           "new_result": _table_csv(sn[1]),
                                           "why": "same rows, different row order"}
                else:
                    unobserved_order_diff = True
    if timed_out:
        record.update(verdict="unverified", inputs_run=ran, inputs_both_failed=both_failed, time_budget_reached=True,
                      detail=f"time budget reached: ran {ran} of {len(inputs)} generated inputs, no difference on those; "
                             "this is NOT evidence of equivalence. The inputs make the query slow (a join that fans out, "
                             "a large generated table): raise --time-budget, lower --max-cases, or check the query on a "
                             "smaller upstream (--shared-lineage)")
        return record
    if constraints and illegal and both_failed != ran and not drops:
        found = _illegal_track(old_sql, new_sql, old_dialect, new_dialect, schema, constraints, illegal, ordered)
        if found is not None:
            record.update(found, inputs_run=ran)
            if found["verdict"] == "illegal_input" and ran - both_failed >= MIN_LEGAL_INPUTS:
                _pass_with_caveat(record, ran, both_failed)   # legal search is large enough to trust: PASS, with the caveat
            if require_coverage and record.get("verdict") == "equivalent":
                _apply_coverage_gate(record, old_sql, new_sql, schema, old_dialect, new_dialect,
                                     inputs[:ran], None, ran, constraints=constraints)
            return record
    if both_failed == ran:
        record.update(verdict="error", inputs_run=ran, detail="both queries failed on every generated input "
                      f"(first error: {first_error}). Usual causes: a table or column missing from the schema, "
                      "or SQL of another dialect (pass --dialect NAME)")
    elif arbitrary:
        record.update(verdict="unverified", inputs_run=ran, inputs_both_failed=both_failed,
                      detail=f"cannot decide: results differed on {arbitrary} of {ran} generated inputs only where a window "
                             "numbers rows with no real ORDER BY (ORDER BY 1 there is a constant), so the engine picks "
                             "which row comes first. Order by columns that identify a row; this is NOT evidence of "
                             "equivalence")
    elif drops:  # sqlglot lost something: "no difference" would only describe the translated queries
        record.update(verdict="unverified", inputs_run=ran, inputs_both_failed=both_failed,
                      detail=f"no difference on {ran} generated inputs, but the translation to DuckDB may have dropped "
                             "part of a query, so this is NOT evidence of equivalence: " + "; ".join(drops))
    elif any(n.startswith("integer division not modelled:") for n in notes) and not record.get("static"):
        note = next(n for n in notes if n.startswith("integer division not modelled:"))
        record.update(verdict="unverified", inputs_run=ran, inputs_both_failed=both_failed,
                      detail=f"no difference on {ran} generated inputs, but {note}; this is NOT evidence of equivalence")
    else:
        detail = f"no difference on {ran} generated inputs"
        if order_candidate is not None:
            record["order_divergence"] = order_candidate
            detail = f"same rows on {ran} generated inputs, but row order differs ({order_candidate['label']})"
        elif unobserved_order_diff or _order_by_differs_without_total_order(old_sql, old_dialect, new_sql, new_dialect):
            note = "order not defined by the query"
            if note not in notes:
                notes.append(note)
        record.update(verdict="equivalent", inputs_run=ran, inputs_both_failed=both_failed,
                      inputs_with_rows=with_rows, detail=detail)
        _LAST_INPUTS.set((inputs[:ran], schema, ordered))
        if _WIDE.get():
            return record   # the second look only asks whether any input differs
        try:
            from fixwitness.coverage import coverage_gaps
            record["coverage"] = coverage_gaps(old_sql, new_sql, schema, old_dialect, new_dialect, inputs)
        except Exception as exc:  # the report is advice; it must never break the verdict
            why = f"coverage report failed: {type(exc).__name__}: {exc}"
            differs = old_sql.split() != new_sql.split()
            record["coverage"] = {"changed": int(differs), "not_analysed": [why], "gaps": [
                {"where": "the changed query", "reason": f"could not be measured ({why[:200]})", "rows": 0, "true": 0,
                 "false": 0}] if differs else []}
        if planner:
            try:
                from fixwitness.coverage import coverage_gaps
                record.setdefault("planner", {})["unresolved"] = coverage_gaps(
                    old_sql, new_sql, schema, old_dialect, new_dialect, inputs[:ran])["gaps"] + \
                    [dict(u, source="pdiff") for u in pdr.get("unresolved", [])]
            except Exception:
                record.setdefault("planner", {})["unresolved"] = [dict(u, source="pdiff") for u in pdr.get("unresolved", [])]
        if require_coverage:
            _apply_coverage_gate(record, old_sql, new_sql, schema, old_dialect, new_dialect,
                                 inputs[:ran], record.get("coverage"), ran, constraints=constraints)
    return record


MIN_LEGAL_INPUTS = 20   # fewer legal inputs actually run than this and the legal search is too small to trust a PASS


def _pass_with_caveat(record: dict, ran: int, both_failed: int) -> None:
    """The queries agree on every legal input and differ only where a declared constraint is broken: PASS (exit 0) with a
    visible caveat. `assumed_constraints` names what the PASS relies on; the illegal counterexample stays in the record
    (and is replayed). ILLEGAL_INPUT stays only when no legal input ran or the legal search was too small."""
    ce = record["illegal_counterexample"]
    broke = ce.get("breaks", [])
    legal_run = ran - both_failed
    record["assumed_constraints"] = list(broke)
    record["caveat"] = (f"equivalent on all legal inputs ({legal_run} run); differs only if a declared constraint is violated "
                        f"({'; '.join(broke)}), which the schema declares impossible")
    record["verdict"] = "equivalent"
    record["detail"] = f"no difference on {legal_run} legal generated inputs; {record['caveat']}"
    record["inputs_both_failed"] = both_failed


def _illegal_track(old_sql, new_sql, od, nd, schema, constraints, illegal, ordered) -> dict | None:
    """Run the inputs that break a declared constraint. None when nothing differs on them. A divergence that survives
    shrinking only with the constraint broken gives `illegal_input` (the smallest input and what it breaks are shown);
    one that shrinks to a legal input is a real `different`."""
    from fixwitness.constraints import breaks
    for inp, why in _coming(illegal, lambda pair: pair[0].tables, [(old_sql, od), (new_sql, nd)], schema):
        o, n = _run(old_sql, od, schema, inp.tables), _run(new_sql, nd, schema, inp.tables)
        reason = compare(o, n, ordered)
        if not reason:
            continue
        small = _shrink(schema, inp.tables, old_sql, new_sql, od, nd, ordered)
        so, sn = _run(old_sql, od, schema, small), _run(new_sql, nd, schema, small)
        reason = compare(so, sn, ordered) or reason
        broke = breaks(small, constraints)
        ce = {"label": inp.label, "tables": {t: _csv(schema[t], r).decode() for t, r in small.items()},
              "old_result": so[1] if isinstance(so[1], str) else _table_csv(so[1]),
              "new_result": sn[1] if isinstance(sn[1], str) else _table_csv(sn[1]), "why": reason}
        if not broke:
            return {"verdict": "different", "detail": reason, "counterexample": ce}
        ce["breaks"] = broke
        return {"verdict": "illegal_input",
                "detail": f"{reason}; but only on input that breaks a declared constraint ({'; '.join(broke)}); "
                          "no legal input differed. Check the constraint is enforced in the real table",
                "illegal_counterexample": ce}
    return None


def replay_proof(record: dict) -> tuple[bool, str]:
    """Re-run a saved record. True when it reproduces: same verdict, and for `different` the same counterexample."""
    if record.get("format") != PROOF_FORMAT:
        return False, f"not a {PROOF_FORMAT} record"
    for side in ("old", "new"):
        if _sha(record[side]["sql"]) != record[side]["sha256"]:
            return False, f"the {side} SQL in the record does not match its hash"
    again = check_equivalence(record["old"]["sql"], record["new"]["sql"], record["schema"], record["old"]["dialect"],
                              record["new"]["dialect"], record["max_inputs"], record["seed"], record["ordered"],
                              record.get("sample_rows"), record.get("prove", True), record.get("constraints"),
                              planner=bool(record.get("planner")),
                              columns_by_name=bool(record.get("columns_by_name", False)),
                              literal_gate=bool(record.get("gated")))
    if again["verdict"] != record["verdict"]:
        return False, f"verdict changed: was {record['verdict']}, now {again['verdict']}"
    if again.get("inputs_digest") != record.get("inputs_digest"):
        return False, "the generated inputs changed (generator version differs); the verdict still matches"
    if record["verdict"] == "different" and again["counterexample"] != record["counterexample"]:
        return False, "same verdict, but the counterexample differs"
    if record.get("illegal_counterexample") != again.get("illegal_counterexample"):
        return False, "same verdict, but the illegal-input counterexample differs"
    if record.get("assumed_constraints") != again.get("assumed_constraints"):
        return False, "same verdict, but the assumed constraints differ"
    if record.get("order_divergence") != again.get("order_divergence"):
        return False, "same multiset verdict, but the order_divergence witness differs"
    if record.get("order_divergence"):
        return True, f"reproduces: ORDER_DIVERGENCE ({record.get('detail', '')})"
    return True, f"reproduces: {record['verdict']} ({record.get('detail', '')})"


def render(record: dict) -> str:
    v = record["verdict"]
    lines = [f"fixwitness sql-equiv: {v.upper()} - {record.get('detail', '')}"]
    if v == "different":
        ce = record["counterexample"]
        lines.append(f"smallest input found ({ce['label']}):")
        for t, text in ce["tables"].items():
            lines.append(f"  table {t}:\n" + "\n".join("    " + l for l in text.strip().splitlines()))
        lines.append("  old result:\n" + "\n".join("    " + l for l in ce["old_result"].strip().splitlines()))
        lines.append("  new result:\n" + "\n".join("    " + l for l in ce["new_result"].strip().splitlines()))
    elif v == "illegal_input":
        ce = record["illegal_counterexample"]
        lines.append(f"NOT a pass and not a plain failure: the queries differ only on input that breaks the declared constraints "
                     f"({'; '.join(ce['breaks'])}). Smallest such input ({ce['label']}):")
        for t, text in ce["tables"].items():
            lines.append(f"  table {t}:\n" + "\n".join("    " + l for l in text.strip().splitlines()))
        lines.append("  old result:\n" + "\n".join("    " + l for l in ce["old_result"].strip().splitlines()))
        lines.append("  new result:\n" + "\n".join("    " + l for l in ce["new_result"].strip().splitlines()))
        ci = record.get("constraint_inputs") or {}
        lines.append(f"Legal inputs run: {record.get('inputs_run', 0)} (no difference). If the table does not really enforce these "
                     f"constraints, treat this as a failure ({ci.get('illegal', 0)} generated inputs were illegal).")
    elif v == "unverified":
        lines.append("Rewrite the flagged construct, or run both queries on their real engine yourself, then check again.")
    elif v == "equivalent" and record.get("order_divergence"):
        ce = record["order_divergence"]
        lines.append(f"smallest input found ({ce['label']}):")
        for t, text in ce["tables"].items():
            lines.append(f"  table {t}:\n" + "\n".join("    " + l for l in text.strip().splitlines()))
        lines.append("  old result:\n" + "\n".join("    " + l for l in ce["old_result"].strip().splitlines()))
        lines.append("  new result:\n" + "\n".join("    " + l for l in ce["new_result"].strip().splitlines()))
    elif v == "equivalent":
        if record.get("caveat"):
            ce = record["illegal_counterexample"]
            lines.append(f"CAVEAT: {record['caveat']}. Smallest input that breaks it ({ce['label']}):")
            for t, text in ce["tables"].items():
                lines.append(f"  table {t}:\n" + "\n".join("    " + l for l in text.strip().splitlines()))
            lines.append("  old result:\n" + "\n".join("    " + l for l in ce["old_result"].strip().splitlines()))
            lines.append("  new result:\n" + "\n".join("    " + l for l in ce["new_result"].strip().splitlines()))
            lines.append("If the real table does not enforce these constraints, treat this as a failure.")
        if "coverage" in record:
            from fixwitness.coverage import render_gaps
            lines += render_gaps(record["coverage"])
        # the line counts coverage gaps only; PDIFF's own notes (source "pdiff", e.g. "no discriminating value")
        # stay in the record and do not claim a condition was never true or never false
        unresolved = [u for u in ((record.get("planner") or {}).get("unresolved") or [])
                      if not (isinstance(u, dict) and u.get("source") == "pdiff")]
        if unresolved:
            lines.append(f"unresolved: {len(unresolved)} changed condition(s) never true or never false on any generated input (see record)")
        if record.get("static"):
            lines.append("Proved, not sampled: the two queries reduce to the same statement, so they cannot differ on any input "
                         "(rules: " + (", ".join(record.get("proof", {}).get("rules", [])) or "parsing only") + ").")
        else:
            lines.append("This is evidence on generated inputs, not a formal proof; replay it with `fixwitness sql-equiv --replay`.")
    lines += ["note: " + n[len("dialect transfer: "):] for n in record.get("notes", []) if n.startswith("dialect transfer: ")]
    return "\n".join(lines)
