import struct

from fixwitness import upgradevalues as uv


def test_geometry_is_not_read_as_an_integer():
    assert uv.family("point") == "geometry"
    value = uv.geometry("point", "select ST_GeomFromText('POINT(48.85 2.35)', 4326)", "mysql", 0)
    assert struct.unpack("<IBI", value[:9]) == (4326, 1, 1)
    assert struct.unpack("<dd", value[9:]) == (48.85, 2.35)


def test_text_values_follow_the_literals():
    values = uv.pool("text", "select * from t where a = 'err=' or b = 'елка'", "postgres")
    assert "x err= y err= z" in values and "ёлка" in values


def test_joined_columns_get_the_same_values():
    tables = {"a": [("code", "varchar", False, 20)], "b": [("code", "varchar", False, 20)]}
    base = {"a": [("x",)], "b": [("x",)]}
    _, data = next(uv.derived("select 1 from a join b on a.code = b.code", tables, {}, [base], "mysql"))
    assert data["a"] == data["b"] and len(data["a"]) == uv.GROUP


def test_ties_fold_together():
    assert uv.folded([("Été ",)]) == uv.folded([("ete",)])
    assert uv.folded([(1,)]) != uv.folded([(2,)])


def test_interval_columns_get_half_minutes():
    assert "00:02:30" in uv.pool("interval", "select extract(epoch from t) from c", "postgres")


def test_parsed_columns_long_documents_and_written_times():
    assert "POINT(1.0 2.0)" in uv.pool("varchar", "select ST_GeomFromText(wkt) from t", "mysql", "wkt")
    assert any(len(v.split()) > 60 for v in uv.pool("text", "select ts_headline(body, to_tsquery('quick & cat')) "
                                                            "from t", "postgres", "body"))
    times = uv.pool("datetime", "select * from t where at >= '2024-06-01 09:00:00+05:00'", "mysql")
    assert any(v.hour == 4 for v in times)
