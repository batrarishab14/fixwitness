"""python audit.py  -- refactor audit. Renders old (sha^) and new (sha) with the Jinja shim from ../upstream_fixes, runs
fixwitness sqlequiv (200 inputs, seed 1337, DuckDB), writes results_untuned.csv.
Case args/tables were written from the diffs BEFORE any result was seen; COMMITS.md was committed first.
Rendering failures are reported as 'unsupported', never dropped. A case whose SQL does not read any input table is
'inconclusive' (the generated inputs cannot make old and new differ)."""
import csv, json, os, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "upstream_fixes"))
import dbtshim as S
import duckdb
from fixwitness import sqlequiv

BASE = os.environ.get("UPSTREAM_DIR", os.path.expanduser("~/up2"))
S.ORDER["redshift"] = ("redshift__", "default__")
T = {"t": {"a": "integer", "b": "integer", "c": "integer"}}
T2 = {"t": {"a": "integer", "b": "integer"}, "t2": {"a": "integer", "b": "integer"}}
def rel(x): return S.Rel(x[1:]) if isinstance(x, str) and x.startswith("@") else x

# (id, repo-dir, sha, macro, args, kwargs, tables, mode, pref, old_scalar, new_scalar)   scalar = test returns its own failure number
def C(id, d, sha, macro, args, kwargs, tables, mode="rows", pref="default", scalar=(False, False), tag=""):
    return dict(id=id + tag, d=d, sha=sha, macro=macro, args=args, kwargs=kwargs, tables=tables, mode=mode, pref=pref, scalar=scalar)

U, X, DT, PR = "dbt-labs_dbt-utils", "calogica_dbt-expectations", "calogica_dbt-date", "data-mie_dbt-profiler"
TS = {"t": {"a": "integer", "b": "text", "c": "integer"}}
UQ = {"t": {"a": "integer", "b": "integer"}}
CASES = [
 C("R01", U, "2426cd5", "star", ["@t"], {"except": ["c"]}, TS, "cols"),
 C("R02", U, "9a155f2", "star", ["@t"], {"except": ["c"]}, TS, "cols"),
 C("R03", U, "b1f5271", "test_not_null_proportion", ["@t"], {"column_name": "a", "at_least": 0.5}, {"t": {"a": "integer"}}, scalar=(True, False)),
 C("R04", U, "a17d66f", "deduplicate", [], {"relation": "@t", "partition_by": "a", "order_by": "b desc, c desc"}, TS, "query", "redshift"),
 C("R06", X, "fb98c7a", "test_expect_compound_columns_to_be_unique", ["@t"], {"column_list": ["a", "b"], "ignore_row_if": "all_values_are_missing"}, UQ, scalar=(True, True), tag="a"),
 C("R06", X, "fb98c7a", "test_expect_compound_columns_to_be_unique", ["@t"], {"column_list": ["a", "b"], "ignore_row_if": "any_value_is_missing"}, UQ, scalar=(True, True), tag="b"),
 C("R06", X, "fb98c7a", "test_expect_select_column_values_to_be_unique_within_record", ["@t"], {"column_list": ["a", "b"], "ignore_row_if": "all_values_are_missing"}, UQ, scalar=(True, True), tag="c"),
 C("R06", X, "fb98c7a", "test_expect_select_column_values_to_be_unique_within_record", ["@t"], {"column_list": ["a", "b"], "ignore_row_if": "any_value_is_missing"}, UQ, scalar=(True, True), tag="d"),
 C("R07", X, "42a8dc8", "test_expect_table_columns_to_match_ordered_list", ["@t"], {"column_list": ["a", "c", "b"]}, T),
 C("R08", X, "22cb54c", "test_equal_expression", ["@t"], {"expression": "sum(a)", "compare_model": "@t2"}, T2),
 C("R09", X, "d3fd1e6", "test_expect_column_values_to_be_of_type", ["@t"], {"column_name": "a", "column_type": "integer"}, T, scalar=(True, True)),
 C("R11", X, "4aa1387", "test_expect_column_values_to_be_unique", ["@t"], {"column_name": "a"}, UQ, scalar=(True, True), tag="a"),
 C("R11", X, "4aa1387", "test_expect_compound_columns_to_be_unique", ["@t"], {"column_list": ["a", "b"]}, UQ, scalar=(True, True), tag="b"),
 C("R12", X, "4b92aa9", "test_expect_table_row_count_to_be_between", ["@t"], {"minimum": 2, "maximum": 5}, UQ, scalar=(True, True), tag="a"),
 C("R12", X, "4b92aa9", "test_expect_table_row_count_to_equal", ["@t"], {"expected_number_of_rows": 3}, UQ, scalar=(True, True), tag="b"),
 C("R13", X, "ab0f45f", "test_expect_column_max_to_be_between", ["@t"], {"column_name": "a", "minimum": 1, "maximum": 5}, UQ, scalar=(True, True)),
 C("R14", X, "e86db70", "test_expect_column_values_to_match_like_pattern", ["@t"], {"column_name": "b", "like_pattern": "a%"}, {"t": {"b": "text"}}),
 C("R15", X, "1651fce", "test_expect_column_distinct_values_to_be_in_set", ["@t"], {"column_name": "a", "value_set": [1, 2, 3]}, UQ, tag="a"),
 C("R15", X, "1651fce", "test_expect_column_distinct_values_to_be_in_set", ["@t"], {"column_name": "b", "value_set": ["a", "b"]}, {"t": {"b": "text"}}, tag="b"),
 C("R16", DT, "4c81a6e", "convert_timezone", ["a", "America/New_York", "UTC"], {}, {"t": {"a": "timestamp"}}, "expr", "postgres", tag="a"),
 C("R16", DT, "4c81a6e", "convert_timezone", ["a", "America/New_York"], {}, {"t": {"a": "timestamp"}}, "expr", "postgres", tag="b"),
 C("R20", PR, "30c5bc2", "measure_row_count", ["a", "integer"], {}, {"t": {"a": "integer"}}, "expr"),
]
# commits with no case written (decided from reading the diff, before any run): reason
UNSUP = {
 "R05": "dbt-utils dcd85fb: datatype macros now dispatch to the adapter; needs a real adapter",
 "R10": "dbt-expectations 7ab41ee: renames arguments (group_by -> date_column_name ...); old and new are not callable with one input",
 "R17": "dbt-date 026346e: date_spine + today(); non-deterministic and needs dbt-utils spine",
 "R18": "dbt-date c98afd7: depends on now(); deletes macros and renames lastnext_month->last_month",
 "R19": "dbt-audit-helper 86f0907: only wraps dispatch in return(); SQL bodies unchanged, no data to compare",
 "R21": "project-evaluator 6c04119: model reads other models (refs) and uses `ilike any`; needs the full project",
 "R22": "project-evaluator 201800b: model reads other models via ref; needs the full project",
 "R23": "project-evaluator f8a61bd: model reads other models via ref; needs the full project",
 "R24": "project-evaluator 9cbb9f7: model reads other models via ref; needs the full project",
 "R25": "project-evaluator 92ef96c: multi-model restructure",
 "R26": "project-evaluator 67a4e12: deletes a model; no replacement to compare",
 "R27": "elementary 98b0ef9a: needs elementary runtime (run_query, graph)",
 "R28": "elementary 21386e1f: needs elementary runtime",
 "R29": "elementary 2c0fd710: merge SQL built by dbt core macros",
 "R30": "elementary f064e424: dispatch to engine-specific day-of-week",
 "R31": "elementary 3d8a7d95: needs elementary runtime",
 "R32": "elementary 9b799352: needs elementary runtime",
 "R33": "elementary 2f1a6bf5: needs elementary runtime",
 "R34": "elementary e7b5e2b6: rename of a macro plus callers; no SQL semantic to compare",
 "R35": "dbt_artifacts 15fca63: Python-side JSON building",
 "R36": "dbt_artifacts cc798dd: DDL (create table) text",
 "R37": "dbt_artifacts 3cf1473: insert statements built from run results",
 "R38": "dbt-external-tables 5544169: DDL (external table) text",
 "R39": "dbt-external-tables 56d2c44: DDL (external table) text",
 "R40": "dbt-external-tables 0b04472: DDL (external table) text",
}

def wrap(sql, fc, mode, scalar):
    if mode == "query": return sql.strip().rstrip(";")
    if mode == "cols": return f"select {sql} from t"
    if mode == "expr": return f"select {sql} as v from t"
    sql = sql.strip().rstrip(";")
    if scalar: return f"select #1 as n from (\n{sql}\n) q"      # old-style test: returns its own failure number
    return f"select {fc or 'count(*)'} as n from (\n{sql}\n) q"

def _unders(files):
    """Jinja modules do not export macro names that start with '_'; rename them (harness fix, not a SQL change)."""
    names = set(re.findall(r"\{%-?\s*macro\s+_(\w+)", "\n".join(files.values()))) - {"is_relation", "is_ephemeral", "get_utils_namespaces", "get_namespaces"}
    return {p: re.sub(r"(?<![\w])_(" + "|".join(map(re.escape, names)) + r")\b", r"u_\1", t) if names else t for p, t in files.items()}

def one(c, rev, scalar):
    repo = f"{BASE}/{c['d']}"
    files = _unders(S.files_at(repo, rev))
    extra = None
    if c["d"] != U:   # dbt-utils as it was on the commit date (not HEAD, where surrogate_key is removed)
        date = S.subprocess.run(["git", "-C", repo, "log", "-1", "--format=%cI", rev], capture_output=True, text=True).stdout.strip()
        ur = S.subprocess.run(["git", "-C", f"{BASE}/{U}", "rev-list", "-1", f"--before={date}", "HEAD"], capture_output=True, text=True).stdout.strip() or "HEAD"
        extra = _unders(S.files_at(f"{BASE}/{U}", ur))
        extra["zz_stub.sql"] = "{% macro type_timestamp() %}timestamp{% endmacro %}"
    sql, fc = S.render(files, c["macro"], [rel(a) for a in c["args"]], {k: rel(v) for k, v in c["kwargs"].items()}, c["tables"], extra, c["pref"])
    return wrap(sql, fc, c["mode"], scalar)

def main(out):
    rows = []
    for c in CASES:
        r = dict(id=c["id"], sha=c["sha"], macro=c["macro"])
        try:
            old, new = one(c, c["sha"] + "^", c["scalar"][0]), one(c, c["sha"], c["scalar"][1])
        except Exception as e:
            r.update(status="unsupported", detail=f"{type(e).__name__}: {str(e)[:100]}"); rows.append(r); print(r["id"], r["status"], r["detail"]); continue
        r["old"], r["new"] = old, new
        con = duckdb.connect()
        for t, cols in c["tables"].items(): con.execute(f"create table {t} ({', '.join(f'{k} {v}' for k, v in cols.items())})")
        bad = None
        for side, q in (("old", old), ("new", new)):
            try: con.execute(q).fetchall()
            except Exception as e: bad = f"{side} query does not run on DuckDB: {str(e).splitlines()[0][:80]}"
        if bad: r.update(status="unsupported", detail=bad); rows.append(r); print(r["id"], r["status"], bad); continue
        if re.sub(r"\s+", " ", old) == re.sub(r"\s+", " ", new):
            r.update(status="same_sql", detail=""); rows.append(r); print(r["id"], "same_sql"); continue
        uses = any(re.search(rf"\b(from|join)\s+{t}\b", old + new, re.I) for t in c["tables"])
        res = sqlequiv.check_equivalence(old, new, c["tables"], None, None, 200, 1337, False)
        v, d = res["verdict"], res.get("detail", "")
        # pass/fail view: does the test pass (failure number 0) on both sides?
        pf = None
        if c["mode"] == "rows" and v == "different":   # secondary view: does the test pass/fail the same way (failure number != 0)?
            pfr = sqlequiv.check_equivalence(f"select (n <> 0) as failed from ({old}) z", f"select (n <> 0) as failed from ({new}) z", c["tables"], None, None, 200, 1337, False)
            pf = pfr["verdict"]
        r.update(status="inconclusive" if not uses else "checked", verdict=v, passfail=pf, counterexample=str(res.get("counterexample", ""))[:400], detail=d.replace("\n", " ")[:300])
        rows.append(r); print(r["id"], r["status"], v, r["detail"][:120])
    keys = ["id", "sha", "macro", "status", "verdict", "passfail", "counterexample", "detail", "old", "new"]
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore"); w.writeheader(); w.writerows(rows)

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "results_untuned.csv"))
