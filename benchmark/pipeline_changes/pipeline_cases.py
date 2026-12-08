"""Pipeline-change cases. Written by Claude (Sonnet 5.5) from public sources BEFORE the first run of pipeline.analyze.
Each pattern comes from dbt's own docs/changelogs or a documented project change (named in `source`); manifests are
hand-built minimal dicts shaped like manifest.json, so this measures the rules, not real dbt output. Same-author caveat.
`expect`: "different" or "equivalent" verdict. `kinds`: finding kinds that must appear. `absent`: kinds that must not.
`not_checked`: text that must appear in the not-checked list."""


def P(*models, seeds=()):
    nodes = {}
    for m in models:
        name = m["name"]
        deps = [f"model.p.{d}" if d not in {s["name"] for s in seeds} else f"seed.p.{d}" for d in m.get("deps", [])]
        sch = m.get("schema", "analytics")
        nodes[f"model.p.{name}"] = dict(
            resource_type="model", name=name, language=m.get("language", "sql"), schema=sch,
            compiled_code=m.get("code", "select id, amt from raw"), relation_name=f'"db"."{sch}"."{name}"',
            config=dict(materialized=m.get("mat", "table"), **m.get("cfg", {})), columns=m.get("columns", {}),
            depends_on={"nodes": deps})
    for s in seeds:
        nodes[f"seed.p.{s['name']}"] = dict(resource_type="seed", name=s["name"], checksum={"checksum": s["sum"]},
                                             config={}, depends_on={"nodes": []})
    return {"nodes": nodes}


def m(name, code="select id, amt from raw", deps=(), **kw):
    return dict(name=name, code=code, deps=list(deps), **kw)


STG = "select order_id, customer_id, amount from raw_orders"
MART = "select o.customer_id, sum(o.amount) as total from stg_orders o group by 1"

CASES = [
    dict(id="P01", expect="different", kinds={"column_renamed", "reads_removed_column"},
         old=P(m("stg_orders", STG), m("fct_customers", MART, ["stg_orders"])),
         new=P(m("stg_orders", "select order_id, customer_id, amount_usd from raw_orders"), m("fct_customers", MART, ["stg_orders"])),
         source="pattern: upstream column rename not followed by the mart (dbt docs, 'refactoring' guide)"),
    dict(id="P02", expect="different", kinds={"column_removed"}, absent={"reads_removed_column"},
         old=P(m("stg_orders", STG), m("fct_customers", MART, ["stg_orders"])),
         new=P(m("stg_orders", "select order_id, customer_id from raw_orders"), m("fct_customers", MART.replace("sum(o.amount)", "count(*)"), ["stg_orders"])),
         source="dbt_google_ads_source v0.9.3 style: connector column dropped; mart already adjusted"),
    dict(id="P03", expect="different", kinds={"column_type_changed"},
         old=P(m("dim", columns={"id": {"data_type": "int"}})), new=P(m("dim", columns={"id": {"data_type": "varchar"}})),
         source="dbt docs: model contracts, data_type of a declared column"),
    dict(id="P04", expect="different", kinds={"materialization_changed"},
         old=P(m("stg_orders", STG, mat="view"), m("fct", MART, ["stg_orders"])), new=P(m("stg_orders", STG, mat="table"), m("fct", MART, ["stg_orders"])),
         source="pattern: view -> table on a staging model (dbt best-practices, materializations)"),
    dict(id="P05", expect="different", kinds={"unique_key_changed"},
         old=P(m("events", mat="incremental", cfg=dict(unique_key="id"))), new=P(m("events", mat="incremental", cfg=dict(unique_key="id,amt"))),
         source="dbt docs: incremental models, unique_key change leaves old rows duplicated"),
    dict(id="P06", expect="different", kinds={"incremental_ignores_schema_change"},
         old=P(m("events", mat="incremental")), new=P(m("events", "select id, amt, region from raw", mat="incremental")),
         source="dev.to dbt gotchas / dbt docs: on_schema_change defaults to ignore"),
    dict(id="P07", expect="different", kinds={"model_removed", "removed_model_has_readers"},
         old=P(m("stg_a"), m("stg_b"), m("fct", "select * from stg_a", ["stg_a", "stg_b"])), new=P(m("stg_b"), m("fct", "select * from stg_a", ["stg_b"])),
         source="pattern: staging model deleted while a mart still selects from it"),
    dict(id="P08", expect="different", kinds={"schema_changed"},
         old=P(m("a", schema="analytics"), m("b", schema="analytics"), m("c", schema="analytics")),
         new=P(m("a", schema="public_analytics"), m("b", schema="public_analytics"), m("c", schema="public_analytics")),
         source="dbt v1.0 migration guide: generate_schema_name / custom schema naming changed relation names project-wide"),
    dict(id="P09", expect="different", kinds={"seed_changed"},
         old=P(m("fct", "select * from countries", ["countries"]), seeds=[dict(name="countries", sum="a1")]),
         new=P(m("fct", "select * from countries", ["countries"]), seeds=[dict(name="countries", sum="b2")]),
         source="pattern: seed CSV edited; downstream models read different data"),
    dict(id="P10", expect="different", kinds={"contract_changed"},
         old=P(m("dim")), new=P(m("dim", cfg=dict(contract={"enforced": True}))),
         source="dbt docs: model contracts (v1.5+), enforced: true makes builds fail on mismatch"),
    dict(id="P11", expect="equivalent", absent={"column_renamed"},
         old=P(m("stg_orders", STG), m("fct_customers", MART, ["stg_orders"])),
         new=P(m("stg_orders", STG + "  -- tidy"), m("fct_customers", MART.replace("select", "select\n   "), ["stg_orders"])),
         source="control: whitespace and comment edits in two models"),
    dict(id="P12", expect="equivalent",
         old=P(m("a", cfg=dict(tags=["x"]))), new=P(m("a", cfg=dict(tags=["x", "nightly"], meta={"owner": "data"}))),
         source="control: tags and meta only"),
    dict(id="P13", expect="equivalent", kinds={"model_added"},
         old=P(m("a")), new=P(m("a"), m("b", deps=["a"])), source="control: a new model nobody reads"),
    dict(id="P14", expect="equivalent", absent={"column_renamed", "column_removed"},
         old=P(m("a", "select id, amt from raw")), new=P(m("a", "select amt, id from raw")),
         source="control: same columns, different order"),
    dict(id="P15", expect="equivalent", not_checked="columns not known",
         old=P(m("stg", "select * from raw"), m("fct", "select * from stg", ["stg"])),
         new=P(m("stg", "select * from raw where amt > 0"), m("fct", "select * from stg", ["stg"])),
         source="control: select * everywhere; must say columns are unknown, not guess"),
    dict(id="P16", expect="equivalent", not_checked="Python models",
         old=P(m("py_model", language="python", code="def model(dbt, s): return dbt.ref('a')"), m("a")),
         new=P(m("py_model", language="python", code="def model(dbt, s): return dbt.ref('a').limit(5)"), m("a")),
         source="control: Python model edited; schema/config diff cannot read it and must say so"),
]
