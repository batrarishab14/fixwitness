import os,json,subprocess,importlib.util,tempfile,warnings
import pandas as pd, numpy as np
warnings.filterwarnings("ignore")
R="/home/user/fixwitness/benchmark/pandas_polars_outside"
def rd(p): return open(p).read()
def sh(repo,*a): return subprocess.run(a,cwd=repo,capture_output=True,text=True).stdout
fa=lambda cid: rd(f"{R}/cases/{cid}/before.py")
FA="/tmp/ro/fantasyAverageWeb"; GP="/tmp/ro/gpureports"
resample=sh(GP,"git","show","823cb89:open_cap_user_jobs.py")
import ast
def seg(src,name):
    t=ast.parse(src)
    return [ast.get_source_segment(src,n) for n in t.body if isinstance(n,ast.FunctionDef) and n.name==name][0]
gp_resample="from __future__ import annotations\nimport pandas as pd\n\nRESAMPLE_FREQ = '15min'\n\n"+seg(resample,"resample_user_jobs")+"\n\n\n"+seg(resample,"top_users_by_peak")+"\n"
rk=sh(FA,"git","show","a9e4239^:backend/app/services/ranking_service.py")
fn=seg("class X:\n"+"\n".join(l for l in rk.splitlines()) if False else rk,"_compute_delta") if False else None
# _compute_delta is a method: dedent it
t=ast.parse(rk); meth=[m for c in t.body if isinstance(c,ast.ClassDef) for m in c.body if isinstance(m,ast.FunctionDef) and m.name=="_compute_delta"][0]
import textwrap
body=textwrap.dedent(ast.get_source_segment(rk,meth)).replace("def _compute_delta(self, ","def compute_delta(")
consts=sh(FA,"git","show","a9e4239^:backend/app/utils/constants.py").splitlines()
rc="\n".join(consts[75:95])
delta="from __future__ import annotations\nfrom typing import Optional\nimport pandas as pd\n\n"+rc+"\n\n"+body+"\n"
bases={"drop_stale":(fa("M10_drop_stale_players"),"drop_stale_players"),"append_dedup":(fa("M08_append_dedup"),"_append_dedup"),
 "add_eff":(fa("M11_add_efficiency"),"add_efficiency"),"season_factor":(fa("M14_season_factor"),"season_factor"),
 "raw_stats":(fa("M04_raw_stats"),"_raw_stats"),"resample":(gp_resample,"resample_user_jobs"),"top_users":(gp_resample,"top_users_by_peak"),
 "delta":(delta,"compute_delta"),"standardize":(fa("M15_standardize"),"standardize")}
D=pd.Timestamp
E1=pd.DataFrame({"team_id":[1,2,3],"team_name":["a","b","c"],"PTS":[10,20,30],"GP":[2,0,3],"PPG":[1.0,1.0,1.0]})
S1=pd.DataFrame({"team_id":[3,1],"PTS":[5,4],"GP":[1,0]})
S2=pd.DataFrame({"team_id":[3,1,2,9],"PTS":[5,4,6,1],"GP":[1,0,0,1]})
S3=pd.DataFrame({"team_id":[3,1,2,2],"PTS":[5,4,6,7],"GP":[1,0,0,0]})
P={
 "drop_stale":lambda f:[f(pd.DataFrame({"PLAYER_ID":[3,1,2,1],"GAME_DATE":[D("2020-01-01"),D("2026-01-01"),D("2020-01-01"),D("2026-02-01")]}),pd.Timestamp("2026-06-01").date())],
 "append_dedup":lambda f:[f(pd.DataFrame({"k":[1,2],"v":[1,2]},index=[5,6]),pd.DataFrame({"k":[2,3],"v":[9,9]},index=[7,8]),["k"])],
 "add_eff":lambda f:[f(pd.DataFrame({"FGM":[3,4],"FGA":[6,8],"FTM":[1,2],"FTA":[2,2]},index=[10,20]))],
 "season_factor":lambda f:[f(pd.DataFrame({"SEASON_GAMES":[5,np.nan,30]}))],
 "raw_stats":lambda f:[f(pd.DataFrame({"team_id":[1,2],"PTS":[10.0,np.nan],"REB":[3.0,4.0]}),["PTS","REB"])],
 "resample":lambda f:[f(pd.DataFrame({"timestamp":pd.to_datetime(["2026-01-01 00:01","2026-01-01 00:20","2026-01-01 00:02","2026-01-01 00:21"]),"user":["zed","amy","amy","zed"],"jobs":[1,5,2,7]}))],
 "top_users":lambda f:[f(pd.DataFrame({"b":[3,3,1],"a":[3,3,1],"c":[3,2,9]},index=[0,1,2]).T.T if False else pd.DataFrame({"zed":[3,1],"amy":[3,1],"bob":[2,2]}),2)],
 "delta":lambda f:[f(E1,S1),f(E1,S2),f(E1,S3)],
 "standardize":lambda f:[f(pd.DataFrame({"x":[1.0,np.nan,3.0],"y":[1.0,2.0,3.0]},index=[7,8,9]),{"norm":{"x":{"mean":1.0,"std":2.0},"y":{"mean":1.0,"std":0}}})],
}
def load(src):
    d=tempfile.mkdtemp();p=d+"/m.py";open(p,"w").write(src)
    sp=importlib.util.spec_from_file_location("m",p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
def same(a,b):
    if isinstance(a,tuple): return len(a)==len(b) and all(same(x,y) for x,y in zip(a,b))
    try:
        if isinstance(a,(pd.DataFrame,pd.Series)): pd.testing.assert_frame_equal(a,b) if isinstance(a,pd.DataFrame) else pd.testing.assert_series_equal(a,b); return True
        return a==b
    except Exception: return False
M=[ # id, op, base, old, new
("IR1","index_reset_drift","drop_stale",'.reset_index(drop=True)',''),
("IR2","index_reset_drift","append_dedup",'.reset_index(drop=True)',''),
("IR3","index_reset_drift","add_eff",'df = df.copy()','df = df.reset_index(drop=True)'),
("IR4","index_reset_drift","standardize",'pd.DataFrame(index=df.index)','pd.DataFrame(index=range(len(df)))'),
("NN1","nan_vs_null","season_factor",'.fillna(1.0)',''),
("NN2","nan_vs_null","raw_stats",'if not pd.isna(row[c])','if True'),
("NN3","nan_vs_null","standardize",'if std and std > 0 else np.nan','if std and std > 0 else 0.0'),
("NN4","nan_vs_null","delta",".fillna(0)",""),
("GS1","groupby_sort_order","resample",'.groupby(["bucket", "user"])','.groupby(["bucket", "user"], sort=False)'),
("GS2","groupby_sort_order","top_users",'pivot.max().nlargest(n).index.tolist()','pivot.max().nlargest(n, keep="last").index.tolist()'),
("GS3","groupby_sort_order","drop_stale",'.reset_index(drop=True)','.sort_values("PLAYER_ID").reset_index(drop=True)'),
("JK1","join_key_collision","delta","on='team_id', suffixes=('_end', '_start')","on='team_id', how='left', suffixes=('_end', '_start')"),
("JK2","join_key_collision","delta","on='team_id', suffixes=('_end', '_start')","on='team_id', how='outer', suffixes=('_end', '_start')"),
("JK3","join_key_collision","delta","start_df[['team_id'] + shared]","start_df[['team_id'] + shared].drop_duplicates('team_id', keep='last')"),
]
out=[]
for cid,op,b,old,new in M:
    src,fname=bases[b]
    assert src.count(old)>=1,(cid,"snippet not found")
    msrc=src.replace(old,new,1)
    ma,mb=load(src),load(msrc)
    div=None
    try:
        ra=P[b](getattr(ma,fname)); rb=P[b](getattr(mb,fname)); div=not all(same(x,y) for x,y in zip(ra,rb))
    except Exception as e: div="ERR:"+type(e).__name__+":"+str(e)[:50]
    d=f"{R}/mutation/{cid}_{b}";os.makedirs(d,exist_ok=True)
    open(d+"/before.py","w").write(src);open(d+"/after.py","w").write(msrc)
    meta={"id":cid,"row":"mutation","operator":op,"base_function":fname,"edit":{"old":old,"new":new},"label_author":"us (Claude, same author as tool)","probe_divergent_by_hand_probe":div,"label":"DIVERGENT_EXPECTED" if div is True else "UNVERIFIED"}
    json.dump(meta,open(d+"/meta.json","w"),indent=1); out.append((cid,div))
print(out)

C=[
("C01","drop_stale",'players[last > cutoff]','players.loc[last > cutoff]'),
("C02","season_factor",'.clip(lower=0, upper=SEASON_FULL_GAMES) / SEASON_FULL_GAMES','.clip(lower=0, upper=SEASON_FULL_GAMES).div(SEASON_FULL_GAMES)'),
("C03","add_eff",'df[made].astype(float) - p * df[att].astype(float)','df[made].astype(float) - df[att].astype(float) * p'),
("C04","standardize",'(df[col] - moments["mean"]) / std','df[col].sub(moments["mean"]).div(std)'),
("C05","raw_stats","if not pd.isna(row[c])","if row[c] == row[c]"),
("C06","append_dedup",'return combined.drop_duplicates(subset=keys, keep="last").reset_index(drop=True)','deduped = combined.drop_duplicates(subset=keys, keep="last")\n    return deduped.reset_index(drop=True)'),
("C07","resample","raw = raw.copy()","raw = raw.copy(deep=True)"),
("C08","top_users",'pivot.max().nlargest(n).index.tolist()','list(pivot.max().nlargest(n).index)'),
("C09","delta","merged","mg"),
("C10","resample",'pivot.max(axis=1)','pivot.max(axis="columns")'),
]
cout=[]
for cid,b,old,new in C:
    src,fname=bases[b]; assert old in src,(cid,)
    msrc=src.replace(old,new)
    ma,mb=load(src),load(msrc)
    try:
        ra=P[b](getattr(ma,fname)); rb=P[b](getattr(mb,fname))
        eq=all(same(x,y) for x,y in zip(ra,rb)) if b!="resample" else all(same(x[0],y[0]) and same(x[1],y[1]) for x,y in zip(ra,rb))
    except Exception as e: eq="ERR:"+str(e)[:50]
    d=f"{R}/controls/{cid}_{b}";os.makedirs(d,exist_ok=True)
    open(d+"/before.py","w").write(src);open(d+"/after.py","w").write(msrc)
    json.dump({"id":cid,"row":"control","base_function":fname,"edit":{"old":old,"new":new},"label":"EQUIVALENT","label_author":"us (refactor; equal on hand probe)","hand_probe_equal":eq},open(d+"/meta.json","w"),indent=1); cout.append((cid,eq))
print(cout)
