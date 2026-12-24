"""Optional per-column constraints for a Python SCHEMA, and the one legality check generated frames go through.

    SCHEMA = {"id": {"kind": "int", "not_null": True, "unique": True}, "qty": {"kind": "int", "min": 0}, "note": "str"}
    SCHEMA = {"orders": {"id": {"kind": "int", "unique": True}, ...}, "promos": {...}}   # one dict per frame parameter

A column is a kind string (as before) or a dict with "kind" and optional not_null / unique / min. A per-table SCHEMA is keyed by
the function's frame parameter names. The old flat form stays valid and declares nothing.
Frames that break a declared constraint are repaired where possible (a NULL gets an ordinary value, a repeated value is
changed) or left out; the unconstrained run happens separately and a divergence found only there is ILLEGAL_INPUT (engine.py).
NaN counts as missing, as pandas does."""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from decimal import Decimal

_OPTS = {"kind", "not_null", "unique", "min", "max", "isin"}
KINDS = ("int", "float", "str", "bool", "date", "timestamp", "decimal")


def _is_col_spec(v) -> bool:
    return isinstance(v, str) or (isinstance(v, dict) and isinstance(v.get("kind"), str) and v["kind"] in KINDS and set(v) <= _OPTS)


def split_spec(spec):
    """(kinds {col: kind}, constraints {table_key: {col: {not_null, unique, min}}}). Table key '*' = every frame.
    Anything that is not a dict (a 'a=int,b=str' string) declares no constraints and is returned as given."""
    if not isinstance(spec, dict):
        return spec, {}
    if all(_is_col_spec(v) for v in spec.values()):
        kinds, cons = {}, {}
        for c, v in spec.items():
            kinds[str(c)] = v if isinstance(v, str) else v["kind"]
            opts = {k: v[k] for k in ("not_null", "unique", "min", "max", "isin") if isinstance(v, dict) and k in v and v[k] is not None and v[k] is not False}
            if opts:
                cons[str(c)] = opts
        return kinds, ({"*": cons} if cons else {})
    if all(isinstance(v, dict) and v and all(_is_col_spec(x) for x in v.values()) for v in spec.values()):
        kinds, cons = {}, {}
        for t, cols in spec.items():
            k, c = split_spec(cols)
            for col, kind in k.items():
                kinds.setdefault(col, kind)
            if c:
                cons[str(t)] = c["*"]
        return kinds, cons
    return spec, {}   # not a recognised shape: parse_schema reports it


def _null(v) -> bool:
    return v is None or (isinstance(v, float) and math.isnan(v))


def table_breaks(columns: list[str], rows: list[tuple], colcons: dict) -> list[str]:
    found = []
    for c, o in colcons.items():
        if c not in columns:
            continue
        j = columns.index(c)
        vals = [r[j] for r in rows]
        if o.get("not_null") and any(_null(v) for v in vals):
            found.append(f"{c} not_null")
        if o.get("unique"):
            seen = [v for v in vals if not _null(v)]
            if len(seen) != len(set(seen)):
                found.append(f"{c} unique")
        if "min" in o and any((not _null(v)) and isinstance(v, (int, float, Decimal)) and not isinstance(v, bool) and v < o["min"] for v in vals):
            found.append(f"{c} min {o['min']}")
        if "max" in o and any((not _null(v)) and isinstance(v, (int, float, Decimal)) and not isinstance(v, bool) and v > o["max"] for v in vals):
            found.append(f"{c} max {o['max']}")
        if "isin" in o and any((not _null(v)) and v not in o["isin"] for v in vals):
            found.append(f"{c} isin")
    return found


def _for_frame(cons: dict, param: str | None) -> dict:
    out = dict(cons.get("*", {}))
    out.update(cons.get(param, {}) if param is not None else {})
    return out


def frames_break(frames: list, params: list[str], cons: dict) -> list[str]:
    found = []
    for i, t in enumerate(frames):
        if t is None:
            continue
        p = params[i] if i < len(params) else None
        found += [f"{p or 'frame'}.{x}" for x in table_breaks(list(t.columns), list(t.rows), _for_frame(cons, p))]
    return found


def _bump(v, step: int):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float, Decimal)):
        return v + step
    if isinstance(v, str):
        return f"{v}_{step}"
    if isinstance(v, datetime):
        return v + timedelta(days=step)
    if isinstance(v, date):
        return v + timedelta(days=step)
    return None


def repair_table(table, colcons: dict, kinds: dict):
    """A legal copy of the table, or None when it cannot be made legal."""
    from .adapter import Table
    cols = list(table.columns)
    rows = [list(r) for r in table.rows]
    try:
        for c, o in colcons.items():
            if c not in cols:
                continue
            j = cols.index(c)
            if "min" in o:
                for r in rows:
                    if not _null(r[j]) and isinstance(r[j], (int, float, Decimal)) and not isinstance(r[j], bool) and r[j] < o["min"]:
                        r[j] = type(r[j])(o["min"]) if not isinstance(r[j], Decimal) else Decimal(str(o["min"]))
            if "max" in o:
                for r in rows:
                    if not _null(r[j]) and isinstance(r[j], (int, float, Decimal)) and not isinstance(r[j], bool) and r[j] > o["max"]:
                        r[j] = type(r[j])(o["max"]) if not isinstance(r[j], Decimal) else Decimal(str(o["max"]))
            if o.get("isin"):
                allowed = list(o["isin"])
                for k, r in enumerate(rows):
                    if not _null(r[j]) and r[j] not in allowed:
                        r[j] = allowed[k % len(allowed)]   # cycles through the allowed values so they still vary
            if o.get("not_null"):
                fill = next((r[j] for r in rows if not _null(r[j])), None)
                if fill is None:
                    fill = {"int": 1, "float": 1.0, "str": "a", "bool": True, "date": date(2024, 1, 1),
                            "timestamp": datetime(2024, 1, 1), "decimal": Decimal("1")}.get(kinds.get(c, "int"))
                    if "min" in o and isinstance(fill, (int, float)) and fill < o["min"]:
                        fill = type(fill)(o["min"])
                for r in rows:
                    if _null(r[j]):
                        r[j] = fill
            if o.get("unique"):
                seen = set()
                for r in rows:
                    v = r[j]
                    step = 0
                    while not _null(v) and v in seen:
                        step += 1
                        v = _bump(r[j], step)
                        if v is None or step > 100:
                            return None
                    r[j] = v
                    if not _null(v):
                        seen.add(v)
        out = Table(cols, [tuple(r) for r in rows])
        return out if not table_breaks(cols, out.rows, colcons) else None
    except Exception:
        return None


def repair_frames(frames: list, params: list[str], cons: dict, kinds: dict):
    """Frames made legal, or None (leave the frame set out)."""
    out = []
    for i, t in enumerate(frames):
        if t is None:
            out.append(None)
            continue
        cc = _for_frame(cons, params[i] if i < len(params) else None)
        if not cc or not table_breaks(list(t.columns), list(t.rows), cc):
            out.append(t)
            continue
        fixed = repair_table(t, cc, kinds)
        if fixed is None:
            return None
        out.append(fixed)
    return out


def from_pandera(spec: str) -> dict:
    """SCHEMA dict read from a pandera DataFrameSchema in the project: `pandera:path/to/file.py[:NAME]` (first schema when no name).

    Read from the source (nothing is imported or run): column dtype, `nullable` (pandera's default is False, so not_null),
    `unique`, bounds from Check.gt / ge / le / lt / in_range and isin when the list is literal or defined in the same file.
    Regex, cross-column checks and lists imported from elsewhere are NOT enforced here: a witness outside them can still appear, so the result keeps saying so (see PANDERA_LIMIT)."""
    import ast
    from pathlib import Path
    body = spec[len("pandera:"):] if spec.startswith("pandera:") else spec
    path, _, name = body.partition(":")
    if len(path) == 1 and name[:1] in ("\\", "/"):   # a Windows drive letter
        path, _, name = body.partition(":")[0] + ":" + name, "", ""
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    found = None
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call) and getattr(node.value.func, "attr", getattr(node.value.func, "id", "")) == "DataFrameSchema":
            targets = [t.id for t in node.targets if isinstance(t, ast.Name)]
            if not name or name in targets:
                found = node.value
                break
    if found is None or not found.args or not isinstance(found.args[0], ast.Dict):
        raise ValueError(f"no pandera DataFrameSchema{' named ' + name if name else ''} with a column dict in {path}")

    def kind_of(n) -> str | None:
        text = ast.unparse(n).strip("'\"").lower()
        for key, kind in (("datetime", "timestamp"), ("timestamp", "timestamp"), ("date", "date"), ("int", "int"), ("float", "float"),
                          ("bool", "bool"), ("decimal", "decimal"), ("str", "str"), ("object", "str")):
            if key in text:
                return kind
        return None

    def number(n):
        try:
            return ast.literal_eval(n)
        except Exception:
            return None

    out: dict = {}
    for key, val in zip(found.args[0].keys, found.args[0].values):
        col = number(key)
        if not isinstance(col, str) or not isinstance(val, ast.Call):
            continue
        kind = kind_of(val.args[0]) if val.args else None
        for kw in val.keywords:
            if kw.arg == "dtype":
                kind = kind_of(kw.value)
        if kind is None:
            continue
        spec_c: dict = {"kind": kind}
        nullable = next((kw.value for kw in val.keywords if kw.arg == "nullable"), None)
        if not (isinstance(nullable, ast.Constant) and nullable.value is True):
            spec_c["not_null"] = True
        if any(kw.arg == "unique" and isinstance(kw.value, ast.Constant) and kw.value.value is True for kw in val.keywords):
            spec_c["unique"] = True
        checks = [a for a in val.args[1:] if isinstance(a, ast.Call)] + [kw.value for kw in val.keywords if kw.arg == "checks" and isinstance(kw.value, ast.Call)]
        for chk in checks:
            fn = getattr(chk.func, "attr", "")
            arg = number(chk.args[0]) if chk.args else None
            if fn == "isin" and chk.args:
                vals = number(chk.args[0])
                if vals is None and isinstance(chk.args[0], ast.Name):   # a list defined in the same file
                    for a in ast.walk(tree):
                        if isinstance(a, ast.Assign) and any(isinstance(t, ast.Name) and t.id == chk.args[0].id for t in a.targets):
                            vals = number(a.value)
                if isinstance(vals, (list, tuple, set)) and vals and all(isinstance(v, (str, int, float)) and not isinstance(v, bool) for v in vals):
                    spec_c["isin"] = list(vals)
                continue
            if not isinstance(arg, (int, float)) or isinstance(arg, bool) or kind not in ("int", "float", "decimal"):
                continue
            if fn == "in_range":
                spec_c["min"] = arg
                hi = number(chk.args[1]) if len(chk.args) > 1 else None
                if isinstance(hi, (int, float)) and not isinstance(hi, bool):
                    spec_c["max"] = hi
            elif fn in ("le", "less_than_or_equal_to", "lt", "less_than"):
                spec_c["max"] = arg if fn in ("le", "less_than_or_equal_to") else (arg - 1 if kind == "int" and isinstance(arg, int) else arg - 1e-6)
            elif fn in ("ge", "greater_than_or_equal_to"):
                spec_c["min"] = arg
            elif fn in ("gt", "greater_than"):
                spec_c["min"] = arg + 1 if kind == "int" and isinstance(arg, int) else arg + 1e-6
        out[col] = spec_c if len(spec_c) > 1 else kind
    if not out:
        raise ValueError(f"the pandera schema in {path} has no column this check can read")
    return out


PANDERA_LIMIT = "pandera rules read: dtype, nullable, unique, bounds, isin (a list written in the file); regex, cross-column checks and imported lists are not enforced"
