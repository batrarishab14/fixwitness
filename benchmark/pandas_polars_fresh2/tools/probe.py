"""Independent label oracle for the fresh set: random plain-pandas frames per base function, NO fixwitness code.
Usage: python tools/probe.py [--write]   (prints label per case; --write stores it in meta.json)
A mutation with no difference in 600 trials is DROPPED (not counted), a control with a difference is DROPPED."""
import datetime as dt, importlib.util, json, math, os, sys
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
rng = np.random.default_rng(7)

def load(path, fn):
    spec = importlib.util.spec_from_file_location("m_" + str(abs(hash(path))), path); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return getattr(m, fn)

def nanf(n, lo, hi, p=0.2):
    v = rng.uniform(lo, hi, n).round(1); v[rng.random(n) < p] = np.nan; return v

def frames(fn):
    n = int(rng.integers(0, 7))
    if fn == "drop_stale_players":
        d = [dt.date(2021, 12, 30) + dt.timedelta(days=int(k)) for k in rng.integers(0, 6, n)] if rng.random() < .7 else [dt.date(2019, 5, 1)] * n
        df = pd.DataFrame({"PLAYER_ID": rng.integers(1, 4, n), "GAME_DATE": pd.to_datetime(d)})
        return (df, dt.date(2024, 1, 1)), {}
    if fn == "add_efficiency":
        return (pd.DataFrame({"FGM": nanf(n, 0, 9), "FGA": nanf(n, 0, 20), "FTM": nanf(n, 0, 9), "FTA": nanf(n, 0, 12)}),), {}
    if fn == "season_factor":
        return (pd.DataFrame({"SEASON_GAMES": nanf(n, -3, 30)}),), {}
    if fn == "_append_dedup":
        mk = lambda k: pd.DataFrame({"a": rng.integers(0, 3, k), "b": rng.integers(0, 3, k).astype(float)})
        return (mk(n), mk(int(rng.integers(0, 5))), ["a", "b"]), {}
    if fn == "_first_number":
        df = pd.DataFrame({"x": nanf(n, 0, 9, .2), "y": nanf(n, 0, 9, .2)})
        return (df.drop(columns=["x"]) if rng.random() < .3 else df, "x"), {}
    if fn == "_team_value":
        return (pd.DataFrame({"team_id": rng.integers(1, 4, n), "v": nanf(n, 0, 9, .1)}), 2, "v"), {}
    if fn == "is_team_exists":
        return (2, pd.DataFrame({"team_id": rng.integers(1, 4, n)})), {}
    if fn == "_raw_stats":
        return (pd.DataFrame({"team_id": np.arange(n), "x": nanf(n, -2, 5, .2), "y": nanf(n, 0, 3, .2)}), ["x", "y"]), {}
    if fn == "weighted_metric":
        return (pd.DataFrame({"NORM_a": nanf(n, -2, 2, .4), "NORM_b": nanf(n, -2, 2, .4), "SEASON_GAMES": nanf(n, 0, 30, .1)}), {"a": 1.0, "b": -2.0}), {}
    if fn == "compute_delta":
        ids = rng.permutation(6)[:n]; sub = rng.permutation(ids)[: int(rng.integers(0, n + 1))] if n else ids
        if rng.random() < .3: sub = np.concatenate([sub, [9]])
        mk = lambda a: pd.DataFrame({"team_id": a, "team_name": [f"t{k}" for k in a], "PTS": rng.integers(0, 50, len(a)), "REB": rng.integers(0, 30, len(a))})
        return (mk(ids), None if rng.random() < .15 else mk(sub)), {}
    raise KeyError(fn)

def result_key(f):
    try:
        r = f()
    except Exception as e:
        return ("raise", type(e).__name__)
    if isinstance(r, (pd.DataFrame, pd.Series)):
        r = r.to_frame() if isinstance(r, pd.Series) else r
        return ("df", list(map(str, r.columns)), [tuple(None if (isinstance(v, float) and math.isnan(v)) else v for v in row) for row in r.reset_index().itertuples(index=False, name=None)])
    return ("val", repr(r))

def differs(old, new, fn):
    import copy
    for _ in range(600):
        args, _ = frames(fn)
        for shuffle in (False, True):
            a = [x.copy() if hasattr(x, "copy") and not isinstance(x, list) else copy.deepcopy(x) for x in args]
            b = [x.copy() if hasattr(x, "copy") and not isinstance(x, list) else copy.deepcopy(x) for x in args]
            if shuffle:
                for lst in (a, b):
                    for x in lst:
                        if isinstance(x, pd.DataFrame) and len(x) > 1:
                            x.index = list(range(len(x)))[1:] + [0]
            if result_key(lambda: old(*a)) != result_key(lambda: new(*b)):
                return True
    return False

def main(write):
    for cid in sorted(os.listdir(os.path.join(ROOT, "cases"))):
        d = os.path.join(ROOT, "cases", cid); meta = json.load(open(os.path.join(d, "meta.json")))
        old, new = load(os.path.join(d, "before.py"), meta["function"]), load(os.path.join(d, "after.py"), meta["function"])
        dv = differs(old, new, meta["function"])
        lab = ("DIVERGENT_EXPECTED" if dv else "DROPPED_NOT_DIVERGENT") if meta["row"] == "mutation" else ("DROPPED_DIVERGES" if dv else "EQUIVALENT")
        print(cid, meta["row"], lab)
        if write: meta["label"] = lab; json.dump(meta, open(os.path.join(d, "meta.json"), "w"), indent=1)
main("--write" in sys.argv)
