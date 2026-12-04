# Case study: pandas GH#59350, groupby-resample with `on=` and an unsorted index

**Status:** documented only. Nothing was submitted upstream. An upstream fix PR, pandas-dev/pandas#72257, is already open for this issue.

**Why this is written up:** it is a worked example of a silent wrong-result bug in a data library, traced from a public report to a root cause, with a candidate fix, a regression test, and the regression check that the candidate failed. It is intended as documentation and as source material for a write-up. It is not a claim of an upstream contribution.

## 1. The report

GitHub issue pandas-dev/pandas#59350, "BUG: groupby then resample on column gives incorrect results if the index is out of order" (fetched from the public issue page on 4 Dec 2026). The page did not show its open/closed state or its opening date, so neither is stated here.

The reporter's example: a two-row frame with `index=[1, 0]`, both rows in group `A`, datetimes one minute apart, and values `100` and `200`. Calling `groupby("group").resample("1min", on="datetime").aggregate({"value": "sum"})` gives `200` at 00:00 and `100` at 00:01. The reporter expects `100` at 00:00. Workarounds in the report: reset the index first, or set `datetime` as the index.

The reporter's environment was pandas 2.2.2 on Python 3.9.

## 2. Reproduction on the latest release

Latest pandas release at the time of the run: **3.1.2**, installed from PyPI into a fresh virtual environment on 4 Dec 2026. Running `repro.py` from the project folder gives:

```
index unordered:
                                  value
group datetime
A     2024-07-30 00:00:00+00:00    200
      2024-07-30 00:01:00+00:00    100
reset_index:
                                  value
group datetime
A     2024-07-30 00:00:00+00:00    100
      2024-07-30 00:01:00+00:00    200
```

So the bug reproduces on 3.1.2: the same input with a reset index gives the right answer, and the unsorted index does not.

## 3. Root cause location

The code is in `pandas/core/groupby/grouper.py`, in `Grouper`, in the branch that handles a grouper given by `key` when `self._indexer` is set (lines 367-375 of the pandas source). The original code is:

```python
reverse_indexer = self._indexer.argsort()
unsorted_ax = self._grouper.take(reverse_indexer)
ax = unsorted_ax.take(obj.index)
...
ax = self._grouper.take(obj.index)
```

The `take(obj.index)` calls index an array by the row labels of `obj`. A label is only a valid position when the index is `0..n-1` in order. With `index=[1, 0]`, label `1` is read as position `1`, so the values are attached to the wrong timestamps. Resetting the index makes labels and positions coincide, which is why the workaround works.

This explanation comes from reading the code and the diff. The patch below removes exactly those lines, and the repro then gives the right answer. I did not separately instrument the code to confirm the mechanism step by step.

## 4. Candidate fix and regression test

The candidate patch is kept in the project folder as `pandas-59350/pandas-main-pr.patch`. It does three things:

- **Fix** (`pandas/core/groupby/grouper.py`): drops the `take(obj.index)` steps. The `ax` is now built from the grouper directly, using the reverse indexer when one is set.
- **Regression test** (`pandas/tests/resample/test_resampler_grouper.py`): `test_groupby_resample_on_column_with_unsorted_index` builds the reporter's frame and checks the full result frame, including the `MultiIndex` of group and datetime, against the expected values.
- **Whatsnew entry** (`doc/source/whatsnew/v3.2.0.rst`): one line under Groupby/resample/rolling.

## 5. Verification

Every number below comes from a command run on 4 Dec 2026, unless marked as coming from a file.

| Check | Unpatched pandas 3.1.2 | Patched copy of pandas 3.1.2 |
|---|---|---|
| `repro.py` | wrong (200 at 00:00) | correct (100 at 00:00) |
| Regression test, run alone | 1 failed | 1 passed |
| `pandas/tests/resample` + `pandas/tests/groupby` | **28054 passed**, 921 skipped, 44 xfailed, 0 failed | **28052 passed, 2 failed**, 921 skipped, 44 xfailed |

The patched run was done on a copy of the installed package with the change applied by hand to `grouper.py`. It is not a build of the pandas source tree.

**The two failing tests** in the patched run, both existing tests in `pandas/tests/resample/test_resampler_grouper.py`:

- `test_groupby_resample_on_api_with_getitem`: `IndexError: index 2 out-of-bounds in add.reduceat [0, 2)` (raised in `pandas/core/groupby/ops.py`).
- `test_resample_groupby_agg`: `IndexError: indices are out-of-bounds` (raised in `pandas/core/indexers/utils.py`).

So **the candidate patch, as written, breaks two existing tests** on pandas 3.1.2. The cause is not yet established. My guess is that `obj.index` was doing necessary work for some input shapes, such as `on=` with a key that does not line up with the grouper, but I have not tested that.

**Conflict with the project file.** `pandas-59350/PR_READY_59350.md` says the resample and groupby suites gave "28345 passed, 917 skipped, 45 xfailed, identical before and after". That file's numbers did not reproduce here. My unpatched run has no failures, and my patched run has two. The file's counts may have come from a different pandas build or the main-branch test tree, which I did not have. The file is not a source I can verify, so I am not repeating its numbers as results.

## 6. Outcome

- **Upstream:** pandas-dev/pandas#72257, "BUG: groupby.resample(on=) misaligns values with a non-default index", is **open**. It was opened by another contributor on 20 Nov 2026 and links #59350. Its file list was not visible on the page I read, so I have not compared its diff with the candidate patch.
- **Our submission:** none. The PR was not opened, because the candidate patch fails two existing tests and because the issue already has an open fix PR.
- **Earlier attempts** mentioned in the project notes: I did not find or verify them.

## 7. What is verified and what is not

**Verified by command on 4 Dec 2026:**
- The bug reproduces on pandas 3.1.2 (the latest PyPI release that day).
- The candidate patch fixes the reproduction and the regression test, when applied to a copy of the installed package.
- The candidate patch causes 2 failures in the existing resample and groupby suites, where the unpatched copy has none.
- PR #72257 is open, and it links #59350 (from the public PR page).
- The issue text, example, and workarounds (from the public issue page).

**Not verified:**
- Issue #59350's open or closed state, and its opening date.
- The contents of PR #72257's diff.
- Whether the patch is correct on the pandas main branch. I used 3.1.2 only.
- The root cause of the two new test failures.
- The full pandas test suite (only the resample and groupby directories were run).
- The main-branch build, pre-commit, ruff, and mypy.
- The `pandas-review` self-review step required by pandas' contributing guide. It was not run.
- The counts in `PR_READY_59350.md`.

## 8. Notes for a write-up

- The bug gives no error. It returns plausible numbers in the wrong rows, so a test has to check the values, not only the shape.
- A workaround that works (reset the index) is a useful hint: it points at a label-versus-position mix-up.
- A candidate fix needs the whole related suite run, not only its own regression test. Here the regression test passed while two existing tests failed.
- An issue can already have an open fix. Check the issue's linked PRs before preparing a patch.
