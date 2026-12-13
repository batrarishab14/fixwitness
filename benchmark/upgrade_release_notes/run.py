"""Release-note upgrade benchmark: runs `fixwitness upgrade` on each case and records the verdict next to the
expectation that was written BEFORE the run. Cases: written by the fixwitness author (Claude, for the owner),
each from a change documented in the upstream release notes named in the case; controls change nothing.
Needs network (builds virtualenvs). Output: results.csv. Usage: python benchmark/upgrade_release_notes/run.py"""
import csv, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from fixwitness.upgradecheck import run_upgrade

HERE = Path(__file__).resolve().parent
PD = dict(before="1.5.3", after="2.2.3", python="3.11", extra_before="numpy<2", extra_after="numpy<2")
PL = dict(before="0.20.25", after="1.9.0", python="3.11")
PL0 = dict(before="0.19.19", after="0.20.25", python="3.11")   # run 2: the value_counts rename happened in 0.20.0, not 1.0 (label error in run 1)
DK = dict(before="0.7.1", after="1.1.3", python="3.11", schema=str(HERE / "schema_sql.sql"))
CASES = [  # (file, stack, kwargs, expect_change, release note)
    ("p01_groupby_sum_text_col.py:f", "pandas", PD, True, "pandas 2.0.0 whatsnew"),
    ("p02_value_counts_names.py:f", "pandas", PD, True, "pandas 2.0.0 whatsnew"),
    ("p03_frame_append.py:f", "pandas", PD, True, "pandas 2.0.0 whatsnew (append removed)"),
    ("p04_control_filter_sort.py:f", "pandas", PD, False, "control"),
    ("p05_control_merge_count.py:f", "pandas", PD, False, "control"),
    ("l01_value_counts_name.py:f", "polars", PL0, True, "Polars 0.20.0 release notes (value_counts column renamed)"),
    ("l02_cumsum_removed.py:f", "polars", PL, True, "Polars 1.0 upgrade guide"),
    ("l03_control_filter.py:f", "polars", PL, False, "control"),
    ("l04_control_group_sum.py:f", "polars", PL, False, "control"),
    ("d01_int_division.sql", "duckdb", DK, True, "DuckDB 0.8.0 release notes"),
    ("d02_null_order.sql", "duckdb", DK, True, "DuckDB 0.8.0 release notes (default NULL order)"),
    ("d03_implicit_varchar_cast.sql", "duckdb", DK, True, "DuckDB 0.10.0 release notes (implicit VARCHAR casts)"),
    ("d04_control_sum.sql", "duckdb", DK, False, "control"),
    ("d05_control_filter.sql", "duckdb", DK, False, "control"),
]

def main():
    rows = []
    for f, stack, kw, expect, note in CASES:
        path = str(HERE / "cases" / f) if not f.startswith("d0") else str(HERE / f)
        res = run_upgrade(stack, path, **kw)
        rows.append({"case": f.split(":")[0], "stack": stack, "pair": f'{kw["before"]}->{kw["after"]}', "source": note,
                     "expect_change": expect, "verdict": res["verdict"], "detail": (res.get("detail") or "")[:120].replace("\n", " ")})
        print(rows[-1]["case"], rows[-1]["verdict"], flush=True)
    with open(HERE / "results.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    bugs = [r for r in rows if r["expect_change"]]; ctl = [r for r in rows if not r["expect_change"]]
    print(f"caught {sum(r['verdict']=='fail' for r in bugs)}/{len(bugs)}; false alarms {sum(r['verdict']=='fail' for r in ctl)}/{len(ctl)}; "
          f"errors {sum(r['verdict']=='error' for r in rows)}")
main()
