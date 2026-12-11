import json,os,re,shutil,subprocess,sys,yaml,csv
projs=json.load(open('cands/projects.json'))
EXC=('fixtures','/include/','/tests/')
kept=[p for p in projs if not any(x in p[2]+'/' for x in EXC)]
kept=kept[:12]
env=dict(os.environ); env['DBT_SEND_ANONYMOUS_USAGE_STATS']='False'
env['PATH']='/home/user/dbtenv/bin:'+env['PATH']
rows=[]
for i,(stars,full,pd,nm) in enumerate(kept,1):
    w=f'/home/user/work/run/{i:02d}'; shutil.rmtree(w,ignore_errors=True); shutil.copytree(pd,w,symlinks=True)
    try: cfg=yaml.safe_load(open(w+'/dbt_project.yml'))
    except Exception as e: cfg={}
    prof=cfg.get('profile','default') if cfg else 'default'
    os.makedirs(w+'/_prof',exist_ok=True)
    open(w+'/_prof/profiles.yml','w').write(f"{prof}:\n  target: dev\n  outputs:\n    dev:\n      type: duckdb\n      path: {w}/db.duckdb\n      threads: 1\n")
    res={'n':i,'repo':full,'stars':stars,'models':nm,'profile':prof}
    for stage,cmd in [('deps',['deps']),('compile',['compile']),('seed',['seed']),('run',['run'])]:
        if stage=='deps' and not os.path.exists(w+'/packages.yml') and not os.path.exists(w+'/dependencies.yml'):
            res[stage]='n/a'; continue
        try:
            r=subprocess.run(['dbt','--no-use-colors']+cmd+['--profiles-dir',w+'/_prof','--project-dir',w],capture_output=True,text=True,timeout=300,env=env,cwd=w)
            ok=r.returncode==0
            res[stage]='ok' if ok else 'FAIL'
            if not ok:
                t=(r.stdout+r.stderr)
                m=[l.strip() for l in t.splitlines() if re.search(r'Error|error|not found|Could not',l)]
                res[stage+'_err']=(m[0] if m else t[-200:])[:200]
                if stage in('deps','compile'): break
        except subprocess.TimeoutExpired: res[stage]='TIMEOUT'; break
    res['pass']= res.get('compile')=='ok' and res.get('run')=='ok' and res.get('seed','ok') in('ok',None)
    rows.append(res); print(res,flush=True)
json.dump(rows,open('precheck_results.json','w'),indent=1)
