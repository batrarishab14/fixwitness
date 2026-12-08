# Release 0.6.0: owner steps (click by click, about 20 minutes)

Name on PyPI: `fixwitness-data` (checked free on 8 Dec 2026; `fixwitness` is a different, unrelated project).
The command, the import and the MCP name stay `fixwitness`. Nothing here is done for you: PyPI account, tag and publish are yours.
The `publish` workflow is manual only and does nothing until you set `RELEASE_ENABLED` (step 5).

## A. Merge the release PR
1. GitHub -> Pull requests -> the "Release 0.6.0" PR. Wait until every check is green. Click "Ready for review", then "Squash and merge".
2. Open Actions -> `ci` on `main` and confirm the newest run is green.

## B. PyPI account and trusted publisher
1. Go to https://pypi.org/account/register/ . Enter username, email, password. Click "Create account". Open the email PyPI sends and click the verify link.
2. Account settings -> "Two factor authentication" -> add an authenticator app (PyPI requires it). Save the recovery codes.
3. Go to https://pypi.org/manage/account/publishing/ ("Publishing" in the left menu).
4. Under "Add a new pending publisher" choose the **GitHub** tab and fill in exactly:
   - PyPI Project Name: `fixwitness-data`
   - Owner: `batrarishab14`
   - Repository name: `fixwitness`
   - Workflow name: `publish.yml`
   - Environment name: `pypi`
5. Click "Add".

## C. GitHub settings
1. Repository -> Settings -> Environments -> "New environment" -> name `pypi` -> "Configure environment". Optional: tick "Required reviewers" and add yourself. Save.
2. Settings -> Secrets and variables -> Actions -> "Variables" tab -> "New repository variable": Name `RELEASE_ENABLED`, Value `true`. Click "Add variable". (This is the switch. Delete the variable to turn the workflow off again.)
3. Optional, for the docs site: Settings -> Pages -> Source "Deploy from a branch", branch `main`, folder `/docs`, Save.

## D. Tag and publish
1. Repository -> Releases -> "Draft a new release". Click "Choose a tag", type `v0.6.0`, click "Create new tag: v0.6.0 on publish". Target: `main`.
2. Title `fixwitness 0.6.0`. Paste the text of `docs/RELEASE_NOTE_0.6.0.md` into the description.
3. Click "Publish release". (This does NOT upload anything by itself.)
4. Actions -> `publish` (left list) -> "Run workflow" -> branch `main`, tag `v0.6.0` -> "Run workflow".
5. If you set required reviewers, open the run and click "Review deployments" -> tick `pypi` -> "Approve and deploy".
6. Wait for the `pypi` job to go green, then the `mcp-registry` job.

## E. Verify the install (a clean machine or folder)
```bash
python3 -m venv /tmp/fw && . /tmp/fw/bin/activate
pip install "fixwitness-data[duckdb,dialects]"
fixwitness --version        # fixwitness 0.6.0
fixwitness demo
```
Then run the quickstart at the top of the README (it uses a GitHub install line; see F).

## F. After it is live: switch the README install lines
Replace `"fixwitness-data[duckdb,dialects] @ git+https://github.com/batrarishab14/fixwitness"   # PyPI release not published yet` with `"fixwitness-data[duckdb,dialects]"` in README.md and docs/, in a new PR. Ask Claude to do it.

## If something fails
- `invalid-publisher` in the `pypi` job: a field in B4 differs from the workflow (name, environment, owner, repository). Fix it on PyPI and re-run the workflow.
- Version already exists: PyPI never lets you re-upload a version. Bump to 0.6.1, tag again.
- `mcp-registry` job fails: PyPI is already published; the registry listing can be retried by re-running the workflow only after you delete nothing (it is safe to ignore for the first install).
