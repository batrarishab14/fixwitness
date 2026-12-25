"""Run `fixwitness check` inside Pyodide (Python compiled to WebAssembly, in a browser tab).

The fixwitness package is used unchanged. A browser tab cannot start processes or threads, so two
things are swapped here, and only here:

* the SQL runner. fixwitness runs each side of each case as `python -m fixwitness.sqlrun QUERY INPUT
  OUTPUT` in a child process; in the browser that same `fixwitness.sqlrun.main` is called in-process
  with the same arguments, in the same working directory. Any other program is refused.
* the thread pool that runs cases in parallel becomes a plain loop, so cases run one after another.

Everything else (the generated cases, the comparison, the shrinking, the report and the verdict) is
the fixwitness code path of `fixwitness check --before a.sql --after b.sql --table t=t.csv`.
"""

from __future__ import annotations

import contextlib
import io
import os
import subprocess
import sys
import types


class SerialPool:
    """Stands in for concurrent.futures.ThreadPoolExecutor: runs each call in turn."""

    def __init__(self, max_workers=None):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def map(self, fn, iterable):
        return map(fn, iterable)


class InProcess:
    """Stands in for subprocess.Popen, for the one command fixwitness's SQL mode starts."""

    def __init__(self, argv, cwd=None, env=None, stdin=None, stdout=None, stderr=None, start_new_session=False):
        from fixwitness import sqlrun
        if len(argv) < 3 or list(argv[1:3]) != ["-m", "fixwitness.sqlrun"]:
            raise OSError(f"only fixwitness.sqlrun can run in the browser, not {argv[0]!r}")
        self.pid = 0
        out, err = io.StringIO(), io.StringIO()
        here = os.getcwd()
        try:
            os.chdir(str(cwd) if cwd else here)
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                self.returncode = sqlrun.main(list(argv[3:]))
        except SystemExit as exc:  # argparse
            self.returncode = exc.code if isinstance(exc.code, int) else 2
        finally:
            os.chdir(here)
        self._out, self._err = out.getvalue().encode(), err.getvalue().encode()

    def communicate(self, timeout=None):
        return self._out, self._err


def install() -> None:
    from fixwitness import core, runner
    if os.path.basename(sys.executable or "") not in ("python", "python3"):
        sys.executable = "python3"  # the runner only accepts an interpreter name it knows
    runner.subprocess = types.SimpleNamespace(
        Popen=InProcess, PIPE=subprocess.PIPE, DEVNULL=subprocess.DEVNULL,
        TimeoutExpired=subprocess.TimeoutExpired, SubprocessError=subprocess.SubprocessError,
        run=subprocess.run)
    runner._kill_group = lambda proc: None
    core.ThreadPoolExecutor = SerialPool


def check(before_sql: str, after_sql: str, tables: dict[str, str], workdir: str = "/tmp/fw") -> dict:
    """Write the inputs to files and run `fixwitness check --before ... --after ... --table ...`."""
    import shutil
    from fixwitness import cli
    shutil.rmtree(workdir, ignore_errors=True)
    os.makedirs(workdir)
    with open(os.path.join(workdir, "before.sql"), "w", encoding="utf-8") as fh:
        fh.write(before_sql)
    with open(os.path.join(workdir, "after.sql"), "w", encoding="utf-8") as fh:
        fh.write(after_sql)
    argv = ["check", "--before", "before.sql", "--after", "after.sql"]
    for name, text in tables.items():
        with open(os.path.join(workdir, f"{name}.csv"), "w", encoding="utf-8") as fh:
            fh.write(text)
        argv += ["--table", f"{name}={name}.csv"]
    out, err = io.StringIO(), io.StringIO()
    here = os.getcwd()
    os.chdir(workdir)
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(argv)
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else 2
    finally:
        os.chdir(here)
    return {"exit_code": code, "stdout": out.getvalue(), "stderr": err.getvalue(),
            "command": "fixwitness " + " ".join(argv)}
