import pandas as pd, polars as pl, duckdb, pyarrow as pa, pyarrow.parquet as pq, io, random, datetime as dt, decimal, warnings, math
from zoneinfo import ZoneInfo
warnings.filterwarnings("ignore")
random.seed(5)
con=duckdb.connect()
def D(r): print(r)
# 1. parquet round trips of tricky values through each writer/reader
vals_ts=[dt.datetime(1,1,1),dt.datetime(1677,9,21),dt.datetime(1969,12,31,23,59,59,999999),dt.datetime(2262,4,12),dt.datetime(9999,12,31,23,59,59,999999),None]
def rt_pa(tbl):
    b=io.BytesIO(); pq.write_table(tbl,b); b.seek(0); return b
for name,tbl in [('ts_us',pa.table({'t':pa.array(vals_ts,pa.timestamp('us'))})),
                 ('date32',pa.table({'d':pa.array([dt.date(1,1,1),dt.date(1900,1,1),dt.date(9999,12,31),None],pa.date32())})),
                 ('dec',pa.table({'x':pa.array([decimal.Decimal('1.10'),decimal.Decimal('-0.01'),decimal.Decimal('99999999999999999999.99'),None],pa.decimal128(22,2))})),
                 ('dec256',pa.table({'x':pa.array([decimal.Decimal('1.'+'1'*40),None],pa.decimal256(45,40))})),
                 ('ts_tz',pa.table({'t':pa.array([dt.datetime(2024,3,10,7,30,tzinfo=dt.timezone.utc),None],pa.timestamp('us','America/New_York'))})),
                 ('time',pa.table({'t':pa.array([dt.time(0,0),dt.time(23,59,59,999999),None],pa.time64('us'))})),
                 ('dur',pa.table({'t':pa.array([dt.timedelta(days=-1,microseconds=1),None],pa.duration('us'))})),
                 ('f16',pa.table({'x':pa.array([1.5,float('nan'),None],pa.float16())})),
                 ('u64',pa.table({'x':pa.array([2**64-1,0,None],pa.uint64())})),
                 ('largestr_nul',pa.table({'x':pa.array(['a\x00b','',None])})),
                 ('dict',pa.table({'x':pa.array(['a','b',None,'a']).dictionary_encode()})),
                 ('list',pa.table({'x':pa.array([[1,None],[],None])})),
                 ('negzero',pa.table({'x':pa.array([-0.0,0.0,float('nan'),float('inf')])})),
                 ]:
    b=rt_pa(tbl); ref=tbl.to_pydict()
    outs={}
    for rd,f in [('pyarrow',lambda b:pq.read_table(b).to_pydict()),
                 ('polars',lambda b:pl.read_parquet(b).to_dict(as_series=False)),
                 ('duckdb',lambda b:{k:v for k,v in zip(tbl.column_names,zip(*con.execute("select * from read_parquet(?)",[b.name]).fetchall()))} if False else None),
                 ('pandas',lambda b:pd.read_parquet(b).astype(object).where(lambda d:d.notna(),None).to_dict('list'))]:
        try:
            b.seek(0); o=f(b)
            if o is not None: outs[rd]=o
        except Exception as e: outs[rd]='ERR '+type(e).__name__+': '+str(e)[:80]
    # duckdb needs a file
    open('/tmp/scan/rt.parquet','wb').write(b.getvalue())
    try:
        r=con.execute("select * from read_parquet('/tmp/scan/rt.parquet')").fetchall()
        outs['duckdb']={tbl.column_names[0]:[x[0] for x in r]}
    except Exception as e: outs['duckdb']='ERR '+str(e)[:80]
    def nrm(o):
        if isinstance(o,str): return o
        v=list(o.values())[0]
        return [ (None if (x is None or (isinstance(x,float) and math.isnan(x) and False)) else x) for x in v]
    refv=nrm(ref)
    for k,o in outs.items():
        n=nrm(o)
        if str(n)!=str(refv): print(f"RT_DIFF {name} reader={k}\n  ref={str(refv)[:160]}\n  got={str(n)[:160]}")
# duckdb writer -> others
con.execute("copy (select * from (values (timestamp '0001-01-01 00:00:00'),(timestamp '2262-04-12 00:00:00'),(timestamp '9999-12-31 23:59:59.999999'),(NULL)) t(t)) to '/tmp/scan/d.parquet'")
print('duck->pyarrow',pq.read_table('/tmp/scan/d.parquet').to_pydict())
print('duck->polars',pl.read_parquet('/tmp/scan/d.parquet').to_dict(as_series=False))
print('duck->pandas',pd.read_parquet('/tmp/scan/d.parquet')['t'].tolist(), pd.read_parquet('/tmp/scan/d.parquet').dtypes.tolist())
pl.DataFrame({'t':vals_ts}).write_parquet('/tmp/scan/p.parquet')
print('polars->duck',con.execute("select * from read_parquet('/tmp/scan/p.parquet')").fetchall())
print('polars->pandas',pd.read_parquet('/tmp/scan/p.parquet')['t'].tolist())
pd.DataFrame({'t':pd.Series(vals_ts[2:5]+[None],dtype='datetime64[us]')}).to_parquet('/tmp/scan/pd.parquet')
print('pandas->duck',con.execute("select * from read_parquet('/tmp/scan/pd.parquet')").fetchall())
print('pandas->polars',pl.read_parquet('/tmp/scan/pd.parquet')['t'].to_list())
