import textwrap

import pytest

from fixwitness import airflowrun, airflowsql, pglocal


def _found(source):
    return [s.text for s in airflowsql.statements(textwrap.dedent(source))]


def test_reads_strings_built_in_the_file_without_running_it():
    got = _found('''
        raise_if_run = 1 / 0
        TABLE = "counts.daily"
        def load(ds):
            where = "WHERE dt = '{{ ds }}'"
            hook.run(f"DELETE FROM {TABLE} " + where)
            hook.run(sql.SQL("TRUNCATE {}").format(sql.Identifier("counts", "raw")))
    ''')
    assert got == ["DELETE FROM counts.daily WHERE dt = '2024-01-05'", 'TRUNCATE "counts"."raw"']


def test_docstrings_and_log_messages_are_not_statements():
    assert _found('''
        def f():
            """Update the table set aside for counts."""
            LOGGER.info("delete from the queue")
    ''') == []


def test_sql_passed_to_psql_in_a_shell_command():
    assert _found('''cmd = 'psql -h host -c "REFRESH MATERIALIZED VIEW a.b"' ''') == ["REFRESH MATERIALIZED VIEW a.b"]


def test_names_bound_in_separate_functions_do_not_mix():
    assert _found('''
        def a():
            t = "x"
            run(f"DELETE FROM {t}")
        def b():
            t = "y"
            run(f"DELETE FROM {t}")
    ''') == ["DELETE FROM x", "DELETE FROM y"]


@pytest.mark.needs("sqlglot")
def test_only_changed_statements_are_kept():
    old = airflowsql.statements('a = "SELECT 1 FROM t"\nb = "select a from u"\n')
    new = airflowsql.statements('a = "SELECT  1 FROM t;"\nb = "SELECT b FROM u"\n')
    gone, came = airflowrun.changed(old, new)
    assert [s.text for s in gone] == ["select a from u"] and [s.text for s in came] == ["SELECT b FROM u"]


def test_same_sql_is_not_called_same():
    result = airflowrun.check('q = "SELECT 1 FROM t"', 'q = "SELECT 1 FROM t"\nx = 2')
    assert result.status == airflowrun.UNVERIFIED


@pytest.mark.needs("sqlglot")
def test_added_query_has_nothing_to_compare_with():
    result = airflowrun.check("x = 1", 'q = "SELECT a FROM t"')
    assert result.status == airflowrun.STATEMENTS and result.added == ["SELECT a FROM t"]


def test_functions_that_reach_outside_are_not_run():
    result = airflowrun.check('q = "SELECT a FROM t"', "q = \"SELECT pg_read_file('x') FROM t\"")
    assert result.status == airflowrun.UNVERIFIED


@pytest.fixture(scope="module")
def postgres():
    pytest.importorskip("psycopg")
    try:
        with pglocal.cluster():
            pass
    except pglocal.Unavailable as why:
        pytest.skip(str(why))


OLD = '''
def load(hook):
    hook.run("DELETE FROM counts.daily WHERE dt >= '{{ ds }}'::date")
    hook.run("INSERT INTO counts.daily SELECT site, dt, sum(n) FROM counts.raw WHERE dt >= '{{ ds }}'::date GROUP BY 1, 2")
'''


def test_shows_the_row_an_edit_changes(postgres):
    result = airflowrun.check(OLD, OLD.replace("dt >= '{{ ds }}'::date GROUP", "dt > '{{ ds }}'::date GROUP"))
    assert result.status == airflowrun.DIFFERENT
    rows = result.witness["input"]['"counts"."raw"']["rows"]
    assert len(rows) == 1 and rows[0][1].startswith("2024-01-05")   # midnight, with or without the time
    assert result.witness["new"]['"counts"."daily"'] == []


def test_a_reordered_condition_shows_no_difference(postgres):
    old = 'q = "SELECT a FROM t WHERE a > 1 AND b = 2"'
    result = airflowrun.check(old, 'q = "SELECT a FROM t WHERE b = 2 AND a > 1"')
    assert result.status == airflowrun.NO_DIFFERENCE


def test_returned_columns_are_named(postgres):
    result = airflowrun.check('q = "SELECT a, b FROM t"', 'q = "SELECT a FROM t"')
    assert result.status == airflowrun.DIFFERENT and "returned only by the old: b" in result.detail


def test_a_function_that_is_not_in_the_file_gets_a_stand_in(postgres):
    old = 'q = "SELECT a FROM t WHERE geo.near(a) > 0 AND b = 1"'
    result = airflowrun.check(old, 'q = "SELECT a FROM t WHERE geo.near(a) > 0 AND b <> 1"')
    assert result.status == airflowrun.DIFFERENT
    assert any("geo.near" in note for note in result.assumed)


def test_a_run_time_value_is_not_taken_for_a_column():
    assert _found('''
        q = f"SELECT a FROM t WHERE year = {year}"
    ''') == ["SELECT a FROM t WHERE year = '1'"]


def test_select_star_over_unknown_columns_makes_no_column_claim(postgres):
    result = airflowrun.check('q = "SELECT * FROM t WHERE a = 1"', 'q = "SELECT a FROM t WHERE a = 1 AND b = b"')
    assert result.status == airflowrun.UNVERIFIED


def _dag(sql):
    return f'hook.run("""{sql}""")\n'


def _check(old, new):
    try:
        with pglocal.cluster():
            pass
    except pglocal.Unavailable as why:
        pytest.skip(str(why))
    return airflowrun.check(_dag(old), _dag(new))


@pytest.mark.parametrize("old,new", [
    ("SELECT eco.daily_counts_insert(2023)", "SELECT eco.daily_counts_insert(2024)"),
    ("INSERT INTO o (id, v) SELECT id, clean_name(v) FROM s", "INSERT INTO o (id, v) SELECT id, lower(v) FROM s"),
    ("UPDATE c SET loc = find_location(lat) WHERE loc IS NULL",
     "UPDATE c SET loc = find_location(lat) WHERE loc IS NULL AND NOT is_private(id)"),
    ("INSERT INTO t (a) SELECT a FROM rep.build_rows(5)", "INSERT INTO t (a) SELECT a FROM rep.build_rows(6)"),
], ids=["another argument", "function replaced", "call added", "table function argument"])
def test_a_changed_call_to_an_unknown_function_is_reported_as_statements(old, new):
    got = _check(old, new)
    assert got.status == airflowrun.STATEMENTS
    assert "--setup" in got.detail


@pytest.mark.parametrize("old,new", [
    ("INSERT INTO rep.t (a, b) SELECT a, b FROM rep.build_rows(5) WHERE a > 0",
     "INSERT INTO rep.t (a, b) SELECT a, b FROM rep.build_rows(5) WHERE a >= 0"),
    ("INSERT INTO o (id, v) SELECT id, v FROM gaps(start_date => '2024-01-01'::date) WHERE v > 1",
     "INSERT INTO o (id, v) SELECT id, v FROM gaps(start_date => '2024-01-01'::date) WHERE v >= 1"),
], ids=["table function", "named argument"])
def test_an_edit_beside_an_unknown_function_shows_rows(old, new):
    got = _check(old, new)
    assert got.status == airflowrun.DIFFERENT, got.detail


def _filled(sql):
    return f'def f(yr, a, b, p0, p1):\n    hook.run(f"""{sql}""")\n'


def _rows(old, new):
    try:
        with pglocal.cluster():
            pass
    except pglocal.Unavailable as why:
        pytest.skip(str(why))
    return airflowrun.check(_filled(old), _filled(new))


@pytest.mark.parametrize("old,new", [
    ("INSERT INTO o (id, y) SELECT id, {a} AS y FROM s WHERE v > 1",
     "INSERT INTO o (id, y) SELECT id, {a} AS y FROM s WHERE v >= 1"),
    ("INSERT INTO o (x, y) SELECT {a}, {b} FROM s", "INSERT INTO o (x, y) SELECT {b}, {a} FROM s"),
    ("INSERT INTO o (id) SELECT id FROM s WHERE d < to_date(({yr}+1)::text, 'yyyy')",
     "INSERT INTO o (id) SELECT id FROM s WHERE d <= to_date(({yr}+1)::text, 'yyyy')"),
    ("UPDATE c SET seen = true WHERE uid = :uid AND n > 1", "UPDATE c SET seen = true WHERE uid = :uid AND n >= 1"),
], ids=["selected value", "values swapped", "year boundary", "named parameter"])
def test_values_filled_in_while_the_file_runs_are_given(old, new):
    got = _rows(old, new)
    assert got.status == airflowrun.DIFFERENT, got.detail
    assert any("filled" in a or "fill in" in a for a in got.assumed)


def test_another_run_time_value_is_not_compared_by_rows():
    got = _rows("INSERT INTO o (x) SELECT {a} FROM s", "INSERT INTO o (x) SELECT {b} FROM s")
    assert got.status == airflowrun.STATEMENTS


@pytest.mark.needs("sqlglot")
def test_an_added_write_is_listed_not_compared():
    got = airflowrun.check('q = "SELECT a FROM t"', 'q = "SELECT a FROM t"\nr = "INSERT INTO log (at) SELECT now() FROM t"')
    assert got.status == airflowrun.STATEMENTS


@pytest.mark.parametrize("old,new", [
    ("INSERT INTO log (a, at) SELECT a, now() FROM t WHERE a > 0", "INSERT INTO log (a, at) SELECT a, now() FROM t WHERE a > 5"),
    ("SELECT a, clock_timestamp() AS at FROM t", "SELECT a, clock_timestamp() AS at FROM t WHERE a > 5"),
])
def test_rows_that_change_between_runs_are_never_called_the_same(postgres, old, new):
    got = airflowrun.check(f'q = "{old}"', f'q = "{new}"')
    assert got.status != airflowrun.NO_DIFFERENCE, got.detail


def test_insert_rows_is_read_as_an_insert():
    old = 'cols = ["a", "b"]\nhook.insert_rows(table="t", rows=data, target_fields=cols)'
    new = 'cur.executemany("INSERT INTO t (a, b) VALUES (%s, %s)", data)'
    assert [s.text for s in airflowsql.statements(old)] == [s.text for s in airflowsql.statements(new)]
    assert airflowsql.statements('hook.insert_rows("t", data)') == []
    assert airflowsql.statements('hook.insert_rows("t", data, ["a"], replace=True)') == []


def test_a_filled_in_date_is_quoted_and_rows_of_execute_values_are_listed():
    got = [s.text for s in airflowsql.statements(
        'q = f"SELECT a FROM t WHERE d >= {self.date_from}::date"\nr = "INSERT INTO t (a, b) VALUES %s"')]
    assert got == ["SELECT a FROM t WHERE d >= '2024-01-05'::date", "INSERT INTO t (a, b) VALUES ('1', '1')"]


def test_rows_stamped_with_the_current_time_are_compared(postgres):
    old = 'q = "INSERT INTO log (a, at) SELECT a, now() FROM t WHERE a > 1"'
    got = airflowrun.check(old, old.replace("a > 1", "a >= 1"))
    assert got.status == airflowrun.DIFFERENT, got.detail


def test_an_added_write_shows_the_rows_it_writes(postgres):
    old = 'q = "SELECT a FROM t"'
    got = airflowrun.check(old, old + '\nr = "INSERT INTO log (a, at) SELECT a, current_timestamp FROM t"')
    assert got.status == airflowrun.STATEMENTS and got.witness["new"]['"log"'], got.detail
    assert "New result" in airflowrun.render(got) and "Old result" not in airflowrun.render(got)


def test_a_made_up_value_takes_the_column_type(postgres):
    got = airflowrun.check('q = "SELECT 1 FROM t"', 'q = "SELECT 1 FROM t"\n'
                           'a = "CREATE TABLE runs (at timestamp, ok boolean)"\nb = "INSERT INTO runs (at, ok) VALUES (%s, %s)"')
    assert got.witness["new"], got.detail


def test_table_names_passed_in_and_upserts_are_read():
    passed = '''
def load(table):
    hook.run(f"DELETE FROM {table}")
def etl():
    name = "people"
    load(name)
def other(**context):
    t = context["params"]["table"]
    hook.run("TRUNCATE {t}".format(t=t))
p = {"table": "cities"}
'''
    assert [s.text for s in airflowsql.statements(passed)] == ["DELETE FROM people", "TRUNCATE cities"]
    got = airflowsql.statements('hook.insert_rows("t", rows, ["a", "b"], replace=True, replace_index="a")')
    assert got[0].text.endswith("ON CONFLICT (a) DO UPDATE SET b = EXCLUDED.b")
    assert airflowsql.statements('q = "SET timezone = \'UTC\'; CREATE TABLE t (a int)"')


def test_a_write_the_other_file_never_names_is_a_difference(postgres):
    old = 'q = "INSERT INTO gone (a) VALUES (1)"\nr = "SELECT a FROM u"'
    got = airflowrun.check(old, 'r = "SELECT a FROM u WHERE a > 1"')
    assert got.status == airflowrun.DIFFERENT, got.detail
    kept = airflowrun.check(old, 'hook.load("gone", df)\nr = "SELECT a FROM u WHERE a > 1"')
    assert kept.status == airflowrun.STATEMENTS, kept.detail


def test_appended_strings_are_one_statement():
    got = airflowsql.statements('q = "DELETE FROM t;"\nq += "INSERT INTO t VALUES (1)"\nhook.run(q)')
    assert [s.text for s in got] == ["DELETE FROM t;INSERT INTO t VALUES (1)"]


def test_an_added_read_alone_is_not_a_difference(postgres):
    old = 'w = "INSERT INTO t (a) VALUES (1)"'
    got = airflowrun.check(old, 'w = "INSERT INTO t (a) VALUES (1) ON CONFLICT DO NOTHING"\nr = "SELECT a FROM u"')
    assert got.status == airflowrun.STATEMENTS, got.detail


def test_a_value_spelled_two_ways_is_not_a_difference(postgres):
    got = airflowrun.check('q = "DELETE FROM t WHERE a IN (\'{ids}\')"', 'q = "DELETE FROM t WHERE a IN (%s)"')
    assert got.status == airflowrun.STATEMENTS, got.detail


def test_a_named_parameter_with_punctuation_is_read():
    assert airflowsql.statements('q = "INSERT INTO t (a) VALUES (%(:id)s)"')[0].text == "INSERT INTO t (a) VALUES ('1')"


def test_a_list_appended_later_is_part_of_the_statement():
    got = airflowsql.statements('def f(ids):\n    q = "SELECT a FROM t WHERE id IN "\n    n = len(ids)\n    q += str(tuple(ids))\n    run(q)\n')
    assert [s.text for s in got] == ["SELECT a FROM t WHERE id IN ('1')"]


def test_a_statement_with_unknown_columns_is_listed(postgres):
    got = airflowrun.check('q = "CREATE TABLE a.{t} ({cols})"', 'q = "CREATE TABLE b.{t} ({cols})"')
    assert got.status == airflowrun.STATEMENTS, got.detail


def test_an_extra_read_does_not_pair_unrelated_results(postgres):
    old = 'q = "SELECT a AS x FROM t"'
    got = airflowrun.check(old, 'q = "SELECT a FROM t WHERE a > 1"\nr = "SELECT b FROM u"')
    assert got.status == airflowrun.STATEMENTS, got.detail


def test_statements_for_another_database_are_listed(postgres):
    got = airflowrun.check('q = "SELECT TOP 1 a FROM t WHERE d < GETDATE()"', 'q = "SELECT TOP 1 b FROM t WHERE d < GETDATE()"')
    assert got.status == airflowrun.STATEMENTS and "other than Postgres" in got.detail, got.detail


def test_a_delete_that_never_removes_a_row_is_not_no_difference(postgres):
    old = 'q = "DELETE FROM t WHERE a = 1 AND a = 2"'
    got = airflowrun.check(old, 'q = "DELETE FROM t WHERE a = 3 AND a = 4"')
    assert got.status == airflowrun.UNVERIFIED, got.detail


def test_a_renamed_column_is_shown_when_no_rows_are_returned(postgres):
    old = 'q = "CREATE TABLE out AS SELECT a AS marcket FROM t"'
    got = airflowrun.check(old, 'q = "CREATE TABLE out AS SELECT a AS market FROM t"')
    assert got.status == airflowrun.DIFFERENT and "columns: market" in airflowrun.render(got), airflowrun.render(got)


def test_a_condition_that_is_all_run_time_text_is_recognised():
    assert airflowrun._WHOLE_CONDITION.search("SELECT a FROM t WHERE fwx_where_sql")
    assert not airflowrun._WHOLE_CONDITION.search("SELECT a FROM t WHERE fwx_col = 1")


def test_adding_a_schema_to_a_table_is_not_called_a_difference(postgres):
    got = airflowrun.check('q = "SELECT a FROM t"', 'q = "SELECT a FROM s.t"')
    assert got.status == airflowrun.STATEMENTS and "with a schema" in got.detail, got.detail


def test_a_difference_that_depends_on_a_guessed_time_zone_is_not_claimed(postgres):
    old = "q = \"SELECT id FROM t WHERE (seen_at AT TIME ZONE 'Asia/Seoul')::date = '2024-01-05'\""
    new = ("q = \"SELECT id FROM t WHERE seen_at >= ('2024-01-05'::date::timestamp AT TIME ZONE 'Asia/Seoul') "
           "AND seen_at < (('2024-01-05'::date + 1)::timestamp AT TIME ZONE 'Asia/Seoul')\"")
    got = airflowrun.check(old, new)
    assert got.status == airflowrun.STATEMENTS and "time zone" in got.detail, got.detail
    zoned = airflowrun.check(old, new, schema_text="CREATE TABLE t (id int, seen_at timestamptz)")
    assert zoned.status == airflowrun.NO_DIFFERENCE, zoned.detail


def test_trimming_and_case_are_tried(postgres):
    old = "q = \"SELECT d FROM t WHERE d <> '' AND d <> 'UNKNOWN'\""
    got = airflowrun.check(old, "q = \"SELECT d FROM t WHERE NULLIF(BTRIM(d), '') IS NOT NULL AND LOWER(BTRIM(d)) <> 'unknown'\"")
    assert got.status == airflowrun.DIFFERENT, got.detail


def test_two_names_for_a_column_list_are_not_a_difference(postgres):
    got = airflowrun.check('q = "INSERT INTO t ({cols}) VALUES ({marks})"', 'q = "INSERT INTO t ({cols_str}) VALUES ({marks})"')
    assert got.status == airflowrun.STATEMENTS, got.detail


@pytest.mark.parametrize("sql", ["CREATE TABLE t (id INT IDENTITY(1, 1), v TEXT)", "CREATE TABLE t (v DOUBLE, w TEXT)",
                                 "CREATE TABLE t AS SELECT * FROM read_parquet('a.parquet')"])
def test_sql_for_another_database_is_said_to_be_so(postgres, sql):
    got = airflowrun.check(f'q = "{sql}"', f'q = """{sql} """\nr = "DELETE FROM u WHERE id = 1"')
    assert got.status == airflowrun.STATEMENTS, got.detail


def test_a_counter_column_and_a_conflict_key_are_learned_together(postgres):
    sql = ("INSERT INTO t (k, n) VALUES ('a', 1) ON CONFLICT (k) DO UPDATE SET n = t.n + {}")
    got = airflowrun.check(f'q = "{sql.format(1)}"', f'q = "{sql.format(2)}"')
    assert got.status == airflowrun.DIFFERENT, got.detail


def test_a_referenced_table_is_given_the_key_it_needs(postgres):
    old = ('a = "SELECT aid, name FROM act"\n'
           'q = "CREATE TABLE f (id int, aid int REFERENCES act(aid))"')
    got = airflowrun.check(old, old.replace("id int, aid", "id text, aid"))
    assert got.status != airflowrun.UNVERIFIED, got.detail


def test_an_insert_short_of_values_is_listed(postgres):
    got = airflowrun.check('q = "INSERT INTO t (a, b, c) VALUES (%s, %s)"', 'q = "INSERT INTO t (a, b) VALUES (%s, %s)"')
    assert got.status == airflowrun.STATEMENTS, got.detail
