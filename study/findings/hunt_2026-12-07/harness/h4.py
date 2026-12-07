import duckdb, polars as pl, pandas as pd, pyarrow as pa, pyarrow.compute as pc, datetime as dt, warnings, random, sys
from dateutil.relativedelta import relativedelta
warnings.filterwarnings("ignore")
random.seed(2)
con=duckdb.connect()
# month-add semantic oracle: dateutil clamps day to end of month
ds=[dt.date(random.choice([1900,1969,1970,2000,2024,2099,2100,2400]),random.randint(1,12),random.randint(1,31) if False else 1)+dt.timedelta(days=random.randint(0,30)) for _ in range(3000)]
ms=[random.choice([1,-1,12,-12,13,-13,25,-100,6000]) for _ in ds]
exp=[d+relativedelta(months=m) for d,m in zip(ds,ms)]
def rep(name,got):
    bad=[(d,m,g,e) for d,m,g,e in zip(ds,ms,got,exp) if g!=e]
    print(name,len(bad),"/",len(ds),bad[:3])
con.register("t",pd.DataFrame({"d":ds,"m":ms}))
rep("duckdb date+interval",[r[0] for r in con.execute("select d + to_months(m) from t").fetchall()])
rep("duckdb date_add",[r[0] for r in con.execute("select date_add(d, to_months(m)) from t").fetchall()])
df=pl.DataFrame({"d":ds,"m":ms})
try: rep("polars offset_by",[pl.Series([d]).dt.offset_by(f"{m}mo")[0] for d,m in zip(ds[:500],ms[:500])] + exp[500:] ) 
except Exception as e: print("polars err",e)
# date truncation & weeks vs python isocalendar
tsl=[dt.datetime(1900,1,1)+dt.timedelta(seconds=random.randint(0,4_000_000_000), microseconds=random.randint(0,999999)) for _ in range(5000)]
con.register("ts",pd.DataFrame({"t":tsl}))
def cmp(name,got,exp):
    bad=[(t,g,e) for t,g,e in zip(tsl,got,exp) if g!=e]
    print(name,len(bad),"/",len(tsl),bad[:3])
cmp("duck isoweek",[r[0] for r in con.execute("select weekofyear(t) from ts").fetchall()],[t.isocalendar()[1] for t in tsl])
cmp("duck isoyear",[r[0] for r in con.execute("select isoyear(t) from ts").fetchall()],[t.isocalendar()[0] for t in tsl])
cmp("duck dow",[r[0] for r in con.execute("select dayofweek(t) from ts").fetchall()],[(t.weekday()+1)%7 for t in tsl])
cmp("duck doy",[r[0] for r in con.execute("select dayofyear(t) from ts").fetchall()],[t.timetuple().tm_yday for t in tsl])
s=pl.Series(tsl)
cmp("polars isoweek",s.dt.week().to_list(),[t.isocalendar()[1] for t in tsl])
cmp("polars iso_year",s.dt.iso_year().to_list(),[t.isocalendar()[0] for t in tsl])
cmp("polars weekday",s.dt.weekday().to_list(),[t.isoweekday() for t in tsl])
cmp("polars ordinal",s.dt.ordinal_day().to_list(),[t.timetuple().tm_yday for t in tsl])
cmp("polars quarter",s.dt.quarter().to_list(),[(t.month-1)//3+1 for t in tsl])
cmp("polars us",s.dt.microsecond().to_list(),[t.microsecond for t in tsl])
p=pd.Series(tsl)
cmp("pandas isoweek",p.dt.isocalendar().week.tolist(),[t.isocalendar()[1] for t in tsl])
cmp("pandas dow",p.dt.dayofweek.tolist(),[t.weekday() for t in tsl])
cmp("pandas doy",p.dt.dayofyear.tolist(),[t.timetuple().tm_yday for t in tsl])
a=pa.array(tsl,type=pa.timestamp("us"))
cmp("arrow iso_week",pc.iso_week(a).to_pylist(),[t.isocalendar()[1] for t in tsl])
cmp("arrow iso_year",pc.iso_year(a).to_pylist(),[t.isocalendar()[0] for t in tsl])
cmp("arrow day_of_year",pc.day_of_year(a).to_pylist(),[t.timetuple().tm_yday for t in tsl])
cmp("arrow week default",pc.week(a).to_pylist(),[t.isocalendar()[1] for t in tsl])
cmp("arrow us",pc.microsecond(a).to_pylist(),[t.microsecond for t in tsl])
cmp("arrow floor_week",[x.replace(tzinfo=None) for x in pc.floor_temporal(a,unit="week").to_pylist()],[ (t-dt.timedelta(days=t.weekday())).replace(hour=0,minute=0,second=0,microsecond=0) for t in tsl])
cmp("polars truncate week",s.dt.truncate("1w").to_list(),[ (t-dt.timedelta(days=t.weekday())).replace(hour=0,minute=0,second=0,microsecond=0) for t in tsl])
cmp("duck date_trunc week",[r[0] for r in con.execute("select date_trunc('week',t) from ts").fetchall()],[ (t-dt.timedelta(days=t.weekday())).replace(hour=0,minute=0,second=0,microsecond=0) for t in tsl])
cmp("pandas floor W",p.dt.to_period("W").dt.start_time.tolist(),[ (t-dt.timedelta(days=t.weekday())).replace(hour=0,minute=0,second=0,microsecond=0) for t in tsl])
cmp("strftime duck",[r[0] for r in con.execute("select strftime(t,'%Y-%m-%d %H:%M:%S.%f') from ts").fetchall()],[t.strftime("%Y-%m-%d %H:%M:%S.%f") for t in tsl])
cmp("strftime polars",s.dt.to_string("%Y-%m-%d %H:%M:%S.%6f").to_list(),[t.strftime("%Y-%m-%d %H:%M:%S.%f") for t in tsl])
cmp("strftime %j %U %W polars",s.dt.to_string("%j %U %W %u %w").to_list(),[t.strftime("%j %U %W %u %w") for t in tsl])
cmp("strftime %j %U %W duck",[r[0] for r in con.execute("select strftime(t,'%j %U %W %u %w') from ts").fetchall()],[t.strftime("%j %U %W %u %w") for t in tsl])
cmp("strftime %j %U %W pandas",p.dt.strftime("%j %U %W %u %w").tolist(),[t.strftime("%j %U %W %u %w") for t in tsl])
cmp("strftime %j %U %W arrow",pc.strftime(a,"%j %U %W %u %w").to_pylist(),[t.strftime("%j %U %W %u %w") for t in tsl])
cmp("strftime %G-%V arrow",pc.strftime(a,"%G-%V").to_pylist(),[t.strftime("%G-%V") for t in tsl])
cmp("strftime %G-%V polars",s.dt.to_string("%G-%V").to_list(),[t.strftime("%G-%V") for t in tsl])
cmp("strftime %G-%V duck",[r[0] for r in con.execute("select strftime(t,'%G-%V') from ts").fetchall()],[t.strftime("%G-%V") for t in tsl])
cmp("strftime %G-%V pandas",p.dt.strftime("%G-%V").tolist(),[t.strftime("%G-%V") for t in tsl])
cmp("strftime %y %b %a %p %I polars",s.dt.to_string("%y %b %a %p %I").to_list(),[t.strftime("%y %b %a %p %I") for t in tsl])
cmp("strftime %y %b %a %p %I duck",[r[0] for r in con.execute("select strftime(t,'%y %b %a %p %I') from ts").fetchall()],[t.strftime("%y %b %a %p %I") for t in tsl])
cmp("strftime %y %b %a %p %I arrow",pc.strftime(a,"%y %b %a %p %I").to_pylist(),[t.strftime("%y %b %a %p %I") for t in tsl])
