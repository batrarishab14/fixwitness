import pandas as pd, polars as pl, duckdb, random, datetime as dt, warnings, calendar
from zoneinfo import ZoneInfo
warnings.filterwarnings("ignore")
random.seed(7)
con=duckdb.connect(); con.execute("install icu" if False else "select 1"); 
try: con.execute("load icu")
except Exception as e: print('icu',e)
zones=['America/New_York','Europe/London','Australia/Lord_Howe','Asia/Kolkata','Pacific/Apia','America/Sao_Paulo','Africa/Casablanca','Europe/Dublin','America/St_Johns','Asia/Tehran']
def rnd():
    y=random.choice([1901,1970,1999,2000,2024,2038,2100]); 
    return dt.datetime(y,random.randint(1,12),random.randint(1,28),random.randint(0,23),random.choice([0,30,59]),random.randint(0,59))
naive=[rnd() for _ in range(400)]
def chk(name,ref,got,n=3):
    bad=[(a,b,c) for a,b,c in zip(naive,ref,got) if b!=c]
    if bad: print(f"DIFF {name} n={len(bad)} e.g. {bad[:n]}")
for z in zones:
    tz=ZoneInfo(z)
    # naive local -> aware (nonexistent/ambiguous fold=0 earlier, python: fold=0 uses first)
    ref_utc=[x.replace(tzinfo=tz).astimezone(dt.timezone.utc).replace(tzinfo=None) for x in naive]
    # pandas: tz_localize ambiguous=True? default raises; use ambiguous infer not possible -> skip ambiguous by filtering
    ok=[]; 
    for x in naive:
        a=x.replace(tzinfo=tz,fold=0).utcoffset(); b=x.replace(tzinfo=tz,fold=1).utcoffset()
        rt=x.replace(tzinfo=tz).astimezone(dt.timezone.utc).astimezone(tz).replace(tzinfo=None)
        ok.append(a==b and rt==x)
    idx=[i for i,k in enumerate(ok) if k]
    nv=[naive[i] for i in idx]; rv=[ref_utc[i] for i in idx]
    # pandas
    p=pd.Series(nv,dtype='datetime64[us]').dt.tz_localize(z).dt.tz_convert('UTC').dt.tz_localize(None).tolist()
    pl_=pl.Series(nv).dt.replace_time_zone(z).dt.convert_time_zone('UTC').dt.replace_time_zone(None).to_list()
    con.execute(f"set timezone='{z}'")
    d=[r[0] for r in con.execute("select (t::timestamp at time zone ?)  at time zone 'UTC' from (select unnest(?) t)",[z,nv]).fetchall()] if False else None
    # duckdb: timestamp -> timestamptz interprets in session tz
    con.execute("create or replace table tt(t timestamp)"); con.executemany("insert into tt values(?)",[(x,) for x in nv])
    con.execute("set timezone='UTC'")
    d=[r[0] for r in con.execute(f"select (timezone('{z}', t)) at time zone 'UTC' from tt").fetchall()]
    for lab,g in [('pandas',p),('polars',pl_),('duck',d)]:
        bad=[(a,b,c) for a,b,c in zip(nv,rv,g) if b!=(c.replace(tzinfo=None) if c is not None else None)]
        if bad: print(f"DIFF localize->utc {z} {lab} n={len(bad)} e.g. {bad[:2]}")
    # aware utc -> local fields: weekday, iso week, hour, floor to day, to month
    utc=[x.replace(tzinfo=dt.timezone.utc) for x in naive]
    loc=[u.astimezone(tz) for u in utc]
    ps=pd.Series(naive,dtype='datetime64[us]').dt.tz_localize('UTC').dt.tz_convert(z)
    pls=pl.Series(naive).dt.replace_time_zone('UTC').dt.convert_time_zone(z)
    con.execute("create or replace table ta as select t::timestamp t from tt where false")
    con.execute("delete from ta"); con.executemany("insert into ta values(?)",[(x,) for x in naive])
    con.execute(f"set timezone='{z}'")
    q=lambda e:[r[0] for r in con.execute(f"select {e} from (select (timezone('UTC',t)) ts from ta)").fetchall()]
    for nm,ref,pv,plv,dq in [
      ('hour',[l.hour for l in loc],ps.dt.hour.tolist(),pls.dt.hour().to_list(),"hour(ts)"),
      ('weekday',[l.weekday() for l in loc],ps.dt.weekday.tolist(),pls.dt.weekday().to_list(),"(isodow(ts)-1)"),
      ('isoweek',[l.isocalendar()[1] for l in loc],ps.dt.isocalendar().week.tolist(),pls.dt.week().to_list(),"week(ts)"),
      ('isoyear',[l.isocalendar()[0] for l in loc],ps.dt.isocalendar().year.tolist(),pls.dt.iso_year().to_list(),"isoyear(ts)"),
      ('dayofyear',[l.timetuple().tm_yday for l in loc],ps.dt.dayofyear.tolist(),pls.dt.ordinal_day().to_list(),"dayofyear(ts)"),
      ('floor_day_utcoff',[l.replace(hour=0,minute=0,second=0).utcoffset().total_seconds() if l.replace(hour=0,minute=0,second=0).astimezone(dt.timezone.utc).astimezone(tz).hour==0 else None for l in loc],None,None,None),
      ('offset',[l.utcoffset().total_seconds() for l in loc],[x.utcoffset().total_seconds() for x in ps],[x.utcoffset().total_seconds() for x in pls],None),
      ('date_trunc_day',[l.replace(hour=0,minute=0,second=0,tzinfo=None) for l in loc],ps.dt.floor('D').dt.tz_localize(None).tolist() if False else None,pls.dt.truncate('1d').dt.replace_time_zone(None).to_list(),"date_trunc('day',ts)"),
      ]:
        cand={'pandas':pv,'polars':plv}
        if dq: 
            try: 
                dd=q(dq); cand['duck']=[ (x.replace(tzinfo=None) if hasattr(x,'replace') and nm=='date_trunc_day' else x) for x in dd]
            except Exception as e: print('ERR',nm,str(e)[:80])
        for lab,g in cand.items():
            if g is None: continue
            g=[None if (v is None or v is pd.NaT) else v for v in g]
            bad=[(naive[i],ref[i],g[i]) for i in range(len(ref)) if ref[i] is not None and ref[i]!=g[i] and not (nm=='date_trunc_day' and False)]
            if bad: print(f"DIFF {nm} {z} {lab} n={len(bad)} e.g. {bad[:2]}")
