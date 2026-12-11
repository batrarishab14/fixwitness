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

from .adapter import Table, Unrepresentable, register
from .generate import generate_inputs, source_literals

INDEX_MODES = ("default", "reversed", "shuffled", "offset", "duplicate")
_IMPORT = re.compile(r"^\s*(?:from|import)\s+pandas\b", re.M)


_SPARK_IMPORT = re.compile(r"^\s*(?:from|import)\s+pyspark\b", re.M)


def _has_module(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _claims(text: str) -> bool:
    """Imports this library and not PySpark (a file that uses PySpark is the PySpark adapter's, as in `check`)."""
    return bool(_IMPORT.search(text)) and not _SPARK_IMPORT.search(text)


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
    """A DataFrame for one generated table. Raises Unrepresentable when pandas cannot hold a value
    (a date past pandas' range, an int past 64 bits); the engine then skips that input."""
    import pandas as pd
    try:
        return _to_frame(table, schema, index_mode, pd)
    except (OverflowError, ValueError, TypeError) as exc:
        raise Unrepresentable(f"{type(exc).__name__}: {exc}") from exc


def _to_frame(table, schema, index_mode, pd):
    df = pd.DataFrame(list(table.rows), columns=list(table.columns))
    for c, kind in (schema or {}).items():
        if c not in df.columns:
            continue
        i = list(table.columns).index(c)
        col = [r[i] for r in table.rows]
        if kind == "timestamp":
            df[c] = pd.to_datetime(df[c], utc=True)  # naive values are read as UTC
        elif kind == "date":
            df[c] = pd.to_datetime(df[c])
        elif kind == "int":
            # build from the exact Python ints: going through float64 loses 64-bit values
            has_null = any(v is None for v in col)
            arr = pd.array(col, dtype="Int64")
            df[c] = arr if has_null else arr.to_numpy(dtype="int64")
        elif kind == "float":
            df[c] = df[c].astype("float64")
    df.index = _labels(index_mode, len(df))
    return df


def _ndarray_to_table(arr) -> Table | None:
    if type(arr).__module__.startswith("numpy") and hasattr(arr, "ndim") and hasattr(arr, "tolist"):
        if arr.ndim == 0:
            return Table(["value"], [(_py(arr.item()),)])
        if arr.ndim == 1:
            return Table(["value"], [(_py(v),) for v in arr.tolist()])
        if arr.ndim == 2:
            cols = [str(i) for i in range(arr.shape[1])]
            return Table(cols, [tuple(_py(v) for v in row) for row in arr.tolist()])
    return None


def to_table(result) -> Table:
    arr_table = _ndarray_to_table(result)
    if arr_table is not None:
        return arr_table
    import pandas as pd
    if isinstance(result, pd.Series):
        result = result.to_frame(result.name if result.name is not None else "value")
    if isinstance(result, pd.DataFrame):
        df = result
        has_named_or_multi = isinstance(df.index, pd.MultiIndex) or any(n is not None for n in df.index.names)
        has_nondefault = not (
            isinstance(df.index, pd.RangeIndex)
            and df.index.start == 0
            and df.index.step == 1
            and df.index.name is None
        ) and list(df.index) != list(range(len(df)))
        if has_named_or_multi or has_nondefault:
            if "index" in df.columns and df.index.name is None and not isinstance(df.index, pd.MultiIndex):
                df = df.copy()
                df.index.name = "__index__"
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


def _split(path: str) -> tuple[str, str | None]:
    file, sep, func = path.rpartition(":")
    if sep and file and not (len(file) == 1 and func.startswith(("\\", "/"))):  # not a drive letter
        return file, func
    return path, None


def _pick(mod, func: str | None, file: str):
    if func:
        return getattr(mod, func)
    fns = [f for n, f in vars(mod).items()
           if inspect.isfunction(f) and f.__module__ == mod.__name__ and not n.startswith("_")]
    if len(fns) != 1:
        names = ", ".join(f.__name__ for f in fns) or "none"
        raise ValueError(f"{file} defines {len(fns)} public functions ({names}); write FILE.py:FUNCTION")
    return fns[0]


_TIME = re.compile(r"(date|time|_at$|^ts$|_ts$|timestamp)", re.I)
_KEYISH = re.compile(r"(^id$|_id$|name|group|key|type|status|code|city|country|category|label)", re.I)
_LITERALS = [
    re.compile(r"\[\s*[\"']([A-Za-z_]\w*)[\"']\s*\]"),                 # df["x"]
    re.compile(r"\[\s*\[([^\]]*)\]\s*\]"),                             # df[["x", "y"]]
    re.compile(r"(?:groupby|sort_values|drop_duplicates|merge|pivot_table)\(([^)]*)\)"),
    re.compile(r"\b(?:on|by|subset|columns|index|values|key)\s*=\s*(\[[^\]]*\]|[\"'][^\"']+[\"'])"),
    re.compile(r"\.(?:agg|aggregate)\(\s*\{([^}]*)\}"),
]
_STR = re.compile(r"[\"']([A-Za-z_]\w*)[\"']")


def guess_schema(source: str) -> dict:
    cols: dict[str, str] = {}
    keys = set()
    for rx in _LITERALS:
        for m in rx.finditer(source):
            chunk = m.group(1)
            for name in _STR.findall(chunk) or ([chunk] if re.fullmatch(r"[A-Za-z_]\w*", chunk) else []):
                if name in ("sum", "mean", "max", "min", "count", "first", "last", "inner", "left", "right", "outer"):
                    continue
                cols.setdefault(name, "int")
                if rx.pattern.startswith("(?:groupby"):
                    keys.add(name)
    for c in cols:
        cols[c] = "timestamp" if _TIME.search(c) else "str" if (c in keys or _KEYISH.search(c)) else "int"
    return cols


class PandasAdapter:
    name = "pandas"

    def __init__(self, perturb_after: str | None = None):
        self._schema_hint = None
        self.perturb_after = perturb_after
        self.schema: dict = {}

    def detect(self, path: str) -> bool:
        if not _has_module("pandas"):
            return False
        p = Path(path.split(":", 1)[0])
        return p.suffix == ".py" and p.exists() and _claims(p.read_text(encoding="utf-8"))

    def load(self, path: str, side: str) -> _Artifact:
        file, func = _split(path)
        # the adapter is a process-wide singleton: start a new comparison from empty, or literals from earlier files leak into this one
        prev = [] if side == "before" else list(getattr(self, "_literals", []))
        self._literals = list(dict.fromkeys(prev + source_literals(file)))
        spec = importlib.util.spec_from_file_location(f"fw_pandas_{side}_{abs(hash(file))}", file)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        fn = _pick(mod, func, file)
        self._schema_hint = getattr(mod, "SCHEMA", None)
        mode = self.perturb_after if side == "after" and self.perturb_after else "default"
        return _Artifact(fn, mode, f"{file}:{func}")

    def infer_schema(self, artifact: _Artifact) -> dict:
        """The module's own ``SCHEMA = {"col": "kind"}`` if it has one, else a guess from the code.

        The guess (heuristic, not a type check): columns are the string literals used as
        ``df["x"]``, ``groupby("x")``, ``on="x"``, ``agg({"x": ...})`` and similar; names that look
        like times become timestamp, grouping/join keys and id/name-like names become str,
        everything else int. Wrong guesses are fixed by passing a schema or adding SCHEMA.
        """
        hint = getattr(self, "_schema_hint", None)
        if isinstance(hint, dict) and hint:
            return dict(hint)
        try:
            src = inspect.getsource(artifact.fn)
        except (OSError, TypeError):
            return {}
        return guess_schema(src)

    def make_inputs(self, schema: dict, sample: Table | None, n: int) -> list[Table]:
        self.schema = dict(schema)
        return generate_inputs(schema, sample, n, literals=tuple(getattr(self, "_literals", ())))

    def run(self, artifact: _Artifact, inputs: list[Table]) -> Table:
        frames = [to_frame(t, self.schema, artifact.index_mode) for t in inputs]
        params = [p for p in inspect.signature(artifact.fn).parameters.values()]
        if len(frames) == 1:
            return to_table(artifact.fn(frames[0]))
        names = [p.name for p in params][: len(frames)]
        return to_table(artifact.fn(**dict(zip(names, frames))))


register(PandasAdapter())
