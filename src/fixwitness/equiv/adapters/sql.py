"""Registers the SQL adapter (needs duckdb and sqlglot; skipped when either is missing)."""
import duckdb  # noqa: F401
import sqlglot  # noqa: F401

from fixwitness.equiv.adapter import register
from fixwitness.equiv.sql_adapter import SqlAdapter

register(SqlAdapter())
