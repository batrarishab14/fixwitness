"""Compare a study results.csv with benchmark/realrepo/regression.csv (the outcomes verified by hand).

    python benchmark/realrepo/check_regression.py results_00.csv [results_01.csv ...]

Exit 1 and list every candidate whose outcome differs or that did not run. A candidate that could not run
("not checked") is a failure too: the two bugs found in this project (a memory runaway and a lost catch)
both showed up first as a changed outcome on a real package.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def check(results: list[dict], expected: list[dict]) -> list[str]:
    got = {r["id"]: r for r in results}
    problems = []
    for e in expected:
        r = got.get(e["id"])
        if r is None:
            problems.append(f"{e['id']}: did not run (expected {e['expected']})")
        elif r["outcome"] != e["expected"]:
            detail = (r.get("detail") or r.get("first_finding") or "")[:140]
            problems.append(f"{e['id']}: {r['outcome']} instead of {e['expected']} ({e['why']}) {detail}".rstrip())
    return problems


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    results = [row for path in argv for row in csv.DictReader(open(path, encoding="utf-8"))]
    expected = list(csv.DictReader((HERE / "regression.csv").open(encoding="utf-8")))
    problems = check(results, expected)
    for p in problems:
        print("REGRESSION", p)
    print(f"{len(expected) - len(problems)} of {len(expected)} candidates as expected")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
