"""--freeze-clock and --ignore-array-order: off by default, named in the answer, and no wrong "same"."""
import pytest

pytest.importorskip("sqlglot")
from fixwitness import pglocal, pgoptin, pgverify  # noqa: E402

SCHEMA = "create table t (g integer, name text, d date, ts timestamp);"


def _need_postgres():
    pytest.importorskip("duckdb")
    pytest.importorskip("psycopg")
    try:
        pglocal.find_bin()
    except pglocal.Unavailable:
        pytest.skip("no local Postgres")


def _run(old, new, **options):
    return pgverify.verify_postgres(old, new, SCHEMA, max_inputs=80, **options)


@pytest.mark.parametrize("old,new", [
    ("select g from t where d < current_date", "select g from t where d <= current_date - 0"),
    ("select g, array_agg(name) from t group by g", "select g, array_agg(name) from t where g > 0 group by g"),
])
def test_refused_unless_asked(old, new):
    rec = _run(old, new)
    assert rec["status"] == "UNSURE" and "options_used" not in rec


@pytest.mark.parametrize("sql", [
    "select (array_agg(name))[1] from t",
    "select array_to_string(array_agg(name), ',') from t",
    "select g from t group by g having (array_agg(name))[1] = 'a'",
    "with a as (select array_agg(name) as n from t) select n[1] from a",
])
def test_an_array_whose_order_can_matter_stays_refused(sql):
    with pytest.raises(pgoptin.NotSafe):
        pgoptin.array_shape(sql)


def test_the_column_keeps_its_name_and_text_in_strings_is_left_alone():
    sql = "select now(), current_date, 'now()' as a from t"
    out = pgoptin.freeze_clock(sql, pgverify._tokens(sql), "2024-03-15 12:00:00")
    assert 'AS "now"' in out and 'AS "current_date"' in out and "'now()' as a" in out
    inside = "select coalesce(d, current_date) as x, a in (1, current_date) from t where d < current_date"
    assert '"current_date"' not in pgoptin.freeze_clock(inside, pgverify._tokens(inside), "2024-03-15 12:00:00")


ARRAYS = [
    ("select g, array_agg(name) as n from t group by g", "select t.g, array_agg(t.name) as n from t group by t.g", "PASS"),
    ("select g, string_agg(distinct name, ',') as n from t group by g",
     "select t.g, string_agg(distinct t.name, ',') as n from t group by t.g", "PASS"),
    ("select g, array_agg(name) as n from t group by g",
     "select g, array_agg(distinct name) as n from t group by g", "FAIL_DIVERGENCE"),
    ("select g, array_agg(name) as n from t group by g",
     "select g, array_agg(name) filter (where name <> '') as n from t group by g", "FAIL_DIVERGENCE"),
]


@pytest.mark.parametrize("old,new,expected", ARRAYS)
def test_arrays_by_contents(old, new, expected):
    _need_postgres()
    rec = _run(old, new, ignore_array_order=True)
    assert rec["status"] == expected, rec["detail"]
    assert rec["options_used"] == ["ignore-array-order"] and "ignoring the order" in rec["detail"]


def test_adding_an_order_is_not_called_the_same():
    rec = _run("select array_agg(name) from t", "select array_agg(name order by g), array_agg(name) from t",
               ignore_array_order=True)
    assert rec["status"] == "UNSURE" and "set order" in rec["detail"]


# each pair differs at some moment or on some row: none may come out PASS
CHANGED = [
    ("select g from t where d < current_date", "select g from t where d <= current_date"),
    ("select g from t where d >= current_date - 30", "select g from t where d > current_date - 30"),
    ("select g from t where d >= current_date - 30", "select g from t where d >= current_date - 31"),
    ("select g from t where ts > now() - interval '7 days'", "select g from t where ts > now() - interval '8 days'"),
    ("select g from t where d >= current_date", "select g from t where d >= date '2024-03-15'"),
    ("select g from t where d >= date_trunc('month', current_date)", "select g from t where d >= current_date - 14"),
    ("select g from t where d >= date_trunc('year', now())", "select g from t where d >= now() - interval '74 days'"),
    ("select g, extract(year from current_date) as y from t", "select g, 2024 as y from t"),
    ("select g from t where d < current_date", "select g from t where d < current_date and d > date '1990-01-01'"),
]


@pytest.mark.parametrize("old,new", CHANGED)
def test_a_frozen_clock_never_says_same_about_a_change(old, new):
    _need_postgres()
    rec = _run(old, new, freeze_clock=True)
    assert rec["status"] != "PASS", rec["detail"]
    assert rec["options_used"] == ["freeze-clock"]


def test_a_frozen_clock_can_say_same():
    _need_postgres()
    rec = _run("select g from t where d < current_date", "select g from t where current_date > d", freeze_clock=True)
    assert rec["status"] == "PASS" and "moments only" in rec["detail"], rec["detail"]
