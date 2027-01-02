"""Run the coming inputs of a check on idle cores.

What a query returns depends only on the query and the rows. So a result computed ahead is the one the loop would have
computed itself, and the loop still reads the inputs in order: the verdict is the same with one thread or four.
FIXWITNESS_THREADS sets the number of threads; 1 turns this off.
"""
from __future__ import annotations

import contextvars
import os
import queue
import threading

THREADS_ENV = "FIXWITNESS_THREADS"
MIN_ITEMS = 24   # fewer inputs than this are done before the threads have started
JOIN_SECONDS = 30   # most time to wait for a query in flight when the loop ends early
_local = threading.local()   # results the loop on this thread may take; the worker threads have none


def thread_count() -> int:
    """FIXWITNESS_THREADS, else one per CPU up to 4."""
    given = os.environ.get(THREADS_ENV, "").strip()
    if given:
        return max(1, int(given)) if given.isdigit() else 1
    return min(4, len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 1)


class _Job:
    """Both queries over one input, on one thread, so the second reads the tables the first loaded."""

    def __init__(self, run, queries, tables):
        self.run, self.queries, self.tables = run, queries, tables
        self.context = contextvars.copy_context()   # the check's settings, and its stop signal
        self.results: dict = {}
        self.done = threading.Event()
        self.cancelled = False

    def work(self) -> None:
        try:
            for sql, dialect in self.queries:
                if self.cancelled:
                    return
                notes: list = []
                try:
                    got = (True, self.context.run(self.run, sql, dialect, self.tables, notes), notes)
                except BaseException as exc:   # raised again by the loop, where it would have happened
                    got = (False, exc, notes)
                self.results[(sql, dialect)] = got
        finally:
            self.done.set()


def _serve(jobs: queue.SimpleQueue) -> None:
    while (job := jobs.get()) is not None:
        job.work()


def over(items, tables_of, queries, run, threads: int | None = None):
    """Yield `items` in order, while `run(sql, dialect, tables, notes)` for the next few happens on other threads.
    `queries` is [(sql, dialect), ...] and `tables_of(item)` the rows of an item."""
    items = list(items)
    threads = thread_count() if threads is None else threads
    if threads < 2 or len(items) < MIN_ITEMS:
        yield from items
        return
    queries = list(dict.fromkeys(queries))
    jobs: queue.SimpleQueue = queue.SimpleQueue()
    pending: dict[int, _Job] = {}
    # daemon threads: a query that never ends must not keep the process from exiting
    workers = [threading.Thread(target=_serve, args=(jobs,), name="fixwitness-ahead", daemon=True) for _ in range(threads)]
    for worker in workers:
        worker.start()
    before = getattr(_local, "pending", None)
    _local.pending = pending
    submitted = 1   # the first input runs on the caller's thread: it fills the caches the others read
    try:
        for i, item in enumerate(items):
            # a window of two per thread: a loop that stops at a difference wastes little
            while i and submitted < min(len(items), i + 2 * threads):
                if submitted >= i:
                    tables = tables_of(items[submitted])
                    pending[id(tables)] = job = _Job(run, queries, tables)
                    jobs.put(job)
                submitted += 1
            yield item
            pending.pop(id(tables_of(item)), None)
    finally:
        _local.pending = before
        for job in pending.values():
            job.cancelled = True
        for _ in workers:
            jobs.put(None)
        # wait for the queries in flight: a process that exits while a thread is inside DuckDB aborts
        for worker in workers:
            worker.join(JOIN_SECONDS)


def take(sql: str, dialect: str | None, tables, notes: list | None):
    """(result,) computed ahead for this query over exactly these rows, or None."""
    pending = getattr(_local, "pending", None)
    job = pending.get(id(tables)) if pending else None
    if job is None or job.tables is not tables or (sql, dialect) not in job.queries:
        return None
    job.done.wait()
    got = job.results.pop((sql, dialect), None)   # once: a second run of the same pair is a real second run
    if got is None:
        return None
    ok, value, said = got
    if notes is not None:
        notes.extend(n for n in said if n not in notes)
    if not ok:
        raise value
    return (value,)
