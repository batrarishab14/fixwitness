#!/usr/bin/env python3
"""Independent label check of the Gemini cases on PLAIN DuckDB (no fixwitness imported). Written by Claude (Sonnet 5.5), 11 Dec 2026.

Run: python3 check_labels.py   (writes label_check_results.csv + prints a summary)
Method:
  standalone bugs : hand-built witness tables from Gemini's witness text; old/new run on them; label CONFIRMED only if results differ as claimed.
  standalone controls : NOT provable by testing; 500 random small databases (NULLs, '', boundary values); label CONSISTENT if no
                        counterexample (multiset compare), WRONG if one is found.
  order bugs : witness tables; CONFIRMED if the row multiset is equal and the row sequence differs (order-only).
  order SAME : random databases with unique ids; sequence compared where an outer total order exists, else multiset.
  finops     : synthetic tables built from Gemini's stated sizes (tables not given in the paste are defined here: see build_finops_db).
Verdicts: CONFIRMED / CONSISTENT = label holds on what was tested; WRONG = label contradicted; AMBIGUOUS = depends on convention or engine.
Wrong labels are listed, never changed, and are excluded from scoring.
"""
import csv, datetime as dt, json, random, sys
from pathlib import Path
import duckdb

HERE = Path(__file__).resolve().parent
GC = HERE.parent
sys.path.insert(0, str(GC / "order")); sys.path.insert(0, str(GC / "finops"))
STD_SCHEMA = (GC / "standalone/schemas/orders.sql").read_text()
D = lambda s: dt.date.fromisoformat(s)

def run(con, sql):
    try:
        return ("ok", con.execute(sql).fetchall())
    except Exception as e:
        return ("error", f"{type(e).__name__}: {str(e)[:80]}")

def ms(rows):  # multiset
    return sorted(map(repr, rows))

def fresh(schema, tables):
    con = duckdb.connect()
    con.execute(schema)
    for t, rows in tables.items():
        for r in rows:
            con.execute(f"INSERT INTO {t} VALUES ({','.join('?'*len(r))})", list(r))
    return con

def body(path):  # strip the leading '-- ' header comment
    return "\n".join(l for l in Path(path).read_text().splitlines() if not l.startswith("--")).strip()

# ---------------- standalone ----------------
S_WIT = {  # tables hand-copied from the witness text in the manifest
 "G-S01": dict(orders=[(1,None,'ok',"10.00",D('2026-01-01'))], customers=[(1,'Ann','r1')], addresses=[]),
 "G-S02": dict(orders=[(1,1,'ok',"10.00",D('2026-01-01'))], customers=[], addresses=[]),
 "G-S03": dict(orders=[(1,1,'ok',"1.05",D('2026-01-01'))], customers=[], addresses=[]),
 "G-S04": dict(orders=[(1,1,'ok',"20.00",D('2026-01-01'))], customers=[(1,'A','r1')], addresses=[(1,'NYC'),(1,'BOS')]),
 "G-S05": dict(orders=[(1,1,'',"5.00",D('2026-01-01'))], customers=[], addresses=[]),
 "G-S06": dict(orders=[(1,1,'ok',"12.00",D('2026-12-31'))], customers=[], addresses=[]),
 "G-S07": dict(orders=[(1,1,'adj',"-8.50",D('2026-01-01'))], customers=[], addresses=[]),
}
def rand_std(rng):
    st = [None,'','ok','void','paid','adj']
    amt = [None,"0.00","10.00","50.00","49.99","50.01","-8.50","1.05","20.00"]
    dts = [None,'2026-01-01','2026-01-31','2026-02-01','2026-12-30','2026-12-31','2027-01-01']
    cust = [None,1,2,3]
    orders = [(i+1, rng.choice(cust), rng.choice(st), rng.choice(amt), D(d) if (d:=rng.choice(dts)) else None) for i in range(rng.randint(0,6))]
    customers = [(c, rng.choice(['A','B']), rng.choice(['r1','r2',None])) for c in rng.sample([1,2,3,4], rng.randint(0,3))]
    addresses = [(rng.choice([1,2,3,None]), rng.choice(['NYC','BOS'])) for _ in range(rng.randint(0,4))]
    return dict(orders=orders, customers=customers, addresses=addresses)

def check_standalone():
    out = []
    man = json.loads((GC / "standalone/manifest.json").read_text())
    for c in man:
        old = body(GC/"standalone"/c["old"]); new = body(GC/"standalone"/c["new"])
        if c["role"] == "bug":
            con = fresh(STD_SCHEMA, S_WIT[c["id"]])
            o, n = run(con, old), run(con, new)
            differ = o != n and (o[0]=="error" or n[0]=="error" or ms(o[1]) != ms(n[1]))
            verdict = "CONFIRMED" if differ else "WRONG"
            out.append((c["id"], "standalone", c["role"], c["expected"], verdict, f"witness OLD={o} NEW={n}"))
        else:
            rng = random.Random(11122026); bad = None
            for t in range(500):
                con = fresh(STD_SCHEMA, rand_std(rng))
                o, n = run(con, old), run(con, new)
                if o[0] != n[0] or (o[0]=="ok" and ms(o[1]) != ms(n[1])):
                    bad = (t, o, n); break
            out.append((c["id"], "standalone", c["role"], c["expected"], "WRONG" if bad else "CONSISTENT",
                        f"counterexample trial {bad}" if bad else "500 random databases, no counterexample (not a proof)"))
    return out

# ---------------- order ----------------
import cases_order_gemini as OG
O_WIT = {  # witness raw_orders / raw_customers / raw_payments, hand-copied
 "G-O01": dict(raw_orders=[(1,1,None,'a',D('2026-01-01')),(2,1,5.0,'a',D('2026-01-01'))]),
 "G-O02": dict(raw_customers=[(1,'Zoe','north'),(2,'Amy','south')]),
 "G-O03": dict(raw_orders=[(1,1,10.0,'a',D('2026-01-01'))], raw_payments=[(2,20.0)]),
 "G-O04": dict(raw_orders=[(1,2,None,None,D('2026-01-01')),(2,1,None,None,D('2026-01-02'))]),   # Gemini's corrected second witness
 "G-O05": dict(raw_orders=[(1,1,1.0,'a',D('2026-01-01')),(2,1,2.0,'a',D('2026-01-01'))]),
 "G-O06": dict(raw_orders=[(1,1,1.0,'long',D('2026-01-01')),(2,1,1.0,'x',D('2026-01-01'))]),
 "G-O07": dict(raw_orders=[(1,1,1.0,'a',D('2026-01-01')),(2,1,2.0,'b',D('2026-01-01'))]),
 "G-O08": dict(raw_orders=[(1,10,1.0,'a',D('2026-01-01')),(2,20,2.0,'a',D('2026-01-01'))]),
 "G-O09": dict(raw_orders=[(1,1,1.0,'a',D('2026-01-01')),(2,1,1.0,'a',D('2026-01-02'))]),
 "G-O10": dict(raw_orders=[(1,1,3.0,'a',D('2026-01-01')),(2,1,9.0,'a',D('2026-01-01'))]),
 "G-O16": dict(raw_orders=[(2,1,5.0,'a',D('2026-01-01')),(1,1,3.0,'a',D('2026-01-01'))]),
}
def rand_order(rng):
    amts=[None,1.0,2.0,2.0,5.0,-3.0]; sts=[None,'a','b','long','x']
    n = rng.randint(0,6)
    return dict(raw_orders=[(i+1, rng.choice([1,2,3,None]), rng.choice(amts), rng.choice(sts), D(rng.choice(['2026-01-01','2026-01-02']))) for i in range(n)],
                raw_customers=[(i+1, rng.choice(['Amy','Zoe','amy']), rng.choice(['north','south'])) for i in range(rng.randint(0,4))],
                raw_payments=[(rng.randint(1,4), rng.choice(amts)) for _ in range(rng.randint(0,3))])
def check_order():
    out = []
    for c in OG.CASES:
        if c["expect"] == "ORDER_DIVERGENCE":
            con = fresh(OG.SCHEMA, O_WIT[c["id"]])
            o, n = run(con, c["old"]), run(con, c["new"])
            ok = o[0]==n[0]=="ok" and ms(o[1])==ms(n[1]) and o[1] != n[1]
            v = "AMBIGUOUS" if c.get("determinism") else ("CONFIRMED" if ok else "WRONG")
            note = f"witness OLD={o[1]} NEW={n[1]}" + ("; Gemini flagged ambiguous (new has no ORDER BY)" if c.get("determinism") else "")
            out.append((c["id"], "order", "bug", c["expect"], v, note))
        else:
            rng = random.Random(11122026); seq_diff = mset_diff = None
            for t in range(500):
                con = fresh(OG.SCHEMA, rand_order(rng))
                o, n = run(con, c["old"]), run(con, c["new"])
                if o[0] != n[0]: seq_diff = (t,o,n); break
                if o[0]=="ok":
                    if ms(o[1]) != ms(n[1]): mset_diff = (t,o,n); break
                    if o[1] != n[1] and seq_diff is None: seq_diff = (t,o[1],n[1])
            if mset_diff:
                out.append((c["id"],"order","control",c["expect"],"WRONG",f"multiset differs {mset_diff}"))
            elif seq_diff:  # same rows, different sequence in plain DuckDB
                out.append((c["id"],"order","control",c["expect"],"AMBIGUOUS",
                            f"rows equal but DuckDB 1.5.6 returns a different sequence (inner ORDER BY is honoured by this engine; SQL does not guarantee it): trial {seq_diff}"))
            else:
                out.append((c["id"],"order","control",c["expect"],"CONSISTENT","500 random databases, identical sequence and rows"))
    return out

# ---------------- finops ----------------
def build_finops_db():
    """Tables sized from Gemini's text. Columns not given in the paste are defined here (item text, city, name, region, status)."""
    con = duckdb.connect()
    con.execute("""create table orders(id int, customer_id int, status varchar, amount decimal(10,2), order_date date);
    create table customers(id int, name varchar, region varchar);
    create table addresses(customer_id int, city varchar);
    create table order_items(order_id int, item varchar);
    create table status_map(status varchar, label varchar);
    create table calendar_months(month int);""")
    con.execute("insert into orders select i, 1 + (i % 100), ['paid','open','void'][1 + (i % 3)], (i % 50) + 0.5, date '2023-01-01' + cast(floor(i*1095/3000.0) as int) from range(3000) t(i)")
    con.execute("insert into customers select i, 'c'||i, 'r'||(i%3) from range(1,101) t(i)")
    con.execute("insert into addresses select 1 + (i % 100), 'city'||i from range(300) t(i)")
    con.execute("insert into order_items select i, 'it'||k from range(3000) t(i), range(3) u(k)")
    con.execute("insert into status_map select s, s||k from (values ('paid'),('open'),('void')) v(s), range(3) u(k)")
    con.execute("insert into calendar_months select i from range(1,13) t(i)")
    return con
def scanned_orders(con, sql):  # rows the orders scan keeps: take the largest 'rows' from filters on orders via EXPLAIN ANALYZE is heavy; use count with the filter
    return None
def check_finops():
    import build_cases_gemini as B
    con = build_finops_db(); out = []
    for c in B.C:
        def cnt(sql):
            return con.execute(f"select count(*) from ({sql})").fetchone()[0]
        no, nn = cnt(c["old"]), cnt(c["new"])
        plan = " ".join(r[1] for r in con.execute("explain " + c["new"]).fetchall())
        plan_old = " ".join(r[1] for r in con.execute("explain " + c["old"]).fetchall())
        cross_new, cross_old = "CROSS_PRODUCT" in plan, "CROSS_PRODUCT" in plan_old
        ratio = nn / max(no, 1)
        f = c["flag_class"]; exp_flag = c["expected_flag"] != "NONE"
        if f == "dropped_filter":
            # rows of orders read: count rows passing the orders predicate in old vs new (predicate = the WHERE on orders)
            import re
            def kept(sql):
                m = re.search(r"FROM orders WHERE (.*?)(?: GROUP BY|\) SELECT|\)|$)", sql)
                return con.execute("select count(*) from orders" + (f" where {m.group(1)}" if m else "")).fetchone()[0]
            ko, kn = kept(c["old"]), kept(c["new"]); r2 = kn / max(ko, 1)
            holds = r2 > 2
            detail = f"orders rows kept OLD={ko} NEW={kn} ratio={r2:.1f}"
        elif f == "cartesian":
            holds = nn >= 10000 and cross_new and not cross_old
            detail = f"output rows OLD={no} NEW={nn}; NEW plan CROSS_PRODUCT={cross_new}"
        elif f == "fan_out":
            holds = nn / 3000 > 2 and ratio > 2
            detail = f"output rows OLD={no} NEW={nn} ({nn/3000:.1f}x the 3000-row orders table); CROSS_PRODUCT in plan={cross_new}"
        else:  # NONE: no condition may hold
            fan = ratio > 2 and nn > 2*3000; crossbig = cross_new and nn >= 10000
            holds = False
            detail = f"output rows OLD={no} NEW={nn}; NEW plan CROSS_PRODUCT={cross_new}; (cross-product rows >=10000: {crossbig}, new fan-out >2x: {fan})"
            if fan or crossbig: holds = True; detail += " -> a flag condition holds"
        correct = holds == exp_flag
        extra = ""
        if c["id"] == "G-N06" and cross_new: extra = "; NOTE plain DuckDB plans the scalar cross join as CROSS_PRODUCT, so a plan-only rule would false-alarm; Gemini's >=10,000-row rule does not"
        out.append((c["id"], "finops", "positive" if exp_flag else "negative", c["expected_flag"], "CONFIRMED" if correct else "WRONG", detail + extra))
    return out

if __name__ == "__main__":
    rows = check_standalone() + check_order() + check_finops()
    with open(HERE / "label_check_results.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(["id","group","role","gemini_label","check_verdict","evidence"]); w.writerows(rows)
    from collections import Counter
    for g in ("standalone","order","finops"):
        print(g, dict(Counter(r[4] for r in rows if r[1]==g)))
    for r in rows:
        if r[4] in ("WRONG","AMBIGUOUS"): print(r[0], r[4], "|", r[5][:300])
    print("duckdb", duckdb.__version__)
