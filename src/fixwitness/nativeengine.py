"""The one place sqlequiv asks "is another engine running this check as written?" (fixwitness.sparkverify sets it).

An engine object has: `owns(dialect)`, `run(sql, schema, rows) -> Table` (raises on a failing query), `extra_inputs(inputs,
schema)`, `expect(inputs, schema)` (told every generated input before the first run), `strict_total_order(sql, table)` and
`scratch()` (an object with `.execute(sql).fetchall()` used only to pick input values, instead of a DuckDB connection).
With no engine set, every call here is a no-op and DuckDB and Postgres checks are unchanged."""
from __future__ import annotations

import contextlib
import contextvars

_ENGINE: contextvars.ContextVar = contextvars.ContextVar("fixwitness_native_engine", default=None)


def current(dialect: str | None = None):
    """The active engine, or None. A query of a dialect the active engine does not own is refused, never sent to DuckDB."""
    eng = _ENGINE.get()
    if eng is not None and dialect and not eng.owns(dialect):
        raise RuntimeError(f"the active engine does not run {dialect}")
    return eng


@contextlib.contextmanager
def using(engine):
    token = _ENGINE.set(engine)
    try:
        yield engine
    finally:
        _ENGINE.reset(token)
