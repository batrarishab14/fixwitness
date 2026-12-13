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
