import random, duckdb, math, decimal, datetime as dt, sys
from pyspark.sql import SparkSession
spark=SparkSession.builder.master('local[2]').config('spark.ui.enabled','false').config('spark.sql.shuffle.partitions','2').config('spark.sql.ansi.enabled','false').config('spark.sql.session.timeZone','UTC').getOrCreate()
spark.sparkContext.setLogLevel('ERROR')
random.seed(5)
con=duckdb.connect()
def norm(x):
    if x is None: return None
    if isinstance(x,float):
        if math.isnan(x): return 'nan'
        if math.isinf(x): return 'inf' if x>0 else '-inf'
        return round(x,6)
    if isinstance(x,decimal.Decimal): return round(float(x),6)
    if isinstance(x,(dt.date,dt.datetime)): return str(x).replace('T',' ')
    return x
def setup(rows,ddl_spark,ddl_duck):
    spark.createDataFrame(rows,ddl_spark).createOrReplaceTempView('t')
    con.execute('drop table if exists t'); con.execute(f'create table t({ddl_duck})')
    ph=','.join('?'*len(rows[0]))
    con.executemany(f'insert into t values({ph})',rows)
res=[]
def cmp(label,se,de,q=''):
    try: a=[(r[0],norm(r[1])) for r in spark.sql(f'select id,{se} from t {q} order by id').collect()]
    except Exception as e: res.append((label,'spark-err',str(e)[:80]));return
    try: b=[(r[0],norm(r[1])) for r in con.execute(f'select id,{de} from t {q} order by id').fetchall()]
    except Exception as e: res.append((label,'duck-err',str(e)[:80]));return
    bad=[(x,y) for x,y in zip(a,b) if x!=y]
    if bad: res.append((label,len(bad),len(a),bad[:2]))
# numeric
nums=[None,0,1,-1,0.5,1.5,2.5,-0.5,-1.5,-2.5,0.125,0.375,1e10,-1e10,123456.789,1e-5,float('nan'),float('inf'),-float('inf'),0.1+0.2,1e15+0.5,2**53,9.99,0.285,1.005,2.675]
rows=[(i,None if v is None else float(v)) for i,v in enumerate(nums)]
setup(rows,'id int, v double','id int, v double')
for e in ['round(v)','round(v,1)','round(v,2)','round(v,-1)','floor(v)','ceil(v)','abs(v)','sqrt(abs(v))','v % 2','pmod(v,3)' ,'sign(v)','cast(v as int)','cast(v as bigint)','cast(v as string)','cast(v as decimal(10,2))','cast(v as decimal(5,0))','exp(v)','ln(v)','log10(v)','power(v,2)','v/0','greatest(v,1)','least(v,1)','v=v','v<1','cast(v as boolean)','cast(v as float)','bround(v)' ]:
    de={'pmod(v,3)':'((v%3)+3)%3','bround(v)':'round_even(v,0)','floor(v)':'floor(v)','ceil(v)':'ceil(v)','cast(v as string)':'cast(v as varchar)','cast(v as int)':'try_cast(v as int)','cast(v as bigint)':'try_cast(v as bigint)','cast(v as decimal(10,2))':'try_cast(v as decimal(10,2))','cast(v as decimal(5,0))':'try_cast(v as decimal(5,0))','ln(v)':'ln(v)','v/0':'v/0','cast(v as boolean)':'try_cast(v as boolean)'}.get(e,e)
    cmp('num:'+e,e,de)
# strings
strs=[None,'','a','Ab C','  pad ','ß','İstanbul','éÉ','abc123','12','-5','1e3','0x10',' 7 ','3.9','true','TRUE','t','yes','2024-02-30','2024-01-05','12:30','a,b,,c','x'*5,'日本語','a\tb','%_']
rows=[(i,v) for i,v in enumerate(strs)]
setup(rows,'id int, s string','id int, s varchar')
S=[('length(s)','length(s)'),('upper(s)','upper(s)'),('lower(s)','lower(s)'),('trim(s)','trim(s)'),('ltrim(s)','ltrim(s)'),('reverse(s)','reverse(s)'),('substr(s,2,2)','substr(s,2,2)'),('substr(s,0,2)','substr(s,0,2)'),('substr(s,-2)','substr(s,-2)'),('substring(s,-3,2)','substring(s,-3,2)'),('instr(s,"b")',"instr(s,'b')"),('replace(s,"a","")',"replace(s,'a','')"),('lpad(s,6,"*")',"lpad(s,6,'*')"),('rpad(s,3,"*")',"rpad(s,3,'*')"),('lpad(s,0,"*")',"lpad(s,0,'*')"),('repeat(s,2)','repeat(s,2)'),('concat(s,"x")',"concat(s,'x')"),('concat_ws("-",s,"x")',"concat_ws('-',s,'x')"),('s like "%\\_"',"s like '%\\_'"),('s like "a%"',"s like 'a%'"),('left(s,2)','left(s,2)'),('right(s,2)','right(s,2)'),('split(s,",")[2]',"string_split(s,',')[3]"),('size(split(s,","))',"len(string_split(s,','))"),('initcap(s)','initcap(s)') ,('cast(s as int)','try_cast(s as int)'),('cast(s as double)','try_cast(s as double)'),('cast(s as boolean)','try_cast(s as boolean)'),('cast(s as date)','try_cast(s as date)'),('cast(s as decimal(5,1))','try_cast(s as decimal(5,1))'),('regexp_replace(s,"[a-c]","_")',"regexp_replace(s,'[a-c]','_','g')"),('regexp_extract(s,"(\\\\d+)",1)',"regexp_extract(s,'(\\d+)',1)"),('s rlike "^a"',"regexp_matches(s,'^a')"),('ascii(s)','ascii(s)'),('translate(s,"ab","xy")',"translate(s,'ab','xy')"),('locate("b",s)',"instr(s,'b')"),('overlay(s placing "Z" from 2)',"overlay(s placing 'Z' from 2)"),('s<"b"','s<\'b\''),('coalesce(s,"-")',"coalesce(s,'-')"),('nullif(s,"")',"nullif(s,'')"),('length(trim(s))','length(trim(s))'),('s=""',"s=''")]
for a,b in S:
    cmp('str:'+a,a.replace('"',"'"),b)
# dates
ds=[None,dt.date(2024,2,29),dt.date(2023,12,31),dt.date(2024,1,1),dt.date(1999,12,31),dt.date(2000,3,31),dt.date(1970,1,1),dt.date(1900,2,28),dt.date(1582,10,4),dt.date(2100,1,31),dt.date(1,1,1),dt.date(9999,12,31),dt.date(2021,1,3),dt.date(2020,12,31)]
rows=[(i,v) for i,v in enumerate(ds)]
setup(rows,'id int, d date','id int, d date')
D=[('year(d)','year(d)'),('month(d)','month(d)'),('dayofweek(d)','dayofweek(d)+1' ),('weekofyear(d)','weekofyear(d)'),('dayofyear(d)','dayofyear(d)'),('quarter(d)','quarter(d)'),('last_day(d)','last_day(d)'),('date_add(d,30)','d+30'),('date_sub(d,400)','d-400'),('add_months(d,1)','d+to_months(1)'),('add_months(d,-12)','d+to_months(-12)'),('trunc(d,"MM")',"date_trunc('month',d)::date"),('trunc(d,"YEAR")',"date_trunc('year',d)::date"),('date_trunc("week",d)',"date_trunc('week',d)"),('date_trunc("quarter",d)',"date_trunc('quarter',d)"),('datediff(d,date"2000-01-01")',"datediff('day',date '2000-01-01',d)"),('months_between(d,date"2000-01-31")',"NULL"),('date_format(d,"yyyy-MM-dd")',"strftime(d,'%Y-%m-%d')"),('date_format(d,"E")',"strftime(d,'%a')"),('date_format(d,"u")',"isodow(d)"),('next_day(d,"Mon")',"NULL"),('unix_date(d)',"epoch(d::timestamp)//86400"),('cast(d as string)','cast(d as varchar)'),('cast(d as timestamp)','cast(d as timestamp)'),('d>date"2000-01-01"',"d>date '2000-01-01'")]
for a,b in D:
    if b=='NULL': continue
    cmp('date:'+a,a.replace('"',"'"),b)
# int ops
iv=[None,0,1,-1,7,-7,2147483647,-2147483648,100]
rows=[(i,v) for i,v in enumerate(iv)]
setup(rows,'id int, n int','id int, n int')
for a,b in [('n/2','n/2'),('n div 2','n//2'),('n%3','n%3'),('pmod(n,3)','((n%3)+3)%3'),('cast(n as tinyint)','try_cast(n as tinyint)'),('cast(n as smallint)','try_cast(n as smallint)'),('n+1','n::bigint+1'),('n*n','n::bigint*n'),('-n','-(n::bigint)'),('abs(n)','abs(n::bigint)'),('n/0','n/0'),('n%0','n%0'),('cast(n as double)/3','cast(n as double)/3'),('cast(n as string)','cast(n as varchar)'),('n<=>null','n is not distinct from null'),('n&3','n&3'),('n<<2','(n::bigint<<2)::int'),('shiftright(n,1)','n>>1'),('bit_count(n)','bit_count(n)'),('factorial(n%10)','NULL')]:
    if b=='NULL': continue
    cmp('int:'+a,a,b)
print(len(res));
for r in res: print(r)
