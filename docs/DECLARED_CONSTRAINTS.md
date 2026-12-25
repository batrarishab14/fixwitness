# Declared constraints: PASS with a caveat

If your schema says a column is `NOT NULL`, a key is `PRIMARY KEY` or `UNIQUE`, the data cannot hold a NULL there or a repeated key. fixwitness uses
that in two tracks:

1. **Legal inputs** (the main track, the full input budget): generated data that respects every declared constraint. A difference here is a real
   `FAIL`.
2. **Inputs that break a declared constraint** (a second track): run afterwards. A difference found *only* there does not fail the check.

| What happened | Verdict | Exit code |
|---|---|---|
| Different on a legal input | `FAIL` / `FAIL_DIVERGENCE` | 1 |
| Same on every legal input, different only if a declared constraint is broken | **`PASS` with a caveat** | 0 |
| Same as above, but fewer than 20 legal inputs ran (SQL) / fewer than 3 (Python), so the legal search is too small to trust | `ILLEGAL_INPUT` (REVIEW) | 3 |
| Same everywhere | `PASS` | 0 |

A PASS with a caveat prints a line such as

    CAVEAT: equivalent on all legal inputs (201 run); differs only if a declared constraint is violated (t.v NOT NULL), which the schema declares impossible

and the proof carries two extra fields (also in `envelope`, and identical from the CLI, the Action and the MCP server):

- `caveat`: that sentence.
- `assumed_constraints`: the constraints the PASS relies on, e.g. `["t.v NOT NULL"]`.

The smallest differing input that breaks a constraint stays in the proof as `illegal_counterexample` and is replayed (`fixwitness replay` reports
"does not reproduce" if it, or the assumed constraints, change). **If your real table does not enforce the constraint, treat the PASS as a
failure.** A declared constraint is a claim about your data: fixwitness cannot check it.

## SQL

`CREATE TABLE` statements given as `--schema` carry the constraints: `NOT NULL`, `PRIMARY KEY` (a composite key means the pair is unique),
`UNIQUE` (several NULLs never collide). `NaN` in a `DOUBLE NOT NULL` column stays legal. A JSON schema declares none.

## pandas / Polars

Two ways to declare, both honoured (frame names are the function's frame parameters; one unnamed frame binds to the first):

1. **Declared schema** (a JSON file or string as `--schema`, or `SCHEMA = {...}` in the module): per frame `columns` with `dtype`, `not_null`,
   `unique`, `min`, plus `unique_together` (list of column lists) and `min_rows`.

   ```json
   {"orders": {"columns": {"id": {"dtype": "int", "not_null": true, "unique": true}, "qty": {"dtype": "float", "min": 0.0}},
               "unique_together": [["id", "qty"]], "min_rows": 1},
    "lookup": {"columns": {"id": {"dtype": "int", "not_null": true, "unique": true}}}}
   ```
2. **Per-column `SCHEMA`**: `SCHEMA = {"id": {"kind": "int", "not_null": True, "unique": True}}`, or one such dict per frame (`not_null`, `unique`, `min`).

Semantics: `not_null` forbids None **and** NaN (this tool treats NaN as NULL on every stack). `unique` and `unique_together` ignore keys that contain
a NULL. `min` is an inclusive lower bound on non-null numbers. A declared column missing from a frame, or fewer rows than `min_rows`, is an illegal
input. Each frame is generated from its own declared kinds, frames are paired with matching keys, and every extra variant (NULL/NaN injection,
empty frame, dropped column, shifted keys) is repaired to legality or dropped. The second track runs the unrepaired inputs and the unfiltered
variants; a difference that only shows there gives PASS with a caveat (at least 3 legal input sets ran) or `ILLEGAL_INPUT` (exit 3).

`scripts/declared_py_regression.py SET_DIR` runs a set laid out as `cases/<id>/{before,after}.py + meta.json` (declared schema in `meta.json`) as
`FILE.py:function` pairs, plain and declared, and classifies each case. Numbers from a set that shaped the fix are labelled "dev-set re-run, tuned".
