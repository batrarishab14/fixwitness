"""Run an equivalence check through the adapter registry: old code vs new code.

`verify_change` is the one entry point the CLI, the MCP tool and the GitHub Action share.
It never imports a specific stack: it asks the registry for an adapter that claims the
file, so any adapter registered with `equiv.register` works.

Result verdicts:
  PASS          every generated input gave the same output (a proof is attached)
  FAIL          at least one input gave different output (a minimal counterexample is attached)
  INCONCLUSIVE  nothing could be compared (no adapter, no schema, a side crashed, ...)
"""

from __future__ import annotations

import json
import contextvars
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

from . import hardsame, partload
from .callargs import FRAMES_DERIVED_LIMIT as FRAMES_DERIVED, FRAMES_INFERRED_LIMIT as FRAMES_INFERRED, set_arg_override
from .declared import frames_of as declared_frames
from .adapter import ADAPTER_API_VERSION, KINDS, Table, StackUnavailable, Unrepresentable, adapters_for, _REGISTRY
from .generate import generate_inputs
from .proof import build_proof, replay_matches, verify_digest
from .repro import check_purity, repro_py
from .types import compare_tables

RECORD_FORMAT = "equiv-record/1"


def load_builtin_adapters() -> None:
    """Import `fixwitness.equiv.adapters`, whose import registers the built-in adapters (if present)."""
    import importlib
    try:
        importlib.import_module("fixwitness.equiv.adapters")
    except ModuleNotFoundError as exc:
        if exc.name != "fixwitness.equiv.adapters":
            raise


class EquivError(Exception):
    """A problem with the request (bad path, unknown adapter, bad schema)."""


def parse_schema(spec) -> dict:
    """Accept {"a": "int"} or "a=int,b=str". Raises EquivError on an unknown kind."""
    if isinstance(spec, str):
        pairs = [p.strip() for p in spec.split(",") if p.strip()]
        spec = dict(p.split("=", 1) for p in pairs if "=" in p)
    from .pyconstraints import split_spec
    spec, _ = split_spec(spec)   # {"id": {"kind": "int", "not_null": True}} and per-table dicts: kinds only here
    schema = {str(k).strip(): str(v).strip() for k, v in (spec or {}).items()}
    for col, kind in schema.items():
        if kind not in KINDS:
            raise EquivError(f"column {col!r}: unknown kind {kind!r}; expected one of {', '.join(KINDS)}")
    return schema


_SCHEMA_COMMENT = re.compile(r"^\s*(?:--|#|//)\s*schema\s*:\s*(.+?)\s*$", re.IGNORECASE)


def schema_from_comment(path) -> str | None:
    """The value of a `-- schema: id=int,name=str` comment (also `#` and `//`) in a file's first 30 lines."""
    try:
        with open(path, encoding="utf-8") as fh:
            for _, line in zip(range(30), fh):
                m = _SCHEMA_COMMENT.match(line)
                if m:
                    return m.group(1)
    except (OSError, UnicodeDecodeError):
        pass
    return None


def split_target(path: str) -> tuple[str, str]:
    """('file.py:func') -> ('file.py', ':func'); a plain path -> (path, ''). A Windows drive letter is not a function."""
    file, sep, func = path.rpartition(":")
    if sep and file and func and not (len(file) == 1 and func.startswith(("\\", "/"))):
        return file, ":" + func
    return path, ""


def read_sample(path: str) -> Table:
    """Read a CSV sample with a header row. Cells stay strings; empty cells become NULL."""
    import csv
    with open(path, newline="", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    if not rows:
        raise EquivError(f"sample {path} is empty")
    return Table(rows[0], [tuple(None if c == "" else c for c in r) for r in rows[1:] if len(r) == len(rows[0])])


def needs_repo_text(text: str, after_file: Path) -> bool:
    from .repoload import git_root, uses_local_imports
    root = git_root(after_file)
    return root is not None and uses_local_imports(text, root)


def _git_show(path: Path, base: str) -> str | None:
    try:
        root = subprocess.run(["git", "-C", str(path.parent), "rev-parse", "--show-toplevel"],
                              capture_output=True, text=True, check=True).stdout.strip()
        rel = path.resolve().relative_to(Path(root).resolve()).as_posix()
        out = subprocess.run(["git", "-C", root, "show", f"{base}:{rel}"], capture_output=True, check=True)
        return out.stdout.decode("utf-8")
    except (subprocess.CalledProcessError, ValueError, OSError):
        return None


def _shrink(artifact_b, artifact_a, adapter_b, adapter_a, table: Table, ordered: bool) -> Table:
    """Drop rows one at a time while the two sides still differ."""
    rows = list(table.rows)
    i = 0
    while i < len(rows):
        trial = rows[:i] + rows[i + 1:]
        try:
            b = adapter_b.run(artifact_b, [Table(table.columns, trial)])
            try:
                a = adapter_a.run(artifact_a, [Table(table.columns, trial)])
            except Exception as exc:
                a = Table(["__error__"], [(f"{type(exc).__name__}: {str(exc)[:120]}",)])
            diff = compare_tables(b, a, ordered)
        except Exception:
            diff = []
        if diff:
            rows = trial
        else:
            i += 1
    return Table(table.columns, rows)


def _null_like(v, kind) -> bool:
    if v is None or (isinstance(v, float) and v != v):
        return True
    return kind == "float" and isinstance(v, str) and v.strip().lower() == "nan"


_FILL = {"int": 0, "float": 0.0, "str": "a"}


def _safe_run(adapter, art, inp: Table):
    try:
        return adapter.run(art, [inp])
    except Exception as exc:
        return Table(["__error__"], [(f"{type(exc).__name__}: {str(exc)[:120]}",)])


def _has_error(t: Table) -> bool:
    return "__error__" in list(t.columns) or any(isinstance(v, str) and v == "['__error__']" for r in t.rows for v in r)


def _null_columns(art_b, art_a, adapter_b, adapter, table: Table, sch: dict, ordered: bool, orig) -> list[str]:
    """Columns of a differing input whose nulls the difference needs: with that column's nulls replaced by an ordinary
    value that difference is gone (an unrelated one may remain). Empty when it cannot be told (a kind we cannot fill, no null in the input)."""
    out = []
    try:
        for j, col in enumerate(table.columns):
            kind = sch.get(col)
            if kind not in _FILL or not any(_null_like(r[j], kind) for r in table.rows):
                continue
            rows = [tuple(_FILL[kind] if k == j and _null_like(v, kind) else v for k, v in enumerate(r)) for r in table.rows]
            trial = Table(table.columns, rows)
            now = compare_tables(_safe_run(adapter_b, art_b, trial), _safe_run(adapter, art_a, trial), ordered)
            if not any((d.kind, d.detail, d.column) == orig for d in now):
                out.append(col)
    except Exception:
        return []
    return out


_NUMBER = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?(?![\w.])")


def _loosen(t: Table) -> Table:
    """Every number written as a float (2 -> 2.0, 2**63-1 -> 9.223372036854776e+18), on both sides alike: float NaN in
    an int column turns the whole column to float, so int-vs-float formatting is not a difference here."""
    def f(v):
        if isinstance(v, str):
            return _NUMBER.sub(lambda m: repr(float(m.group(0))), v)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return float(v)
        return v
    return Table(t.columns, [tuple(f(v) for v in r) for r in t.rows], parts=t.parts)


def _error_count(t: Table) -> int:
    return sum(1 for r in t.rows for v in r if isinstance(v, str) and v == "['__error__']") + (1 if "__error__" in list(t.columns) else 0)


def _only_nullable_int(art_b, art_a, adapter_b, adapter, inputs, diffs, sch, ordered) -> bool:
    """True when the whole divergence is a pandas nullable-Int64 artefact: every differing input agrees once nulls in int columns
    are float NaN; the OLD code errors with pandas' nullable Int64 but not with float NaN (how pandas normally holds
    missing numbers); and with float NaN the two sides agree (ints and integral floats count as equal)."""
    from . import pandas_adapter as pa
    bad = [i for i, d in enumerate(diffs) if d]
    int_cols = [c for c, k in sch.items() if k == "int"]
    if not bad or not int_cols:
        return False
    try:
        pa.NULLABLE_INT_AS_FLOAT = False
        before_flag = {i: _safe_run(adapter_b, art_b, inputs[i]) for i in bad}
        pa.NULLABLE_INT_AS_FLOAT = True
        fewer = False
        for i in bad:
            b = _safe_run(adapter_b, art_b, inputs[i])
            a = _safe_run(adapter, art_a, inputs[i])
            if _error_count(b) > _error_count(before_flag[i]) or compare_tables(_loosen(b), _loosen(a), ordered):
                return False
            fewer = fewer or compare_tables(_loosen(b), _loosen(before_flag[i]), ordered) != []
        return fewer
    except Exception:
        return False
    finally:
        pa.NULLABLE_INT_AS_FLOAT = False


def _jsonable(v):
    if v is None or isinstance(v, (bool, int, str)):
        return v
    if isinstance(v, float):
        return v if v == v and abs(v) != float("inf") else repr(v)
    return repr(v)


def _table_json(t: Table) -> dict:
    return {"columns": t.columns, "rows": [[_jsonable(c) for c in r] for r in t.rows]}


GENERIC_SCHEMA = {"a": "int", "b": "str", "c": "float", "d": "timestamp"}
_FRAME_PARAM_NAMES = {"df", "data", "frame", "dataframe", "ldf", "lf"}


def _takes_a_frame(*artifacts) -> bool:
    """True when the function has a parameter annotated as a DataFrame/Series or named like one."""
    import inspect
    from .callargs import _FRAME_WORDS
    for art in artifacts:
        fn = getattr(art, "fn", None)
        if fn is None:
            return False
        try:
            params = inspect.signature(fn).parameters.values()
        except (TypeError, ValueError):
            return False
        if not any(any(w in str(p.annotation).lower() for w in _FRAME_WORDS) or p.name in _FRAME_PARAM_NAMES for p in params):
            return False
    return True


def _by_function_library(candidates: list, file: Path, func: str, otherwise: str | None = None) -> list:
    """A module may import both pandas and Polars (dispatch libraries do). Put first the one the checked function itself
    uses: `pl.` and no `pd.` means it takes Polars objects, whatever the module imports at the top. A function that
    names neither keeps `otherwise` (the library picked for the other version of it)."""
    if not {"pandas", "polars"} <= {a.name for a in candidates} or not func:
        return candidates
    import ast
    try:
        source = file.read_text(encoding="utf-8")
        node = next((n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.FunctionDef) and n.name == func), None)
    except (OSError, UnicodeDecodeError, SyntaxError):
        return candidates
    if node is None:
        return candidates
    used = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}
    want = "polars" if "pl" in used and "pd" not in used else "pandas" if "pd" in used else otherwise
    return sorted(candidates, key=lambda a: a.name != want) if want else candidates


def _inconclusive(reason: str, status: str = "UNSURE", **extra) -> dict:
    return {"verdict": "INCONCLUSIVE", "status": status, "reason": reason, **extra}


def _frame_json(t) -> dict:
    return _table_json(t) if t is not None else {"columns": [], "rows": []}


def _shrink_frames(art_b, art_a, adapter_b, adapter_a, frames: list, ordered: bool, accept=None) -> list:
    """Drop rows one at a time (every frame) while the two sides still differ; `accept(trial)` may veto a trial."""
    frames = list(frames)
    for fi, t in enumerate(frames):
        if t is None:
            continue
        rows = list(t.rows)
        i = 0
        while i < len(rows):
            trial_t = Table(t.columns, rows[:i] + rows[i + 1:])
            trial = frames[:fi] + [trial_t] + frames[fi + 1:]
            diff = []
            if accept is None or accept(trial):
                try:
                    b = adapter_b.run(art_b, trial)
                    try:
                        a = adapter_a.run(art_a, trial)
                    except Exception as exc:
                        a = Table(["__error__"], [(f"{type(exc).__name__}: {str(exc)[:120]}",)])
                    diff = compare_tables(b, a, ordered)
                except Exception:
                    diff = []
            if diff:
                rows = list(trial_t.rows)
            else:
                i += 1
        frames[fi] = Table(t.columns, rows)
    return frames


def _counterexample(art_b, art_a, adapter_b, adapter, frames: list, names: list, ordered: bool) -> dict:
    b = adapter_b.run(art_b, frames)
    try:
        a = adapter.run(art_a, frames)
    except Exception as exc:
        a = Table(["__error__"], [(f"{type(exc).__name__}: {str(exc)[:120]}",)])
    d0 = compare_tables(b, a, ordered)[0]
    ce = {"input": _frame_json(frames[0]), "before": _table_json(b), "after": _table_json(a),
          "difference": {"kind": d0.kind, "detail": d0.detail, "column": d0.column,
                         "before": _jsonable(d0.before), "after": _jsonable(d0.after)}}
    if len(frames) > 1:
        ce["frames"] = {(names[i] if i < len(names) else f"frame{i}"): _frame_json(t) for i, t in enumerate(frames)}
    return ce


def _variant_input(b, a, adapter):
    """The input tables of the first generated variant whose rows differ between old (b) and new (a), or None.
    Only adapters that record their variant inputs (pandas) have them; the variant id is the __variant column."""
    runs = getattr(adapter, "_last_run_inputs", None)
    if not runs or "__variant" not in b.columns or "__variant" not in a.columns:
        return None
    bi, ai = b.columns.index("__variant"), a.columns.index("__variant")

    def by_variant(t, idx):
        out = {}
        for r in t.rows:
            # 0 and 0.0 are the same value; NaN and None are the same missing value
            out.setdefault(r[idx], []).append(tuple(None if v is None or v != v else v
                                                    for j, v in enumerate(r) if j != idx))
        return out

    gb, ga = by_variant(b, bi), by_variant(a, ai)
    for vid in sorted(set(gb) | set(ga), key=repr):
        if gb.get(vid, []) != ga.get(vid, []) and isinstance(vid, int) and 0 <= vid < len(runs):  # list equality, row order kept
            return runs[vid]
    return None


MIN_LEGAL_INPUTS = 3   # fewer legal input sets than this and the legal search is too small to trust a PASS


def _illegal_track(art_b, art_a, adapter_b, adapter, inputs: list, illegal: list, resolved: dict, names: list,
                   decl, ordered: bool) -> dict | None:
    """Run the inputs that break a declared constraint (and the unfiltered frame variants of every input). None when
    nothing differs. `{"fail": counterexample}` when the difference survives on legal data, `{"illegal": ce}` when it needs
    data the declared schema forbids."""
    from . import declared
    declared.set_filter(None, None)
    for inp in [i for i, _ in illegal] + list(inputs):
        frames = declared.frames_of(inp)
        try:
            b = adapter_b.run(art_b, frames)
        except Exception:
            continue
        try:
            a = adapter.run(art_a, frames)
        except Exception as exc:
            a = Table(["__error__"], [(f"{type(exc).__name__}: {str(exc)[:120]}",)])
        if not compare_tables(b, a, ordered):
            continue
        small = _shrink_frames(art_b, art_a, adapter_b, adapter, frames, ordered)
        broke = declared.breaks(resolved, names, small)
        declared.set_filter(resolved, names)   # does the smallest input still differ on legal variants only?
        try:
            legal_diff = False
            if not broke:
                try:
                    sb = adapter_b.run(art_b, small)
                    try:
                        sa = adapter.run(art_a, small)
                    except Exception as exc:
                        sa = Table(["__error__"], [(f"{type(exc).__name__}: {str(exc)[:120]}",)])
                    legal_diff = bool(compare_tables(sb, sa, ordered))
                except Exception:
                    legal_diff = False
        finally:
            declared.set_filter(None, None)
        ce = _counterexample(art_b, art_a, adapter_b, adapter, small, names, ordered)
        if not broke and legal_diff:
            return {"fail": ce}
        ce["breaks"] = broke or [f"{n}: {c}" for n, f in resolved.items() for c in _declared_list(n, f)]
        return {"illegal": ce}
    return None


def _declared_list(name: str, f) -> list:
    out = [f"{name}.{c} not_null" for c in f.not_null]
    out += [f"{name}.{c} unique" for c in f.unique]
    out += [f"{name}({', '.join(k)}) unique_together" for k in f.unique_together]
    out += [f"{name}.{c} min={lo}" for c, lo in f.minimum.items()]
    if f.min_rows:
        out.append(f"{name} min_rows={f.min_rows}")
    return [x[len(name) + 1:] if x.startswith(name + ".") else x for x in out]


def verify_change(path: str, base: str = "HEAD", before_path: str | None = None, schema=None,
                  sample_path: str | None = None, n: int = 3, ordered: bool = False,
                  adapter_name: str | None = None, _use_constraints: bool = True, planner: bool = False) -> dict:
    res = _run_checks(path, base, before_path, schema, sample_path, n, ordered, adapter_name, _use_constraints, planner)
    if before_path and "base" in res:   # compared with a file, not with a git revision: name the file
        res["base"] = before_path
    return res


def _run_checks(path: str, base: str, before_path: str | None, schema, sample_path: str | None, n: int, ordered: bool,
                   adapter_name: str | None, _use_constraints: bool, planner: bool) -> dict:
    """Compare `path` in the working tree with its `base` version (or `before_path`).

    Constraints declared in SCHEMA (not_null / unique / min, see pyconstraints) keep generated frames legal. A FAIL that
    only appears without them is returned as status ILLEGAL_INPUT (verdict ILLEGAL_INPUT), never PASS."""
    from . import callargs, declared, moves
    partload.ONLY.clear()
    callargs.set_planner(planner)
    try:
        res = _verify_with_constraints(path, base, before_path, schema, sample_path, n, ordered, adapter_name, _use_constraints,
                                       planner=planner)
        res = _integer_variant(res, path, base, before_path, schema, sample_path, n, ordered, adapter_name, _use_constraints, planner)
        if not schema and not sample_path:
            res = _missing_column_retry(res, path, base, before_path, n, ordered, adapter_name, _use_constraints, planner)
            res = _time_kind_retry(res, path, base, before_path, n, ordered, adapter_name, _use_constraints, planner)
        if not schema and not sample_path and str(res.get("reason", "")).startswith("the old code crashed on all"):
            res = _generic_columns_retry(res, path, base, before_path, n, ordered, adapter_name, _use_constraints, planner)
        if not schema and not sample_path:
            res = _moved_column_retry(res, path, base, before_path, n, ordered, adapter_name, _use_constraints, planner)
        kind = _guessed_type_error(res)
        if kind:
            return _inconclusive(f"the new code raises {kind} on columns whose types fixwitness guessed, so the real "
                                 "data may never reach it. Fix: pass --schema", path=path, adapter=res.get("adapter"),
                                 limits=res.get("limits", []), inputs_checked=res.get("inputs_checked"))
        if res.get("verdict") == "PASS" and res.get("gaps"):
            # a SAME that never ran some input the code takes proves nothing about it: say UNSURE and why
            return _inconclusive("no difference on the inputs that could be built, but some inputs cannot be: "
                                 + "; ".join(res["gaps"]) + ". Add FIXWITNESS_ARGS = {...} to the module to cover them",
                                 path=path, adapter=res.get("adapter"), limits=res.get("limits", []), gaps=res["gaps"],
                                 inputs_checked=res.get("inputs_checked"))
        return res
    finally:
        moves.set_shapes({})
        declared.set_filter(None, None)   # the legality filter never leaks into the next check
        callargs.set_arg_override(None)   # nor an argument variant
        callargs.set_planner(False)


_NEW_MISSING = re.compile(r"new code raises an error: (?:KeyError|ColumnNotFoundError): "
                          r"(?:unable to find column )?['\"]([^'\"\n]{1,60})['\"]")


def _moved_column_retry(res, path, base, before_path, n, ordered, adapter_name, use_constraints, planner) -> dict:
    """The Polars code asked for a column the pandas code also names but the guess left out (`row["order-id"]` reached
    only for some rows): add it and run again, a few times over."""
    if not before_path:
        return res
    old_source = Path(split_target(before_path)[0]).read_text(encoding="utf-8")
    added: list = []
    while len(added) < 6 and res.get("verdict") == "FAIL" and res.get("adapter") == "pandas->polars":
        found = _NEW_MISSING.search(summary_text(res))
        name = found.group(1) if found else None
        if not name or name in added or f'"{name}"' not in old_source and f"'{name}'" not in old_source:
            break
        added.append(name)
        token = _EXTRA_COLUMNS.set(tuple(added))
        try:
            res = _verify_with_constraints(path, base, before_path, None, None, n, ordered, adapter_name, use_constraints,
                                           planner=planner)
        finally:
            _EXTRA_COLUMNS.reset(token)
    return res


_TYPE_ERROR = re.compile(r"new code raises an error: (SchemaError|ComputeError|InvalidOperationError)\b")


def _guessed_type_error(res) -> str | None:
    """The Polars type error behind a pandas-to-Polars difference found on guessed column types, else None."""
    if res.get("verdict") != "FAIL" or "pandas->polars" != res.get("adapter") \
            or not any("guessed from the code" in limit for limit in res.get("limits", [])):
        return None
    found = _TYPE_ERROR.search(summary_text(res))
    return found.group(1) if found else None


def _generic_columns_retry(res, path, base, before_path, n, ordered, adapter_name, use_constraints, planner) -> dict:
    """The old code ran on nothing built from the columns read out of the source, so the guess was wrong (dictionary
    keys taken for columns, say). Code that takes any frame still runs on a few generic ones."""
    if os.environ.get("FIXWITNESS_GENERIC_COLUMNS") != "1":
        return res
    token = _FORCE_GENERIC.set(True)
    try:
        again = _verify_with_constraints(path, base, before_path, None, None, n, ordered, adapter_name, use_constraints,
                                         planner=planner)
    except Exception:   # an extra attempt must never turn a result into an error
        return res
    finally:
        _FORCE_GENERIC.reset(token)
    return again if again.get("verdict") in ("PASS", "FAIL") else res


_MISSING_KEY = re.compile(r"old code crashed on all \d+ generated inputs \((?:KeyError: ['\"](?:Column not found: )?"
                          r"|ColumnNotFoundError: unable to find column ['\"]?)([^'\"\[\]\n;]{1,60})['\"]")
# the old code rejected the guessed date and time columns: how its error says to guess instead
_TIME_CRASHES = (("tz-naive and tz-aware", {"timestamp": "date"}),
                 ("Invalid comparison between dtype=datetime64", {"date": "str", "timestamp": "str"}))
_KINDS_INSTEAD: contextvars.ContextVar[dict] = contextvars.ContextVar("fixwitness_kinds_instead", default={})


def _time_kind_retry(res, path, base, before_path, n, ordered, adapter_name, use_constraints, planner) -> dict:
    """Column types are read out of the code, and a date may really be held as text, or a time without a zone."""
    reason = str(res.get("reason", ""))
    if not reason.startswith("the old code crashed on all"):
        return res
    for said, kinds in _TIME_CRASHES:
        if said in reason:
            token = _KINDS_INSTEAD.set(kinds)
            try:
                again = _verify_with_constraints(path, base, before_path, None, None, n, ordered, adapter_name,
                                                 use_constraints, planner=planner)
            finally:
                _KINDS_INSTEAD.reset(token)
            return again if again.get("verdict") in ("PASS", "FAIL") else res
    return res


_EXTRA_COLUMNS: contextvars.ContextVar[tuple] = contextvars.ContextVar("fixwitness_extra_columns", default=())


def _missing_column_retry(res, path, base, before_path, n, ordered, adapter_name, use_constraints, planner) -> dict:
    """The old code asked for a column the guess left out: add it and run again, a few times over."""
    asked: list = []
    while len(asked) < 6:
        found = _MISSING_KEY.search(str(res.get("reason", "")))
        if not found or found.group(1) in asked:
            break
        asked.append(found.group(1))
        token = _EXTRA_COLUMNS.set(tuple(asked))
        try:
            res = _verify_with_constraints(path, base, before_path, None, None, n, ordered, adapter_name, use_constraints,
                                           planner=planner)
        finally:
            _EXTRA_COLUMNS.reset(token)
    return res


_FORCE_GENERIC: contextvars.ContextVar[bool] = contextvars.ContextVar("fixwitness_generic_columns", default=False)
_DTYPE_BRANCH = re.compile(r"issubdtype|is_integer_dtype|np\.integer|\.dtype\.kind|is_float_dtype|np\.floating")


def _integer_variant(res, path, base, before_path, schema, sample_path, n, ordered, adapter_name, use_constraints, planner) -> dict:
    """A guessed schema calls the columns float, so code that branches on an integer dtype never takes that branch.
    When the source looks at dtypes and the run was PASS on a guessed schema, run once more with the float columns as ints."""
    try:
        if res.get("verdict") != "PASS" or schema or sample_path or not Path(split_target(path)[0]).suffix == ".py":
            return res
        if not any("guessed from the code" in l for l in res.get("limits", [])):
            return res
        sch = (res.get("record") or {}).get("schema") or {}
        if not isinstance(sch, dict) or "float" not in sch.values():
            return res
        before_src = Path(before_path.split(":")[0]).read_text(encoding="utf-8") if before_path else (_git_show(Path(split_target(path)[0]), base) or "")
        if not _DTYPE_BRANCH.search(before_src + Path(split_target(path)[0]).read_text(encoding="utf-8")):
            return res
        alt = ",".join(f"{c}={'int' if k == 'float' else k}" for c, k in sch.items())
        again = _verify_with_constraints(path, base, before_path, alt, sample_path, n, ordered, adapter_name, use_constraints, planner=planner)
        if again.get("verdict") == "FAIL":
            again["limits"] = list(again.get("limits", [])) + [
                "the original guess (float columns) showed no difference; it appears when those columns hold integers"]
            return again
        res["limits"] = list(res.get("limits", [])) + ["also run with the float columns as integers (the code looks at dtypes): no difference there either"]
    except Exception:   # an extra check must never turn a result into an error
        pass
    return res


def _verify_with_constraints(path, base, before_path, schema, sample_path, n, ordered, adapter_name, _use_constraints,
                             planner: bool = False) -> dict:
    result = _verify_change(path, base, before_path, schema, sample_path, n, ordered, adapter_name, _use_constraints, planner=planner)
    cons = result.pop("_constraints", None)
    spec = result.pop("_spec", None)
    if _use_constraints and cons and result.get("verdict") == "PASS":
        again = _verify_change(path, base, before_path, schema, sample_path, n, ordered, adapter_name, False, planner=planner)
        again.pop("_constraints", None)
        if again.get("verdict") == "FAIL":
            ce = {**again["counterexample"], "note": "found only without the declared constraints; the legal run showed no difference"}
            assumed = [f"{t}.{c} {o}" + (f"={v}" if o == "min" else "") for t, cc in cons.items() for c, opts in cc.items() for o, v in opts.items()]
            if result.get("inputs_checked", 0) >= MIN_LEGAL_INPUTS:
                # the legal search is large enough to trust: PASS (exit 0) with a caveat; the illegal counterexample is kept and replayed
                caveat = (f"equivalent on all legal inputs ({result['inputs_checked']} run); differs only if a declared constraint is "
                          f"violated ({'; '.join(assumed)}), which the schema declares impossible")
                result.update(caveat=caveat, assumed_constraints=assumed, illegal_counterexample=ce, constraints=cons)
                result["record"].update(caveat=caveat, assumed_constraints=assumed, illegal_counterexample=ce)
            else:
                again["record"]["schema_spec"] = spec   # replay with the same declared constraints
                again["record"]["constraints"] = cons
                again["record"]["status"] = "ILLEGAL_INPUT"
                result = {**again, "verdict": "ILLEGAL_INPUT", "status": "ILLEGAL_INPUT", "constraints": cons,
                          "legal_inputs_checked": result.get("inputs_checked"), "counterexample": ce}
    elif cons:
        result["constraints"] = cons
    return result


_SORT_CALL = re.compile(r"\.(sort_values|sort_index|sort|nlargest|nsmallest|top_k|bottom_k|arg_sort|argsort)\s*\(|\bsorted\s*\(")
_SORT_BY = re.compile(r"\.(sort_by|top_k_by|bottom_k_by)\s*\(")


def _sorts_output(src: str) -> bool:
    """True when the old code calls a sort / top-n function: its output row order is then deliberate."""
    if _SORT_CALL.search(src):
        return True
    # sort_by inside a group_by orders values within a group, and the groups themselves come back in any order
    return bool(_SORT_BY.search(src)) and "group_by" not in src


def _packed_column_change(before: Table, after: Table) -> str | None:
    """Words for a column difference between two packed multi-run results (see callargs.combine): which run, and
    the columns each side returned in it."""
    def shapes(t):
        if t.columns == ["__variant", "__columns", "__row"]:
            return {r[0]: r[1].split(" dtypes ")[0] for r in t.rows}
        if t.columns[:1] == ["__variant"]:
            return {r[0]: repr(t.columns[1:]) for r in t.rows}
        return {}

    old, new = shapes(before), shapes(after)
    for run in sorted(set(old) & set(new)):
        if old[run] != new[run]:
            where = f"in run {run + 1} of this input (the same rows with another index, order or argument)"
            failed = [side for side, got in (("old", old[run]), ("new", new[run])) if "__error__" in got]
            if len(failed) == 1:
                return f"{where} the {failed[0]} code raises an error and the other returns a result"
            return (f"in run {run + 1} of this input (the same rows with another index, order or argument) the old result "
                    f"has columns {old[run]} and the new one {new[run]}")
    return None


def _impure(file: Path, source: str, func: str | None) -> str | None:
    """check_purity, and where only statements the function does not use are to blame, those are not run."""
    impure = check_purity(source, func)
    part = partload.sliced(source, func.split(".")[0]) if impure and func else None
    if part is not None and check_purity(part, func) is None:
        partload.ONLY.add(Path(file).resolve())
        return None
    return impure


def _plain_values(path: str, after_file: Path, func: str, base: str, before_path: str | None, n: int) -> dict | None:
    """The result for a function of plain values (see values.py), or None when the target is not one."""
    from . import namespaces, values
    from .repoload import base_tree, load_module, needs_repo
    try:
        new_source = after_file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    kinds = values.target_of(new_source, func) if func else None
    if kinds is None:
        return None
    old_text = None if before_path else _git_show(after_file, base)
    if not before_path and old_text is None:
        return None   # the usual path says why
    with tempfile.TemporaryDirectory() as tmp:
        if before_path:
            before_file = Path(split_target(before_path)[0])
        else:
            before_file = None
            if needs_repo(after_file) is not None or needs_repo_text(old_text, after_file):
                before_file = base_tree(after_file, base, Path(tmp) / "base")
            if before_file is None:
                before_file = Path(tmp) / after_file.name
                before_file.write_text(old_text, encoding="utf-8")
        if values.target_of(before_file.read_text(encoding="utf-8"), func) != kinds:
            return None
        where = {"path": path, "base": base}
        for label, file in (("before", before_file), ("after", after_file)):
            impure = _impure(file, file.read_text(encoding="utf-8"), func)
            if impure:
                return _inconclusive(f"impure or nondeterministic {label} function: {impure}", **where)
        fns, added = [], {}
        for side, file in (("before", before_file), ("after", after_file)):
            try:
                library = next((lib for lib in ("pandas", "polars") if _imports(file, lib)), "")
                with namespaces.loading(library) as names:
                    mod = load_module(str(file), f"fw_values_{side}_{abs(hash(str(file)))}", func.split(".")[0])
                added.update(names)
                if "." in func:
                    cls_name, attr = func.split(".", 1)
                    cls = getattr(mod, cls_name)
                    fns.append(_read_member(cls, attr))
                else:
                    fns.append(getattr(mod, func))
            except Exception as exc:
                return _inconclusive(f"could not load code: {exc}", **where)
        if added:
            return None   # each side has its own names on a library's classes: the frame path switches them per call
        moved = _imports(before_file, "pandas") and _imports(after_file, "polars") and not _imports(after_file, "pandas")
        result = {**values.compare(fns[0], fns[1], kinds, n, across=moved), **where}
        if str(result.get("reason", "")).startswith("both versions raised on every"):
            return None   # these are not the values it takes (`df: Any` is a frame, say): let the usual path try
        if func.endswith(".__init__") and result.get("verdict") != "FAIL":
            return None   # the same attributes under the defaults says nothing about other arguments
        if "." in func and result.get("limits") is not None:
            cls_name, attr = func.split(".", 1)
            result["limits"] = [f"built {cls_name}() with default arguments and read {attr} once"]
        if func.endswith(".__init__"):
            result["limits"] = [f"built {func.split('.')[0]}() with default arguments and compared its attributes"]
        return result


def _imports(file: Path, library: str) -> bool:
    return bool(re.search(rf"^\s*(?:from|import)\s+{library}\b", file.read_text(encoding="utf-8"), re.M))


def _read_member(cls, attr: str):
    if attr == "__init__":
        return lambda: dict(vars(cls()))

    def read():
        value = getattr(cls(), attr)
        return value() if callable(value) else value

    return read


def _raised_on(exc: BaseException, changed: dict) -> bool:
    """Was the error raised while one of these lines ({file: line numbers}) was executing?"""
    tb = exc.__traceback__
    while tb is not None:
        if tb.tb_lineno in changed.get(tb.tb_frame.f_code.co_filename, ()):
            return True
        tb = tb.tb_next
    return False


def _vacuous(crashed_before: int, first_crash, kept: list, before_out: list, after_out: list) -> str | None:
    """Why "no difference" would say nothing, or None when the comparison had something to compare."""
    from .declared import frames_of
    from .observe import has_real_row
    if crashed_before and not any(has_real_row(frames_of(inp)) for inp in kept):
        return (f"the old code crashed on {crashed_before} generated inputs and ran only on empty or NULL ones ({first_crash}), "
                "so a PASS would say nothing. Fix: pass --schema or --sample with values it can run on")
    def nothing(t):   # only None came back: one run, or one row per variant
        return t.columns in (["value"], ["__variant", "value"]) and not t.parts and all(r[-1] is None for r in t.rows)

    if all(nothing(t) for t in before_out + after_out):
        return ("the function returned nothing and changed none of its inputs on any generated input, so there is nothing "
                "to compare")

    def empty(t):   # no rows, or an empty list, dict or tuple
        if t.parts:
            return False
        return not t.rows or t.columns in (["value"], ["__variant", "value"]) and all(r[-1] in ("[]", "{}", "()") for r in t.rows)

    if all(empty(t) for t in before_out + after_out):
        return ("every generated input gave an empty result, so a PASS would say nothing. Fix: pass --sample with enough "
                "rows, or FIXWITNESS_ARGS with smaller settings")
    return None


def _run_side(adapter, artifact, inp):
    return adapter.run(artifact, declared_frames(inp))


def _richer_tables(adapter_b, art_b, adapter, art_a, sch, ordered, changed, seen: list, unnamed: bool):
    """The first (input, old output, new output, dropped column) that differs on richer tables, else None. An input the old
    code cannot run is left out, except when a method is given fewer columns and raised on a line the edit changed."""
    literals = tuple(getattr(adapter, "_literals", ()))
    tables = hardsame.rich_tables(sch, literals, getattr(adapter, "_str_literals", ()), unnamed)
    if adapter_b is not adapter:   # Polars column names are strings: two-level and date names exist only in pandas
        tables = [t for t in tables if all(isinstance(c, str) for c in t.columns)]
    runs = [(t, None) for t in tables]
    methods = [a.fn for a in (art_b, art_a) if getattr(a.fn, "__fw_can_drop__", False)]
    if len(methods) == 2:   # fitted on every column, then given one column less
        # right after the first tables, so that the time limit does not cut them off on a slow machine
        runs[20:20] = [(t, i) for t in tables[:20] for i in range(min(len(sch), 6))]
    started = time.monotonic()
    try:
        for t, drop in runs:
            if time.monotonic() - started > hardsame.BUDGET:
                break
            for fn in methods:
                fn.__fw_drop__ = drop
            try:
                b = _run_side(adapter_b, art_b, t)
            except Unrepresentable:
                continue
            except Exception as exc:
                if drop is None or changed is None or not _raised_on(exc, changed[0]):
                    continue
                try:
                    a = _run_side(adapter, art_a, t)
                except Exception:
                    continue
                return t, Table(["__error__"], [(f"{type(exc).__name__}: {str(exc)[:120]}",)]), a, _dropped(sch, drop)
            try:
                a = _run_side(adapter, art_a, t)
            except Unrepresentable:
                continue
            except Exception as exc:
                a = Table(["__error__"], [(f"{type(exc).__name__}: {str(exc)[:120]}",)])
            # row order alone is not reported from these tables: with repeated sort keys it is not fixed by the code
            if compare_tables(b, a, ordered) and compare_tables(b, a, False):
                return t, b, a, _dropped(sch, drop)
            if drop is None:
                seen.append((t, None, b, a))
    finally:
        for fn in methods:
            fn.__fw_drop__ = None
    return None


def _dropped(sch, drop):
    return None if drop is None else list(sch)[drop]


def _agree_on_tidy(adapter_b, art_b, adapter, art_a, sch, ordered, unnamed: bool) -> bool:
    ran = 0
    for t in hardsame.tidy_tables(sch, unnamed):
        try:
            b, a = _run_side(adapter_b, art_b, t), _run_side(adapter, art_a, t)
        except Exception:
            continue
        ran += 1
        if compare_tables(b, a, ordered):
            return False
    return ran >= 20


def _blind_parts(adapter_b, art_b, adapter, art_a, kept, before_out, after_out, arg_of, tables_seen, ordered,
                 typed: bool = False) -> list:
    from .callargs import set_arg_override
    runs = [(inp, arg_of.get(i), before_out[i], after_out[i]) for i, inp in enumerate(kept)] + tables_seen
    ran = lambda out: None if out.columns == ["__error__"] else out

    def runner(side_adapter, artifact):
        def run(i):
            set_arg_override(runs[i][1])
            return _run_side(side_adapter, artifact, runs[i][0])
        return run

    try:
        blind, _ = hardsame.blind_parts(art_b.fn, art_a.fn, runner(adapter_b, art_b), runner(adapter, art_a),
                                        [ran(r[2]) for r in runs], [ran(r[3]) for r in runs], ordered,
                                        cross=adapter_b is not adapter, typed=typed)
    finally:
        set_arg_override(None)
    return blind


def _verify_change(path, base, before_path, schema, sample_path, n, ordered, adapter_name, use_constraints,
                   planner: bool = False) -> dict:
    load_builtin_adapters()
    from .callargs import reset_dict_args
    reset_dict_args()
    after_name, suffix = split_target(path)
    after_file = Path(after_name)
    if not after_file.is_file():
        raise EquivError(f"{path} is not a file")
    before_adapter_name, after_adapter_name = None, adapter_name
    if adapter_name and "->" in adapter_name:
        before_adapter_name, _, after_adapter_name = adapter_name.partition("->")
    if not adapter_name and before_path is None and after_file.suffix.lower() == ".py":
        from .sameness import unchanged_code
        same = unchanged_code(after_file, _git_show(after_file, base), base)
        if same is not None:
            return {**same, "path": path, "base": base}
    if not adapter_name and sample_path is None and not schema and after_file.suffix.lower() == ".py":
        plain = _plain_values(path, after_file, suffix.lstrip(":"), base, before_path, n)
        if plain is not None:
            return plain
    candidates = adapters_for(str(after_file))
    if after_adapter_name:
        candidates = [a for a in candidates if a.name == after_adapter_name]
    if not candidates:
        return _inconclusive("no registered adapter handles this file", path=path)
    candidates = _by_function_library(candidates, after_file, (suffix or "").lstrip(":"))
    adapter = candidates[0]

    with tempfile.TemporaryDirectory() as tmp:
        if before_path:
            before_name, before_suffix = split_target(before_path)
            before_file = Path(before_name)
            suffix_b = before_suffix or suffix
        else:
            suffix_b = suffix
            text = _git_show(after_file, base)
            if text is None:
                return _inconclusive(f"no version of {path} at {base} in git", path=path)
            before_file = None
            if after_file.suffix.lower() == ".py":   # a file that imports its own repo's helpers needs the whole old tree
                from .repoload import base_tree, needs_repo
                if needs_repo(after_file) is not None or needs_repo_text(text, after_file):
                    before_file = base_tree(after_file, base, Path(tmp) / "base")
            if before_file is None:
                before_file = Path(tmp) / after_file.name
                before_file.write_text(text, encoding="utf-8")

        adapter_b = adapter
        if not after_adapter_name or before_adapter_name:
            candidates_b = _by_function_library(adapters_for(str(before_file)), before_file, (suffix_b or "").lstrip(":"), adapter.name)
            if before_adapter_name:
                candidates_b = [a for a in candidates_b if a.name == before_adapter_name]
            elif adapter.name == "polars" and not re.search(r"\bpolars\b|\bpl\.", before_file.read_text(encoding="utf-8", errors="replace")):
                # an old file that never names Polars was not written for it, even when it does not import pandas by name
                candidates_b = [a for a in _REGISTRY if a.name == "pandas"] or candidates_b
            if candidates_b:
                adapter_b = candidates_b[0]
            elif before_adapter_name:
                return _inconclusive(f"no registered adapter {before_adapter_name!r} handles before file", path=path)

        for _a in (adapter, adapter_b):  # a Series name is metadata; a numpy result has none (pandas<->polars pairs only)
            if hasattr(_a, "cross_framework"):
                _a.cross_framework = adapter_b is not adapter
            if hasattr(_a, "_edited"):
                _a._edited = set()

        pair_adapter_name = adapter.name if adapter_b is adapter else f"{adapter_b.name}->{adapter.name}"

        auto_ordered = False
        if after_file.suffix.lower() == ".py":
            for side_label, fpath, sfx in (("before", before_file, suffix_b), ("after", after_file, suffix)):
                try:
                    src = fpath.read_text(encoding="utf-8")
                except (OSError, UnicodeDecodeError) as exc:
                    return _inconclusive(f"could not read {side_label} code: {exc}", path=path, adapter=pair_adapter_name)
                if side_label == "before" and not ordered and _sorts_output(src):
                    ordered = True      # the old code orders its result on purpose: row order is part of the contract
                    auto_ordered = True
                impure = _impure(fpath, src, sfx.lstrip(":") or None)
                if impure:
                    return _inconclusive(f"impure or nondeterministic {side_label} function: {impure}",
                                         path=path, adapter=pair_adapter_name)

        try:
            art_b = adapter_b.load(str(before_file) + suffix_b, "before")
            if adapter_b is not adapter and hasattr(adapter, "_literals"):
                adapter._literals = []
            if adapter_b is not adapter and hasattr(adapter, "_str_literals"):
                adapter._str_literals = []
            if adapter_b is not adapter and hasattr(adapter, "_col_str_literals"):
                adapter._col_str_literals = {}
            art_a = adapter.load(str(after_file) + suffix, "after")
        except StackUnavailable as exc:
            return _inconclusive(f"UNVERIFIED: {exc}", path=path, adapter=pair_adapter_name)
        except Exception as exc:
            return _inconclusive(f"could not load code: {exc}", path=path, adapter=pair_adapter_name)

        from . import moves
        cross = adapter_b is not adapter
        sided = cross and getattr(art_b, "fn", None) is not None and getattr(art_a, "fn", None) is not None
        moves.set_shapes(*(moves.read_sides(art_b.fn, art_a.fn) if sided else ({},)))
        sample = read_sample(sample_path) if sample_path else None
        from . import declared
        decl = None
        try:
            decl = declared.parse_declared(schema) if schema else None
            if decl is None and not schema:   # a module's own SCHEMA = {...} in the declared format
                for _a in (adapter, adapter_b):
                    h = getattr(_a, "_schema_hint", None)
                    if declared.looks_declared(h):
                        decl = declared.parse_declared(h)
                        break
            sch = decl.kinds() if decl else (parse_schema(schema) if schema else {})
        except declared.DeclaredError as exc:
            raise EquivError(str(exc))
        if not sch:
            hint = schema_from_comment(after_file) or schema_from_comment(before_file)
            if hint:
                sch = parse_schema(hint)
        schema_inferred = not sch
        columns_as_args = False
        if not sch and after_file.suffix.lower() == ".py" and getattr(art_a, "fn", None) is not None \
                and getattr(art_b, "fn", None) is not None:
            from .callargs import series_schema
            sch = series_schema(art_a.fn, art_b.fn)   # the function takes columns: one generated column per parameter
            columns_as_args = bool(sch)
        if not sch:
            if adapter_b is not adapter:
                sch_a = parse_schema(adapter.infer_schema(art_a)) if hasattr(adapter, "infer_schema") else {}
                sch_b = parse_schema(adapter_b.infer_schema(art_b)) if hasattr(adapter_b, "infer_schema") else {}
                if isinstance(getattr(adapter, "_schema_hint", None), dict) and getattr(adapter, "_schema_hint"):
                    sch = sch_a
                elif isinstance(getattr(adapter_b, "_schema_hint", None), dict) and getattr(adapter_b, "_schema_hint"):
                    sch = sch_b
                else:
                    sch = {**sch_b, **sch_a}
            else:
                if hasattr(adapter, "infer_schema"):
                    sch = parse_schema(adapter.infer_schema(art_a))
                if not sch and hasattr(adapter_b, "infer_schema"):
                    sch = parse_schema(adapter_b.infer_schema(art_b))
        if not sch and sample is not None:
            sch = {c: "str" for c in sample.columns}
        for column in _EXTRA_COLUMNS.get():
            sch.setdefault(column, "str" if column.lower().endswith(("id", "name", "key", "code")) else "float")
        if schema_inferred:
            sch = {c: _KINDS_INSTEAD.get().get(k, k) for c, k in sch.items()}
        generic_schema, bare = False, None
        if _FORCE_GENERIC.get():
            sch = {}
        if not sch and sample is None and adapter.name in ("pandas", "polars") and (
                moves.shapes() or (os.environ.get("FIXWITNESS_GENERIC_COLUMNS") == "1" and _takes_a_frame(art_a, art_b))):
            # the code never names a column, so it treats any frame alike: a few generic columns exercise it
            sch, generic_schema = dict(GENERIC_SCHEMA), True
        if not sch:
            return _inconclusive("the input columns could not be inferred. Fix: pass --schema \"id=int,name=str\" "
                                 "(kinds: " + ", ".join(KINDS) + "), or put a comment such as "
                                 "`-- schema: id=int,name=str` at the top of the file, or pass --sample FILE.csv",
                                 status="NEEDS_SCHEMA", path=path, adapter=pair_adapter_name)

        if adapter_b is not adapter and hasattr(adapter, "_literals") and hasattr(adapter_b, "_literals"):
            adapter._literals = list(dict.fromkeys(list(getattr(adapter_b, "_literals", [])) + list(getattr(adapter, "_literals", []))))
        # Merge harvested string literals across pandas<->polars pairs.
        if adapter_b is not adapter and hasattr(adapter, "_str_literals") and hasattr(adapter_b, "_str_literals"):
            adapter._str_literals = list(dict.fromkeys(list(getattr(adapter_b, "_str_literals", [])) + list(getattr(adapter, "_str_literals", []))))
        if adapter_b is not adapter and hasattr(adapter, "_col_str_literals") and hasattr(adapter_b, "_col_str_literals"):
            merged_col_lits = {k: list(v) for k, v in getattr(adapter_b, "_col_str_literals", {}).items()}
            for k, vs in getattr(adapter, "_col_str_literals", {}).items():
                merged_col_lits[k] = list(dict.fromkeys(merged_col_lits.get(k, []) + list(vs)))
            adapter._col_str_literals = merged_col_lits
        if adapter_b is not adapter and hasattr(adapter, "_date_cutoffs") and hasattr(adapter_b, "_date_cutoffs"):
            db, tsb = adapter_b._date_cutoffs
            da, tsa = adapter._date_cutoffs
            adapter._date_cutoffs = (list(dict.fromkeys(list(db) + list(da))), list(dict.fromkeys(list(tsb) + list(tsa))))
        if getattr(art_b, "fn", None) is not None and getattr(art_a, "fn", None) is not None:
            from .callargs import has_column_check
            both_col_check = has_column_check(art_b.fn) or has_column_check(art_a.fn)
            for _art in (art_b, art_a):
                if hasattr(_art, "force_col_check"):
                    _art.force_col_check = both_col_check
        cons, spec_used = {}, None
        if use_constraints:
            from .pyconstraints import split_spec
            for src in (schema, getattr(adapter, "_schema_hint", None), getattr(adapter_b, "_schema_hint", None)):
                if isinstance(src, dict) and src:
                    cons, spec_used = split_spec(src)[1], src
                    break
        for _a in {id(adapter): adapter, id(adapter_b): adapter_b}.values():
            _a.constraints = cons or None
        resolved, names, illegal_inputs, repaired = None, [], [], 0
        frames_inferred = False
        if planner and decl is None and after_file.suffix.lower() == ".py" and getattr(art_b, "fn", None) is not None \
                and getattr(art_a, "fn", None) is not None and sample is None:
            decl = _inferred_frame_decl(adapter_b, art_b, art_a, sch)
            if decl is not None:
                frames_inferred = True
                sch = decl.kinds()
        if decl is not None:
            from .callargs import frame_params
            fn = getattr(art_a, "fn", None) or getattr(art_b, "fn", None)
            names = frame_params(fn) if fn is not None else [x for x in decl.frames if x]
            try:
                resolved = decl.resolve(names)
                inputs, illegal_inputs, repaired = declared.build_inputs(adapter, decl, names, n, sample)
            except declared.DeclaredError as exc:
                raise EquivError(str(exc))
            adapter.schema = dict(sch)
            declared.set_filter(resolved, names)
            if not inputs:
                return _inconclusive("no input that satisfies the declared constraints could be generated"
                                     + (f" ({len(illegal_inputs)} generated inputs broke them)" if illegal_inputs else ""),
                                     status="ILLEGAL_INPUT" if illegal_inputs else "UNSURE", path=path, adapter=pair_adapter_name)
        else:
            inputs = adapter.make_inputs(sch, sample, n)
            if sample is None and getattr(art_a, "fn", None) is not None and getattr(art_b, "fn", None) is not None:
                from . import parseable
                inputs = inputs + parseable.tables(sch, art_b.fn, art_a.fn)
            declared_cols = schema or getattr(adapter, "_schema_hint", None) or getattr(adapter_b, "_schema_hint", None)
            if sample is None and not declared_cols and adapter.name == "pandas" and inputs and isinstance(inputs[0], Table):
                bare = Table([], [(), ()])   # rows with an index and no columns: a shape code often forgets
                inputs = inputs + [bare]
        if decl is None and cons and getattr(art_a, "fn", None) is not None:
            from .callargs import frame_params
            from .pyconstraints import repair_frames
            first = frame_params(art_a.fn)[:1]
            legal = []
            for inp in inputs:
                fixed = repair_frames([inp], first, cons, sch)
                if fixed is not None:
                    legal.append(fixed[0])
            inputs = legal or inputs
        if adapter_b is not adapter and hasattr(adapter_b, "schema"):
            # cross-framework pair: the before-side adapter never saw make_inputs. Same-adapter pairs (incl. SQL,
            # whose .schema is a table->columns dict, not the core schema) must not be overwritten.
            adapter_b.schema = dict(sch)
        before_out, after_out, diffs, kept, skipped = [], [], [], [], 0
        crashed_before, first_crash, first_unrep = 0, None, None
        crash_probed, new_ok_after_crash, first_new_ok = 0, 0, None
        arg_of: dict = {}     # kept index -> the argument variant that input ran under (planner only)
        arg_runs = 0
        arg_params: list = []
        fixed_crashes: list = []   # (input, old error, new result): the old code raised on a line the edit changed
        loop = [(inp, None) for inp in inputs]
        if planner and getattr(art_a, "fn", None) is not None and getattr(art_b, "fn", None) is not None:
            from .callargs import arg_variants
            for inp in inputs[:6]:
                for var in arg_variants(art_b.fn, art_a.fn, sch, declared_frames(inp)[0]):
                    loop.append((inp, var))
        shape_ran: list = []
        if getattr(art_a, "fn", None) is not None and getattr(art_b, "fn", None) is not None and after_file.suffix.lower() == ".py":
            from .callargs import shape_variants
            for inp in [*inputs[:4], *[t for t in inputs[-3:] if all(t is not u for u in inputs[:4])]]:   # the first inputs and the late special tables (large ints, ties)
                for var in shape_variants(art_a.fn, sch, declared_frames(inp)[0]):
                    loop.append((inp, var))
        _tr = _chg = None
        if adapter_b is adapter and after_file.suffix.lower() == ".py" and getattr(art_a, "fn", None) is not None \
                and getattr(art_b, "fn", None) is not None and art_a.fn is not art_b.fn:
            from . import linecov
            fn_b, fn_a = (getattr(f, "__fw_lines__", f) for f in (art_b.fn, art_a.fn))
            try:
                _chg = linecov.changed_lines(fn_b, fn_a)
                if _chg is not None and (any(_chg[0].values()) or any(_chg[1].values())):
                    _tr = linecov.Tracer(fn_b, fn_a)
                    _tr.__enter__()
                else:
                    _chg = None
            except Exception:
                _tr = _chg = None
        for i, (inp, var) in enumerate(loop):
            from .callargs import set_arg_override
            set_arg_override(var)
            run_args = declared_frames(inp)
            if _tr is not None:
                _tr.side = "old"
            try:
                b = adapter_b.run(art_b, run_args)
            except Unrepresentable as exc:
                skipped += var is None  # this stack cannot hold the input; say so, do not call it a bug (variants are not counted)
                if var is None and first_unrep is None:
                    first_unrep = str(exc)
                continue
            except Exception as exc:
                # the OLD code crashes on this input (typically NULLs): no behaviour to preserve here, so leave it out
                # of the comparison, count it, and say so in the result
                if var is None:
                    if inp is not bare:   # code that needs columns raising here is expected, not worth reporting
                        crashed_before += 1
                        # a missing column is the crash that says how to do better (an empty table fails earlier)
                        if first_crash is None or isinstance(exc, KeyError) and not first_crash.startswith("KeyError"):
                            first_crash = f"{type(exc).__name__}: {exc}"
                    # raised on a line the edit changed, or the edit only added lines, so nothing else differs
                    if _chg is not None and len(fixed_crashes) < 40 and (not any(_chg[0].values()) or _raised_on(exc, _chg[0])):
                        _tr.side = "new"
                        try:
                            fixed_crashes.append((inp, f"{type(exc).__name__}: {str(exc)[:120]}", adapter.run(art_a, run_args)))
                        except Exception:
                            pass
                    if crash_probed < 5:   # does the NEW code return where the old one raised? (not a verdict: said in the limits)
                        crash_probed += 1
                        try:
                            adapter.run(art_a, run_args)
                            new_ok_after_crash += 1
                            first_new_ok = first_new_ok or first_crash
                        except Exception:
                            pass
                continue
            if _tr is not None:
                _tr.side = "new"
            try:
                a = adapter.run(art_a, run_args)
            except Unrepresentable as exc:
                skipped += var is None
                if var is None and first_unrep is None:
                    first_unrep = str(exc)
                continue
            except Exception as exc:  # the NEW code crashes where the old one ran: that is a behaviour change
                a = Table(["__error__"], [(f"{type(exc).__name__}: {str(exc)[:120]}",)])
            if var:
                shape_ran += [k for k in var if k not in shape_ran]
                arg_of[len(kept)] = var
                arg_runs += 1
                arg_params += [k for k in var if k not in arg_params]
            kept.append(inp)
            before_out.append(b)
            after_out.append(a)
            diffs.append(compare_tables(b, a, ordered))
        from .callargs import set_arg_override
        set_arg_override(None)
        line_report = None
        if _tr is not None:
            _tr.side = None
            _tr.__exit__()
            line_report = linecov.report(_tr, _chg)

        tables_seen: list = []   # (input, argument variant, old output, new output) of the richer tables
        rich_note = None
        probe = (after_file.suffix.lower() == ".py" and decl is None and not cons and sample is None and bool(kept)
                 and not any(diffs) and getattr(art_a, "fn", None) is not None and getattr(art_b, "fn", None) is not None)
        if probe:
            unnamed = schema_inferred and not (getattr(adapter, "_schema_hint", None) or getattr(adapter_b, "_schema_hint", None))
            found = _richer_tables(adapter_b, art_b, adapter, art_a, sch, ordered, _chg, tables_seen, unnamed)
            if found is not None:
                inp, b, a, drop = found
                kept.append(inp)
                before_out.append(b)
                after_out.append(a)
                diffs.append(compare_tables(b, a, ordered))
                if drop is not None:
                    rich_note = f"the difference appears when the method is given the data without column {drop!r}"
                elif _agree_on_tidy(adapter_b, art_b, adapter, art_a, sch, ordered, unnamed):
                    rich_note = ("the difference needs unusual data (empty, zero, negative or repeated values, or a missing or "
                                 "unusual column): on tidy tables both versions agree")

        if fixed_crashes and not any(diffs):
            # the old code raised while running a line the edit changed, and the new code returns on the same input:
            # the edit changed that behaviour, so it is not "no difference"
            from .declared import frames_of
            shown = [(inp, error, result) for inp, error, result in fixed_crashes   # some value to show it on
                     if inp is bare or any(v is not None and v == v for t in frames_of(inp) if t is not None
                                           for row in t.rows for v in row)]
            if shown:
                for inp, error, result in shown:
                    before = Table(["__error__"], [(error,)])
                    kept.append(inp)
                    before_out.append(before)
                    after_out.append(result)
                    diffs.append(compare_tables(before, result, ordered))
        if not kept and crashed_before:
            return _inconclusive(f"the old code crashed on all {crashed_before} generated inputs ({first_crash})",
                                 path=path, adapter=pair_adapter_name)
        if not kept:
            return _inconclusive(f"all {skipped} generated inputs were unrepresentable in {pair_adapter_name}"
                                 + (f" ({first_unrep[:160]})" if first_unrep else ""),
                                 path=path, adapter=pair_adapter_name)
        inputs = kept
        vacuous = _vacuous(crashed_before, first_crash, kept, [*before_out, *(s[2] for s in tables_seen)],
                           [*after_out, *(s[3] for s in tables_seen)])
        proof = build_proof(pair_adapter_name, ADAPTER_API_VERSION, inputs, before_out, after_out, diffs, ordered)
        verdict = proof["verdict"].upper()
        if verdict == "PASS" and not before_out:
            return _inconclusive("no inputs were executed", path=path, adapter=pair_adapter_name)
        if verdict == "PASS" and columns_as_args and crashed_before > len(kept):
            # a column of the wrong type crashes the old code: agreeing on the few values left says nothing about the edit
            return _inconclusive(f"the old code raised on {crashed_before} of {crashed_before + len(kept)} generated columns "
                                 f"({first_crash}), so the {len(kept)} left say little about the edit. Fix: pass --schema "
                                 "with the column types it is called with", path=path, adapter=pair_adapter_name)
        status = "PASS" if verdict == "PASS" else "FAIL_DIVERGENCE" if verdict == "FAIL" else "UNSURE"
        line_note = None
        if line_report is not None and verdict == "PASS":
            ran = line_report["old"]["ran"] + line_report["new"]["ran"]
            tot = line_report["old"]["changed"] + line_report["new"]["changed"]
            if tot and ran == 0:
                # no input ran a single changed line: "no difference" says nothing about the edit
                return _inconclusive(f"no generated input ran any of the {tot} changed lines, so a PASS would say nothing about the edit. "
                                     "Fix: pass --schema or --sample with values that reach the changed code, or arguments that do",
                                     path=path, adapter=pair_adapter_name)
            if tot and ran < tot:
                line_note = f"{tot - ran} of {tot} changed lines never ran on any generated input"
        nullable_int_only = False
        if verdict == "FAIL" and after_file.suffix.lower() == ".py" and (adapter_b.name == "pandas" or adapter.name == "pandas") \
                and not any(i in arg_of for i, d in enumerate(diffs) if d) \
                and not all(x.kind == "dtype" for d in diffs for x in d):   # a dtype change is real, not a nullable-Int64 artefact
            nullable_int_only = _only_nullable_int(art_b, art_a, adapter_b, adapter, inputs, diffs, sch, ordered)
            if nullable_int_only:
                status = "UNSURE"
        blind: list = []
        if probe and verdict == "PASS" and not vacuous:
            blind = _blind_parts(adapter_b, art_b, adapter, art_a, kept, before_out, after_out, arg_of, tables_seen, ordered,
                                 typed=bool(schema))   # column types the user gave, not ones read out of the code
        limits = [line_note] if line_note else []
        for side, art in (("old", art_b), ("new", art_a)):
            scope = getattr(getattr(art, "fn", None), "__globals__", {})
            if scope.get("__fw_partial__"):
                limits.append(f"only the function and what it uses were loaded from the {side} file: {scope['__fw_partial__']}")
        if adapter_b is not adapter and getattr(adapter_b, "_edited", None):
            limits.append(f"the old code also changes its argument {', '.join(sorted(adapter_b._edited))} in place; that is not "
                          "compared, so check that no caller relies on it")
        if rich_note and verdict == "FAIL":
            limits.append(rich_note)
        built = dict.fromkeys(n for n in (getattr(getattr(a, "fn", None), "__fw_note__", None) for a in (art_b, art_a)) if n)
        limits += [f"class method: {n}" for n in built]
        if after_file.suffix.lower() == ".py":
            from .callargs import limits as _limits
            if schema_inferred and not sample and not (getattr(adapter, "_schema_hint", None) or getattr(adapter_b, "_schema_hint", None)):
                limits.append("input columns were guessed from the code (heuristic); pass --schema or SCHEMA = {...} to fix them")
            if getattr(art_a, "fn", None) is not None:
                limits += _limits(art_a.fn, sch, adapter_b is not adapter)
        if new_ok_after_crash:
            limits.append(f"the old code raised on {crashed_before} generated inputs ({first_new_ok}); on {new_ok_after_crash} of the first "
                          f"{crash_probed} of them the new code returns a result: the behaviour changed there (an error became output)")
        from .callargs import GUESSED_BY_NAME, OPTIONAL_AS_NONE
        if GUESSED_BY_NAME:
            limits.append("arguments guessed from their names: " + ", ".join(GUESSED_BY_NAME)
                          + " (set FIXWITNESS_ARGS to the values you pass)")
        if OPTIONAL_AS_NONE:
            limits.append("optional parameter(s) of a type the generator cannot build were passed as None: "
                          + ", ".join(OPTIONAL_AS_NONE) + " (the None path only; add FIXWITNESS_ARGS to cover the others)")
        if generic_schema:
            limits.append("the code names no column, so generic columns (a int, b str, c float, d timestamp) were used; "
                          "pass --schema if it needs particular ones")
        if auto_ordered:
            limits.append("row order was compared because the old code sorts its result (pass nothing; this is automatic)")
        result = {"verdict": verdict, "status": status, "limits": limits, "adapter": pair_adapter_name, "path": path, "base": base,
                  "inputs_checked": len(inputs), "inputs_skipped": skipped, "inputs_old_crashed": crashed_before, "old_crashed_new_returns": new_ok_after_crash,
                  "old_crash_example": first_crash, "proof": proof,
                  "record": {"format": RECORD_FORMAT, "path": path, "base": base, "before_path": before_path,
                             "schema": decl.to_json() if decl is not None else sch, "sample_path": sample_path, "n": n, "ordered": ordered,
                             "adapter": pair_adapter_name, "status": status, "proof": proof}}
        gaps = []
        if after_file.suffix.lower() == ".py" and getattr(art_a, "fn", None) is not None:
            import inspect as _inspect
            from .callargs import OPTIONAL_AS_NONE as _OPT, uses_name
            given_args = getattr(art_a.fn, "__globals__", {}).get("FIXWITNESS_ARGS") or {}
            for prm in _inspect.signature(art_a.fn).parameters.values():
                if prm.name in given_args or not uses_name(art_a.fn, prm.name):
                    continue
                if prm.kind is prm.VAR_POSITIONAL or (prm.kind is prm.VAR_KEYWORD and ("**" + prm.name) not in shape_ran):
                    gaps.append(("*" if prm.kind is prm.VAR_POSITIONAL else "**") + prm.name + " could not be filled with values")
            from .callargs import _FRAME_WORDS, _ann, frame_params as _fparams
            _fp = _fparams(art_a.fn)
            _params = _inspect.signature(art_a.fn).parameters
            if len(_fp) == 1 and not any(any(w in _ann(q) for w in _FRAME_WORDS) for q in _params.values()):
                _q = _params.get(_fp[0])
                if _q is not None and _q.annotation is not _inspect.Parameter.empty and _fp[0] not in _FRAME_PARAM_NAMES:
                    gaps.append(f"{_fp[0]} is annotated {_ann(_q)!r}, not as a table, but was given a DataFrame")
            gaps += [f"{nm} is an optional parameter of a type the generator cannot build (only its None path ran)" for nm in _OPT]
            from .callargs import BUILT
            own = getattr(art_a.fn, "__fw_built__", None)
            gaps += [f"{nm} was built by fixwitness with a few made-up values, which can show a difference but not that "
                     "there is none" for nm in [*BUILT, *([own] if own else [])]]
        if gaps:
            result["gaps"] = gaps
        if cons:
            result["_constraints"] = cons
            result["_spec"] = spec_used
            result["record"]["constraints"] = cons
            result["record"]["schema_spec"] = spec_used
        if decl is not None and not frames_inferred:
            result["constraint_inputs"] = {"legal": len(inputs), "illegal": len(illegal_inputs), "repaired_into_legal": repaired}
        if planner:
            result["record"]["planner"] = True   # replay re-runs with the planner, so the same inputs come back
            result["planner"] = {"frame_schemas_inferred": frames_inferred, "arg_variants": {"params": arg_params, "runs": arg_runs}}
            if frames_inferred:
                result["frame_schemas_inferred"] = True
                result["limits"] = [FRAMES_INFERRED if x == FRAMES_DERIVED else x for x in result["limits"]]
            if arg_runs:
                result["limits"].append("arguments varied from literals in your code: " + ", ".join(arg_params))
        left_out = [getattr(getattr(art, "fn", None), "__globals__", {}).get("__fw_left_out__", []) for art in (art_b, art_a)]
        if left_out[0] != left_out[1] and result["verdict"] == "PASS":
            return _inconclusive("no difference in the function, but a line outside it that was not run differs between "
                                 "the two versions", path=path, adapter=pair_adapter_name, limits=limits)
        if vacuous and result["verdict"] == "PASS":
            return _inconclusive(vacuous, path=path, adapter=pair_adapter_name)
        if blind and result["verdict"] == "PASS" and not gaps:   # an argument that cannot be built is the better reason
            untested = [x for x in blind if "not tested within" in x]
            seen = [x for x in blind if x not in untested]
            why = [f"breaking {'; '.join(seen[:3])}{' and more' if len(seen) > 3 else ''} changes no result, so a real "
                   "difference there would not be seen either. Fix: pass --schema or --sample with data that reaches it"] if seen else []
            return _inconclusive(f"no difference on {len(inputs) + len(tables_seen)} inputs, but they cannot tell: "
                                 f"{'. '.join(why + untested)}", path=path, adapter=pair_adapter_name, blind=blind, limits=limits,
                                 inputs_checked=len(inputs))
        if result["verdict"] == "FAIL":
            _k = next((i for i, d in enumerate(diffs) if d), None)
            set_arg_override(arg_of.get(_k))   # shrink and re-run under the argument variant that differed
        if result["verdict"] == "FAIL" and decl is not None:
            k = next(i for i, d in enumerate(diffs) if d)
            small = _shrink_frames(art_b, art_a, adapter_b, adapter, declared_frames(inputs[k]), ordered,
                                   accept=lambda fr: not declared.breaks(resolved, names, fr))
            result["counterexample"] = _counterexample(art_b, art_a, adapter_b, adapter, small, names, ordered)
        elif result["verdict"] == "FAIL":
            k = next(i for i, d in enumerate(diffs) if d)
            small = _shrink(art_b, art_a, adapter_b, adapter, inputs[k], ordered)
            b = _safe_run(adapter_b, art_b, small)   # the old code's error is itself the old behaviour
            try:
                a = adapter.run(art_a, [small])
            except Exception as exc:
                a = Table(["__error__"], [(f"{type(exc).__name__}: {str(exc)[:120]}",)])
            found = compare_tables(b, a, ordered)
            if not found:   # it does not reproduce alone (a method given fewer columns, unfixed tie order): show the run that differed
                small, b, a = declared_frames(inputs[k])[0], before_out[k], after_out[k]
                found = diffs[k]
            d0 = found[0]
            # the divergence may sit in a generated variant of the input (NaN, empty, zero, index): then the counterexample
            # names that variant's input, so the reproducer runs the same data that differs
            vin = _variant_input(b, a, adapter)
            result["counterexample"] = {
                "input": _table_json(vin[0] if vin else small), "before": _table_json(b), "after": _table_json(a),
                **({"variant_input": True} if vin else {}),
                "difference": {"kind": d0.kind, "detail": d0.detail, "column": d0.column,
                               "before": _jsonable(d0.before), "after": _jsonable(d0.after)},
            }
            if list(b.columns) == ["__error__"] and list(a.columns) != ["__error__"]:
                result["counterexample"]["difference"]["detail"] = (
                    f"the old code raises ({b.rows[0][0]}); the new code returns a result")
            packed = _packed_column_change(b, a)
            if packed:
                result["counterexample"]["difference"]["detail"] = packed
            if after_file.suffix.lower() == ".py":
                needs = _null_columns(art_b, art_a, adapter_b, adapter, small, sch, ordered, (d0.kind, d0.detail, d0.column))
                if needs:
                    result["counterexample"]["needs_null_in"] = needs
        if result["verdict"] == "FAIL" and arg_of.get(_k):
            result["counterexample"]["arguments"] = arg_of[_k]
        set_arg_override(None)
        guessed = schema_inferred and not sample and not (getattr(adapter, "_schema_hint", None) or getattr(adapter_b, "_schema_hint", None))
        if guessed and result["verdict"] == "FAIL" and all(
                list(before_out[i].columns) == ["__error__"] and str(before_out[i].rows[0][0]).startswith("TypeError")
                and "dtype" in str(before_out[i].rows[0][0]) for i, d in enumerate(diffs) if d):
            result["verdict"] = "INCONCLUSIVE"
            result["record"]["status"] = result["status"] = "UNSURE"
            result["reason"] = ("the only difference is the old code rejecting the type of a guessed column; pass --schema to "
                                "give the real types")
        if nullable_int_only:
            result["verdict"] = "INCONCLUSIVE"
            result["record"]["status"] = "UNSURE"
            result["reason"] = ("the difference appears only when an int column holds a null in pandas' nullable Int64 form (the old "
                                "code errors there or treats NA keys differently); with float NaN, how pandas normally holds missing "
                                "numbers, the two versions agree on every differing input. Not shown as a migration bug.")
        if decl is not None and not frames_inferred and result["verdict"] == "PASS" and illegal_inputs + inputs:
            found = _illegal_track(art_b, art_a, adapter_b, adapter, inputs, illegal_inputs, resolved, names, decl, ordered)
            if found and "fail" in found:   # the difference survives on legal data after all
                result.update(verdict="FAIL", status="FAIL_DIVERGENCE", counterexample=found["fail"])
            elif found:
                ce = found["illegal"]
                result["record"]["illegal_counterexample"] = ce
                if len(inputs) >= MIN_LEGAL_INPUTS:
                    result["caveat"] = (f"equivalent on all legal inputs ({len(inputs)} run); differs only if a declared constraint "
                                        f"is violated ({'; '.join(ce['breaks'])}), which the schema declares impossible")
                    result["assumed_constraints"] = list(ce["breaks"])
                    result["illegal_counterexample"] = ce
                    result["record"].update(caveat=result["caveat"], assumed_constraints=result["assumed_constraints"])
                else:
                    result.update(verdict="ILLEGAL_INPUT", status="ILLEGAL_INPUT", illegal_counterexample=ce, counterexample=ce,
                                  legal_inputs_checked=len(inputs),
                                  reason=f"differs only on input that breaks a declared constraint ({'; '.join(ce['breaks'])}) "
                                         f"and only {len(inputs)} legal inputs ran, too few to call this a pass")
                    result["record"]["status"] = "ILLEGAL_INPUT"
        return result


def _inferred_frame_decl(adapter_b, art_b, art_a, sch):
    """Planner: a per-frame schema read from the code when the function has 2 or more frame parameters and the schema is flat
    (callargs.infer_frame_schemas). The old code is run once on a tiny table to place columns read only after a join."""
    from .callargs import FRAMES_DERIVED_LIMIT, frame_params, infer_frame_schemas, _probe_table
    from .declared import Declared, FrameDecl
    fn = art_b.fn
    if len(frame_params(fn)) < 2:
        return None

    def probe(per_frame: dict) -> None:
        names = list(per_frame)
        adapter_b.schema = dict(sch)
        adapter_b.default_only = True
        try:
            adapter_b.run(art_b, [_probe_table(per_frame[n]) for n in names])
        finally:
            adapter_b.default_only = False

    fs = infer_frame_schemas(fn, sch, probe)
    if not fs:
        return None
    return Declared({p: FrameDecl(kinds=dict(k)) for p, k in fs.items()})


def replay_record(record: dict, before_path: str | None = None) -> dict:
    """Re-run a saved record. Reproduced means the same digests come back."""
    if record.get("format") != RECORD_FORMAT:
        raise EquivError(f"not an {RECORD_FORMAT} record")
    if not verify_digest(record["proof"]):
        return {"reproduced": False, "problems": ["the proof was edited after it was written"]}
    again = verify_change(record["path"], record["base"], before_path or record.get("before_path"),
                          record.get("schema_spec") or record["schema"], record.get("sample_path"), record["n"], record["ordered"],
                          record["adapter"], planner=bool(record.get("planner")))
    if "proof" not in again:
        return {"reproduced": False, "problems": [again.get("reason", "re-run failed")]}
    same = again["proof"]["digest"] == record["proof"]["digest"]
    problems = [] if same else ["re-run produced different digests (code or inputs changed)"]
    if same and record.get("illegal_counterexample") != again["record"].get("illegal_counterexample"):
        same, problems = False, ["same digests, but the illegal-input counterexample differs"]
    if same and record.get("assumed_constraints") != again["record"].get("assumed_constraints"):
        same, problems = False, ["same digests, but the assumed constraints differ"]
    return {"reproduced": same, "verdict": again["verdict"], "original_proof_id": record["proof"]["digest"],
            "problems": problems}


def _frames_text(ce: dict) -> str:
    frames = ce.get("frames") or {"input": ce["input"]}
    out = ""
    for fname, ft in frames.items():
        out += f"\n frame {fname} ({len(ft['rows'])} rows): columns {ft['columns']}" + "".join(f"\n  {r}" for r in ft["rows"])
    d = ce["difference"]
    return out + f"\n difference: {d['detail']}"


def summary_text(result: dict) -> str:
    v = result["verdict"]
    if v == "INCONCLUSIVE":
        return f"INCONCLUSIVE: {result['reason']}"
    head = f"{v}: {result['path']} vs {result['base']} on {result['inputs_checked']} generated inputs ({result['adapter']})"
    if result.get("adapter") == "source":
        head = f"{v}: {result['path']} vs {result['base']}, both versions run the same code"
    lim = "".join(f"\nlimit: {x}" for x in result.get("limits") or [])
    if v == "PASS":
        what = "nothing that runs was changed" if result.get("adapter") == "source" else "no difference found on the generated inputs (this is not a proof of equivalence)" if result.get("adapter") not in ("sql",) else "equivalent on the generated inputs"
        cav = ""
        if result.get("caveat"):
            cav = f"\nCAVEAT: {result['caveat']}. Smallest input that breaks it:" + _frames_text(result["illegal_counterexample"]) + \
                  "\nIf the real data does not enforce these constraints, treat this as a failure."
        return head + f"\n{what}\nproof digest {result['proof']['digest'][:16]}" + cav + lim
    ce = result["counterexample"]
    d = ce["difference"]
    if v == "ILLEGAL_INPUT":
        head = (f"ILLEGAL_INPUT (not a pass): {result['path']} differs from {result['base']} only on input that breaks the declared "
                f"SCHEMA constraints; {result.get('legal_inputs_checked')} legal inputs showed no difference. If the data does not really "
                f"keep those constraints, treat this as a failure.\n" + head)
    if ce.get("frames"):
        lines = [head, "smallest differing input:"]
        for fname, ft in ce["frames"].items():
            lines.append(f" frame {fname} ({len(ft['rows'])} rows): columns {ft['columns']}")
            lines += [f"  {r}" for r in ft["rows"]]
    else:
        lines = [head, f"smallest differing input ({len(ce['input']['rows'])} rows): columns {ce['input']['columns']}"]
        lines += [f"  {r}" for r in ce["input"]["rows"]]
    needs = ce.get("needs_null_in")
    if needs:
        lines.append("only when the data can hold a null: needs a null in column " + ", ".join(needs)
                     + " (if that column is never null, this difference cannot happen)")
    lines.append(f"difference: {d['detail']}" + (f" in column {d['column']}: {d['before']} -> {d['after']}" if d["column"] else ""))
    return "\n".join(lines) + lim


def dump_record(result: dict, out_dir: str) -> str:
    out = Path(out_dir)
    if out.suffix.lower() == ".json" or (out.exists() and out.is_file()):
        out.parent.mkdir(parents=True, exist_ok=True)
        p = out
    else:
        out.mkdir(parents=True, exist_ok=True)
        p = out / "equiv-record.json"
    body = {k: result[k] for k in ("verdict", "status", "adapter", "path", "base", "inputs_checked") if k in result}
    body["record"] = result.get("record")
    if "counterexample" in result:
        body["counterexample"] = result["counterexample"]
    for k in ("caveat", "assumed_constraints", "illegal_counterexample", "constraint_inputs"):
        if k in result:
            body[k] = result[k]
    if "reason" in result:
        body["reason"] = result["reason"]
    from fixwitness.proofenvelope import add
    p.write_text(json.dumps(add(body, proof_path=p), indent=2, default=repr), encoding="utf-8")
    return str(p)
