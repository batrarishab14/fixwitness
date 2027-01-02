"""Removals that cannot change anything are not read as "cannot tell"."""
import ast
import textwrap

import pytest

from fixwitness.equiv import hardsame


def skipped(new: str, old: str = "def f(x):\n    return x\n") -> list[str]:
    nodes = [ast.parse(textwrap.dedent(s)).body[0] for s in (new, old)]
    return [label for label, _, _ in hardsame._mutations(*nodes, ordered=False) if label.endswith("skipped")]


@pytest.mark.parametrize("chain", [
    'subs.select("region", "price").groupBy("region").sum("price")',
    'subs.select("region", "price").groupBy("region").agg(F.sum("price").alias("price"))',
    'subs.select("region", "price").group_by("region").agg(pl.col("price").sum())',
])
def test_a_select_before_a_grouping_that_names_its_columns(chain):
    labels = skipped(f"def f(subs):\n    return {chain}\n")
    tried = any(label.startswith("`subs.select('region', 'price')`") for label in labels)
    assert tried == ("pl.col" in chain)   # only the forms read with certainty are left out


@pytest.mark.parametrize("chain", [
    'subs.select("region", "price").groupBy("region").sum()',
    'subs.select("region", "price").groupBy("region").agg(F.collect_list(F.struct("*")))',
    'subs.select("region", "price").groupBy("region").agg(F.sum("qty"))',
    'subs.select("region", "price").distinct().groupBy("region").sum("price")',
])
def test_a_select_that_can_matter_is_still_tried(chain):
    assert any(label.startswith("`subs.select('region', 'price')`") for label in skipped(f"def f(subs):\n    return {chain}\n"))


def check(tmp_path, old: str, new: str):
    pytest.importorskip("polars")
    from fixwitness.equiv.engine import load_builtin_adapters, verify_change
    load_builtin_adapters()
    before, after = tmp_path / "before.py", tmp_path / "after.py"
    for path, body in ((before, old), (after, new)):
        path.write_text("import polars as pl\n" + textwrap.dedent(body), encoding="utf-8")
    return verify_change(f"{after}:f", before_path=str(before))


OLD = '''
    def f(df: pl.DataFrame):
        return df.select(pl.col("region").fill_null("x"), "price")
'''


def test_an_alias_that_repeats_the_name_is_not_a_gap(tmp_path):
    new = '''
        def f(df: pl.DataFrame):
            return df.select(pl.coalesce("region", pl.lit("x")).alias("region"), "price")
    '''
    result = check(tmp_path, OLD, new)
    assert result["verdict"] == "PASS", result.get("reason")


def test_an_alias_that_renames_is_still_seen(tmp_path):
    new = '''
        def f(df: pl.DataFrame):
            return df.select(pl.coalesce("region", pl.lit("x")).alias("area"), "price")
    '''
    assert check(tmp_path, OLD, new)["verdict"] == "FAIL"
