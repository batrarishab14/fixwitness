"""check-edit --from-tests: old and new compared on the arguments the repository's own tests pass."""
import subprocess

import pytest

from fixwitness.checkedit import check_edit
from fixwitness.equiv import fromtests

OLD = '''class Basket:
    def __init__(self, prices):
        self.prices = prices


def total(basket, rate):
    out = 0
    for p in basket.prices:
        out += p
    return out * rate
'''
TESTS = '''from shop.money import Basket, total


def test_total():
    for prices in ([1, 2], [3], [], [10, 20, 30]):
        total(Basket(prices), 2)
'''


def _repo(tmp_path, new, old=OLD, tests=TESTS, extra=None):
    def git(*a):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.email=t@t", "-c", "user.name=t", *a], check=True, capture_output=True)
    (tmp_path / "shop").mkdir()
    (tmp_path / "shop" / "__init__.py").write_text("")
    (tmp_path / "shop" / "money.py").write_text(old)
    (tmp_path / "tests").mkdir()
    for rel, (before, _) in (extra or {}).items():
        (tmp_path / rel).write_text(before)
    (tmp_path / "tests" / "test_money.py").write_text(tests)
    git("init", "-q")
    git("add", "-A")
    git("commit", "-qm", "old")
    (tmp_path / "shop" / "money.py").write_text(new)
    for rel, (_, after) in (extra or {}).items():
        (tmp_path / rel).write_text(after)
    return str(tmp_path / "shop" / "money.py") + ":total"


def _check(target):
    return check_edit(target, out_dir=None, from_tests="")


def test_same_rewrite_of_a_function_that_takes_an_object(tmp_path):
    target = _repo(tmp_path, OLD.replace("    out = 0\n    for p in basket.prices:\n        out += p\n    return out * rate",
                                         "    return sum(basket.prices) * rate"))
    res = _check(target)
    assert res["status"] == "UNVERIFIED", res   # agreement on test calls is not proof
    assert "no difference on 4 calls your tests make" in res["reason"]


def test_a_changed_result_is_reported_with_the_call(tmp_path):
    res = _check(_repo(tmp_path, OLD.replace("return out * rate", "return out * rate if basket.prices else None")))
    assert res["status"] == "DIFFERS", res
    assert res["new_result"] == "None" and res["old_result"] == "0"


def test_a_new_change_to_an_argument_is_a_difference(tmp_path):
    res = _check(_repo(tmp_path, OLD.replace("    out = 0\n", "    basket.prices.append(0)\n    out = 0\n")))
    assert res["status"] == "DIFFERS", res


def test_a_changed_line_no_test_reaches_is_not_same(tmp_path):
    res = _check(_repo(tmp_path, OLD.replace("    out = 0\n", "    if rate == 7:\n        return 0\n    out = 0\n")))
    assert res["status"] == "UNVERIFIED", res
    assert "never ran" in res["reason"]


def test_each_side_runs_with_its_own_helpers_in_other_files(tmp_path):
    old = "from shop.rates import scale\n" + OLD.replace("return out * rate", "return scale(out, rate)")
    target = _repo(tmp_path, old.replace("    out = 0\n    for p in basket.prices:\n        out += p\n",
                                         "    out = sum(basket.prices)\n"), old=old,
                   extra={"shop/rates.py": ("def scale(a, b):\n    return a * b\n", "def scale(a, b):\n    return a * b + 1\n")})
    res = _check(target)
    assert res["status"] == "DIFFERS", res


def test_a_result_that_differs_from_run_to_run_is_not_a_difference(tmp_path):
    old = "import random\n" + OLD.replace("return out * rate", "return out * rate + random.random()")
    res = _check(_repo(tmp_path, old.replace("    out = 0\n", "    out = 0  # start\n    out += 0\n"), old=old))
    assert res["status"] == "UNVERIFIED", res


def test_a_row_order_that_changes_from_run_to_run_is_not_a_difference(tmp_path):
    old = "import os\n" + OLD.replace("    return out * rate", "    return [out * rate, os.urandom(8)]")
    res = _check(_repo(tmp_path, old.replace("    out = 0\n", "    out = 0\n    out += 0\n"), old=old))
    assert res["status"] == "UNVERIFIED", res


def test_a_differently_written_expression_is_not_called_a_difference(tmp_path):
    pytest.importorskip("polars")
    old = "import polars as pl\n\n\ndef total(basket, rate):\n    return pl.col(basket) * rate\n"
    tests = "from shop.money import total\n\n\ndef test_total():\n    for c in 'abcd':\n        total(c, 2)\n"
    res = _check(_repo(tmp_path, old.replace("pl.col(basket) * rate", "rate * pl.col(basket)"), old=old, tests=tests))
    assert res["status"] == "UNVERIFIED", res


def test_without_the_flag_no_test_is_run(tmp_path):
    target = _repo(tmp_path, OLD.replace("return out * rate", "return out * rate + 0"), tests="raise SystemExit('ran')\n")
    assert check_edit(target, out_dir=None)["status"] == "UNVERIFIED"


def test_polars_rows_in_another_order_are_not_a_difference(tmp_path):
    pytest.importorskip("polars")
    old = "import polars as pl\n\n\ndef total(basket, rate):\n    return pl.DataFrame({'a': [basket, rate]})\n"
    tests = "from shop.money import total\n\n\ndef test_total():\n    for n in range(4):\n        total(n, 9)\n"
    res = _check(_repo(tmp_path, old.replace("[basket, rate]", "[rate, basket]"), old=old, tests=tests))
    assert res["status"] == "UNVERIFIED" and "another order" in res["reason"], res


def test_the_whole_suite_runs_when_the_files_naming_the_function_do_not_call_it(tmp_path):
    old = OLD + "\n\ndef bill(basket):\n    return total(basket, 2)\n"
    target = _repo(tmp_path, old.replace("    out = 0\n    for p in basket.prices:\n        out += p\n", "    out = sum(basket.prices)\n"),
                   old=old, tests="# total is checked elsewhere\ndef test_nothing():\n    pass\n",
                   extra={"tests/test_bill.py": ("from shop.money import Basket, bill\n\n\ndef test_bill():\n"
                                                 "    for n in range(4):\n        bill(Basket([n, 1]))\n",) * 2})
    res = _check(target)
    assert res["status"] == "UNVERIFIED" and "no difference on" in res["reason"], res


def test_an_object_built_by_the_new_code_is_not_replayed_on_the_old(tmp_path):
    old = ("class T:\n    def __init__(self):\n        self.base = 2\n\n    def total(self, x):\n"
           "        return x * self.base\n")
    new = ("class T:\n    def __init__(self):\n        self.base = 2\n        self.shift = 1\n\n"
           "    def total(self, x):\n        return x * self.base + self.shift\n")
    tests = "from shop.money import T\n\n\ndef test_total():\n    for x in (1, 2, 3):\n        T().total(x)\n"
    target = _repo(tmp_path, new, old, tests).replace(":total", ":T.total")
    res = _check(target)
    assert res["status"] == "UNVERIFIED" and "state this version" in res["reason"], res


def test_a_replay_cut_short_is_not_called_same(tmp_path):
    body = ("def total(x):\n    if 'pytest' not in sys.modules and x > 3:\n        time.sleep(60)\n    return x + {}\n")
    old, new = "import sys\nimport time\n\n\n" + body.format("0"), "import sys\nimport time\n\n\n" + body.format("0 + 0")
    tests = "from shop.money import total\n\n\ndef test_total():\n    for x in range(8):\n        total(x)\n"
    target = _repo(tmp_path, new, old, tests)
    res = fromtests.check(target, "HEAD", timeout=8)
    assert res["status"] == "UNVERIFIED" and "calls left" in res["reason"], res


def test_a_change_the_recorded_calls_cannot_see_is_not_same(tmp_path):
    # every test uses a positive rate, so the new guard runs and never matters
    res = _check(_repo(tmp_path, OLD.replace("return out * rate", "return out * max(rate, 0)")))
    assert res["status"] == "UNVERIFIED", res
    assert "cannot tell" in res["reason"]


def test_a_test_file_that_was_deleted_but_is_still_tracked_is_skipped(tmp_path):
    target = _repo(tmp_path, OLD.replace("    out = 0\n    for p in basket.prices:\n        out += p\n", "    out = sum(basket.prices)\n"),
                   extra={"tests/test_gone.py": ("", "")})
    (tmp_path / "tests" / "test_gone.py").unlink()
    res = _check(target)
    assert res["status"] == "UNVERIFIED" and "no difference on" in res["reason"], res


def test_two_level_indexes_can_be_compared():
    pd = pytest.importorskip("pandas")
    a = pd.MultiIndex.from_tuples([(1, "a"), (2, "b")])
    assert fromtests.canon(a) == fromtests.canon(a.copy())
    assert fromtests.canon(a) != fromtests.canon(a[::-1])


def test_an_argument_that_loads_differently_on_each_side_is_not_a_difference(tmp_path):
    # the basket holds a function of the edited module, so each side has its own copy of it
    old = OLD.replace("self.prices = prices", "self.prices = prices\n        self.label = label") + "\n\ndef label():\n    return 'a'\n"
    new = old.replace("return 'a'", "return 'b'").replace("    out = 0\n", "    out = 0  # start\n    out += 0\n")
    res = _check(_repo(tmp_path, new, old=old))
    assert res["status"] != "DIFFERS", res


def test_a_zip_result_is_compared_by_its_items(tmp_path):
    old = OLD.replace("return out * rate", "return zip(basket.prices, [out * rate] * len(basket.prices))")
    res = _check(_repo(tmp_path, old.replace("[out * rate]", "[out + rate]"), old=old))
    assert res["status"] == "DIFFERS", res


def test_random_state_is_compared_by_its_state():
    np = pytest.importorskip("numpy")
    for make in (np.random.RandomState, np.random.default_rng):
        assert fromtests.canon(make(1)) == fromtests.canon(make(1))
        assert fromtests.canon(make(1)) != fromtests.canon(make(2))


def test_a_moved_statement_is_not_same(tmp_path):
    # every basket has prices, so the guard always passes and the move never shows
    old = OLD.replace("    out = 0\n", "    share = rate / len(basket.prices or [1])\n    if rate < 0:\n        raise ValueError\n    out = 0\n")
    new = OLD.replace("    out = 0\n", "    if rate < 0:\n        raise ValueError\n    share = rate / len(basket.prices or [1])\n    out = 0\n")
    res = _check(_repo(tmp_path, new, old=old))
    assert res["status"] == "UNVERIFIED" and "moved" in res["reason"], res


def test_a_new_argument_the_calls_do_not_exercise_is_not_same(tmp_path):
    old = OLD.replace("return out * rate", "return sorted([out * rate])[0]")
    res = _check(_repo(tmp_path, old.replace("[out * rate])", "[out * rate], reverse=True)"), old=old))
    assert res["status"] == "UNVERIFIED" and "reverse" in res["reason"], res


def test_a_decorator_that_does_not_say_what_it_wraps_is_seen_through(tmp_path):
    old = ("def logged(func):\n    def wrapper(*args):\n        return func(*args)\n    return wrapper\n\n\n"
           + OLD.replace("def total", "@logged\ndef total"))
    res = _check(_repo(tmp_path, old.replace("return out * rate", "return out * rate + 1"), old=old))
    assert res["status"] == "DIFFERS", res


def test_an_object_that_holds_nothing_is_compared_by_its_class():
    class A:
        pass

    class B:
        pass

    assert fromtests.canon(A()) == fromtests.canon(A())
    assert fromtests.canon(A()) != fromtests.canon(B())
    with pytest.raises(fromtests.Incomparable):
        fromtests.canon(object())


class _Settings:
    """Reads its fields through __getattr__, which recurses when pickle restores it the default way."""

    def __init__(self):
        self.fields = {"rate": 2}

    def __getattr__(self, name):
        try:
            return self.fields[name]
        except KeyError:
            raise AttributeError(name) from None


def test_an_object_with_getattr_a_weakref_and_a_module_can_be_saved():
    import math
    import pickle
    import weakref

    class Kept:
        pass

    kept = Kept()
    held = _Settings()
    held.ref, held.module = weakref.ref(kept), math
    back = pickle.loads(fromtests._dumps(held))
    assert back.rate == 2 and back.module is math
    assert isinstance(back.ref, weakref.ReferenceType) and back.ref() is None


BOXED = """class Basket:
    def __init__(self, prices):
        self.prices = prices

    def total(self, rate):
        out = 0
        for p in self.prices:
            out += p
        return out * rate
"""
BOXED_TESTS = """from shop.money import Basket


def test_total():
    for prices in ([1, 2], [3], [], [10, 20, 30]):
        Basket(prices).total(2)
"""
NONE_WHEN_EMPTY = BOXED.replace("return out * rate", "return out * rate if self.prices else None")


def _method(tmp_path, new, tests=BOXED_TESTS):
    return _repo(tmp_path, new, BOXED, tests).replace(":total", ":Basket.total")


def test_the_tests_supply_the_object_without_being_asked(tmp_path):
    res = check_edit(_method(tmp_path, NONE_WHEN_EMPTY), out_dir=None, use_tests=True)
    assert res["status"] == "DIFFERS", res


def test_the_fallback_can_be_left_off(tmp_path):
    res = check_edit(_method(tmp_path, NONE_WHEN_EMPTY), out_dir=None)
    assert res["status"] == "UNVERIFIED", res


def test_the_fallback_does_not_run_tests_the_edit_added_or_changed(tmp_path):
    # only rate 7 differs: a value the new tests pass and no edge value can produce
    target = _method(tmp_path, BOXED.replace("return out * rate", "return None if rate == 7 else out * rate"))
    newer = BOXED_TESTS.replace("total(2)", "total(7)")
    (tmp_path / "tests" / "test_money.py").write_text(newer)
    (tmp_path / "tests" / "test_added.py").write_text(newer)
    res = check_edit(target, out_dir=None, use_tests=True)
    assert res["status"] == "UNVERIFIED", res
    assert check_edit(target, out_dir=None, from_tests="")["status"] == "DIFFERS"


def test_an_impure_function_is_not_replayed(tmp_path):
    impure = NONE_WHEN_EMPTY.replace("        out = 0\n", "        print(open(__file__).name)\n        out = 0\n")
    res = check_edit(_method(tmp_path, impure), out_dir=None, use_tests=True)
    assert res["status"] == "UNVERIFIED" and "from your tests" not in res["reason"], res


def test_tests_that_cannot_start_are_reported(tmp_path):
    target = _method(tmp_path, NONE_WHEN_EMPTY)
    (tmp_path / "pytest.ini").write_text("[pytest]\naddopts = --no-such-option\n")
    res = check_edit(target, out_dir=None, from_tests="")
    assert res["status"] == "UNVERIFIED" and "the tests did not start" in res["reason"], res


NO_EMPTY = """from shop.money import Basket, total


def test_total():
    for prices in ([1, 2], [3], [10, 20, 30]):
        total(Basket(prices), 2)
"""


def test_an_edge_value_the_tests_never_pass_is_tried(tmp_path):
    changed = OLD.replace("return out * rate", "return out * rate if basket.prices else None")
    res = _check(_repo(tmp_path, changed, tests=NO_EMPTY))
    assert res["status"] == "DIFFERS" and "edge value" in res["reason"], res
    assert res["old_result"] == "0" and res["new_result"] == "None"


def test_an_error_on_an_edge_value_is_not_a_difference(tmp_path):
    changed = OLD.replace("    out = 0\n", "    basket.prices[0]\n    out = 0\n")
    res = _check(_repo(tmp_path, changed, tests=NO_EMPTY))
    assert res["status"] == "UNVERIFIED", res
