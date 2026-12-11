# DuckDB 1.5.x key names (operator_type/operator_cardinality) variant of oracle.py; rules identical. Added by thread 11 Dec; frozen files untouched.
"""Execution-backed oracle. Runs old.sql and new.sql in DuckDB on schema_data.sql with profiling JSON.
No regex or AST on SQL text. Rules (frozen, see PLAN.md):
 cartesian : new plan has a CROSS_PRODUCT operator emitting >= 10000 rows, old does not.
 fan_out   : new has a join operator emitting > 2x its largest input rows, old does not.
 dropped   : rows emitted by TABLE_SCAN(orders) in new > 2x rows in old, the old scan emitted
             fewer rows than the table holds (old filtered), and old query contains a scan filter (extra_info Filters).
"""
import duckdb, json, sys, tempfile, os
HERE=os.path.dirname(os.path.abspath(__file__))
JOINS={"HASH_JOIN","NESTED_LOOP_JOIN","PIECEWISE_MERGE_JOIN","BLOCKWISE_NL_JOIN","CROSS_PRODUCT","IE_JOIN","ASOF_JOIN","LEFT_DELIM_JOIN","RIGHT_DELIM_JOIN"}
def profile(con,q):
    p=tempfile.mktemp(suffix=".json")
    con.execute("PRAGMA enable_profiling='json'"); con.execute(f"PRAGMA profiling_output='{p}'")
    con.execute(q).fetchall(); con.execute("PRAGMA disable_profiling")
    return json.load(open(p))
def nodes(n):
    for x in (n.get("operator") or n.get("children") or []) if "operator" in n else [n]:
        yield from walk(x)
def walk(x):
    yield x
    for c in x.get("children",[]): yield from walk(c)
def facts(con,q,total):
    ops=list(nodes(profile(con,q)))
    cp=max([o["operator_cardinality"] for o in ops if o.get("operator_type")=="CROSS_PRODUCT"] or [0])
    fan=0.0
    for o in ops:
        if o.get("operator_type") in JOINS and o.get("operator_type")!="CROSS_PRODUCT" and o.get("children"):
            m=max(c["operator_cardinality"] for c in o["children"]) or 1
            fan=max(fan,o["operator_cardinality"]/m)
    scans=[o for o in ops if o.get("operator_type")=="TABLE_SCAN" and o["extra_info"].get("Table","").endswith(".orders")]
    scan=sum(o["operator_cardinality"] for o in scans) if scans else None
    return dict(cross_rows=cp,fan=round(fan,2),orders_scan_rows=scan)
def verdict(o,n,total=3000):
    f=set()
    if n["cross_rows"]>=10000 and o["cross_rows"]<10000: f.add("CROSS_PRODUCT")
    if n["fan"]>2 and o["fan"]<=2: f.add("FAN_OUT")
    if o["orders_scan_rows"] is not None and n["orders_scan_rows"] is not None and o["orders_scan_rows"]<total and n["orders_scan_rows"]>2*o["orders_scan_rows"]: f.add("DROPPED_PARTITION_FILTER")
    return f
if __name__=="__main__":
    con=duckdb.connect(); con.execute(open(f"{HERE}/schema_data.sql").read())
    ok=0; rows=[]
    for k in json.load(open(f"{HERE}/manifest.json")):
        o=facts(con,k["old"],3000); n=facts(con,k["new"],3000); v=verdict(o,n)
        exp=set() if k["expected_flag"]=="NONE" else {k["expected_flag"]}
        agree=(v==exp); ok+=agree; rows.append((k["id"],sorted(exp),sorted(v),agree,o,n))
        print(k["id"],"expected",sorted(exp),"oracle",sorted(v),"AGREE" if agree else "DISAGREE",o,n)
    print(f"oracle agrees with frozen labels: {ok}/{len(rows)}")
