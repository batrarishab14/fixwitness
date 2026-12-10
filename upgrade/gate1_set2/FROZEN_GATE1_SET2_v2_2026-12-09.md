# Gate 1 set 2 (FRESH), frozen 9 Dec 2026, before any run

Status: FROZEN. No case has been run. Any change to an expectation after this point is a new run and must be labelled tuned.

## Who wrote what
- Expectations: upstream's claim, taken from the quote column. Quote source: pandas quotes checked against raw upstream rst text (raw.githubusercontent.com/pandas-dev/pandas, v3.0.0.rst, read 9 Dec 2026). Polars, DuckDB and tzdata quotes were read 9 Dec 2026 from the URL given through a page extractor; they are NOT yet diffed against raw source. Owner-run step: diff each of those quotes against the raw page before the first run (see "Pre-run check").
- Case code: fixwitness author (Claude, for the owner). Same-author caveat applies to the code.
- Controls: patch/minor pins chosen by the author. Expectation: no change in the function used.
- Pins: every version below was confirmed to exist on PyPI on 9 Dec 2026 (HTTP 200 on pypi.org/pypi/<pkg>/<ver>/json).

## Overlap with set 1 (excluded on purpose)
Set 1 used: pandas value_counts, groupby observed=False (multi-key apply), Float64 division, datetime resolution us, copy-on-write, str dtype, DST day offset, concat sort, explode, Polars SQL %/ROUND, unpivot order, headerless CSV, is_in ns, Categorical, hash, Decimal literal, Int128, NumPy scalar promotion.
Set 2 does not reuse any of those upstream bullets. Date_range unit, Period.end_time, Day offset equality and to_offset(Timedelta) were excluded as too close to set 1 families.

## Change cases (20; expected verdict = FAIL unless marked ORDER)

| id | lib | from -> to | expected change | upstream quote (read 9 Dec) | source |
|---|---|---|---|---|---|
| P01 | pandas | 2.2.3 -> 3.0.0 | `DataFrame.to_json` writes a Decimal column as JSON strings, not numbers | "now encodes `Decimal` as strings instead of floats" | https://raw.githubusercontent.com/pandas-dev/pandas/main/doc/source/whatsnew/v3.0.0.rst (line 232) |
| P02 | pandas | 2.2.3 -> 3.0.0 | `Series.fillna(..., inplace=True)` returns the Series, not None | "now return the modified DataFrame or Series (``self``) instead of ``None`` when ``inplace=True``" | same (line 983-984) |
| P03 | pandas | 2.2.3 -> 3.0.0 | union of an empty object Index with an int Index ignores the empty dtype (result dtype changes) | "will now ignore the dtype of an empty ``RangeIndex`` or empty ``Index`` with object dtype when determining the dtype of the resulting Index" | same (line 971-972) |
| P04 | pandas | 2.2.3 -> 3.0.0 | `Index(ndarray)` copies by default (later mutation of the array no longer changes the Index) | "All Index constructors now copy ``numpy.ndarray`` and ``ExtensionArray`` inputs by default when ``copy=None``" | same (line 986-ish, last bullet of Other API changes) |
| P05 | pandas | 2.2.3 -> 3.0.0 | `Index == Series` returns a Series (type changes from ndarray) | "Comparison operations between Index and Series now consistently return Series regardless of which object is on the left or right" | same (Other API changes) |
| P06 | pandas | 2.2.3 -> 3.0.0 | `np.isinf(Index)` returns a bool Index, not an ndarray | "NumPy functions like ``np.isinf`` that return a bool dtype when called on a Index object now return a bool-dtype Index instead of ``np.ndarray``" | same |
| P07 | pandas | 2.2.3 -> 3.0.0 | `CategoricalIndex.append` does not cast a different-dtype index to the caller's dtype | "CategoricalIndex.append no longer attempts to cast different-dtype indexes to the caller's dtype" | same |
| P08 | pandas | 2.2.3 -> 3.0.0 | `groupby(sort=False).groups` lists groups in first-seen order, not sorted (ORDER, order-only) | "groups with sort=False would sort groups; they now occur in the order they are observed" | same (line 422) |
| P09 | pandas | 2.2.3 -> 3.0.0 | iterating a groupby with `level=[one name]` yields 1-tuples as keys, not scalars | "Iterating over a DataFrameGroupBy or SeriesGroupBy will return tuples of length 1 for the groups when grouping by level a list of length 1" | same (line 1164) |
| E01 | polars | 1.33.1 -> 2.0.0 | `read_csv(columns=[...])` returns columns in the requested order, not sorted (ORDER, order-only) | "`columns=[...]` returns columns in the requested order rather than sorted." | https://docs.pola.rs/releases/upgrade/2/ |
| E02 | polars | 1.33.1 -> 2.0.0 | `is_in` with a Decimal needle over float data now raises (new side raises; see scoring note) | "A `Decimal` needle in float data now raises." | same |
| E03 | polars | 1.33.1 -> 2.0.0 | struct arithmetic: each field resolves its own supertype, so numeric field dtypes/values can change | "Each field now resolves its own supertype with the other operand" | same |
| E04 | polars | 1.33.1 -> 2.0.0 | `pl.repeat` output column name becomes the leftmost argument's name ('literal' not 'repeat') | "they now take the name of their leftmost argument" | same |
| E05 | polars | 1.33.1 -> 2.0.0 | `Decimal(2,1).round(0)` result widens to Decimal(3,1) | "These operations now return `Decimal(p + 1, s)`" | same |
| T01 | tzdata | 2022.5 -> 2022.6 | America/Mexico_City in June 2023 uses -06:00 (no DST), was -05:00 | "Mexico will no longer observe DST except near the US border." | https://raw.githubusercontent.com/eggert/tz/main/NEWS (Release 2022f, line 1227) |
| T02 | tzdata | 2022.5 -> 2022.6 | Pacific/Fiji on 2022-12-15 12:00 UTC is +12:00, was +13:00 | "Fiji no longer observes DST." | same (line 1229) |
| U01 | duckdb | 1.2.2 -> 2.0.0 | `'abc' ~ 'b'` returns true, was false | "`'abc' ~ 'b'` now returns `true` (previously `false`)" | https://duckdb.org/docs/2.0/operations_manual/migration.html |
| U02 | duckdb | 1.2.2 -> 2.0.0 | `2 * 3!` returns 12, was 720 | "`2 * 3!` now returns `12` (previously `720`)" | same |
| U03 | duckdb | 1.2.2 -> 2.0.0 | `X'41'` returns BLOB, was VARCHAR 'x41' | "`X'…'` and `B'…'` literals now produce `BLOB` and `BITSTRING` values instead of the `VARCHAR` strings" | same |
| U04 | duckdb | 1.2.2 -> 2.0.0 | `CREATE TABLE t AS SELECT NULL AS x` gives column type "NULL", was INTEGER | "An untyped `NULL` now keeps the `NULL` type instead of defaulting to `INTEGER`." | same |

Scoring note for E02 (decided now, before any run): if only the new side raises and the tool records ERROR rather than FAIL, the case is recorded as ERROR and counts as not caught, as the rule says. No re-classification after the run.

## Control cases (10): expected no difference

| id | lib | from -> to | function | expectation |
|---|---|---|---|---|
| K07 | numpy | 1.26.3 -> 1.26.4 | elementwise float64 add | none |
| K11 | pandas | 2.2.0 -> 2.2.1 | sort_values on int | none |
| K12 | pandas | 2.1.3 -> 2.1.4 | groupby mean, float | none |
| K14 | polars | 1.32.0 -> 1.32.1 | filter + select | none |
| K15 | polars | 1.32.1 -> 1.32.2 | inner join on int keys | none |
| K16 | polars | 1.33.0 -> 1.33.1 | group_by sum, float | none |
| K17 | duckdb | 1.1.0 -> 1.1.1 | ORDER BY int, no NULLs | none |
| K18 | duckdb | 1.1.1 -> 1.1.2 | COUNT and SUM with WHERE | none |
| K19 | duckdb | 1.2.0 -> 1.2.1 | GROUP BY integer keys | none |
| K20 | pandas | 2.2.1 -> 2.2.2 | pivot_table sum | none |

## Scoring rule (fixed, same as set 1)
- Change case caught = FAIL on the case's own function, or FAIL with an order-only verdict for the ORDER cases (P08, E01).
- Control flagged = any FAIL or order-only verdict.
- Gate 1 set 2 pass: at least 16 of 20 change cases caught AND at most 1 of 10 controls flagged.
- Under 12 of 20 caught stops the line.
- ERROR counts as not caught and is reported separately.

## Pre-run check (owner or next thread, before any run; does not change expectations)
- Diff each Polars, DuckDB and tzdata quote in the table against the raw source text. If a quote is not verbatim, fix the quote text only, record the diff, and keep the expectation. If the quote does not support the expectation, that case is marked VOID before the run, not dropped silently, and the 20-count is reported as short.

## Known gaps
- NumPy: no fresh change case passed the verbatim-quote check today; the only NumPy item is control K07. Set 2 has no NumPy change case.
