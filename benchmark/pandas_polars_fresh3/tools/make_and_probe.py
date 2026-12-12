"""Writes the fresh3 cases and probes labels with plain pandas on hand-made frames (independent of fixwitness).
Cases written by Claude after the PR 'Gemini misses' change, never run through fixwitness before freezing."""
import json, os, sys, textwrap, importlib.util
import pandas as pd
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
H = "import pandas as pd\n\n"
P = "df: pd.DataFrame"
# (id, function, before_body, after_body, args-builder-name, expected)
C = [
 ("D01","avg_pts",f"def avg_pts({P}):\n    return df.groupby('player_id', as_index=False)['pts'].mean()\n",
  f"def avg_pts({P}):\n    return df.groupby('player_id', as_index=False)['pts'].median()\n","D"),
 ("D02","top_score",f"def top_score({P}, player_id: int):\n    r = df.loc[df['player_id'] == player_id, 'pts']\n    return int(r.iloc[0]) if len(r) else None\n",
  f"def top_score({P}, player_id: int):\n    r = df.loc[df['player_id'] == player_id, 'pts']\n    return int(r.max()) if len(r) else None\n","D"),
 ("D03","total",f"def total({P}):\n    return df.groupby('team_id', as_index=False)['pts'].sum()\n",
  f"def total({P}):\n    return df.groupby('team_id', as_index=False)['pts'].agg('sum').assign(pts=lambda d: d['pts'].clip(upper=20))\n","D"),
 ("D04","spread",f"def spread({P}):\n    g = df.groupby('team_id')['pts']\n    return (g.max() - g.min()).reset_index()\n",
  f"def spread({P}):\n    g = df.groupby('team_id')['pts']\n    return (g.mean() - g.min()).reset_index()\n","D"),
 ("D05","latest",f"def latest({P}):\n    return df.drop_duplicates('team_id', keep='last')\n",
  f"def latest({P}):\n    return df.drop_duplicates('team_id', keep='first')\n","D"),
 ("D06","count_big",f"def count_big({P}):\n    return int((df['pts'] > 5).sum())\n",
  f"def count_big({P}):\n    return int((df['pts'] >= 5).sum())\n","D"),
 ("D07","share",f"def share({P}):\n    return df['pts'] / df['pts'].sum()\n",
  f"def share({P}):\n    return df['pts'] / df['pts'].mean()\n","D"),
 ("D08","pick",f"def pick({P}, team_id: int):\n    return df[df['team_id'] == team_id]['pts'].sum()\n",
  f"def pick({P}, team_id: int):\n    return df[df['team_id'] == team_id]['pts'].mean()\n","D"),
 ("E01","avg_pts",f"def avg_pts({P}):\n    return df.groupby('player_id', as_index=False)['pts'].mean()\n",
  f"def avg_pts({P}):\n    return df.groupby('player_id', as_index=False)['pts'].agg('mean')\n","E"),
 ("E02","top_score",f"def top_score({P}, player_id: int):\n    r = df.loc[df['player_id'] == player_id, 'pts']\n    return int(r.iloc[0]) if len(r) else None\n",
  f"def top_score({P}, player_id: int):\n    r = df.loc[df['player_id'] == player_id, 'pts']\n    return int(r.head(1).iloc[0]) if len(r) else None\n","E"),
 ("E03","total",f"def total({P}):\n    return df.groupby('team_id', as_index=False)['pts'].sum()\n",
  f"def total({P}):\n    return df.groupby('team_id', as_index=False).agg(pts=('pts', 'sum'))\n","E"),
 ("E04","spread",f"def spread({P}):\n    g = df.groupby('team_id')['pts']\n    return (g.max() - g.min()).reset_index()\n",
  f"def spread({P}):\n    g = df.groupby('team_id')['pts']\n    return g.agg(lambda s: s.max() - s.min()).reset_index()\n","E"),
 ("E05","count_big",f"def count_big({P}):\n    return int((df['pts'] > 5).sum())\n",
  f"def count_big({P}):\n    return int(df['pts'].gt(5).sum())\n","E"),
 ("E06","share",f"def share({P}):\n    return df['pts'] / df['pts'].sum()\n",
  f"def share({P}):\n    return df['pts'].div(df['pts'].sum())\n","E"),
 ("E07","pick",f"def pick({P}, team_id: int):\n    return df[df['team_id'] == team_id]['pts'].sum()\n",
  f"def pick({P}, team_id: int):\n    return df.loc[df['team_id'] == team_id, 'pts'].sum()\n","E"),
 ("E08","latest",f"def latest({P}):\n    return df.drop_duplicates('team_id', keep='last')\n",
  f"def latest({P}):\n    return df.iloc[::-1].drop_duplicates('team_id', keep='first').iloc[::-1]\n","E"),
]
FR = [pd.DataFrame({"player_id":[1,1,1,2,2,3],"team_id":[2,2,2,5,5,2],"pts":[0,0,10,3,7,5]}),
      pd.DataFrame({"player_id":[1,1,2,3],"team_id":[2,2,5,5],"pts":[8,3,6,6]}),
      pd.DataFrame({"player_id":[1,2,2,2],"team_id":[1,2,2,3],"pts":[30,1,9,5]})]
def main():
    bad = 0
    for cid, fn, b, a, kind in C:
        d = os.path.join(HERE, "cases", cid); os.makedirs(d, exist_ok=True)
        open(os.path.join(d, "before.py"), "w").write(H + b); open(os.path.join(d, "after.py"), "w").write(H + a)
        ns = {}; exec(H + b, ns); nb = ns[fn]; ns2 = {}; exec(H + a, ns2); na = ns2[fn]
        differs = False
        for f in FR:
            for arg in ([()] if "int" not in b.split("\n")[0] else [(2,), (1,)]):
                try:
                    x, y = nb(f.copy(), *arg), na(f.copy(), *arg)
                    same = x.equals(y) if hasattr(x, "equals") else x == y
                except Exception:
                    same = False
                differs |= not same
        label = "DIVERGENT_EXPECTED" if kind == "D" else "EQUIVALENT"
        ok = differs == (kind == "D"); bad += (not ok)
        print(cid, label, "probe-differs" if differs else "probe-same", "" if ok else "  <-- LABEL/PROBE MISMATCH")
        json.dump({"id": cid, "row": "mutation" if kind == "D" else "control", "function": fn, "label": label,
                   "label_author": "us (Claude, same author as tool); label checked by plain-pandas probe tools/make_and_probe.py"},
                  open(os.path.join(d, "meta.json"), "w"), indent=1)
    sys.exit(1 if bad else 0)
main()
