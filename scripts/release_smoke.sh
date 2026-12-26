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
"$work/venv/bin/fixwitness" demo --all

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
echo "== proof envelope + replay from the installed wheel (check, sql-equiv, equiv), then an MCP round trip"
FW="$work/venv/bin/fixwitness"; PY="$work/venv/bin/python"
"$FW" replay "$work/out/proof.json" >/dev/null
pf="$work/proofs"; mkdir "$pf"
printf 'CREATE TABLE t (id INT, v INT);\n' > "$pf/s.sql"
printf 'SELECT id, COALESCE(v, 0) AS v FROM t\n' > "$pf/a.sql"
printf 'SELECT id, IFNULL(v, 0) AS v FROM t\n' > "$pf/b.sql"
"$FW" sql-equiv "$pf/a.sql" "$pf/b.sql" --schema "$pf/s.sql" --proof "$pf/sqlequiv.json" >/dev/null
"$FW" replay "$pf/sqlequiv.json" >/dev/null
(cd "$pf" && git init -q && cp a.sql q.sql && git add q.sql && git -c user.name=s -c user.email=s@s commit -qm base \
  && cp b.sql q.sql && "$FW" equiv q.sql --schema "id=int,v=int" --out-dir eq >/dev/null && "$FW" replay eq/equiv-record.json >/dev/null)
"$PY" - "$work/out/proof.json" "$pf/sqlequiv.json" "$pf/eq/equiv-record.json" <<'PYEOF'
import json, sys
keys = {"schema_version", "tool", "status", "verdict", "target", "replay", "digest"}
for f in sys.argv[1:]:
    env = json.load(open(f))["envelope"]
    assert keys <= set(env), (f, keys - set(env))
print("envelope present in", len(sys.argv) - 1, "proofs")
PYEOF
"$PY" - "$FW" <<'PYEOF'
import json, subprocess, sys
msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}]
out = subprocess.run([sys.argv[1], "mcp"], input="\n".join(map(json.dumps, msgs)) + "\n", capture_output=True,
                     text=True, check=True).stdout.splitlines()
names = {t["name"] for t in json.loads(out[1])["result"]["tools"]}
assert {"prove_fix", "verify_change", "check_edit", "replay_proof"} <= names, names
print("mcp tools:", len(names))
PYEOF
echo "== smoke test passed"
