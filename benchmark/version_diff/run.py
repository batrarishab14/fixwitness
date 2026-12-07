"""Run the version-diff benchmark. Needs network access to a package index (builds cached virtualenvs).

    python benchmark/version_diff/run.py        # writes results.csv

Pairs are fixed in CASES below, taken from the issue reports, not searched for.
"""
import csv, sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1] / "src"))
from fixwitness.equiv.versiondiff import check_versions  # noqa: E402

P10 = "python=3.8 pandas==1.0.3 numpy<1.24"
P15 = "python=3.11 pandas==1.5.3 numpy<2"
P22 = "python=3.11 pandas==2.2.3 numpy<2"
PL20 = "python=3.11 polars==0.20.25 numpy<2"
PL19 = "python=3.11 polars==1.9.0"
# (id, file, stack, before, after, expected, kind)
CASES = [
    ("M19", "m19_quantile_nan_keys", "pandas", P10, P15, "different", "bug"),
    ("M20", "m20_min_observed_false", "pandas", P15, P22, "different", "bug"),
    ("M21", "m21_polars_sort_rolling", "polars", PL20, PL19, "different", "bug"),
    ("C01", "c01_groupby_sum", "pandas", P15, P22, "same", "control"),
    ("C02", "c02_filter_sort", "pandas", P15, P22, "same", "control"),
    ("C03", "c03_polars_filter", "polars", PL20, PL19, "same", "control"),
]

if __name__ == "__main__":
    rows = []
    for cid, name, stack, b, a, exp, kind in CASES:
        r = check_versions(str(HERE / "cases" / f"{name}.py") + ":f", None, b, a, stack=stack, packages=[stack])
        got = "different" if r["counterexample"] else "same"
        v = r["versions"]
        rows.append([cid, kind, exp, got, "ok" if got == exp else "MISS" if kind == "bug" else "FALSE ALARM",
                     v["before"].get(stack), v["after"].get(stack)])
        print(rows[-1])
    with open(HERE / "results.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["case", "kind", "expected", "got", "verdict", "before_version", "after_version"])
        w.writerows(rows)
