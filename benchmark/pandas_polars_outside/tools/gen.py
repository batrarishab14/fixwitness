import sys,os,json,re
sys.path.insert(0,".")
import extract as E
base="/home/user/fixwitness/benchmark/pandas_polars_outside"
rows=[l.split() for l in open("keep.txt")]
n=0;skipped=[]
for c,f,nm,la,lb in rows:
    o=E.closure(E.sh("git","show",f"{c}^:{f}"),nm)[0]; w=E.closure(E.sh("git","show",f"{c}:{f}"),nm)[0]
    po=bool(re.search(r"\bpandas\b",o)); pw=bool(re.search(r"\bpolars\b",w))
    if not(po and pw): skipped.append((nm,f,po,pw)); continue
    n+=1; cid=f"M{n:02d}_{nm.strip('_')}"
    d=f"{base}/cases/{cid}"; os.makedirs(d,exist_ok=True)
    open(d+"/before.py","w").write(o); open(d+"/after.py","w").write(w)
    json.dump({"id":cid,"row":"outside","framework_before":"pandas","framework_after":"polars","function":nm,"source_repo":"AsafShai/fantasyAverageWeb","source_file":f,"before_rev":c+"^","after_rev":c,"label":"EQUIVALENT_CLAIMED","label_source":"maintainer golden-master: commit 98fc339 message says all 402 endpoint responses and 24 DB tables identical to the pandas build","label_author":"repo maintainer (commit authored with Claude)","caveat":"claim-level label for the whole migration, not a per-function proof"},open(d+"/meta.json","w"),indent=1)
print(n,"kept; skipped",skipped)
