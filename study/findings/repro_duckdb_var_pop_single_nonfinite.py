"""DuckDB var_pop/stddev_pop return 0.0 for a single NaN or +-inf input.
Two such inputs give NaN, as do numpy, pandas, polars and Spark. Run: python this_file.py"""
import duckdb
print(duckdb.__version__)
q = "select var_pop(x), stddev_pop(x) from (values ({v}::double)) t(x)"
for v in ["'nan'", "'inf'", "'-inf'"]:
    print(v, duckdb.sql(q.format(v=v)).fetchall())            # actual: (0.0, 0.0), expected: (nan, nan)
print("two NaN", duckdb.sql("select var_pop(x) from (values ('nan'::double),('nan'::double)) t(x)").fetchall())  # nan
print("covar_pop", duckdb.sql("select covar_pop(x,1.0) from (select 'nan'::double x)").fetchall())              # nan
