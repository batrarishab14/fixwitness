"""Case specs for the 'gaps' set: (id, row, framework, function, before_source, after_source, input kind).
Written by Claude (same author as the tool) AFTER the generator changes were designed but BEFORE any fixwitness run on them.
Not used for any tuning. Labels come from tools/probe.py (plain pandas/Polars on random frames, no fixwitness code)."""

PD = "from __future__ import annotations\nimport pandas as pd\n"
PL = "from __future__ import annotations\nimport polars as pl\n"

def pd_fn(body, sig="df: pd.DataFrame, as_of: date", extra=""):
    return PD + "from datetime import date\n" + extra + f"\ndef f({sig}) -> pd.DataFrame:\n" + body

CASES = []
def add(id, row, fw, kind, before, after):
    CASES.append(dict(id=id, row=row, framework=fw, kind=kind, before=before, after=after))

# ---- date cutoffs (pandas) ----
w = "    cutoff = pd.Timestamp(as_of) - pd.Timedelta(days={n})\n    return df[df['event_date'] > cutoff].reset_index(drop=True)\n"
add("N01", "mutation", "pandas", "events_asof", pd_fn(w.format(n=90)), pd_fn(w.format(n=60)))
w = "    cutoff = pd.Timestamp(as_of) - pd.DateOffset(months={n})\n    return df[df['event_date'] >= cutoff].reset_index(drop=True)\n"
add("N02", "mutation", "pandas", "events_asof", pd_fn(w.format(n=6)), pd_fn(w.format(n=5)))
w = "    return df[df['event_date'] {op} pd.Timestamp('2024-03-01')].reset_index(drop=True)\n"
add("N03", "mutation", "pandas", "events_asof", pd_fn(w.format(op=">")), pd_fn(w.format(op=">=")))
add("K01", "control", "pandas", "events_asof",
    pd_fn("    cutoff = pd.Timestamp(as_of) - pd.Timedelta(days=90)\n    return df[df['event_date'] > cutoff].reset_index(drop=True)\n"),
    pd_fn("    cutoff = pd.Timestamp(as_of) - pd.to_timedelta(90, unit='D')\n    out = df.loc[df['event_date'].gt(cutoff)]\n    return out.reset_index(drop=True)\n"))
add("K02", "control", "pandas", "events_asof",
    pd_fn("    cutoff = pd.Timestamp(as_of) - pd.DateOffset(years=1)\n    return df[df['event_date'] >= cutoff].reset_index(drop=True)\n"),
    pd_fn("    cutoff = pd.Timestamp(as_of) - pd.DateOffset(months=12)\n    return df[df['event_date'] >= cutoff].reset_index(drop=True)\n"))
# ---- date cutoff (polars) ----
w = PL + "from datetime import date\n\ndef f(df: pl.DataFrame, as_of: date) -> pl.DataFrame:\n    return df.filter(pl.col('event_date') > pl.lit(as_of) - pl.duration(days={n}))\n"
add("N04", "mutation", "polars", "events_asof", w.format(n=14), w.format(n=7))
add("K03", "control", "polars", "events_asof", w.format(n=14),
    PL + "from datetime import date\n\ndef f(df: pl.DataFrame, as_of: date) -> pl.DataFrame:\n    return df.filter((pl.lit(as_of) - pl.duration(days=14)).lt(pl.col('event_date')))\n")
# ---- missing column (pandas / polars) ----
w = PD + "\ndef f(df: pd.DataFrame) -> pd.DataFrame:\n    out = df.copy()\n    if 'discount' not in out.columns:\n        out['discount'] = {v}\n    out['net'] = out['price'] * (1 - out['discount'])\n    return out\n"
add("N05", "mutation", "pandas", "orders", w.format(v="0.0"), w.format(v="0.1"))
add("K04", "control", "pandas", "orders", w.format(v="0.0"),
    PD + "\ndef f(df: pd.DataFrame) -> pd.DataFrame:\n    out = df.copy()\n    out['discount'] = out['discount'] if 'discount' in out.columns else 0.0\n    out['net'] = out['price'] - out['price'] * out['discount']\n    return out\n")
w = PL + "\ndef f(df: pl.DataFrame) -> pl.DataFrame:\n    if 'discount' not in df.columns:\n        df = df.with_columns(pl.lit({v}).alias('discount'))\n    return df.with_columns((pl.col('price') * (1 - pl.col('discount'))).alias('net'))\n"
add("N06", "mutation", "polars", "orders", w.format(v="0.0"), w.format(v="0.05"))
add("K05", "control", "polars", "orders", w.format(v="0.0"),
    PL + "\ndef f(df: pl.DataFrame) -> pl.DataFrame:\n    df = df.with_columns(pl.lit(0.0).alias('discount')) if len([c for c in df.columns if c == 'discount']) == 0 else df\n    return df.with_columns((pl.col('price') - pl.col('price') * pl.col('discount')).alias('net'))\n")
# ---- two frames ----
w = PD + "\ndef f(cur: pd.DataFrame, prev: pd.DataFrame) -> pd.DataFrame:\n    m = cur.merge(prev, on='team_id', how='{how}', suffixes=('_c', '_p'))\n    return pd.DataFrame({{'team_id': m['team_id'], 'delta': m['pts_c'] - m['pts_p']}})\n"
add("N07", "mutation", "pandas", "two_frames", w.format(how="inner"), w.format(how="left"))
w = PD + "\ndef f(cur: pd.DataFrame, prev: pd.DataFrame) -> pd.DataFrame:\n    m = cur.merge(prev, on='team_id', suffixes=('_c', '_p'))\n    return pd.DataFrame({{'team_id': m['team_id'], 'delta': {e}}})\n"
add("N08", "mutation", "pandas", "two_frames", w.format(e="m['pts_c'] - m['pts_p']"), w.format(e="m['pts_p'] - m['pts_c']"))
add("K06", "control", "pandas", "two_frames", w.format(e="m['pts_c'] - m['pts_p']"),
    PD + "\ndef f(cur: pd.DataFrame, prev: pd.DataFrame) -> pd.DataFrame:\n    m = pd.merge(cur, prev, on='team_id', suffixes=('_c', '_p'))\n    out = m[['team_id']].copy()\n    out['delta'] = m['pts_c'].sub(m['pts_p'])\n    return out\n")
w = PL + "\ndef f(cur: pl.DataFrame, prev: pl.DataFrame) -> pl.DataFrame:\n    m = cur.join(prev, on='team_id', how='{how}', suffix='_p')\n    return m.select('team_id', (pl.col('pts') - pl.col('pts_p')).alias('delta'))\n"
add("N09", "mutation", "polars", "two_frames", w.format(how="inner"), w.format(how="left"))
add("K07", "control", "polars", "two_frames", w.format(how="inner"),
    PL + "\ndef f(cur: pl.DataFrame, prev: pl.DataFrame) -> pl.DataFrame:\n    m = prev.join(cur, on='team_id', how='inner', suffix='_c')\n    return m.select('team_id', (pl.col('pts_c') - pl.col('pts')).alias('delta'))\n")
# ---- generic (not gap classes), to check nothing else regressed in recall ----
w = PD + "\ndef f(df: pd.DataFrame) -> pd.DataFrame:\n    return df.groupby('team_id', as_index=False)['pts'].{agg}()\n"
add("N10", "mutation", "pandas", "scores", w.format(agg="mean"), w.format(agg="median"))
add("K08", "control", "pandas", "scores", w.format(agg="sum"),
    PD + "\ndef f(df: pd.DataFrame) -> pd.DataFrame:\n    return df.groupby('team_id', as_index=False).agg(pts=('pts', 'sum'))\n")
w = PD + "\ndef f(df: pd.DataFrame) -> pd.DataFrame:\n    out = df.copy()\n    out['pts'] = out['pts'].fillna({v})\n    return out\n"
add("N11", "mutation", "pandas", "scores", w.format(v=0), w.format(v=-1))
w = PL + "\ndef f(df: pl.DataFrame) -> pl.DataFrame:\n    return df.filter(pl.col('pts') {op} 10)\n"
add("N12", "mutation", "polars", "scores", w.format(op=">"), w.format(op=">="))
add("K09", "control", "polars", "scores", w.format(op=">"),
    PL + "\ndef f(df: pl.DataFrame) -> pl.DataFrame:\n    return df.filter(pl.col('pts').gt(10))\n")
