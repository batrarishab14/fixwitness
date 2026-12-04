"""docs/playground/fw_browser.py runs `fixwitness check` with no processes and no threads, as in Pyodide."""

import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
PLAYGROUND = ROOT / "docs" / "playground"
sys.path.insert(0, str(ROOT / "src"))

ORDERS = "order_id,customer_id,amount,status\n1,10,12.50,paid\n2,10,300.75,paid\n3,11,99.99,refunded\n" \
         "4,12,5.25,paid\n5,12,,paid\n"
CUSTOMERS = "customer_id,name,region\n10,Acme Ltd,east\n11,Globex,west\n12,Initech,east\n"
REVENUE = ("select c.region, sum(o.amount) as revenue, count(*) as orders\nfrom orders o join customers c "
           "on c.customer_id = o.customer_id\nwhere o.status = 'paid'\ngroup by c.region")


def _no_process(*a, **k):
    raise OSError("no processes in this test")


def _no_thread(self):
    raise RuntimeError("can't start new thread")


class BrowserPlaygroundTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(PLAYGROUND))
        import fw_browser
        cls.fw = fw_browser

    @classmethod
    def tearDownClass(cls):
        sys.path.remove(str(PLAYGROUND))

    def _check(self, after):
        from fixwitness import core, runner
        saved = (runner.subprocess, runner._kill_group, core.ThreadPoolExecutor, sys.executable)
        try:
            with mock.patch.object(subprocess, "Popen", _no_process), \
                    mock.patch.object(threading.Thread, "start", _no_thread), \
                    tempfile.TemporaryDirectory() as tmp:
                self.fw.install()
                return self.fw.check(REVENUE, after, {"orders": ORDERS, "customers": CUSTOMERS}, str(Path(tmp) / "w"))
        finally:
            runner.subprocess, runner._kill_group, core.ThreadPoolExecutor, sys.executable = saved

    def test_fail_without_processes_or_threads(self):
        r = self._check(REVENUE.replace("count(*)", "count(o.amount)"))
        self.assertEqual(r["exit_code"], 1, r["stderr"])
        self.assertIn("## fixwitness: FAIL", r["stdout"])
        self.assertIn("'east' changes from 4 to 3", r["stdout"])

    def test_pass_refactor(self):
        r = self._check("with paid as (select customer_id, amount from orders where status = 'paid')\n"
                        "select c.region, sum(p.amount) as revenue, count(*) as orders\n"
                        "from paid p inner join customers c using (customer_id)\ngroup by 1")
        self.assertEqual(r["exit_code"], 0, r["stderr"])
        self.assertIn("## fixwitness: PASS", r["stdout"])

    def test_only_the_sql_runner_starts(self):
        with self.assertRaises(OSError):
            self.fw.InProcess(["bash", "-c", "true"])

    def test_zip_holds_the_package_and_runner(self):
        names = set(zipfile.ZipFile(PLAYGROUND / "fixwitness-py.zip").namelist())
        self.assertIn("fw_browser.py", names)
        for mod in ("cli.py", "core.py", "sql.py", "sqlrun.py", "runner.py"):
            self.assertIn("fixwitness/" + mod, names)


if __name__ == "__main__":
    unittest.main()
