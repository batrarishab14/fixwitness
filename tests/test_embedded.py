"""SQL inside Airflow DAGs: what is decided (SAME, DIFFERS) and what must be refused."""
import pytest

pytest.importorskip("sqlglot")
pytest.importorskip("duckdb")
from fixwitness import embedded, pglocal, pysql  # noqa: E402

SCHEMA = "create table orders (id integer, amount decimal(10,2), status text, d date, created timestamp);"

DAG = '''
from airflow import DAG
from airflow.providers.common.sql.operators.sql import SQLExecuteQueryOperator
from airflow.providers.postgres.operators.postgres import PostgresOperator
from airflow.providers.postgres.hooks.postgres import PostgresHook

with DAG("daily_orders", schedule="@daily") as dag:
    load = SQLExecuteQueryOperator(
        task_id="load",
        conn_id="warehouse",
        sql="""{sql}""",
    )
'''


def dag(sql: str, base: str = DAG) -> str:
    return base.replace("{sql}", sql)


def check(old, new, dialect="duckdb", schema=SCHEMA, base=DAG, n=60, **kw):
    return embedded.check_py(dag(old, base), dag(new, base), dialect, schema, max_inputs=n, **kw)


def refused(rec, words):
    assert rec["status"] == "UNVERIFIED", rec
    assert words in rec["reason"], rec["reason"]


@pytest.fixture
def no_engine(monkeypatch):
    """The engine agrees with everything: a refusal must come from the rules here, not from luck in the run."""
    calls = []

    def fake(old, new, dialect, *a):
        calls.append((old, new, dialect))
        return {"status": "SAME", "reason": "fake", "engine": "fake", "record": {}}
    monkeypatch.setattr(embedded, "_engine_run", fake)
    return calls


Q = "SELECT id, amount FROM orders WHERE amount > 40"
SAME = "SELECT id, amount FROM orders WHERE 40 < amount"
DIFF = "SELECT id, amount FROM orders WHERE amount >= 40"


# ---------------------------------------------------------------- decided

def test_equal_and_different_queries():
    rec = check(Q, SAME)
    assert rec["status"] == "SAME" and rec["engine"] == "duckdb" and rec["pairs"][0]["status"] == "SAME"
    rec = check(Q, DIFF)
    assert rec["status"] == "DIFFERS" and rec["owner"] == "module"
    assert "40" in rec["input_tables"]["orders"] and rec["old_result"] != rec["new_result"]


def test_no_sql_is_left_to_the_caller():
    src = "import pandas as pd\ndef f(df):\n    return df[df.a > 1]\n"
    assert embedded.check_py(src, src.replace("> 1", "> 2"), None) is None


def test_name_bound_once_and_hook_in_a_function():
    src = '''
import pandas as pd
def extract(con):
    sql = "%s"
    return pd.read_sql(sql, con)
'''
    rec = embedded.check_py(src % Q, src % DIFF, "duckdb", SCHEMA, max_inputs=60)
    assert rec["status"] == "DIFFERS" and rec["owner"] == "extract"
    assert embedded.check_py(src % Q, src % SAME, "duckdb", SCHEMA, max_inputs=60)["status"] == "SAME"


def test_comment_only_change_in_sql():
    assert check(Q, "-- keep big ones\n" + Q + ";")["status"] == "SAME"


def _need_postgres():
    pytest.importorskip("psycopg")
    try:
        pglocal.find_bin()
    except pglocal.Unavailable:
        pytest.skip("no local Postgres")


PG = DAG.replace("SQLExecuteQueryOperator(", "PostgresOperator(").replace('conn_id="warehouse"', 'postgres_conn_id="postgres_dw"')
SCRIPT = """
BEGIN;
DELETE FROM mart.daily WHERE d = '{{ ds }}';
INSERT INTO mart.daily (id, amount)
SELECT id, amount FROM orders WHERE d = '{{ ds }}' AND amount > 40;
COMMIT;
"""


def test_postgres_script_with_insert_and_run_date():
    _need_postgres()
    rec = check(SCRIPT, SCRIPT.replace("amount > 40", "40 < amount"), None, base=PG)
    assert rec["status"] == "SAME" and rec["engine"].startswith("postgres 1") and "run dates" in rec["reason"]
    rec = check(SCRIPT, SCRIPT.replace("amount > 40", "amount >= 40"), None, base=PG)
    assert rec["status"] == "DIFFERS" and rec["input_tables"]


# ---------------------------------------------------------------- SAME only when nothing else changed

def test_any_other_python_change_blocks_same(no_engine):
    old, new = dag(Q), dag(SAME)
    assert embedded.check_py(old, new, "duckdb")["status"] == "SAME"
    refused(embedded.check_py(old, new.replace("@daily", "@hourly"), "duckdb"), "Python code outside")
    refused(embedded.check_py(old, new + "\nload.retries = 1\n", "duckdb"), "Python code outside")


def test_other_python_change_still_reports_a_difference():
    rec = embedded.check_py(dag(Q), dag(DIFF).replace("@daily", "@hourly"), "duckdb", SCHEMA, max_inputs=60)
    assert rec["status"] == "DIFFERS" and "Python code outside" in rec["reason"]


def test_mask_is_by_position_not_by_text(no_engine):
    # the same text also stands in a place that is not a SQL argument: its change must not be masked
    extra = '\nNOTE = """{sql}"""\n'
    refused(check(Q, SAME, base=DAG + extra), "Python code outside")


def test_swapped_queries_are_not_same(no_engine, monkeypatch):
    base = DAG + '\nother = SQLExecuteQueryOperator(task_id="b", conn_id="w", sql="""{b}""")\n'
    old = base.replace("{sql}", Q).replace("{b}", "SELECT id FROM orders")
    new = base.replace("{sql}", "SELECT id FROM orders").replace("{b}", Q)
    monkeypatch.undo()
    assert embedded.check_py(old, new, "duckdb", SCHEMA, max_inputs=40)["status"] == "DIFFERS"


def test_every_changed_query_must_be_same():
    base = DAG + '\nother = SQLExecuteQueryOperator(task_id="b", conn_id="w", sql="""{b}""")\n'
    old = base.replace("{sql}", Q).replace("{b}", "SELECT id, now() AS t FROM orders")
    new = base.replace("{sql}", SAME).replace("{b}", "SELECT id, now() AS t FROM orders WHERE true")
    rec = embedded.check_py(old, new, "duckdb", SCHEMA, max_inputs=40)
    assert [p["status"] for p in rec["pairs"]] == ["SAME", "UNVERIFIED"]
    refused(rec, "depends on when")


def test_no_changed_sql_is_never_same(no_engine):
    refused(embedded.check_py(dag(Q), "# note\n" + dag(Q), "duckdb"), "nothing to run")
    refused(embedded.check_py(dag(Q), dag(Q).replace('"warehouse"', '"other"'), "duckdb"), "Python code outside")


# ---------------------------------------------------------------- the string must be the whole SQL

@pytest.mark.parametrize("arg", [
    '"""{sql}""" + " LIMIT 5"', '"""{sql} AND id = {x}""".format(x=1)', '"""{sql} AND id = %d""" % 3',
    '"""{sql}""".replace("orders", "o2")', '["""{sql}"""]', 'text("""{sql}""")'])
def test_computed_sql_is_refused(no_engine, arg):
    refused(check(Q, SAME, base=DAG.replace('"""{sql}"""', arg)), "computed")


@pytest.mark.parametrize("more", [
    "print(QUERY)", "QUERY = QUERY + ' LIMIT 1'", "QUERY += ' LIMIT 1'", "def f(QUERY):\n    pass", "for QUERY in []:\n    pass"])
def test_name_used_or_bound_elsewhere_is_refused(no_engine, more):
    base = 'QUERY = """{sql}"""\n' + DAG.replace('"""{sql}"""', "QUERY")
    assert check(Q, SAME, base=base)["status"] == "SAME"
    refused(check(Q, SAME, base=base + "\n" + more + "\n"), "bound more than once")


def test_name_reachable_through_locals_is_refused(no_engine):
    base = 'QUERY = """{sql}"""\n' + DAG.replace('"""{sql}"""', "QUERY") + "\nprint(globals())\n"
    refused(check(Q, SAME, base=base), "bound more than once")


def test_unknown_or_redefined_operator_is_not_trusted(no_engine):
    refused(check(Q, SAME, base=DAG + "\nclass SQLExecuteQueryOperator:\n    pass\n"), "Python code outside")
    refused(check(Q, SAME, base=DAG.replace("airflow.providers.common.sql.operators.sql", "plugins.ops")), "Python code outside")
    refused(check(Q, SAME, base=DAG.replace("load = SQL", "load = plugins.SQL")), "Python code outside")
    ok = "from airflow.providers.common.sql.operators import sql\n" + DAG.replace("load = SQL", "load = sql.SQL")
    assert check(Q, SAME, base=ok)["status"] == "SAME"


def test_verify_sql_alone_is_not_enough_for_same():
    # no input of the plain generator holds an amount between 40 and 41
    rec = check(Q, "SELECT id, amount FROM orders WHERE amount >= 41", n=200)
    assert rec["status"] != "SAME"


def test_a_difference_on_a_later_run_date_is_still_found():
    a = "SELECT id FROM orders WHERE d >= DATE '{{ ds }}'"
    b = "SELECT id FROM orders WHERE d >= DATE '{{ ds }}' AND d >= date_trunc('week', DATE '{{ ds }}' + 1)"
    assert check(a, b)["status"] == "DIFFERS"      # only when the run date is a Sunday


# ---------------------------------------------------------------- placeholders, driver markers, parameters

def test_placeholders_of_different_expressions_never_collide():
    texts = set()
    for e in ("a.b", "a_b", "a__b", "A_b", "a['b']", "a", "A", "a" * 40 + "1", "a" * 40 + "2"):
        t, = pysql.extract(f'q = f"SELECT x, y, z FROM {{{e}}} WHERE x = 1 AND y > 2"')
        assert not t.refused
        texts.add(t.text.lower())
    assert len(texts) == 9


F = '''
from airflow.providers.postgres.hooks.postgres import PostgresHook
def pull(t, cfg, cfg_t, status):
    hook = PostgresHook(postgres_conn_id="postgres_dw")
    return hook.get_records(f"{sql}")
'''


def test_fstring_tables(no_engine):
    rec = check("SELECT a FROM {t} WHERE a > 1", "SELECT a FROM {t} WHERE 1 < a", None, base=F)
    assert rec["status"] == "SAME" and "{t} is a plain table name" in rec["reason"] and no_engine[0][2] == "postgres"
    refused(check("SELECT a FROM {cfg.t} WHERE a > 1", "SELECT a FROM {cfg_t} WHERE a > 1", None, base=F), "f-string values changed")
    refused(check("SELECT a FROM {t} WHERE b = '{status}'", "SELECT a FROM {t} WHERE '{status}' = b", None, base=F), "f-string value inside")
    refused(check("SELECT extract(day FROM {t}) FROM o WHERE a > 1", "SELECT extract(day FROM {t}) FROM o WHERE 1 < a", None, base=F),
            "something other than a table name")


@pytest.mark.parametrize("cond", ["id = %s", "id = %(x)s", "status LIKE 'a%%'", "id = :x", "id = ${x}", "id = ?"])
def test_driver_markers_are_refused(no_engine, cond):
    rec = check(f"{Q} AND {cond}", f"{SAME} AND {cond}")
    assert rec["status"] == "UNVERIFIED" and "parameter" in rec["reason"]


def test_parameters_argument_is_refused(no_engine):
    for extra in ("parameters={'x': 1},", "**common,"):
        refused(check(Q, SAME, base=DAG.replace('conn_id="warehouse",', 'conn_id="warehouse", ' + extra)), "parameters")
    refused(check(Q, SAME, base=DAG + "\nARGS = {'parameters': [1]}\n"), "parameters")
    src = 'import pandas as pd\ndef f(con, p):\n    return pd.read_sql("{sql}", con, params=p)\n'
    refused(check(Q, SAME, base=src), "parameters")
    refused(check(Q, SAME, base=F.replace('f"{sql}"', '"{sql}", (1,)')), "parameters")


# ---------------------------------------------------------------- Jinja

@pytest.mark.parametrize("j", ["{% if x %} AND id = 1 {% endif %}", "AND id = {{ params.x }}", "AND status = '{{ var.value.s }}'",
                               "AND d = '{{ macros.ds_add(ds, 1) }}'", "{# note #}"])
def test_other_jinja_is_refused(no_engine, j):
    refused(check(f"{Q} {j}", f"{SAME} {j}"), "Jinja")


def test_macro_must_fill_a_whole_string_outside_comments(no_engine):
    for t in ("{q} AND d >= '{{ ds }} 00:00:00'", "{q} AND id > {{ ds_nodash }}"):
        refused(check(t.replace("{q}", Q), t.replace("{q}", SAME)), "whole quoted string")
    refused(check(Q + " -- {{ ds }}", SAME + " -- {{ ds }}"), "comment")


def test_macros_must_match_and_hooks_do_not_render(no_engine):
    refused(check(Q + " AND d = '{{ ds }}'", Q + " AND d = '{{ next_ds }}'"), "macros differ")
    refused(check(Q + " AND d = '{{ ds }}' AND d < '{{ data_interval_start | ds }}'",
                  SAME + " AND d = '{{ ds }}' AND d < '{{ data_interval_start | ds }}'"), "different dates")
    refused(check(Q + " AND d = '{{{{ ds }}}}'", SAME + " AND d = '{{{{ ds }}}}'", None, base=F), "hook call")
    refused(check(Q + " AND d = '{{ ds }}'", SAME + " AND d = '{{ ds }}'",
                  base=DAG.replace('schedule="@daily"', "user_defined_macros={'ds': 1}")), "its own Jinja")


def test_run_date_is_varied_not_one_fixed_literal():
    a, b = "SELECT id FROM orders WHERE d >= DATE '{{ ds }}'", "SELECT id FROM orders WHERE d >= date_trunc('month', DATE '{{ ds }}')"
    assert check(a, b)["status"] == "DIFFERS"
    # equal in the middle of a month, different on its last day
    a = "SELECT id FROM orders WHERE d = DATE '{{ ds }}' + 1"
    b = "SELECT id FROM orders WHERE d = DATE '{{ ds }}' + 1 AND date_trunc('month', d) = date_trunc('month', DATE '{{ ds }}')"
    assert check(a, b)["status"] == "DIFFERS"


def test_run_date_is_also_tried_around_fixed_dates():
    a = "SELECT id FROM orders WHERE d >= DATE '{{ ds }}'"
    rec = check(a, a + " AND d >= DATE '2019-06-01'")
    assert rec["status"] == "DIFFERS" and "2019-0" in rec["reason"]


@pytest.mark.parametrize("cond", ["DATE '{{ ds }}' > DATE '2030-01-01'", "extract(day FROM DATE '{{ ds }}') = 9",
                                  "d >= greatest(DATE '{{ ds }}', DATE '2020-01-01')"])
def test_condition_on_the_run_date_alone_is_refused(no_engine, cond):
    refused(check(f"{Q} AND {cond}", f"{SAME} AND {cond}"), "a few dates cannot stand for all")


def test_interval_of_one_day_is_not_assumed():
    a = "SELECT id FROM orders WHERE d >= DATE '{{ ds }}' AND d < DATE '{{ next_ds }}'"
    b = "SELECT id FROM orders WHERE d = DATE '{{ ds }}' AND d < DATE '{{ next_ds }}'"
    refused(check(a, b, n=12), "interval is not one day")


# ---------------------------------------------------------------- engine

def test_engine_must_be_named(no_engine):
    refused(check(Q, SAME, None), "--dialect")
    refused(check(Q, SAME, None, base=PG.replace("postgres_dw", "warehouse")), "Redshift")
    refused(check(Q, SAME, None, base=PG.replace("postgres_dw", "redshift_pg")), "Redshift")
    refused(check(Q, SAME, "snowflake", base=PG), "does not fit")
    assert check(Q, SAME, None, base=PG)["status"] == "SAME" and no_engine[-1][2] == "postgres"
    sf = DAG.replace("SQLExecuteQueryOperator", "SnowflakeOperator")
    assert check(Q, SAME, None, base=sf)["status"] == "SAME" and no_engine[-1][2] == "snowflake"


def test_bigquery_legacy_sql_is_refused(no_engine):
    bq = DAG.replace("SQLExecuteQueryOperator", "BigQueryExecuteQueryOperator")
    refused(check(Q, SAME, None, base=bq), "legacy SQL")
    assert check(Q, SAME, None, base=bq.replace('conn_id="warehouse"', "use_legacy_sql=False"))["status"] == "SAME"


def test_missing_spark_is_no_verdict(monkeypatch):
    import sys

    import fixwitness
    monkeypatch.setitem(sys.modules, "fixwitness.sparkverify", None)
    monkeypatch.delattr(fixwitness, "sparkverify", raising=False)   # another test may have imported it already
    rec = check(Q, SAME, None, base=DAG.replace("SQLExecuteQueryOperator", "DatabricksSqlOperator"))
    refused(rec, "Spark")


def test_unmeasured_dialect_keeps_the_dialect_gate():
    assert check(Q, SAME, "trino")["status"] == "UNVERIFIED"


# ---------------------------------------------------------------- scripts and INSERT

INS = "DELETE FROM mart.t WHERE id = 1; INSERT INTO mart.t (id, amount) {q}"


def test_only_the_changed_select_is_run(no_engine):
    rec = check(INS.replace("{q}", Q), INS.replace("{q}", SAME))
    assert rec["status"] == "SAME" and no_engine == [(Q, SAME, "duckdb")]


@pytest.mark.parametrize("old,new,why", [
    (INS, INS.replace("id = 1", "id = 2"), "more than one SQL statement"),
    (INS, INS.replace("(id, amount)", "(amount, id)"), "head changed"),
    (INS, INS.replace("INTO mart.t", "INTO mart.u"), "head changed"),
    (INS, INS + "; DELETE FROM mart.t", "number of SQL statements"),
    ("SET search_path = a; " + INS,) * 2 + ("SET",),
    ("USE DATABASE b; " + INS,) * 2 + ("USE",),
    ("CREATE FUNCTION f() RETURNS int AS 'select 1' LANGUAGE sql; " + INS,) * 2 + ("CREATE FUNCTION",),
    ("CREATE TEMP TABLE orders AS SELECT 1; " + INS,) * 2 + ("CREATE TEMP",),
    ("SELECT set_config('a', 'b', false); " + INS,) * 2 + ("SELECT",),
    ("CREATE TEMP TABLE x AS {q}",) * 2 + ("not temporary",),
    (INS + " ON CONFLICT (id) DO NOTHING",) * 2 + ("ON CONFLICT",),
    (INS + " RETURNING id",) * 2 + ("RETURNING",),
    ("CREATE TABLE a (id int); CREATE TABLE x AS {q}",) * 2 + ("after DROP",),
    ("UPDATE t SET a = 1 WHERE id IN ({q})",) * 2 + ("changed statement is UPDATE",),
])
def test_scripts_that_must_be_refused(no_engine, old, new, why):
    refused(check(old.replace("{q}", Q), new.replace("{q}", SAME)), why)
    assert not no_engine


def test_difference_on_a_table_the_script_itself_fills_is_not_claimed():
    t = "INSERT INTO orders SELECT * FROM raw WHERE amount > 0; INSERT INTO mart.t {q}"
    refused(check(t.replace("{q}", "SELECT id FROM orders"), t.replace("{q}", "SELECT id FROM orders WHERE amount > 0")),
            "other statements of the script write")


def test_drop_and_create_table_as():
    t = "DROP TABLE IF EXISTS mart.t; CREATE TABLE mart.t AS {q}"
    assert check(t.replace("{q}", Q), t.replace("{q}", SAME))["status"] == "SAME"
    assert check(t.replace("{q}", Q), t.replace("{q}", DIFF))["status"] == "DIFFERS"


def test_renamed_output_column_in_insert_is_by_position():
    a, b = "INSERT INTO t (x) SELECT id AS a FROM orders", "INSERT INTO t (x) SELECT id AS b FROM orders"
    assert check(a, b)["status"] == "SAME"
    assert check(a[18:], b[18:])["status"] == "DIFFERS"


# ---------------------------------------------------------------- the query itself

@pytest.mark.parametrize("old,new,why", [
    (Q, SAME.replace("orders", "orders_v2"), "same rows"),
    ("SELECT id FROM a.orders", "SELECT x.id FROM a.orders x JOIN b.orders y ON x.id = y.id", "two different names"),
    (Q + " AND d >= current_date", SAME + " AND d >= current_date", "depends on when"),
    (Q + " ORDER BY id", SAME, "ORDER BY changed"),
])
def test_queries_that_must_be_refused(no_engine, old, new, why):
    refused(check(old, new), why)


def test_guessed_types_do_not_give_same():
    a, b = "SELECT id FROM orders WHERE CAST(created AS DATE) <= DATE '2024-05-15'", "SELECT id FROM orders WHERE created <= DATE '2024-05-15'"
    refused(check(a, b, schema=None), "pass --schema")
    refused(check("SELECT id FROM orders WHERE amt > 40", "SELECT id FROM orders WHERE amt >= 41", schema=None), "pass --schema")
    rec = check(Q, SAME, schema=None)
    assert rec["status"] == "SAME" and "GUESSED" in rec["reason"]


def test_time_budget_gives_no_verdict():
    refused(check(Q, SAME, budget_s=0), "time budget")


def test_broken_python_is_no_verdict():
    refused(embedded.check_py(dag(Q), dag(SAME) + "\ndef (", "duckdb"), "could not be read")


# ---------------------------------------------------------------- BigQueryInsertJobOperator

JOB = '''from airflow.providers.google.cloud.operators.bigquery import BigQueryInsertJobOperator

load = BigQueryInsertJobOperator(task_id="load", configuration={"query": {"query": """{sql}""", "useLegacySql": False}})
'''


def job(old, new, base=JOB):
    return embedded.check_py(dag(old, base), dag(new, base), "bigquery", SCHEMA, max_inputs=60)


def test_bigquery_insert_job_query_is_checked():
    assert job(Q, SAME)["status"] == "SAME"
    rec = job(Q, DIFF)
    assert rec["status"] == "DIFFERS" and rec["pairs"][0]["task"] == "BigQueryInsertJobOperator(load)"


@pytest.mark.parametrize("settings, words", [
    ('"useLegacySql": True', "legacy"),
    ('"priority": "BATCH"', "legacy"),
    ('"useLegacySql": False, "queryParameters": [], "parameterMode": "NAMED"', "query parameters"),
])
def test_bigquery_job_settings_that_block_a_verdict(no_engine, settings, words):
    base = JOB.replace('"useLegacySql": False', settings)
    refused(job(Q, SAME, base), words)


@pytest.mark.parametrize("conf", [
    'configuration={"query": {"query": """{sql}""", "useLegacySql": False, **extra}}',
    'configuration={"query": {"query": """{sql}""", "useLegacySql": False}, **extra}',
    'configuration=build({"query": {"query": """{sql}""", "useLegacySql": False}})',
    'configuration={"query": {"query": "SELECT 1 FROM t", "query": """{sql}""", "useLegacySql": False}}',
])
def test_bigquery_job_configuration_that_is_not_written_out_is_not_trusted(no_engine, conf):
    start = JOB.index("configuration=")
    base = JOB[:start] + conf + ")\n"
    assert job(Q, SAME, base)["status"] == "UNVERIFIED" and not no_engine


def test_sql_changed_outside_a_known_call_says_so(no_engine):
    base = JOB + '\nWANT = {"test": {"query": """{sql}"""}}\n'.replace("{sql}", "{q}")
    rec = embedded.check_py(base.replace("{sql}", Q).replace("{q}", Q), base.replace("{sql}", Q).replace("{q}", DIFF),
                            "bigquery", SCHEMA)
    refused(rec, "not known how it runs")
