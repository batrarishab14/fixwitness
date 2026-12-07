import sqlglot, duckdb, random, itertools, math
random.seed(11)
con=duckdb.connect()
con.execute("create table t as select * from (values (1,'abc',1.5,date '2020-02-29',timestamp '2020-03-01 12:34:56'),(2,'',-2.5,date '2021-12-31',timestamp '2021-12-31 23:59:59'),(null,null,null,null,null),(-7,'Hello World',0.0,date '2000-01-01',timestamp '2000-01-01 00:00:00'),(10,' x ',1e10,date '1999-12-31',timestamp '1999-12-31 23:59:59.999')) v(i,s,f,d,ts)")
exprs=["i/2","i%3","i//3","abs(i)","round(f)","round(f,1)","ceil(f)","floor(f)","sign(f)","power(i,2)","sqrt(abs(f))","ln(abs(f)+1)","length(s)","upper(s)","lower(s)","trim(s)","ltrim(s)","rtrim(s)","reverse(s)","substr(s,2)","substr(s,2,2)","substr(s,-2)","substr(s,0,2)","left(s,2)","right(s,2)","s||'x'","concat(s,'x')","concat_ws('-',s,'x')","replace(s,'l','L')","strpos(s,'l')","position('l' in s)","starts_with(s,'a')","contains(s,'o')","lpad(s,5,'*')","rpad(s,5,'*')","repeat(s,2)","split_part(s,' ',1)","regexp_replace(s,'l','L')","regexp_matches(s,'l+')","coalesce(i,0)","nullif(i,1)","greatest(i,0)","least(i,0)","ifnull(i,3)","i is distinct from 1","cast(i as varchar)","cast(f as int)","cast(s as int)","try_cast(s as int)","cast(f as varchar)","year(d)","month(d)","day(d)","dayofweek(d)","dayofyear(d)","week(d)","quarter(d)","last_day(d)","date_trunc('month',d)","date_trunc('week',ts)","date_add(d,interval 1 month)","d+interval 1 month","d+1","ts+interval 1 day","date_diff('month',d,date '2021-01-01')","date_diff('day',d,date '2021-01-01')","datediff('week',d,date '2021-01-01')","strftime(ts,'%Y-%m-%d')","extract(hour from ts)","epoch(ts)","hour(ts)","minute(ts)","cast(ts as date)","i between 0 and 5","case when i>1 then 'a' when i<0 then 'b' end","i in (1,2)","i not in (1,null)","s like 'a%'","s ilike 'H%'","s not like '%o%'","bool_or(i>1) over ()","sum(i) over (order by i)","row_number() over (order by s)","lag(i) over (order by i)","first_value(s) over (order by i desc)","ntile(2) over (order by i)","rank() over (order by f)","percent_rank() over (order by i)"]
dialects=["postgres","mysql","bigquery","snowflake","tsql","spark","sqlite","oracle","redshift","clickhouse","trino","presto"]
def run(sql):
    try: return ("ok",sorted(map(repr,con.execute(sql).fetchall())) if False else con.execute(sql).fetchall())
    except Exception as e: return ("err",type(e).__name__)
res={}
for e in exprs:
    q=f"select {e} as x from t order by i nulls last, s nulls last" if "over" not in e else f"select {e} as x from t order by 1 nulls last"
    base=run(q)
    if base[0]=="err": print("BASE ERR",e,base); continue
    for d in dialects:
        try:
            out=sqlglot.transpile(q,read="duckdb",write=d)[0]
            back=sqlglot.transpile(out,read=d,write="duckdb")[0]
        except Exception as ex:
            res.setdefault("transpile_err",[]).append((e,d,str(ex)[:60])); continue
        r=run(back)
        if r!=base: res.setdefault(d,[]).append((e,out,back,base[1][:5] if base[0]=="ok" else base,r[1][:5] if r[0]=="ok" else r))
for d,v in res.items():
    print("==",d,len(v))
    for x in v[:60]: print("  ",x[0],"|",x[1] if len(x)>2 else x,"|",x[2] if len(x)>2 else "")
