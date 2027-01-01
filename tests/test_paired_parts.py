"""Rewrites that used to get no verdict, and the wrong edits closest to each, which still must not pass."""
import pytest

pytest.importorskip("duckdb")
sqlglot = pytest.importorskip("sqlglot")

from fixwitness import covgate, standalone  # noqa: E402

SCHEMA = """
CREATE TABLE visits (visit_id INTEGER, patient_id INTEGER, clinic TEXT, visit_date DATE, fee DECIMAL(10,2));
CREATE TABLE patients (patient_id INTEGER, city TEXT);
CREATE TABLE payments (payment_id INTEGER, member_id INTEGER, amount DECIMAL(10,2), kind TEXT);
"""


def status(old, new, dialect=None):
    return standalone.verify_sql(old, new, SCHEMA, dialect, max_cases=200, seed=1337)["status"]


EXISTS = "select patient_id from patients p where exists (select 1 from visits v where v.patient_id = p.patient_id)"
IN = "select patient_id from patients where patient_id in (select patient_id from visits)"


def test_exists_written_as_in_passes():
    assert status(EXISTS, IN) == "PASS"


@pytest.mark.parametrize("new", [
    "select patient_id from patients where patient_id in (select visit_id from visits)",
    "select patient_id from patients where patient_id in (select patient_id from visits where fee > 0)",
    "select patient_id from patients where patient_id not in (select patient_id from visits)",
])
def test_wrong_in_is_not_a_pass(new):
    assert status(EXISTS, new) != "PASS"


def test_not_exists_written_as_not_in_differs():
    old = EXISTS.replace("where exists", "where not exists")
    assert status(old, IN.replace("patient_id in", "patient_id not in")) == "FAIL_DIVERGENCE"


JOIN = "select v.visit_id, p.city from visits v join patients p on p.patient_id = v.patient_id where v.fee > 0"
FILTERED = ("select v.visit_id, p.city from patients p join "
            "(select visit_id, patient_id from visits where fee > 0) v using (patient_id)")


def test_filter_moved_into_a_joined_subquery_passes():
    assert status(JOIN, FILTERED) == "PASS"


@pytest.mark.parametrize("new", [
    FILTERED.replace("fee > 0", "fee >= 0"),
    FILTERED.replace("patients p join", "patients p left join"),
    FILTERED.replace("using (patient_id)", "on v.visit_id = p.patient_id"),
])
def test_wrong_joined_subquery_is_not_a_pass(new):
    assert status(JOIN, new) != "PASS"


TOTAL = "select patient_id, sum(fee) as total from visits group by patient_id"
WRAPPED = "with base as (select patient_id, fee from visits) select patient_id, sum(fee) as total from base group by patient_id"


def test_a_cte_that_only_picks_columns_passes():
    assert status(TOTAL, WRAPPED) == "PASS"


def test_a_cte_that_filters_differs():
    assert status(TOTAL, WRAPPED.replace("from visits)", "from visits where fee > 0)")) == "FAIL_DIVERGENCE"


def _flat(sql):
    return covgate._inline_sources(sqlglot.parse_one(sql, read="duckdb")).sql(dialect="duckdb")


@pytest.mark.parametrize("sql", [
    "SELECT * FROM a LEFT JOIN (SELECT k FROM b WHERE k > 1) AS s ON a.k = s.k",
    "SELECT * FROM (SELECT k FROM b WHERE k > 1) AS s RIGHT JOIN a ON a.k = s.k",
    "SELECT * FROM (SELECT k AS j FROM b) AS s",
    "SELECT * FROM (SELECT DISTINCT k FROM b) AS s",
    "SELECT * FROM (SELECT k FROM b LIMIT 1) AS s",
    "WITH s AS (SELECT k FROM b) SELECT * FROM s JOIN s AS t ON s.k = t.k",
])
def test_only_safe_sources_are_folded(sql):
    assert _flat(sql) == sqlglot.parse_one(sql, read="duckdb").sql(dialect="duckdb")


REFUNDS = "select member_id, sum(case when kind = 'refund' then 1 else 0 end) as n from payments group by member_id"
COUNTED = "select member_id, count(case when kind = 'refund' then 1 end) as n from payments group by member_id"


def test_sum_of_ones_written_as_count_passes():
    assert status(REFUNDS, COUNTED) == "PASS"


def test_dropping_else_zero_under_sum_differs():
    assert status(REFUNDS, REFUNDS.replace(" else 0", "")) == "FAIL_DIVERGENCE"


def test_is_null_case_written_for_coalesce_passes():
    old = "select visit_id, coalesce(clinic, 'none') as c from visits"
    new = "select visit_id, case when clinic is null then 'none' else clinic end as c from visits"
    assert status(old, new) == "PASS"
    assert status(old, new.replace("then 'none'", "then 'non'")) == "FAIL_DIVERGENCE"


LATEST = ("select patient_id, visit_id from (select *, row_number() over "
          "(partition by patient_id order by visit_date, visit_id) as rn from visits) t where rn = 1")
QUALIFIED = ("select patient_id, visit_id from visits "
             "qualify row_number() over (partition by patient_id order by visit_date, visit_id) = 1")


def test_a_named_dialect_runs_its_own_window_order():
    assert status(LATEST, QUALIFIED, "duckdb") == "PASS"
    assert status(LATEST, QUALIFIED.replace("row_number()", "rank()"), "duckdb") != "PASS"
    assert status(LATEST, QUALIFIED) == "UNSURE"   # no dialect named: still no verdict
