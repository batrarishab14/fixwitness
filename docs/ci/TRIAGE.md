# Triaging fixwitness in a pull request

The comment starts with the answer: the verdict, one sentence, the smallest input, and how to reproduce.
The proof is uploaded as the `fixwitness-proof` artifact (`.fixwitness/**/proof.json`, plus `report.md` and `summary.json`).

| Verdict | Exit | What it means for a reviewer |
|---|---|---|
| **PASS** | 0 | Every compared input gave the same output. This is evidence, not a proof: it covers your sample and about 300 generated cases. A `coverage` note on the receipt says when the sample did not reach what the change touched; a check that only shows that is INCONCLUSIVE, not PASS. |
| **REVIEW** | 0, plus a warning annotation | The output differs only on edge cases your data does not contain today (`reason_code` `EDGE_CASE_ONLY`). Nothing breaks on today's data. Ask whether those cases can occur. With `LIST_ORDER_ONLY` (dbt), the outputs differ only in the order of lists built by `string_agg` or `array_agg` with no ORDER BY. |
| **FAIL** | 1 | The output changes on your sample (`SAMPLE_DIFFERS`) or on a kind of input your data has (`INPUT_DIFFERS`), or a security payload still works. The PR check fails. |
| **INCONCLUSIVE** | 1 | Nothing could be compared, or the sample does not exercise the change (`NOT_EXERCISABLE`). Add rows that have what the change touches. |

## Triage a REVIEW
1. Read the sentence: it names the edge case (for example, a duplicate key) and says your data does not contain it today.
2. Can it occur? Ask the owner of the source. If it cannot: approve; leave the warning.
3. If it can occur, or you are unsure: treat it as a FAIL. Add a row with that case to the sample so the next run checks it.
4. If the difference is the intended behaviour, record it with `fixwitness accept` (below).

## Triage a FAIL
1. Reproduce: download the artifact, then `fixwitness replay path/to/proof.json` (it says REPRODUCED when the same difference shows up).
2. Open `repro/<case>/` next to the proof: the smallest input, both outputs and the commands that re-run each side.
3. Decide: a bug in the change (fix it, push; the comment updates), or an intended change (accept it).

## `fixwitness accept`
For a difference that is intended, from the repository root:

    fixwitness accept --category case --column orders.status --target models/revenue.sql --note "status now lowercase, agreed in #123"

This appends an `[[accept]]` entry to `fixwitness.toml`. Commit it in the same PR: the next run reports that difference as reviewed, and the entry
and its note show up in the diff for the reviewer. Accept narrowly (a category, a column, a file), never everything.
