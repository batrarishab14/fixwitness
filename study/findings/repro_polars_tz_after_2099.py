"""Repro: polars ignores DST for dates from year 2100 on (local<->UTC conversions off by one hour).
Python zoneinfo, pandas and DuckDB (ICU) all apply DST in 2100."""
import datetime as dt
import polars as pl
import pandas as pd
import duckdb

print("polars", pl.__version__, "pandas", pd.__version__, "duckdb", duckdb.__version__)
x = [dt.datetime(2099, 7, 1, 12), dt.datetime(2100, 7, 1, 12)]
s = pl.Series(x).dt.replace_time_zone("UTC").dt.convert_time_zone("America/New_York")
print("polars  local hour (UTC noon, July):", s.dt.hour().to_list(), " expected [8, 8]")
p = pd.Series(x, dtype="datetime64[us]").dt.tz_localize("UTC").dt.tz_convert("America/New_York")
print("pandas  local hour                 :", p.dt.hour.tolist())
loc = pl.Series([dt.datetime(2099, 7, 1, 8), dt.datetime(2100, 7, 1, 8)]).dt.replace_time_zone("America/New_York")
print("polars  UTC hour of local 08:00    :", loc.dt.convert_time_zone("UTC").dt.hour().to_list(), " expected [12, 12]")
