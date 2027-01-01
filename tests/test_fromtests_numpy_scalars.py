import pytest

from fixwitness.equiv.fromtests import canon


def test_a_numpy_scalar_is_the_same_answer_as_the_python_one():
    np = pytest.importorskip("numpy")
    assert canon(np.False_) == canon(False)
    assert canon(np.int64(3)) == canon(3)
    assert canon(np.True_) != canon(False)
    assert canon(np.int64(3)) != canon(3.0)
