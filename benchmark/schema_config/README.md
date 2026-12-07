# Schema and config diff cases

7 cases (4 expected different: X01-X03 from a dev.to write-up, G01 from `study/MISSED_BUGS.md`; 3 equivalent controls).
Manifests are hand-built minimal dicts, so this measures the rules, not real dbt output.
First and only run, no tuning: caught 4/4, wrong 0/7 (`results.txt`). Rules and labels were written by the same author who read
the case descriptions, so treat this as a demonstration, not an independent accuracy number. Needs a fresh set from real manifests.
