import datetime as dt
from pathlib import Path

import duckdb
import pytest

HERE = Path(__file__).resolve().parent
D = dt.date

REVENUE = [
    # date_month, customer_id, mrr, is_active, first_active_month, last_active_month, is_first_month, is_last_month
    (D(2024, 1, 1), 1, 100.0, 1, D(2024, 1, 1), D(2024, 3, 1), 1, 0),
    (D(2024, 2, 1), 1, 150.0, 1, D(2024, 1, 1), D(2024, 3, 1), 0, 0),
    (D(2024, 1, 1), 2, 40.0, 1, D(2024, 1, 1), D(2024, 2, 1), 1, 0),
    (D(2024, 2, 1), 2, 40.0, 1, D(2024, 1, 1), D(2024, 2, 1), 0, 1),
    (D(2024, 2, 1), 3, 20.0, 1, D(2024, 2, 1), D(2024, 2, 1), 1, 1),
]
CHURN = [
    # customer 1 churns in March (mrr 0, inactive); customer 2 churns in March
    (D(2024, 3, 1), 1, 0.0, 0, D(2024, 1, 1), D(2024, 3, 1), 0, 1),
]


@pytest.fixture
def con():
    c = duckdb.connect()
    c.execute((HERE / "schema.sql").read_text())
    c.executemany("insert into customer_revenue_by_month values (?,?,?,?,?,?,?,?)", REVENUE)
    c.executemany("insert into customer_churn_month values (?,?,?,?,?,?,?,?)", CHURN)
    yield c
    c.close()


def run(con, name):
    return con.execute((HERE / name).read_text()).fetchall()


def cols(con):
    return [d[0] for d in con.execute((HERE / "new.sql").read_text()).description]


def by_key(con):
    names = cols(con)
    out = {}
    for r in run(con, "new.sql"):
        row = dict(zip(names, r))
        out[(row["date_month"], row["customer_id"])] = row
    return out


def test_matches_old_output(con):
    old = sorted(run(con, "old.sql"), key=repr)
    new = sorted(run(con, "new.sql"), key=repr)
    assert new == old


def test_first_row_per_customer_has_zero_previous(con):
    rows = by_key(con)
    first = rows[(D(2024, 1, 1), 1)]
    assert first["previous_month_is_active"] == 0
    assert first["previous_month_mrr"] == 0
    assert first["mrr_change"] == 100.0
    assert first["change_category"] == "new"
    assert first["renewal_amount"] == 0


def test_upgrade_and_renewal_amount(con):
    row = by_key(con)[(D(2024, 2, 1), 1)]
    assert row["mrr_change"] == 50.0
    assert row["change_category"] == "upgrade"
    assert row["renewal_amount"] == 100.0


def test_churn_row(con):
    row = by_key(con)[(D(2024, 3, 1), 1)]
    assert row["change_category"] == "churn"
    assert row["renewal_amount"] == 0.0


def test_downgrade(con):
    rows = by_key(con)
    # customer 2 goes 40 -> 40 (no change), so no change category applies
    assert rows[(D(2024, 2, 1), 2)]["change_category"] is None


def test_id_is_stable_md5(con):
    rows = by_key(con)
    row = rows[(D(2024, 1, 1), 1)]
    expected = duckdb.sql(
        "select md5(cast(coalesce(cast(date '2024-01-01' as varchar), '') || '-' || coalesce(cast(1 as varchar), '') as varchar))"
    ).fetchone()[0]
    assert row["id"] == expected


def test_single_statement():
    sql = (HERE / "new.sql").read_text().strip().rstrip(";")
    assert ";" not in sql
