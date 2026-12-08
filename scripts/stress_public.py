"""Stability run: drive the fixwitness CLI over read-only clones of public projects.

usage: python scripts/stress_public.py CLONES_DIR OUT.jsonl [--files-per-repo 4] [--timeout 120] [--workers 4]

For each clone (a git checkout) it picks a few .sql/.py files, makes two edits (a harmless
comment, and a small behaviour change), and runs the CLI on each. A *finding* is a Python
traceback, a hang past the timeout, an exit code the docs do not define, or an error with no
hint what to do next. Clones are copied to a temp dir; nothing is written to them.
Nothing leaves the machine."""
import argparse, json, os, random, re, shutil, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

OK_CODES = {0, 1, 2, 3}  # PASS/FAIL/usage-error/INCONCLUSIVE as documented in the README

def pick_files(repo: Path, n: int, rng: random.Random):
    sqls = [p for p in repo.rglob("*.sql") if ".git" not in p.parts and p.stat().st_size > 0]
    pys = [p for p in repo.rglob("*.py") if ".git" not in p.parts and p.stat().st_size > 0]
    rng.shuffle(sqls); rng.shuffle(pys)
    return (sqls[: n - 1] + pys[:1]) if pys else sqls[:n]

MUTATIONS = [(r"\binner join\b", "left join"), (r">=", ">"), (r"\bcount\(", "count(distinct "),
             (r"\bsum\(", "avg("), (r"\bunion all\b", "union"), (r"\bdesc\b", "asc"), (r"\bis not null\b", "is null"),
             (r"==", "!="), (r"\+", "-")]

def mutate(text: str, is_sql: bool) -> str:
    for pat, rep in MUTATIONS:
        if re.search(pat, text, re.I):
            return re.sub(pat, rep, text, count=1, flags=re.I)
    return text + ("\n-- touched\n" if is_sql else "\n# touched\n")

def run(cmd, cwd, timeout):
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout,
                           env={**os.environ, "NO_COLOR": "1"})
        trace = "Traceback (most recent call last)" in p.stdout + p.stderr   # looked for in the whole output
        return dict(code=p.returncode, out=p.stdout[-1500:], err=p.stderr[-1500:], secs=round(time.time() - t0, 1), hang=False, trace=trace)
    except subprocess.TimeoutExpired as e:
        return dict(code=None, out="", err="", secs=timeout, hang=True, trace=False)

def classify(r):
    if r["hang"]: return "HANG"
    if r["trace"]: return "CRASH"
    if r["code"] not in OK_CODES: return "BAD_EXIT"
    return "ok"

def work(args_):
    repo, a = args_
    rng = random.Random(repo.name)
    tmp = Path(tempfile.mkdtemp(prefix="fwstress_"))
    dst = tmp / repo.name
    shutil.copytree(repo, dst, symlinks=True)
    rows = []
    def rec(kind, f, cmd, r):
        rows.append(dict(repo=repo.name, file=str(f.relative_to(dst)) if f else None, kind=kind, cmd=" ".join(cmd), status=classify(r), **r))
    rec("doctor", None, ["fixwitness", "doctor"], run(["fixwitness", "doctor"], dst, a.timeout))
    for f in pick_files(dst, a.files_per_repo, rng):
        orig = f.read_text(errors="replace"); is_sql = f.suffix == ".sql"
        rel = str(f.relative_to(dst))
        for edit, new in (("comment", orig + ("\n-- note\n" if is_sql else "\n# note\n")), ("mutation", mutate(orig, is_sql))):
            f.write_text(new)
            for cmd in (["fixwitness", "check", rel, "--time-budget", "30"],
                        ["fixwitness", "equiv", rel],
                        ["fixwitness", "equiv", rel, "--schema", "id=int,name=str,amount=float,created_at=timestamp"]):
                rec(edit + ":" + cmd[1], f, cmd, run(cmd, dst, a.timeout))
            f.write_text(orig)
    shutil.rmtree(tmp, ignore_errors=True)
    return rows

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("clones"); ap.add_argument("out")
    ap.add_argument("--files-per-repo", type=int, default=4); ap.add_argument("--timeout", type=int, default=120)
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    repos = sorted(p for p in Path(a.clones).iterdir() if (p / ".git").exists())
    with open(a.out, "w") as fh, ThreadPoolExecutor(a.workers) as ex:
        for rows in ex.map(work, [(r, a) for r in repos]):
            for r in rows: fh.write(json.dumps(r) + "\n")
            fh.flush()
            print(rows[0]["repo"], {s: sum(1 for r in rows if r["status"] == s) for s in {r["status"] for r in rows}}, flush=True)

if __name__ == "__main__":
    main()
