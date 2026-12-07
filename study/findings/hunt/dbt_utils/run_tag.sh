#!/bin/bash
# usage: run_tag.sh <dbt-utils tag or main>   (needs a clone of dbt-labs/dbt-utils at /tmp/dbtp/full, project copy at /tmp/dbtp/proj)
cd /tmp/dbtp/full && git checkout -q $1 || exit 1
cd /tmp/dbtp/proj && rm -rf dbt_packages target /tmp/dbtp/h.duckdb && printf 'packages:\n  - local: ../full\n' > packages.yml && dbt deps --profiles-dir . --project-dir . >/dev/null 2>&1
dbt run --profiles-dir . --project-dir . 2>&1 | grep -E "Error" -A4 | head -8
python3 - <<PY > /tmp/dbtp/out_$1.txt
import duckdb
c=duckdb.connect('/tmp/dbtp/h.duckdb')
for t in ['urls','misc']:
    print('##',t)
    for r in c.execute(f'select * from {t}').fetchall(): print(r)
PY
