"""Queries that keep only recent rows (relative to now) still get inputs that reach the change."""
import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fixwitness import sqlequiv as q  # noqa: E402

SCHEMA = {"m": {"metric": "text", "dim": "text", "v": "number", "bucket_end": "timestamp"}}
FILTER = "where bucket_end >= cast(date_trunc('day', current_timestamp) as timestamp) + cast(-7 as integer) * interval '1 day'"


@pytest.mark.needs("duckdb", "sqlglot")
def test_partition_change_under_last_7_days_filter_is_found():
    # Elementary dbt-data-reliability c11e511c7: the training window gained `dimension` in PARTITION BY
    old = f"select metric, dim, avg(v) over (partition by metric) as a from m {FILTER}"
    new = f"select metric, dim, avg(v) over (partition by metric, dim) as a from m {FILTER}"
    rec = q.check_equivalence(old, new, SCHEMA, "postgres", "postgres", 120, 1)
    assert rec["verdict"] == "different"


def test_harvest_dates_adds_today_only_when_query_uses_now():
    from datetime import date
    assert date.today().isoformat() in q.harvest_dates("select 1 from m where bucket_end > now()")
    assert date.today().isoformat() not in q.harvest_dates("select 1 from m where bucket_end > '2020-01-01'")
