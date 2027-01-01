"""Schema inference through shapes real dbt packages compile to (date spines, filtered CTE chains)."""
import pytest
from fixwitness import standalone

SPINE = """
with rawdata as (
    with p as (select 0 as generated_number union all select 1)
    select p0.generated_number * power(2, 0) + p1.generated_number * power(2, 1) + 1 as generated_number
    from p as p0 cross join p as p1
)
select o.id, r.generated_number from orders o cross join rawdata r where r.generated_number <= 3
"""


@pytest.mark.needs("sqlglot")
def test_union_columns_are_matched_by_position():
    schema, _notes, problems = standalone._infer_sql_schema_collect(SPINE, dialect="duckdb")
    assert problems == []
    assert schema == {"orders": {"id": "integer"}}


@pytest.mark.needs("sqlglot")
def test_cte_column_is_not_assigned_to_an_unrelated_source_table():
    sql = """
    with history as (select ticket_id from history_data),
    starts as (select s.*, z.o as z_offset from schedule_data as s left join zone_data as z on z.id = s.id),
    minutes as (
        select starts.*, datediff('minute', week_start, starts_at) - coalesce(z.o, 0) as from_sunday
        from starts left join zone_data as z on z.id = starts.id
    ),
    checked as (select *, case when from_sunday < ends_at then name end as holiday from minutes)
    select checked.holiday, history.ticket_id from checked cross join history
    """
    declared = {
        "history_data": {"ticket_id": "integer"},
        "schedule_data": {"id": "integer", "week_start": "timestamp", "starts_at": "timestamp",
                          "ends_at": "integer", "name": "text"},
        "zone_data": {"id": "integer", "o": "integer"},
    }
    schema, _notes, problems = standalone._infer_sql_schema_collect(sql, dialect="duckdb", declared=declared)
    assert problems == []
    assert schema["history_data"] == {"ticket_id": "integer"}
