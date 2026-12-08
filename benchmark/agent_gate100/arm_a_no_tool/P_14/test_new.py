import importlib.util
import os

import numpy as np
import pandas as pd
import pandas.testing as pdt

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


new = _load("new")
old = _load("old")


def sample():
    # includes a tie (9.0 twice in group 'a')
    return pd.DataFrame({'grp': ['a', 'b', 'a', 'a', 'b', 'c', 'a'],
                         'score': [5.0, 1.0, 9.0, 3.0, 7.0, 2.0, 9.0]})


def _aligned_rk(new_out, old_out):
    return new_out.loc[old_out.index, 'rk'].to_numpy(), old_out['rk'].to_numpy()


def test_ranks_match_old():
    df = sample()
    got, want = _aligned_rk(new.f(df), old.f(df))
    assert (got == want).all()


def test_top_score_is_rank_one():
    res = new.f(sample())
    top = res.loc[res['rk'] == 1].set_index('grp')['score'].to_dict()
    assert top == {'a': 9.0, 'b': 7.0, 'c': 2.0}


def test_columns_and_values_kept():
    df = sample()
    res = new.f(df)
    assert list(res.columns) == ['grp', 'score', 'rk']
    pdt.assert_frame_equal(res[['grp', 'score']], df)


def test_rk_is_integer():
    assert new.f(sample())['rk'].dtype.kind == 'i'


def test_nan_score_ranked_last_like_old():
    df = pd.DataFrame({'grp': ['a', 'a', 'a', 'b'], 'score': [np.nan, 2.0, 4.0, np.nan]})
    got, want = _aligned_rk(new.f(df), old.f(df))
    assert (got == want).all()


def test_random_matches_old():
    rng = np.random.default_rng(3)
    df = pd.DataFrame({'grp': rng.choice(list('abcd'), 200),
                       'score': rng.integers(0, 10, 200).astype(float)})
    got, want = _aligned_rk(new.f(df), old.f(df))
    assert (got == want).all()


def test_input_not_mutated():
    df = sample()
    before = df.copy()
    new.f(df)
    pdt.assert_frame_equal(df, before)
