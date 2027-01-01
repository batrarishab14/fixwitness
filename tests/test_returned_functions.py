import pytest

from fixwitness.equiv import values


def _old():
    def f(text):
        return text.str.count(" ") + 1
    return f


def _new():
    def f(text):
        return text.str.split().str.len()
    return f


def _renamed():
    def f(words):
        return words.str.count(" ") + 1
    return f


def test_returned_functions_that_differ_are_reported():
    pytest.importorskip("pandas")
    got = values.compare(_old, _new, [])
    assert got["status"] == "FAIL_DIVERGENCE", got
    assert "returned function" in got["counterexample"]["difference"]["detail"]


def test_returned_functions_that_agree_on_the_samples_are_not_called_the_same():
    pytest.importorskip("pandas")
    assert values.compare(_old, _renamed, [])["status"] == "UNSURE"
