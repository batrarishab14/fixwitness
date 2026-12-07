"""Schema/config cases. Labels written BEFORE the first run of schemadiff.
X01-X03: dev.to dbt-in-production gotchas (WRITEUP, see documented_extra OUT_OF_SCOPE). G01: dbt_google_ads_source
v0.9.3 (connector grain change removed a column; see study/MISSED_BUGS.md). Controls expect `equivalent`.
Manifests are minimal hand-built dicts shaped like dbt manifest.json (the sources give the failure, not the manifest)."""

def M(name="m", code="select id, amt from raw", mat="table", schema="analytics", **cfg):
    c = dict(materialized=mat, **cfg)
    return {"nodes": {f"model.p.{name}": dict(resource_type="model", name=name, compiled_code=code, schema=schema,
                                               relation_name=f'"db"."{schema}"."{name}"', config=c)}}

CASES = [
    dict(id="X01", expected="different", old=M(mat="table"), new=M(mat="view"), source="dev.to dbt gotcha: table replaced by a view"),
    dict(id="X02", expected="different", old=M(name="stg", schema="staging"), new=M(name="stg", schema="public_staging"),
         source="dev.to dbt gotcha: +schema produced public_staging"),
    dict(id="X03", expected="different", old=M(mat="incremental", on_schema_change="ignore"),
         new=M(mat="incremental", on_schema_change="ignore", code="select id, amt, region from raw"),
         source="dev.to dbt gotcha: on_schema_change=ignore dropped a new column"),
    dict(id="G01", expected="different", old=M(code="select id, amt, campaign_id from raw"),
         new=M(code="select id, amt from raw"), source="dbt_google_ads_source v0.9.3 removed a column"),
    dict(id="C01", expected="equivalent", old=M(), new=M(code="select id,   amt\nfrom raw  -- note"), source="control: whitespace and comment"),
    dict(id="C02", expected="equivalent", old=M(code="select id, amt from raw where amt > 0"),
         new=M(code="select id, amt from raw where amt > 1"), source="control: query logic change only, not schema/config"),
    dict(id="C03", expected="equivalent", old=M(mat="incremental", unique_key="id", on_schema_change="append_new_columns"),
         new=M(mat="incremental", unique_key="id", on_schema_change="append_new_columns"), source="control: identical config"),
]
