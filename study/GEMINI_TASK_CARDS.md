# Task cards for Gemini (small, mechanical, self-checking), 1 Dec 2026

Read `study/HANDOVER_TO_GEMINI.md` sections 1 to 3 first (what fixwitness is, the rules). Do ONE card at a time, in the order below.
Each card: its own branch from the latest `origin/main`, allowed files only, the check commands, then a draft pull request. Never push to `main`. Never commit `poetry.lock`.
Do NOT edit anything under `src/` or `benchmark/`: another session (G1) is changing the core. If a command fails because of quota or a rate limit, stop and say so.
Start every card with: `git fetch origin && git checkout -b gemini/<card> origin/main` (the card files are on branch claude/fixwitness-memory-leak-8ej3fi; read them with `git show origin/claude/fixwitness-memory-leak-8ej3fi:study/GEMINI_TASK_CARDS.md`).
Finish every card with the report: what changed (files), the exact commands you ran with their output, and "not done / not verified".

## T1. Release checklist, DOI metadata (files: docs/RELEASE_CHECKLIST.md, .zenodo.json)
1. Read CITATION.cff, README.md (first 60 lines), and .github/workflows/publish.yml.
2. Create `.zenodo.json` (title, description in 2 sentences, creators = Rishab Batra, license MIT, keywords: differential testing, dbt, SQL, data pipelines, migration; upload_type software). Take every fact from CITATION.cff; invent nothing, including ORCID and affiliation.
3. Create `docs/RELEASE_CHECKLIST.md`: numbered owner steps for (a) PyPI trusted publisher (project fixwitness, owner batrarishab14, repo fixwitness, workflow publish.yml, environment pypi), (b) GitHub environment `pypi`, (c) GitHub Pages from main /docs, (d) tagging v0.6.0 and what publish.yml then does (read the file; describe only what it does), (e) enabling the Zenodo-GitHub integration so the release gets a DOI, (f) GitHub Marketplace listing for the Action (what action.yml must contain), (g) a "verify" step: in a clean venv `pip install fixwitness && fixwitness demo`.
4. Check: `python -c "import json; json.load(open('.zenodo.json'))"` prints nothing; `python -c "import yaml; yaml.safe_load(open('CITATION.cff'))"` prints nothing.

## T2. Marketplace readiness of the Action (files: action.yml, docs/ci/example.yml, docs/ci/README.md)
1. Read action.yml. Marketplace needs: unique `name`, `description` under 125 characters, `author`, `branding` (icon and color), documented `inputs`.
2. Add only the missing fields. Keep all existing inputs and their defaults exactly (do not rename or remove any).
3. Create `docs/ci/example.yml`: a minimal workflow that uses the Action on pull requests that change `.sql`, `.py` or dbt files, with `fetch-depth: 0`. Create `docs/ci/README.md` (20 lines): what the comment shows, each input in a table (read action.yml), how to mark a difference as intended (`fixwitness accept`, read `fixwitness accept --help`).
4. Check: `python -c "import yaml; [yaml.safe_load(open(f)) for f in ('action.yml','docs/ci/example.yml')]"`; `python -m pytest -q tests -x -k action` (if no tests match, say so).

## T3. Customer discovery kit (files: docs/DISCOVERY.md, docs/discovery_tracker.csv). Documents only.
1. A 10-question interview script for analytics engineers who migrated a warehouse or upgraded dbt in the last 12 months: what they checked, what broke, what it cost, how long it took, what they would pay for, what they use today (row counts, data-diff tools). Neutral wording; no pitching in the first 8 questions.
2. A screening checklist (5 yes/no questions) and a tracking CSV with columns: id,date,role,company_size,migration_type,what_they_checked,what_broke,hours_lost,would_use,notes.
3. The kill signal: fewer than 3 of 8 had the problem in the last year, then stop building and rethink.
4. Do not contact anyone. Check: `python -c "import csv; print(list(csv.reader(open('docs/discovery_tracker.csv')))[0])"` prints the header.

## T4. Paper references (files: study/paper/REFERENCES.md; edit study/paper/DRAFT.md only where a claim is wrong)
1. Read study/paper/DRAFT.md. For every `[CITE]`, find the real source, open it, and copy the exact sentence you rely on with its URL into REFERENCES.md. If you cannot open the source, write "NOT VERIFIED" and do not use the claim.
2. Known correction: Datafold's data-diff README says it is "no longer actively supporting or developing" (the draft says "archived"): fix the draft.
3. Never invent a paper, author, year, venue or number. A short honest file beats a long invented one.
4. Check: every entry has a URL and a quoted sentence or the words NOT VERIFIED.

## T5. More unit tests for what is least tested (files: tests/test_extra_*.py only)
1. `pip install pytest-cov`; run `python -m pytest -q tests --cov=src/fixwitness --cov-report=term-missing`. List the 5 smallest functions with no coverage (write the list in your report).
2. Write tests for those 5 (new files tests/test_extra_<module>.py). Tests must pass on the current code; never change `src/`; if a function looks buggy, report it, do not fix it.
3. Check: the full `python -m pytest -q tests` passes; coverage before and after for each module you touched (copy the numbers).

## T6. Research memo: scoping dbt runs to changed models (file: docs/DBT_SCOPING.md). No code.
Goal: pull-request checks on dbt projects should take under 2 minutes. Read src/fixwitness/dbtmode.py and plan.py. In 1 page: where the whole project is built today (file and function names), what `dbt build --select state:modified+` or `--select <models>+` would change, what the risks are (seeds, macros, packages, deferred state), and the smallest experiment to measure the saving. Cite file and line for every claim; mark guesses as guesses. Do not run long experiments.
