import ast,subprocess,sys,builtins,json
repo="/tmp/ro/fantasyAverageWeb"
def sh(*a): return subprocess.run(a,cwd=repo,capture_output=True,text=True).stdout
BUILT=set(dir(builtins))
def closure(src,name):
    t=ast.parse(src); top={}
    imports=[]
    for n in t.body:
        if isinstance(n,(ast.Import,ast.ImportFrom)): imports.append(n)
        elif isinstance(n,(ast.FunctionDef,ast.ClassDef)): top[n.name]=n
        elif isinstance(n,ast.Assign):
            for tg in n.targets:
                if isinstance(tg,ast.Name): top[tg.id]=n
        elif isinstance(n,ast.AnnAssign) and isinstance(n.target,ast.Name): top[n.target.id]=n
    if name not in top or not isinstance(top[name],ast.FunctionDef): return None
    imap={}
    for im in imports:
        for a in im.names: imap[(a.asname or a.name).split(".")[0]]=im
    need=[];seen=set();usedimp=set();stack=[name]
    while stack:
        k=stack.pop()
        if k in seen: continue
        seen.add(k);node=top[k];need.append(k)
        local={a.arg for a in ast.walk(node) if isinstance(a,ast.arg)}
        local|={x.id for x in ast.walk(node) if isinstance(x,ast.Name) and isinstance(x.ctx,ast.Store)}
        for x in ast.walk(node):
            if isinstance(x,ast.Name) and isinstance(x.ctx,ast.Load):
                i=x.id
                if i in local and i not in top: continue
                if i in top and i not in seen: stack.append(i)
                elif i in imap: usedimp.add(i)
                elif i not in top and i not in BUILT and i not in local: return None
    ims=[]
    for i in usedimp:
        im=imap[i]
        if isinstance(im,ast.ImportFrom) and (im.level or (im.module or "").split(".")[0] not in ("typing","math","numpy","pandas","polars","__future__","collections","functools","itertools","datetime","re","dataclasses","scipy")): return None
        if isinstance(im,ast.Import) and any(a.name.split(".")[0] not in ("numpy","pandas","polars","math","re","datetime","typing") for a in im.names): return None
        ims.append(im)
    order=sorted(set(need),key=lambda k:top[k].lineno)
    uniq={}
    for im in ims: uniq[ast.get_source_segment(src,im)]=im.lineno
    imp="\n".join(sorted(uniq,key=uniq.get))
    body="\n\n".join(ast.get_source_segment(src,top[k]) if not isinstance(top[k],ast.Assign) else ast.get_source_segment(src,top[k]) for k in order)
    return ("from __future__ import annotations\n"+imp+"\n\n"+body+"\n"), len(body.splitlines())
if __name__=="__main__":
    out=[]
    for c in ("a9e4239","98fc339"):
        for f in sh("git","diff","--name-only",c+"^",c).split():
            if not f.endswith(".py") or "test" in f.split("/")[-1] or "conftest" in f: continue
            so=sh("git","show",f"{c}^:{f}"); sn=sh("git","show",f"{c}:{f}")
            try: names=[n.name for n in ast.parse(sn).body if isinstance(n,ast.FunctionDef)]
            except Exception: continue
            for nm in names:
                if nm.startswith("test_"): continue
                a=closure(so,nm) if so else None; b=closure(sn,nm)
                if a and b and a[0]!=b[0] and a[1]<=60 and b[1]<=60:
                    out.append((c,f,nm,a[1],b[1]))
    for r in sorted(out,key=lambda r:(r[1],r[2])): print(*r)
