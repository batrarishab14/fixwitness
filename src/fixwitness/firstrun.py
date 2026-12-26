"""The short `fixwitness demo`: one AI-style SQL edit that today's data does not show."""

from __future__ import annotations

import importlib.util

OLD = """select c.region, count(*) as customers, sum(o.amount) as revenue
from customers c
left join orders o on o.customer_id = c.customer_id
group by c.region
"""
NEW = OLD.replace("left join", "join")
SCHEMA = {"customers": "customer_id integer, region text",
          "orders": "order_id integer, customer_id integer, amount double"}
TODAY = {"customers": [(1, "east"), (2, "west")], "orders": [(10, 1, 25.0), (11, 2, 40.0)]}


def available() -> bool:
    return all(importlib.util.find_spec(m) for m in ("duckdb", "sqlglot"))


def _on_todays_data(query: str) -> list:
    import duckdb
    con = duckdb.connect()
    try:
        for table, columns in SCHEMA.items():
            con.execute(f"create table {table} ({columns})")
            con.executemany(f"insert into {table} values (?, ?, ?)" if table == "orders"
                            else f"insert into {table} values (?, ?)", TODAY[table])
        return sorted(con.execute(query).fetchall())
    finally:
        con.close()


def run() -> int:
    from fixwitness import dbtunit, sqlequiv
    ddl = "".join(f"create table {t} ({c});\n" for t, c in SCHEMA.items())
    print("An AI assistant tidied up a revenue query. One line changed:\n\n"
          "  - left join orders o on o.customer_id = c.customer_id\n"
          "  + join orders o on o.customer_id = c.customer_id\n")
    same = _on_todays_data(OLD) == _on_todays_data(NEW)
    print(f"On today's data (every customer has an order) both versions return {'the same' if same else 'different'} rows.\n"
          "fixwitness runs both on generated inputs:\n")
    record = sqlequiv.check_equivalence(OLD, NEW, sqlequiv.parse_schema(ddl, None), None, None, 200, 1337, False,
                                        None, True, None, literal_gate=True)
    print(sqlequiv.render(record))
    if record["verdict"] != "different":
        return 1
    test = dbtunit.unit_test("revenue_by_region", record["counterexample"], why=record.get("detail", ""))
    if test["status"] == "written":
        print("\nThe same rows as a dbt unit test, which fails on the edit:\n\n" + test["yaml"])
    print("Your own dbt project: fixwitness dbt-check    Two SQL files: fixwitness sql-equiv old.sql new.sql --schema schema.sql\n"
          "Scripts, pandas and self-healing repairs: fixwitness demo --all")
    return 0
