# Release checklist

## Before every release (any contributor)
1. `scripts/release_smoke.sh`: builds the sdist and wheel, runs `twine check`, installs the wheel into a fresh venv outside the repository, and runs `fixwitness --version`, `fixwitness demo` and the SQL example in `examples/migration_dialect` (expected: FAIL, exit 1). It must end with `== smoke test passed`.
2. `python -m unittest discover -s tests` is green (the same command `publish.yml` runs; about 5 minutes). `python -m pytest -q tests` also works.
3. The version in `pyproject.toml` and `src/fixwitness/__init__.py` match; `CHANGELOG.md` has an entry for that version.
4. The install lines in `README.md` and `docs/` name the distribution `fixwitness-data` (`pip install fixwitness` installs an unrelated project).

## Owner steps (once; about 15 minutes)

The PyPI distribution name is `fixwitness-data` (decided 4 Dec 2026, see `study/DECISIONS.md`). The command (`fixwitness`), the import name and the MCP server name stay `fixwitness`.

1. On pypi.org, add a pending trusted publisher with:
   - PyPI project name: `fixwitness-data`
   - Owner: `batrarishab14`
   - Repository: `fixwitness`
   - Workflow: `publish.yml`
   - Environment: `pypi`
2. GitHub, repository Settings, Environments: create an environment named `pypi` (add yourself as required reviewer if you want a manual gate).
3. GitHub, repository Settings, Pages: source branch `main`, folder `/docs`.
4. Publish: create a GitHub release for tag `v0.6.0` (the `publish.yml` workflow uploads it to PyPI and then lists the server in the MCP Registry). Then in a clean venv: `pip install fixwitness-data && fixwitness --version && fixwitness demo`.
