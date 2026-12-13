"""Declared constraints for pandas/Polars functions: not_null, unique, unique_together, min and min_rows, per frame.

A schema that declares more than `col=kind` lets the check separate LEGAL inputs (frames the data can really hold) from
ILLEGAL ones (a NULL in a not_null column, two rows with one unique key, a value under `min`, fewer rows than `min_rows`).
Legal inputs are the primary track. Inputs that break a declared constraint run afterwards as a second track; a difference
found only there gives PASS with a caveat (or ILLEGAL_INPUT when the legal search was too small to trust), never a plain FAIL.

Format (JSON file passed as --schema, a JSON string, or `SCHEMA = {...}` in the module; frame names are the function's
frame parameters; a single frame may be given without its name):

    {"orders":  {"columns": {"id": {"dtype": "int", "not_null": true, "unique": true},
                             "qty": {"dtype": "float", "min": 0.0}},
                 "unique_together": [["id", "qty"]], "min_rows": 1},
     "lookup":  {"columns": {"id": {"dtype": "int", "not_null": true, "unique": true}}}}

Semantics (each has a unit test in tests/test_declared.py):
  * not_null forbids None AND NaN: this tool treats NaN as NULL on every stack (equiv/types.py).
  * unique and unique_together ignore keys with a NULL in them (several NULLs never collide, as in SQL).
  * min applies to non-null numeric cells (NaN is not compared); it is a lower bound, inclusive.
  * A declared column that is missing from a frame is an illegal input; so is an empty frame when min_rows > 0.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from .adapter import KINDS, Table


class DeclaredError(ValueError):
    """The declared schema is malformed."""


@dataclass
class FrameDecl:
    kinds: dict                      # column -> kind
    not_null: list = field(default_factory=list)
    unique: list = field(default_factory=list)            # single columns
    unique_together: list = field(default_factory=list)   # [[col, ...], ...]
    minimum: dict = field(default_factory=dict)           # column -> lower bound
    min_rows: int = 0

    def keys(self) -> list:
        """Every uniqueness key: single columns first, then the composite ones."""
        return [[c] for c in self.unique] + [list(k) for k in self.unique_together]

    def to_json(self) -> dict:
        cols = {}
        for c, k in self.kinds.items():
            d = {"dtype": k, "not_null": c in self.not_null, "unique": c in self.unique, "min": self.minimum.get(c)}
            cols[c] = d
        return {"columns": cols, "unique_together": [list(k) for k in self.unique_together], "min_rows": self.min_rows}


@dataclass
class Declared:
    frames: dict   # frame name ("" for an unnamed single frame) -> FrameDecl

    def kinds(self) -> dict:
        """One flat {column: kind}; the same column name must have the same kind in every frame."""
        out: dict = {}
        for name, f in self.frames.items():
            for c, k in f.kinds.items():
                if c in out and out[c] != k:
                    raise DeclaredError(f"column {c!r} is {out[c]} in one frame and {k} in frame {name!r}; "
                                        "give it one kind (the check converts frames by column name)")
                out[c] = k
        return out

    def to_json(self) -> dict:
        return {n: f.to_json() for n, f in self.frames.items()}

    def resolve(self, frame_params: list) -> dict:
        """{frame parameter name: FrameDecl}. Names must match the function's frame parameters; one unnamed frame
        is bound to the first. Raises DeclaredError on a name that is not a parameter."""
        if list(self.frames) == [""]:
            return {frame_params[0]: self.frames[""]} if frame_params else {}
        unknown = [n for n in self.frames if n not in frame_params]
        if unknown:
            raise DeclaredError(f"declared frame(s) {unknown} are not frame parameters of the function ({frame_params})")
        return {n: self.frames[n] for n in frame_params if n in self.frames}


def _frame(name: str, spec: dict) -> FrameDecl:
    cols = spec.get("columns")
    if not isinstance(cols, dict) or not cols:
        raise DeclaredError(f"frame {name!r}: 'columns' must be a non-empty object")
    f = FrameDecl(kinds={})
    for c, d in cols.items():
        if isinstance(d, str):
            d = {"dtype": d}
        kind = d.get("dtype")
        if kind not in KINDS:
            raise DeclaredError(f"frame {name!r} column {c!r}: unknown dtype {kind!r}; expected one of {', '.join(KINDS)}")
        f.kinds[str(c)] = kind
        if d.get("not_null"):
            f.not_null.append(str(c))
        if d.get("unique"):
            f.unique.append(str(c))
        if d.get("min") is not None:
            if isinstance(d["min"], bool) or not isinstance(d["min"], (int, float)):
                raise DeclaredError(f"frame {name!r} column {c!r}: min must be a number")
            f.minimum[str(c)] = d["min"]
    for key in spec.get("unique_together") or []:
        if not isinstance(key, (list, tuple)) or not key or any(c not in f.kinds for c in key):
            raise DeclaredError(f"frame {name!r}: unique_together {key!r} must list declared columns")
        f.unique_together.append([str(c) for c in key])
    mr = spec.get("min_rows", 0) or 0
    if not isinstance(mr, int) or isinstance(mr, bool) or mr < 0:
        raise DeclaredError(f"frame {name!r}: min_rows must be a non-negative integer")
    f.min_rows = mr
    return f


def looks_declared(spec) -> bool:
    if isinstance(spec, dict):
        return bool(spec) and (isinstance(spec.get("columns"), dict)
                               or all(isinstance(v, dict) and isinstance(v.get("columns"), dict) for v in spec.values()))
    return False


def parse_declared(spec) -> Declared | None:
    """A Declared from a dict, a JSON string or a path to a .json file; None when `spec` is the plain `col=kind` form."""
    if isinstance(spec, str):
        text = spec.strip()
        if text.startswith("{"):
            try:
                spec = json.loads(text)
            except ValueError as exc:
                raise DeclaredError(f"the schema is not valid JSON: {exc}")
        elif text.lower().endswith(".json") and Path(text).is_file():
            try:
                spec = json.loads(Path(text).read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise DeclaredError(f"cannot read the schema file {text}: {exc}")
        else:
            return None
    if not looks_declared(spec):
        return None
    if isinstance(spec.get("columns"), dict):
        return Declared({"": _frame("", spec)})
    return Declared({str(n): _frame(str(n), s) for n, s in spec.items()})


# --- legality ---------------------------------------------------------------------------------------------------------

def _missing(v) -> bool:
    return v is None or (isinstance(v, float) and math.isnan(v)) or type(v).__name__ == "NaTType"


def _key_cell(v):
    if isinstance(v, float):
        return 0.0 if v == 0 else v
    return v


def frame_breaks(name: str, f: FrameDecl, t: Table | None) -> list:
    """The declared constraints one frame breaks (empty list = legal). None (an optional frame) is legal."""
    if t is None:
        return []
    out = []
    cols = list(t.columns)
    missing = [c for c in f.kinds if c not in cols]
    if missing:
        out.append(f"{name}: declared column(s) {', '.join(missing)} missing")
    if len(t.rows) < f.min_rows:
        out.append(f"{name}: fewer than min_rows={f.min_rows} rows")
    idx = {c: cols.index(c) for c in f.kinds if c in cols}
    for c in f.not_null:
        if c in idx and any(_missing(r[idx[c]]) for r in t.rows):
            out.append(f"{name}.{c} not_null")
    for c, lo in f.minimum.items():
        if c in idx:
            try:
                if any((not _missing(r[idx[c]])) and r[idx[c]] < lo for r in t.rows):
                    out.append(f"{name}.{c} min={lo}")
            except TypeError:
                pass
    for key in f.keys():
        if any(c not in idx for c in key):
            continue
        seen = set()
        for r in t.rows:
            cell = tuple(r[idx[c]] for c in key)
            if any(_missing(v) for v in cell):
                continue
            cell = tuple(_key_cell(v) for v in cell)
            if cell in seen:
                out.append(f"{name}({', '.join(key)}) " + ("unique" if len(key) == 1 else "unique_together"))
                break
            seen.add(cell)
    return out


def breaks(resolved: dict, names: list, frames: list) -> list:
    """Every declared constraint this frame set breaks; `names` are the frame parameters, `frames` their tables."""
    out = []
    for n, t in zip(names, frames):
        if n in resolved:
            out += frame_breaks(n, resolved[n], t)
    return out


# --- repair -----------------------------------------------------------------------------------------------------------

_FILL = {"int": 1, "float": 1.0, "str": "a", "bool": True, "date": date(2024, 1, 1),
         "timestamp": datetime(2024, 1, 1), "decimal": Decimal("1")}


def _bump(v, kind: str, step: int):
    if kind == "int" and isinstance(v, int) and not isinstance(v, bool):
        return v + step
    if kind == "float" and isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v) + step
    if kind == "str" and isinstance(v, str):
        return f"{v}_{step}"
    if kind == "decimal" and isinstance(v, Decimal):
        return v + step
    if kind == "date" and isinstance(v, date) and not isinstance(v, datetime):
        return v + timedelta(days=step)
    if kind == "timestamp" and isinstance(v, datetime):
        return v + timedelta(days=step)
    return None


def repair_frame(f: FrameDecl, t: Table | None) -> Table | None:
    """The same frame made legal (None when it cannot be): NULLs in not_null columns take an ordinary value, values under
    min are raised to min, repeated keys get a new value, too few rows are padded. Never touches nullable columns."""
    if t is None:
        return None
    cols = list(t.columns)
    if any(c not in cols for c in f.kinds):
        return None
    idx = {c: cols.index(c) for c in f.kinds}
    rows = [list(r) for r in t.rows]
    try:
        for c in f.not_null:
            j = idx[c]
            fill = next((r[j] for r in rows if not _missing(r[j])), _FILL.get(f.kinds[c]))
            for r in rows:
                if _missing(r[j]):
                    r[j] = fill
        for c, lo in f.minimum.items():
            j = idx[c]
            for r in rows:
                if not _missing(r[j]) and r[j] < lo:
                    r[j] = type(r[j])(lo) if isinstance(r[j], (int, float)) and not isinstance(r[j], bool) else lo
        for key in f.keys():
            last = key[-1]
            j = idx[last]
            seen = set()
            for r in rows:
                for step in range(1, 200):
                    cell = tuple(r[idx[c]] for c in key)
                    if any(_missing(v) for v in cell) or tuple(_key_cell(v) for v in cell) not in seen:
                        break
                    new = _bump(r[j], f.kinds[last], step)
                    if new is None:
                        return None
                    r[j] = new
                else:
                    return None
                cell = tuple(r[idx[c]] for c in key)
                if not any(_missing(v) for v in cell):
                    seen.add(tuple(_key_cell(v) for v in cell))
        while len(rows) < f.min_rows:
            if not rows:
                return None
            r = list(rows[-1])
            for key in f.keys():
                j = idx[key[-1]]
                new = _bump(r[j], f.kinds[key[-1]], len(rows) + 1)
                if new is None:
                    return None
                r[j] = new
            rows.append(r)
        out = Table(cols, [tuple(r) for r in rows])
    except Exception:
        return None
    return out if not frame_breaks("", f, out) else None


def repair(resolved: dict, names: list, frames: list) -> list | None:
    """The frame set made legal, or None."""
    out = []
    for n, t in zip(names, frames):
        if n in resolved and t is not None:
            r = repair_frame(resolved[n], t)
            if r is None:
                return None
            out.append(r)
        else:
            out.append(t)
    return out


# --- input sets -------------------------------------------------------------------------------------------------------

class FrameSet(Table):
    """One generated input of a function with several frame parameters: `frames` in parameter order. As a Table it
    shows the first frame, so code that handles one table keeps working; the engine and the proof read `frames`."""

    def __init__(self, frames: list, label: str = ""):
        first = frames[0]
        super().__init__(list(first.columns), list(first.rows))
        self.frames = list(frames)
        self.label = label


def frames_of(inp) -> list:
    return list(inp.frames) if isinstance(inp, FrameSet) else [inp]


def _align_keys(frames: list) -> list:
    """Later frames take the first frame's values for same-named columns (cycled), so joins find matching keys."""
    if len(frames) < 2 or not frames[0].rows:
        return frames
    base = frames[0]
    out = [base]
    for t in frames[1:]:
        if t is None or not t.rows:
            out.append(t)
            continue
        shared = [c for c in t.columns if c in base.columns]
        rows = []
        for i, r in enumerate(t.rows):
            r = list(r)
            src = base.rows[i % len(base.rows)]
            for c in shared:
                r[t.columns.index(c)] = src[base.columns.index(c)]
            rows.append(tuple(r))
        out.append(Table(list(t.columns), rows))
    return out


def build_inputs(adapter, decl: Declared, names: list, n: int, sample=None):
    """(legal FrameSets, [(illegal FrameSet, breaks)], repaired count). Each frame is generated from its own declared
    kinds with the adapter's generator; frames are paired by position and again with matching keys; every set is checked,
    and an illegal one is also offered as a repaired copy to the legal track (never dropped from the illegal track)."""
    resolved = decl.resolve(names)
    per_frame = {}
    for nme in names:
        if nme in resolved:
            per_frame[nme] = adapter.make_inputs(dict(resolved[nme].kinds), sample, n)
    if not per_frame:
        return [], [], 0
    depth = max(len(v) for v in per_frame.values())
    sets = []
    for j in range(depth):
        sets.append(([per_frame[nme][j % len(per_frame[nme])] if nme in per_frame else None for nme in names], f"set {j}"))
    if len(names) > 1:
        for j in range(depth):
            frames = [per_frame[nme][j % len(per_frame[nme])] if nme in per_frame else None for nme in names]
            sets.append((_align_keys(frames), f"set {j}, keys aligned"))
    legal, illegal, repaired, seen = [], [], 0, set()

    def digest(frames):
        return json.dumps([None if t is None else [t.columns, [list(r) for r in t.rows]] for t in frames], default=repr)

    for frames, label in sets:
        why = breaks(resolved, names, frames)
        if not why:
            if digest(frames) not in seen:
                seen.add(digest(frames))
                legal.append(FrameSet(frames, label))
            continue
        illegal.append((FrameSet(frames, label), why))
        fixed = repair(resolved, names, frames)
        if fixed is not None and digest(fixed) not in seen:
            seen.add(digest(fixed))
            legal.append(FrameSet(fixed, label + " (repaired to satisfy declared constraints)"))
            repaired += 1
    return legal, illegal, repaired


# --- the legality hook used by callargs.frame_variants ------------------------------------------------------------------

_HOOK: list = []


def set_filter(resolved: dict | None, names: list | None) -> None:
    """While set, every extra frame variant is repaired to legality or dropped (see callargs.frame_variants)."""
    _HOOK.clear()
    if resolved:
        _HOOK.append((resolved, list(names or [])))


def filter_variants(variants: list) -> list:
    if not _HOOK:
        return variants
    resolved, names = _HOOK[0]
    out = []
    for v in variants:
        frames = list(v)
        if not breaks(resolved, names, frames):
            out.append(v)
            continue
        fixed = repair(resolved, names, frames)
        if fixed is not None:
            out.append(fixed)
    return out
