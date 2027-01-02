"""Running inputs ahead on other threads changes how long a check takes and nothing else."""
import json
import threading

import pytest

pytest.importorskip("duckdb")
pytest.importorskip("sqlglot")

from fixwitness import ahead, sqlequiv  # noqa: E402

SCHEMA = {"t": {"id": "integer", "kind": "text", "amount": "number"}, "u": {"id": "integer", "name": "text"}}
BASE = "select u.name, sum(t.amount) as total from t join u on t.id = u.id where t.amount > 10 group by u.name"
PAIRS = {
    "same": BASE.replace("t.amount > 10", "10 < t.amount"),
    "different at once": BASE.replace("sum", "max"),
    "different late": BASE.replace("> 10", ">= 10"),
    "error in new": BASE.replace("t.amount > 10", "cast(t.kind as integer) > 10"),
}
CONSTRAINTS = None


def _record(new, threads, monkeypatch, constraints=None):
    monkeypatch.setenv(ahead.THREADS_ENV, str(threads))
    record = sqlequiv.check_equivalence(BASE, new, SCHEMA, "duckdb", "duckdb", 200, 1337, False, None, True,
                                        constraints)
    return json.dumps(record, sort_keys=True, default=str)


@pytest.mark.parametrize("name", sorted(PAIRS))
def test_the_proof_record_does_not_depend_on_the_threads(name, monkeypatch):
    assert _record(PAIRS[name], 1, monkeypatch) == _record(PAIRS[name], 4, monkeypatch)


def test_and_not_when_some_inputs_break_a_declared_key(monkeypatch):
    from fixwitness.constraints import parse_constraints
    keys = parse_constraints("create table u (id integer primary key, name text);")
    new = BASE.replace("join u on t.id = u.id", "join (select distinct id, name from u) u on t.id = u.id")
    assert _record(new, 1, monkeypatch, keys) == _record(new, 4, monkeypatch, keys)


def test_items_come_in_order_and_a_stopped_loop_leaves_nothing_behind():
    items = [{"t": [i]} for i in range(100)]
    ran = []

    def run(sql, dialect, tables, notes):
        ran.append(tables["t"][0])
        return (sql, tables["t"][0])

    got = []
    for item in ahead.over(items, lambda x: x, [("q", None)], run, threads=3):
        taken = ahead.take("q", None, item, None)
        got.append(taken[0][1] if taken else run("q", None, item, None)[1])
        if len(got) == 40:
            break
    assert got == list(range(40)) and max(ran) < 40 + 2 * 3
    assert ahead.take("q", None, items[41], None) is None
    for t in threading.enumerate():
        if t.name == "fixwitness-ahead":
            t.join(5)
    assert not [t for t in threading.enumerate() if t.name == "fixwitness-ahead"]


def test_an_error_comes_out_where_the_loop_reaches_that_input():
    items = [{"t": [i]} for i in range(30)]

    def run(sql, dialect, tables, notes):
        if tables["t"][0] == 7:
            raise KeyboardInterrupt
        return "ok"

    seen = 0
    with pytest.raises(KeyboardInterrupt):
        for item in ahead.over(items, lambda x: x, [("q", None)], run, threads=2):
            if ahead.take("q", None, item, None) is None:
                run("q", None, item, None)
            seen += 1
    assert seen == 7
