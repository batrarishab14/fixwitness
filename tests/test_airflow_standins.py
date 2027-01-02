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


DAG_FILE = """
from airflow import DAG
from airflow.operators.bash import BashOperator
TAG = "stocks"
def load():
    \"\"\"Load the rows.\"\"\"
    return 1
with DAG("daily", schedule="@daily", default_args={"retries": 1, "owner": "ann"}, tags=["a"]) as dag:
    a = BashOperator(task_id="run", bash_command=f"dbt run --select tag:{TAG}")
    b = BashOperator(task_id="test", bash_command="dbt test")
    c = PythonOperator(task_id="load", python_callable=load)
    a >> b >> c
"""


@pytest.mark.parametrize("old, new, says", [
    ('schedule="@daily"', 'schedule_interval="@hourly"', "schedule: '@daily' -> '@hourly'"),
    ('"retries": 1', '"retries": 3', "default_args.retries: 1 -> 3"),
    ('TAG = "stocks"', 'TAG = "weather"', "task run bash_command"),
    ("a >> b >> c", "a >> c >> b", "the order load >> test is written only in the new file"),
    ('    b = BashOperator(task_id="test", bash_command="dbt test")\n    c', "    c", "task test is written only in the old file"),
])
def test_a_change_in_how_tasks_run_is_named(old, new, says):
    edited = DAG_FILE.replace(old, new)
    if "old file" in says:
        edited = edited.replace("a >> b >> c", "a >> c")
    changes = airflowsql.run_changes(DAG_FILE, edited)
    assert any(says in c for c in changes), changes


@pytest.mark.parametrize("old, new", [
    ('"owner": "ann"', '"owner": "bob"'),
    ('tags=["a"]', 'tags=["b"], description="daily load"'),
    ('schedule="@daily"', 'schedule_interval="@daily"'),
    ("Load the rows.", "Load every row."),
    ('f"dbt run --select tag:{TAG}"', '"dbt run  --select tag:stocks"'),
    ("a >> b >> c", "a >> b\n    b >> c"),
    ("def load():", "def load_all():\n    return 1\ndef load():"),
])
def test_words_layout_and_spelling_are_not_named_as_changes(old, new):
    assert airflowsql.run_changes(DAG_FILE, DAG_FILE.replace(old, new)) == []


def test_tasks_made_in_a_loop_are_not_guessed_at():
    loop = "for t in NAMES:\n    BashOperator(task_id=t, bash_command='x')\n"
    assert airflowsql.run_changes(DAG_FILE, DAG_FILE + loop) == []


def test_the_command_answers_with_the_change_when_the_sql_is_the_same():
    result = airflowrun.check(DAG_FILE, DAG_FILE.replace('"@daily"', '"@hourly"'))
    assert result.status == airflowrun.SETTINGS and "schedule" in result.detail, result.detail
    assert "Differences in how the tasks are set up" in airflowrun.render(result)
    assert airflowrun.check(DAG_FILE, DAG_FILE + "# note\n").status == airflowrun.UNVERIFIED


def test_values_only_known_at_run_time_are_not_called_changed():
    fixed = 'with DAG("load", default_args={"retries": 0}) as dag:\n    BashOperator(task_id="t", bash_command="run a")\n'
    made = ('def build(spec):\n    extra = spec["args"]\n    with DAG(spec["id"], **extra) as dag:\n'
            '        BashOperator(task_id="t", bash_command=f"run {spec[\'x\']}")\n')
    assert airflowsql.run_changes(fixed, made) == []


def test_numbered_parameters_are_given_values():
    assert _found('conn.fetch("SELECT a FROM t WHERE id = ANY($1::int[]) AND dt >= $2", ids, cutoff)') == \
        ["SELECT a FROM t WHERE id = ANY('{1}'::int[]) AND dt >= '2024-01-05'"]
    assert _found('q = "CREATE FUNCTION f(int) RETURNS int AS $$ SELECT $1 $$ LANGUAGE sql"') == \
        ["CREATE FUNCTION f(int) RETURNS int AS $$ SELECT $1 $$ LANGUAGE sql"]


def test_a_first_page_skips_no_row():
    assert _found('cur.execute("SELECT a FROM t ORDER BY a LIMIT %s OFFSET %s", (n, at))') == \
        ["SELECT a FROM t ORDER BY a LIMIT '1' OFFSET 0"]


def test_a_batch_limit_filled_at_run_time_alone_makes_no_difference(postgres):
    paged = 'cur.execute("SELECT id FROM t WHERE at >= \'2024-01-01\' ORDER BY id LIMIT %s", (size,))'
    result = airflowrun.check(paged, _file("SELECT id FROM t WHERE at >= '2024-01-01' ORDER BY id LIMIT 1000"))
    assert result.status == airflowrun.STATEMENTS and "LIMIT" in result.detail, result.detail


def test_an_earlier_query_that_returns_other_rows_is_not_called_the_same(postgres):
    old = ["SELECT max(at) FROM a WHERE gone IS NOT NULL", "SELECT id FROM b WHERE id NOT IN (SELECT id FROM c WHERE id IS NOT NULL)"]
    new = ["SELECT max(at) FROM a WHERE gone IS NULL", "SELECT id FROM b WHERE NOT EXISTS (SELECT 1 FROM c WHERE c.id = b.id) AND id IS NOT NULL"]
    result = _check(old, new)
    assert result.status != airflowrun.NO_DIFFERENCE, result.detail


def test_for_update_over_an_aggregate_is_reported_as_rejected(postgres):
    result = _check(["SELECT max(v) FROM t WHERE k = 1"], ["SELECT max(v) FROM t WHERE k = 1 FOR UPDATE"])
    assert result.status == airflowrun.STATEMENTS and "FOR UPDATE" in result.detail, result.detail


def _tasks(body):
    return 'from airflow.decorators import dag, task\n@dag(schedule="@daily")\ndef load():\n' + textwrap.indent(textwrap.dedent(body), "    ")


def test_functions_used_as_tasks_are_paired_by_their_code_not_their_place():
    old = _tasks("""
        @task
        def extract():
            return fetch()
        @task
        def check(rows):
            assert rows
        """)
    new = _tasks("""
        @task
        def metadata():
            return describe()
        @task
        def pull():
            return fetch()
        @task
        def check_rows(rows):
            assert len(rows) > 1
        """)
    assert airflowsql.run_changes(old, new) == [
        "task extract is written as pull in the new file, with the same settings",
        "task check is written only in the old file", "task check_rows is written only in the new file",
        "task metadata is written only in the new file"]


def test_a_command_moved_from_a_function_to_an_operator_is_not_called_new():
    old = _tasks("""
        @task.bash
        def build():
            return "dbt run"
        """)
    new = _tasks('BashOperator(task_id="build", bash_command="dbt run")\n')
    assert airflowsql.run_changes(old, new) == ["task build kind: task.bash -> BashOperator"]


def test_a_task_written_once_is_compared_when_others_come_from_a_loop():
    old = ('with DAG("d") as dag:\n    BashOperator(task_id="check", bash_command="check")\n'
           '    for n in names():\n        BashOperator(task_id=f"load_{n}", bash_command="load")\n')
    new = old.replace('bash_command="check"', 'bash_command="check --all"')
    assert airflowsql.run_changes(old, new) == ["task check bash_command: 'check' -> 'check --all'"]


def test_a_task_decorator_that_names_its_id_is_one_task():
    old = _tasks('@task(task_id="load_it")\ndef one():\n    return 1\n')
    new = _tasks('@task(task_id="load_all")\ndef two():\n    return 2\n')
    assert airflowsql.run_changes(old, new) == ["task load_it is written only in the old file", "task load_all is written only in the new file"]


def test_a_written_task_is_called_added_only_when_the_other_file_never_names_it():
    loop = 'with DAG("d") as dag:\n    for n in names():\n        BashOperator(task_id=f"load_{n}", bash_command="load")\n'
    more = loop + '    BashOperator(task_id="archive", bash_command="go")\n'
    assert airflowsql.run_changes(loop, more) == ["task archive is written only in the new file"]
    assert airflowsql.run_changes(more, loop) == ["task archive is written only in the old file"]
    assert airflowsql.run_changes(loop + "# archive\n", more) == []


def test_a_connection_check_is_not_compared_with_a_write(postgres):
    result = _check(["SELECT current_database(), current_user"], ["INSERT INTO t (a) VALUES (1)"])
    assert result.status == airflowrun.STATEMENTS, result.detail


def test_values_cast_by_the_statement_are_filled_with_that_type(postgres):
    old = ["SELECT count(*) FROM runs WHERE kind = 'a'"]
    new = ["SELECT count(*) FROM runs WHERE kind = 'a' AND run_id = CAST(:run AS uuid) AND at >= CAST(:ws AS timestamptz)"]
    assert _check(old, new).status != airflowrun.UNVERIFIED


def test_a_wider_window_of_days_is_seen(postgres):
    query = "SELECT id FROM m WHERE seen_at >= NOW() - INTERVAL '%s days'"
    assert _check([query % 7], [query % 14]).status == airflowrun.DIFFERENT
    assert _check([query % 30], [query % 31]).status == airflowrun.DIFFERENT


def test_a_changed_value_that_no_row_separates_is_not_called_the_same(postgres):
    old = "SELECT id FROM m WHERE seen_at >= NOW() - INTERVAL '7 days'"
    new = "SELECT id FROM m WHERE seen_at >= (NOW() AT TIME ZONE 'UTC') - INTERVAL '7 days'"
    result = _check([old], [new])
    assert result.status == airflowrun.STATEMENTS, result.detail


def test_a_parameter_cast_to_a_moment_is_given_one():
    assert _found('cur.execute("DELETE FROM t WHERE c < %s::timestamptz", (end,))') == \
        ["DELETE FROM t WHERE c < '2024-01-05'::timestamptz"]
    assert _found('cur.execute("DELETE FROM t WHERE c < CAST(%s AS timestamp)", (end,))') == \
        ["DELETE FROM t WHERE c < CAST('2024-01-05' AS timestamp)"]


def test_counts_written_for_another_database_are_listed(postgres):
    result = _check(["SELECT count() AS n FROM t"], ["SELECT count() AS n, countIf(x = 1) AS m FROM t"])
    assert result.status == airflowrun.STATEMENTS, result.detail


def test_a_task_id_written_in_several_dags_is_compared_dag_by_dag():
    old = "".join(f'def {n}():\n    with DAG("{n}") as dag:\n        Ask(task_id="ask", prompt="{n}")\n' for n in ("one", "two"))
    new = old.replace('prompt="two"', 'prompt="two, by region"')
    assert airflowsql.run_changes(old, new) == ["task ask (in two) prompt: 'two' -> 'two, by region'"]


def test_a_column_type_that_changes_is_not_called_the_same(postgres):
    load = "INSERT INTO t (y) SELECT y FROM s"
    result = _check(["CREATE TABLE IF NOT EXISTS t (y INT NOT NULL)", load], ["CREATE TABLE IF NOT EXISTS t (y VARCHAR(10) NOT NULL)", load])
    assert result.status != airflowrun.NO_DIFFERENCE, result.detail


def test_a_statement_both_files_write_is_not_listed_however_often():
    pytest.importorskip("sqlglot")
    one = airflowsql.statements('hook.run("DELETE FROM t")\n')
    two = airflowsql.statements('hook.run("DELETE FROM t")\nhook.run("delete from t;")\n')
    assert airflowrun.changed(one, two) == ([], []) == airflowrun.changed(two, one)


def test_settings_handed_over_as_a_written_dictionary_are_read():
    old = 'config = {"dag_id": "d", "schedule": "0 0 * * 1"}\nwith DAG(**config) as dag:\n    pass\n'
    assert airflowsql.run_changes(old, old.replace("0 0", "0 2")) == ["schedule: '0 0 * * 1' -> '0 2 * * 1'"]


def test_the_command_a_bash_task_returns_is_compared():
    old = _tasks('EXE = "dbt"\n@task.bash\ndef build():\n    return "dbt run"\n')
    assert airflowsql.run_changes(old, old.replace('return "dbt run"', 'return "{} run".format(EXE)')) == []
    assert airflowsql.run_changes(old, old.replace('return "dbt run"', 'return f"{EXE} run --full-refresh"')) == \
        ["task build bash_command: 'dbt run' -> 'dbt run --full-refresh'"]


def test_a_task_is_called_removed_when_the_loop_could_not_make_it():
    loop = 'with DAG("d") as dag:\n    BashOperator(task_id="check_schema", bash_command="a")\n' \
           '    for n in names():\n        BashOperator(task_id=f"stg__{n}", bash_command="load")\n'
    new = loop.replace('"check_schema"', '"check_quality"').replace('stg__', 'stg_')
    assert airflowsql.run_changes(loop, new) == ["task check_schema is written only in the old file", "task check_quality is written only in the new file"]


def test_a_query_built_in_a_loop_is_not_listed_as_replacing_the_ones_written_out():
    pytest.importorskip("sqlglot")
    old = 'hook.run("SELECT * FROM staging.stg_orders")\nhook.run("SELECT * FROM staging.stg_sellers")\n'
    new = 'for t in names():\n    hook.run(f"SELECT * FROM staging.stg_{t}")\n'
    result = airflowrun.check(old, new)
    assert result.status == airflowrun.UNVERIFIED and not result.removed and not result.added, result.detail


def test_a_changed_word_in_a_command_with_a_run_time_part_is_named():
    old = 'import os\nHOME = os.environ["H"]\nHOME = HOME or "/x"\nwith DAG("d") as dag:\n' \
          '    BashOperator(task_id="t", bash_command=f"run --select a --dir {HOME}")\n'
    assert airflowsql.run_changes(old, old.replace("--select a", "--select a b")) == ["task t bash_command is written differently"]
    assert airflowsql.run_changes(old, old.replace("{HOME}", "{HOME}/")) == ["task t bash_command is written differently"]
    assert airflowsql.run_changes(old, old) == []


def test_a_parameter_added_is_named_whatever_it_holds():
    old = 'with DAG("d", params={"a": 1}) as dag:\n    pass\n'
    new = 'def make(choices):\n    with DAG("d", params={"a": 1, "env": Param(choices[0])}) as dag:\n        pass\n'
    assert airflowsql.run_changes(old, new) == ["params.env is written only in the new file"]


def test_a_renamed_run_time_table_beside_quoted_parts_is_seen_as_filled_alike():
    pytest.importorskip("sqlglot")
    one = airflowsql.statements('hook.run(f"COPY tmp_{name} FROM \'{uri}\'")\n')
    two = airflowsql.statements('hook.run(f"COPY {table} FROM \'{uri}\'")\n')
    gone, came = airflowrun.changed(one, two)
    assert airflowrun._filled_alike(gone, came) == ([], [], True)


def test_sql_written_in_a_message_line_is_not_taken_as_run():
    source = ('def text(relation, name):\n'
              '    lines = [f"run {name}"]\n'
              '    lines.append(f"  select * from {relation}")\n'
              '    return "\\n".join(lines)\n')
    assert airflowsql.statements(source) == []
    assert len(airflowsql.statements('queries = []\nqueries.append("select * from t")\n')) == 1


def test_a_column_the_sql_gives_no_name_is_not_named():
    witness = {"old": {"returned": (("count",), [(0,)])}, "new": {"returned": (("n",), [(0,)])}}
    queries = ["SELECT COUNT(*) FROM t", "SELECT COUNT(*) AS n FROM t"]
    assert airflowrun._column_change(witness, queries) == \
        "the columns returned changed (returned only by the old: an unnamed count(...) column; returned only by the new: n)"


def test_a_statement_run_in_a_loop_in_both_files_may_stand_for_ones_written_out():
    pytest.importorskip("sqlglot")
    loop = 'def f(cur, table):\n    cur.execute(f"TRUNCATE {table}")\n'
    old = airflowsql.statements(loop + 'cur.execute("TRUNCATE silver.sales")\ncur.execute("TRUNCATE silver.stock")\n')
    new = airflowsql.statements(loop)
    gone, came = airflowrun.changed(old, new)
    assert airflowrun._filled_alike(gone, came, old, new) == ([], [], True)
    inserts = airflowsql.statements('hook.run("INSERT INTO s.t (a, b) VALUES (%s, %s)", p)\n')
    listed = airflowsql.statements('cur.execute(f"INSERT INTO {t} ({cols}) VALUES %s", rows)\n')
    assert airflowrun._filled_alike(inserts, [], inserts, listed) == ([], [], True)


@pytest.mark.parametrize("old, new", [
    ('"start_date": datetime(2025, 8, 1, 0, 0, tz=TZ)', '"start_date": datetime(2025, 8, 1, tz=TZ)'),
    ('"start_date": datetime(year=2025, month=8, day=1)', '"start_date": datetime(2025, 8, 1)'),
    ('"depends_on_past": False', '"owner": "x"'),
])
def test_the_same_setting_written_differently_is_not_a_change(old, new):
    source = 'with DAG("d", default_args={{"owner": "x", {}}}) as dag:\n    pass\n'
    assert airflowsql.run_changes(source.format(old), source.format(new)) == []


def test_a_cron_preset_and_its_cron_line_are_one_schedule():
    source = 'with DAG("d", schedule={!r}) as dag:\n    pass\n'
    assert airflowsql.run_changes(source.format("@daily"), source.format("0 0 * * *")) == []
    assert airflowsql.run_changes(source.format("@daily"), source.format("0 1 * * *")) != []


def test_a_task_added_is_named_when_the_rows_do_not_differ(postgres):
    old = ('with DAG("d") as dag:\n    SQLExecuteQueryOperator(task_id="a", sql="DELETE FROM t WHERE x > 1")\n')
    new = old.replace("x > 1", "1 < x") + '    BashOperator(task_id="b", bash_command="dbt run")\n'
    result = airflowrun.check(old, new)
    assert result.status == airflowrun.NO_DIFFERENCE
    assert result.changes == ["task b is written only in the new file"] and "task b is written only in the new file" in result.detail


def test_a_task_is_not_called_removed_when_a_helper_may_make_it():
    old = ('from airflow.decorators import dag\n@dag()\ndef f():\n'
           '    BashOperator(task_id="dbt_run", bash_command="dbt run")\nf()\n')
    new = 'from airflow.decorators import dag\nfrom include.dbt import run_test\n@dag()\ndef f():\n    run_test("x")\nf()\n'
    assert airflowsql.run_changes(old, new) == []
    assert airflowsql.run_changes(new, old) == []


@pytest.mark.parametrize("old, new", [
    ("timedelta(minutes=5)", "pendulum.duration(minutes=5)"),
    ("timedelta(hours=1)", "timedelta(minutes=60)"),
    ("datetime(2024, 1, 1)", "pendulum.datetime(2024, 1, 1, tz='UTC')"),
])
def test_one_value_in_other_words_is_not_a_change(old, new):
    source = 'with DAG("d", default_args={{"retry_delay": {}}}) as dag:\n    pass\n'
    assert airflowsql.run_changes(source.format(old), source.format(new)) == []


def test_a_longer_span_is_a_change():
    source = 'with DAG("d", default_args={{"retry_delay": {}}}) as dag:\n    pass\n'
    assert airflowsql.run_changes(source.format("timedelta(minutes=5)"), source.format("timedelta(minutes=50)"))


def test_a_call_inside_a_task_function_does_not_hide_a_removed_task():
    old = ('from airflow.decorators import dag, task\nfrom include.io import save\n@dag()\ndef f():\n'
           '    BashOperator(task_id="a", bash_command="x")\n    @task\n    def b():\n        save(1)\n    b()\nf()\n')
    new = old.replace('    BashOperator(task_id="a", bash_command="x")\n', '')
    assert airflowsql.run_changes(old, new) == ["task a is written only in the old file"]


def test_a_name_and_the_call_it_holds_fill_in_alike():
    one = airflowsql.statements('hook.run(f"SELECT a FROM t WHERE {span(x)}")\n')
    two = airflowsql.statements('c = span(x)\nhook.run(f"SELECT a FROM t WHERE {c}")\n')
    assert [s.text for s in one] == [s.text for s in two]


def test_a_statement_moved_into_a_module_is_not_called_removed():
    pytest.importorskip("sqlglot")
    old = 'hook.run("CREATE TABLE t (a int)")\n'
    new = 'from ingestion.load import ensure_sql\nhook.run(ensure_sql("t"))\n'
    for first, second in ((old, new), (new, old)):
        result = airflowrun.check(first, second)
        assert result.status == airflowrun.UNVERIFIED
        assert not result.removed and not result.added
    assert airflowsql.outside_sql('x.run("queries/a.sql")\n') == {"queries/a.sql"}
    assert airflowsql.outside_sql('from airflow.hooks import H\nH().run("SELECT 1")\n') == set()


def test_a_model_class_or_a_query_runner_is_not_taken_for_sql_from_elsewhere():
    assert airflowsql.outside_sql('from app.models import User\nsession.query(User)\n') == set()
    assert airflowsql.outside_sql('from app.db import execute_query\nexecute_query("SELECT 1")\n') == set()
    assert airflowsql.outside_sql('from databricks import sql\nsql.connect()\n') == set()


def test_changed_text_that_holds_sql_but_is_not_read_is_said():
    pytest.importorskip("sqlglot")
    old = 'a = "SELECT 1 FROM t"\nscript = "SET NOCOUNT ON run: SELECT a FROM t WHERE b"\nh.run(a)\n'
    result = airflowrun.check(old, old.replace("SELECT a FROM", "SELECT c FROM"))
    assert "was not read" in result.detail


def test_a_setting_whose_value_is_not_written_out_is_only_said_to_be_written_differently():
    source = 'from x import team\nwith DAG("d", default_args={{"on_failure_callback": {}}}) as dag:\n    pass\n'
    assert airflowsql.run_changes(source.format("team.a"), source.format("team.b")) == \
        ["default_args.on_failure_callback is written differently: team.a -> team.b"]
    source = 'with DAG("d", default_args={{"retries": {}}}) as dag:\n    pass\n'
    assert airflowsql.run_changes(source.format(1), source.format(2)) == ["default_args.retries: 1 -> 2"]
