import ast,sys,subprocess,importlib.util,tempfile,os
sys.path.insert(0,".")
import extract as E
rows=[l.split() for l in open("ext.txt")]
keep=[]
for c,f,nm,la,lb in rows:
    ok=True; srcs=[]
    for rev in (c+"^",c):
        s=E.sh("git","show",f"{rev}:{f}")
        r=E.closure(s,nm)
        t=ast.parse(r[0]); fn=[n for n in t.body if isinstance(n,ast.FunctionDef) and n.name==nm][0]
        anns=" ".join(ast.unparse(a.annotation) for a in fn.args.args if a.annotation)
        if not any(k in anns for k in ("DataFrame","Series")): ok=False
        d=tempfile.mkdtemp(); p=os.path.join(d,"m.py"); open(p,"w").write(r[0])
        try:
            sp=importlib.util.spec_from_file_location("m",p); m=importlib.util.module_from_spec(sp); sp.loader.exec_module(m)
        except Exception as e: ok=False; print("IMPORTFAIL",nm,rev,type(e).__name__,str(e)[:60])
    if ok: keep.append((c,f,nm,la,lb))
print(len(keep))
for k in keep: print(*k)
