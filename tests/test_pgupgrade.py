"""`upgrade postgres` by image: statement splitting, ordering, number spelling and the values it generates."""

import random

import pytest

pytest.importorskip("sqlglot")

from fixwitness import pgupgrade as p  # noqa: E402


def test_semicolons_inside_text_do_not_end_a_statement():
    script = "select ';' as a; -- ;\ncreate view v as select $$;$$ as b;"
    assert len(p.split_statements(script)) == 2


def test_order_by_position_and_expression():
    flavor = p.Flavor()
    assert flavor.order_shape("select a, b from t order by 2") == (["b"], False)
    assert flavor.order_shape("select lower(a) as k from t order by lower(a)") == (["k"], False)
    assert flavor.order_shape("select a from t") == (None, False)


def test_numbers_keep_every_printed_digit():
    assert p.ev.printed(0.1 + 0.2) != p.ev.printed(0.3)
    assert p.ev.printed(2.0) == p.ev.printed(2) == "2"
    assert p.ev.printed(__import__("decimal").Decimal("2.00")) == "2.00"


def test_text_follows_templates_and_patterns():
    rnd = random.Random(1)
    shapes = p.text_shapes("select to_timestamp(raw, 'YYYY-MM-DD HH24:MI') from t where code ~ '^([0-9]+)-\\1$'", rnd)
    assert all(v[:2] == "20" for v in shapes["raw"]) and any("T" in v for v in shapes["raw"])
    assert any(p.re.fullmatch(r"(\d+)-\1", v) for v in shapes["code"])


def test_xml_holds_the_paths_read():
    doc = p.xml_document(random.Random(3), p.xml_paths(
        "select * from xmltable('/a/item' passing x columns s text path '@sku', d text path 'note')"))
    assert doc.startswith("<a>") and doc.endswith("</a>")


def test_a_clock_call_is_not_run():
    res = p.check("select now()", "create table t (a int)", "15", "17")
    assert res["status"] == "UNSURE" and "nothing was run" in res["detail"]
