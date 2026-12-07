#!/usr/bin/env bash
# Local end-to-end of the pull-request path, no network: builds a throwaway repo with three branches
# (good, buggy, refactor), then for each does what action.yml does: check against the base commit, build the comment.
# Usage: scripts/pr_demo.sh <output-dir>
set -u
out="$(mkdir -p "${1:?output dir}" && cd "$1" && pwd)"
work="$(mktemp -d)"; cd "$work"
git init -q -b main && git config user.email d@example.com && git config user.name demo
mkdir models
printf 'select customer_id, sum(amount) as total, count(*) as n\nfrom orders\ngroup by customer_id\n' > models/orders_summary.sql
printf 'customer_id,amount\n1,10\n1,20\n2,5\n3,\n' > orders.csv
git add -A && git commit -qm base
git checkout -q -b good main
printf 'with o as (select * from orders)\nselect customer_id, sum(amount) as total, count(*) as n\nfrom o\ngroup by customer_id\n' > models/orders_summary.sql
git commit -qam "good: CTE rewrite"
git checkout -q -b refactor main
printf 'SELECT\n    customer_id,\n    SUM(amount) AS total,\n    COUNT(*)    AS n\nFROM orders\nGROUP BY customer_id\n' > models/orders_summary.sql
git commit -qam "refactor: formatting only"
git checkout -q -b buggy main
printf 'select customer_id, sum(coalesce(amount, 0)) as total, count(amount) as n\nfrom orders\nwhere amount > 0\ngroup by customer_id\n' > models/orders_summary.sql
git commit -qam "buggy: drops zero and null rows"
for b in good refactor buggy; do
  git checkout -q "$b"; rm -rf .fixwitness
  # action.yml with no 'path': check every file the PR changed, against the PR base commit
  fixwitness check --base main --out-dir .fixwitness > "$out/$b.check.log" 2>&1; echo "exit=$?" >> "$out/$b.check.log"
  python -m fixwitness.prcomment .fixwitness > "$out/$b.comment.md"
  echo "$b: $(head -1 "$out/$b.check.log" >/dev/null; grep -m1 '^## fixwitness' "$out/$b.comment.md") $(tail -1 "$out/$b.check.log")"
done
