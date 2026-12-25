"""The adapter interface. This is the contract the SQL, pandas and MCP work builds on.

An adapter teaches the core one stack. It must provide:

    name: str
    detect(path: str) -> bool
        True when this adapter handles a changed file.
    load(path: str, side: str) -> object
        Build the runnable artifact for side "before" or "after".
    make_inputs(schema: dict[str, str], sample: Table | None, n: int) -> list[Table]
        Generated input tables. `schema` maps column name to a kind from
        types.KINDS (int, float, str, bool, date, timestamp, decimal).
    run(artifact: object, inputs: list[Table]) -> Table
        Execute the artifact on one generated input and return its output.

`ADAPTER_API_VERSION` changes only when this contract changes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

ADAPTER_API_VERSION = 1
KINDS = ("int", "float", "str", "bool", "date", "timestamp", "decimal", "struct", "map", "array")
COMPOSITE_KINDS = ("struct", "map", "array")   # nested columns: only the PySpark adapter builds them (struct<a:int,b:string>, map<string,int>, array<int>)


class Unrepresentable(Exception):
    """Raised by `run` when this stack cannot hold the generated input (not a bug in the code under test).

    The engine skips such an input and reports how many it skipped, instead of calling the check inconclusive.
    """


class StackUnavailable(Exception):
    """Raised by `load` when the stack cannot run here at all (e.g. PySpark without Java).

    The engine reports INCONCLUSIVE with a reason starting "UNVERIFIED": nothing was run, so nothing is claimed.
    """


@dataclass
class Table:
    """A small, stack-neutral table: column names and rows of plain Python values."""

    columns: list[str]
    rows: list[tuple] = field(default_factory=list)
    # (stack name, one dtype name per column): set by an adapter that knows its column types. Only two tables from the same
    # stack are compared by it (a pandas int64 and a Polars Int64 are not a difference).
    dtypes: tuple | None = None
    # ((label, Table), ...): what else the call did (values inside a returned container, changed argument frames). See observe.py
    parts: tuple | None = None

    def __post_init__(self) -> None:
        width = len(self.columns)
        for row in self.rows:
            if len(row) != width:
                raise ValueError(f"row has {len(row)} cells, expected {width}")


@runtime_checkable
class Adapter(Protocol):
    name: str

    def detect(self, path: str) -> bool: ...
    def load(self, path: str, side: str) -> object: ...
    def make_inputs(self, schema: dict, sample: Table | None, n: int) -> list[Table]: ...
    def run(self, artifact: object, inputs: list[Table]) -> Table: ...


_REGISTRY: list[Adapter] = []


def register(adapter: Adapter) -> Adapter:
    """Add an adapter. Rejects one that does not satisfy the contract."""
    missing = [m for m in ("name", "detect", "load", "make_inputs", "run") if not hasattr(adapter, m)]
    if missing:
        raise TypeError(f"{adapter!r} is missing {', '.join(missing)}")
    _REGISTRY.append(adapter)
    return adapter


def adapters_for(path: str) -> list[Adapter]:
    """Every registered adapter that claims this path, in registration order."""
    return [a for a in _REGISTRY if a.detect(path)]
