"""Work out what to compare and how to run it, so the user has to specify as little as possible.

* git mode   - the original comes from a git revision (default HEAD), the fix from the working
               tree. Both are full snapshots of the repository, so fixes that touch imported
               modules or config files are compared correctly.
* files mode - two explicit files, no git needed.

The run command and the sample file are detected when not given.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from fixwitness.cases import SampleError, parse_sample
from fixwitness.discover import table_bytes
from fixwitness.config import Config, ConfigError
from fixwitness.runner import Invocation, RunConfigError, Side, no_network_available, run_side
from fixwitness.sql import (TYPES_FILE, SqlError, choose_engine, kind_of, dependencies, find_models, make_bundle, make_outputs,
                            table_types)

INTERPRETERS = {
    ".py": "python3", ".sh": "bash", ".bash": "bash", ".js": "node", ".mjs": "node", ".cjs": "node",
    ".rb": "ruby", ".pl": "perl", ".r": "Rscript", ".php": "php",
}
CONVENTIONS = [
    "{prog} {script} {input} {output}",
    "{prog} {script} {input}",
    "{prog} {script} < {input}",
]
SAMPLE_DIRS = ["", "data", "input", "inputs", "sample", "samples", "fixtures", "testdata", "test_data", "tests/data",
               "tests/fixtures"]
_DATA_LITERAL = re.compile(r"""['"]([^'"\n]{1,200}\.(?:csv|jsonl|ndjson|parquet|json))['"]""", re.I)


def data_files_named(source: str) -> list[str]:
    """The data file names a script spells out as string literals ('input/sales.csv'), in order."""
    return list(dict.fromkeys(m.group(1) for m in _DATA_LITERAL.finditer(source)))


class PlanError(ConfigError):
    pass


class NoCompiledChange(PlanError):
    """No dbt model compiles differently (same message as before; `--lenient-dbt` turns it into a PASS)."""

    def __init__(self, message: str, adapter: str | None = None):
        super().__init__(message)
        self.adapter = adapter


class NoSourceSample(PlanError):
    """Sources without a sample (same message as before; `--lenient-dbt` compares on generated inputs)."""

    def __init__(self, message: str, manifests: tuple, missing: list[str]):
        super().__init__(message)
        self.manifests = manifests
        self.missing = missing


@dataclass
class Plan:
    mode: str
    before: Side
    after: Side
    invocation: Invocation
    sample_path: Path
    sample: bytes
    output: str
    work: Path
    canary_dir: Path
    incident_path: Path | None = None
    incident: bytes | None = None
    incident_expected: bytes | None = None
    after_invocation: Invocation | None = None   # set when the fix is run differently from the original
    sql: dict | None = None                       # SQL mode: tables, types, engine
    sample_format: str = "csv"                    # csv, json (JSON or JSON Lines) or parquet
    notes: list[str] = field(default_factory=list)
    inputs: dict = field(default_factory=dict)      # what the proof hashes
    replay: dict = field(default_factory=dict)      # what replay needs
    baseline_seconds: float = 0.0                   # one run of the original on the sample (set by core)
    _tmp: tempfile.TemporaryDirectory | None = None

    @property
    def fix_invocation(self) -> Invocation:
        return self.after_invocation or self.invocation

    def close(self) -> None:
        if self._tmp is not None:
            self._tmp.cleanup()
            self._tmp = None

    def __enter__(self) -> "Plan":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    """Hash a file, or a folder (every file's relative path and contents, in sorted order)."""
    if path.is_dir():
        h = hashlib.sha256()
        for f in sorted(p for p in path.rglob("*") if p.is_file()):
            name, data = f.relative_to(path).as_posix().encode(), f.read_bytes()
            h.update(len(name).to_bytes(8, "big") + name + len(data).to_bytes(8, "big") + data)
        return h.hexdigest()
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------- git helpers

def _git(args: list[str], cwd: Path, binary: bool = False):
    try:
        proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=not binary)
    except FileNotFoundError as exc:
        raise PlanError("git is not installed; use --before/--after instead") from exc
    if proc.returncode != 0:
        err = proc.stderr if isinstance(proc.stderr, str) else proc.stderr.decode(errors="replace")
        if args[:2] == ["rev-parse", "--verify"]:
            rev = args[2].split("^{")[0]
            if rev == "HEAD":
                raise PlanError("this repository has no commits yet, so there is no original to compare with. Commit the "
                                "original first (git add -A && git commit -m original), then change the file and run "
                                "fixwitness again; or compare two files: fixwitness check --before old.sql --after new.sql")
            raise PlanError(f"git does not know {rev!r} (a branch, tag or commit). List them with `git branch -a`, "
                            "or leave --base out to compare with HEAD")
        raise PlanError(f"git {' '.join(args)} failed: {err.strip()}")
    return proc.stdout


def repo_root(start: Path) -> Path:
    try:
        return Path(_git(["rev-parse", "--show-toplevel"], start).strip())
    except PlanError as exc:
        raise PlanError(f"{start} is not inside a git repository; compare two files instead, e.g. "
                        f"fixwitness check --before old.sql --after new.sql (add --sample data.csv for a script)") from exc


def changed_files(root: Path, commit: str) -> list[tuple[str, str]]:
    """(status, path) for tracked changes against commit plus untracked, non-ignored files."""
    out = _git(["diff", "--name-status", "-z", "--no-renames", commit], root)
    tokens = [t for t in out.split("\0") if t]
    changes = [(tokens[i], tokens[i + 1]) for i in range(0, len(tokens) - 1, 2)]
    untracked = _git(["ls-files", "--others", "--exclude-standard", "-z"], root)
    changes += [("A", p) for p in untracked.split("\0") if p]
    changes = [c for c in changes if not c[1].startswith(".fixwitness/")]
    return sorted(set(changes), key=lambda x: x[1])


def export_commit(root: Path, commit: str, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(["git", "archive", "--format=tar", commit], cwd=root, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE)
    try:
        with tarfile.open(fileobj=proc.stdout, mode="r|") as tar:
            try:
                tar.extractall(dest, filter="data")
            except TypeError:  # Python without extraction filters
                tar.extractall(dest)
        err = proc.stderr.read().decode(errors="replace").strip()
    finally:
        proc.stdout.close()
        proc.stderr.close()
    if proc.wait() != 0:
        raise PlanError(f"git archive {commit} failed: {err}")


def snapshot_worktree(root: Path, dest: Path) -> int:
    dest.mkdir(parents=True, exist_ok=True)
    listing = _git(["ls-files", "-z", "--cached", "--others", "--exclude-standard"], root)
    count = 0
    for rel in sorted(set(p for p in listing.split("\0") if p)):
        src = root / rel
        if not (src.is_file() or src.is_symlink()):
            continue  # deleted in the working tree, or a submodule
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if src.is_symlink():
            os.symlink(os.readlink(src), target)
        else:
            shutil.copy2(src, target)
        count += 1
    return count


# ---------------------------------------------------------------- detection

def program_for(script: Path) -> str | None:
    prog = INTERPRETERS.get(script.suffix.lower())
    if prog:
        return prog
    try:
        first = script.read_bytes()[:200].split(b"\n", 1)[0].decode("utf-8", errors="replace")
    except OSError:
        return None
    if first.startswith("#!"):
        parts = first[2:].strip().split()
        if parts and os.path.basename(parts[0]) == "env":
            parts = [p for p in parts[1:] if not p.startswith("-")]
        if parts:
            return os.path.basename(parts[0])
    return None


SAMPLE_PATTERNS = ("*.csv", "*.jsonl", "*.ndjson", "*.parquet", "*.json")
_FORMAT_HINTS = {".csv": re.compile(r"\bcsv\b|read_csv", re.I),
                 ".jsonl": re.compile(r"\bjson\b|jsonl|ndjson|read_json", re.I),
                 ".ndjson": re.compile(r"\bjson\b|jsonl|ndjson|read_json", re.I),
                 ".json": re.compile(r"\bjson\b|read_json", re.I),
                 ".parquet": re.compile(r"parquet|pyarrow", re.I)}


def discover_sample(near: Path, extra_roots: list[Path], script: Path | None = None) -> Path:
    """The sample input near the code: CSV, JSON Lines, Parquet or JSON.

    With several candidates, the script decides: a file it names, a file named like it
    (events.py -> events.jsonl), or the only file of the format it reads.
    """
    found: list[Path] = []
    if script is not None and script.is_file():  # a file the script names, relative to it or to the repository
        named = []
        for lit in data_files_named(script.read_text(encoding="utf-8", errors="replace")):
            for root in [script.parent, near, *extra_roots, Path.cwd()]:
                p = (root / lit)
                if p.is_file() and p.suffix.lower() in (".csv", ".jsonl", ".ndjson", ".parquet", ".json") \
                        and not (p.name in ("package.json", "tsconfig.json")):
                    named.append(p.resolve())
                    break
        named = list(dict.fromkeys(named))
        if len(named) == 1:
            return named[0]
    for root in [near, *extra_roots]:
        for sub in SAMPLE_DIRS:
            d = root / sub if sub else root
            if d.is_dir():
                found += sorted(p for pat in SAMPLE_PATTERNS for p in d.glob(pat) if p.is_file()
                                and not (pat == "*.json" and p.name in ("package.json", "tsconfig.json")))
    unique = list(dict.fromkeys(p.resolve() for p in found))
    if script is not None and len(unique) > 1:
        source = script.read_text(encoding="utf-8", errors="replace") if script.is_file() else ""
        for pick in (lambda p: p.name in source, lambda p: p.stem.lower() == script.stem.lower()):
            hits = [p for p in unique if pick(p)]
            if len(hits) == 1:
                return hits[0]
        hinted = [p for p in unique if _FORMAT_HINTS.get(p.suffix.lower(), re.compile("$^")).search(source)]
        if len({p.suffix.lower() for p in hinted}) >= 1:
            fmt = [p for p in hinted if p.suffix.lower() != ".json"] or hinted
            if len(fmt) == 1:
                return fmt[0]
    csvs = [p for p in unique if p.suffix.lower() == ".csv"]
    if len(unique) == 1 or len(csvs) == 1:
        return (unique if len(unique) == 1 else csvs)[0]
    if not unique:
        raise PlanError(f"no sample input (CSV, JSON Lines or Parquet) found near {near}; pass one with --sample")
    listing = "\n".join(f"  {p}" for p in unique[:10])
    raise PlanError(f"several files could be the sample; pick one with --sample:\n{listing}")


def detect_run(work: Path, side: Side, prog: str, sample: bytes, base_inv: Invocation) -> tuple[str, list[str]]:
    """Try the common calling conventions on the original and return the first that works."""
    attempts = []
    probe_dir = work / "probe"
    for convention in CONVENTIONS:
        template = convention.replace("{prog}", prog)
        inv = Invocation(template=template, timeout=base_inv.timeout, allow_any=base_inv.allow_any, max_memory_mb=base_inv.max_memory_mb,
                         pass_env=base_inv.pass_env, no_network=base_inv.no_network,
                         input_suffix=base_inv.input_suffix, output_suffix=base_inv.output_suffix)
        result = run_side(inv, side, probe_dir, sample)
        if result.ok and result.output:
            shutil.rmtree(probe_dir, ignore_errors=True)
            return template, attempts
        lines = [ln.strip() for ln in result.stderr.decode(errors="replace").splitlines() if ln.strip()]
        why = "timed out" if result.timed_out else (result.error or (lines[-1][:200] if lines else "no output"))
        attempts.append(f"{template}: {why}")
    shutil.rmtree(probe_dir, ignore_errors=True)
    first = attempts[0].split(": ", 1)[1] if attempts and ": " in attempts[0] else "it gave no output"
    hint = ""
    try:
        named = data_files_named(side.script.read_text(encoding="utf-8", errors="replace")) if side.script else []
    except OSError:
        named = []
    if named:
        hint = (f"\nThe script names fixed files ({', '.join(repr(n) for n in named[:3])}). fixwitness gives a script the "
                "sample as its first argument and expects the result at its second: read sys.argv[1] and write "
                "sys.argv[2], or wrap the script in a small file that does and pass it with --run.")
    raise PlanError(f"the original did not run on the sample: {first}\nfixwitness tried these ways of calling it:\n  "
                    + "\n  ".join(attempts) + hint
                    + "\nPass the command with --run, e.g. --run 'python3 {script} {input} {output}'")


# ---------------------------------------------------------------- SQL and dbt models

_TABLE_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def is_model_folder(p: Path | None) -> bool:
    return p is not None and p.is_dir() and ((p / "dbt_project.yml").is_file() or any(p.rglob("*.sql")))


def is_sql(cfg: Config, *scripts: Path | None) -> bool:
    """SQL mode: the scripts are .sql files or folders of models (or tables are given), and no run
    command overrides it."""
    if cfg.run or cfg.command or cfg.function:
        return False
    return bool(cfg.tables) or any(p is not None and (p.suffix.lower() == ".sql" or is_model_folder(p))
                                   for p in scripts)


def _roots_near(target: Path, extra: list[Path]) -> list[Path]:
    """Where data files are looked for: the code's folder and each parent up to the last extra root."""
    start = target if target.is_dir() else target.parent
    roots = [start, *start.parents[:3], *extra]
    return list(dict.fromkeys(roots))


def is_frame(cfg: Config, *scripts: Path | None) -> bool:
    """DataFrame mode: a function to call is named, the scripts are Python, and no run command overrides it."""
    return bool(cfg.function) and not (cfg.run or cfg.command) and all(
        p is None or p.suffix.lower() == ".py" for p in scripts)


def _pipeline_outputs(cfg: Config, folder: Path, tables: set[str], notes: list[str]) -> list[str]:
    """The models to compare: those named, or the original's final models (no other model reads them)."""
    try:
        models = {name: p.read_text(encoding="utf-8") for name, p in find_models(folder).items()}
    except SqlError as exc:
        raise PlanError(str(exc)) from exc
    if not models:
        raise PlanError(f"no .sql models in {folder}")
    if cfg.sql_outputs and cfg.sql_outputs != ["all"]:
        unknown = [o for o in cfg.sql_outputs if o not in models]
        if unknown:
            raise PlanError(f"output model(s) {', '.join(unknown)} are not in the original's models "
                            f"({', '.join(sorted(models))})")
        return list(cfg.sql_outputs)
    if cfg.sql_outputs == ["all"]:
        notes.append(f"comparing every model: {', '.join(sorted(models))}")
        return sorted(models)
    read = set()
    for name, raw in models.items():
        read |= dependencies(raw, set(models) | tables, name)
    final = sorted(set(models) - read)
    notes.append(f"pipeline: {len(models)} models; comparing the final one{'s' if len(final) != 1 else ''} "
                 f"({', '.join(final)}), which no other model reads (set sql_outputs to compare others)")
    return final


def _read_tables(cfg: Config, spec: dict[str, str], what: str) -> tuple[dict[str, Path], dict[str, bytes]]:
    paths, data = {}, {}
    for name, value in spec.items():
        if not _TABLE_NAME.fullmatch(name):
            raise PlanError(f"{what} name {name!r} must be a plain SQL identifier (letters, digits, _)")
        p = cfg.resolve(value)
        if not p.is_file():
            raise PlanError(f"{what} {name}: file not found: {p}")
        try:
            raw = table_bytes(p)  # CSV as it is; Parquet and JSON Lines converted to CSV
            parse_sample(raw)
        except (SampleError, ValueError) as exc:
            raise PlanError(f"{what} {name} ({p.name}): {exc}") from exc
        paths[name], data[name] = p.resolve(), raw
    return paths, data


def _side_path(side: Side) -> Path:
    return (side.root / side.script) if side.root is not None else side.script


def tables_needed(cfg: Config, side: Side) -> list[str]:
    """The tables the original reads: a function's required parameters, or a query's FROM/JOIN tables."""
    from fixwitness.discover import _functions, query_tables, required_params
    src = _side_path(side)
    if cfg.function:
        fn = _functions(src.read_text(encoding="utf-8")).get(cfg.function)
        if fn is None:
            raise PlanError(f"{src.name} has no top-level function {cfg.function}()")
        return required_params(fn)
    if src.is_dir():
        models = {p.stem for p in src.rglob("*.sql")}
        names = [t for p in sorted(src.rglob("*.sql")) for t in query_tables(p.read_text(encoding="utf-8"))]
        return list(dict.fromkeys(t for t in names if t not in models))
    return query_tables(src.read_text(encoding="utf-8"))


def _discover_tables(cfg: Config, side: Side, roots: list[Path], notes: list[str]) -> dict[str, str]:
    from fixwitness.discover import match_tables
    names = tables_needed(cfg, side)
    if not names:
        raise PlanError("could not tell which tables the code reads; pass --table NAME=FILE.csv for each")
    found, missing = match_tables(names, roots)
    if missing:
        what = "parameter" if cfg.function else "table"
        raise PlanError(f"no data file found for {what}(s) {', '.join(missing)}: put a sample named after each "
                        f"(for example data/{missing[0]}.csv, .parquet or .jsonl) next to the code, in data/ or "
                        f"seeds/, or pass --table {missing[0]}=FILE")
    notes.append("tables found by name: " + ", ".join(f"{n} = {p.name}" for n, p in found.items()))
    return {n: str(p) for n, p in found.items()}


def _sql_texts(side: Side) -> list[str]:
    path = side.script
    try:
        if path is None:
            return []
        if path.is_dir():
            return [p.read_text(encoding="utf-8", errors="replace") for p in sorted(path.rglob("*.sql"))[:200]]
        return [path.read_text(encoding="utf-8", errors="replace")]
    except OSError:
        return []


def _auto_dialect(cfg: Config, side_b: Side, side_a: Side, hint: tuple[str | None, str | None] | None, engine: str,
                  tables: set[str], notes: list[str]) -> Config:
    """Set cfg.dialect from what the project says it is written for, and say so in the notes.

    hint: (dialect, where it came from) from the dbt manifest or profile; (None, why not) when those were
    ambiguous. With no hint the SQL's own words decide, when they belong to exactly one dialect."""
    from fixwitness.dialect import detect_from_sql, probe
    if cfg.dialect or cfg.after_dialect or engine == "warehouse" or cfg.warehouse:
        return cfg
    before = _sql_texts(side_b)
    if hint and hint[0]:
        dialect, why = hint
    elif hint and hint[1]:
        notes.append("SQL dialect not detected: " + hint[1])
        return cfg
    else:
        dialect, why = detect_from_sql(before + _sql_texts(side_a))
        if not dialect:
            if why:
                notes.append("SQL dialect not detected: " + why)
            return cfg
    try:
        import sqlglot  # noqa: F401
    except ImportError:
        notes.append(f"SQL dialect auto-detected: {dialect} ({why}), but sqlglot is not installed, so the SQL ran as "
                     f"written on {engine}; pip install sqlglot (or: pip install 'fixwitness-data[dialects]') to translate it")
        return cfg
    problem = probe(before, dialect, engine, tables)
    if problem:
        notes.append(f"SQL dialect auto-detected: {dialect} ({why}), but sqlglot could not translate the original "
                     f"({problem}), so the SQL ran as written on {engine}; pass --dialect {dialect} to insist")
        return cfg
    notes.append(f"SQL dialect auto-detected: {dialect} ({why}); translated to {engine} with sqlglot. "
                 f"Pass --dialect NAME to choose another")
    return dataclasses.replace(cfg, dialect=dialect)


def _build_tables(cfg: Config, work: Path, canary_dir: Path, mode: str, side_b: Side, side_a: Side,
               inputs: dict, replay: dict, notes: list[str], folder: Path | None = None,
               search_roots: list[Path] | None = None, dialect_hint: tuple[str | None, str | None] | None = None) -> Plan:
    if cfg.tables:
        spec = dict(cfg.tables)
    elif cfg.sample:
        stem = cfg.resolve(cfg.sample).stem
        spec = {stem: cfg.sample}
        notes.append(f"table: {stem} (named after the sample file)")
    else:
        spec = _discover_tables(cfg, side_b, search_roots or [cfg.base_dir], notes)
    paths, tables = _read_tables(cfg, spec, "table")
    types = {name: table_types(raw) for name, raw in tables.items()}
    exact_file = folder / TYPES_FILE if folder is not None else None
    if exact_file is not None and exact_file.is_file():  # dbt: the types dbt gave the seeds
        exact = json.loads(exact_file.read_text(encoding="utf-8"))
        exact = exact.get("types", {}) if "adapter" in exact else exact
        from fixwitness.sql import seed_column_key
        for name, cols in exact.items():
            by_key = {seed_column_key(c): t for c, t in cols.items()}
            for col in types.get(name, {}):
                if seed_column_key(col) in by_key:
                    types[name][col] = kind_of(by_key[seed_column_key(col)])
    if cfg.function:
        return _finish_frame(cfg, work, canary_dir, mode, side_b, side_a, inputs, replay, notes, paths, tables, types)
    wh_env, wh_pass = {}, []
    if cfg.warehouse:
        from fixwitness.warehouse import SECRET_ENV, URL_ENV, WarehouseError, check_url
        try:
            kind = check_url(cfg.warehouse)
        except WarehouseError as exc:
            raise PlanError(str(exc)) from exc
        engine = "warehouse"
        wh_env, wh_pass = {URL_ENV: cfg.warehouse,
                           "FIXWITNESS_STATEMENT_TIMEOUT": str(int(max(cfg.timeout, 120)))}, SECRET_ENV[kind]
        notes.append(f"SQL runs in your {kind} warehouse ({cfg.warehouse}): each run gets its own schema, "
                     f"dropped after it; the SQL runs as written")
    else:
        try:
            engine = choose_engine(cfg.engine)
        except SqlError as exc:
            raise PlanError(str(exc)) from exc
        notes.append(f"SQL engine: {engine}" + ("" if engine == "duckdb" or cfg.dialect else
                                                 " (pip install duckdb to check with DuckDB's SQL, which is closer to a warehouse's)"))
    if not cfg.function:
        cfg = _auto_dialect(cfg, side_b, side_a, dialect_hint, engine, set(spec), notes)
    if cfg.dialect and engine != "warehouse":
        try:
            import sqlglot  # noqa: F401
        except ImportError:
            raise PlanError(f"dialect = {cfg.dialect} needs sqlglot to translate the SQL: pip install sqlglot") from None
        from sqlglot.dialects.dialect import Dialect
        try:
            Dialect.get_or_raise(cfg.dialect)
        except ValueError as exc:
            raise PlanError(f"unknown SQL dialect {cfg.dialect!r}: {exc}") from None
        notes.append(f"SQL written for {cfg.dialect}, translated to {engine} with sqlglot")
    if cfg.after_dialect and engine == "warehouse":
        raise PlanError("after_dialect translates the changed SQL locally; it cannot be used with a warehouse")
    if cfg.after_dialect:
        try:
            import sqlglot  # noqa: F401
        except ImportError:
            raise PlanError(f"after_dialect = {cfg.after_dialect} needs sqlglot: pip install sqlglot") from None
        from sqlglot.dialects.dialect import Dialect
        try:
            Dialect.get_or_raise(cfg.after_dialect)
        except ValueError as exc:
            raise PlanError(f"unknown SQL dialect {cfg.after_dialect!r}: {exc}") from None
        notes.append(f"the changed SQL is written for {cfg.after_dialect} and the original for "
                     f"{cfg.dialect or engine}; each is translated to {engine} with sqlglot, so the comparison shows "
                     f"what the migration changes, including differences between the two warehouses' functions")
    if engine != "warehouse" and not cfg.function:
        from fixwitness.transfer import transfer_notes
        for text_side, d in ((side_b, cfg.dialect), (side_a, cfg.after_dialect or cfg.dialect)):
            for n in transfer_notes(_sql_texts(text_side), d):
                if n not in notes:
                    notes.append(n)
    outputs = None
    if folder is not None:
        outputs = _pipeline_outputs(cfg, folder, set(spec), notes)
    template = (f"{shlex.quote(sys.executable)} -m fixwitness.sqlrun --engine {engine} --dbt {cfg.dbt}"
                + (f" --dialect {cfg.dialect}" if cfg.dialect else "")
                + (f" --outputs {','.join(outputs)}" if outputs else "")
                + (" --ordered" if cfg.sql_ordered else "") + " {script} {input} {output}")
    inv = Invocation(template=template, timeout=max(cfg.timeout, 120) if wh_env else cfg.timeout, max_memory_mb=cfg.max_memory_mb,
                     allow_any=cfg.allow_any_command, pass_env=list(cfg.pass_env) + wh_pass,
                     no_network=cfg.no_network and not wh_env, input_suffix=".json",
                     output_suffix=".csv", require_script=True,
                     env={"PYTHONPATH": str(Path(__file__).resolve().parent.parent), **wh_env})
    first = next(iter(paths.values()))
    plan = Plan(mode=mode, before=side_b, after=side_a, invocation=inv, sample_path=first,
                sample=make_bundle(tables, types), output="csv", work=work, canary_dir=canary_dir, notes=notes,
                inputs=inputs | {"tables": {n: {"name": p.name, "sha256": sha256_file(p)}
                                            for n, p in paths.items()}, "engine": engine},
                replay=replay | {"tables": {n: str(p) for n, p in paths.items()}, "run": template})
    plan.sql = {"tables": tables, "types": types, "engine": engine, "incident_tables": {}, "outputs": outputs,
                "dialect": cfg.dialect}
    if cfg.after_dialect:
        t_after = (f"{shlex.quote(sys.executable)} -m fixwitness.sqlrun --engine {engine} --dbt {cfg.dbt}"
                   + f" --dialect {cfg.after_dialect}"
                   + (f" --outputs {','.join(outputs)}" if outputs else "")
                   + (" --ordered" if cfg.sql_ordered else "") + " {script} {input} {output}")
        plan.after_invocation = dataclasses.replace(inv, template=t_after)
        plan.replay["run_after"] = t_after
    return _with_tables_incident(cfg, plan, tables, types, outputs)


def _finish_frame(cfg: Config, work: Path, canary_dir: Path, mode: str, side_b: Side, side_a: Side,
                  inputs: dict, replay: dict, notes: list[str], paths: dict[str, Path],
                  tables: dict[str, bytes], types: dict) -> Plan:
    """A Python function over DataFrames: the same generated tables as SQL mode, called through pyrun."""
    from fixwitness.pyrun import detect_library
    libs = []
    for side in (side_b, side_a):
        src = (side.root / side.script) if side.root is not None else side.script
        lib = detect_library(src.read_text(encoding="utf-8")) if cfg.library == "auto" else cfg.library
        try:
            __import__(lib)
        except ImportError:
            raise PlanError(f"the {side.label} uses {lib}, which is not installed here (pip install {lib})") from None
        libs.append(lib)
    notes.append(f"DataFrame function {cfg.function}(): "
                 + (f"{libs[0]}" if libs[0] == libs[1] else f"original uses {libs[0]}, fix uses {libs[1]}")
                 + "; tables loaded with the sample's column types")
    engine = libs[0] if libs[0] == libs[1] else f"{libs[0]} -> {libs[1]}"
    template = (f"{shlex.quote(sys.executable)} -m fixwitness.pyrun --function {cfg.function} --library {cfg.library}"
                + (" --ordered" if cfg.sql_ordered else "") + " {script} {input} {output}")
    inv = Invocation(template=template, timeout=cfg.timeout, max_memory_mb=cfg.max_memory_mb, allow_any=cfg.allow_any_command,
                     pass_env=cfg.pass_env, no_network=cfg.no_network, input_suffix=".json",
                     output_suffix=".csv", require_script=True,
                     env={"PYTHONPATH": str(Path(__file__).resolve().parent.parent)})
    plan = Plan(mode=mode, before=side_b, after=side_a, invocation=inv, sample_path=next(iter(paths.values())),
                sample=make_bundle(tables, types), output="csv", work=work, canary_dir=canary_dir, notes=notes,
                inputs=inputs | {"tables": {n: {"name": p.name, "sha256": sha256_file(p)}
                                            for n, p in paths.items()}, "engine": engine},
                replay=replay | {"tables": {n: str(p) for n, p in paths.items()}, "run": template})
    plan.sql = {"tables": tables, "types": types, "engine": engine, "incident_tables": {}, "outputs": None,
                "function": cfg.function, "libraries": libs}
    return _with_tables_incident(cfg, plan, tables, types, None)


def _with_tables_incident(cfg: Config, plan: Plan, tables: dict[str, bytes], types: dict,
                          outputs: list[str] | None) -> Plan:

    inc_spec = dict(cfg.incident_tables or {})
    if not inc_spec and cfg.incident:
        if len(tables) != 1:
            raise PlanError("with several tables, give the incident as incident_tables "
                            "(--incident-table NAME=FILE.csv)")
        inc_spec = {next(iter(tables)): cfg.incident}
    if inc_spec:
        unknown = sorted(set(inc_spec) - set(tables))
        if unknown:
            raise PlanError(f"incident table(s) {', '.join(unknown)} are not among the tables ({', '.join(tables)})")
        inc_paths, inc_data = _read_tables(cfg, inc_spec, "incident table")
        plan.sql["incident_tables"] = inc_data
        plan.incident = make_bundle({**tables, **inc_data}, types)
        plan.incident_path = next(iter(inc_paths.values()))
        plan.inputs["incident_tables"] = {n: {"name": p.name, "sha256": sha256_file(p)}
                                          for n, p in inc_paths.items()}
        plan.replay["incident_tables"] = {n: str(p) for n, p in inc_paths.items()}
    if cfg.incident_expected:
        if not inc_spec:
            raise PlanError("--incident-expected needs an incident (--incident-table NAME=FILE.csv)")
        p = cfg.resolve(cfg.incident_expected)
        if not p.is_file():
            raise PlanError(f"expected-output file not found: {p}")
        plan.incident_expected = p.read_bytes()
        plan.inputs["incident_expected"] = {"name": p.name, "sha256": sha256_bytes(plan.incident_expected)}
        plan.replay["incident_expected"] = str(p.resolve())
        if outputs is not None:
            if len(outputs) != 1:
                raise PlanError(f"the expected output is one CSV, but {len(outputs)} models are compared "
                                f"({', '.join(outputs)}); name the model it is for with sql_outputs")
            plan.incident_expected = make_outputs({outputs[0]: plan.incident_expected})
    return plan


# ---------------------------------------------------------------- dbt projects

def dbt_project_for(cfg: Config, target: Path | None, root: Path) -> Path | None:
    """The dbt project a target is in, when the project should be compiled by dbt itself."""
    from fixwitness.dbtmode import find_project
    if cfg.dbt == "off" or cfg.run or cfg.command or cfg.function or target is None:
        return None
    if target.is_file() and target.suffix.lower() not in (".sql", ".yml", ".yaml", ".csv"):
        return None
    from fixwitness.dbtmode import runnable_project
    project = find_project(target, root)
    return runnable_project(project) if project is not None else None


def _model_source(project: Path | None, rel: str) -> str:
    """The Jinja source of a model, in the project or in one of its packages."""
    if project is None or not rel:
        return ""
    # a package's tests project (integration_tests/) builds the package that holds the model one level up
    for base in (project, project.parent, project.parent.parent):
        direct = base / rel
        if direct.is_file():
            return direct.read_text(encoding="utf-8", errors="replace")
    return ""


def _refuse_command_dependent(g0, g1, projects, changed: list[str]) -> None:
    """A model that branches on the dbt command (`flags.WHICH`) renders differently under `dbt compile`, which
    is how fixwitness reads the SQL, and under `dbt run`, which is how it is built. When the change touches that
    branch the compiled SQL differs for a reason that does not exist in a real run, so a verdict would be wrong.
    A side whose SQL is the one `dbt run` rendered (dbtmode.RUN_RENDERED_KEY) is what a real run builds, so it
    is comparable; the check refuses only while a side that branches on flags.WHICH still has compile SQL."""
    for name in changed:
        old, new = (_model_source(projects[0], g0.paths.get(name, "")), _model_source(projects[1], g1.paths.get(name, "")))
        compile_only = [src for src, g in ((old, g0), (new, g1))
                        if "flags.WHICH" in src and name not in getattr(g, "run_rendered", set())]
        if old != new and compile_only:
            raise PlanError(f"{name} branches on the dbt command (flags.WHICH) and the change touches it: under `dbt "
                            "compile`, which fixwitness uses to read the SQL, it renders differently from `dbt run`, "
                            "so the two compiled versions are not comparable. Not checked")


def _manifest_dict(path: Path):
    """The manifest read into memory: the work folder that holds it is removed when the plan is left."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return path


def _build_dbt(cfg: Config, work: Path, canary_dir: Path, mode: str, manifests: tuple[Path, Path],
               projects: tuple[Path | None, Path | None], inputs: dict, replay: dict, notes: list[str],
               search_roots: list[Path], upgrade: tuple | None = None) -> Plan:
    from fixwitness.dbtmode import (DbtError, changed_models, compared_models, read_manifest,
                                    write_models)
    try:
        g0, g1 = read_manifest(manifests[0], projects[0]), read_manifest(manifests[1], projects[1])
    except (DbtError, OSError, ValueError, KeyError) as exc:
        raise PlanError(f"could not read the dbt manifest: {exc}") from exc
    changed = changed_models(g0, g1)
    from fixwitness.dbtmode import unchecked_models
    unchecked = [] if upgrade is not None else unchecked_models(
        g0, g1, changed, lambda _, old, new: _model_source(projects[0], old) != _model_source(projects[1], new))
    if upgrade is not None:
        # The code is the same: what can differ is how each version builds and computes it, so every model
        # present in both is a candidate, whether or not the compiled SQL changed.
        compiled_differently = changed
        changed = sorted(set(g0.models) & set(g1.models))
        if not changed:
            raise PlanError("the two builds have no model in common")
    elif not changed:
        if unchecked:
            raise PlanError(f"the change reaches models that could not be run: {', '.join(unchecked)}. Not checked")
        raise NoCompiledChange("no dbt model's compiled SQL changed between the two versions", g0.adapter or g1.adapter)
    if upgrade is None:
        _refuse_command_dependent(g0, g1, projects, changed)
    outputs = list(cfg.sql_outputs) if cfg.sql_outputs and cfg.sql_outputs != ["all"] else (
        sorted(g0.models) if cfg.sql_outputs == ["all"] else compared_models(g0, changed))
    if not outputs:
        raise PlanError(f"the changed models ({', '.join(changed)}) are new: there is no original to compare")
    if upgrade is not None:
        notes.append(f"dbt upgrade: {len(g0.models)} models; compiled SQL differs between the two dbt versions in "
                     + (", ".join(compiled_differently) if compiled_differently else "no model")
                     + f"; comparing {', '.join(outputs)}")
    else:
        notes.append(f"dbt: {len(g0.models)} models; compiled SQL changed in {', '.join(changed)}; comparing "
                     f"{', '.join(outputs)}"
                     + ("" if cfg.sql_outputs else " (the changed models and everything downstream of them, "
                        "staging included)"))
    for skipped in sorted(set(g0.skipped) | set(g1.skipped)):
        notes.append(f"dbt: not run: {skipped}")
    # Tables: the seeds (cut to their first rows) and a sample for each source, of those the compared
    # models read, directly or through other models.
    from fixwitness.dbtmode import upstream
    texts = [sql for g in (g0, g1) for m, sql in _bare_models(g).items() if m in upstream(g, outputs)]
    reads = lambda t: any(f'"{t}"' in sql for sql in texts)  # noqa: E731
    # The tables the changed models read, directly or through the models they build on: the change
    # can only matter to data that reaches it, so these are the tables whose columns get focus.
    changed_texts = [sql for g in (g0, g1) for m, sql in _bare_models(g).items() if m in upstream(g, changed)]
    reads_changed = lambda t: any(f'"{t}"' in sql for sql in changed_texts)  # noqa: E731
    spec: dict[str, str] = {}
    from fixwitness.dbtmode import seed_table, seed_types
    stored_types = {**seed_types(manifests[0])[1], **seed_types(manifests[1])[1]}
    for name, path in {**g0.seeds, **g1.seeds}.items():
        if path.is_file() and reads(name):
            other = g0.seeds.get(name) if g1.seeds.get(name) == path else g1.seeds.get(name)
            stored = list((stored_types.get(name) or {}).keys()) or None
            spec[name] = str(seed_table([path] + ([other] if other is not None and other.is_file() else []),
                                        work / "dbt" / "seeds" / f"{name}.csv", stored))
    sources = {**g0.sources, **g1.sources}
    given = dict(cfg.tables or {})
    wanted = sorted(t for t in sources if reads(t))
    missing = []
    for table in wanted:
        src, name = sources[table]
        hit = given.get(table) or given.get(f"{src}.{name}") or given.get(name)
        if hit is None:
            from fixwitness.discover import match_tables
            found, _ = match_tables([name], search_roots)
            hit = str(found[name]) if name in found else None
        if hit is None:
            missing.append(f"{src}.{name}")
        else:
            spec[table] = hit
    if not missing:
        from fixwitness.fksample import sample_tables
        src_tables = {t: Path(spec[t]) for t in wanted if t in spec and Path(spec[t]).is_file()}
        if src_tables:
            cut, cut_notes = sample_tables(src_tables, work / "dbt" / "samples")
            spec.update({t: str(p) for t, p in cut.items()})
            if cut_notes:
                notes.append("dbt: " + "; ".join(cut_notes))
    if missing:
        raise NoSourceSample(f"no sample for the dbt source(s) {', '.join(missing)}: put a CSV named after each "
                             f"table in the project's seeds/ or data/ folder, or pass --table {missing[0].split('.')[-1]}=FILE",
                             tuple(_manifest_dict(m) for m in manifests), missing)
    if not spec:
        raise PlanError("the project has no seeds and no sources with a sample: nothing to load")
    d0, d1 = work / "dbt" / "original", work / "dbt" / "fix"
    write_models(g0, d0)
    write_models(g1, d1)
    # The column types dbt gave the seeds, so every case is loaded exactly as dbt loads the seeds.
    from fixwitness.dbtmode import seed_types
    (a1, t1), (a0, t0) = seed_types(manifests[1]), seed_types(manifests[0])
    exact = {t: cols for t, cols in {**t1, **t0}.items() if t in spec}
    if exact:
        body = json.dumps({"adapter": a0 or a1, "types": dict(sorted(exact.items()))}, indent=1) + "\n"
        for d in (d0, d1):
            (d / TYPES_FILE).write_text(body, encoding="utf-8")
        notes.append(f"dbt: seeds loaded with the column types dbt gave them ({len(exact)} tables)")
    engine, dialect, hint = cfg.engine, cfg.dialect, None
    if not dialect and not cfg.warehouse:
        from fixwitness.dialect import profile_adapter, sqlglot_dialect
        if g0.adapter != "duckdb":  # compiled for a warehouse: its SQL is translated with sqlglot
            hint = (sqlglot_dialect(g0.adapter), f"the manifest's adapter_type is {g0.adapter}")
        else:  # compiled here with dbt-duckdb: the project's own profile says what the SQL was written for
            proj = next((p for p in projects if p is not None), None)
            real = Path(replay["path"]) if replay.get("path") else None
            if proj is not None:
                from fixwitness.dbtmode import project_settings
                found, how = profile_adapter(project_settings(proj).get("profile"),
                                             [d for d in (real, proj) if d is not None and d.is_dir()])
                adapter = found
                if adapter and sqlglot_dialect(adapter):
                    hint = (sqlglot_dialect(adapter), f"dbt {how}: type {adapter}")
                elif how and not adapter:
                    hint = (None, how)
    sub = dataclasses.replace(cfg, tables=spec, sql_outputs=outputs, dbt="off", engine=engine, dialect=dialect)
    pipeline_info = None
    if upgrade is None:  # whole-pipeline view: schema/config changes, what each change reaches, what was not checked
        try:
            from fixwitness import pipeline
            pipeline_info = pipeline.analyze(manifests[0], manifests[1], compared=outputs).to_dict()
        except Exception as exc:  # an extra view must never stop the data check
            notes.append(f"pipeline report skipped: {exc}")
    plan = _build_tables(sub, work, canary_dir, mode, Side("original", None, d0), Side("fix", None, d1),
                         inputs | {"dbt": {"changed_models": changed, "compared": outputs, "adapter": g0.adapter,
                                           "changed_tables": sorted(t for t in spec if reads_changed(t)),
                                           **({"unchecked": unchecked} if unchecked else {}),
                                           **({"pipeline": pipeline_info} if pipeline_info else {})}},
                         replay, notes, d0, search_roots, hint)
    plan.sql["contracts"] = g0.contracts  # the original project's tests, as rules on the inputs
    plan.replay.pop("tables", None)  # the tables are rebuilt from the project on replay
    plan.replay.pop("incident_tables", None) if not cfg.incident_tables else None
    plan.replay["dbt_project"] = True
    plan.replay["dbt_tables"] = {k: str(cfg.resolve(v)) for k, v in (cfg.tables or {}).items()} or None
    return plan


def _bare_models(g) -> dict[str, str]:
    from fixwitness.dbtmode import bare_sql
    return {m: bare_sql(g, m) for m in g.models}


def _dbt_adapter(cfg: Config) -> str:
    """The dbt adapter fixwitness compiles with: your warehouse's (with --warehouse), else DuckDB."""
    if not cfg.warehouse:
        return "duckdb"
    from fixwitness.warehouse import WarehouseError, parse_url
    try:
        return parse_url(cfg.warehouse)["kind"]
    except WarehouseError as exc:
        raise PlanError(str(exc)) from exc


def _compile_both(t0_project: Path, t1_project: Path, work: Path, notes: list[str],
                  warehouse: str | None = None, lenient: bool = False) -> tuple[Path, Path]:
    from fixwitness.dbtmode import ADAPTER_PIP, DbtError, compile_cached, gated_vars
    t0_tree, t1_tree = work / "trees" / "t0", work / "trees" / "t1"
    try:
        if t0_project.is_relative_to(t0_tree) and t1_project.is_relative_to(t1_tree):
            enable = gated_vars(t0_tree, t1_tree)
            if enable:
                notes.append("dbt: switched on " + ", ".join(sorted(enable)) + " (the variables that enable the models "
                             "the change edited; they are off by default, so the change would compile to nothing)")
            m0 = compile_cached(t0_tree, t0_project, work / "dbt" / "build0", notes, warehouse, enable=enable,
                                lenient=lenient)
            m1 = compile_cached(t1_tree, t1_project, work / "dbt" / "build1", notes, warehouse, enable=enable,
                                lenient=lenient)
        else:
            from fixwitness.dbtmode import compile_project
            m0 = compile_project(t0_project, work / "dbt" / "build0", notes=notes, warehouse=warehouse, lenient=lenient)
            m1 = compile_project(t1_project, work / "dbt" / "build1", notes=notes, warehouse=warehouse, lenient=lenient)
    except DbtError as exc:
        raise PlanError(str(exc)) from exc
    from fixwitness.warehouse import parse_url
    adapter = ADAPTER_PIP[parse_url(warehouse)["kind"] if warehouse else "duckdb"]
    where = "in a private schema of your warehouse, dropped afterwards" if warehouse else "in a private DuckDB file"
    notes.append(f"dbt: both versions built on the seeds and compiled by dbt ({adapter} adapter, {where}), so "
                 "macros and packages are rendered by dbt" + (f" (through the test project {t1_project.name}/)"
                                                             if (t1_project.parent / "dbt_project.yml").is_file() else ""))
    return m0, m1


# ---------------------------------------------------------------- build

def build_plan(cfg: Config) -> Plan:
    cfg.require_target()
    mode = cfg.mode()
    tmp = tempfile.TemporaryDirectory(prefix="fixwitness-")
    work = Path(tmp.name)
    canary_dir = work / "canaries"
    canary_dir.mkdir()
    try:
        if cfg.no_network and not no_network_available():
            raise PlanError("--no-network needs Linux with unprivileged user namespaces ('unshare -rn' failed)")
        plan = _build_git(cfg, work, canary_dir) if mode == "git" else _build_files(cfg, work, canary_dir)
        plan._tmp = tmp
        return plan
    except BaseException:
        tmp.cleanup()
        raise


def _load_incident(cfg: Config) -> tuple[Path | None, bytes | None]:
    if not cfg.incident:
        return None, None
    p = cfg.resolve(cfg.incident)
    if not p.is_file():
        raise PlanError(f"incident file not found: {p}")
    return p.resolve(), p.read_bytes()


def _with_incident(plan: "Plan", path: Path | None, data: bytes | None, cfg: Config | None = None) -> "Plan":
    if path is not None:
        plan.incident_path, plan.incident = path, data
        plan.inputs["incident"] = {"name": path.name, "sha256": sha256_bytes(data)}
        plan.replay["incident"] = str(path)
    if cfg is not None and cfg.incident_expected:
        if path is None:
            raise PlanError("--incident-expected needs --incident")
        p = cfg.resolve(cfg.incident_expected)
        if not p.is_file():
            raise PlanError(f"expected-output file not found: {p}")
        plan.incident_expected = p.read_bytes()
        plan.inputs["incident_expected"] = {"name": p.name, "sha256": sha256_bytes(plan.incident_expected)}
        plan.replay["incident_expected"] = str(p.resolve())
    return plan


def _output_suffix(output: str, fmt: str, cfg: Config, input_suffix: str) -> str:
    """The name of the output file the program is given: what a program of this kind writes."""
    if fmt in ("parquet", "json") and not cfg.output:
        return input_suffix  # JSON Lines in, JSON Lines out; Parquet in, Parquet out
    return {"csv": ".csv", "json": ".json"}.get(output, ".txt")


def _base_invocation(cfg: Config, sample_path: Path, template: str | None, require_script: bool) -> Invocation:
    output = cfg.output or "csv"
    return Invocation(template=template or "", timeout=cfg.timeout, max_memory_mb=cfg.max_memory_mb, allow_any=cfg.allow_any_command,
                      pass_env=cfg.pass_env, no_network=cfg.no_network,
                      input_suffix=sample_path.suffix or ".csv",
                      output_suffix=".csv" if output == "csv" else ".txt", require_script=require_script)


def sample_format(path: Path, data: bytes) -> str:
    """csv, json or parquet; the sample is checked so a bad one fails here, not on every case."""
    from fixwitness.formats import is_json_name, is_parquet, parse_json_sample, parquet_table
    try:
        if is_parquet(data):
            parquet_table(data)
            return "parquet"
        if is_json_name(path.name) or data.lstrip()[:1] in (b"[", b"{"):
            parse_json_sample(data)
            return "json"
    except SampleError as exc:
        raise PlanError(f"sample {path.name}: {exc}") from exc
    except Exception as exc:  # pyarrow could not read it
        raise PlanError(f"sample {path.name} is not a readable Parquet file: {exc}") from exc
    return "csv"


def _finish(cfg: Config, inv: Invocation, plan_notes: list[str], fmt: str = "csv") -> str:
    """Pick the comparison mode once the run command is known."""
    if cfg.output:
        return cfg.output
    if fmt == "json":
        plan_notes.append("outputs are compared as JSON when they parse as JSON (or JSON Lines), else as CSV")
        return "json"
    if fmt == "parquet":
        plan_notes.append("Parquet outputs are compared by value (read with pyarrow); other outputs as CSV")
        return "csv"
    if "{output}" in inv.template and inv.input_suffix.lower() == ".csv":
        return "csv"
    if inv.input_suffix.lower() == ".csv":
        plan_notes.append("output is standard output; it is compared as CSV if it parses, else as text")
        return "csv"
    return "text"


def _build_upgrade(cfg: Config, work: Path, canary_dir: Path) -> Plan:
    """The same dbt project built and run with two sets of package versions (--dbt-upgrade OLD NEW)."""
    from fixwitness.dbtmode import DbtError, cache_dir, compile_project, find_project, runnable_project
    from fixwitness.upgrade import UpgradeError, describe, parse_requirements, prepare
    target = cfg.resolve(cfg.path or ".").resolve()
    if not target.exists():
        raise PlanError(f"not found: {target}")
    found = find_project(target, target if target.is_dir() else target.parent) or find_project(target, Path(target.anchor))
    if found is None:
        raise PlanError(f"{target} is not in a dbt project (no dbt_project.yml)")
    shown = found
    root = found
    if cfg.warehouse:
        raise PlanError("--dbt-upgrade builds on DuckDB; it can't be combined with --warehouse")
    from fixwitness.sql import have_duckdb
    if not have_duckdb():
        raise PlanError("--dbt-upgrade needs DuckDB in the environment that runs fixwitness (it loads the generated "
                        "inputs): pip install duckdb")
    if cfg.engine in ("auto", None, ""):
        cfg = dataclasses.replace(cfg, engine="duckdb")  # never the SQLite fallback: both sides are DuckDB builds
    try:
        reqs = [parse_requirements(s) for s in cfg.dbt_upgrade]
        base = cache_dir()
        envs = [prepare(r, base.parent / "venvs" if base is not None else None, work / "venvs") for r in reqs]
    except UpgradeError as exc:
        raise PlanError(str(exc)) from exc
    notes: list[str] = []
    manifests, projects = [], []
    for i, env in enumerate(envs):
        tree = work / "trees" / f"u{i}"
        shutil.copytree(root, tree, ignore=shutil.ignore_patterns(".git", "target", "dbt_packages", "logs", "*.duckdb",
                                                                  "node_modules", "__pycache__", ".venv", "venv"))
        project = runnable_project(tree)
        projects.append(project)
        try:
            manifests.append(compile_project(project, work / "dbt" / f"build{i}", notes=notes, dbt_bin=env.bin))
        except DbtError as exc:
            side = ("original", "new")[i]
            raise PlanError(f"the {side} dbt versions ({env.label()}) could not build {shown.name}: {exc}") from exc
    d = [describe(e) for e in envs]
    notes.append(f"dbt upgrade: the same project, {shown.name}, built twice. Original: {envs[0].label()}. "
                 f"New: {envs[1].label()}. Each side's models are run by its own environment's DuckDB; "
                 "every model both versions built is compared.")
    inputs = {"mode": "files", "dbt_upgrade": {"project": shown.name, "original": d[0], "new": d[1]}}
    replay = {"mode": "files", "dbt_upgrade": list(cfg.dbt_upgrade), "path": str(target)}
    plan = _build_dbt(cfg, work, canary_dir, "files", (manifests[0], manifests[1]), (projects[0], projects[1]),
                      inputs, replay, notes, [projects[0], *(projects[0] / s for s in ("seeds", "data")), root],
                      upgrade=(envs[0], envs[1]))
    # Each side imports its own environment's DuckDB. The default PYTHONPATH is the folder that holds the
    # fixwitness package, which for an installed copy is the host's site-packages: its duckdb would then
    # shadow both environments' and hide the difference. A private folder holds fixwitness and nothing else.
    only = work / "fwpath"
    only.mkdir(exist_ok=True)
    link = only / "fixwitness"
    pkg = Path(__file__).resolve().parent
    try:
        link.symlink_to(pkg, target_is_directory=True)
    except OSError:
        shutil.copytree(pkg, link, ignore=shutil.ignore_patterns("__pycache__"))
    plan.invocation = dataclasses.replace(plan.invocation, env={**plan.invocation.env, "PYTHONPATH": str(only)})
    quoted = shlex.quote(sys.executable)
    plan.invocation = dataclasses.replace(
        plan.invocation, template=plan.invocation.template.replace(quoted, shlex.quote(str(envs[0].python)), 1))
    plan.after_invocation = dataclasses.replace(
        plan.invocation, template=plan.invocation.template.replace(shlex.quote(str(envs[0].python)),
                                                                   shlex.quote(str(envs[1].python)), 1))
    plan.replay["run"] = plan.invocation.template
    plan.replay["run_after"] = plan.after_invocation.template
    return plan


def _build_files(cfg: Config, work: Path, canary_dir: Path) -> Plan:
    if cfg.dbt_upgrade:
        return _build_upgrade(cfg, work, canary_dir)
    if cfg.manifest and cfg.base_manifest and not (cfg.before or cfg.after):
        m0, m1 = cfg.resolve(cfg.base_manifest), cfg.resolve(cfg.manifest)
        for p in (m0, m1):
            if not p.is_file():
                raise PlanError(f"manifest not found: {p}")
        project = cfg.base_dir if (cfg.base_dir / "dbt_project.yml").is_file() else None
        return _build_dbt(cfg, work, canary_dir, "files", (m0, m1), (project, project),
                          {"mode": "files", "base_manifest": {"name": m0.name, "sha256": sha256_file(m0)},
                           "manifest": {"name": m1.name, "sha256": sha256_file(m1)}},
                          {"mode": "files", "base_manifest": str(m0.resolve()), "manifest": str(m1.resolve())},
                          [], [cfg.base_dir, *(cfg.base_dir / d for d in ("seeds", "data"))])
    before, after = cfg.resolve(cfg.before), cfg.resolve(cfg.after)
    for label, p in (("before", before), ("after", after)):
        if not p.exists():
            raise PlanError(f"{label} file not found: {p}")
    if before.is_dir() != after.is_dir():
        raise PlanError("compare a file with a file, or a folder of models with a folder of models")
    if before.is_dir() and not (is_model_folder(before) and is_sql(cfg, before)):
        raise PlanError(f"{before} is a folder; folders are compared as SQL/dbt models and it has no .sql files")
    notes: list[str] = []
    if is_sql(cfg, before, after) or is_frame(cfg, before, after):
        return _build_tables(
            cfg, work, canary_dir, "files", Side("original", None, before.resolve()), Side("fix", None, after.resolve()),
            {"mode": "files", "before": {"name": before.name, "sha256": sha256_file(before)},
             "after": {"name": after.name, "sha256": sha256_file(after)}},
            {"mode": "files", "before": str(before.resolve()), "after": str(after.resolve())}, notes,
            before.resolve() if before.is_dir() else None,
            _roots_near(after.resolve(), [before.resolve().parent, cfg.base_dir]))
    if cfg.sample:
        sample_path = cfg.resolve(cfg.sample)
    else:
        sample_path = discover_sample(after.parent, [before.parent], after)
        notes.append(f"sample: found {sample_path.name} next to the script")
    if not sample_path.is_file():
        raise PlanError(f"sample file not found: {sample_path}")
    sample = sample_path.read_bytes()
    fmt = sample_format(sample_path, sample)
    side_b = Side("original", None, before.resolve())
    side_a = Side("fix", None, after.resolve())
    inv = _base_invocation(cfg, sample_path, cfg.run, True)
    prog_b, prog_a = program_for(before), program_for(after)
    if not cfg.run:
        prog = prog_b or prog_a
        if not prog:
            raise PlanError(f"cannot tell how to run {before.name}; pass --run, e.g. --run 'python3 {{script}} {{input}}'")
        inv.template, _ = detect_run(work, side_b, prog, sample, inv)
        notes.append(f"run command: detected '{inv.template}'")
    inv_a = None
    if cfg.run_after or (not cfg.run and prog_a and prog_b and prog_a != prog_b):
        inv_a = dataclasses.replace(inv, template=cfg.run_after or "")
        if not cfg.run_after:  # e.g. a shell script rewritten in Python
            inv_a.template, _ = detect_run(work, side_a, prog_a, sample, inv_a)
            notes.append(f"fix run command: detected '{inv_a.template}'")
    output = _finish(cfg, inv, notes, fmt)
    inv.output_suffix = _output_suffix(output, fmt, cfg, inv.input_suffix)
    if inv_a is not None:
        inv_a.output_suffix = inv.output_suffix
    plan = _with_incident(Plan(
        mode="files", before=side_b, after=side_a, invocation=inv, sample_path=sample_path.resolve(),
        sample=sample, output=output, work=work, canary_dir=canary_dir, notes=notes,
        inputs={"mode": "files",
                "before": {"name": before.name, "sha256": sha256_file(before)},
                "after": {"name": after.name, "sha256": sha256_file(after)},
                "sample": {"name": sample_path.name, "sha256": sha256_bytes(sample)}},
        replay={"mode": "files", "before": str(before.resolve()), "after": str(after.resolve()),
                "sample": str(sample_path.resolve()), "run": inv.template,
                "run_after": inv_a.template if inv_a else None},
    ), *_load_incident(cfg), cfg)
    plan.after_invocation = inv_a
    plan.sample_format = fmt
    return plan


def _build_git(cfg: Config, work: Path, canary_dir: Path) -> Plan:
    target_abs = cfg.resolve(cfg.path) if cfg.path else None
    if target_abs is not None and not target_abs.exists():
        raise PlanError(f"file not found: {target_abs}")
    if target_abs is not None and target_abs.is_dir() and not is_model_folder(target_abs):
        raise PlanError(f"{target_abs} is a folder; folders are compared as SQL/dbt models and it has no .sql files")
    anchor = target_abs if target_abs is not None and target_abs.is_dir() else (
        target_abs.parent if target_abs is not None else cfg.base_dir)
    root = repo_root(anchor)
    commit = _git(["rev-parse", "--verify", f"{cfg.base}^{{commit}}"], root).strip()
    changes = changed_files(root, commit)
    if not changes:
        raise PlanError(f"nothing to compare: the working tree has no changes against {cfg.base} ({commit[:12]})")
    notes = [f"original: {cfg.base} ({commit[:12]}); fix: your working tree "
             f"({len(changes)} changed file{'s' if len(changes) != 1 else ''})"]
    rel = None
    if target_abs is not None:
        rel = target_abs.resolve().relative_to(root.resolve()).as_posix()
        inside = (lambda p: True) if rel == "." else (lambda p: p == rel or p.startswith(rel + "/"))
        if not any(inside(p) for _, p in changes):
            notes.append(f"{rel} itself is unchanged; comparing because other files changed")

    t0, t1 = work / "trees" / "t0", work / "trees" / "t1"
    export_commit(root, commit, t0)
    snapshot_worktree(root, t1)
    project = dbt_project_for(cfg, target_abs, root) if target_abs is not None else None
    if project is not None:
        from fixwitness.dbtmode import dbt_available
        prel = project.resolve().relative_to(root.resolve()).as_posix()
        if cfg.manifest and cfg.base_manifest:
            m0, m1 = cfg.resolve(cfg.base_manifest), cfg.resolve(cfg.manifest)
        elif dbt_available(_dbt_adapter(cfg)):
            m0, m1 = _compile_both(t0 / prel, t1 / prel, work, notes, cfg.warehouse, lenient=cfg.lenient_dbt)
        else:
            m0 = m1 = None
            from fixwitness.dbtmode import ADAPTER_PIP
            pip = ADAPTER_PIP[_dbt_adapter(cfg)]
            notes.append(f"dbt: dbt-core and {pip} are not installed, so models are rendered by fixwitness "
                         f"(ref, source and config only); pip install dbt-core {pip} (or: pip install 'fixwitness-data[dbt]') to check projects that use macros")
        if m0 is not None:
            changed = [{"path": p, "status": st, "sha256": sha256_file(root / p) if (root / p).is_file() else None}
                       for st, p in changes]
            return _build_dbt(cfg, work, canary_dir, "git", (m0, m1), (t0 / prel, t1 / prel),
                              {"mode": "git", "base_commit": commit, "target": prel, "changed": changed},
                              {"mode": "git", "repo": str(root), "base": cfg.base, "base_commit": commit,
                               "path": str(project.resolve()), "command": None}, notes,
                              [project, *(project / d for d in ("seeds", "data", "tests/fixtures")), root])
        if target_abs.is_file() and target_abs.suffix.lower() != ".sql":
            from fixwitness.dbtmode import ADAPTER_PIP
            pip = ADAPTER_PIP[_dbt_adapter(cfg)]
            raise PlanError(f"{rel} is part of a dbt project; pip install dbt-core {pip} to check changes to it")
    if rel is not None and not (t0 / rel).exists():
        raise PlanError(f"{rel} does not exist in {cfg.base}; there is no original to compare against")
    if rel is not None and target_abs.is_dir() and not is_model_folder(t0 / rel):
        raise PlanError(f"{rel} has no .sql models in {cfg.base}; there is no original to compare against")
    if rel is not None and (is_sql(cfg, t0 / rel, t1 / rel) or is_frame(cfg, Path(rel))):
        changed = [{"path": p, "status": st, "sha256": sha256_file(root / p) if (root / p).is_file() else None}
                   for st, p in changes]
        return _build_tables(
            cfg, work, canary_dir, "git", Side("original", t0, Path(rel)), Side("fix", t1, Path(rel)),
            {"mode": "git", "base_commit": commit, "target": rel, "changed": changed},
            {"mode": "git", "repo": str(root), "base": cfg.base, "base_commit": commit,
             "path": str(target_abs.resolve()), "command": None}, notes,
            (t0 / rel) if (t0 / rel).is_dir() else None,
            _roots_near(target_abs.resolve(), [root]))

    if cfg.sample:
        sample_path = cfg.resolve(cfg.sample)
    else:
        sample_path = discover_sample(target_abs.parent if target_abs else root, [root], target_abs)
        notes.append(f"sample: found {sample_path.relative_to(root) if sample_path.is_relative_to(root) else sample_path}")
    if not sample_path.is_file():
        raise PlanError(f"sample file not found: {sample_path}")
    sample = sample_path.read_bytes()
    fmt = sample_format(sample_path, sample)

    script = Path(rel) if rel else None
    side_b, side_a = Side("original", t0, script), Side("fix", t1, script)
    template = cfg.command or cfg.run
    inv = _base_invocation(cfg, sample_path, template, require_script=cfg.command is None)
    if not template:
        if rel is None:
            raise PlanError("pass --command to say how to run the code")
        prog = program_for(t1 / rel) or program_for(t0 / rel)
        if not prog:
            raise PlanError(f"cannot tell how to run {rel}; pass --run, e.g. --run 'python3 {{script}} {{input}}'")
        inv.template, _ = detect_run(work, side_b, prog, sample, inv)
        notes.append(f"run command: detected '{inv.template}'")
    output = _finish(cfg, inv, notes, fmt)
    inv.output_suffix = _output_suffix(output, fmt, cfg, inv.input_suffix)

    changed = []
    for status, p in changes:
        f = root / p
        changed.append({"path": p, "status": status,
                        "sha256": sha256_file(f) if f.is_file() else None})
    return _with_incident(Plan(
        mode="git", before=side_b, after=side_a, invocation=inv, sample_path=sample_path.resolve(),
        sample=sample, output=output, work=work, canary_dir=canary_dir, notes=notes, sample_format=fmt,
        inputs={"mode": "git", "base_commit": commit, "target": rel, "changed": changed,
                "sample": {"name": sample_path.name, "sha256": sha256_bytes(sample)}},
        replay={"mode": "git", "repo": str(root), "base": cfg.base, "base_commit": commit,
                "path": str(target_abs.resolve()) if target_abs else None, "command": cfg.command,
                "run": inv.template, "sample": str(sample_path.resolve())},
    ), *_load_incident(cfg), cfg)
