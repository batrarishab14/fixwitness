"""Check a PySpark function that returns a Column expression (a check rule, a derived column) old vs new.

Such a function takes column names and scalars, not a DataFrame, so there is no data file to find. This
module binds the parameters from the signature and annotations alone, builds small typed DataFrames that
include NULLs and edge values, evaluates `df.select(result)` for the old and the new code (each in its own
process, from its own checkout), and compares names, types and values.

Verdicts: SAME, DIFFERS, UNVERIFIED (with the reason). A function that cannot be bound, a result that is
unstable between two evaluations of the same code (clocks, randomness) and an input where both versions
fail are never counted as agreement. SAME needs at least one input where both versions ran and the result
held two or more distinct non-NULL values (otherwise the check proves nothing and says UNVERIFIED).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SIDE = r'''
import sys, json, importlib, importlib.util, inspect, datetime, warnings
warnings.filterwarnings("ignore")
root, module_path, func = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path[:0] = [root, root + "/src"]
from pyspark.sql import SparkSession, Column
sp = (SparkSession.builder.master("local[1]").config("spark.ui.enabled", "false")
      .config("spark.sql.session.timeZone", "UTC").getOrCreate())
sp.sparkContext.setLogLevel("OFF")
D, T = datetime.date, datetime.datetime
DFS = {"long": ([None, -5, 0, 1, 3, 10, 99], "c bigint", (1, 10)),
       "double": ([None, float("nan"), -0.5, 0.0, 1.0, 2.5, 10.0], "c double", (1, 10)),
       "string": ([None, "", " ", "1", "a", "2024-01-05", "10.0.0.1", "{\"a\": 1}"], "c string", ("a", "1")),
       "date": ([None, D(1970, 1, 1), D(2024, 1, 1), D(2024, 1, 5), D(2030, 1, 1)], "c date", (D(2024, 1, 1), D(2024, 1, 5))),
       "timestamp": ([None, T(1970, 1, 1), T(2024, 1, 1), T(2024, 1, 5, 3), T(2030, 1, 1)], "c timestamp",
                     (T(2024, 1, 1), T(2024, 1, 5)))}

def load():
    rel = module_path[:-3].replace("\\", "/")
    for base in ("", "src/"):
        if rel.startswith(base):
            name = rel[len(base):].replace("/", ".")
            try:
                return importlib.import_module(name)
            except Exception:
                pass
    spec = importlib.util.spec_from_file_location("fw_target", root + "/" + module_path)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m

def dict_keys(f, name):
    """String keys the function's body reads from parameter `name` (name["k"], name.get("k"), g(name, "k"))."""
    import ast, textwrap
    try:
        tree = ast.parse(textwrap.dedent(inspect.getsource(f)))
    except (OSError, TypeError, SyntaxError):
        return []
    keys = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and n.value.id == name \
                and isinstance(n.slice, ast.Constant) and isinstance(n.slice.value, str):
            keys.append(n.slice.value)
        elif isinstance(n, ast.Call):
            if isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name) and n.func.value.id == name \
                    and n.func.attr in ("get", "pop", "setdefault") and n.args \
                    and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str):
                keys.append(n.args[0].value)
            elif len(n.args) >= 2 and isinstance(n.args[0], ast.Name) and n.args[0].id == name \
                    and isinstance(n.args[1], ast.Constant) and isinstance(n.args[1].value, str):
                keys.append(n.args[1].value)
    return list(dict.fromkeys(keys))

def unused(f, name):
    """True when the body never reads parameter `name` (a callback-style signature): any value will do."""
    import ast, textwrap
    try:
        tree = ast.parse(textwrap.dedent(inspect.getsource(f)))
    except (OSError, TypeError, SyntaxError):
        return False
    fn = tree.body[0]
    return not any(isinstance(n, ast.Name) and n.id == name for st in fn.body for n in ast.walk(st))

def bindings(f, lo, hi):
    """(base kwargs, list of variant kwargs) or a string reason it cannot be bound."""
    kw, flips, optional, dicts = {}, [], {}, {}
    for p in inspect.signature(f).parameters.values():
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        a = str(p.annotation).replace("typing.", "").replace("<class '", "").replace("'>", "")
        n = p.name
        has_default = p.default is not p.empty
        if "Column" in a and "list" in a.lower() and not has_default:
            kw[n] = ["c"]
        elif "Column" in a and not has_default:
            kw[n] = "c"
        elif not has_default and (a.startswith("dict") or a.startswith("Dict") or a.startswith("Mapping")
                                  or a.endswith("_empty")) and dict_keys(f, n):
            dicts[n] = dict_keys(f, n)
            kw[n] = {k: "a" for k in dicts[n]}
        elif has_default:
            if a.startswith("bool") or isinstance(p.default, bool):
                flips.append(n)
            elif p.default is None and "Column" not in a:
                optional[n] = hi if n.startswith("max") else lo   # an optional scalar: one variant sets them all
            continue
        elif "bool" in a:
            kw[n] = True; flips.append(n)
        elif a.startswith("int") or a.startswith("float"):
            kw[n] = 1
        elif "list" in a.lower() or a.startswith("Sequence") or a.startswith("tuple"):
            kw[n] = [lo, hi]
        elif a.startswith("str"):
            kw[n] = lo if isinstance(lo, str) else "a"
        elif a in ("datetime.date", "date", "datetime.datetime", "datetime"):
            kw[n] = lo
        elif n in ("min_limit", "min_value", "start", "lower") or n.startswith("min"):
            kw[n] = lo
        elif n in ("max_limit", "max_value", "end", "upper") or n.startswith("max"):
            kw[n] = hi
        elif n.startswith("col") or n.endswith("_col") or n.endswith("_column"):
            kw[n] = "c"
        elif unused(f, n):
            kw[n] = None
        else:
            return "cannot bind parameter " + n + " (annotation " + a + ")"
    variants = [kw] + [dict(kw, **{n: not (kw.get(n, inspect.signature(f).parameters[n].default))}) for n in flips]
    if optional:
        variants.append(dict(kw, **optional))
    cand = ["a", "b", 1]   # config values: a branch that tests for one value is reached by one of these
    if dicts:
        for v in ("b", 1):
            variants.append(dict(kw, **{n: {k: v for k in ks} for n, ks in dicts.items()}))
        flat = [(n, k) for n, ks in dicts.items() for k in ks]
        if len(flat) <= 2:   # every combination of the candidate values
            import itertools
            combos = list(itertools.product(cand, repeat=len(flat)))
        else:                # too many keys for all combinations: three rotations
            combos = [tuple(cand[(i + sh) % 3] for i in range(len(flat))) for sh in (1, 2)]
        for combo in combos:
            pick = dict(zip(flat, combo))
            variants.append(dict(kw, **{n: {k: pick[(n, k)] for k in ks} for n, ks in dicts.items()}))
    return variants

def evaluate(f, df, kw):
    r = f(**kw)
    if not isinstance(r, Column):
        raise TypeError("returned " + type(r).__name__ + ", not a Column")
    out = df.select(r)
    return {"names": out.columns, "type": ",".join(t for _, t in out.dtypes), "rows": [repr(x[0]) for x in out.collect()]}

res = {}
try:
    f = getattr(load(), func)
    res["__params"] = [q.name + ("=" if q.default is not q.empty else "") for q in inspect.signature(f).parameters.values()]
except Exception as e:
    print(json.dumps({"fatal": "import: " + type(e).__name__ + ": " + str(e)[:200]})); sys.exit(0)
for ty, (vals, sch, (lo, hi)) in DFS.items():
    df = sp.createDataFrame([(v,) for v in vals], sch)
    b = bindings(f, lo, hi)
    if isinstance(b, str):
        print(json.dumps({"fatal": b})); sys.exit(0)
    for ansi in ("true", "false"):   # NULL, cast and overflow behaviour depends on this session setting
        sp.conf.set("spark.sql.ansi.enabled", ansi)
        for i, kw in enumerate(b):
            key = ty + "#" + str(i) + ("" if ansi == "true" else "@ansi0")
            try:
                first = evaluate(f, df, kw)
                second = evaluate(f, df, kw)
                first["stable"] = first == second
                res[key] = first
            except Exception as e:
                res[key] = {"error": type(e).__name__ + ": " + str(e)[:160].replace("\n", " ")}
    sp.conf.set("spark.sql.ansi.enabled", "true")
print(json.dumps(res))
'''


def _run_side(root: Path, module: str, func: str, timeout: int) -> dict:
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as fh:
        fh.write(SIDE)
    try:
        r = subprocess.run([sys.executable, fh.name, str(root), module, func], capture_output=True, text=True,
                           timeout=timeout, cwd=str(root))
    except subprocess.TimeoutExpired:
        return {"fatal": f"timed out after {timeout}s"}
    finally:
        os.unlink(fh.name)
    for line in reversed(r.stdout.splitlines()):
        if line.startswith("{"):
            return json.loads(line)
    return {"fatal": ("no output: " + (r.stderr.strip().splitlines() or ["?"])[-1])[:200]}


_CLOCK_TEXT = re.compile(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(\.\d+)?")


def _same_rows(a: list, b: list) -> bool:
    """Equal rows, where a timestamp written into a text value (a message that quotes the current time) is ignored
    when both sides carry one in the same place: two runs a few seconds apart never agree on it."""
    if a == b:
        return True
    return [_CLOCK_TEXT.sub("<time>", x) for x in a] == [_CLOCK_TEXT.sub("<time>", x) for x in b] and \
        any(_CLOCK_TEXT.search(x) for x in a) and all(
            (x == y) or (_CLOCK_TEXT.search(x) is not None and _CLOCK_TEXT.search(y) is not None) for x, y in zip(a, b))


def compare(old: dict, new: dict) -> dict:
    for side, d in (("old", old), ("new", new)):
        if "fatal" in d:
            return {"status": "UNVERIFIED", "reason": f"{side} version: {d['fatal']}", "inputs": []}
    po, pn = old.get("__params") or [], new.get("__params") or []
    only_base = False
    if po != pn:
        req = lambda ps: [p for p in ps if not p.endswith("=")]
        if req(po) != req(pn):
            return {"status": "UNVERIFIED", "inputs": [],
                    "reason": f"the required parameters changed ({req(po)} -> {req(pn)}): the old and new calls "
                              "cannot be given the same arguments"}
        only_base = True   # only optional parameters differ: compare calls that pass the required ones alone
    inputs, differs, ran, informative = [], [], 0, 0
    for key in sorted(k for k in old if k != "__params" and (not only_base or k.split("@")[0].endswith("#0"))):
        o, n = old[key], new.get(key, {"error": "missing"})
        if "error" in o and "error" in n:
            inputs.append((key, "both fail"))
            continue
        if "error" in o or "error" in n:
            side = "old" if "error" in o else "new"
            differs.append({"input": key, "kind": f"only the {side} version fails", "old": o, "new": n})
            continue
        if not (o.get("stable") and n.get("stable")):
            inputs.append((key, "unstable (clock/random): skipped"))
            continue
        ran += 1
        vals = {v for v in o["rows"] if v != "None"}
        if len(vals) >= 2 or len({v for v in n["rows"] if v != "None"}) >= 2:
            informative += 1
        if not _same_rows(o["rows"], n["rows"]) or o["type"] != n["type"]:
            differs.append({"input": key, "kind": "value" if not _same_rows(o["rows"], n["rows"]) else "type", "old": o, "new": n})
        elif o["names"] != n["names"]:
            differs.append({"input": key, "kind": "column name only", "old": o, "new": n})
    if differs:
        return {"status": "DIFFERS", "inputs": inputs, "differences": differs}
    if ran == 0:
        return {"status": "UNVERIFIED", "reason": "no input where both versions ran with a stable result", "inputs": inputs}
    if informative == 0:
        return {"status": "UNVERIFIED", "reason": "every output was NULL or constant, so agreement proves nothing",
                "inputs": inputs}
    return {"status": "SAME", "ran": ran, "informative": informative, "inputs": inputs}


def check(old_root: str, new_root: str, module: str, func: str, timeout: int = 240) -> dict:
    """module: path of the .py file relative to each root. Returns {status, ...}."""
    old_root, new_root = Path(old_root).resolve(), Path(new_root).resolve()
    return compare(_run_side(old_root, module, func, timeout), _run_side(new_root, module, func, timeout))


def render(res: dict) -> str:
    if res["status"] != "DIFFERS":
        extra = res.get("reason") or f"same on {res.get('ran')} generated inputs ({res.get('informative')} informative)"
        return f"{res['status']}: {extra}"
    d = res["differences"][0]
    return (f"DIFFERS ({d['kind']}) on input {d['input']}\n  old: {d['old'].get('rows', d['old'])}\n"
            f"  new: {d['new'].get('rows', d['new'])}")
