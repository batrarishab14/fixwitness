# Mutation benchmark ("I changed or migrated this code: did my numbers change?")

```bash
pip install duckdb sqlglot pandas
python benchmark/mutation/run.py            # about 60-70 min cold (88 fixwitness checks); results are cached by tool+input hash
python benchmark/mutation/run.py --only M01,M05 --jobs 2
```

Writes `results.csv` and `RESULTS.md` here. See the docstring of `run.py` for the design and `RESULTS.md` for the numbers and limits.

- `gen.py`: seeded data generators (1,000-5,000 rows, NULLs, duplicates, ties, mixed case, dates).
- `models/Mxx/original.{sql,py}`, `rewrites/` (correct rewrites), `mutants.toml` (one text substitution per mutant) or `mutants/` (whole files).
- `rewrite_triage.csv`: hand-written reading of why each flagged rewrite was flagged.
- **Licence:** every model, rewrite, mutant and generator is written from scratch for this repository (MIT, like the rest); M01 follows the general shape of the public jaffle_shop example (dbt-labs, Apache-2.0) but copies no code or data.
- The `.work/` folder (generated data, cache, proofs) is git-ignored.

## Re-run on 7-8 Dec 2026 (duckdb 1.5.6, sqlglot 30.8.0, current main before PR 78)
Headline numbers reproduce exactly: fixwitness FAIL on 60/68 non-equivalent mutants (88%), 1/22 correct rewrites flagged FAIL, sample diff 50/68, reconciliation on the sample 47/68, on full data 65/68. Two differences, both in `results.csv`/`RESULTS.md`:
- M11 `a_chain` and `b_two_step` (correct rewrites) now return REVIEW instead of PASS ("differs only on a NULL or empty `events.event_date` the data does not contain today"); verdicts other than PASS/FAIL went from 13 to 15. They are not counted as flagged (FAIL), so no headline number moves.
- The run-time line (median 285 s) is not comparable with the earlier 90 s: this re-run shared a 4-core container with several other benchmark jobs.
