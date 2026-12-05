"""pandas adapter for the equivalence core.

Artifacts are functions addressed as ``path/to/file.py:function`` taking one DataFrame (or the
tables as keyword arguments named after the parameters) and returning a DataFrame, Series or value.

Two uses, one adapter:

* before/after check: ``load(path, "before")`` and ``load(path_after, "after")`` are two versions.
* invariance check: ``PandasAdapter(perturb_after="reversed")`` runs the SAME function on the same
  rows, but with different index labels on the "after" side. A pandas function should not depend
  on index labels unless it says so; GH#59350 is a result that did.

Inputs are built as DataFrames so index labels and tz-aware timestamps are real, then results are
turned back into the core's plain ``Table`` so one rule set compares everything.
"""

from __future__ import annotations

import importlib.util
import inspect
import re
from dataclasses import dataclass
from pathlib import Path

from .adapter import Table, register
from .generate import generate_inputs

INDEX_MODES = ("default", "reversed", "shuffled", "offset", "duplicate")
_IMPORT = re.compile(r"^\s*(?:from|import)\s+pandas\b", re.M)


def _labels(mode: str, n: int) -> list:
    if mode == "default":
        return list(range(n))
    if mode == "reversed":
        return list(range(n - 1, -1, -1))
    if mode == "shuffled":  # deterministic rotation + swap, not random: proofs must replay
        idx = list(range(n))
        idx = idx[n // 2:] + idx[:n // 2]
        return idx[::-1] if n % 2 else idx
    if mode == "offset":
        return list(range(10, 10 + n))
    if mode == "duplicate":
        return [0] * n
    raise ValueError(f"unknown index mode {mode!r}; use one of {', '.join(INDEX_MODES)}")


@dataclass
class _Artifact:
    fn: object
    index_mode: str = "default"
    name: str = ""


def to_frame(table: Table, schema: dict | None, index_mode: str = "default"):
    import pandas as pd
    df = pd.DataFrame(list(table.rows), columns=list(table.columns))
    for c, kind in (schema or {}).items():
        if c not in df.columns:
            continue
        if kind == "timestamp":
            df[c] = pd.to_datetime(df[c], utc=True)  # naive values are read as UTC
        elif kind == "date":
            df[c] = pd.to_datetime(df[c])
        elif kind == "int":
            df[c] = df[c].astype("Int64") if df[c].isna().any() else df[c].astype("int64")
        elif kind == "float":
            df[c] = df[c].astype("float64")
    df.index = _labels(index_mode, len(df))
    return df


def to_table(result) -> Table:
    import pandas as pd
    if isinstance(result, pd.Series):
        result = result.to_frame(result.name if result.name is not None else "value")
    if isinstance(result, pd.DataFrame):
        df = result
        if isinstance(df.index, pd.MultiIndex) or any(n is not None for n in df.index.names):
            df = df.reset_index()
        cols = ["/".join(map(str, c)) if isinstance(c, tuple) else str(c) for c in df.columns]
        rows = [tuple(_py(v) for v in r) for r in df.itertuples(index=False, name=None)]
        return Table(cols, rows)
    return Table(["value"], [(_py(result),)])


def _py(v):
    import pandas as pd
    if v is pd.NA or v is pd.NaT:
        return None
    if isinstance(v, pd.Timestamp):
        return v.to_pydatetime()
    if hasattr(v, "item") and not isinstance(v, (str, bytes)):
        try:
            return v.item()
        except (ValueError, TypeError):
            pass
    return v


def _ordered_inputs(schema: dict) -> list[Table]:
    """Small tables with no nulls, DISTINCT increasing timestamps/numbers and repeated text.

    The core generator's value pools are built for nulls and boundaries; they give a time column
    one instant, so a function that mixes up which row is which can never show it. Here every row
    is told apart and two rows share each text key, so a wrong row-to-label mapping changes results.
    """
    from datetime import date, datetime, timedelta, timezone
    cols = list(schema)
    out = []
    for n in (2, 4):
        rows = []
        for i in range(n):
            row = []
            for c in cols:
                k = schema[c]
                row.append({"int": 100 * (i + 1), "float": 100.0 * (i + 1), "str": "AB"[i // 2 % 2] if n == 4 else "A",
                            "bool": i % 2 == 0, "date": date(2024, 7, 1) + timedelta(days=i),
                            "timestamp": datetime(2024, 7, 30, 0, i, tzinfo=timezone.utc) + timedelta(0)}.get(k, str(i)))
            rows.append(tuple(row))
        out.append(Table(cols, rows))
    return out


class PandasAdapter:
    name = "pandas"

    def __init__(self, perturb_after: str | None = None):
        self.perturb_after = perturb_after
        self.schema: dict = {}

    def detect(self, path: str) -> bool:
        p = Path(path.split(":", 1)[0])
        return p.suffix == ".py" and p.exists() and bool(_IMPORT.search(p.read_text(encoding="utf-8")))

    def load(self, path: str, side: str) -> _Artifact:
        file, _, func = path.rpartition(":")
        if not file:
            raise ValueError("write the artifact as FILE.py:FUNCTION")
        spec = importlib.util.spec_from_file_location(f"fw_pandas_{side}_{abs(hash(file))}", file)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        fn = getattr(mod, func)
        mode = self.perturb_after if side == "after" and self.perturb_after else "default"
        return _Artifact(fn, mode, f"{file}:{func}")

    def make_inputs(self, schema: dict, sample: Table | None, n: int) -> list[Table]:
        self.schema = dict(schema)
        return generate_inputs(schema, sample, n) + _ordered_inputs(schema)

    def run(self, artifact: _Artifact, inputs: list[Table]) -> Table:
        frames = [to_frame(t, self.schema, artifact.index_mode) for t in inputs]
        params = [p for p in inspect.signature(artifact.fn).parameters.values()]
        if len(frames) == 1:
            return to_table(artifact.fn(frames[0]))
        names = [p.name for p in params][: len(frames)]
        return to_table(artifact.fn(**dict(zip(names, frames))))


register(PandasAdapter())
