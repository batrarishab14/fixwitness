"""Stability run for `fixwitness sql-equiv` on real SQL found in public repositories.

usage: python scripts/stress_sqlequiv.py CLONES_DIR OUT.jsonl [--per-repo 25] [--timeout 90] [--workers 3]

Takes single-statement SELECT files from the clones, builds a schema from the names the query uses, makes a
changed copy (a small mutation, or a comment), and runs `fixwitness sql-equiv`, once in the file's own dialect
and once as a dialect move (ansi -> duckdb, postgres -> bigquery). Reports tracebacks, hangs, unexpected exit
codes, and errors that give no hint what to do. Needs sqlglot. Clones are only read."""
import argparse, json, os, random, re, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import logging
import sqlglot
from sqlglot import exp

logging.disable(logging.CRITICAL)   # sqlglot warns about every statement it cannot parse
sys.path.insert(0, str(Path(__file__).parent))
from stress_public import MUTATIONS, classify, run  # noqa: E402

def candidates(repo: Path, n: int, rng: random.Random):
    files = [p for p in repo.rglob("*.sql") if ".git" not in p.parts and 20 < p.stat().st_size < 4000]
    rng.shuffle(files)
    out = []
    for f in files:
        txt = f.read_text(errors="replace")
        if "{{" in txt or "{%" in txt:
            continue
        try:
            trees = sqlglot.parse(txt)
        except Exception:
            continue
        if len(trees) != 1 or not isinstance(trees[0], exp.Select):
            continue
        if not any(t.name for t in trees[0].find_all(exp.Table)):
            continue
        out.append((f, txt, trees[0]))
        if len(out) >= n:
            break
    return out

def schema_for(tree) -> str:
    ctes = {c.alias for c in tree.find_all(exp.CTE)}
    cols: dict[str, set[str]] = {}
    for t in tree.find_all(exp.Table):
        if t.name and t.name not in ctes:
            cols.setdefault(t.name, set())
    names = {c.name for c in tree.find_all(exp.Column) if c.name}
    for t in cols:
        cols[t] = set(names) or {"id"}
    return "\n".join(f"create table {t} ({', '.join(c + ' integer' for c in sorted(cs))});" for t, cs in cols.items())

def mutate(text: str) -> str:
    for pat, rep in MUTATIONS:
        if re.search(pat, text, re.I):
            return re.sub(pat, rep, text, count=1, flags=re.I)
    return text + "\n-- touched\n"

def work(args_):
    repo, a = args_
    rng = random.Random(repo.name)
    rows = []
    tmp = Path(tempfile.mkdtemp(prefix="fwsql_"))
    for i, (f, txt, tree) in enumerate(candidates(repo, a.per_repo, rng)):
        d = tmp / str(i); d.mkdir()
        (d / "old.sql").write_text(txt); (d / "new.sql").write_text(mutate(txt)); (d / "s.sql").write_text(schema_for(tree))
        for label, extra in (("same", []), ("move", ["--old-dialect", "postgres", "--new-dialect", "bigquery"])):
            cmd = ["fixwitness", "sql-equiv", "old.sql", "new.sql", "--schema", "s.sql", *extra]
            r = run(cmd, d, a.timeout)
            rows.append(dict(repo=repo.name, file=str(f.relative_to(repo)), kind=label, cmd=" ".join(cmd), status=classify(r), **r))
    return rows

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("clones"); ap.add_argument("out")
    ap.add_argument("--per-repo", type=int, default=25); ap.add_argument("--timeout", type=int, default=90)
    ap.add_argument("--workers", type=int, default=3)
    a = ap.parse_args()
    repos = sorted(p for p in Path(a.clones).iterdir() if (p / ".git").exists())
    with open(a.out, "w") as fh, ThreadPoolExecutor(a.workers) as ex:
        for rows in ex.map(work, [(r, a) for r in repos]):
            for r in rows: fh.write(json.dumps(r) + "\n")
            fh.flush()
            if rows: print(rows[0]["repo"], len(rows), {s: sum(1 for r in rows if r["status"] == s) for s in {r["status"] for r in rows}}, flush=True)

if __name__ == "__main__":
    main()
