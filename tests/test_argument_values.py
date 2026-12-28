"""Values filled in for a function's other arguments."""
import pytest

from fixwitness.equiv import callargs


def _bound(fn):
    return callargs.bind(fn, [object()], {"name": "str", "amount": "float"})


def test_a_frequency_argument_gets_a_frequency():
    def fill(df, frequency: str):
        return df

    assert _bound(fill)["frequency"] == "D"


def test_a_hashable_argument_gets_a_column_name():
    from typing import Hashable

    def pick(df, column_name: Hashable):
        return df

    assert _bound(pick)["column_name"] in ("name", "amount")
