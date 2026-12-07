# Version-diff benchmark

`fixwitness version-diff FILE.py:f --before "python=3.8 pandas==1.0.3 numpy<1.24" --after "python=3.11 pandas==1.5.3 numpy<2"`
runs the same function under two library environments on generated inputs. Any output difference is a
finding, with the smallest differing input. Environments are cached virtualenvs (uv if installed, else venv + pip).
Zero-row inputs are skipped, because old library versions often crash on an empty frame, which is noise.

Results (`run.py` -> `results.csv`, produced by the command, 6 cases):

| case | issue | pair | result |
|---|---|---|---|
| M19 | pandas #33200, quantile with NaN group keys | 1.0.3 -> 1.5.3 | caught |
| M20 | pandas #52151, min with observed=False | 1.5.3 -> 2.2.3 | **missed** |
| M21 | polars #16145, sort before rolling | 0.20.25 -> 1.9.0 | caught |
| C01-C03 | controls (group sum, filter+sort, polars filter) | same pairs | 0 false alarms |

Honest accounting:
- M20: the bug existed only on pandas development builds and never shipped in a release (1.5.3, 2.0.3, 2.1.0, 2.1.4, 2.2.3 all give the same output), so a release-pin diff cannot show it. Not reproducible, not a tool gap.
- M19 was caught on the second try, not the first. The first pair I chose (1.0.5 -> 1.4.4) had the bug on both sides, so it passed; the pair above comes from the issue (reported on 1.0.3). A second change was also made before the final run: skipping zero-row inputs (pandas 1.0.3 cannot build an empty frame). Untuned on first run: M21 only, 1 of 3. After those two labelled fixes: 2 of 3 documented cases, 0 of 3 controls false alarm. Tiny sample; not a catch rate.
- The user must supply the version pair. The tool does not search for which upgrade breaks the code.
- Needs network access to a package index. Tests that build environments run only with `FIXWITNESS_NETWORK_TESTS=1`.
