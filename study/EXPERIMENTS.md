# Accuracy experiments that did not work (29 Nov 2026)

Each was run as a full real-package study (116 candidates) on its own branch, from main afc0b3d plus one change, and compared with run 10
(`study-results-run24`, the same code without the change). Computed from the results files. None was merged.

| Experiment | Branch / run | Outcome vs run 10 | Decision |
|---|---|---|---|
| More rows per case (default `rows` 3 -> 5) | `claude/exp-rows5`, `study-results-run25` | 24 of 24 confirmed catches kept; no new catch; refactor FAILs unchanged; **jira@v1.10.3 PASS -> not checked** (reason not read) | not merged |
| Bigger case cap (default `max_cases` 300 -> 600) | `claude/exp-cases600`, `study-results-run26` | the same as above: no new catch; **jira@v1.10.3 PASS -> not checked** | not merged |
| Fill the columns on changed lines, not the columns whose use count changed | `claude/exp-trigger`, `study-results-run27` | **lost a confirmed catch: quickbooks@v0.15.0 FAIL -> PASS**; no new catch | not merged |
| Link a key column named for its role (earlier, see RUN10_COMPARISON.md) | run 10 | no outcome changed | not merged |

## What this says
- More inputs (more rows, a bigger cap) do not add catches on these packages: the misses are not caused by too few cases. On the largest package they cost a result.
- Widening the empty-column fill made things worse, not better: changing the base data for more columns removed an existing catch. The fill that is merged (PR #11) was measured to help
  (one held-out catch), but this result says it is sensitive to which columns it touches; treat it as fragile.
- Of the generators tried this weekend, two helped (two matching rows; an all-empty column filled), each by one held-out catch; four ideas did nothing or harmed. A generator that works in a
  miniature test is not a catch on the real packages.

## Not established
Why jira@v1.10.3 stops running with more rows or cases (time or memory are the obvious candidates; the result file's detail field was empty); why the wider fill lost quickbooks@v0.15.0.
