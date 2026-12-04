#!/usr/bin/env bash
# Release smoke test: build, check the metadata, install the built wheel into a fresh venv OUTSIDE the
# repository, and run the installed tool. Usage: scripts/release_smoke.sh   (needs python3.11+ and network for pip)
set -euo pipefail
repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
work="$(mktemp -d "${TMPDIR:-/tmp}/fixwitness-smoke.XXXXXX")"
trap 'rm -rf "$work"' EXIT
cd "$repo"

echo "== build"
rm -rf dist build
python -m pip install --quiet build twine
python -m build --outdir "$work/dist" >/dev/null
ls "$work/dist"

echo "== twine check"
python -m twine check "$work/dist"/*

echo "== fresh venv outside the repository ($work/venv)"
python -m venv "$work/venv"
"$work/venv/bin/pip" install --quiet "$work"/dist/*.whl duckdb sqlglot

cd "$work"   # not the repository: the installed package must work without the source tree
echo "== fixwitness --version"
"$work/venv/bin/fixwitness" --version

echo "== fixwitness demo"
"$work/venv/bin/fixwitness" demo

echo "== SQL example (examples/migration_dialect): the Snowflake query vs its Databricks translation"
ex="$work/example"
mkdir "$ex" && cp "$repo"/examples/migration_dialect/{sla_snowflake.sql,sla_databricks.sql,tickets.csv} "$ex"/
set +e
"$work/venv/bin/fixwitness" check --before "$ex/sla_snowflake.sql" --after "$ex/sla_databricks.sql" \
  --table "tickets=$ex/tickets.csv" --dialect snowflake --after-dialect databricks --out-dir "$work/out" > "$work/check.txt"
code=$?
set -e
head -6 "$work/check.txt"
grep -E '"(verdict|reason_code)"' "$work/out"/proof.json || true
# the example is a known bad translation: FAIL (exit 1) is the expected answer
[ "$code" -eq 1 ] || { echo "smoke: expected FAIL (exit 1) from the bad translation, got exit $code"; exit 1; }
echo "== smoke test passed"
