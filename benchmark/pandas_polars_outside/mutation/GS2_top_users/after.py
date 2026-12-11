from __future__ import annotations
import pandas as pd

RESAMPLE_FREQ = '15min'

def resample_user_jobs(raw: pd.DataFrame, freq: str = RESAMPLE_FREQ) -> tuple[pd.DataFrame, pd.Series]:
    """
    Bucket raw snapshots into freq-wide windows.
    Returns:
        pivot  — wide DataFrame (index=bucket, columns=user, values=max jobs)
        peak   — Series (index=bucket) of the single-user maximum per bucket
    """
    raw = raw.copy()
    raw["bucket"] = raw["timestamp"].dt.floor(freq)
    # Per bucket + user: take the max snapshot value within the window
    bucketed = raw.groupby(["bucket", "user"])["jobs"].max().reset_index()
    pivot = bucketed.pivot(index="bucket", columns="user", values="jobs").fillna(0)
    peak = pivot.max(axis=1)
    return pivot, peak


def top_users_by_peak(pivot: pd.DataFrame, n: int) -> list[str]:
    return pivot.max().nlargest(n, keep="last").index.tolist()
