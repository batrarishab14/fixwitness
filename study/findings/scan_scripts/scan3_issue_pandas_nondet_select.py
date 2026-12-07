import numpy as np, pandas as pd, os, tempfile
import pandas
print("pandas", pandas.__version__)
rng = np.random.default_rng(1)
n = 3_000_000
df = pd.DataFrame({"timestamp": rng.random(n)*1000, "theta": rng.random(n)*666})
p = os.path.join(tempfile.mkdtemp(), "r.csv"); df.to_csv(p)
t = pd.read_csv(p)
mism = 0; empty = 0
for trial in range(50):
    lo = trial*11.0; hi = lo+10.0
    m = (t["timestamp"] > lo) & (t["timestamp"] < hi)
    a = t.loc[m, "theta"].shape[0]
    b = int(((t["timestamp"] > lo) & (t["timestamp"] < hi)).sum())
    if a != b: mism += 1
    if a == 0 and b > 0: empty += 1
print("trials with loc/ref mismatch:", mism, " empty-but-should-have-rows:", empty)
