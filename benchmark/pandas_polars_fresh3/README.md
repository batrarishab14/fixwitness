# pandas_polars_fresh3 (12 Dec 2026)
16 cases (8 divergent edits D01-D08, 8 equivalent rewrites E01-E08), written by Claude (same author as the tool) after the generator change
of the "Gemini job J" PR and never run through fixwitness before freezing (FROZEN.sha256). Labels checked with plain pandas on hand-made
frames (tools/make_and_probe.py). Run once each, no schema, `python run_fresh.py OUT.csv`, pandas 3.0.5, polars 2.2.0, Python 3.13.
UNTUNED. results/: fresh3_run1_untuned_main2bff532.csv (main before the change) and fresh3_run1_untuned_change.csv.
Result: both 7/8 caught, 0/8 false alarms. The one miss, D02 (UNSURE: 'pts' is not an inferred column, so old code crashed on every input),
is a schema-inference gap, as for F07/F08. The set does not separate the change from main (mean vs median D01 was already caught because the
inferred schema types 'pts' differently); see gemini-diffs/J/dropped_parts.md.
