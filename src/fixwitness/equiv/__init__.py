"""Stack-agnostic equivalence core.

Shared by every stack (SQL, dbt, pandas, Polars, PySpark). A stack plugs in
through `Adapter` (adapter.py). Values are compared by one rule set (types.py),
so two stacks never disagree for reasons that are only representation.
"""

from .adapter import Adapter, Table, Unrepresentable, StackUnavailable, register, adapters_for, ADAPTER_API_VERSION
from .types import normalize_cell, normalize_table, cells_equal, compare_tables, Difference

__all__ = [
    "Adapter", "Table", "Unrepresentable", "StackUnavailable", "register", "adapters_for", "ADAPTER_API_VERSION",
    "normalize_cell", "normalize_table", "cells_equal", "compare_tables", "Difference",
]
