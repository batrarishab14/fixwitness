"""The check that changed parts can be told apart runs its mutants on the same table names as the comparison. With a
schema-qualified name (how dbt compiles every model) on a Postgres server each mutant failed, so it silently checked
nothing."""
import os

import pytest

pytest.importorskip("psycopg")
URL = os.environ.get("FIXWITNESS_TEST_POSTGRES")
pytestmark = pytest.mark.skipif(not URL, reason="FIXWITNESS_TEST_POSTGRES is not set")

from fixwitness import pgrun, sqlequiv


def test_mutants_run_with_schema_qualified_names_on_postgres(monkeypatch):
    schema = {"orders": {"id": "integer", "amount": "integer"}}
    table = '"warehouse"."analytics"."orders"'
    seen = []
    original = sqlequiv._apply_sensitivity_gate

    def spy(record, a, b, *rest):
        seen.extend(sqlequiv._run(q, "postgres", schema, {"orders": []})[0] for q in (a, b))
        return original(record, a, b, *rest)

    monkeypatch.setattr(sqlequiv, "_apply_sensitivity_gate", spy)
    with pgrun.engine(URL):
        sqlequiv.check_equivalence(f"select id, amount * 2 as d from {table}",
                                   f"select id, amount + amount as d from {table}", schema, "postgres", "postgres",
                                   50, 1337, False, None, False, None, literal_gate=True)
    assert seen == ["ok", "ok"]
