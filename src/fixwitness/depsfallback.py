"""dbt packages without hub.getdbt.com.

`dbt deps` asks hub.getdbt.com for the package index, even for a project whose only dependency is a hub
package. On a machine where that host is blocked (a sandbox, a locked-down CI runner) every dbt project with a
hub dependency stops there. Every hub package is a public git repository, so this module does what `dbt deps`
would do from git: it reads packages.yml, finds the repository and the newest tag inside the version range,
clones it, and lays the result out as `dbt_packages/<name>` (local packages are linked). dbt then uses the
folder as it is. It is used only when the hub cannot be reached; nothing here changes how a project is
compiled once the packages are in place.
"""
from __future__ import annotations

import os
import re
import shutil
import socket
import subprocess
from pathlib import Path


class DepsError(Exception):
    pass


def hub_reachable(timeout: float = 4.0) -> bool:
    """A quick look (a few seconds, not dbt's five retries) at whether hub.getdbt.com can be reached.
    Goes through the proxy settings of the environment, as dbt does."""
    import urllib.request
    try:
        with urllib.request.urlopen("https://hub.getdbt.com/api/v1/index.json", timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def _yaml(path: Path) -> dict:
    import yaml  # dbt-core depends on PyYAML, and this module runs only for dbt projects
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def _entries(project: Path) -> list[dict]:
    for name in ("packages.yml", "dependencies.yml"):
        f = project / name
        if f.is_file():
            return list(_yaml(f).get("packages") or [])
    return []


def _ver(text: str) -> tuple[int, ...] | None:
    m = re.fullmatch(r"v?(\d+(?:\.\d+){0,3})(?:[-+].*)?", text.strip())
    return tuple(int(x) for x in m.group(1).split(".")) if m else None


def _pad(v: tuple[int, ...]) -> tuple[int, ...]:
    return v + (0,) * (4 - len(v))


def _satisfies(version: tuple[int, ...], spec) -> bool:
    specs = [spec] if isinstance(spec, str) else list(spec or [])
    for s in specs:
        m = re.fullmatch(r"\s*(>=|<=|>|<|==|=)?\s*v?(\d[\w.\-+]*)\s*", str(s))
        if not m:
            return False
        want = _ver(m.group(2))
        if want is None:
            return False
        op, a, b = m.group(1) or "==", _pad(version), _pad(want)
        if not {">=": a >= b, "<=": a <= b, ">": a > b, "<": a < b, "==": a == b, "=": a == b}[op]:
            return False
    return True


def _git(*args: str, cwd: Path | None = None, timeout: int = 180) -> str:
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    proc = subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        raise DepsError(proc.stderr.strip().splitlines()[-1] if proc.stderr.strip() else "git failed")
    return proc.stdout


def _tags(url: str) -> dict[tuple[int, ...], str]:
    out = _git("ls-remote", "--tags", "--refs", url)
    found = {}
    for line in out.splitlines():
        tag = line.split("refs/tags/")[-1].strip()
        v = _ver(tag)
        if v is not None and "-" not in tag.lstrip("v"):  # pre-releases are not offered by the hub range rules
            found[_pad(v)] = tag
    return found


# packages whose repository has moved to another account: the hub still serves them under the old name
_MOVED = {"calogica/dbt_date": "godatadriven/dbt-date", "calogica/dbt_expectations": "metaplane/dbt-expectations"}


def _candidates(package: str) -> list[str]:
    if package in _MOVED:
        return [f"https://github.com/{_MOVED[package]}.git"]
    org, _, name = package.partition("/")
    names = [name, name.replace("_", "-"), "dbt-" + name.replace("_", "-"), "dbt_" + name, "dbt-" + name]
    out = []
    for n in names:
        if n not in out:
            out.append(n)
    if name.endswith("_ads"):   # Fivetran's twitter_ads package lives in fivetran/dbt_twitter
        short = "dbt_" + name[:-4]
        if short not in out:
            out.append(short)
    return [f"https://github.com/{org}/{n}.git" for n in out]


def _clone(url: str, ref: str | None, cache: Path | None) -> Path:
    key = re.sub(r"[^\w.-]+", "_", url.removeprefix("https://") + "@" + (ref or "HEAD"))
    dest = (cache / key) if cache else None
    if dest is not None and (dest / ".git").exists():
        return dest
    if dest is None:
        import tempfile
        dest = Path(tempfile.mkdtemp(prefix="fw-pkg-")) / "repo"
    dest.parent.mkdir(parents=True, exist_ok=True)
    import tempfile
    tmp = Path(tempfile.mkdtemp(prefix=dest.name + ".part-", dir=dest.parent))  # two runs may fetch the same one
    try:
        _git("clone", "-q", url, str(tmp))
        if ref:
            _git("checkout", "-q", ref, cwd=tmp)
        try:
            tmp.rename(dest)
        except OSError:
            if not (dest / ".git").exists():  # not another run's finished copy
                shutil.rmtree(dest)
                tmp.rename(dest)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return dest


def _project_name(path: Path) -> str:
    return _yaml(path / "dbt_project.yml").get("name") or path.name


def _hub(entry: dict, cache: Path | None) -> Path:
    package = str(entry["package"])
    spec = entry.get("version")
    last = "no repository found"
    for url in _candidates(package):
        try:
            tags = _tags(url)
        except DepsError as exc:
            last = str(exc)
            continue
        ok = sorted(v for v in tags if spec is None or _satisfies(v, spec))
        if not ok:
            last = f"{url} has no tag in {spec}"
            continue
        path = _clone(url, tags[ok[-1]], cache)
        if _project_name(path) == package.split("/")[-1]:
            return path
        last = f"{url} holds a different dbt package ({_project_name(path)})"
    raise DepsError(f"{package} {spec or ''}: {last}")


def _git_entry(entry: dict, cache: Path | None) -> Path:
    path = _clone(str(entry["git"]), entry.get("revision") and str(entry["revision"]), cache)
    sub = entry.get("subdirectory")
    return path / sub if sub else path


def vendor(project: Path, cache: Path | None = None) -> list[str]:
    """Lay out dbt_packages/ for `project` and return what was done, one line per package."""
    dest = project / "dbt_packages"
    dest.mkdir(exist_ok=True)
    done: list[str] = []
    seen: set[str] = set()
    queue: list[tuple[Path, dict]] = [(project, e) for e in _entries(project)]
    while queue:
        base, entry = queue.pop(0)
        try:
            if "local" in entry:
                path = (base / str(entry["local"])).resolve()
                how = f"linked {entry['local']}"
            elif "git" in entry:
                path = _git_entry(entry, cache)
                how = f"cloned {entry['git']}"
            elif "package" in entry:
                path = _hub(entry, cache)
                how = f"cloned {entry['package']} {entry.get('version') or ''} from GitHub".replace("  ", " ")
            else:
                raise DepsError(f"unsupported package entry {entry}")
        except (DepsError, subprocess.TimeoutExpired, KeyError) as exc:
            raise DepsError(str(exc)) from exc
        name = _project_name(path)
        if name in seen or path == project.resolve():
            continue
        seen.add(name)
        link = dest / name
        if not link.exists():
            if "local" in entry:
                link.symlink_to(path, target_is_directory=True)
            else:
                shutil.copytree(path, link, ignore=shutil.ignore_patterns(".git"))
        done.append(f"{name}: {how}")
        queue.extend((path, e) for e in _entries(path))
    # dbt compares the number of locked packages (the lock lists the transitive ones too) with the number
    # of folders in dbt_packages, so a lock that lists every folder keeps `dbt parse` from refusing to run.
    lock = project / "package-lock.yml"
    lock.write_text("packages:\n" + "".join(f"- local: dbt_packages/{n}\n" for n in sorted(seen))
                    + "sha1_hash: fixwitness\n", encoding="utf-8")
    return done
