"""dbt upgrades: the same project built with two sets of package versions.

`fixwitness check --dbt-upgrade 'dbt-core==1.8.9,dbt-duckdb==1.8.4' 'dbt-core==1.11.*,dbt-duckdb==1.11.1'`
installs each requirement set into its own virtual environment (kept in the cache folder, keyed by the
requirements, so the second run needs no install), builds the project with that environment's dbt (seed,
run, compile), and later runs each side's compiled models with that environment's Python, so the DuckDB
version of the environment is the one that computes the numbers. Only the install needs the network.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import venv
from dataclasses import dataclass, field
from pathlib import Path

SHOWN = ("dbt-core", "dbt-duckdb", "dbt-postgres", "dbt-snowflake", "dbt-bigquery", "dbt-adapters", "duckdb")


class UpgradeError(Exception):
    pass


@dataclass
class UpgradeEnv:
    requirements: list[str]
    root: Path
    versions: dict[str, str] = field(default_factory=dict)   # what pip actually installed

    @property
    def python(self) -> Path:
        return self.root / ("Scripts/python.exe" if os.name == "nt" else "bin/python")

    @property
    def bin(self) -> Path:
        return self.python.parent

    def label(self) -> str:
        return ", ".join(f"{k} {v}" for k, v in self.versions.items())


def parse_requirements(spec: str) -> list[str]:
    """'dbt-core==1.8.9,dbt-duckdb==1.8.4' (commas or spaces) -> ['dbt-core==1.8.9', 'dbt-duckdb==1.8.4']."""
    reqs = [r.strip() for r in spec.replace(",", " ").split() if r.strip()]
    if not any(r.lower().replace("_", "-").startswith("dbt-core") for r in reqs):
        raise UpgradeError(f"{spec!r} names no dbt-core version; give pinned requirements such as "
                           f"'dbt-core==1.8.9,dbt-duckdb==1.8.4'")
    for r in reqs:
        if r.startswith("-") or "/" in r or "\\" in r or "@" in r or "://" in r:
            raise UpgradeError(f"{r!r}: give package names with version pins (dbt-core==1.8.9), not paths, URLs or options")
    return reqs


def _key(requirements: list[str]) -> str:
    text = json.dumps({"python": sys.version.split()[0], "reqs": sorted(requirements)})
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def installed_versions(root: Path, python: Path) -> dict[str, str]:
    proc = subprocess.run([str(python), "-I", "-m", "pip", "list", "--format=json"], capture_output=True, text=True,
                          timeout=120)
    if proc.returncode != 0:
        raise UpgradeError(f"could not list the packages installed in {root}: {proc.stderr.strip()[-300:]}")
    have = {p["name"].lower().replace("_", "-"): p["version"] for p in json.loads(proc.stdout)}
    return {name: have[name] for name in SHOWN if name in have}


def prepare(requirements: list[str], cache: Path | None, scratch: Path, timeout: int = 900) -> UpgradeEnv:
    """A virtual environment holding exactly these requirements (installed with pip, which needs the network
    unless pip's own cache has them); reused from the cache folder when it is already there."""
    root = (cache / _key(requirements)) if cache is not None else scratch / _key(requirements)
    env = UpgradeEnv(requirements, root)
    done = root / "fixwitness-installed.json"
    if done.is_file():
        try:
            env.versions = json.loads(done.read_text(encoding="utf-8"))["versions"]
            if env.python.is_file():
                return env
        except (OSError, ValueError, KeyError):
            pass
    if root.exists():
        import shutil
        shutil.rmtree(root, ignore_errors=True)
    root.parent.mkdir(parents=True, exist_ok=True)
    try:
        venv.EnvBuilder(with_pip=True, clear=True).create(root)
        proc = subprocess.run([str(env.python), "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                               *requirements], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise UpgradeError(f"installing {' '.join(requirements)} took longer than {timeout}s") from None
    except (OSError, subprocess.SubprocessError) as exc:
        raise UpgradeError(f"could not create a virtual environment for {' '.join(requirements)}: {exc}") from exc
    if proc.returncode != 0:
        tail = "\n".join((proc.stderr or proc.stdout).strip().splitlines()[-6:])
        raise UpgradeError(f"pip could not install {' '.join(requirements)} (needs network access to PyPI, "
                           f"and versions that exist and work together):\n{tail}")
    env.versions = installed_versions(root, env.python)
    if not (env.bin / ("dbt.exe" if os.name == "nt" else "dbt")).is_file():
        raise UpgradeError(f"{' '.join(requirements)} installed no `dbt` command")
    done.write_text(json.dumps({"requirements": requirements, "versions": env.versions}, indent=1) + "\n",
                    encoding="utf-8")
    return env


def describe(env: UpgradeEnv) -> dict:
    return {"requirements": env.requirements, "installed": env.versions}
