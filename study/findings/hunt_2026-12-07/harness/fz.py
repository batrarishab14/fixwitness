import sys, itertools, pyarrow as pa, pyarrow.compute as pc, signal, resource, json
resource.setrlimit(resource.RLIMIT_AS,(3*2**30,3*2**30))
str_a=pa.array(["","a","héllo","ab,cd,,e",None,"  x  ","😀😀"])
cases={}
def add(name,f): cases[name]=f
pats=["","a","^","$","(?:)","\\b",".*","x*","[a-z]*",".?","(a|)"]
for p in pats:
    for fn in ["replace_substring","replace_substring_regex","count_substring","count_substring_regex","find_substring","find_substring_regex","split_pattern","split_pattern_regex","starts_with","ends_with","match_substring","match_substring_regex","extract_regex","index_in"]:
        pass
def mk(fn,p,kw):
    def f():
        a=str_a
        func=getattr(pc,fn)
        if fn=="extract_regex": return func(a,p).to_pylist()
        if fn in("replace_substring","replace_substring_regex"): return func(a,p,"-",**kw).to_pylist()
        return func(a,p,**kw).to_pylist()
    return f
for p in pats:
    for fn in ["replace_substring","replace_substring_regex","count_substring","count_substring_regex","find_substring","find_substring_regex","split_pattern","split_pattern_regex","starts_with","ends_with","match_substring","match_substring_regex","extract_regex"]:
        for ic in (False,True):
            kw={"ignore_case":ic} if fn not in("replace_substring","replace_substring_regex","split_pattern","split_pattern_regex","extract_regex") else {}
            if fn.startswith("replace") and ic: continue
            if fn.startswith("split") and ic: continue
            if fn=="extract_regex" and ic: continue
            add(f"{fn}({p!r},{kw})",mk(fn,p,kw))
for fn in ["utf8_center","utf8_lpad","utf8_rpad"]:
    for w in [-1,0,3,10**9,2**40]:
        for pad in ["", " ","ab","😀"]:
            add(f"{fn}(width={w},pad={pad!r})",(lambda fn,w,pad:(lambda:getattr(pc,fn)(str_a,w,pad).to_pylist()))(fn,w,pad))
for st in [-5,0,1,2**62,-2**62]:
    for sp in [None,1,-1,2,0]:
        for ln in [None,0,-1,3,2**62]:
            add(f"utf8_slice_codeunits({st},{sp},{ln})",(lambda st,sp,ln:(lambda:pc.utf8_slice_codeunits(str_a,st,stop=sp,step=ln if ln else 1).to_pylist()))(st,sp,ln))
for n in [-1,0,1,2**31,2**40]:
    add(f"binary_repeat({n})",(lambda n:(lambda:pc.binary_repeat(str_a,n).to_pylist()))(n))
for n in [-1,0,1,2**20]:
    add(f"utf8_trim chars",(lambda:pc.utf8_trim(str_a,"").to_pylist()))
    add(f"utf8_trim chars2",(lambda:pc.utf8_ltrim(str_a,"abé").to_pylist()))
for d in [0,1,-1,3]:
    add(f"round_to_multiple({d})",(lambda d:(lambda:pc.round_to_multiple(pa.array([1.5,2.5,-0.5,1e308]),d).to_pylist()))(d))
for nd in [-400,-1,0,400,2**31-1,-2**31]:
    add(f"round nd={nd}",(lambda nd:(lambda:pc.round(pa.array([1.5,2.5,-0.5,1e308,1e-320,float('nan')]),nd).to_pylist()))(nd))
for mode in ["down","up","towards_zero","towards_infinity","half_down","half_up","half_towards_zero","half_towards_infinity","half_to_even","half_to_odd"]:
    add(f"round mode {mode}",(lambda m:(lambda:pc.round(pa.array([0.5,1.5,2.5,-0.5,-1.5,-2.5,2.675,0.125]),0,round_mode=m).to_pylist()))(mode))
    add(f"round2 mode {mode}",(lambda m:(lambda:pc.round(pa.array([0.5,1.5,2.5,-0.5,-1.5,-2.5,2.675,0.125,0.285,1.005]),2,round_mode=m).to_pylist()))(mode))
for dec in [pa.decimal128(5,2),pa.decimal128(38,0),pa.decimal256(76,10)]:
    add(f"decimal ops {dec}",(lambda dec:(lambda: [pc.divide(pa.array([1,2,3],type=pa.int64()).cast(dec),pa.array([3,7,0],type=pa.int64()).cast(dec)).to_pylist()]))(dec))
add("pow overflow",lambda:pc.power(pa.array([2,3,-2],pa.int64()),pa.array([63,64,-1],pa.int64())).to_pylist())
add("pow checked",lambda:pc.power_checked(pa.array([2,3],pa.int64()),pa.array([63,64],pa.int64())).to_pylist())
add("shift_left",lambda:pc.shift_left(pa.array([1,2],pa.int64()),pa.array([64,-1],pa.int64())).to_pylist())
add("shift_right",lambda:pc.shift_right(pa.array([1,-2],pa.int64()),pa.array([64,-1],pa.int64())).to_pylist())
add("abs int min",lambda:pc.abs(pa.array([-2**63],pa.int64())).to_pylist())
add("neg int min",lambda:pc.negate(pa.array([-2**63],pa.int64())).to_pylist())
add("div int min -1",lambda:pc.divide(pa.array([-2**63],pa.int64()),pa.array([-1],pa.int64())).to_pylist())
add("div int min -1 checked",lambda:pc.divide_checked(pa.array([-2**63],pa.int64()),pa.array([-1],pa.int64())).to_pylist())
add("mod?",lambda:pc.bit_wise_and(pa.array([1],pa.int64()),pa.array([None],pa.int64())).to_pylist())
add("list_slice neg",lambda:pc.list_slice(pa.array([[1,2,3],[],None]),-1,3).to_pylist())
add("list_slice step",lambda:pc.list_slice(pa.array([[1,2,3],[],None]),0,3,2).to_pylist())
add("list_slice neg stop",lambda:pc.list_slice(pa.array([[1,2,3],[],None]),0,-1).to_pylist())
add("list_flatten",lambda:pc.list_flatten(pa.array([[1,[2]],[]],type=pa.list_(pa.null())) if False else pa.array([[1,2],[],None])).to_pylist())
add("sort strings unicode",lambda:pc.sort_indices(pa.array(["\U00010000","￿","a",None,"","A"])).to_pylist())
add("cumsum overflow",lambda:pc.cumulative_sum(pa.array([2**62,2**62,2**62],pa.int64())).to_pylist())
add("cumsum checked",lambda:pc.cumulative_sum_checked(pa.array([2**62,2**62,2**62],pa.int64())).to_pylist())
add("sum overflow",lambda:[pc.sum(pa.array([2**62,2**62,2**62],pa.int64())).as_py()])
add("mean overflow",lambda:[pc.mean(pa.array([2**62,2**62,2**62],pa.int64())).as_py()])
add("mean uint",lambda:[pc.mean(pa.array([2**64-1,2**64-1],pa.uint64())).as_py()])
add("sum uint",lambda:[pc.sum(pa.array([2**64-1,2],pa.uint64())).as_py()])
add("variance int big",lambda:[pc.variance(pa.array([2**62,2**62+1,2**62+2],pa.int64())).as_py()])
add("stddev big float",lambda:[pc.stddev(pa.array([1e154,1e154,1e154+1e139]),ddof=0).as_py()])
add("variance const float",lambda:[pc.variance(pa.array([0.1]*10)).as_py()])
add("variance const float big",lambda:[pc.variance(pa.array([1e8+0.1]*1000)).as_py()])
add("min_max empty",lambda:[pc.min_max(pa.array([],pa.int64())).as_py()])
add("min_max nan",lambda:[pc.min_max(pa.array([float('nan'),1.0])).as_py(),pc.min_max(pa.array([1.0,float('nan')])).as_py(),pc.min_max(pa.array([float('nan')])).as_py()])
add("max nan",lambda:[pc.max(pa.array([float('nan'),1.0])).as_py(),pc.max(pa.array([1.0,float('nan')])).as_py()])
add("approx_median",lambda:[pc.approximate_median(pa.array([1,2,3,4])).as_py()])
add("quantile",lambda:[pc.quantile(pa.array([1,2,3,4]),q=[0,.25,.5,1],interpolation=i).to_pylist() for i in ["linear","lower","higher","nearest","midpoint"]])
add("quantile nan",lambda:[pc.quantile(pa.array([1.0,float('nan'),3.0]),q=[0.5]).to_pylist()])
add("mode ties",lambda:[pc.mode(pa.array([1,1,2,2,3]),n=3).to_pylist()])
add("mode nan",lambda:[pc.mode(pa.array([float('nan'),float('nan'),1.0])).to_pylist()])
add("index_in nan",lambda:pc.index_in(pa.array([float('nan'),0.0,-0.0]),value_set=pa.array([float('nan'),0.0])).to_pylist())
add("is_in -0",lambda:pc.is_in(pa.array([-0.0,0.0]),value_set=pa.array([0.0])).to_pylist())
add("unique -0",lambda:pc.unique(pa.array([0.0,-0.0,float('nan'),float('nan')])).to_pylist())
add("count_distinct",lambda:[pc.count_distinct(pa.array([0.0,-0.0,float('nan'),float('nan'),None])).as_py()])
add("value_counts -0",lambda:pc.value_counts(pa.array([0.0,-0.0])).to_pylist())
add("dictionary_encode -0",lambda:pc.dictionary_encode(pa.array([0.0,-0.0])).to_pylist())
add("equal -0 nan",lambda:pc.equal(pa.array([0.0,float('nan')]),pa.array([-0.0,float('nan')])).to_pylist())
add("max_element_wise",lambda:pc.max_element_wise(pa.array([float('nan'),1.0]),pa.array([1.0,float('nan')])).to_pylist())
add("min_element_wise nan",lambda:pc.min_element_wise(pa.array([float('nan'),1.0]),pa.array([1.0,float('nan')])).to_pylist())
add("ts floor big",lambda:pc.floor_temporal(pa.array([-1,-1_000_000],pa.timestamp("us")),unit="second").to_pylist())
add("ts floor neg",lambda:pc.floor_temporal(pa.array([-1],pa.timestamp("us")),multiple=7,unit="day").to_pylist())
add("ts ceil neg",lambda:pc.ceil_temporal(pa.array([-1],pa.timestamp("us")),multiple=7,unit="day").to_pylist())
add("ts round neg",lambda:pc.round_temporal(pa.array([-1,-500000,-1500000],pa.timestamp("us")),unit="second").to_pylist())
add("ts add months end",lambda:pc.years_between(pa.array([0],pa.timestamp("s")),pa.array([-10**11],pa.timestamp("s"))).to_pylist())
add("months_between",lambda:[pc.months_between(pa.array([__import__('datetime').date(2024,1,31)]),pa.array([__import__('datetime').date(2024,2,29)])).to_pylist(),pc.months_between(pa.array([__import__('datetime').date(2024,2,29)]),pa.array([__import__('datetime').date(2024,1,31)])).to_pylist()])
add("days_between neg",lambda:pc.days_between(pa.array([__import__('datetime').datetime(2024,1,1,12)]),pa.array([__import__('datetime').datetime(2024,1,2,11)])).to_pylist())
add("days_between neg2",lambda:pc.days_between(pa.array([__import__('datetime').datetime(2024,1,2,11)]),pa.array([__import__('datetime').datetime(2024,1,1,12)])).to_pylist())
add("hours_between neg",lambda:pc.hours_between(pa.array([__import__('datetime').datetime(2024,1,2,11,30)]),pa.array([__import__('datetime').datetime(2024,1,1,12,0)])).to_pylist())
add("weeks_between",lambda:pc.weeks_between(pa.array([__import__('datetime').date(2024,1,7)]),pa.array([__import__('datetime').date(2024,1,1)])).to_pylist())
add("years_between neg",lambda:pc.years_between(pa.array([__import__('datetime').date(2024,6,1)]),pa.array([__import__('datetime').date(2020,7,1)])).to_pylist())
add("quarters_between",lambda:pc.quarters_between(pa.array([__import__('datetime').date(2024,1,31)]),pa.array([__import__('datetime').date(2024,4,1)])).to_pylist())
add("strptime parse",lambda:pc.strptime(pa.array(["2024-02-30","2024-13-01","  2024-01-01","2024-1-1","2024-01-01 "]),"%Y-%m-%d","s",error_is_null=True).to_pylist())
add("strptime %y",lambda:pc.strptime(pa.array(["69-01-01","68-01-01","00-01-01"]),"%y-%m-%d","s").to_pylist())
add("cast str->int",lambda:[ [pa.array([s]).cast(pa.int64()).to_pylist() if True else None] for s in ["+5"]])
for s in ["+5"," 5","5 ","5.0","1e3","0x10","٣","1_000","-0","00012","9223372036854775808","−5","5\n"]:
    add(f"cast int {s!r}",(lambda s:(lambda:pa.array([s]).cast(pa.int64()).to_pylist()))(s))
for s in ["+1.5"," 1.5","1.5 ","1e400","-1e400","1e-400","infinity","Inf","nan","NaN","-nan",".5","5.","1_0","0x1p3","1,5","٣.٥","1e","e5","1.5f","1.5d","0.1e1"]:
    add(f"cast float {s!r}",(lambda s:(lambda:pa.array([s]).cast(pa.float64()).to_pylist()))(s))
for s in ["true","True","TRUE","1","0","t","yes","y","false"," true","true "]:
    add(f"cast bool {s!r}",(lambda s:(lambda:pa.array([s]).cast(pa.bool_()).to_pylist()))(s))
for s in ["1.5","1.50","1.555","-.5","1e2","1_0","+1.5","  1.5","1.","."]:
    add(f"cast dec {s!r}",(lambda s:(lambda:pa.array([s]).cast(pa.decimal128(10,2)).to_pylist()))(s))
for s in ["2024-01-01","2024-1-1","2024-01-01T00:00:00","2024-01-01 00:00:00","2024-01-01T00:00:00Z","2024-01-01T24:00:00","2024-02-30","20240101","2024-01-01 00:00:00.1234567","-0001-01-01","10000-01-01","0000-01-01","2024-01-01T00:00:60","2024-01-01+01:00"]:
    add(f"cast ts {s!r}",(lambda s:(lambda:pa.array([s]).cast(pa.timestamp("us")).to_pylist()))(s))
    add(f"cast date {s!r}",(lambda s:(lambda:pa.array([s]).cast(pa.date32()).to_pylist()))(s))
name=sys.argv[1] if len(sys.argv)>1 and sys.argv[1]!='--list' else None
if sys.argv[1]=='--list': print(json.dumps(list(cases)));sys.exit()
try:
    r=cases[name]()
    print("OK",json.dumps(r,default=str)[:300])
except MemoryError: print("MEMORYERROR")
except Exception as e: print("EXC",type(e).__name__,str(e)[:100])
