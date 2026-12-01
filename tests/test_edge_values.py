"""Cases built from what the changed SQL does: an int cast, a JSON path, a column it reads that the seed lacks."""
import json

from fixwitness import cases as cases_mod
from fixwitness.sql import INT_LIMIT, _json_objects, edge_value_cases, generate_sql_cases, make_bundle, read_bundle

THREADS = b"id,associated_contact_id,note\nt1,78971951,a\nt2,76340251,b\n"
CAMPAIGNS = b"id,start_date,end_date,name\n1,2020-04-22,2037-12-30,x\n2,2021-01-01,2022-01-01,y\n"
EVENTS = b'id,property_attribution\ne1,\ne2,"{""$attributed_event_id"":""e1""}"\n'


def _run(tables, types, removed, added):
    return edge_value_cases(tables, types, removed, added)


def test_cast_to_int_gets_a_value_over_32_bits():
    cases = _run({"t": THREADS}, {"t": {"id": "text", "associated_contact_id": "text", "note": "text"}},
                 "cast(associated_contact_id as {{ dbt.type_int() }}) as associated_contact_id",
                 "cast(associated_contact_id as {{ dbt.type_bigint() }}) as associated_contact_id")
    assert [(c[0], c[2], c[3]) for c in cases] == [("int-overflow", "associated_contact_id", str(INT_LIMIT))]
    assert cases[0][5][1][1] == "2147483648" and cases[0][5][0][1] == "78971951"  # one row changed


def test_postgres_style_cast_and_no_cast():
    types = {"t": {"id": "text", "associated_contact_id": "text", "note": "text"}}
    assert _run({"t": THREADS}, types, "", "select associated_contact_id::int as x")
    assert not _run({"t": THREADS}, types, "", "select cast(associated_contact_id as bigint)")  # already wide
    assert not _run({"t": THREADS}, types, "select 1", "select 2")


def test_json_path_becomes_a_minimal_object():
    assert _json_objects("json_parse(c, ['relationships', 'attributed-event', 'data', 'id'])", "e1") == \
        ['{"relationships":{"attributed-event":{"data":{"id":"e1"}}}}']
    assert _json_objects("json_extract_scalar(c, '$.a.b')", "v") == ['{"a":{"b":"v"}}']
    assert _json_objects("select 1", "v") == []


def test_json_case_goes_into_a_column_that_holds_json():
    types = {"ev": {"id": "text", "property_attribution": "text"}}
    cases = _run({"ev": EVENTS}, types, "property_attribution as event_attribution",
                 "{{ fivetran_utils.json_parse('c', ['relationships', 'attributed-event', 'data', 'id']) }}")
    assert len(cases) == 1 and cases[0][0] == "json-shape" and cases[0][2] == "property_attribution"
    assert json.loads(cases[0][3])["relationships"]["attributed-event"]["data"]["id"] == "e1"


def test_a_column_the_seed_lacks_is_added_and_the_sibling_emptied():
    types = {"c": {"id": "numeric", "start_date": "date", "end_date": "date", "name": "text"}}
    cases = _run({"c": CAMPAIGNS}, types, "start_date,", "coalesce(cast(start_date_time as varchar), start_date) as start_date")
    assert [(c[0], c[2]) for c in cases] == [("new-column", "start_date_time")]
    cat, t, ident, value, header, body, new_types = cases[0]
    assert header[-1] == "start_date_time" and new_types["c"]["start_date_time"] == "timestamp"
    assert body[1][-1] == "2021-01-01 00:00:00" and body[1][1] == ""  # new column filled, old one NULL
    assert body[0][1] == "2020-04-22"
    assert "start_date_time" not in types["c"]  # the caller's types are not changed


def test_a_column_that_exists_is_not_added():
    types = {"c": {"id": "numeric", "start_date": "date", "end_date": "date", "name": "text"}}
    assert not _run({"c": CAMPAIGNS}, types, "", "select start_date, name")


def test_generate_sql_cases_includes_them_from_the_last_change():
    types = {"t": {"id": "text", "associated_contact_id": "text", "note": "text"}}
    cases_mod.focus_columns("select cast(associated_contact_id as int) from t",
                            "select cast(associated_contact_id as bigint) from t", ["t.associated_contact_id"])
    got = generate_sql_cases({"t": THREADS}, types, max_cases=300)
    big = [c for c in got if c.category == "int-overflow"]
    assert len(big) == 1
    tables, _ = read_bundle(big[0].content)
    assert "2147483648" in tables["t"]
    cases_mod.focus_columns(None, None, [])  # no change: nothing extra
    assert not [c for c in generate_sql_cases({"t": THREADS}, types) if c.category == "int-overflow"]


def test_link_prefers_the_whole_name_table_for_a_column_the_change_names():
    from fixwitness.sql import link_tables
    lead = b"lead_id,name\n10,a\n11,b\n12,c\n"
    merge = b"id,lead_id\nm1,500\nm2,501\n"          # `lead_id` also ends the table name marketo_activity_merge_leads
    delete = b"id,lead_id\nd1,900\nd2,901\nd3,902\n"
    tables = {"marketo_lead_data": lead, "marketo_activity_merge_leads_data": merge, "marketo_activity_delete_lead_data": delete}
    types = {t: {c: "numeric" if c.endswith("id") and c != "id" else "text" for c in ("id", "lead_id", "name")
                 if c in (b.split(b"\n")[0].decode().split(","))} for t, b in tables.items()}
    cases_mod.focus_columns("select *", "select distinct lead_id", [])  # the change names lead_id
    linked, links = link_tables(tables, types)
    assert "marketo_activity_delete_lead_data.lead_id -> marketo_lead_data.lead_id" in links
    cases_mod.focus_columns(None, None, [])  # a change that does not name it: ambiguous, as before
    assert not link_tables(tables, types)[1]
