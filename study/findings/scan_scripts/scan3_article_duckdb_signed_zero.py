import duckdb
print("duckdb", duckdb.__version__)
c = duckdb.connect()
c.execute("CREATE TABLE t0(c0 DOUBLE); CREATE TABLE t1(c0 DOUBLE); CREATE TABLE t2(c0 DOUBLE);")
c.execute("INSERT INTO t0 VALUES (0.0); INSERT INTO t1 VALUES ('-0.0'); INSERT INTO t2 VALUES (0.0);")
q = """SELECT subquery1.s1, t2.c0 FROM (SELECT t0.c0 AS s1, t1.c0 AS s2 FROM t0 RIGHT JOIN t1 ON t0.c0 = t1.c0 WHERE NOT t0.c0) AS subquery1 RIGHT JOIN t2 ON CAST(subquery1.s1 AS TEXT) = CAST(t2.c0 AS TEXT)"""
print("issue 16901 query:", c.sql(q).fetchall())
print("plain right join :", c.sql("SELECT t0.c0, t1.c0 FROM t0 RIGHT JOIN t1 ON t0.c0 = t1.c0").fetchall())
print("neg zero inner  :", c.sql("SELECT t1.c0 FROM t0 JOIN t1 ON t0.c0 = t1.c0").fetchall())
