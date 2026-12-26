"""A changed COALESCE fallback must meet rows where the first argument is NULL."""
import pytest

pytest.importorskip("duckdb")
pytest.importorskip("sqlglot")

from fixwitness import sqlequiv

# the shape of dbt_klaviyo stg_klaviyo__campaign: a wide staging select behind a soft-delete filter
COLUMNS = {"_fivetran_deleted": "boolean", "_fivetran_synced": "text", "archived": "text", "campaign_type": "text",
           "created": "text", "email_template_id": "integer", "from_email": "text", "from_name": "text", "id": "text",
           "name": "text", "scheduled": "text", "send_time": "text", "sent_at": "timestamp", "status": "text",
           "status_id": "integer", "status_label": "text", "subject": "text", "updated": "date"}
SQL = ("select {cols}, coalesce(status, {fallback}) as final_status from campaign "
       "where not coalesce(_fivetran_deleted, false)")


@pytest.mark.parametrize("fallback", ["lower(status_label)", "upper(status_label)", "trim(status_label)"])
def test_a_changed_fallback_is_different(fallback):
    cols = ", ".join(c for c in COLUMNS if c != "status")
    rec = sqlequiv.check_equivalence(SQL.format(cols=cols, fallback=fallback), SQL.format(cols=cols, fallback="status_label"),
                                     {"campaign": COLUMNS}, "duckdb", "duckdb", literal_gate=True)
    assert rec["verdict"] == "different"
