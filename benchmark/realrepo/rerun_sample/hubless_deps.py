"""Rewrite a dbt project's hub package dependencies as git dependencies, for a sandbox where
hub.getdbt.com is unreachable.

For every packages.yml in the tree (root and integration_tests), each `package: ns/name` entry is
resolved to one git tag on GitHub that satisfies every version range requested for it anywhere in
the tree, including the ranges of the git packages' own packages.yml (fetched at the chosen tag,
transitively). `local:` and existing `git:` entries are kept. The result is written in place, so
the caller must run it on a temporary copy, never on a read-only clone.

Vendoring: dbt would still ask the hub for a hub-declared transitive dependency, so instead of
rewriting packages.yml the chosen packages are copied into each project's dbt_packages/ (what
`dbt deps` would have installed), and local (`../`) packages become symlinks. fixwitness does not
run `dbt deps` when dbt_packages/ exists.

Output: a plan dict (package -> url, tag, ranges); raises Unresolvable when a package has no
GitHub repository or no tag satisfies its ranges. Results are cached under CACHE.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import yaml
from packaging.specifiers import SpecifierSet
from packaging.version import Version, InvalidVersion

CACHE = Path(os.environ.get("RR_DEPCACHE", "/tmp/rr/depcache"))
ENV = dict(os.environ, GIT_TERMINAL_PROMPT="0")


class Unresolvable(Exception):
    pass


def _git(*args: str, timeout: int = 120) -> str:
    p = subprocess.run(["git", *args], capture_output=True, text=True, env=ENV, timeout=timeout)
    if p.returncode != 0:
        raise Unresolvable(f"git {' '.join(args[:2])}: {p.stderr.strip()[:200]}")
    return p.stdout


def _repo_candidates(ns: str, name: str) -> list[str]:
    n_us, n_dash = name, name.replace("_", "-")
    names = [n_us, n_dash, f"dbt_{name}", f"dbt-{n_dash}", f"dbt_{n_us}"]
    out = []
    for n in names:
        url = f"https://github.com/{ns}/{n}.git"
        if url not in out:
            out.append(url)
    return out


def _find_repo(ns: str, name: str) -> str:
    key = CACHE / "repos.json"
    CACHE.mkdir(parents=True, exist_ok=True)
    cache = json.loads(key.read_text()) if key.exists() else {}
    hid = f"{ns}/{name}"
    if hid in cache:
        if cache[hid] is None:
            raise Unresolvable(f"no GitHub repository found for hub package {hid}")
        return cache[hid]
    found = None
    for url in _repo_candidates(ns, name):
        try:
            _git("ls-remote", "--exit-code", "--heads", url, timeout=60)
            found = url
            break
        except Unresolvable:
            continue
    cache[hid] = found
    key.write_text(json.dumps(cache, indent=1))
    if found is None:
        raise Unresolvable(f"no GitHub repository found for hub package {hid}")
    return found


def _tags(url: str) -> list[tuple[Version, str]]:
    ck = CACHE / ("tags_" + re.sub(r"\W+", "_", url) + ".json")
    if ck.exists():
        return [(Version(v), t) for v, t in json.loads(ck.read_text())]
    out = _git("ls-remote", "--tags", "--refs", url, timeout=120)
    tags = []
    for line in out.splitlines():
        ref = line.split("\t")[-1].removeprefix("refs/tags/")
        raw = ref[1:] if ref[:1] in "vV" else ref
        try:
            v = Version(raw)
        except InvalidVersion:
            continue
        if v.is_prerelease or v.is_devrelease:
            continue
        tags.append((v, ref))
    tags.sort()
    ck.write_text(json.dumps([[str(v), t] for v, t in tags]))
    return tags


def _spec(version) -> SpecifierSet:
    if version is None:
        return SpecifierSet("")
    items = version if isinstance(version, list) else [version]
    return SpecifierSet(",".join(str(i).strip() for i in items))


def _fetch_packages_yml(url: str, tag: str) -> dict:
    """packages.yml of a git package at a tag (shallow clone cached)."""
    d = CACHE / "clones" / re.sub(r"\W+", "_", f"{url}_{tag}")
    if not d.exists():
        d.parent.mkdir(parents=True, exist_ok=True)
        _git("clone", "-q", "--depth", "1", "--branch", tag, url, str(d), timeout=300)
    f = d / "packages.yml"
    if not f.exists():
        return {}
    return yaml.safe_load(f.read_text()) or {}


def _entries(doc: dict) -> list[dict]:
    return [e for e in (doc or {}).get("packages", []) or [] if isinstance(e, dict)]


def resolve_tree(root: Path) -> dict:
    """Plan the git tags for all hub packages used by packages.yml files under root."""
    files = [p for p in root.rglob("packages.yml") if "dbt_packages" not in p.parts and ".git" not in p.parts]
    ranges: dict[str, list] = {}   # hub id -> list of version specs
    git_roots: list[tuple[str, str]] = []  # (url, rev) that need their own transitive hub deps
    for f in files:
        for e in _entries(yaml.safe_load(f.read_text()) or {}):
            if "package" in e:
                ranges.setdefault(e["package"], []).append(e.get("version"))
            elif "git" in e:
                git_roots.append((e["git"], e.get("revision", "")))
    chosen: dict[str, dict] = {}
    queue_git = list(git_roots)
    seen_git: set = set()
    while True:
        # resolve every hub id whose constraints are not yet satisfied by a chosen tag
        pending = [h for h in ranges if h not in chosen]
        progressed = False
        for hid in pending:
            ns, name = hid.split("/", 1)
            url = _find_repo(ns, name)
            spec = SpecifierSet("")
            for v in ranges[hid]:
                spec = spec & _spec(v)
            ok = [(v, t) for v, t in _tags(url) if v in spec]
            if not ok:
                raise Unresolvable(f"no tag of {url} satisfies {[str(x) for x in ranges[hid] if x]}")
            v, tag = ok[-1]
            chosen[hid] = {"url": url, "tag": tag, "version": str(v)}
            doc = _fetch_packages_yml(url, tag)
            for e in _entries(doc):
                if "package" in e:
                    ranges.setdefault(e["package"], []).append(e.get("version"))
                elif "git" in e:
                    queue_git.append((e["git"], e.get("revision", "")))
            progressed = True
        while queue_git:
            url, rev = queue_git.pop()
            if (url, rev) in seen_git or not rev:
                continue
            seen_git.add((url, rev))
            for e in _entries(_fetch_packages_yml(url, rev)):
                if "package" in e:
                    ranges.setdefault(e["package"], []).append(e.get("version"))
                    progressed = True
        if not progressed:
            break
    return {"files": [str(f.relative_to(root)) for f in files], "chosen": chosen}


def _project_name(folder: Path) -> str:
    return yaml.safe_load((folder / "dbt_project.yml").read_text())["name"]


def vendor_tree(root: Path, plan: dict) -> list[str]:
    """Copy every chosen package into dbt_packages/ of each project that has a packages.yml, and link
    each `local: ../` package to its parent folder. Returns the names of the vendored packages."""
    chosen = plan["chosen"]
    names: list[str] = []
    for rel in plan["files"]:
        project = (root / rel).parent
        dp = project / "dbt_packages"
        dp.mkdir(exist_ok=True)
        for hid, c in sorted(chosen.items()):
            src = CACHE / "clones" / re.sub(r"\W+", "_", f"{c['url']}_{c['tag']}")
            name = _project_name(src)
            if not (dp / name).exists():
                shutil.copytree(src, dp / name, ignore=shutil.ignore_patterns(".git"))
            names.append(name)
        for e in _entries(yaml.safe_load((project / "packages.yml").read_text()) or {}):
            if "local" in e:
                target = (project / e["local"]).resolve()
                name = _project_name(target)
                link = dp / name
                if link.is_symlink() or link.exists():
                    link.unlink() if link.is_symlink() else shutil.rmtree(link)
                os.symlink(os.path.relpath(target, dp), link)
                names.append(name)
    return sorted(set(names))
