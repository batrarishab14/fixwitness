# Accuracy and reliability results (8 Dec 2026)

Plan: study/ACCURACY_RELIABILITY_PLAN_2026-12-08.md. Milestone: launch gate. Same-author caveat: every task, edit and the oracle were written by Claude models
(tasks and edits by Haiku agents; oracle = agent_gate100 oracle v2, imported unchanged, with a 5 s query interrupt added). Edit authors never saw fixwitness or any result.
Task sources: real public repos where stated in each SOURCE.txt; many tasks are "written in the style of" and say so there (set 1: 23 of 64 adapted from real files; set 2: 3 SQL adapted from fivetran + most pandas adapted from cookbooks/seaborn).

| measurement | wrong edits caught | false alarms on correct | UNVERIFIED | label |
|---|---|---|---|---|
| Set 1 (64 tasks), run 1 | 5/8 (62%) | 0/56 | 0/64 | UNTUNED |
| Set 2 (64 tasks), run 1 | 8/9 (89%) | 0/54 | 0/64 | UNTUNED |
| Set 1 after fixes | 8/8 | 0/56 | 0/64 | TUNED (set used) |
| Set 2 after one more fix | 9/9 | 0/54 | 0/64 | TUNED (set used) |
| Old 97-edit set after fixes (arm A) | 31/32 | 2/65 | 0/97 | TUNED (partly) |

Labels for set 2 were fixed by the oracle, except G1_02, G1_03 and G3_09 where the oracle's inputs were blind: I replayed the printed counterexample on both queries
and the outputs differ (labelled wrong AFTER seeing the verdicts; G3_11 excluded, old code crashes on every oracle input). Only 9 and 8 wrong edits per set: rates are wide
(89% on 9 edits could be 52-100%). The 90% target is NOT demonstrated untuned: best untuned is 8/9, pooled untuned 13/17 (76%).

Reliability (benchmark/agent_gate_fresh/reliability.py, 128 tasks x 3 fresh processes): 0 hangs, 0 tracebacks, same verdict 128/128, max 29 s per check.
Counterexample text differed between runs on F1_21 (its old query has an undefined tie, DuckDB thread order).
Python 3.11/3.12/3.13 tests: see PR 106 checks.

Fixes (all TUNED): pandas generator +60 seeded small random tables; SQL generator +NULL pairs in one row, +NULL on matched join rows, +consecutive-month dates, +random inputs on top of targeted ones.
Known weak: pandas inputs with nullable ints can flag edits whose old code never saw NULL ints (P_05, P_16 on the old set).
