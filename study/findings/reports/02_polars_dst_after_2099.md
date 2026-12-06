# REPORT 2 (file second): pola-rs/polars, time zone conversion ignores DST from 2100

Confidence: bug real (high), new-to-Polars medium. Re-run 2026-12-06 on latest PyPI release **polars 2.2.0** (pandas 3.1.2 and DuckDB 2.0.1 give the correct result): still reproduces.
Duplicate search (GitHub issue search API): `2100 time zone`, `daylight saving 2100`, `DST 2099`, `convert_time_zone far future`, `jiff timezone` in pola-rs/polars: no matching issue; only #20471 (Consider using Jiff instead of Chrono) is related. Root cause per our earlier notes: chrono-tz transition table ends 2099 (chrono-tz #135 open, #155 closed duplicate). Could not check: chrono-tz issue text (not readable from this session), Polars Discord, whether a newer chrono-tz is already in Polars main (Rust source not checked).

## Where to file
https://github.com/pola-rs/polars/issues/new/choose -> "Bug report". Fields (Polars form): Checks (tick the boxes after you really did them: searched issues, and tried latest release), Reproducible example, Log output (leave empty), Issue description, Expected behavior, Installed versions (paste `pl.show_versions()` output).

- **Title:** `convert_time_zone / replace_time_zone ignore DST for dates from year 2100`

## Reproducible example
```python
import datetime as dt
import polars as pl

x = pl.Series([dt.datetime(2099, 7, 1, 12), dt.datetime(2100, 7, 1, 12)])
local = x.dt.replace_time_zone("UTC").dt.convert_time_zone("America/New_York")
print(local.dt.hour().to_list())        # [8, 7]  <- 2100 is off by one hour

loc = pl.Series([dt.datetime(2099, 7, 1, 8), dt.datetime(2100, 7, 1, 8)]).dt.replace_time_zone("America/New_York")
print(loc.dt.convert_time_zone("UTC").dt.hour().to_list())   # [12, 13]
```
## Issue description
```
From 2100-03-15 onward Polars treats every summer date as standard time (checked America/New_York, 1st and 15th of each month 2030-2105; no error before 2100). Both convert_time_zone and replace_time_zone are affected, so dt.hour, dt.date, truncate etc. are off by one hour. Zones with odd DST (Australia/Lord_Howe, America/St_Johns) are also affected. Python zoneinfo, pandas and DuckDB (ICU) apply DST correctly in 2100. Note Series.to_list() hides it because Python recomputes the offset; use .dt.hour().

Possibly related to the chrono-tz transition table ending at 2099 (chrono-tz #135) and to #20471.
```
## Expected behavior
`[8, 8]` and `[12, 12]` (July 2100 in New York is UTC-4).

## Installed versions
Paste real output of `python -c "import polars as pl; pl.show_versions()"` from your machine (ours: polars 2.2.0, Python 3.13, Linux).

Disclosure (Polars issue form has no AI field; add one line only if you want): "Found with AI-assisted differential testing; reproduced locally."

Run first: `pip install -U polars pandas duckdb && python study/findings/reports/repro_polars_tz_after_2099.py`
