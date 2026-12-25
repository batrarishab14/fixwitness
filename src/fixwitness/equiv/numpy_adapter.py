"""numpy adapter for `fixwitness upgrade numpy`.

The artifact is a function ``file.py:function`` that takes one dict ``{column: 1-D ndarray}`` built from the
generated table (int -> int64, float -> float64, str -> object, bool -> bool, date/timestamp -> datetime64[us]).
It returns an ndarray, a NumPy or Python scalar, or a dict of equal-length 1-D arrays.

Each output element becomes a row with the columns ``value`` and ``dtype``. The dtype is part of what the code
returns: numpy 2 changed the promotion of NumPy scalars with arrays (NEP 50), and some results keep their values
while their dtype changes. A dtype change is therefore a difference, as is a value change.
"""

from __future__ import annotations

from .adapter import Table, Unrepresentable, register


def _to_numpy_columns(table: Table, schema: dict | None):
    import numpy as np
    kinds = schema or {}
    cols = {}
    for i, c in enumerate(table.columns):
        vals = [r[i] for r in table.rows]
        kind = kinds.get(c, "str")
        try:
            if kind == "int":
                if any(v is None for v in vals):
                    cols[c] = np.array([np.nan if v is None else v for v in vals], dtype="float64")
                else:
                    cols[c] = np.array(vals, dtype="int64")
            elif kind == "float":
                cols[c] = np.array([np.nan if v is None else v for v in vals], dtype="float64")
            elif kind == "bool":
                cols[c] = np.array([bool(v) for v in vals], dtype=bool)
            elif kind in ("date", "timestamp"):
                cols[c] = np.array([np.datetime64(v, "us") if v is not None else np.datetime64("NaT")
                                    for v in vals], dtype="datetime64[us]")
            else:
                cols[c] = np.array(vals, dtype=object)
        except (OverflowError, ValueError, TypeError) as exc:
            raise Unrepresentable(f"{type(exc).__name__}: {exc}") from exc
    return cols


def _rows_of(arr):
    import numpy as np
    arr = np.asarray(arr)
    dt = str(arr.dtype)
    if arr.ndim > 1:   # flattened, (4,) and (2, 2) would hold the same rows: the shape is part of what the code returns
        dt += f" shape={tuple(arr.shape)}"
    flat = arr.reshape(-1) if arr.ndim else arr.reshape(1)
    return [(_py(v), dt) for v in flat]


def _py(v):
    import numpy as np
    if isinstance(v, np.generic):
        if np.issubdtype(type(v), np.datetime64):
            return str(v)
        return v.item()
    return v


def to_table(result) -> Table:
    import numpy as np
    if isinstance(result, dict):
        names, cols = [], []
        for k, arr in result.items():
            rows = _rows_of(arr)
            names += [str(k), f"{k}:dtype"]
            cols.append(rows)
        if not cols:
            return Table(["value", "dtype"], [])
        n = len(cols[0])
        if any(len(c) != n for c in cols):
            raise ValueError("dict result must hold arrays of equal length")
        return Table(names, [tuple(x for pair in row for x in pair) for row in zip(*cols)])
    if isinstance(result, (np.ndarray, np.generic)):
        return Table(["value", "dtype"], _rows_of(result))
    if isinstance(result, (list, tuple)):
        return Table(["value", "dtype"], _rows_of(np.asarray(result)))
    return Table(["value", "dtype"], [(_py(result), type(result).__name__)])


class NumpyAdapter:
    name = "numpy"

    def __init__(self):
        self.schema: dict = {}
        self.fn = None

    def detect(self, path: str) -> bool:
        return False

    def load(self, path: str, side: str):
        from .pandas_adapter import _split, _pick
        import importlib.util
        file, func = _split(path)
        spec = importlib.util.spec_from_file_location("fixwitness_numpy_artifact", file)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.fn = _pick(mod, func, file)
        return self.fn

    def run(self, artifact, inputs: list[Table]) -> Table:
        cols = _to_numpy_columns(inputs[0], self.schema)
        return to_table(artifact(cols))
