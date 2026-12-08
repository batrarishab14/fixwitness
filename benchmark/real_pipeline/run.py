"""Real multi-model commits from a public dbt project (dbt-labs/jaffle-shop, read-only clone) run through check_edits.

JAFFLE_DIR=<clone> PYTHONPATH=src python benchmark/real_pipeline/run.py -> results.csv, results.txt

Edits are REAL (old = parent commit, new = commit, every models/**/*.sql rendered with a tiny Jinja shim: ref/source -> table
name, cents_to_dollars, dbt.date_trunc, generate_surrogate_key, var(truncate_timespan_to) -> current_timestamp). Models that
need other macros (the time-spine models, dbt_date/date_spine) are left out of both sides and counted. Base-table schemas come
from the project's own seed CSVs through DuckDB type detection, not from us.
LABELS (LABELS below) were written by Claude (Sonnet 5.5) by reading each commit's SQL diff BEFORE the first run: single labeller,
no blind reviewer yet. The commit author's own message is not used as the label (c830af0 is called "linting" but changes counts).
"""
import csv, os, re, subprocess, sys, tempfile
from pathlib import Path
import duckdb, jinja2

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "src"))
from fixwitness import checkedits  # noqa: E402

REPO = Path(os.environ.get("JAFFLE_DIR", "/tmp/real/jaffle-shop"))
SKIP_FILES = {"metricflow_time_spine.sql"}
# commit -> (label, why). DIFFERS = output of at least one model changes; SAME = no output change.
LABELS = {
    "ac0e57a": ("DIFFERS", "count(case..) -> sum(case..): real counting fix in orders"),
    "c003c03": ("SAME", "blank line removed"),
    "15f0b97": ("DIFFERS", "commented where filter on ordered_at turned on in stg_orders"),
    "2021a64": ("SAME", "blank line added in orders"),
    "cef41c2": ("DIFFERS", "orders gains customer_order_number column"),
    "2447e1b": ("DIFFERS", "fan-out fix: customers/orders/order_items/staging cents and columns change"),
    "11504ae": ("DIFFERS", "stg_orders active where ordered_at <= var removed"),
    "b0b6007": ("SAME", "blank lines only"),
    "b232e30": ("DIFFERS", "order_items select list reordered (column order only), rest formatting"),
    "c830af0": ("DIFFERS", "'linting' commit: count(case..) of 1/0 flags, is_food_item 1/0 -> boolean"),
}


class Skip(Exception):
    pass


def render(sql: str) -> str:
    env = jinja2.Environment(undefined=jinja2.StrictUndefined)
    class Dbt:
        def date_trunc(self, part, col): return f"date_trunc('{part}', {col})"
    class Utils:
        def generate_surrogate_key(self, cols):
            parts = [f"coalesce(cast({c} as varchar), '_dbt_utils_surrogate_key_null_')" for c in cols]
            return "md5(cast(" + " || '-' || ".join(parts) + " as varchar))"
    ctx = dict(ref=lambda n: n, source=lambda s, t: t, var=lambda n, d=None: "current_timestamp" if n == "truncate_timespan_to" else (_ for _ in ()).throw(Skip("var " + n)),
               config=lambda **k: "", dbt=Dbt(), dbt_utils=Utils(),
               cents_to_dollars=lambda c: f"({c} / 100)::numeric(16, 2)")
    try:
        return env.from_string(sql).render(**ctx)
    except (jinja2.UndefinedError, jinja2.TemplateSyntaxError, Skip) as exc:
        raise Skip(str(exc))


def git(*a, cwd=REPO):
    return subprocess.run(["git", "-C", str(cwd), *a], capture_output=True, text=True, check=True).stdout


def tree(rev):
    out, skipped = {}, []
    for p in git("ls-tree", "-r", "--name-only", rev).splitlines():
        if re.match(r"models/.*\.sql$", p):
            stem = Path(p).stem
            if Path(p).name in SKIP_FILES:
                skipped.append(stem); continue
            out[stem] = git("show", f"{rev}:{p}")
    return out, skipped


def schema_from_csvs(rev, models_sql):
    """Seed CSVs at `rev`; if the commit has none (seeds were fetched elsewhere then), the parent's, then HEAD's."""
    for r in (rev, rev + "^", "HEAD"):
        out = _schema_at(r)
        if out.strip():
            return out
    return ""


def _schema_at(rev):
    d = Path(tempfile.mkdtemp()); ddl = []
    for p in git("ls-tree", "-r", "--name-only", rev).splitlines():
        if p.endswith(".csv") and Path(p).stem.startswith("raw_"):
            f = d / Path(p).name; f.write_text(git("show", f"{rev}:{p}"))
            rows = duckdb.sql(f"describe select * from read_csv_auto('{f}')").fetchall()
            m = {"VARCHAR": "text", "BIGINT": "int", "INTEGER": "int", "DOUBLE": "double", "TIMESTAMP": "timestamp", "DATE": "date", "BOOLEAN": "boolean"}
            ddl.append(f"CREATE TABLE {Path(p).stem} (" + ", ".join(f"{r[0]} {m.get(r[1].split('(')[0], 'text')}" for r in rows) + ");")
    return "\n".join(ddl) + "\n"


def sh(d, *a):
    subprocess.run(["git", "-C", str(d), "-c", "user.email=t@t", "-c", "user.name=t", *a], check=True, capture_output=True)


def main():
    rows = []
    for c, (label, why) in LABELS.items():
        rec = dict(commit=c, label=label, why=why, status="", got="", note="")
        try:
            old, sk1 = tree(c + "^"); new, sk2 = tree(c)
            old = {k: render(v) for k, v in old.items()}; new = {k: render(v) for k, v in new.items()}
            d = Path(tempfile.mkdtemp())
            (d / "schema.sql").write_text(schema_from_csvs(c, new))
            for k, v in old.items(): (d / f"{k}.sql").write_text(v)
            sh(d, "init", "-q"); sh(d, "add", "."); sh(d, "commit", "-qm", "old")
            for k in set(old) - set(new): (d / f"{k}.sql").unlink()
            for k, v in new.items(): (d / f"{k}.sql").write_text(v)
            res = checkedits.check_edits(None, str(d), out_dir=None)
            rec["status"] = res["status"]
            rec["got"] = ";".join(f"{m['model']}={m['status']}" for m in res["models"])
            rec["note"] = "left out (unsupported macros): " + ",".join(sorted(set(sk1 + sk2)))
        except Skip as exc:
            rec["status"] = "EXCLUDED"; rec["note"] = "render: " + str(exc)[:100]
        rows.append(rec)
        print(rec["commit"], rec["label"], rec["status"], rec["got"], rec["note"], flush=True)
    with open(HERE / "results.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    ran = [r for r in rows if r["status"] != "EXCLUDED"]
    dif = [r for r in ran if r["label"] == "DIFFERS"]; same = [r for r in ran if r["label"] == "SAME"]
    s = (f"real jaffle-shop commits: ran {len(ran)} of {len(rows)}; changes caught {sum(r['status']=='DIFFERS' for r in dif)}/{len(dif)}; "
         f"controls clean {sum(r['status']=='SAME' for r in same)}/{len(same)}; controls UNVERIFIED {sum(r['status']=='UNVERIFIED' for r in same)}")
    (HERE / "results.txt").write_text(s + "\n"); print(s)


main()
