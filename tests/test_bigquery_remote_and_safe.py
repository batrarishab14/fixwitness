from fixwitness import standalone

OLD = 'select SAFE.TIMESTAMP_MILLIS(authAt) as authAt from EXTERNAL_QUERY("p.us.c", """select authAt from t""")'
NEW = 'select SAFE.TIMESTAMP_SECONDS(authAt) as authAt from EXTERNAL_QUERY("p.us.c", """select authAt\n from t""")'


def test_same_remote_query_becomes_an_input_table_and_safe_prefix_is_dropped():
    old, new, notes, why = standalone._normalize_queries(OLD, NEW, "bigquery")
    assert why is None
    assert old == "select TIMESTAMP_MILLIS(authAt) as authAt from external_query_1"
    assert new == "select TIMESTAMP_SECONDS(authAt) as authAt from external_query_1"
    assert any("EXTERNAL_QUERY was not run" in n for n in notes) and any("SAFE." in n for n in notes)


def test_changed_remote_query_is_left_alone():
    new = NEW.replace("select authAt\n from t", "select authAt from other")
    old_out, new_out, _notes, _why = standalone._normalize_queries(OLD, new, "bigquery")
    assert "EXTERNAL_QUERY" in old_out and "EXTERNAL_QUERY" in new_out


def test_adding_safe_on_one_side_is_kept():
    old, new, _notes, _why = standalone._normalize_queries(
        "select PARSE_DATE('%F', d) from t", "select SAFE.PARSE_DATE('%F', d) from t", "bigquery")
    assert "SAFE.PARSE_DATE" in new.upper()
