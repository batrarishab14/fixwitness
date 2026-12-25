"""The time budget: a slow check still finishes, says how many cases ran, and replays the same cases."""
import os
import shutil
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fixwitness.budget import MIN_CASES, cases_that_fit, estimate_seconds, minutes, priority_order  # noqa: E402
from fixwitness.cases import Case  # noqa: E402
from fixwitness.config import ConfigError, load_config  # noqa: E402
from fixwitness.core import replay, run_check  # noqa: E402

SAMPLE = "id,name,amount\n1,alpha,1.5\n2,beta,2.5\n3,gamma,3.5\n"
SLOW = textwrap.dedent("""
    import csv, sys, time
    time.sleep({sleep})
    rows = list(csv.DictReader(open(sys.argv[1])))
    w = csv.writer(open(sys.argv[2], "w", newline=""))
    w.writerow(["id", "amount"])
    for r in rows:
        w.writerow([r["id"], {expr}])
""")


def case(i, column, category):
    return Case(id=f"{i:03d}", category=category, kind="valid", column=column, value="v", content=b"")


class OrderTests(unittest.TestCase):
    def test_one_case_per_column_category_pair_comes_first(self):
        cases = [case(0, "a", "empty"), case(1, "a", "empty"), case(2, "a", "null"), case(3, "b", "empty"),
                 case(4, "a", "null"), case(5, "b", "empty")]
        order = priority_order(cases)
        self.assertEqual(sorted(order[:3]), [0, 2, 3])        # the three pairs
        self.assertEqual(sorted(order), list(range(6)))
        self.assertEqual(order, priority_order(cases))        # deterministic

    def test_cases_that_fit(self):
        self.assertEqual(estimate_seconds(300, 1.0, 4), 150.0)
        self.assertEqual(cases_that_fit(300, 1.0, 4, 100), 200)   # 100 s * 4 workers / (2 runs * 1 s)
        self.assertEqual(cases_that_fit(300, 1.0, 4, 1000), 300)  # all fit
        self.assertEqual(cases_that_fit(300, 5.0, 1, 1), MIN_CASES)  # never fewer than the floor
        self.assertEqual(cases_that_fit(5, 5.0, 1, 1), 5)         # and never more than there are
        self.assertEqual(cases_that_fit(300, 0.0, 4, 1), 300)

    def test_minutes(self):
        self.assertEqual(minutes(600), "10 minutes")
        self.assertEqual(minutes(90), "1.5 minutes")
        self.assertEqual(minutes(30), "30 seconds")


class BudgetRunTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="fixwitness-budget-"))
        (self.tmp / "sample.csv").write_text(SAMPLE)
        self.write("before.py", expr='r["amount"]')
        self.write("after.py", expr='r["amount"]')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, name, sleep=0.3, expr='r["amount"]'):
        (self.tmp / name).write_text(SLOW.format(sleep=sleep, expr=expr))

    def cfg(self, **kw):
        return load_config(None, {"before": str(self.tmp / "before.py"), "after": str(self.tmp / "after.py"),
                                  "sample": str(self.tmp / "sample.csv"),
                                  "run": f"{sys.executable} {{script}} {{input}} {{output}}", "workers": 2,
                                  "attacks": False, "review_unseen": False, **kw})

    def test_slow_check_runs_fewer_cases_and_says_so(self):
        t0 = time.time()
        proof = run_check(self.cfg(time_budget=5))
        took = time.time() - t0
        total = len(proof["cases"])
        self.assertEqual(proof["verdict"], "PASS")
        self.assertEqual(total, proof["config"]["case_limit"])
        self.assertLess(total, 300)
        self.assertGreaterEqual(total, MIN_CASES)
        self.assertTrue(any(n.startswith(f"ran {total} of ") and "to stay within 5 seconds" in n
                            for n in proof["notes"]), proof["notes"])
        self.assertLess(took, 40)

    def test_no_limit_runs_all_and_adds_no_note(self):
        proof = run_check(self.cfg(time_budget=0, max_cases=20, workers=4))
        self.assertNotIn("case_limit", proof["config"])
        self.assertFalse(any(n.startswith("ran ") for n in proof["notes"]))

    def test_fast_check_inside_budget_is_untouched(self):
        self.write("before.py", sleep=0)
        self.write("after.py", sleep=0)
        proof = run_check(self.cfg(time_budget=600, max_cases=30))
        self.assertNotIn("case_limit", proof["config"])
        self.assertFalse(any(n.startswith("ran ") for n in proof["notes"]))

    def test_slow_check_runs_fewer_than_all_cases(self):
        self.write("before.py", sleep=0.1)
        self.write("after.py", sleep=0.1, expr='r["amount"] or "x"')  # differs only when amount is empty
        proof = run_check(self.cfg(time_budget=5))
        self.assertLess(proof["config"]["case_limit"] or 10**6, 209)   # fewer than all 209 cases ran

    def test_difference_is_still_found_with_fewer_cases(self):
        # The count the budget picks depends on how long the original takes on this machine, so the test fixes
        # the count. In priority order the differing case (an empty amount) is among the first 26 cases:
        # 10 to 25 cases pass, 26 and up fail. With 26 the one-per-pair set still finds it.
        self.write("before.py", sleep=0.1)
        self.write("after.py", sleep=0.1, expr='r["amount"] or "x"')  # differs only when amount is empty
        # The count is fixed above, so the budget here only decides when cases stop being started. A long one keeps
        with mock.patch("fixwitness.core.cases_that_fit", return_value=26):
            proof = run_check(self.cfg(time_budget=120))
        self.assertEqual(proof["config"]["case_limit"], 26)
        self.assertEqual(proof["verdict"], "FAIL")

    def test_replay_runs_the_same_cases(self):
        proof = run_check(self.cfg(time_budget=5))
        self.assertTrue(proof["config"]["case_limit"])
        proof["replay"]["settings"]["workers"] = 2
        result = replay(proof)
        self.assertTrue(result["reproduced"], result)

    def test_negative_budget_is_refused(self):
        with self.assertRaises(ConfigError):
            self.cfg(time_budget=-1).validate()


if __name__ == "__main__":
    unittest.main()
