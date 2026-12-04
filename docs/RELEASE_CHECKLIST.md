# Release checklist

## Before every release (any contributor)
1. `scripts/release_smoke.sh`: builds the sdist and wheel, runs `twine check`, installs the wheel into a fresh venv outside the repository, and runs `fixwitness --version`, `fixwitness demo` and the SQL example in `examples/migration_dialect` (expected: FAIL, exit 1). It must end with `== smoke test passed`.
2. `python -m pytest -q tests` is green (about 15 minutes).
3. The version in `pyproject.toml` and `src/fixwitness/__init__.py` match; `CHANGELOG.md` has an entry.

## Owner steps (once; about 15 minutes)

**The PyPI name `fixwitness` is taken by another project (adondada).** The name decision waits for the owner (see `study/DECISIONS.md`). Below, `<PYPI_NAME>` stands for the name the owner chooses. If it is not `fixwitness`, also change `name` in `pyproject.toml` (the command and the Python package can stay `fixwitness`) and re-run the smoke script.

1. On pypi.org, add a pending trusted publisher with:
   - PyPI project name: `<PYPI_NAME>`
   - Owner: `batrarishab14`
   - Repository: `fixwitness`
   - Workflow: `publish.yml`
   - Environment: `pypi`
2. GitHub, repository Settings, Environments: create an environment named `pypi` (add yourself as required reviewer if you want a manual gate).
3. GitHub, repository Settings, Pages: source branch `main`, folder `/docs`.
4. Publish: create a GitHub release (the `publish.yml` workflow uploads it). Then in a clean venv: `pip install <PYPI_NAME> && fixwitness --version && fixwitness demo`.
