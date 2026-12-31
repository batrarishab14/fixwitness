"""`upgrade mysql`: the rules that decide what counts as a difference, and which rows are loaded."""

import hashlib

import pytest

pytest.importorskip("sqlglot")

from fixwitness import mysqlupgrade as m  # noqa: E402
from fixwitness import upgradehints  # noqa: E402


def test_order_shape():
    assert m.order_shape("select a, count(*) from t group by a") == (None, True)
    assert m.order_shape("select a from t order by a") == (["a"], False)


def test_keys_are_respected():
    tables = {"t": [("id", "int", False, None), ("code", "varchar(5)", False, 5)]}
    data = {"t": [(1, "a"), (1, "A"), (2, "b")]}
    assert m.respect_keys(data, {"t": [[0]]}, tables)["t"] == [(1, "a"), (2, "A"), (3, "b")]
    assert m.respect_keys(data, {"t": [[1]]}, tables)["t"] == [(1, "a"), (2, "b")]


def test_values_stay_inside_the_column_type():
    values = m.Values("select 500 from t", "select 500 from t", "mysql", 1)
    for _ in range(200):
        assert -127 <= (values.make("n", "tinyint", False, None)) <= 127
        assert values.make("n", "int unsigned", False, None) >= 0
        assert values.make("s", "enum('new','paid')", False, 4) in ("new", "paid")


def test_ties_in_order_by_are_not_a_difference():
    a = ("ok", [("result 1", [("k", "3"), ("v", "3")], [("1", "x"), ("1", "y")])])
    b = ("ok", [("result 1", [("k", "3"), ("v", "3")], [("1", "y"), ("1", "x")])])
    assert m._unordered(a) == m._unordered(b)
    assert m._order_keys(a, ["k"]) == m._order_keys(b, ["k"])


def test_a_refused_script_is_not_run():
    res = m.check("select load_file('/etc/passwd')", "create table t (a int)")
    assert res["status"] == "UNSURE" and "nothing was run" in res["detail"]


def test_the_throwaway_database_name_is_not_a_difference():
    a = ("ok", [("result 1", [("d", "253")], [("'fw_1a'",)])])
    b = ("ok", [("result 1", [("d", "253")], [("'fw_2b'",)])])
    assert m._same_database(a, "fw_1a") == m._same_database(b, "fw_2b")


class _SameServer:
    """A server that answers both versions alike: one row per input row."""
    failed: list = []

    def __init__(self):
        self.tables = {"t": [("a", "int", False, None)]}

    def create(self, definitions, created):
        pass

    def read_tables(self, script):
        pass

    def run(self, pieces, data):
        return ("ok", [("result 1", [("a", "3")], [(str(r[0]),) for r in data["t"]])])


def test_no_difference_is_not_a_success(monkeypatch):
    monkeypatch.setattr(m, "unique_keys", lambda runner: {})   # reads the keys over a real connection
    monkeypatch.setattr(m.Flavor, "version", lambda self, runner: (5, 7))   # asks the server
    res = m.compare(_SameServer(), _SameServer(), "select a from t", "create table t (a int)", "5.7", "8.4")
    assert res["verdict"] == "unverified" and res["status"] == "UNSURE", res
    assert m.EXIT[res["verdict"]] == 2 and "could not confirm" in res["detail"]


def test_order_probe_adds_only_what_the_answer_does_not_show():
    assert m.order_probe("select a from t order by a", "mysql") is None
    for script in ("select a from t order by b", "select a from t order by upper(a)"):
        probe, added = m.order_probe(script, "mysql")
        assert added == 1 and "fixwitness_key_0" in probe


def test_listed_values_stay_in_integer_keys_without_renumbering():
    tables = {"t": [("id", "int", False, None)]}
    data = {"t": [(7,), (7,), (9,)]}
    assert m.respect_keys(data, {"t": [[0]]}, tables, renumber=False)["t"] == [(7,), (9,)]


def test_rows_for_hashes_and_summed_fractions():
    tables = {"t": [("id", "int", False, None), ("h", "char(64)", True, 64), ("k", "varchar(9)", True, 9),
                    ("x", "double", False, None)]}
    base = {"t": [(1, "a", "key", 2.0), (2, "b", "other", 3.0)]}
    _, data = next(upgradehints.hashes("select id from t where h = SHA2(k, 256)", tables, [base]))
    assert data["t"][0][1] == hashlib.sha256(b"key").hexdigest()
    _, data = next(upgradehints.fractions("select sum(x) from t", tables, {"t": [[0]]}, [base]))
    assert [r[3] for r in data["t"]] == [0.1, 0.1, 0.1] and [r[0] for r in data["t"]] == [1, 2, 3]


def test_patterns_get_rows_that_can_differ():
    assert "12\n" not in upgradehints.line_breaks("select 1 from t where a regexp '^[0-9]+x'")
    assert any(v.endswith("\n") for v in upgradehints.line_breaks("select 1 from t where a regexp '^[0-9]+$'"))
    from fixwitness import pgupgrade
    assert any(v.split()[0] == v.split()[-1] for v in pgupgrade._matches(r"(^[0-9]+) .*\1"))


def _values(engine, script, tables, before, after):
    found = upgradehints.touched(upgradehints.load(engine), script, tables, {}, before, after)
    return {change.id: change.values for change, columns, _ in found if columns}


def test_geojson_values_only_across_the_version_that_changed_axis_order():
    tables = {"t": [("doc", "json", True, 0)]}
    script = "select ST_AsText(ST_GeomFromGeoJSON(doc)) from t"
    assert "my800-geojson-points-json" in _values("mysql", script, tables, (5, 7), (8, 4))
    assert "my800-geojson-points-json" not in _values("mysql", script, tables, (8, 0, 30), (8, 4, 0))


def test_xml_documents_follow_the_script_paths():
    tables = {"t": [("body", "xml", True, 0)]}
    values = _values("postgres", "select xpath('/a/b/@c', body) from t", tables, (11,), (17,))["xml-text"]
    assert any("<![CDATA[" in v and v.startswith("<a><b c=") for v in values)
    assert "xml-text" not in _values("postgres", "select xpath('/a/b', body) from t", tables, (12,), (17,))


def test_normalize_and_unaccent_values_follow_the_versions():
    tables = {"t": [("name", "text", True, 0)]}
    normalized = "select normalize(name, NFKC) from t"
    assert "pg15-nfkc" in _values("postgres", normalized, tables, (14,), (17,))
    assert "pg15-nfkc" not in _values("postgres", normalized, tables, (15,), (17,))
    assert "pg17-unaccent" in _values("postgres", "select unaccent(name) from t", tables, (16,), (17,))
