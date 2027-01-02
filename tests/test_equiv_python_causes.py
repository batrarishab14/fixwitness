"""Python checks: names both versions put on a library's classes, steps that only restate the data, arguments that are
objects of the code's own classes, and files that do not load as a whole."""
import subprocess
import textwrap

import pytest

pytest.importorskip("pandas")

from fixwitness.equiv.engine import load_builtin_adapters, verify_change

PD = "import pandas as pd\n\n\n"


def check(tmp_path, old: str, new: str, func: str = "f", schema: str | None = None, head: str = PD):
    load_builtin_adapters()
    before, after = tmp_path / "before.py", tmp_path / "after.py"
    before.write_text(head + textwrap.dedent(old), encoding="utf-8")
    after.write_text(head + textwrap.dedent(new), encoding="utf-8")
    return verify_change(f"{after}:{func}", before_path=str(before), schema=schema)


# ---- names on a library's classes ------------------------------------------------------------------------------------

ACCESSOR = '''
    @pd.api.extensions.register_dataframe_accessor("qa")
    class QA:
        def __init__(self, df):
            self.df = df

        def total(self):
            return self.df["amount"].{}()


    def f(df):
        return df.qa.total()
'''


def test_each_version_runs_its_own_accessor(tmp_path):
    result = check(tmp_path, ACCESSOR.format("sum"), ACCESSOR.format("max"), schema="amount=int")
    assert result["verdict"] == "FAIL"


def test_the_same_accessor_in_both_versions_is_same(tmp_path):
    result = check(tmp_path, ACCESSOR.format("sum"), ACCESSOR.format("sum"), schema="amount=int")
    assert result["verdict"] == "PASS"


def test_an_accessor_in_a_helper_module_of_the_repository(tmp_path):
    load_builtin_adapters()
    package = tmp_path / "fwpkg_names"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    helper = package / "accessor.py"
    helper.write_text(PD + textwrap.dedent(ACCESSOR.format("sum")), encoding="utf-8")
    (package / "use.py").write_text(PD + "from fwpkg_names import accessor  # noqa\n\n\ndef total(df):\n"
                                    "    return df.qa.total()\n", encoding="utf-8")

    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.email=t@example.com", "-c", "user.name=t", *args],
                       check=True, capture_output=True)

    git("init", "-q")
    git("add", "-A")
    git("commit", "-qm", "one")
    helper.write_text(PD + textwrap.dedent(ACCESSOR.format("max")), encoding="utf-8")
    result = verify_change(f"{package / 'use.py'}:total", base="HEAD", schema="amount=int")
    assert result["verdict"] == "FAIL"


def test_a_polars_namespace_replaced_by_a_property_loads_for_both_versions(tmp_path):
    pytest.importorskip("polars")
    # Polars refuses to register over a property, so the second version used not to load at all
    code = '''
        class Totals:
            def __init__(self, df):
                self.df = df

            def total(self):
                return self.df["amount"].{}()


        pl.api.register_dataframe_namespace("fwtk")(Totals)
        setattr(pl.DataFrame, "fwtk", property(lambda self: Totals(self)))


        def f(df):
            return df.fwtk.total()
    '''
    result = check(tmp_path, code.format("sum"), code.format("max"), schema="amount=int", head="import polars as pl\n\n\n")
    assert result["verdict"] == "FAIL", result.get("reason")


# ---- steps that only restate the data --------------------------------------------------------------------------------

RIDES = "ride_id=int,driver=str,zone=str,fare=float,tip=float"


@pytest.mark.parametrize("old, new", [
    ('''
        def f(rides):
            totals = []
            for _, row in rides.iterrows():
                totals.append(row["fare"] + row["tip"])
            out = rides[["ride_id"]].copy()
            out["total"] = pd.Series(totals, index=rides.index, dtype="float64")
            return out
     ''', '''
        def f(rides):
            out = rides[["ride_id"]].copy()
            out["total"] = (rides["fare"] + rides["tip"]).astype("float64")
            return out
     '''),
    ('''
        def f(rides):
            return rides.groupby("zone", as_index=False).agg(rides=("ride_id", "size"))
     ''', '''
        def f(rides):
            return rides.groupby("zone").size().reset_index(name="rides")
     '''),
    ('''
        def f(rides):
            grouped = rides.groupby("driver", as_index=False)["fare"].sum()
            return grouped.sort_values("driver").reset_index(drop=True)
     ''', '''
        def f(rides):
            return rides[["driver", "fare"]].groupby("driver", sort=True).sum().reset_index()
     '''),
], ids=["dtype-already-held", "as_index-of-returned-totals", "sort-of-sorted-totals"])
def test_a_rewrite_that_drops_a_restating_step_is_same(tmp_path, monkeypatch, old, new):
    # the broken-line check has a time limit; a slow test runner must not change the verdict this test reads
    monkeypatch.setattr("fixwitness.equiv.hardsame.BUDGET", 600.0)
    result = check(tmp_path, old, new, schema=RIDES)
    assert result["verdict"] == "PASS", result.get("reason")


def test_dropping_a_sort_that_does_something_is_different(tmp_path):
    old = '''
        def f(df):
            return df.sort_values("amount").head(2)
    '''
    new = '''
        def f(df):
            return df.head(2)
    '''
    assert check(tmp_path, old, new, schema="amount=int")["verdict"] == "FAIL"


def test_a_step_that_never_ran_on_rows_is_not_excused(tmp_path):
    code = '''
        def f(df):
            none = df[df["amount"].isin([])]
            return none.{}
    '''
    result = check(tmp_path, code.format('sort_values("amount")'), code.format("copy()"), schema="amount=int")
    assert result["verdict"] == "INCONCLUSIVE", result


def test_a_conversion_on_guessed_column_types_is_not_excused(tmp_path):
    old = '''
        def f(df):
            return df["label"].astype("str") + "-x"
    '''
    new = '''
        def f(df):
            return df["label"] + "-x"
    '''
    assert check(tmp_path, old, new)["verdict"] != "PASS"


# ---- objects of the code's own classes -------------------------------------------------------------------------------

CONFIG = '''
    from dataclasses import dataclass


    @dataclass
    class Config:
        limit: int
        strict: bool = False


    def f(df: pd.DataFrame, config: Config):
        return df[df["amount"] {} config.limit]


    class Scaler:
        def __init__(self, factor: float):
            self.factor = factor

        def transform(self, df):
            return df["amount"] * self.factor{}
'''


def test_an_object_argument_is_built_and_shows_a_difference(tmp_path):
    result = check(tmp_path, CONFIG.format(">=", ""), CONFIG.format(">", ""), schema="amount=int")
    assert result["verdict"] == "FAIL", result.get("reason")


def test_a_built_object_cannot_show_that_two_versions_are_the_same(tmp_path):
    changed = CONFIG.format(">=", "").replace('df["amount"] >= config.limit', 'config.limit <= df["amount"]')
    result = check(tmp_path, CONFIG.format(">=", ""), changed, schema="amount=int")
    assert result["verdict"] == "INCONCLUSIVE"
    assert "built by fixwitness" in result["reason"]


def test_a_method_of_a_class_that_needs_an_argument(tmp_path):
    result = check(tmp_path, CONFIG.format(">=", ""), CONFIG.format(">=", " + 1"), func="Scaler.transform",
                   schema="amount=int")
    assert result["verdict"] == "FAIL", result.get("reason")


# ---- a file that does not load as a whole ----------------------------------------------------------------------------

PARTIAL = '''
    import a_package_that_is_not_installed as extra

    SETTINGS = open("/no/such/file").read()
    TABLE = {{}}


    def fill():
        TABLE["amount"] = 1


    fill()


    def f(df):
        return {}


    def export(df):
        return extra.save(df, SETTINGS)
'''


def test_only_the_function_and_what_it_uses_are_loaded(tmp_path):
    old = PARTIAL.format('df["amount"] + TABLE.get("amount", 0)')
    changed = check(tmp_path, old, PARTIAL.format('df["amount"] - TABLE.get("amount", 0)'), schema="amount=int")
    assert changed["verdict"] == "FAIL", changed.get("reason")
    assert any("only the function" in limit for limit in changed["limits"])
    same = check(tmp_path, old, PARTIAL.format('TABLE.get("amount", 0) + df["amount"]'), schema="amount=int")
    assert same["verdict"] == "PASS", same.get("reason")


def test_a_function_that_needs_what_failed_is_not_run(tmp_path):
    old = PARTIAL.format('df["amount"] + 1')
    result = check(tmp_path, old, PARTIAL.format("extra.add(df)"), schema="amount=int")
    assert result["verdict"] == "INCONCLUSIVE"
    assert "a_package_that_is_not_installed" in result["reason"]


def test_both_versions_get_the_same_member_when_one_adds_a_choice(tmp_path):
    code = '''
        import enum


        class Mode(enum.Enum):
            {}


        def f(df, mode: Mode):
            return df["amount"] * len(mode.value)
    '''
    old = code.format('UP = "a"\n            DOWN = "bb"')
    new = code.format('FLAT = "ccc"\n            UP = "a"\n            DOWN = "bb"')
    assert check(tmp_path, old, new, schema="amount=int")["verdict"] != "FAIL"


def test_a_skipped_line_that_differs_between_versions_is_not_same(tmp_path):
    code = '''
        SETTINGS = open("/no/such/file").read()
        print("{}", SETTINGS)


        def f(df):
            return df["amount"] + 1
    '''
    result = check(tmp_path, code.format("one"), code.format("two"), schema="amount=int")
    assert result["verdict"] != "PASS", result
