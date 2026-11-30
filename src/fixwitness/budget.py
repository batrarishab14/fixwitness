"""A time budget for a check: run the most varied cases first, and say how many ran.

A check that runs out of the caller's patience gives no answer at all, which is worse than an answer from
fewer cases. So the cases are put in an order that covers the most first (one case of every column/category
pair, then a second of each, and so on), the time they need is estimated from how long the original took on
the sample, and only as many as fit are run. A case that has started is always finished; cases that have
not started when the time is up are left out.
"""
from __future__ import annotations

import math

MIN_CASES = 10  # always run at least this many (or all, when there are fewer), whatever the budget says


def priority_order(cases: list) -> list[int]:
    """Indexes into `cases`, most useful first: the first case of every (column, category) pair (the
    tables as given, case 000, are first), then the second of each pair, and so on. Deterministic."""
    seen: dict[tuple, int] = {}
    keyed = []
    for i, c in enumerate(cases):
        key = (getattr(c, "column", None), getattr(c, "category", None))
        rank = seen.get(key, 0)
        seen[key] = rank + 1
        keyed.append((rank, i))
    return [i for _, i in sorted(keyed)]


def estimate_seconds(n_cases: int, seconds_per_run: float, workers: int) -> float:
    """Each case runs the original and the fix (a run each), `workers` cases at a time."""
    return n_cases * 2 * seconds_per_run / max(1, workers)


def cases_that_fit(n_cases: int, seconds_per_run: float, workers: int, remaining: float) -> int:
    """How many cases fit in `remaining` seconds (never fewer than MIN_CASES, never more than n_cases)."""
    if seconds_per_run <= 0:
        return n_cases
    fit = math.floor(max(0.0, remaining) * max(1, workers) / (2 * seconds_per_run))
    return min(n_cases, max(MIN_CASES, fit))


def minutes(seconds: float) -> str:
    if seconds >= 120 and abs(seconds / 60 - round(seconds / 60)) < 0.05:
        return f"{round(seconds / 60)} minutes"
    if seconds >= 60:
        return f"{seconds / 60:.1f} minutes"
    return f"{seconds:.0f} seconds"


def note(ran: int, total: int, budget: float, estimate: float | None, stopped: bool) -> str:
    why = (f"the time budget ran out" if stopped else
           f"running all of them would take about {minutes(estimate)}" if estimate is not None else "the time budget")
    return (f"ran {ran} of {total} cases to stay within {minutes(budget)} ({why}; one case of every column and "
            f"category was kept first); give --time-budget a larger number, or 0 for no limit, to run them all")
