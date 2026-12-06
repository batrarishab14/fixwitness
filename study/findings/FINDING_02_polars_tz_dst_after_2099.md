# Finding 02: Polars time zone conversion drops DST from year 2100 on

Status: ready for the owner to review; nothing filed. Confidence: **high** that the behaviour is real, **medium** that it is "new" (root cause is a known, open chrono-tz limitation; no Polars issue found).
Found 2026-12-06 by differential scan against Python `zoneinfo` as oracle (10 zones, 400 random timestamps each).

## Versions
polars 2.2.0; pandas 3.1.2 and DuckDB 2.0.1 (ICU) agree with `zoneinfo`; Python 3.13.

## Repro
`python study/findings/repro_polars_tz_after_2099.py`
```
polars  local hour (UTC noon, July): [8, 7]   expected [8, 8]
polars  UTC hour of local 08:00    : [12, 13] expected [12, 12]
```
Systematic check, America/New_York, dates on the 1st and 15th of every month 2030-2105: no errors through 2099; from 2100-03-15 on every summer date is treated as standard time (off by one hour). Both `convert_time_zone` and `replace_time_zone` are affected, so hour, day, week, dayofyear, truncate and date boundaries shift (e.g. `dt.truncate('1d')` lands on the wrong day for late-evening values). Zones with a half-hour or odd DST (Lord_Howe, St_Johns) are affected too.

Note: `Series.to_list()` hides it for the converted value because Python re-derives the offset; use `.dt.hour()` or `.dt.replace_time_zone(None)`.

## Likely cause
Polars uses `chrono-tz`, which ships a precomputed transition table that ends at 2099 instead of using the POSIX rule footer. chrono-tz issues #155 (closed as duplicate) and #135 (open, "Off-by-one-hour error for some far-future dates") describe this; the maintainers mention a planned rewrite to rules. Polars #20471 ("Consider using Jiff instead of Chrono") is the related design discussion.

## Duplicate check (2026-12-06)
- pola-rs/polars issue/PR searches: `2099`, `2100 time zone DST`, `daylight saving after 2099`, `far future timezone`, `convert_time_zone DST far future`, `replace_time_zone year 2100`: no matching issue. Closest: #28560 (unrelated, sort flag), #20471 (Jiff).
- chronotope/chrono-tz: #155 (closed, duplicate), #135 (open) cover the root cause.
- Could not open the chrono-tz issue threads through the API from this environment (only the page text and search titles), so check whether a fixed chrono-tz release exists before filing.

## Impact and suggested action
Matters only for far-future timestamps (long-dated schedules, maturities, amortisation tables). Suggested: file a short Polars issue linking chrono-tz #135, or add a note to the time zone docs. Workaround: do the arithmetic in pandas/DuckDB or avoid local-time operations past 2099.

## Disclosure note
Found with AI assistance; reproduce locally before filing.
