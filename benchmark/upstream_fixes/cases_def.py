"""Case definitions for the upstream-fix benchmark. Labels were written from the commit diff and message BEFORE the first run.
label: 'different' = the commit changes what the macro computes on DuckDB for some input (a behaviour fix);
       'equivalent' = the commit is a refactor / performance / cosmetic / type-spelling change (a control).
mode:  'rows' = macro returns a failing-rows query, compared through its fail_calc (default count(*));
       'expr' = macro returns a SQL expression, compared as `select <expr> from t`.
Args starting with '@' are relations."""
UT = "https://github.com/dbt-labs/dbt-utils"
EX = "https://github.com/calogica/dbt-expectations"
G = {"t": {"g": "text"}, "t2": {"g": "text"}}
A = {"t": {"a": "integer"}}
AB = {"t": {"a": "integer", "b": "integer", "c": "integer"}}
D = {"t": {"a": "date", "b": "date"}}
T = {"t": {"u": "text"}}
GA = {"t": {"g": "text", "a": "integer"}}

def C(id, repo, sha, macro, label, tables, args=(), kwargs=None, mode="rows", note="", pref="default"):
    return dict(pref=pref, id=id, repo=repo, sha=sha, macro=macro, label=label, tables=tables, args=list(args), kwargs=kwargs or {}, mode=mode, note=note)

CASES = [
 C("U01", "dbt-utils", "2ecd179", "test_fewer_rows_than", "different", G, ["@t", "@t2"], {"group_by_columns": ["g"]}, note="NULL group keys now match"),
 C("U02", "dbt-utils", "d3c1e3c", "test_fewer_rows_than", "different", G, ["@t", "@t2"], {"group_by_columns": ["g"]}, note="unmatched groups show 0 not NULL"),
 C("U03", "dbt-utils", "432d3ec", "test_fewer_rows_than", "different", G, ["@t", "@t2"], {}, note="both models empty must fail"),
 C("U04", "dbt-utils", "d1b7e87", "test_equal_rowcount", "different", G, ["@t", "@t2"], {"group_by_columns": ["g"]}, note="NULL group keys match"),
 C("U06", "dbt-utils", "a0a10fd", "test_equal_rowcount", "different", G, ["@t", "@t2"], {}, note="both empty -> 0 not NULL"),
 C("U07", "dbt-utils", "a1081ea", "test_equal_rowcount", "different", G, ["@t", "@t2"], {}, note="rowcount between 2 different tables"),
 C("U10", "dbt-utils", "3ea3dad", "test_not_null_proportion", "equivalent", A, ["@t"], {"column_name": "a", "at_least": 0.5}, note="numeric spelled via type_numeric()"),
 C("U11", "dbt-utils", "49b56a3", "test_cardinality_equality", "different", {"t": {"f": "integer"}, "t2": {"g": "integer"}}, ["@t", "@t2", "g"], {"column_name": "f"}, note="group by the other table's field"),
 C("U12", "dbt-utils", "c15d55e", "test_expression_is_true", "equivalent", A, ["@t"], {"expression": "a > 0"}, note="select 1 instead of * when failures not stored"),
 C("U13", "dbt-utils", "5b36260", "test_at_least_one", "equivalent", A, ["@t"], {"column_name": "a"}, note="performance rewrite"),
 C("U15", "dbt-utils", "00ebcb8", "test_sequential_values", "equivalent", {"t": {"a": "date"}}, ["@t"], {"column_name": "a", "interval": 1, "datepart": "'day'"}, note="timestamp type spelled via macro"),
 C("U16", "dbt-utils", "b834d13", "test_equality", "equivalent", {"t": {"a": "integer"}, "t2": {"a": "integer"}}, ["@t"], {"compare_model": "@t2"}, note="qualify star (Exasol)"),

 # --- dbt-utils: expression macros ---
 C("U20", "dbt-utils", "296de1f", "get_url_host", "different", T, ["u"], {}, "expr", "android-app:// prefix stripped"),
 C("U21", "dbt-utils", "b752214", "get_url_parameter", "different", T, ["u", "g"], {}, "expr", "empty parameter value becomes NULL"),
 C("U22", "dbt-utils", "7871a21", "datediff", "different", D, ["a", "b", "week"], {}, "expr", "week difference compared by day-of-week", pref="postgres"),
 C("U23", "dbt-utils", "8a31461", "datediff", "different", D, ["a", "b", "week"], {}, "expr", "week difference when first date is after second", pref="postgres"),
 C("U24", "dbt-utils", "814bf8b", "surrogate_key", "different", A, ["'a'"], {}, "expr", "single string argument"),
 C("U25", "dbt-utils", "4337b23", "dateadd", "different", D, ["day", "1", "a"], {}, "expr", "interval arithmetic for postgres-style dateadd", pref="postgres"),
 C("U26", "dbt-utils", "28d55dd", "generate_surrogate_key", "different", A, [["a"]], {}, "expr", "single-field list: no concat"),
 # --- dbt-utils: query macros ---
 C("U30", "dbt-utils", "d32ce76", "unpivot", "different", {"t": {"x": "integer", "y": "integer", "id": "integer"}}, [], {"table": "@t", "cast_to": "integer", "exclude": ["id"]}, "query", "excluding last column"),
 C("U31", "dbt-utils", "4f3d3aa", "unpivot", "different", {"t": {"id": "integer", "X": "integer", "y": "integer"}}, [], {"table": "@t", "cast_to": "integer", "exclude": ["x"]}, "query", "exclude is case insensitive"),
 C("U32", "dbt-utils", "e9db777", "generate_series", "different", {}, [5], {}, "query", "range bound"),
 # --- dbt-expectations ---
 C("E01", "dbt-expectations", "bf3f7fe", "test_expect_multicolumn_sum_to_equal", "different", AB, ["@t"], {"column_list": ["a", "b"], "sum_total": "c"}, note="sum_total as column name"),
 C("E02", "dbt-expectations", "9b567fc", "test_expect_compound_columns_to_be_unique", "different", AB, ["@t"], {"column_list": ["a", "b"], "ignore_row_if": "any_value_is_missing"}, note="ignore_row_if boolean logic"),
 C("E03", "dbt-expectations", "51e36d3", "test_expression_between", "different", A, ["@t"], {"expression": "a", "min_value": 0, "max_value": 5}, note="0 as min_value"),
 C("E04", "dbt-expectations", "f045ee6", "test_expect_column_values_to_be_between", "different", A, ["@t"], {"column_name": "a", "min_value": 1, "max_value": 5}, note="between logic (or -> and)"),
 C("E05", "dbt-expectations", "7e82e7a", "test_expect_column_values_to_be_in_set", "different", {"t": {"a": "text"}}, ["@t"], {"column_name": "a", "value_set": ["a", "b"]}, note="NULL join side"),
 C("E06", "dbt-expectations", "6b0d84e", "test_expect_column_distinct_values_to_be_in_set", "different", {"t": {"a": "text"}}, ["@t"], {"column_name": "a", "value_set": ["'a'", "'b'"]}, note="set logic"),
 C("E08", "dbt-expectations", "36e0f65", "test_expect_column_values_to_be_increasing", "equivalent", GA, ["@t"], {"column_name": "a", "sort_column": "a", "group_by": ["g"]}, note="show group_by columns in output"),
 C("E09", "dbt-expectations", "1dd8bd6", "test_equal_expression", "different", AB, ["@t"], {"expression": "sum(a)", "compare_model": "@t", "compare_expression": "sum(b)", "tolerance_percent": 0.5}, note="integer division"),

 C("U05", "dbt-utils", "15ad99d", "test_equal_rowcount", "equivalent", G, ["@t", "@t2"], {"group_by_columns": ["g"]}, note="coalesce only on displayed count columns; diff_count already null-safe (judgement label)"),
 C("U40", "dbt-utils", "fbe2167", "star", "different", {"t": {"id": "integer", "i": "integer", "x": "integer"}}, [], {"from": "@t", "except": ["id"]}, "cols", "except list matched as substring of its string form"),
 C("A01", "dbt-audit-helper", "49d3479", "compare_column_values_verbose", "different", {"t": {"id": "integer", "v": "integer"}, "t2": {"id": "integer", "v": "integer"}}, ["select * from t", "select * from t2", "id", "v"], {}, "query", "conflicting_values logic: one side NULL"),
 C("A02", "dbt-audit-helper", "d26a841", "compare_column_values_verbose", "different", {"t": {"id": "integer", "v": "integer"}, "t2": {"id": "integer", "v": "integer"}}, ["select * from t", "select * from t2", "id", "v"], {}, "query", "null_in_a/null_in_b exclude rows with missing primary key"),

 # --- controls: refactors (label from the commit message; a flagged control is reported, not relabelled) ---
 C("R01", "dbt-utils", "e2f5a71", "test_mutually_exclusive_ranges", "equivalent", {"t": {"lo": "integer", "hi": "integer"}}, ["@t"], {"lower_bound_column": "lo", "upper_bound_column": "hi", "gaps": "allowed"}, note="refactor mutually_exclusive_ranges"),
 C("R02", "dbt-expectations", "4aa1387", "test_expect_column_values_to_be_unique", "equivalent", A, ["@t"], {"column_name": "a"}, note="refactor uniqueness tests"),
 C("R06", "dbt-expectations", "22cb54c", "test_equal_expression", "equivalent", AB, ["@t"], {"expression": "sum(a)", "compare_model": "@t", "compare_expression": "sum(b)", "tolerance": 0.1}, note="refactor get_select grouping"),

 # --- more dbt-utils ---
 C("U50", "dbt-utils", "be74299", "test_at_least_one", "different", GA, ["@t"], {"column_name": "a", "group_by_columns": ["g"]}, note="pruning with limit 1 breaks the per-group check (revert)"),
 C("U51", "dbt-utils", "53f8352", "test_mutually_exclusive_ranges", "different", {"t": {"lo": "integer", "hi": "integer"}}, ["@t"], {"lower_bound_column": "lo", "upper_bound_column": "hi", "gaps": "allowed"}, note="ties on lower bound ordered by upper bound"),
 C("U52", "dbt-utils", "5abb160", "star", "different", {"t": {"id": "integer", "x": "integer"}}, [], {"from": "@t", "except": ["ID"]}, "cols", "except matched case-insensitively"),
 C("U53", "dbt-utils", "3da9568", "test_accepted_range", "equivalent", A, ["@t"], {"column_name": "a", "min_value": 0, "max_value": 5}, note="log whole failing row instead of one column"),
]
