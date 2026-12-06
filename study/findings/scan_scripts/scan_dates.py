import random, datetime as dt, calendar
import pandas as pd, polars as pl, duckdb
from collections import Counter
random.seed(2)
out=[]
def rec(*a): out.append(a)
dates=[]
for _ in range(4000):
    y=random.choice([1,100,1582,1600,1900,1969,1970,2000,2024,2100,2400,9990]+[random.randint(5,9990)])
    m=random.randint(1,12);d=random.randint(1,calendar.monthrange(y,m)[1] if y>=1 else 28)
    dates.append(dt.date(y,m,d))
df=pl.DataFrame({'d':dates})
con=duckdb.connect()
pdf=pd.DataFrame({'d':pd.Series(dates,dtype='date32[pyarrow]')})
def cmp(name,dk,plr,py):
    for i,d in enumerate(dates):
        a,b,c=dk[i],plr[i],py[i]
        if len({str(float(a)) if isinstance(a,(int,float)) else str(a) for a in (a,b,c)})>1: rec(name,d,a,b,c)
def dkq(expr):
    return [r[0] for r in con.execute(f"select {expr} from df").fetchall()]
import itertools
# weekday (python isoweekday)
cmp('isodow',dkq('isodow(d)'),df.select(pl.col('d').dt.weekday())['d'].to_list(),[d.isoweekday() for d in dates])
cmp('isoweek',dkq('weekofyear(d)'),df.select(pl.col('d').dt.week())['d'].to_list(),[d.isocalendar()[1] for d in dates])
cmp('isoyear',dkq('isoyear(d)'),df.select(pl.col('d').dt.iso_year())['d'].to_list(),[d.isocalendar()[0] for d in dates])
cmp('doy',dkq('dayofyear(d)'),df.select(pl.col('d').dt.ordinal_day())['d'].to_list(),[d.timetuple().tm_yday for d in dates])
cmp('quarter',dkq('quarter(d)'),df.select(pl.col('d').dt.quarter())['d'].to_list(),[(d.month-1)//3+1 for d in dates])
cmp('epoch_days',dkq("epoch(d::timestamp)//86400"),df.select(pl.col('d').cast(pl.Int32))['d'].to_list(),[(d-dt.date(1970,1,1)).days for d in dates])
def addm(d,n):
    t=d.year*12+d.month-1+n;y,m=divmod(t,12);m+=1
    if not 1<=y<=9999: return None
    return dt.date(y,m,min(d.day,calendar.monthrange(y,m)[1]))
for n in [1,-1,12,13,-13,1200]:
    py=[addm(d,n) for d in dates]
    dk=dkq(f"d + to_months({n})")
    dk=[x.date() if x is not None and hasattr(x,'date') else x for x in dk] if True else dk
    try: p=df.select(pl.col('d').dt.offset_by(f'{n}mo')['d'] if False else pl.col('d').dt.offset_by(f'{n}mo'))['d'].to_list()
    except Exception as e: p=[repr(e)[:30]]*len(dates)
    pdv=[(pd.Timestamp(d)+pd.DateOffset(months=n)).date() if 1678<d.year<2260 else py[i] for i,d in enumerate(dates)]
    cmp(f'addmonth{n}',dk,p,py)
    cmp(f'pd-addmonth{n}',py,py,pdv)
# truncation
for unit,f in [('month',lambda d:d.replace(day=1)),('year',lambda d:d.replace(month=1,day=1)),('quarter',lambda d:d.replace(month=3*((d.month-1)//3)+1,day=1)),('week',lambda d:d-dt.timedelta(days=d.weekday()))]:
    dk=[x.date() for x in dkq(f"date_trunc('{unit}',d)")]
    pu={'month':'1mo','year':'1y','quarter':'1q','week':'1w'}[unit]
    p=df.select(pl.col('d').dt.truncate(pu))['d'].to_list()
    cmp('trunc-'+unit,dk,p,[f(d) for d in dates])
# strftime / epoch / datediff
for fmt in ['%Y-%m-%d','%j','%U','%W','%a %b','%y','%G-%V','%u','%w']:
    py=[d.strftime(fmt).zfill(0) for d in dates if True]; py=[x if '%Y' not in fmt and '%G' not in fmt else x for x in py]
    dk=dkq(f"strftime(d,'{fmt}')")
    p=df.select(pl.col('d').dt.to_string(fmt))['d'].to_list()
    cmp('strf'+fmt,dk,p,py)
# datediff month
pairs=[(random.choice(dates),random.choice(dates)) for _ in range(3000)]
pr=pl.DataFrame({'a':[x for x,_ in pairs],'b':[y for _,y in pairs]})
dd=[r[0] for r in con.execute("select datediff('month',a,b) from pr").fetchall()]
dsub=[r[0] for r in con.execute("select date_sub('month',a,b) from pr").fetchall()]
py=[(b.year-a.year)*12+b.month-a.month for a,b in pairs]
for i,(a,b) in enumerate(pairs):
    if dd[i]!=py[i]: rec('datediff-month',a,b,dd[i],py[i])
    # date_sub month: full months
    full=py[i]
    if full>0 and b.day<a.day and b.day<calendar.monthrange(b.year,b.month)[1]: full-=1
    if full<0 and b.day>a.day and a.day<calendar.monthrange(a.year,a.month)[1]: full+=1
    if dsub[i]!=full: rec('datesub-month',a,b,dsub[i],full)
print(Counter(o[0] for o in out))
c=Counter()
for o in out:
    c[o[0]]+=1
    if c[o[0]]<=2: print(o)
