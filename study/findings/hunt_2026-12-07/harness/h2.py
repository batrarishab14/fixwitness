import duckdb, sqlite3, polars as pl, pandas as pd, pyarrow as pa, pyarrow.compute as pc, math, numpy as np, datetime as dt, warnings
warnings.filterwarnings("ignore")
def norm(v):
    if v is pd.NA: return None
    if v is None: return None
    if hasattr(v,'item'): v=v.item()
    if isinstance(v,float) and math.isnan(v): return "NaN"
    if v is pd.NaT: return None
    return v
def lst(x): return [norm(v) for v in x]
F=[0.5,1.5,2.5,-0.5,-1.5,-2.5,0.125,2.675,1e16,-0.0,1e-320,123456.789,float('inf'),-float('inf'),float('nan'),None,9.5,0.285,1.005,2**53+0.0, 1e308]
I=[0,1,-1,7,-7,2**31,-2**31,2**62,-2**63+1,None,10,-10,3]
con=duckdb.connect()
con.execute("create table f(x double)"); con.executemany("insert into f values (?)",[(x,) for x in F])
con.execute("create table i(x bigint)"); con.executemany("insert into i values (?)",[(x,) for x in I])
sq=sqlite3.connect(":memory:"); sq.execute("create table f(x real)"); sq.executemany("insert into f values (?)",[(x,) for x in F])
sq.execute("create table i(x integer)"); sq.executemany("insert into i values (?)",[(x,) for x in I])
def D(sql,t): 
    try: return lst(r[0] for r in con.execute(f"select {sql} from {t}").fetchall())
    except Exception as e: return None
def Q(sql,t):
    try: return lst(r[0] for r in sq.execute(f"select {sql} from {t}").fetchall())
    except Exception as e: return None
def P(fn):
    try: return lst(fn())
    except Exception as e: return None
fpl=pl.DataFrame({"x":F},strict=False); ipl=pl.DataFrame({"x":I},schema={"x":pl.Int64})
fpd=pd.Series(F,dtype="float64"); ipd=pd.Series(I,dtype="Int64")
fpa=pa.array(F,type=pa.float64()); ipa=pa.array(I,type=pa.int64())
def pl_f(e): return P(lambda: fpl.select(e.alias("o"))["o"].to_list())
def pl_i(e): return P(lambda: ipl.select(e.alias("o"))["o"].to_list())
ops={}
ops["round0"]=dict(duck=D("round(x)","f"),pl=pl_f(pl.col("x").round(0)),pd=P(lambda:fpd.round(0)),pa=P(lambda:pc.round(fpa).to_pylist()),sqlite=Q("round(x)","f"),np=P(lambda:np.round(np.array([float('nan') if v is None else v for v in F]))))
ops["round2"]=dict(duck=D("round(x,2)","f"),pl=pl_f(pl.col("x").round(2)),pd=P(lambda:fpd.round(2)),pa=P(lambda:pc.round(fpa,2).to_pylist()),sqlite=Q("round(x,2)","f"))
ops["round_half_even_pa"]=dict(pa=P(lambda:pc.round(fpa,round_mode="half_to_even").to_pylist()),pd=P(lambda:fpd.round(0)),duck=D("round_even(x,0)","f"))
ops["floor"]=dict(duck=D("floor(x)","f"),pl=pl_f(pl.col("x").floor()),pd=P(lambda:np.floor(fpd)),pa=P(lambda:pc.floor(fpa).to_pylist()))
ops["ceil"]=dict(duck=D("ceil(x)","f"),pl=pl_f(pl.col("x").ceil()),pd=P(lambda:np.ceil(fpd)),pa=P(lambda:pc.ceil(fpa).to_pylist()))
ops["sign"]=dict(duck=D("sign(x)","f"),pl=pl_f(pl.col("x").sign()),pa=P(lambda:pc.sign(fpa).to_pylist()))
ops["sqrt"]=dict(duck=D("sqrt(x)","f"),pl=pl_f(pl.col("x").sqrt()),pa=P(lambda:pc.sqrt(fpa).to_pylist()))
ops["abs_i"]=dict(duck=D("abs(x)","i"),pl=pl_i(pl.col("x").abs()),pa=P(lambda:pc.abs(ipa).to_pylist()),sqlite=Q("abs(x)","i"))
ops["neg_i"]=dict(duck=D("-x","i"),pl=pl_i(-pl.col("x")),pa=P(lambda:pc.negate(ipa).to_pylist()),pd=P(lambda:-ipd))
ops["mod_i3"]=dict(duck=D("x % 3","i"),pl=pl_i(pl.col("x")%3),pd=P(lambda:ipd%3),pa=P(lambda:pc.divide(ipa,3).to_pylist()),sqlite=Q("x % 3","i"))
ops["mod_im3"]=dict(duck=D("x % -3","i"),pl=pl_i(pl.col("x")%-3),pd=P(lambda:ipd%-3),sqlite=Q("x % -3","i"))
ops["fdiv_i2"]=dict(duck=D("x // 2","i"),pl=pl_i(pl.col("x")//2),pd=P(lambda:ipd//2),pa=P(lambda:pc.divide(ipa,2).to_pylist()),sqlite=Q("x / 2","i"))
ops["fdiv_im2"]=dict(duck=D("x // -2","i"),pl=pl_i(pl.col("x")//-2),pd=P(lambda:ipd//-2))
ops["div_i2"]=dict(duck=D("x / 2","i"),pl=pl_i(pl.col("x")/2),pd=P(lambda:ipd/2))
ops["mul_big"]=dict(duck=D("x*2","i"),pl=pl_i(pl.col("x")*2),pd=P(lambda:ipd*2),pa=P(lambda:pc.multiply(ipa,2).to_pylist()),sqlite=Q("x*2","i"))
ops["add_big"]=dict(duck=D("x+x","i"),pl=pl_i(pl.col("x")+pl.col("x")),pd=P(lambda:ipd+ipd),pa=P(lambda:pc.add(ipa,ipa).to_pylist()),sqlite=Q("x+x","i"))
ops["pow2_i"]=dict(duck=D("x**2","i"),pl=pl_i(pl.col("x")**2),pd=P(lambda:ipd**2),pa=P(lambda:pc.power(ipa,2).to_pylist()))
ops["f2i"]=dict(duck=D("cast(x as bigint)","f"),pl=pl_f(pl.col("x").cast(pl.Int64,strict=False)),pa=P(lambda:fpa.cast(pa.int64(),safe=False).to_pylist()),pd=P(lambda:fpd.astype("Int64")),sqlite=Q("cast(x as integer)","f"))
ops["i2f_big"]=dict(duck=D("cast(x as double)","i"),pl=pl_i(pl.col("x").cast(pl.Float64)),pd=P(lambda:ipd.astype("float64")),pa=P(lambda:ipa.cast(pa.float64()).to_pylist()))
ops["i2str"]=dict(duck=D("cast(x as varchar)","i"),pl=pl_i(pl.col("x").cast(pl.String)),pd=P(lambda:ipd.astype("string")),pa=P(lambda:ipa.cast(pa.string()).to_pylist()),sqlite=Q("cast(x as text)","i"))
ops["f2str"]=dict(duck=D("cast(x as varchar)","f"),pl=pl_f(pl.col("x").cast(pl.String)),pd=P(lambda:fpd.astype("string")),pa=P(lambda:fpa.cast(pa.string()).to_pylist()),sqlite=Q("cast(x as text)","f"))
ops["f_eq_nan"]=dict(duck=D("x = x","f"),pl=pl_f(pl.col("x")==pl.col("x")),pd=P(lambda:fpd==fpd),pa=P(lambda:pc.equal(fpa,fpa).to_pylist()),sqlite=Q("x = x","f"))
ops["f_gt_inf"]=dict(duck=D("x > 1e308","f"),pl=pl_f(pl.col("x")>1e308),pd=P(lambda:fpd>1e308),pa=P(lambda:pc.greater(fpa,1e308).to_pylist()),sqlite=Q("x > 1e308","f"))
ops["f_gt_nan"]=dict(duck=D("x > cast('nan' as double)","f"),pl=pl_f(pl.col("x")>float("nan")),pd=P(lambda:fpd>float("nan")),pa=P(lambda:pc.greater(fpa,float('nan')).to_pylist()))
ops["is_nan"]=dict(duck=D("isnan(x)","f"),pl=pl_f(pl.col("x").is_nan()),pd=P(lambda:fpd.isna()),pa=P(lambda:pc.is_nan(fpa).to_pylist()))
ops["is_null"]=dict(duck=D("x is null","f"),pl=pl_f(pl.col("x").is_null()),pd=P(lambda:fpd.isna()),pa=P(lambda:pc.is_null(fpa).to_pylist()),sqlite=Q("x is null","f"))
ops["f_mod"]=dict(duck=D("x % 2","f"),pl=pl_f(pl.col("x")%2),pd=P(lambda:fpd%2),pa=None,sqlite=Q("x % 2","f"))
ops["f_fdiv"]=dict(duck=D("x // 2","f"),pl=pl_f(pl.col("x")//2),pd=P(lambda:fpd//2))
ops["f_div0"]=dict(duck=D("x / 0","f"),pl=pl_f(pl.col("x")/0),pd=P(lambda:fpd/0),pa=P(lambda:pc.divide(fpa,0.0).to_pylist()),sqlite=Q("x / 0","f"))
ops["cum_sum"]=dict(pl=pl_f(pl.col("x").cum_sum()),pd=P(lambda:fpd.cumsum()),duck=D("sum(x) over (rows unbounded preceding)","f"),pa=P(lambda:pc.cumulative_sum(fpa).to_pylist()))
ops["cum_max"]=dict(pl=pl_f(pl.col("x").cum_max()),pd=P(lambda:fpd.cummax()),duck=D("max(x) over (rows unbounded preceding)","f"),pa=P(lambda:pc.cumulative_max(fpa).to_pylist()))
ops["rank_f"]=dict(pl=pl_f(pl.col("x").rank("min")),pd=P(lambda:fpd.rank(method="min")),duck=D("rank() over (order by x)","f"))
ops["sort_f"]=dict(pl=P(lambda:fpl["x"].sort().to_list()),pd=P(lambda:fpd.sort_values().tolist()),pa=P(lambda:pc.sort_indices(fpa).to_pylist() and pc.take(fpa,pc.sort_indices(fpa)).to_pylist()),duck=lst(r[0] for r in con.execute("select x from f order by x").fetchall()),sqlite=lst(r[0] for r in sq.execute("select x from f order by x").fetchall()))
ops["max_f"]=dict(pl=P(lambda:[fpl["x"].max()]),pd=P(lambda:[fpd.max()]),duck=D("max(x)","f")[:1] if D("max(x)","f") else None,pa=P(lambda:[pc.max(fpa).as_py()]),sqlite=Q("max(x)","f")[:1])
ops["min_f"]=dict(pl=P(lambda:[fpl["x"].min()]),pd=P(lambda:[fpd.min()]),duck=D("min(x)","f")[:1],pa=P(lambda:[pc.min(fpa).as_py()]),sqlite=Q("min(x)","f")[:1])
ops["sum_f"]=dict(pl=P(lambda:[fpl["x"].sum()]),pd=P(lambda:[fpd.sum()]),duck=D("sum(x)","f")[:1],pa=P(lambda:[pc.sum(fpa).as_py()]),sqlite=Q("sum(x)","f")[:1])
ops["mean_f"]=dict(pl=P(lambda:[fpl["x"].mean()]),pd=P(lambda:[fpd.mean()]),duck=D("avg(x)","f")[:1],pa=P(lambda:[pc.mean(fpa).as_py()]),sqlite=Q("avg(x)","f")[:1])
ops["median_f"]=dict(pl=P(lambda:[fpl["x"].median()]),pd=P(lambda:[fpd.median()]),duck=D("median(x)","f")[:1],pa=P(lambda:[pc.approximate_median(fpa).as_py()]))
ops["nunique_f"]=dict(pl=P(lambda:[fpl["x"].n_unique()]),pd=P(lambda:[fpd.nunique(dropna=False)]),duck=D("count(distinct x)","f")[:1],pa=P(lambda:[pc.count_distinct(fpa,mode="all").as_py()]))
ops["unique_f"]=dict(pl=P(lambda:[len(fpl["x"].unique())]),pd=P(lambda:[len(fpd.unique())]),pa=P(lambda:[len(pc.unique(fpa))]),duck=D("count(*)","(select distinct x from f)")[:1] if False else lst([con.execute("select count(*) from (select distinct x from f)").fetchone()[0]]),sqlite=lst([sq.execute("select count(*) from (select distinct x from f)").fetchone()[0]]))
ops["sum_i"]=dict(pl=P(lambda:[ipl["x"].sum()]),pd=P(lambda:[ipd.sum()]),duck=D("sum(x)","i")[:1],pa=P(lambda:[pc.sum(ipa).as_py()]),sqlite=Q("sum(x)","i")[:1])
ops["mean_i"]=dict(pl=P(lambda:[ipl["x"].mean()]),pd=P(lambda:[ipd.mean()]),duck=D("avg(x)","i")[:1],pa=P(lambda:[pc.mean(ipa).as_py()]),sqlite=Q("avg(x)","i")[:1])
ops["std_f"]=dict(pl=P(lambda:[fpl["x"].drop_nulls().filter(fpl["x"].drop_nulls().is_finite()).std()]),pd=P(lambda:[fpd[np.isfinite(fpd)].std()]),duck=lst([con.execute("select stddev_samp(x) from f where isfinite(x)").fetchone()[0]]),pa=P(lambda:[pc.stddev(fpa.filter(pc.is_finite(fpa)),ddof=1).as_py()]))
bad=0
for k,v in ops.items():
    v={a:b for a,b in v.items() if b is not None}
    it=list(v.items())
    for a,b in it[1:]:
        base=it[0]
        n=min(len(base[1]),len(b))
        diff=[i for i in range(n) if base[1][i]!=b[i] and not (isinstance(base[1][i],(int,float)) and isinstance(b[i],(int,float)) and base[1][i]==b[i])]
        if len(base[1])!=len(b): print("LEN",k,a,len(base[1]),len(b))
        if diff:
            bad+=1; print(f"## {k}: {base[0]} vs {a}: {len(diff)} diffs")
            for i in diff[:5]:
                src=(F if k.endswith("_f") or k.startswith("f") or k in("round0","round2","floor","ceil","sign","sqrt","f2i","f2str","is_nan","is_null","cum_sum","cum_max","rank_f","sort_f") else I)
                print("   in=",src[i] if len(src)>i else i,base[0],repr(base[1][i]),a,repr(b[i]))
print("ops",len(ops),"pairs",bad)
