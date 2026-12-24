import textwrap

from fixwitness.equiv.pyconstraints import from_pandera

SRC = textwrap.dedent('''
    import pandera.pandas as pa
    SALES_SCHEMA = pa.DataFrameSchema(
        {
            "order_id": pa.Column("int64", pa.Check.gt(0), unique=True),
            "customer_id": pa.Column(str, pa.Check.str_matches(r"^C\\d{5}$")),
            "quantity": pa.Column("int64", pa.Check.in_range(1, 100)),
            "unit_price": pa.Column(float, pa.Check.gt(0)),
            "discount": pa.Column(float, pa.Check.in_range(0, 0.5), nullable=True),
            "returned": pa.Column(bool),
            "order_date": pa.Column("datetime64[ns]"),
        },
        coerce=True,
    )
''')


def test_reads_dtype_nullable_unique_and_lower_bounds(tmp_path):
    f = tmp_path / "quality.py"
    f.write_text(SRC)
    spec = from_pandera(f"pandera:{f}:SALES_SCHEMA")
    assert spec["order_id"] == {"kind": "int", "not_null": True, "unique": True, "min": 1}
    assert spec["quantity"] == {"kind": "int", "not_null": True, "min": 1, "max": 100}
    assert spec["unit_price"]["min"] > 0 and spec["unit_price"]["kind"] == "float"
    assert spec["discount"] == {"kind": "float", "min": 0, "max": 0.5}   # nullable=True: no not_null
    assert spec["returned"] == {"kind": "bool", "not_null": True}
    assert spec["order_date"]["kind"] == "timestamp"
    assert spec["customer_id"] == {"kind": "str", "not_null": True}


def test_split_spec_accepts_it(tmp_path):
    from fixwitness.equiv.pyconstraints import split_spec
    f = tmp_path / "quality.py"
    f.write_text(SRC)
    kinds, cons = split_spec(from_pandera(f"pandera:{f}"))
    assert kinds["order_id"] == "int" and cons["*"]["order_id"]["unique"] is True


def test_upper_bounds_and_isin(tmp_path):
    f = tmp_path / "q.py"
    f.write_text(textwrap.dedent('''
        import pandera.pandas as pa
        REGIONS = ["EU", "US"]
        S = pa.DataFrameSchema({
            "quantity": pa.Column("int64", pa.Check.in_range(1, 100)),
            "discount": pa.Column(float, pa.Check.le(0.5)),
            "region": pa.Column(str, pa.Check.isin(REGIONS)),
            "tier": pa.Column(str, pa.Check.isin(["a", "b"])),
            "other": pa.Column(str, pa.Check.isin(IMPORTED)),
        })
    '''))
    spec = from_pandera(f"pandera:{f}")
    assert spec["quantity"]["max"] == 100 and spec["quantity"]["min"] == 1
    assert spec["discount"]["max"] == 0.5
    assert spec["region"]["isin"] == ["EU", "US"] and spec["tier"]["isin"] == ["a", "b"]
    assert "isin" not in spec["other"]


def test_generated_frames_respect_max_and_isin():
    from fixwitness.equiv.adapter import Table
    from fixwitness.equiv.pyconstraints import repair_table, table_breaks
    cons = {"q": {"max": 10, "min": 1}, "r": {"isin": ["EU", "US"]}}
    t = Table(["q", "r"], [(50, "zz"), (3, "EU"), (-4, "a")])
    out = repair_table(t, cons, {"q": "int", "r": "str"})
    assert out is not None and not table_breaks(list(out.columns), list(out.rows), cons)
    assert [r[0] for r in out.rows] == [10, 3, 1]
