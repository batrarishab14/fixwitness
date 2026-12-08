import sys, json, time, io, contextlib
sys.path.insert(0,"/tmp/rv/VeriEQL")
from constants import DIALECT
from environment import Environment
c=json.load(sys.argv[1:] and open(sys.argv[1]))
T={"integer":"INT","number":"INT","text":"VARCHAR","date":"DATE"}
buf=io.StringIO()
try:
    with contextlib.redirect_stdout(buf), Environment(dialect=DIALECT.POSTGRESQL, generate_code=False, timer=False, show_counterexample=False) as env:
        for t,cols in c["schema"].items(): env.create_database(attributes={k:T[v] for k,v in cols.items()}, bound_size=c["bound"], name=t)
        env.add_constraints(None); env.save_checkpoints()
        r=env.analyze(c["old"],c["new"],out_file="/tmp/rv/veri_out.py")
    print(json.dumps({"v":"equivalent" if r==True else "different","d":""}))
except BaseException as e:
    print(json.dumps({"v":"error","d":f"{type(e).__name__}: {str(e)[:100]}".replace("\n"," ")}))
