"""Check several models of a dbt change at once, each in its own Python process.

A model's answer depends only on its two queries, the schema and the seed, so models can be checked side by side.
Anything that goes wrong in a worker (a crash, no result, a time limit reached while sharing the machine) is
checked again in this process, so the answer is the one a run without workers gives. FIXWITNESS_WORKERS=1 turns
workers off.
"""
from __future__ import annotations

import os
import pickle
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

WORKERS_ENV = "FIXWITNESS_WORKERS"
_MEMORY_PER_WORKER = 2 * 1024 ** 2   # kB
_START = ("import sys; sys.path.insert(0, sys.argv.pop(1)); "
          "from fixwitness.dbtworker import main; main()")


def worker_count() -> int:
    """FIXWITNESS_WORKERS, else one per CPU up to 4, and no more than the free memory holds."""
    given = os.environ.get(WORKERS_ENV, "").strip()
    if given:
        return max(1, int(given)) if given.isdigit() else 1
    count = min(4, len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 1)
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                count = min(count, int(line.split()[1]) // _MEMORY_PER_WORKER)
    except (OSError, ValueError, IndexError):
        pass
    return max(1, count)


def _in_process(check, args: dict) -> bool:
    """True when this run holds settings a new process would not have."""
    from fixwitness import dbtimpact, nativeengine, sqlequiv
    from fixwitness.equiv import sql_adapter
    return (nativeengine.current() is not None or sql_adapter.budget_left() is not None
            or check.__module__ != dbtimpact.__name__ or dbtimpact._compare_model.__module__ != dbtimpact.__name__
            or sqlequiv.check_equivalence.__module__ != sqlequiv.__name__)


def run(check, todo: list, args: dict, allowed: bool) -> None:
    """check(row, model, role, **args) for every (row, model, role) of `todo`; each answer ends up in its row."""
    workers = min(worker_count(), len(todo)) if allowed else 1
    if workers < 2 or _in_process(check, args):
        for row, model, role in todo:
            check(row, model, role, **args)
        return
    from fixwitness import ahead, proofenvelope, semantics
    # the models share the cores: each worker runs its inputs ahead only on its share of them
    env = dict(os.environ, **{ahead.THREADS_ENV: str(max(1, ahead.thread_count() // workers))})
    shared = {"args": args, "tool": proofenvelope.current_tool(), "semantics": semantics.ENABLED}
    limit = args.get("model_timeout") or 0
    running: set = set()
    with tempfile.TemporaryDirectory(prefix="fixwitness_workers_") as td:
        def one(index: int) -> dict | None:
            row, model, role = todo[index]
            job, out = Path(td) / f"{index}.job", Path(td) / f"{index}.out"
            try:
                job.write_bytes(pickle.dumps(dict(shared, row=row, model=model, role=role)))
                # -P: the folder being checked is never on the worker's import path
                proc = subprocess.Popen([sys.executable, "-P", "-c", _START, str(Path(__file__).resolve().parents[1]),
                                         str(job), str(out)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL, env=env)
                running.add(proc)
                try:
                    proc.communicate(timeout=3 * limit + 120 if limit else None)
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait()
                    running.discard(proc)
                return pickle.loads(out.read_bytes()) if proc.returncode == 0 else None
            except Exception:
                return None

        pool = ThreadPoolExecutor(workers)
        try:
            answers = list(pool.map(one, range(len(todo))))
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
            for proc in list(running):
                proc.kill()
    for (row, model, role), answer in zip(todo, answers):
        if answer is None or answer.get("reason_code") == "TIMEOUT":
            check(row, model, role, **args)
        else:
            row.clear()
            row.update(answer)


def main() -> None:
    job_path, out_path = sys.argv[1:3]
    job = pickle.loads(Path(job_path).read_bytes())   # written by run() in this user's own temporary folder
    from fixwitness import dbtimpact, proofenvelope, semantics
    semantics.ENABLED = job["semantics"]
    with proofenvelope.entry(job["tool"]):
        row = dbtimpact._check_one(job["row"], job["model"], job["role"], **job["args"])
    Path(out_path).write_bytes(pickle.dumps(row))
