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
