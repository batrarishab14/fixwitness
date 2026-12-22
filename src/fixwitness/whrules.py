"""Warehouse rules for Snowflake and BigQuery dbt projects (off by default: `dbt-impact --warehouse-rules`).

Without the flag, a Snowflake or BigQuery model is declined when its SQL has a construct whose DuckDB result may not
transfer to the warehouse (fixwitness.transfer and standalone.dialect_gate). For four of those reasons the flag
emulates the warehouse's own rule on DuckDB, or runs every way the warehouse may behave and judges only when they agree:

- NULL ordering of an ORDER BY with no NULLS FIRST/LAST (in a window, QUALIFY or LIMIT): every key gets the
  warehouse's own NULL position written out (standalone._null_order_variants with the dialect, as --null-order-runs).
- Ties in a window ORDER BY or QUALIFY: the warehouse may break a tie either way. Each check runs twice, once on the
  generated rows as generated and once with every table's rows reversed (DuckDB then breaks ties the other way).
  SAME needs both runs SAME, DIFFERS needs both runs DIFFERS; otherwise no verdict.
- Division by zero: an error on Snowflake and BigQuery, NULL or inf on DuckDB. Every divisor is guarded so that a
  zero divisor raises an error here too.
- BigQuery SUM over INT64: an overflow error on BigQuery, a wider integer on DuckDB. A SUM whose DuckDB result is a
  HUGEINT outside the INT64 range raises an error here too.

Any other gate reason still declines. A verdict is still from DuckDB, so the record keeps its transfer notes.
"""
from __future__ import annotations

import contextlib
import contextvars
import re

DIALECTS = ("snowflake", "bigquery")
_ACTIVE: contextvars.ContextVar[str | None] = contextvars.ContextVar("fixwitness_whrules", default=None)
_REVERSED: contextvars.ContextVar[bool] = contextvars.ContextVar("fixwitness_whrules_reversed", default=False)

QUALIFY_REASON = "QUALIFY: tie and NULL handling differ between warehouses"
_TRANSFER_KEYS = {
    "snowflake": ("division: a zero divisor",),
    "bigquery": ("division: a zero divisor", "SUM of integers: BigQuery raises an INT64 overflow"),
}
INT64_MIN, INT64_MAX = -9223372036854775808, 9223372036854775807


def applies(dialect: str | None) -> bool:
    return (dialect or "").lower() in DIALECTS


def liftable(reason: str, dialect: str) -> bool:
    """True when the flag emulates or double-runs what this gate reason is about."""
    from fixwitness.standalone import _NULL_ORDER_REASON
    from fixwitness.transfer import PREFIX
    if reason in (QUALIFY_REASON, _NULL_ORDER_REASON):
        return True
    if reason.startswith(PREFIX):
        body = reason[len(PREFIX):]
        if body.startswith(f"this verdict is from {dialect} SQL translated to DuckDB"):
            return True    # the head line; it lists no construct of its own
        return any(body.startswith(k) for k in _TRANSFER_KEYS.get(dialect, ()))
    return False


def tie_sensitive(texts: list, dialect: str) -> bool:
    """A window ORDER BY or a QUALIFY in either query: ties can be broken differently by the warehouse."""
    import sqlglot
    from sqlglot import exp
    for t in texts:
        try:
            tree = sqlglot.parse_one(t, read=dialect)
        except Exception:
            return True
        if tree.find(exp.Qualify) is not None:
            return True
        if any(w.args.get("order") is not None for w in tree.find_all(exp.Window)):
            return True
    return False


@contextlib.contextmanager
def emulating(dialect: str):
    tok = _ACTIVE.set(dialect.lower())
    try:
        yield
    finally:
        _ACTIVE.reset(tok)


@contextlib.contextmanager
def reversed_rows():
    tok = _REVERSED.set(True)
    try:
        yield
    finally:
        _REVERSED.reset(tok)


def rows_reversed() -> bool:
    return _REVERSED.get()


def rewrite(duckdb_sql: str) -> str:
    """The translated DuckDB query with the active warehouse's zero-divisor and (BigQuery) INT64 SUM rules."""
    d = _ACTIVE.get()
    if not d:
        return duckdb_sql
    import sqlglot
    from sqlglot import exp
    try:
        tree = sqlglot.parse_one(duckdb_sql, read="duckdb")
    except Exception:
        return duckdb_sql
    for div in list(tree.find_all(exp.Div)):
        den = div.expression
        if isinstance(den, exp.Literal) and not den.is_string and re.fullmatch(r"-?0*[1-9][0-9]*(\.[0-9]*)?|-?0*\.0*[1-9][0-9]*", den.name):
            continue   # a non-zero number can never be a zero divisor
        guard = exp.Case(ifs=[exp.If(this=exp.EQ(this=den.copy(), expression=exp.Literal.number(0)),
                                     true=exp.Anonymous(this="error", expressions=[exp.Literal.string("division by zero")]))],
                         default=den.copy())
        div.set("expression", exp.Paren(this=guard))
    if d == "bigquery":
        for node in list(tree.find_all(exp.Sum)):
            target = node.parent if isinstance(node.parent, exp.Window) else node
            val = target.copy()
            big = exp.Or(this=exp.GT(this=val.copy(), expression=exp.Literal.number(INT64_MAX)),
                         expression=exp.LT(this=val.copy(), expression=exp.Literal.number(INT64_MIN)))
            cond = exp.And(this=exp.EQ(this=exp.Anonymous(this="typeof", expressions=[val.copy()]),
                                       expression=exp.Literal.string("HUGEINT")),
                           expression=exp.Paren(this=big))
            guarded = exp.Case(ifs=[exp.If(this=cond, true=exp.Anonymous(
                this="error", expressions=[exp.Literal.string("INT64 overflow in SUM")]))], default=val)
            target.replace(exp.Paren(this=guarded))
    return tree.sql(dialect="duckdb")


def judge_two_orders(forward: dict, backward: dict) -> dict:
    """Combine dbt-impact model results from the run on rows as generated and the run on reversed rows."""
    fs, bs = forward.get("status"), backward.get("status")
    if fs == bs and fs in ("SAME", "DIFFERS"):
        out = dict(forward)
        out["tie_order_runs"] = ["as generated: " + fs, "reversed: " + bs]
        return out
    if fs in ("SAME", "DIFFERS") and bs in ("SAME", "DIFFERS"):
        return {"status": "UNVERIFIED", "reason_code": "TIE_ORDER", "inputs_source": forward.get("inputs_source"),
                "reason": f"tie order: {fs} with rows as generated but {bs} with rows reversed, so the result depends on "
                          "how the warehouse breaks ties",
                "tie_order_runs": ["as generated: " + fs, "reversed: " + bs]}
    return dict(forward if fs not in ("SAME", "DIFFERS") else backward)


def exact_float_change(old_sql: str, new_sql: str, schema: dict, dialect: str, seed: int, tries: int = 40) -> str | None:
    """An output column that is an exact decimal (NUMERIC / NUMBER with scale) on one side and binary float
    (FLOAT64 / FLOAT) on the other: the model's column type changes and its values round differently, even when
    they agree within the float tolerance the comparison uses. Returns a description, or None."""
    from decimal import Decimal
    from fixwitness import sqlequiv
    inputs = sqlequiv.generate_inputs(schema, seed, tries)
    for inp in inputs[:tries]:
        o = sqlequiv._run(old_sql, dialect, schema, inp.tables)
        n = sqlequiv._run(new_sql, dialect, schema, inp.tables)
        if o[0] != "ok" or n[0] != "ok" or len(o[1].columns) != len(n[1].columns):
            continue
        for i, name in enumerate(o[1].columns):
            def kinds(t):
                return {"decimal" if isinstance(r[i], Decimal) else "float" if isinstance(r[i], float) else "other"
                        for r in t.rows if r[i] is not None}
            ko, kn = kinds(o[1]), kinds(n[1])
            if ko and kn and len(ko) == len(kn) == 1 and ko != kn and ko | kn == {"decimal", "float"}:
                word = {"decimal": "an exact decimal", "float": "a binary float"}
                return (f"column {name} changes type: {word[ko.pop()]} in the old model, {word[kn.pop()]} in the new one "
                        f"(input {inp.label}); its values agree only within float rounding")
    return None
