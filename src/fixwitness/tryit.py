"""`fixwitness try`: a first answer on a project, with no settings.

It takes the uncommitted edit, then walks back through the history, and checks changes one by one until one of them
gets a real answer or the time is up. Each commit is checked in a temporary worktree. The project's declared
dependencies (and dbt with a throwaway DuckDB profile, when there is no profile) are installed in a separate
environment under the user cache, so the current one is left alone. When nothing can be checked it says why."""

from __future__ import annotations

import ast
import contextlib
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import time
from collections import Counter
from pathlib import Path

SKIP_PATH = re.compile(r"(^|/)(tests?|testing|docs?|examples?|bench\w*|dbt_packages|node_modules|site-packages)/|"
                       r"(^|/)(test_[^/]*|conftest|setup|conf)\.py$|_test\.py$")
DATA_PY = re.compile(r"^\s*(?:import|from)\s+(?:pandas|polars|pyspark)\b|\bselect\b[^\n]*\bfrom\b", re.M | re.I)
NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")
NO_MODULE = re.compile(r"No module named '([\w.]+)'|(\w+) is not installed \(pip install")
BIGQUERY = re.compile(r"#standardSQL|`[\w-]+(?:\.[\w-]+){1,2}`")
DIST = {"sklearn": "scikit-learn", "yaml": "pyyaml", "cv2": "opencv-python", "PIL": "pillow"}
SETUP_SECONDS = 150
TOO_LONG = "the check took too long"
TEST_SECONDS = 45   # most time for one attempt to take a function's inputs from the project's tests
# the function needs an object or a value that cannot be generated; the project's tests may already build one
NEEDS_TESTS = re.compile(r"needs [\w, ]+: write a function|needs a value the generator cannot invent|"
                         r"cannot be built|no registered adapter")
# well-known data libraries that may be installed even when the project does not list them
KNOWN = {"numpy", "pandas", "polars", "pyarrow", "pyspark", "scipy", "statsmodels", "scikit-learn", "duckdb", "tqdm"}


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, errors="replace").stdout


def dbt_project(root: Path, rel: str) -> str | None:
    """The folder (relative to root) of the dbt project that holds the file."""
    for d in Path(rel).parents:
        if (root / d / "dbt_project.yml").is_file():
            return d.as_posix()
    return None


def _changes(root: Path, limit: int):
    """(commit or None for the working tree, subject, files), newest first."""
    dirty = [f for f in _git(root, "diff", "--name-only", "--diff-filter=M", "HEAD").splitlines() if f]
    if dirty:
        yield None, "your uncommitted edit", dirty
    log = _git(root, "log", "--no-merges", "--diff-filter=M", "-n", str(limit), "--format=%x01%H%x02%h %s (%ad)",
               "--date=short", "--name-only", "--", "*.sql", "*.py")
    for block in log.split("\x01")[1:]:
        head, *files = block.splitlines()
        commit, subject = head.split("\x02", 1)
        yield commit, subject, [f for f in files if f]


def candidates(root: Path, limit: int = 300):
    """Checkable changes, newest first: {commit, subject, kind: dbt|sql|python, path}."""
    seen: set[str] = set()
    for commit, subject, files in _changes(root, limit):
        projects: set[str] = set()
        for rel in files:
            if not rel.endswith((".sql", ".py")) or SKIP_PATH.search(rel) or not (root / rel).is_file():
                continue
            project = dbt_project(root, rel)
            if project is not None and rel.endswith(".sql"):
                if project not in projects:
                    projects.add(project)
                    yield {"commit": commit, "subject": subject, "kind": "dbt", "path": project}
                continue
            if rel in seen:
                continue
            if rel.endswith(".py"):
                text = (root / rel).read_text(encoding="utf-8", errors="replace") if commit is None else \
                    _git(root, "show", f"{commit}:{rel}")
                if not DATA_PY.search(text):
                    continue
            yield {"commit": commit, "subject": subject, "kind": rel.rsplit(".", 1)[1].replace("py", "python"),
                   "path": rel}


def declared_dependencies(root: Path, optional: bool = False) -> list[str]:
    """Requirement strings from pyproject.toml, requirements*.txt, setup.py and setup.cfg. Extras, build requirements
    and development requirement files only with optional=True."""
    found: list[str] = []
    try:
        import tomllib
        data = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    except (OSError, ValueError, ImportError):
        data = {}
    project = data.get("project") or {}
    found += project.get("dependencies") or []
    if optional:
        for extra in (project.get("optional-dependencies") or {}).values():
            found += extra
        found += (data.get("build-system") or {}).get("requires") or []
    poetry = ((data.get("tool") or {}).get("poetry") or {}).get("dependencies") or {}
    found += [n for n in poetry if n.lower() != "python"]
    files = ["requirements*.txt", "requirements/*.txt", "reqs/*.txt"] if optional else \
        ["requirements.txt", "requirements/requirements.txt", "requirements/base*.txt", "requirements/main.txt",
         "reqs/base*.txt"]
    for f in sorted({f for pattern in files for f in root.glob(pattern)}):
        found += [ln.split(" #")[0].strip() for ln in f.read_text(encoding="utf-8", errors="replace").splitlines()]
    with contextlib.suppress(OSError, SyntaxError, ValueError):
        tree = ast.parse((root / "setup.py").read_text(encoding="utf-8"))
        if not optional:   # only what installing the package would bring, not its extras
            named = {t.id: n.value for n in ast.walk(tree) if isinstance(n, ast.Assign) for t in n.targets
                     if isinstance(t, ast.Name)}
            values = [k.value for n in ast.walk(tree) if isinstance(n, ast.Call) for k in n.keywords
                      if k.arg == "install_requires"]
            tree = ast.Module(body=[ast.Expr(named.get(v.id, v) if isinstance(v, ast.Name) else v) for v in values],
                              type_ignores=[])
        for node in ast.walk(tree):
            if isinstance(node, (ast.List, ast.Tuple)):
                items = [e.value for e in node.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
                if items and len(items) == len(node.elts) and all(re.match(r"[A-Za-z][\w.\[\]-]*\s*([<>=!~;]|$)", i)
                                                                   for i in items):
                    found += items
    with contextlib.suppress(OSError):
        cfg = (root / "setup.cfg").read_text(encoding="utf-8")
        for block in re.findall(r"^install_requires\s*=\s*\n((?:[ \t]+.*\n?)+)", cfg, re.M):
            found += [ln.strip() for ln in block.splitlines()]
    out: dict[str, str] = {}
    for req in found:
        m = NAME.match(req)
        if m and not req.startswith(("-", "#")) and "://" not in req and m[1].lower() != "fixwitness-data":
            out.setdefault(m[1].lower().replace("_", "-"), req.strip())
    return list(out.values())


_PARTLY: dict[str, list[str]] = {}


def environment(requirements: list[str], deadline: float, say) -> tuple[str, list[str]]:
    """(python, requirements that did not install). A cached environment that also sees this one's packages."""
    if not requirements:
        return sys.executable, []
    key = hashlib.sha256("\n".join([sys.executable, *sorted(requirements)]).encode()).hexdigest()[:16]
    home = cache_dir() / key
    python = home / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    done = home / "done.json"
    if done.is_file():
        return str(python), []
    if key in _PARTLY:   # tried in this run already
        return str(python), _PARTLY[key]
    say(f"setting up: installing {len(requirements)} declared dependencies in {home}")
    subprocess.run([sys.executable, "-m", "venv", "--clear", str(home)], check=True, capture_output=True)
    site = subprocess.run([str(python), "-c", "import sysconfig;print(sysconfig.get_paths()['purelib'])"],
                          capture_output=True, text=True, check=True).stdout.strip()
    import fixwitness
    here = [str(Path(fixwitness.__file__).resolve().parent.parent), sysconfig.get_paths()["purelib"]]
    Path(site, "fixwitness_parent.pth").write_text("\n".join(here) + "\n", encoding="utf-8")

    def install(reqs: list[str]) -> bool:
        left = deadline - time.monotonic()
        if left < 5:
            return False
        try:
            return subprocess.run([str(python), "-m", "pip", "install", "-q", "--prefer-binary", "--", *reqs],
                                  capture_output=True, timeout=left).returncode == 0
        except subprocess.TimeoutExpired:
            return False

    failed: list[str] = []
    if not install(requirements):   # one bad pin must not block the rest
        failed = [r for r in requirements if not install([r])]
    if failed or time.monotonic() >= deadline:
        _PARTLY[key] = failed   # not kept on disk: a network error must not stay with the project
    else:
        done.write_text("[]")
    return str(python), failed


def dbt_setup(project: Path, env: dict, scratch: Path) -> tuple[list[str], str]:
    """(requirements, note). A throwaway DuckDB profile when dbt has none for this project."""
    text = (project / "dbt_project.yml").read_text(encoding="utf-8", errors="replace")
    m = re.search(r"^profile:\s*['\"]?([\w.-]+)", text, re.M)
    name = m[1] if m else "default"
    if not m:
        env["DBT_PROFILE"] = name   # a package has no profile of its own and dbt will not compile without one
    places = [Path(env["DBT_PROFILES_DIR"])] if env.get("DBT_PROFILES_DIR") else [project, Path.home() / ".dbt"]
    for d in places:
        with contextlib.suppress(OSError):
            body = (d / "profiles.yml").read_text(encoding="utf-8")
            needs = re.findall(r"env_var\(\s*['\"](\w+)['\"]\s*\)", body)
            if any(v not in env for v in needs):
                continue
            if re.search(rf"^['\"]?{re.escape(name)}['\"]?\s*:", body, re.M):
                adapter = re.search(r"^\s+type:\s*['\"]?(\w+)", body.split(name, 1)[1], re.M)
                return (["dbt-core", f"dbt-{adapter[1]}"] if adapter else ["dbt-core"]), f"used your dbt profile in {d}"
    scratch.mkdir(parents=True, exist_ok=True)
    (scratch / "profiles.yml").write_text(
        f"{name}:\n  target: dev\n  outputs:\n    dev:\n      type: duckdb\n      path: '{scratch / 'try.duckdb'}'\n",
        encoding="utf-8")
    env["DBT_PROFILES_DIR"] = str(scratch)
    return ["dbt-core", "dbt-duckdb"], "no dbt profile found, so a throwaway DuckDB profile was used"


def cache_dir() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "fixwitness" / "try"


def packages_dir(project: Path) -> Path | None:
    """Where the installed packages for this project's package declaration are kept, or None when it declares none."""
    text = b"".join((project / n).read_bytes() for n in ("packages.yml", "dependencies.yml", "package-lock.yml")
                    if (project / n).is_file())
    return cache_dir() / ("packages-" + hashlib.sha256(text).hexdigest()[:16]) if text else None


def _missing(requirements: list[str]) -> list[str]:
    """The requirements the current environment does not already satisfy by name."""
    from importlib import metadata
    out = []
    for r in requirements:
        try:
            metadata.version(NAME.match(r)[1])
        except metadata.PackageNotFoundError:
            out.append(r)
    return requirements if out else []


def missing_requirement(root: Path, reason: str) -> str | None:
    """What to install for the module the reason says is missing: the project's own requirement for it, its published
    package (for compiled parts), or a well-known data library. Never any other name taken from an error message."""
    m = NO_MODULE.search(reason)
    if not m:
        return None
    module = (m[1] or m[2]).split(".")[0]
    wanted = DIST.get(module, module).lower().replace("_", "-")
    for req in declared_dependencies(root, optional=True):
        if NAME.match(req)[1].lower().replace("_", "-") == wanted:
            return wanted if "==" in req else req   # an exact old pin in a docs or dev list breaks the set up
    try:
        import tomllib
        own = (tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8")).get("project") or {}).get("name")
    except (OSError, ValueError, ImportError):
        own = None
    if own and own.lower().replace("_", "-") == wanted:
        return own
    return wanted if wanted in KNOWN else None


def has_tests(root: Path) -> bool:
    return any((root / d).is_dir() for d in ("tests", "test")) or any(root.glob("*/tests")) or any(root.glob("*/test"))


def check_one(root: Path, cand: dict, deadline: float, say, scratch: Path, extra: list[str] | None = None,
              from_tests: bool = False) -> dict:
    """{"status": SAME|DIFFERS|UNVERIFIED, "reason", "detail", "setup"} for one candidate."""
    commit = cand["commit"]
    env = dict(os.environ, DBT_SEND_ANONYMOUS_USAGE_STATS="false")
    with contextlib.ExitStack() as stack:
        tree = root
        if commit:
            tmp = Path(tempfile.mkdtemp(prefix="fixwitness_try_"))
            tree = tmp / "w"
            stack.callback(shutil.rmtree, tmp, True)
            made = subprocess.run(["git", "-C", str(root), "worktree", "add", "--detach", "-q", str(tree), commit],
                                  capture_output=True, text=True)
            if made.returncode:
                return {"status": "UNVERIFIED", "reason": f"could not check out the commit: {made.stderr.strip()[-200:]}"}
            stack.callback(_git, root, "worktree", "remove", "--force", str(tree))
        base = "HEAD~1" if commit else "HEAD"
        note = ""
        if cand["kind"] == "dbt":
            project = tree / cand["path"]
            requirements, note = dbt_setup(project, env, scratch / "profiles")
            args, cwd = ["dbt-check", "--base", base, "--unit-tests", "", "--json"], project
        else:
            requirements = declared_dependencies(tree) + (extra or []) if cand["kind"] == "python" else []
            args, cwd = ["check-edit", cand["path"], "--base", base, "--no-tests", "--json"], tree
            if from_tests:   # "=" because an empty value means "find the tests"
                args, requirements = [*args, "--from-tests="], [*requirements, "pytest"]
            if cand["kind"] == "sql" and BIGQUERY.search((tree / cand["path"]).read_text(encoding="utf-8",
                                                                                        errors="replace")):
                args += ["--dialect", "bigquery"]
        python, failed = environment(_missing(requirements), min(deadline, time.monotonic() + SETUP_SECONDS), say)
        env["PATH"] = str(Path(python).parent) + os.pathsep + env.get("PATH", "")
        left = deadline - time.monotonic()
        if left < 5:
            return {"status": "UNVERIFIED", "reason": "the time ran out while setting up"}
        kept = packages_dir(cwd) if cand["kind"] == "dbt" else None
        if kept and kept.is_dir() and not (cwd / "dbt_packages").exists():
            shutil.copytree(kept, cwd / "dbt_packages", symlinks=True)
        try:
            p = subprocess.run([python, "-m", "fixwitness", *args], cwd=cwd, env=env, capture_output=True, text=True,
                               errors="replace", timeout=min(left, TEST_SECONDS if from_tests else 180))
        except subprocess.TimeoutExpired:
            return {"status": "UNVERIFIED", "reason": TOO_LONG}
        if kept and not kept.exists() and p.returncode == 0 and (cwd / "dbt_packages").is_dir():
            shutil.copytree(cwd / "dbt_packages", kept, symlinks=True)
        try:
            res = json.loads(p.stdout[p.stdout.index("{"):])
        except ValueError:
            lines = [ln for ln in (p.stderr or p.stdout).strip().splitlines() if ln.strip()]
            lines = [re.sub(r"\x1b\[[0-9;]*m", "", ln).strip() for ln in lines]
            said = [ln for ln in lines if re.search(r"Error\b|Error:|required but not provided", ln)]
            text = " ".join(lines[:1] + (said[-1:] or lines[-1:])) if lines else "no output"
            return {"status": "UNVERIFIED", "reason": text[:400]}
    out = read_result(cand["kind"], res)
    if out["status"] == "UNVERIFIED" and cand["kind"] == "python":
        more = None if extra else missing_requirement(root, out["reason"])
        if more:
            return check_one(root, cand, deadline, say, scratch, [more], from_tests)
    if note:
        out["setup"] = note
    if failed and out["status"] == "UNVERIFIED":
        out["reason"] += f" (did not install: {', '.join(failed[:5])})"
    return out


def read_result(kind: str, res: dict) -> dict:
    """One status from check-edit or dbt-check output. VACUOUS: a SAME that ran nothing, which answers nothing."""
    if kind != "dbt":
        status = res.get("status", "UNVERIFIED")
        if status == "SAME" and not (res.get("inputs") or res.get("functions")):
            status = "VACUOUS"
        detail = {k: res[k] for k in ("input_tables", "old_result", "new_result") if res.get(k)}
        return {"status": status, "reason": str(res.get("reason", "")), "detail": detail}
    rows = res.get("models") or []
    status = {"same": "SAME", "different": "DIFFERS"}.get(res.get("answer"), "UNVERIFIED")
    if status == "SAME" and not any(r.get("inputs") for r in rows):
        status = "VACUOUS"
    wanted = "different" if status == "DIFFERS" else "unverified" if status == "UNVERIFIED" else "same"
    row = next((r for r in rows if r.get("answer") == wanted), {})
    reason = row.get("reason") or row.get("evidence") or res.get("reason") or ""
    if row:
        reason = f"{row.get('model')}: {reason}"
    detail = {k: row[k] for k in ("input_tables", "old_result", "new_result") if row.get(k)}
    return {"status": status, "reason": str(reason), "detail": detail}


NUMBER = re.compile(r"-?\d+\.\d+(?:e[-+]?\d+)?")


def shown(value) -> str:
    return value if isinstance(value, str) else json.dumps(value, default=str)


def differing_rows(old, new) -> tuple[str, str]:
    """The first old and new row that differ, without the columns the checker adds for itself."""
    if isinstance(old, dict) and isinstance(new, dict) and "rows" in old and "rows" in new:
        keep = lambda t: [r[-1] if "__row" in t.get("columns", []) else r for r in t["rows"]]
        a, b = keep(old), keep(new)
        for i in range(max(len(a), len(b))):
            x, y = a[i] if i < len(a) else "(no row)", b[i] if i < len(b) else "(no row)"
            if x != y:
                return shown(x), shown(y)
        return "columns " + shown(old.get("columns")), "columns " + shown(new.get("columns"))
    return shown(old), shown(new)


def only_rounding(old: str, new: str) -> bool:
    """True when the two differ only in the last digits of decimal numbers."""
    a, b = NUMBER.findall(old), NUMBER.findall(new)
    return old != new and len(a) == len(b) and NUMBER.sub("#", old) == NUMBER.sub("#", new) and \
        all(math.isclose(float(x), float(y), rel_tol=1e-12) for x, y in zip(a, b))


def blocker(reason: str) -> tuple[str, str]:
    """(what stopped it, the one thing to do)."""
    if m := NO_MODULE.search(reason):
        module = (m[1] or m[2]).split(".")[0]
        return (f"a library is missing ({module})",
                f"install the package that provides `{module}` (see the project's requirements), then run again")
    for pattern, what, todo in (
            (r"dbt (deps|compile|parse)|dbt has no profile|Compilation Error", "dbt could not compile the project",
             "run `dbt compile` yourself; once it works, run `fixwitness dbt-check`"),
            (r"crashed on all|needs .*write a function|no registered adapter|could not load code",
             "the function cannot be called on generated inputs",
             "run `fixwitness check-edit FILE:FUNCTION --from-tests`, which takes inputs from your tests"),
            (r"impure or nondeterministic", "the function reads files, the network or the clock",
             "move the data logic into a function that takes tables and returns a table"),
            (r"could not be resolved|names an unknown|not found in|Pass --schema",
             "the column types of the tables are not known", "add a schema.sql with CREATE TABLE statements"),
            (r"could not read the SQL", "the SQL could not be read",
             "run `fixwitness check-edit FILE --dialect DIALECT` with your warehouse's name"),
            (r"dialect gate|only checked on a real", "the SQL needs its own database engine",
             "run `fixwitness verify --engine ENGINE OLD.sql NEW.sql`"),
            (r"Jinja", "the SQL is templated outside a dbt project", "check the rendered SQL with `fixwitness verify`"),
            (r"time ran out|took too long", "it ran out of time", "run again with --budget 900")):
        if re.search(pattern, reason):
            return what, todo
    return "other reasons", "see the reason on each line above"


def run(path: str = ".", budget: float = 300.0, limit: int = 300, say=None) -> int:
    say = say or (lambda line: print(line, flush=True))
    start = time.monotonic()
    deadline = start + budget
    top = _git(Path(path), "rev-parse", "--show-toplevel").strip() if Path(path).is_dir() else ""
    if not top:
        say(f"fixwitness try: {Path(path).resolve()} is not a git repository. Run it inside your project.")
        return 2
    root = Path(top)
    say(f"fixwitness try: looking for a change it can check (at most {int(budget)} seconds)")
    tried: list[tuple[dict, dict]] = []
    stuck: Counter = Counter()
    slow_tests = 0
    with tempfile.TemporaryDirectory(prefix="fixwitness_scratch_") as scratch:
        for cand in candidates(root, limit):
            if deadline - time.monotonic() < 10:
                break
            where = (cand["kind"], cand["path"])
            if stuck[where] >= 4:
                continue
            label = f"{cand['subject'][:70]}: {cand['path']}"
            try:
                res = check_one(root, cand, deadline, say, Path(scratch))
                if res["status"] == "UNVERIFIED" and cand["kind"] == "python" and slow_tests < 2 \
                        and NEEDS_TESTS.search(res["reason"]) and has_tests(root):
                    again = check_one(root, cand, deadline, say, Path(scratch), from_tests=True)
                    if again["status"] == "DIFFERS":   # inputs from tests never show "same"
                        res = {**again, "setup": "inputs taken from your project's tests"}
                    elif again["reason"] == TOO_LONG:
                        slow_tests += 1
            except (OSError, subprocess.SubprocessError) as exc:
                res = {"status": "UNVERIFIED", "reason": f"setup failed: {exc}"[:300]}
            res["reason"] = " ".join(re.sub(r"\x1b\[[0-9;]*m", "", res["reason"]).split())
            tried.append((cand, res))
            compile_failed = cand["kind"] == "dbt" and blocker(res["reason"])[0] == "dbt could not compile the project"
            stuck[where] = stuck[where] + 1 if res["status"] == "UNVERIFIED" and compile_failed else 0
            if res["status"] in ("SAME", "DIFFERS"):
                return _answer(cand, res, time.monotonic() - start, say)
            why = "nothing that changes results" if res["status"] == "VACUOUS" else res["reason"][:160]
            say(f"  skipped {label}\n          {why}")
    _no_answer(tried, say)
    return 2


def _answer(cand: dict, res: dict, took: float, say) -> int:
    differs = res["status"] == "DIFFERS"
    where = cand["path"] if cand["kind"] != "dbt" else f"dbt project {cand['path']}"
    say(f"\n{'DIFFERENT' if differs else 'SAME'} after {int(took)} s: {cand['subject']}\n  {where}\n  {res['reason']}")
    if res.get("setup"):
        say(f"  ({res['setup']})")
    detail = res.get("detail") or {}
    if "input_tables" in detail:
        say(f"  input: {shown(detail['input_tables'])}"[:300])
    rounding = False
    if "old_result" in detail or "new_result" in detail:
        old, new = differing_rows(detail.get("old_result"), detail.get("new_result"))
        rounding = differs and only_rounding(old, new)
        say(f"  old: {old}"[:300])
        say(f"  new: {new}"[:300])
    say("\nThe numbers differ only in their last digits, which is floating-point rounding." if rounding else
        "\nThis change gives different results on the input shown." if differs else
        "\nNo difference on the generated inputs. That is evidence, not a proof.")
    base = f" --base {cand['commit'][:10]}~1" if cand["commit"] else ""
    if cand["kind"] == "dbt":
        say(f"Next, on your own edit: fixwitness dbt-check --project-dir {cand['path']}")
    else:
        say("Next, on your own edit: fixwitness check-edit FILE")
        if cand["commit"]:
            say(f"To see this one again: git checkout {cand['commit'][:10]} && fixwitness check-edit {cand['path']}{base}")
    return 1 if differs else 0


def _no_answer(tried: list, say) -> None:
    real = [r for _, r in tried if r["status"] == "UNVERIFIED"]
    if not tried:
        say("\nNO ANSWER: no change to SQL, dbt or data code was found in this history.\n"
            "Next: edit a data file and run `fixwitness try` again.")
        return
    say(f"\nNO ANSWER: tried {len(tried)} changes; none could be checked. This is not a pass.")
    counts = Counter(blocker(r["reason"]) for r in real)
    for (what, todo), n in counts.most_common(3):
        say(f"  {n}x {what}. To fix: {todo}")
    if len(tried) > len(real):
        say(f"  {len(tried) - len(real)}x the change does not alter results (comments, layout or unused code)")
