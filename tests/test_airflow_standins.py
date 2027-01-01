"""Stand-ins that let more Airflow edits be compared, and the cases where only the statements are listed."""
import textwrap

import pytest

from fixwitness import airflowrun, airflowsql, pglocal


@pytest.fixture(scope="module")
def postgres():
    pytest.importorskip("psycopg")
    pytest.importorskip("sqlglot")
    try:
        with pglocal.cluster():
            pass
    except pglocal.Unavailable as why:
        pytest.skip(str(why))


def _found(source):
    return [s.text for s in airflowsql.statements(textwrap.dedent(source))]


def _file(*statements):
    return "".join(f"hook.run({s!r})\n" for s in statements)


def _check(old, new):
    return airflowrun.check(_file(*old), _file(*new))


def test_statements_inside_a_block_are_read():
    assert _found('q = """BEGIN\n TRUNCATE TABLE a.b;\n INSERT INTO a.b SELECT x FROM c;\nEND;"""') == \
        ["TRUNCATE TABLE a.b;\n INSERT INTO a.b SELECT x FROM c;"]
    assert _found('q = "BEGIN; DELETE FROM t; COMMIT;"') == ["DELETE FROM t; COMMIT;"]
    assert _found('q = "Begin by reading the notes"') == []


def test_a_parameter_that_is_a_list_is_given_a_list():
    assert _found('cur.execute("DELETE FROM t WHERE id = ANY(%s)", (ids,))') == ["DELETE FROM t WHERE id = ANY('{1}')"]
    assert _found('cur.execute("DELETE FROM t WHERE id IN %s", (ids,))') == ["DELETE FROM t WHERE id IN ('1')"]
    assert _found('cur.execute("DELETE FROM t WHERE dt BETWEEN %s AND %s", (a, b))') == \
        ["DELETE FROM t WHERE dt BETWEEN '2024-01-05' AND '2024-01-05'"]


def test_no_sql_says_whether_some_may_be_run_unseen():
    unread = airflowrun.check("df.to_sql('t', engine)", "df.to_sql('u', engine)")
    none = airflowrun.check("x = 1", "x = 2")
    assert unread.status == none.status == airflowrun.UNVERIFIED
    assert "not read" in unread.detail
    assert "nothing in them is seen to run any" in none.detail


def test_an_edit_from_any_to_in_finds_no_difference(postgres):
    result = airflowrun.check('cur.execute("DELETE FROM w WHERE city_id IN (%s) AND dt BETWEEN %s AND %s", p)',
                              'cur.execute("DELETE FROM w WHERE city_id = ANY(%s) AND dt BETWEEN %s AND %s", p)')
    assert result.status == airflowrun.NO_DIFFERENCE, result.detail


def test_a_value_that_is_new_each_run_is_fixed_so_rows_can_be_compared(postgres):
    insert = "INSERT INTO t (id, name) SELECT gen_random_uuid(), name FROM s"
    result = _check([insert], [insert + " WHERE name <> 'a'"])
    assert result.status == airflowrun.DIFFERENT, result.detail
    assert any("fixed at one value" in a for a in result.assumed)


def test_cast_to_a_date_and_public_schema_are_understood(postgres):
    old = ["CREATE TABLE IF NOT EXISTS public.seen (d date)", "INSERT INTO public.seen SELECT CAST(posted AS DATE) FROM s"]
    new = ["CREATE TABLE IF NOT EXISTS public.seen (d date)",
           "INSERT INTO public.seen SELECT CAST(posted AS DATE) FROM s WHERE id > 1", "DELETE FROM seen WHERE d IS NULL"]
    result = _check(old, new)
    assert result.status in (airflowrun.DIFFERENT, airflowrun.STATEMENTS), result.detail


def test_a_catalog_query_is_answered_from_made_up_rows(postgres):
    old = ["SELECT column_name FROM information_schema.columns WHERE table_name = 'x' ORDER BY column_name"]
    new = ["SELECT upper(column_name) FROM information_schema.columns WHERE table_name = 'x' ORDER BY 1"]
    result = _check(old, new)
    assert result.status == airflowrun.DIFFERENT, result.detail
    assert any("catalog" in a for a in result.assumed)


def test_catalog_rows_are_not_compared_when_tables_are_also_made(postgres):
    seen = "SELECT table_name FROM information_schema.tables WHERE table_name = 'x'"
    result = _check(["CREATE TABLE y (a int)", seen + " LIMIT 2"], ["CREATE TABLE x (a int)", seen])
    assert result.status == airflowrun.STATEMENTS, result.detail


def test_a_collation_in_the_catalog_schema_is_not_a_catalog_read(postgres):
    make = 'CREATE TABLE t (a text COLLATE pg_catalog."default")'
    result = _check([make, "INSERT INTO t SELECT a FROM s"], [make, "INSERT INTO t SELECT a FROM s WHERE a <> 'b'"])
    assert result.status == airflowrun.DIFFERENT, result.detail
    assert not any("catalog" in a for a in result.assumed)


def test_the_key_named_by_a_constraint_is_made(postgres):
    upsert = ("INSERT INTO d.g (name, app, seen) SELECT name, app, now() FROM s.m WHERE m.live "
              "ON CONFLICT ON CONSTRAINT uq_g_app DO UPDATE SET name = EXCLUDED.name, seen = now()")
    result = _check([upsert], [upsert.replace("WHERE m.live", "WHERE m.live AND name <> 'a'")])
    assert result.status == airflowrun.DIFFERENT, result.detail


def test_a_staging_table_dropped_twice_can_still_be_compared(postgres):
    old = ['INSERT INTO m SELECT a FROM "stage"', 'DROP TABLE "stage"', 'DROP TABLE "stage"']
    new = ['INSERT INTO m SELECT a FROM "stage" WHERE a <> \'b\'', 'DROP TABLE "stage"', 'DROP TABLE "stage"']
    result = _check(old, new)
    assert result.status == airflowrun.DIFFERENT, result.detail


def test_statements_that_cannot_run_are_listed_with_the_reason(postgres):
    nested = _check(["SELECT name FROM t"], ["SELECT max(count(*)) FROM t"])
    assert nested.status == airflowrun.STATEMENTS and "rejects a changed statement" in nested.detail, nested.detail
    grouped = "SELECT name, group_concat(x) FROM t GROUP BY name"
    other = _check([grouped], [grouped.replace("GROUP BY", "WHERE x > 1 GROUP BY")])
    assert other.status == airflowrun.STATEMENTS and "other than Postgres" in other.detail, other.detail


def test_reading_all_of_an_unknown_table_lists_the_statements(postgres):
    result = _check(["SELECT * FROM public.price"], ["SELECT * FROM public.nst"])
    assert result.status == airflowrun.STATEMENTS, result.detail


def test_a_script_that_starts_with_msck_is_read_whole():
    got = _found('''
        def load(name):
            run(f"""
                MSCK REPAIR TABLE silver.{name};
                INSERT INTO gold.{name}
                SELECT * FROM silver.{name};
            """)
    ''')
    assert len(got) == 1 and got[0].startswith("MSCK") and "SELECT * FROM silver.fwx_name" in got[0]


def test_export_data_is_read_and_listed(postgres):
    query = "EXPORT DATA OPTIONS(uri='gs://b/f') AS SELECT a FROM `p.d.t` AS x LEFT JOIN `p.d.u` AS y ON x.a = y.a"
    result = _check([query], [query.replace("LEFT JOIN", "INNER JOIN")])
    assert result.status == airflowrun.STATEMENTS and "other than Postgres" in result.detail, result.detail


def test_insert_of_every_column_gives_the_source_its_columns(postgres):
    insert = "INSERT INTO t (a, b, c) SELECT * FROM s"
    result = _check([insert], [insert + " ON CONFLICT DO NOTHING", "DELETE FROM t WHERE a = '1'"])
    assert result.status == airflowrun.DIFFERENT, result.detail


def test_two_copies_moved_into_one_helper_do_not_change_the_row_count(postgres):
    one = "INSERT INTO runs (a, b) VALUES (%s, %s)"
    new = "INSERT INTO runs (a) VALUES (%s)"
    result = _check([one, one], [new])
    assert result.status == airflowrun.DIFFERENT, result.detail
    assert len(result.witness["old"]['"runs"']) == 1 and len(result.witness["new"]['"runs"']) == 1
