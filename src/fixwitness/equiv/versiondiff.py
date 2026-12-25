"""Version-diff mode: the SAME code run under an old and a new library pin; any output difference is a finding.

This catches the class "library upgrade, code unchanged" (a pandas or Polars release changes what
the same lines return). It reuses the equivalence harness: `check` in `driver.py` compares two
artifacts on generated inputs, shrinks a failure and builds a proof. Here both artifacts are the
same file, and each side runs in its own virtualenv inside a worker process.

An environment is described by a spec string: ``"python=3.11 pandas==1.5.3 numpy<2"``. Tokens
other than ``python=X`` are passed to pip (or uv, when installed). Environments are cached under
``~/.cache/fixwitness/envs`` (override with ``FIXWITNESS_ENV_DIR``). The spec ``current`` means the
interpreter running fixwitness.

Package installation needs network access to a package index; that is the only requirement.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path

from .adapter import Table, Unrepresentable

_SRC_ROOT = str(Path(__file__).resolve().parents[2])  # the directory holding the fixwitness package
_WORKER_PATH: str | None = None


def worker_pythonpath() -> str:
    """A folder that holds the fixwitness package and NOTHING else, for a worker's PYTHONPATH.

    The folder holding the package (_SRC_ROOT) is a source checkout's `src` only for editable installs. For a normal
    `pip install` it is the host's site-packages: put first on a worker's path, the host's pandas/duckdb/numpy shadow the
    pinned environment's, both sides run the same library and the check says PASS."""
    global _WORKER_PATH
    if _WORKER_PATH and Path(_WORKER_PATH, "fixwitness").exists():
        return _WORKER_PATH
    import tempfile
    only = Path(tempfile.mkdtemp(prefix="fixwitness-pkg-"))
    pkg = Path(__file__).resolve().parents[1]
    try:
        (only / "fixwitness").symlink_to(pkg, target_is_directory=True)
    except OSError:
        shutil.copytree(pkg, only / "fixwitness", ignore=shutil.ignore_patterns("__pycache__"))
    _WORKER_PATH = str(only)
    return _WORKER_PATH


def pinned_versions(spec: str) -> dict:
    """{package: version} for the exact pins (`name==X`) in an environment spec; `current` pins nothing."""
    out = {}
    for tok in parse_env_spec(spec)[1] if spec.strip() not in ("", "current") else []:
        if "==" in tok:
            name, ver = tok.split("==", 1)
            out[name.split("[")[0].strip().lower()] = ver.strip()
    return out


def version_mismatch(pins: dict, got: dict) -> str | None:
    """A sentence when a worker imported another version than its environment pins, else None."""
    for name, want in pins.items():
        have = got.get(name)
        if have is not None and have != want and not have.startswith(want + "+"):
            return f"{name} {have} was imported, but the environment pins {name}=={want}"
    return None


class VersionDiffError(Exception):
    """The environment could not be built, or a worker died."""


# ---- cell encoding: JSON with tags, so every value type survives the process boundary ----------

def enc(v):
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return {"$": "float", "v": repr(v)}
    if isinstance(v, bool) or v is None or isinstance(v, (int, float, str)):
        return v
    if isinstance(v, datetime):
        return {"$": "dt", "v": v.isoformat()}
    if isinstance(v, date):
        return {"$": "date", "v": v.isoformat()}
    if isinstance(v, time):
        return {"$": "time", "v": v.isoformat()}
    if isinstance(v, Decimal):
        return {"$": "dec", "v": str(v)}
    if isinstance(v, bytes):
        a = _arrow_text(v)
        if a is not None:
            return {"$": "repr", "v": a}
        return {"$": "bytes", "v": v.hex()}
    if isinstance(v, (list, tuple)):
        return {"$": "list", "v": [enc(x) for x in v]}
    s = _struct_text(v)
    if s is not None:
        return {"$": "repr", "v": s}
    return {"$": "repr", "v": repr(v)}


# ---- containers compared by value, not by printed text ------------------------------------------
# A dict of numpy arrays, or a dict holding a DataFrame, used to be compared as repr() text. pandas 3 prints a missing
# string as NaN where pandas 2 printed None, so the same values read as a difference. Here such a value is written out as data, with every NULL spelling (None, NaN, NaT, pd.NA) as one null,
# exactly as cells_equal already treats top-level cells. Text the code itself builds (a str) is never rewritten: a
# changed "None" -> "NaN" inside a returned string is a visible change and stays one.

_STRUCT_LIMIT = 20_000   # values written out; past this the printed text is compared as before


def _is_null(v) -> bool:
    if v is None:
        return True
    if isinstance(v, float):
        return math.isnan(v)
    name = type(v).__name__
    if name in ("NAType", "NaTType"):
        return True
    if isinstance(v, Decimal):
        return v.is_nan()
    return False


def _dtype_word(dt) -> str:
    n = str(dt).lower()
    if n in ("object", "str", "string", "string[python]", "string[pyarrow]") or n.startswith("<stringdtype") \
            or n.startswith("string"):
        return "text"   # same rule as types._dtype_class: object -> str is the pandas 3 default, not a type change
    return n


class _TooBig(Exception):
    pass


def _struct(v, budget: list):
    budget[0] -= 1
    if budget[0] < 0:
        raise _TooBig
    mod = type(v).__module__.split(".")[0]
    name = type(v).__name__
    if hasattr(v, "item") and mod == "numpy" and getattr(v, "ndim", 1) == 0:
        v = v.item()
        mod, name = type(v).__module__.split(".")[0], type(v).__name__
    if _is_null(v):
        return None
    if isinstance(v, bool) or isinstance(v, (int, str)):
        return v
    if isinstance(v, float):
        return {"float": repr(0.0 if v == 0 else v)}
    if isinstance(v, (datetime, date, time)):
        return {name: v.isoformat()}
    if isinstance(v, Decimal):
        return {"dec": str(v.normalize())}
    if isinstance(v, bytes):
        return {"bytes": v.hex()}
    if isinstance(v, dict):
        return {"dict": [[_struct(k, budget), _struct(x, budget)] for k, x in v.items()]}
    if isinstance(v, (list, tuple)):
        return {name if name in ("list", "tuple") else "list": [_struct(x, budget) for x in v]}
    if mod == "numpy" and name == "ndarray":
        return {"ndarray": _dtype_word(v.dtype), "shape": list(v.shape), "v": _struct(v.tolist(), budget)}
    if mod == "pandas" and name == "DataFrame":
        return {"DataFrame": [str(c) for c in v.columns], "dtypes": [_dtype_word(d) for d in v.dtypes],
                "index": _struct(list(v.index), budget), "index_name": [str(x) for x in v.index.names],
                "rows": [_struct(list(r), budget) for r in v.itertuples(index=False, name=None)]}
    if mod == "pandas" and name == "Series":
        return {"Series": str(v.name), "dtype": _dtype_word(v.dtype), "index": _struct(list(v.index), budget),
                "v": _struct(v.tolist(), budget)}
    if mod == "pandas" and name == "Timestamp":
        return {"Timestamp": v.isoformat()}
    if _is_dtype(v):
        return {"dtype": _dtype_word(v)}
    if mod == "pandas" and (name.endswith("Array") or name.endswith("Index")) and hasattr(v, "dtype") and hasattr(v, "tolist"):
        # StringArray / Index of text: the same values as an object ndarray
        return {"ndarray": _dtype_word(v.dtype), "shape": [len(v)], "v": _struct(list(v.tolist()), budget)}
    for conv in ("to_pandas", "to_list"):
        # a library container (awkward Array, chdb DataStore, polars, pyarrow) whose only other form is its printed text
        f = getattr(v, conv, None) if mod not in ("builtins", "fixwitness") else None
        if callable(f):
            try:
                inner = f()
            except Exception:
                continue
            if type(inner) is not type(v):
                return {"via " + conv: _struct(inner, budget)}
    raise _TooBig


def _is_dtype(v) -> bool:
    mod = type(v).__module__.split(".")[0]
    name = type(v).__name__
    return (mod == "numpy" and (name == "dtype" or name.startswith("dtype[") or name.endswith("DType"))) or \
        (mod == "pandas" and name.endswith("Dtype"))   # any other object: its own text is all there is to compare


def _text_types(c: dict) -> dict:
    c = dict(c)
    if "numpy_type" in c:
        c["numpy_type"] = _dtype_word(c["numpy_type"])
    if c.get("pandas_type") in ("unicode", "object", "string", "str"):
        c["pandas_type"] = "text"
    return c


def _arrow_type_word(t) -> str:
    # string and large_string (utf8 / large_utf8) hold the same text; pandas 3 writes large_string
    n = str(t)
    return {"string": "text", "large_string": "text", "utf8": "text", "large_utf8": "text", "string_view": "text"}.get(n, n)


def _arrow_text(b: bytes):
    """Arrow IPC or Parquet bytes, decoded to their schema and rows. The bytes embed the writer's library versions
    (pandas_version, pyarrow version), so two equal tables written by two pandas versions never match byte for byte. The writer's version stamps are dropped; every other schema field, the column types,
    the pandas metadata and the values are compared. None when the bytes are not such a file or pyarrow is missing."""
    if not (b[:4] == b"\xff\xff\xff\xff" or b[:6] == b"ARROW1" or (b[:4] == b"PAR1" and b[-4:] == b"PAR1")):
        return None
    try:
        import pyarrow as pa
        if b[:4] == b"PAR1":
            import pyarrow.parquet as pq
            t = pq.read_table(pa.BufferReader(b))
        elif b[:6] == b"ARROW1":
            t = pa.ipc.open_file(pa.BufferReader(b)).read_all()
        else:
            t = pa.ipc.open_stream(pa.BufferReader(b)).read_all()
        meta = {}
        for k, x in (t.schema.metadata or {}).items():
            k = k.decode("utf-8", "replace")
            try:
                m = json.loads(x)
            except ValueError:
                meta[k] = x.decode("utf-8", "replace")
                continue
            if isinstance(m, dict):
                m = {mk: mv for mk, mv in m.items() if mk not in ("pandas_version", "creator")}
                for part in ("columns", "column_indexes"):   # object -> str is pandas 3's default text type, as in _dtype_word
                    if isinstance(m.get(part), list):
                        m[part] = [_text_types(c) if isinstance(c, dict) else c for c in m[part]]
            meta[k] = m
        body = {"arrow": [[f.name, _arrow_type_word(f.type)] for f in t.schema], "metadata": meta,
                "rows": _struct(t.to_pylist(), [_STRUCT_LIMIT])}
        return "arrow file " + json.dumps(body, ensure_ascii=False, sort_keys=True, default=str)
    except Exception:
        return None


def _struct_text(v):
    """A canonical text for a container of plain data, or None when the value is not one (then its repr is compared)."""
    mod = type(v).__module__.split(".")[0]
    name = type(v).__name__
    if not (isinstance(v, dict) or (mod == "numpy" and name == "ndarray") or (mod == "pandas" and name in ("DataFrame", "Series"))
            or _is_dtype(v) or (mod == "pandas" and (name.endswith("Array") or name.endswith("Index")))
            or (mod not in ("builtins", "fixwitness") and (callable(getattr(v, "to_pandas", None)) or callable(getattr(v, "to_list", None))))):
        return None
    try:
        return "value " + json.dumps(_struct(v, [_STRUCT_LIMIT]), ensure_ascii=False)
    except (_TooBig, RecursionError, TypeError, ValueError):
        return None


def dec(v):
    if not isinstance(v, dict):
        return v
    t, x = v["$"], v["v"]
    return {"float": lambda: float(x), "dt": lambda: datetime.fromisoformat(x),
            "date": lambda: date.fromisoformat(x), "time": lambda: time.fromisoformat(x),
            "dec": lambda: Decimal(x), "bytes": lambda: bytes.fromhex(x),
            "list": lambda: tuple(dec(i) for i in x), "repr": lambda: x}[t]()


def table_to_json(t: Table) -> dict:
    out = {"columns": list(t.columns), "rows": [[enc(c) for c in r] for r in t.rows]}
    if t.dtypes:   # without them an int64 -> float64 change with equal values is invisible across the worker boundary
        out["dtypes"] = [t.dtypes[0], [str(x) for x in t.dtypes[1]]]
    return out


def table_from_json(d: dict) -> Table:
    dt = d.get("dtypes")
    return Table(list(d["columns"]), [tuple(dec(c) for c in r) for r in d["rows"]],
                 dtypes=(dt[0], list(dt[1])) if dt else None)


# ---- environments -----------------------------------------------------------------------------

def parse_env_spec(spec: str) -> tuple[str | None, list[str]]:
    """(python version or None, pip requirements)."""
    py, reqs = None, []
    for tok in spec.split():
        if tok.startswith("python="):
            py = tok.split("=", 1)[1]
        else:
            reqs.append(tok)
    return py, reqs


def _env_root() -> Path:
    return Path(os.environ.get("FIXWITNESS_ENV_DIR") or Path.home() / ".cache" / "fixwitness" / "envs")


def ensure_env(spec: str, override: list[str] | None = None) -> str:
    """Path of a Python interpreter holding exactly this spec. Builds and caches it on first use.

    override: requirements that win over every package's own pins (uv --override), e.g. ["pandas==3.1.2"] to put a
    package that caps pandas<3 on pandas 3. Parallel builds of the same environment wait on a lock file."""
    spec = spec.strip()
    if spec in ("", "current"):
        return sys.executable
    py, reqs = parse_env_spec(spec)
    key = hashlib.sha256(" ".join([py or "", *sorted(reqs), *(["override:"] + sorted(override) if override else [])])
                         .encode()).hexdigest()[:16]
    env = _env_root() / key
    exe = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if (env / ".ok").exists() and exe.exists():
        return str(exe)
    _env_root().mkdir(parents=True, exist_ok=True)
    lock = open(_env_root() / f"{key}.lock", "w")
    try:
        import fcntl
        fcntl.flock(lock, fcntl.LOCK_EX)
    except ImportError:   # Windows: no lock, same behaviour as before
        pass
    try:
        if (env / ".ok").exists() and exe.exists():
            return str(exe)
        return _build_env(spec, py, reqs, env, exe, override)
    finally:
        lock.close()


def _build_env(spec, py, reqs, env, exe, override):
    if env.exists():
        shutil.rmtree(env)
    env.parent.mkdir(parents=True, exist_ok=True)
    uv = shutil.which("uv")
    try:
        if uv:
            subprocess.run([uv, "venv", "-q", *(["--python", py] if py else []), str(env)],
                           check=True, capture_output=True, text=True)
            if reqs:
                ov = []
                if override:
                    ovf = env / "overrides.txt"
                    ovf.write_text("\n".join(override) + "\n", encoding="utf-8")
                    ov = ["--override", str(ovf)]
                subprocess.run([uv, "pip", "install", "-q", "--only-binary", ":all:", "--no-binary", "pyspark", "--python", str(exe),
                                *ov, *reqs], check=True, capture_output=True, text=True)
        else:
            if py:
                raise VersionDiffError(f"python={py} needs uv installed (pip cannot fetch other Python versions)")
            subprocess.run([sys.executable, "-m", "venv", str(env)], check=True, capture_output=True, text=True)
            if reqs:
                subprocess.run([str(exe), "-m", "pip", "install", "-q", "--only-binary", ":all:", "--no-binary", "pyspark", *reqs],
                               check=True, capture_output=True, text=True)
    except subprocess.CalledProcessError as exc:
        shutil.rmtree(env, ignore_errors=True)
        tail = (exc.stderr or "").strip()[-600:]
        hint = (" Only prebuilt wheels are installed (building from source can take an hour): an old version often has no "
                "wheel for this Python, so try an older interpreter, e.g. --python 3.11 (needs uv)."
                if "wheel" in tail.lower() or "no version" in tail.lower() or "no matching" in tail.lower() else "")
        raise VersionDiffError(f"could not build environment {spec!r}: {tail}{hint}") from exc
    (env / ".ok").write_text(spec, encoding="utf-8")
    return str(exe)


# ---- worker (runs inside the environment) -------------------------------------------------------

WORKER = r'''
import sys, json, os, importlib
proto = os.fdopen(os.dup(1), "w", buffering=1)
sys.stdout = sys.stderr  # user code that prints must not corrupt the protocol
from fixwitness.equiv import versiondiff as vd
from fixwitness.equiv.adapter import Unrepresentable

def versions(pkgs):
    from importlib import metadata
    out = {"python": sys.version.split()[0]}
    for p in pkgs:
        try: out[p] = metadata.version(p)
        except Exception: out[p] = None
    return out

adapter = None; art = None
for line in sys.stdin:
    msg = json.loads(line)
    try:
        if msg["op"] == "load":
            mod = importlib.import_module("fixwitness.equiv." + msg["adapter"] + "_adapter")
            adapter = getattr(mod, msg["adapter"].capitalize() + "Adapter")()
            art = adapter.load(msg["path"], "after")
            adapter.schema = msg["schema"]
            res = {"ok": True, "versions": versions(msg["pkgs"])}
        elif msg["op"] == "run":
            vd.seed_randomness()
            t = vd.table_from_json(msg["table"])
            res = {"ok": True, "table": vd.table_to_json(adapter.run(art, [t]))}
        else:
            break
    except Unrepresentable as e:
        res = {"ok": False, "kind": "unrepresentable", "error": str(e)}
    except BaseException as e:
        res = {"ok": False, "kind": type(e).__name__, "error": str(e)[:300]}
    proto.write(json.dumps(res) + "\n")
'''


def seed_randomness() -> None:
    """Called in the worker before each run: code that draws from random or numpy.random gives the same numbers on every
    run of the same version, so the run-twice guard does not mistake a seeded draw for noise."""
    import random
    random.seed(0)
    np = sys.modules.get("numpy")
    if np is not None:
        try:
            np.random.seed(0)
        except Exception:
            pass


class _Worker:
    def __init__(self, python: str):
        env = dict(os.environ)
        # dict and set order of str keys must not change between two runs
        env.setdefault("PYTHONHASHSEED", "0")
        env["PYTHONPATH"] = worker_pythonpath() + os.pathsep + env.get("PYTHONPATH", "")
        self.proc = subprocess.Popen([python, "-c", WORKER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True, env=env)

    def call(self, msg: dict) -> dict:
        try:
            self.proc.stdin.write(json.dumps(msg) + "\n")
            self.proc.stdin.flush()
            line = self.proc.stdout.readline()
        except (BrokenPipeError, OSError) as exc:
            raise VersionDiffError(f"worker died: {exc}") from exc
        if not line:
            raise VersionDiffError("worker exited without an answer (import error in this environment?)")
        return json.loads(line)

    def close(self) -> None:
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=10)
        except Exception:
            self.proc.kill()


class RemoteAdapter:
    """An adapter whose "before" side runs in one environment and "after" in another, same code."""

    def __init__(self, stack: str, env_before: str, env_after: str, packages=()):
        self.name = f"{stack}-version-diff"
        self.stack = stack
        self.pythons = {"before": ensure_env(env_before), "after": ensure_env(env_after)}
        self.pins = {"before": pinned_versions(env_before), "after": pinned_versions(env_after)}
        self.ok_results = self.none_results = 0
        self.pkgs = list(packages) or [stack, "numpy"]
        self.workers: dict[str, _Worker] = {}
        self.versions: dict[str, dict] = {}
        self.schema: dict = {}
        self.skip_empty = True

    def detect(self, path: str) -> bool:
        return False

    def load(self, path: str, side: str):
        self.close(side)
        w = _Worker(self.pythons[side])
        self.workers[side] = w
        res = w.call({"op": "load", "adapter": self.stack, "path": path, "schema": self.schema, "pkgs": self.pkgs})
        if not res["ok"]:
            raise VersionDiffError(f"{side} environment could not load {path}: {res['kind']}: {res['error']}")
        self.versions[side] = res["versions"]
        bad = version_mismatch(self.pins[side], {k.lower(): v for k, v in res["versions"].items() if v})
        if bad:   # the worker did not run the pinned library: comparing it would compare the host's library with itself
            raise VersionDiffError(f"{side} environment: {bad}")
        return side

    def make_inputs(self, schema: dict, sample: Table | None, n: int) -> list[Table]:
        from .generate import generate_inputs
        self.schema = dict(schema)
        from .generate import date_cutoff_tables, string_literal_tables
        tables = generate_inputs(schema, sample, n, literals=tuple(getattr(self, "_literals", ())))
        d_cuts, ts_cuts = getattr(self, "_date_cutoffs", ([], []))
        # values written in the user's code (strings it filters on, dates it cuts at) are where an upgrade's change shows
        extra = (string_literal_tables(schema, getattr(self, "_str_literals", []), getattr(self, "_col_str_literals", {}))
                 + date_cutoff_tables(schema, d_cuts, ts_cuts))
        tables = tables + extra[:10] + _shaped_string_tables(tables, schema)
        # Old library versions often cannot even build or process an empty frame; that is noise, not
        # the behaviour change we look for, so zero-row inputs are left out (documented in the README).
        return [t for t in tables if t.rows] if self.skip_empty else tables

    def run(self, artifact, inputs: list[Table]) -> Table:
        res = self.workers[artifact].call({"op": "run", "table": table_to_json(inputs[0])})
        if res["ok"]:
            t = table_from_json(res["table"])
            self.ok_results += 1
            self.none_results += _is_none_result(t)
            return t
        if res["kind"] == "unrepresentable":
            raise Unrepresentable(res["error"])
        self.last_error = f'{res["kind"]}: {res.get("error", "")}'
        raise RuntimeError(res["kind"])

    def close(self, side: str | None = None) -> None:
        for s in ([side] if side else list(self.workers)):
            w = self.workers.pop(s, None)
            if w:
                w.close()


def _is_none_result(t: Table) -> bool:
    """The function returned None (it changed its argument, printed or wrote a file instead): nothing to compare."""
    data = [i for i, c in enumerate(t.columns) if c != "__variant"]
    return bool(t.rows) and [t.columns[i] for i in data] == ["value"] and all(r[data[0]] is None for r in t.rows)


_SHAPED_FAMILIES = [
    ["2024-01-15", "2024-03-31", "2023-12-01", "2024-02-29"],
    ["15/01/2024", "31/03/2024", "01/12/2023", "29/02/2024"],
    ["01/15/2024", "03/31/2024", "12/01/2023", "02/29/2024"],
    ["2024-01-15 10:30:00", "2024-03-31 23:59:59", "2023-12-01 00:00:00", "2024-02-29 12:00:00"],
    ["2024-01-15T10:30:00Z", "2024-03-31T23:59:59Z", "2023-12-01T00:00:00Z", "2024-02-29T12:00:00Z"],
    ["12", "-3", "007", "1000"],
    ["3.5", "-0.25", "1e3", "2.0"],
    ["true", "false", "True", "False"],
]


def _shaped_string_tables(tables: list, schema: dict) -> list:
    """Upgrade check only: one table whose str columns hold date-, number- and bool-shaped text.

    Real code parses text (dates, numbers) in try/except branches that random words never reach; an upgrade that
    removes an API there is swallowed and the old pool says PASS. Only the
    version-diff path gets this table, so the SQL equivalence pools are untouched."""
    str_cols = [c for c, k in schema.items() if k == "str"]
    base = next((t for t in tables if t.rows and all(v is not None for v in t.rows[0])), None)
    if not str_cols or base is None:
        return []
    from .adapter import Table
    cols = list(schema)
    out = []
    for fam in _SHAPED_FAMILIES:
        # one family per table: code that parses text usually needs EVERY value of the column to parse
        rows = [tuple(fam[(i + j) % len(fam)] if schema[c] == "str" else base.rows[0][idx]
                      for j, (idx, c) in enumerate(enumerate(cols))) for i in range(len(fam))]
        out.append(Table(cols, rows))
    return out


MAX_LEARNED_COLUMNS = 8


def _missing_column(msg: str):
    """The column name in a worker error `KeyError: 'col'`, else None."""
    import re
    m = re.match(r"KeyError: ['\"](.+)['\"]$", (msg or "").strip())
    return m.group(1) if m else None


def check_versions(path: str, schema: dict | None, env_before: str, env_after: str, stack: str = "pandas",
                   packages=(), n: int = 3, ordered: bool = False, sample: Table | None = None) -> dict:
    """Run ``path`` (``file.py:function``) under both environments. Returns the harness result
    ({"proof", "counterexample"}) plus "versions" and "stack"."""
    from . import driver
    from .generate import extract_date_cutoffs, harvest_py_strings, source_literals
    from .pandas_adapter import _split, guess_schema

    file, func = _split(path)
    src = Path(file).read_text(encoding="utf-8")
    if not schema:
        schema = _schema_constant(src) or guess_schema(src)
    if not schema:
        raise VersionDiffError("no schema: pass one or define SCHEMA = {...} in the file")
    schema = dict(schema)
    num_lits = tuple(source_literals(file))
    str_lits, col_str_lits = harvest_py_strings(src)
    try:
        cutoffs = extract_date_cutoffs(src)
    except Exception:   # the cutoff reader is a helper: a file it cannot read still gets the other inputs
        cutoffs = ([], [])
    added: list[str] = []
    kind_of_added = "str"
    for _round in range(MAX_LEARNED_COLUMNS * 2 + 2):
        ad = RemoteAdapter(stack, env_before, env_after, packages)
        ad.last_error = ""
        ad._literals = num_lits
        ad._str_literals, ad._col_str_literals, ad._date_cutoffs = list(str_lits), dict(col_str_lits), cutoffs
        ad.schema = dict(schema)
        try:
            res = driver.check(ad, path, path, schema, sample=sample, n=n, ordered=ordered)
        finally:
            ad.close()
        missing = _missing_column(ad.last_error) if res.get("all_error") else None
        if missing and missing not in schema and len(added) < MAX_LEARNED_COLUMNS:
            # The function reads a column the schema does not name (a constant, an f-string, a config value).
            # The KeyError names it: add it and run again, so a real project's function is not lost to a schema guess.
            schema[missing] = kind_of_added
            added.append(missing)
            continue
        if res.get("all_error") and added and kind_of_added == "str":
            # The columns are there but the code wants numbers (or the reverse): try them as float once.
            kind_of_added = "float"
            for c in added:
                schema[c] = "float"
            continue
        break
    res["schema_learned"] = {c: schema[c] for c in added}
    res["returns_none"] = ad.ok_results > 0 and ad.none_results == ad.ok_results
    res["last_error"] = ad.last_error
    res["versions"], res["stack"] = ad.versions, stack
    return res


def _schema_constant(src: str):
    import ast
    try:
        for node in ast.parse(src).body:
            if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "SCHEMA" for t in node.targets):
                from .pyconstraints import split_spec
                return dict(split_spec(ast.literal_eval(node.value))[0])   # kinds only; constraints are for the verify path
    except (SyntaxError, ValueError):
        pass
    return None
