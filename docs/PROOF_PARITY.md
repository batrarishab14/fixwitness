# Proof envelope and replay

Every proof or record fixwitness writes carries one extra top-level key, `envelope`. It is added next to the existing keys and
never replaces them: `verdict`, `status`, `proof_id`, `digest` and the rest keep their meaning, and readers that ignore unknown keys
(as `proof.schema.json` asks) are unaffected.

```json
"envelope": {
  "schema_version": "fixwitness-envelope/1",
  "tool": "cli",              // cli, mcp or action: which entry point wrote it (the only key that differs)
  "status": "FAIL_DIVERGENCE", // the tool's own detailed status (reason_code / status), else the verdict
  "verdict": "FAIL",           // PASS, FAIL, REVIEW or INCONCLUSIVE; anything unknown is INCONCLUSIVE, never PASS
  "target": "query.sql",
  "replay": "fixwitness replay .fixwitness/proof.json",
  "digest": "..."              // proof_id (core), proof.digest (equiv), inputs_digest (sql-equiv), else a hash of the record
}
```

A PASS that holds only while the schema's declared constraints hold also carries `caveat` (one sentence) and `assumed_constraints`
(the constraints the smallest differing input breaks, e.g. `["t.v NOT NULL"]`) in the envelope; both are absent on every other proof.
The record keeps the illegal counterexample (`illegal_counterexample`) and replay checks it.

`schema_version, status, verdict, digest` are identical for the same evidence from the CLI, the GitHub Action (which runs the CLI with
`FIXWITNESS_ENTRY=action`) and the MCP server; `tests/test_proof_parity.py` shows it.

## Where it is written

| Writer | File | Envelope |
|---|---|---|
| `fixwitness check` (single target), MCP `prove_fix`, Action | `.fixwitness/proof.json` | yes (`proof_id` unchanged) |
| `fixwitness check` (several files), MCP `prove_change` | `.fixwitness/summary.json` | yes |
| `fixwitness equiv`, MCP `verify_change`, Action `mode: equiv`, `verify --proof` | `equiv-record.json` | yes |
| `fixwitness sql-equiv --proof FILE` | `FILE` | yes |
| `check-edit`, `check-edits`, MCP `check_edit` | `check-edit-*.json`, `check-edits-*.json`, and the returned result | yes |

## `fixwitness replay FILE` (and MCP `replay_proof`)

Dispatches on the record: a core `proof.json` (has `proof_id`) is re-run by the check engine; an `equiv-record/1` record by the equivalence
engine; a `fixwitness.equiv/1` sql-equiv record by `sql-equiv`. Anything else is reported as not a fixwitness proof.

## Network

Nothing in `check`, `equiv`, `sql-equiv` or `verify` uses the network. The Action's network calls are the base-commit `git fetch` and the pull-request
comment; `offline: "true"` skips both (use `fetch-depth: 0`) and passes ``--no-network` to the check on Linux when the kernel allows an unprivileged network namespace (otherwise it warns and runs the scripts normally: the Action itself still makes no network call).
