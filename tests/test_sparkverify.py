"""verify --spark-local: what is refused, and (where pyspark and Java are installed) what is decided."""
import pytest

pytest.importorskip("sqlglot")
from fixwitness import sparkrun, sparkverify  # noqa: E402
from fixwitness.sparkverify import Refused, review, verify_spark  # noqa: E402

SCHEMA = """create table orders (id bigint not null, cust string, amount decimal(10,2), qty int, ts timestamp, tn timestamp_ntz,
            d date, x double)"""
needs_spark = pytest.mark.skipif(not sparkverify.available(), reason="needs pyspark and Java")


_ROUND = ("select id, round(x, 1) as r from orders", "select id, bround(x, 1) as r from orders")   # they differ on exact halves only


def check(old, new, schema=SCHEMA, **kw):
    return verify_spark(old, new, schema, max_inputs=60, **kw)


# ---- refused before anything runs

@pytest.mark.parametrize("sql", [
    "MERGE INTO t USING s ON t.a = s.a WHEN MATCHED THEN DELETE",
    "INSERT INTO t SELECT * FROM s", "CREATE TABLE u (a int) USING delta", "SET spark.sql.ansi.enabled = false",
    "SELECT a FROM t; SELECT b FROM t", "OPTIMIZE t", "DELETE FROM t",
    "SELECT * FROM t VERSION AS OF 3", "SELECT * FROM t TIMESTAMP AS OF '2024-01-01'", "SELECT * FROM t@v3",
    "SELECT * FROM t TABLESAMPLE (10 PERCENT)", "SELECT TRANSFORM(a) USING 'cat' AS (b) FROM t",
    "SELECT * FROM parquet.`/etc/x`", "SELECT * FROM delta.`/x`", "SELECT * FROM read_files('/x')",
    "SELECT * FROM system.information_schema.tables", "SELECT '${env:HOME}' FROM t", "SELECT a FROM t WHERE a = :p",
    "SELECT my_udf(a) FROM t", "SELECT c.s.my_udf(a) FROM t", "SELECT `my udf`(a) FROM t", "SELECT ai_query('m', a) FROM t",
    "SELECT rand() FROM t", "SELECT uuid() FROM t", "SELECT current_date FROM t", "SELECT current_timestamp() FROM t",
    "SELECT now() FROM t", "SELECT current_user() FROM t", "SELECT user FROM t", "SELECT unix_timestamp() FROM t",
    "SELECT monotonically_increasing_id() FROM t", "SELECT input_file_name() FROM t", "SELECT DATE 'today' FROM t",
    "SELECT cast(a AS varchar(3)) FROM t", "SELECT a FROM t SORT BY a", "SELECT approx_count_distinct(a) FROM t",
    "SELECT java_method('java.lang.System', 'exit', 1) FROM t", "SELECT repeat(a, 2000000000) FROM t",
    "SELECT lpad(a, 2000000000, 'x') FROM t", "SELECT a FROM t |> WHERE a > 1", "SELECT transform(a, v -> v + 1) FROM t",
])
def test_refused_with_a_reason(sql):
    with pytest.raises(Refused) as exc:
        review(sql)
    assert len(str(exc.value)) > 8
    assert verify_spark(sql, sql + " ", SCHEMA)["status"] == "UNSURE"


@pytest.mark.parametrize("sql", [
    "SELECT first(a) FROM t", "SELECT any_value(a) FROM t GROUP BY b", "SELECT collect_list(a) FROM t",
    "SELECT concat_ws(',', collect_set(a)) FROM t", "SELECT a FROM t LIMIT 3", "SELECT a FROM t ORDER BY b LIMIT 3",
    "SELECT a, b AS a2 FROM t ORDER BY a LIMIT 3", "SELECT row_number() OVER (PARTITION BY a ORDER BY b) FROM t",
    "SELECT lag(a) OVER (ORDER BY b) FROM t", "SELECT sum(a) OVER (ORDER BY b ROWS BETWEEN 1 PRECEDING AND CURRENT ROW) FROM t",
    "SELECT max_by(a, b) FROM t", "SELECT row_number() OVER w FROM t WINDOW w AS (ORDER BY b)",
    "SELECT row_number() OVER (ORDER BY sum(a)) FROM t GROUP BY b",
    "SELECT row_number() OVER (ORDER BY b), row_number() OVER (ORDER BY sum(a)) FROM t GROUP BY b",
    "SELECT sort_array(collect_list(a)) OVER (ORDER BY b), first(c) FROM t",
])
def test_order_dependent_constructs_can_never_pass(sql):
    assert review(sql)[1]


@pytest.mark.parametrize("sql", [
    "SELECT rank() OVER (PARTITION BY a ORDER BY b) FROM t", "SELECT sum(a) OVER (PARTITION BY b) FROM t",
    "SELECT sum(a) OVER (ORDER BY b) FROM t", "SELECT sort_array(collect_set(a)) FROM t",
    "SELECT a, b FROM t ORDER BY b, a LIMIT 3", "SELECT b, sum(a) AS s FROM t GROUP BY b ORDER BY s, b LIMIT 3",
    "SELECT b, row_number() OVER (ORDER BY sum(a), b) FROM t GROUP BY b",
])
def test_constructs_with_one_defined_result(sql):
    assert review(sql)[1] == []


@pytest.mark.parametrize("old,new,changed", [
    ("SELECT round(x, 1) FROM t", "SELECT bround(x, 1) FROM t", True), ("SELECT cast(a AS date) FROM t", "SELECT to_date(a) FROM t", True),
    ("SELECT cast(a AS date) FROM t", "SELECT cast(a AS string) FROM t", True), ("SELECT trim(a) FROM t", "SELECT a FROM t", True),
    ("SELECT ceil(a), len(b) FROM t", "SELECT ceiling(a), length(b) FROM t", False), ("SELECT nvl(a, 1) FROM t", "SELECT coalesce(a, 1) FROM t", False),
    ("SELECT cast(a AS date) FROM t", "SELECT CAST(a AS DATE) FROM t WHERE true", False),
])
def test_a_swapped_function_can_never_pass(old, new, changed):
    assert bool(sparkverify.changed_calls(old, new)) is changed


def test_names_and_schemas():
    assert review("WITH o AS (SELECT * FROM c.s.orders) SELECT * FROM o")[0] == [("c.s", "orders")]
    rec = verify_spark("SELECT a FROM x.t", "SELECT a FROM y.t", "create table t (a int)")
    assert rec["status"] == "UNSURE" and "two different schema names" in rec["detail"]
    rec = verify_spark("SELECT a FROM t", "SELECT a FROM u", "create table t (a int); create table u (a int)")
    assert rec["status"] == "UNSURE"
    # a CTE with the short name of the table: only the qualified name is replaced
    out = sparkverify.localise("with orders as (select id from c.s.orders) select * from orders join c.s.orders b using (id)",
                               {"orders": "fw_0"})
    assert out == "with orders as (select id from `fw_0` AS `orders`) select * from orders join `fw_0` b using (id)"


@pytest.mark.parametrize("ty", ["binary", "array<int>", "map<string,int>", "variant", "char(3)", "string collate utf8_lcase"])
def test_a_type_that_cannot_be_loaded_is_no_verdict(ty):
    rec = verify_spark("SELECT a FROM t WHERE a = b", "SELECT a FROM t WHERE b = a", f"create table t (a {ty}, b {ty})")
    assert rec["status"] == "UNSURE", rec


def test_values_that_do_not_fit_the_declared_type_are_not_loaded():
    for value, ty in [(300, "TINYINT"), (1.5, "INT"), (1e12, "DECIMAL(10,2)"), (float("nan"), "DECIMAL(10,2)"), ("abcd", "VARCHAR(3)")]:
        with pytest.raises(sparkrun.LoadError):
            sparkrun.literal(value, ty)
    assert sparkrun.literal(0.125, "DECIMAL(10,2)") == "cast('0.13' as DECIMAL(10,2))"


def test_nan_and_long_decimals_stay_distinct():
    from decimal import Decimal

    from fixwitness.equiv.types import cells_equal
    assert not cells_equal(sparkrun._cell(float("nan")), sparkrun._cell(None))
    a, b = Decimal("12345678901234567890123456789012345678"), Decimal("12345678901234567890123456789012345679")
    assert not cells_equal(sparkrun._cell(a), sparkrun._cell(b))
    assert cells_equal(sparkrun._cell(Decimal("1.50")), sparkrun._cell(Decimal("1.5")))


def test_databricks_connect_is_never_used(monkeypatch):
    from importlib import metadata
    monkeypatch.setattr(metadata, "version", lambda name: "17.0")
    assert "workspace" in (sparkrun.unavailable_reason() or "") or sparkrun.importlib.util.find_spec("pyspark") is None


# ---- decided on a local Spark

@needs_spark
@pytest.mark.parametrize("old,new,why", [
    ("select id from orders where amount > 10", "select id from orders where amount >= 10", ""),
    # only a zone with clock changes tells these apart
    ("select id, hour(ts) as h from orders", "select id, cast(pmod(floor(unix_seconds(ts) / 3600), 24) as int) as h from orders",
     "Europe/Berlin"),
    # only ANSI mode tells these apart: one raises, the other returns NULL
    ("select id, 10 / qty as r from orders", "select id, try_divide(10, qty) as r from orders", "ANSI mode on"),
    ("select id, x from orders", "select id, case when isnan(x) then null else x end as x from orders", ""),
    ("select id, ts from orders", "select id, cast(ts as timestamp_ntz) as ts from orders", "types changed"),
    ("select id, count(*) n from orders group by id", "select id, cast(count(*) as int) n from orders group by id", "bigint -> int"),
    ("select id, amount from orders", "select id, cast(amount as decimal(12,4)) amount from orders", "types changed"),
    ("select id, qty as a from orders", "select id, qty as b from orders", "names changed"),
    ("select a.id, b.cust from c.s.orders a join c.s.orders b on a.id = b.id",
     "select a.id, b.cust from c.s.orders a left join c.s.orders b on a.id = b.id and b.qty > 1", ""),
    # an order-dependent function does not hide a difference that no row order can explain
    ("select max(id) m from (select id, row_number() over (partition by cust order by ts) r from orders) where r = 1",
     "select max(id) + 1 m from (select id, row_number() over (partition by cust order by ts) r from orders) where r = 1", ""),
])
def test_different(old, new, why):
    rec = check(old, new)
    assert rec["status"] == "FAIL_DIVERGENCE" and why in rec["detail"], rec["detail"]


@needs_spark
def test_rounding_rules_are_told_apart():
    assert check(*_ROUND)["status"] == "FAIL_DIVERGENCE"


@needs_spark
def test_a_changed_final_order_is_reported():
    assert check("select id, qty from orders order by id, qty", "select id, qty from orders order by id desc, qty")["status"] == "ORDER_DIVERGENCE"


@needs_spark
@pytest.mark.parametrize("old,new", [
    ("select id, amount from orders where amount > 10", "select id, amount from orders where 10 < amount"),
    ("select cust, sum(amount) as t from orders group by cust", "select cust, sum(amount) as t from orders group by 1"),
    ("with orders as (select id, qty from c.s.orders) select id from orders where qty > 1",
     "with orders as (select id, qty from c.s.orders) select id from orders where 1 < qty"),
])
def test_same(old, new):
    rec = check(old, new)
    assert rec["status"] == "PASS", rec["detail"]


@needs_spark
@pytest.mark.parametrize("old,new", [
    # rows that agree, but which one is first is not defined
    ("select cust, first(id) f from orders group by cust", "select cust, last(id) f from orders group by cust"),
    ("select id from orders limit 1", "select id from orders order by id limit 1"),
    ("select id from (select id, row_number() over (partition by cust order by ts) r from orders) where r = 1",
     "select id from (select id, row_number() over (partition by cust order by ts) r from orders) where 1 = r"),
    # the same on almost every value, not on all is not evidence for all of them
    ("select id, log2(qty) v from orders where qty > 0", "select id, log(2, qty) v from orders where qty > 0"),
    # both raise on every input that has a row, or return nothing
    ("select element_at(split(cust, ','), 99) e from orders", "select element_at(split(cust, ','), 98) e from orders"),
    ("select id from orders where qty > 1 and qty < 0", "select id from orders where qty < 0 and qty > 1"),
    # a column declared NOT NULL cannot hold the NULL that tells these apart
    ("select id from orders", "select coalesce(id, 0) as id from orders"),
    # the final ORDER BY uses a column nobody sees
    ("select id from orders order by qty", "select id from orders order by qty desc"),
    ("select id from orders order by id", "select id from orders"),
    # only Databricks has this function
    ("select id from orders where qty > 1", "select id from orders where charindex('a', cust) > 1"),
    ("select id as a from orders", "select id as A from orders"),
])
def test_no_verdict(old, new):
    rec = check(old, new)
    assert rec["status"] == "UNSURE", rec


@needs_spark
def test_guessed_types_do_not_make_a_difference():
    old, new = "select id, qty + 1 as q from orders where qty > 5", "select id, qty + cast(1 as decimal(10,0)) as q from orders where qty > 5"
    assert check(old, new)["status"] == "FAIL_DIVERGENCE"
    rec = check(old, new, None)
    assert rec["status"] in ("UNSURE", "NEEDS_SCHEMA")
    rec = check("select id from orders where qty > 5", "select id from orders where qty > 7", None)
    assert rec["status"] == "FAIL_DIVERGENCE" and any("GUESSED" in n for n in rec["notes"])


@needs_spark
def test_input_columns_have_the_declared_types():
    types = {"t": {"a": "DECIMAL(10,2)", "b": "TIMESTAMP", "c": "TIMESTAMP_NTZ", "d": "TINYINT", "e": "VARCHAR(5)", "f": "FLOAT"}}
    e = sparkrun.Engine(types, types, {"t": "t"}, lambda q: q, (), sparkrun.Mode(True, "UTC"), 60)
    try:
        assert [t for _, t in e.shape("select * from t", e.mode)] == [
            "decimal(10,2)", "timestamp", "timestamp_ntz", "tinyint", "string", "float"]
        got = e.run("select * from t", None, {"t": [(1.5, "2024-10-27 02:30:00", "2024-10-27 02:30:00", 7, "ab", 0.5)]})
        assert got.rows[0][1].startswith("2024-10-27 02:30:00+00:00") and got.rows[0][2] == "2024-10-27 02:30:00"
    finally:
        e.close()


@needs_spark
def test_nothing_runs_on_duckdb_and_every_setting_is_used(monkeypatch):
    duckdb = pytest.importorskip("duckdb")
    from fixwitness.equiv import sql_adapter

    def forbidden(*a, **k):
        raise AssertionError("a Spark check reached DuckDB")
    monkeypatch.setattr(duckdb, "connect", forbidden)
    monkeypatch.setattr(sql_adapter, "execute", forbidden)
    seen = []
    scan = sparkverify._Check._scan
    monkeypatch.setattr(sparkverify._Check, "_scan", lambda self, m, back, full=True: seen.append((m.ansi, m.zone, back)) or scan(self, m, back, full))
    rec = check("select id, d from orders where qty >= 3 and cust = 'a'", "select id, d from orders where cust = 'a' and 3 <= qty")
    assert rec["status"] == "PASS", rec["detail"]
    assert {(a, z) for a, z, _ in seen} == {(a, z) for a in (True, False) for z in ("UTC", sparkverify.DST_ZONE)}
    assert {(a, b) for a, _, b in seen} == {(a, b) for a in (True, False) for b in (True, False)}


@needs_spark
def test_the_second_zone_is_needed(monkeypatch):
    """Agreement in UTC alone would be a wrong PASS."""
    scan = sparkverify._Check._scan
    monkeypatch.setattr(sparkverify._Check, "_scan", lambda self, m, back, full=True: scan(self, m, back, full) if m.zone == "UTC" else (None, None))
    rec = check("select id, hour(ts) as h from orders",
                "select id, cast(pmod(floor(unix_seconds(ts) / 3600), 24) as int) as h from orders")
    assert rec["status"] != "FAIL_DIVERGENCE"


@needs_spark
def test_the_time_budget_gives_no_verdict():
    rec = check("select id from orders where qty > 1", "select id from orders where 1 < qty", budget_s=0.01)
    assert rec["status"] == "UNSURE" and "budget" in rec["detail"]


@needs_spark
def test_command_line(tmp_path, capsys):
    from fixwitness.cli import main
    a, b, s = tmp_path / "a.sql", tmp_path / "b.sql", tmp_path / "s.sql"
    a.write_text("select id from orders where qty > 1")
    b.write_text("select id from orders where qty > 2")
    s.write_text(SCHEMA)
    args = ["verify", str(a), str(b), "--schema", str(s), "--spark-local", "--max-cases", "40"]
    assert main(args + ["--dialect", "databricks"]) == 1
    out = capsys.readouterr().out
    assert "FAIL_DIVERGENCE" in out and "--- new result" in out
    assert main(args + ["--dialect", "snowflake"]) == 2


@needs_spark
def test_cross_column_change_is_found():
    schema = "create table k(id int, creat double, low48 double, low7 double)"
    head = "select id, case when creat >= 4 and ({} or creat >= 1.5 * low7) then 3 when creat >= low48 + 0.3 then 1 else 0 end as stage from k"
    r = sparkverify.verify_spark(head.format("low48 <= 3.7"), head.format("creat >= low48 + 0.3"), schema)
    assert r["status"] == "FAIL_DIVERGENCE"


@needs_spark
def test_database_placeholder_in_front_of_a_table():
    schema = "create table t(a int)"
    r = sparkverify.verify_spark("select a from $inventory.t", "select a from $inventory.t where a > 1", schema)
    assert r["status"] == "FAIL_DIVERGENCE"
    r = sparkverify.verify_spark("select a from $inventory.t", "select a from $other.t where a > 1", schema)
    assert r["status"] == "UNSURE"


@needs_spark
def test_create_view_wrapper():
    schema = "create table t(a int)"
    r = sparkverify.verify_spark("create view v as select a from t", "create view v as select a from t where a > 1", schema)
    assert r["status"] == "FAIL_DIVERGENCE"
    r = sparkverify.verify_spark("create view v comment 'x' as select a from t", "create view v comment 'y' as select a from t", schema)
    assert r["status"] == "UNSURE"
    r = sparkverify.verify_spark("create or refresh streaming table v as select a from t",
                                 "create or refresh streaming table v as select a from t where a > 1", schema)
    assert r["status"] == "UNSURE"
