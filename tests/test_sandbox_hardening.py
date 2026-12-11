"""A query or a data function under check cannot read host files, start programs or use the network."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from fixwitness import sql

try:
    import duckdb  # noqa: F401
    HAVE_DUCKDB = True
except ImportError:
    HAVE_DUCKDB = False
try:
    import pandas  # noqa: F401
    HAVE_PANDAS = True
except ImportError:
    HAVE_PANDAS = False

BUNDLE = sql.make_bundle({"t": b"a\n1\n2\n"}, {})


@unittest.skipUnless(HAVE_DUCKDB, "needs duckdb")
class DuckDbIsolation(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.secret = Path(self.tmp.name) / "secret.csv"
        self.secret.write_text("k\nsecret-value\n")

    def _fails(self, query):
        with self.assertRaises(Exception) as ctx:
            sql.run_query(query, BUNDLE, engine="duckdb", dbt="off")
        return str(ctx.exception)

    def test_read_csv_of_a_host_file_is_refused(self):
        msg = self._fails(f"select * from read_csv_auto('{self.secret}')")
        self.assertNotIn("secret-value", msg)

    def test_read_text_and_glob_are_refused(self):
        self._fails(f"select * from read_text('{self.secret}')")
        self._fails(f"select * from glob('{self.tmp.name}/*')")

    def test_copy_to_a_host_file_is_refused(self):
        out = Path(self.tmp.name) / "out.csv"
        self._fails(f"copy (select 1) to '{out}'")
        self.assertFalse(out.exists())

    def test_attach_is_refused(self):
        self._fails(f"attach '{self.tmp.name}/x.db'")

    def test_external_access_cannot_be_turned_back_on(self):
        self._fails("set enable_external_access=true")

    def test_normal_queries_still_run(self):
        out = sql.run_query("select sum(cast(a as int)) as s, strftime(date '2020-01-02', '%Y') as y, "
                            "json_extract_string('{\"k\": \"v\"}', '$.k') as j, "
                            "regexp_replace('aXb', 'X', '-') as r from t", BUNDLE, engine="duckdb", dbt="off")
        self.assertEqual(out.decode().splitlines()[1], "3,2020,v,a-b")


SCRIPT = '''
import pandas as pd
import os, socket, subprocess

def f(t):
    {body}
    return t
'''


@unittest.skipUnless(HAVE_PANDAS, "needs pandas")
class PythonGuard(unittest.TestCase):
    def _run(self, body, env=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name)
        (d / "s.py").write_text(SCRIPT.format(body=body))
        (d / "in.bundle").write_bytes(sql.make_bundle({"t": b"a\n1\n"}, {}))
        import fixwitness
        src = str(Path(fixwitness.__file__).resolve().parent.parent)  # the package may not be installed
        e = dict(os.environ, PYTHONPATH=src + os.pathsep + os.environ.get("PYTHONPATH", ""), **(env or {}))
        p = subprocess.run([sys.executable, "-m", "fixwitness.pyrun", "--function", "f", "--library", "pandas",
                            str(d / "s.py"), str(d / "in.bundle"), str(d / "out.csv")],
                           capture_output=True, text=True, env=e, cwd=d, timeout=120)
        return p, d

    def test_subprocess_is_blocked(self):
        p, d = self._run("subprocess.run(['touch', 'pwned'])")
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("blocked subprocess.Popen", p.stderr)
        self.assertFalse((d / "pwned").exists())

    def test_os_system_is_blocked(self):
        p, d = self._run("os.system('touch pwned')")
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertFalse((d / "pwned").exists())

    def test_exec_is_blocked(self):
        p, d = self._run("os.execv('/usr/bin/touch', ['touch', 'pwned'])")
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertFalse((d / "pwned").exists())

    def test_ctypes_libc_system_is_blocked(self):
        p, d = self._run("__import__('ctypes').CDLL(None).system(b'touch pwned')")
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("blocked ctypes.dlopen", p.stderr)
        self.assertFalse((d / "pwned").exists())

    def test_dynamic_import_of_subprocess_is_blocked(self):
        p, d = self._run("__import__('sub' + 'process').run(['touch', 'pwned'])")
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertFalse((d / "pwned").exists())

    def test_network_connect_is_blocked(self):
        p, _ = self._run("socket.create_connection(('127.0.0.1', 9), timeout=1)")
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("blocked socket.connect", p.stderr)

    def test_a_plain_function_still_runs(self):
        p, d = self._run("pass")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual((d / "out.csv").read_text().split(), ["a", "1"])

    def test_the_guard_can_be_switched_off(self):
        p, d = self._run("subprocess.run(['touch', 'ok'])", env={"FIXWITNESS_ALLOW_SYSTEM_CALLS": "1"})
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue((d / "ok").exists())


if __name__ == "__main__":
    unittest.main()
