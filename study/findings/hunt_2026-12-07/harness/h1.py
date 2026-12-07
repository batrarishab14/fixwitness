import duckdb, sqlite3, polars as pl, pandas as pd, pyarrow as pa, pyarrow.compute as pc, math, json, sys
S = ["", " ", "abc", "ABC", "Straße", "ǅ", "İstanbul", "ß", "ﬁ", "é", "é", "a b  c", "\tx\n", "😀x", "ΑΣ", "ǆ", "ŉ", "ΐ", "x.y.z", "aaa", "ab", "𝒜", " x ", " y ", "​z"]
res = {}
def run(name, f):
    try: return f()
    except Exception as e: return "ERR:"+type(e).__name__
def norm(v):
    if v is None: return None
    if isinstance(v,float) and math.isnan(v): return None
    if hasattr(v,'item'): v=v.item()
    return v
con = duckdb.connect(); con.execute("create table t(s varchar)")
con.executemany("insert into t values (?)", [(x,) for x in S])
sq = sqlite3.connect(":memory:"); sq.execute("create table t(s text)"); sq.executemany("insert into t values (?)", [(x,) for x in S])
df = pl.DataFrame({"s":S}); pdf = pd.DataFrame({"s":S}); arr = pa.array(S)
def d(sql):
  try: return [norm(r[0]) for r in con.execute(f"select {sql} from t").fetchall()]
  except Exception as e: return None
def q(sql):
  try: return [norm(r[0]) for r in sq.execute(f"select {sql} from t").fetchall()]
  except Exception as e: return None
def p(e):
  try: return [norm(x) for x in df.select(e.alias("o"))["o"].to_list()]
  except Exception as e: return None
ops = {}
print("op","upper",flush=True); ops["upper"]=dict(duck=d("upper(s)"), pl=p(pl.col("s").str.to_uppercase()), pd=[norm(x) for x in pdf.s.str.upper()], pa=[norm(x) for x in pc.utf8_upper(arr).to_pylist()])
print("op","lower",flush=True); ops["lower"]=dict(duck=d("lower(s)"), pl=p(pl.col("s").str.to_lowercase()), pd=[norm(x) for x in pdf.s.str.lower()], pa=pc.utf8_lower(arr).to_pylist())
print("op","length",flush=True); ops["length"]=dict(duck=d("length(s)"), pl=p(pl.col("s").str.len_chars()), pd=[norm(x) for x in pdf.s.str.len()], pa=pc.utf8_length(arr).to_pylist(), sqlite=q("length(s)"))
print("op","bytelen",flush=True); ops["bytelen"]=dict(duck=d("strlen(s)"), pl=p(pl.col("s").str.len_bytes()), pa=pc.binary_length(arr.cast(pa.binary())).to_pylist())
print("op","strip",flush=True); ops["strip"]=dict(duck=d("trim(s)"), pl=p(pl.col("s").str.strip_chars()), pd=[norm(x) for x in pdf.s.str.strip()], pa=pc.utf8_trim_whitespace(arr).to_pylist(), sqlite=q("trim(s)"))
print("op","title",flush=True); ops["title"]=dict(duck=d("title(s)") if False else None, pl=p(pl.col("s").str.to_titlecase()), pd=[norm(x) for x in pdf.s.str.title()], pa=pc.utf8_title(arr).to_pylist())
print("op","capitalize",flush=True); ops["capitalize"]=dict(pd=[norm(x) for x in pdf.s.str.capitalize()], pa=pc.utf8_capitalize(arr).to_pylist(), duck=d("upper(left(s,1))||lower(substr(s,2))"))
print("op","swapcase",flush=True); ops["swapcase"]=dict(pd=[norm(x) for x in pdf.s.str.swapcase()], pa=pc.utf8_swapcase(arr).to_pylist())
print("op","reverse",flush=True); ops["reverse"]=dict(duck=d("reverse(s)"), pl=p(pl.col("s").str.reverse()), pd=[norm(x) for x in pdf.s.str[::-1]], pa=pc.utf8_reverse(arr).to_pylist())
print("op","is_upper",flush=True); ops["is_upper"]=dict(pd=[norm(x) for x in pdf.s.str.isupper()], pa=pc.utf8_is_upper(arr).to_pylist())
print("op","is_lower",flush=True); ops["is_lower"]=dict(pd=[norm(x) for x in pdf.s.str.islower()], pa=pc.utf8_is_lower(arr).to_pylist())
print("op","is_alpha",flush=True); ops["is_alpha"]=dict(pd=[norm(x) for x in pdf.s.str.isalpha()], pa=pc.utf8_is_alpha(arr).to_pylist())
print("op","is_space",flush=True); ops["is_space"]=dict(pd=[norm(x) for x in pdf.s.str.isspace()], pa=pc.utf8_is_space(arr).to_pylist())
print("op","is_numeric",flush=True); ops["is_numeric"]=dict(pd=[norm(x) for x in pdf.s.str.isnumeric()], pa=pc.utf8_is_numeric(arr).to_pylist())
print("op","find_dot",flush=True); ops["find_dot"]=dict(duck=d("instr(s,'.')-1"), pl=p(pl.col("s").str.find(".",literal=True)), pd=[norm(x) for x in pdf.s.str.find(".")], pa=pc.find_substring(arr,".").to_pylist())
print("op","count_empty",flush=True); ops["count_empty"]=dict(pa=pc.count_substring(arr,"").to_pylist(), pl=p(pl.col("s").str.count_matches("",literal=True)), pd=[norm(x) for x in pdf.s.str.count("")])
print("op","count_aa",flush=True); ops["count_aa"]=dict(pa=pc.count_substring(arr,"aa").to_pylist(), pl=p(pl.col("s").str.count_matches("aa",literal=True)), pd=[norm(x) for x in pdf.s.str.count("aa")])
print("op","replace_empty",flush=True); ops["replace_empty"]=dict(pl=p(pl.col("s").str.replace_all("","-",literal=True)), pd=[norm(x) for x in pdf.s.str.replace("","-",regex=False)], duck=d("replace(s,'','-')"), sqlite=q("replace(s,'','-')"))
print("op","split_dot_first",flush=True); ops["split_dot_first"]=dict(pl=p(pl.col("s").str.split(".").list.first()), pd=[norm(x[0]) for x in pdf.s.str.split(".")], pa=[x[0] for x in pc.split_pattern(arr,".").to_pylist()], duck=d("split_part(s,'.',1)"))
print("op","substr_neg",flush=True); ops["substr_neg"]=dict(duck=d("substr(s,-2)"), pl=p(pl.col("s").str.slice(-2)), pd=[norm(x) for x in pdf.s.str[-2:]], pa=pc.utf8_slice_codeunits(arr,-2).to_pylist(), sqlite=q("substr(s,-2)"))
print("op","lpad5",flush=True); ops["lpad5"]=dict(duck=d("lpad(s,5,'*')"), pl=p(pl.col("s").str.pad_start(5,"*")), pd=[norm(x) for x in pdf.s.str.pad(5,side="left",fillchar="*")], pa=pc.utf8_lpad(arr,5,"*").to_pylist())
print("op","zfill",flush=True); ops["zfill"]=dict(pl=p(pl.col("s").str.zfill(5)), pd=[norm(x) for x in pdf.s.str.zfill(5)])
print("op","starts_empty",flush=True); ops["starts_empty"]=dict(duck=d("starts_with(s,'')"), pl=p(pl.col("s").str.starts_with("")), pd=[norm(x) for x in pdf.s.str.startswith("")], pa=pc.starts_with(arr,"").to_pylist())
print("op","like_pct",flush=True); ops["like_pct"]=dict(duck=d("s like '%'"), pl=p(pl.col("s").str.contains("^.*$")), sqlite=q("s like '%'"))
print("op","ilike_ss",flush=True); ops["ilike_ss"]=dict(duck=d("s ilike 'strasse'"), sqlite=q("s like 'strasse'"), pa=pc.match_like(arr,"strasse",ignore_case=True).to_pylist(), pl=p(pl.col("s").str.to_lowercase()=="strasse"))
print("op","ilike_e",flush=True); ops["ilike_e"]=dict(duck=d("s ilike 'É'"), sqlite=q("s like 'É'"), pa=pc.match_like(arr,"É",ignore_case=True).to_pylist())
print("op","regex_dot",flush=True); ops["regex_dot"]=dict(pl=p(pl.col("s").str.count_matches(".")), pd=[norm(x) for x in pdf.s.str.count(".")], pa=pc.count_substring_regex(arr,".").to_pylist(), duck=d("len(regexp_extract_all(s,'.'))"))
print("op","regex_wb",flush=True); ops["regex_wb"]=dict(pl=p(pl.col("s").str.count_matches(r"\w")), pd=[norm(x) for x in pdf.s.str.count(r"\w")], pa=pc.count_substring_regex(arr,r"\w").to_pylist(), duck=d(r"len(regexp_extract_all(s,'\w'))"))
print("op","regex_s",flush=True); ops["regex_s"]=dict(pl=p(pl.col("s").str.count_matches(r"\s")), pd=[norm(x) for x in pdf.s.str.count(r"\s")], pa=pc.count_substring_regex(arr,r"\s").to_pylist(), duck=d(r"len(regexp_extract_all(s,'\s'))"))
print("op","regex_d",flush=True); ops["regex_d"]=dict(pl=p(pl.col("s").str.count_matches(r"\d")), pd=[norm(x) for x in pdf.s.str.count(r"\d")])
bad=0
for k,v in ops.items():
    v={a:b for a,b in v.items() if b is not None}
    items=list(v.items())
    base=items[0]
    for a,b in items[1:]:
        diff=[(S[i],base[1][i],b[i]) for i in range(len(S)) if base[1][i]!=b[i]]
        if diff:
            bad+=1; print(f"## {k}: {base[0]} vs {a}: {len(diff)} diffs"); 
            for x in diff[:6]: print("   ",repr(x[0]),base[0],repr(x[1]),a,repr(x[2]))
print("ops",len(ops),"disagreeing pairs",bad)
