"""Re-run fixwitness on a written sample of the frozen real-repository candidates, in a sandbox where
hub.getdbt.com is unreachable (see README, "Re-run on a written sample").

Sample rule (fixed before the run): candidates.csv in file order, row index i (0-based), taken when
i % 20 is one of the shards given (default 1, 6, 11, 16). Every label is included, so out-of-scope
candidates are reported apart. Commands and inputs follow run_study.py: bug fixes run in the
direction the bug arrives; refactors run parent -> commit; seed changes the study reverts are
reverted the same way; the warehouse is Postgres 16 (PROTOCOL.md, amendment "warehouse").

Differences from run_study.py, both needed in the sandbox and both recorded in each row:
- Hub packages are vendored from GitHub tags (hubless_deps.py), committed into a temporary commit
  of each side, so fixwitness does not call `dbt deps`. Each side gets its own commit.
- Every candidate runs in its own temporary clone of the read-only package clone
  (`git clone --shared`); the read-only clones are never checked out or changed.

Usage: python run_sample.py --clones DIR --out DIR [--shards 1,6,11,16] [--shard-count 20]
       [--workers 4] [--limit 1500] [--warehouse postgres://...] [--only ID,ID]
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import hubless_deps as hd  # noqa: E402
from run_study import outcome  # noqa: E402  (same verdict rule as the study)

FIELDS = ["id", "set", "label", "in_scope", "package", "release", "commit", "parent", "shard", "outcome",
          "coverage", "verdicts", "differences", "categories", "first_finding", "seconds", "detail",
          "seeds_restored", "vendored_packages", "vendored_tags"]
IN_SCOPE = {"wrong-data", "crash-on-data", "refactor"}
GIT_ENV = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_AUTHOR_NAME="rr", GIT_AUTHOR_EMAIL="rr@localhost",
               GIT_COMMITTER_NAME="rr", GIT_COMMITTER_EMAIL="rr@localhost")
ROOT = HERE.parent.parent.parent  # repository root (for PYTHONPATH)


def git(repo: Path, *args: str, check=True) -> str:
    p = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, env=GIT_ENV)
    if check and p.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:2])}: {p.stderr.strip()[:300]}")
    return p.stdout


def side_commit(work: Path, ref: str, restore_from: str | None) -> str:
    """Commit the tree of `ref` (with csv changes since restore_from put back, as run_study does) plus
    the vendored dbt packages, and return the new commit. Each side is its own commit."""
    git(work, "checkout", "-q", "-f", ref)
    git(work, "clean", "-qfdx")
    restored = 0
    if restore_from:
        changed = [l.split("\t") for l in git(work, "diff", "--name-status", "--no-renames", restore_from, ref,
                                              "--", "*.csv").splitlines() if l.strip()]
        for c in changed:
            status, path = c[0], c[-1]
            if status.startswith("A"):
                (work / path).unlink(missing_ok=True)
            else:
                git(work, "checkout", "-q", restore_from, "--", path)
            restored += 1
    plan = hd.resolve_tree(work)
    names = hd.vendor_tree(work, plan)
    tags = sorted(f"{h}@{c['tag']}" for h, c in plan["chosen"].items())
    git(work, "add", "-A", "-f")
    git(work, "commit", "-q", "--allow-empty", "-m", f"sample side {ref[:12]} (vendored dbt packages)")
    return git(work, "rev-parse", "HEAD").strip(), restored, names, tags


def run_candidate(row: dict, shard: int, clones: Path, out: Path, limit: int, warehouse: str | None) -> dict:
    cid = row["id"]
    res = {"id": cid, "set": row["set"], "label": row["label"], "in_scope": row["label"] in IN_SCOPE,
           "package": row["package"], "release": row["release"], "commit": row["commit"],
           "parent": row["parent"], "shard": shard}
    start = time.time()
    work = Path("/tmp/rr/work") / re.sub(r"\W+", "_", cid)
    shutil.rmtree(work, ignore_errors=True)
    dest = out / "runs" / re.sub(r"\W+", "_", cid)
    shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True)
    bug = row["set"] == "bug"
    base_ref, head_ref = (row["commit"], row["parent"]) if bug else (row["parent"], row["commit"])
    try:
        subprocess.run(["git", "clone", "-q", "--shared", "--no-checkout", str(clones / row["package"]), str(work)],
                       check=True, env=GIT_ENV, capture_output=True)
        base_sha, _, _, base_tags = side_commit(work, base_ref, None)
        head_sha, restored, names, head_tags = side_commit(work, head_ref, None if bug else row["parent"])
        res["seeds_restored"] = restored if not bug else 0
        res["vendored_packages"] = " ".join(names)
        res["vendored_tags"] = " ".join(sorted(set(base_tags + head_tags)))
        git(work, "checkout", "-q", "-f", head_sha)
        git(work, "clean", "-qfdx")
    except (hd.Unresolvable, RuntimeError, subprocess.CalledProcessError, KeyError, OSError) as exc:
        msg = str(exc).strip().splitlines()[-1][:300] if str(exc).strip() else type(exc).__name__
        coverage = "unreachable deps" if isinstance(exc, hd.Unresolvable) else "not checked: setup failed"
        return {**res, "outcome": "not checked", "coverage": coverage, "detail": msg,
                "seconds": round(time.time() - start)}
    cmd = [sys.executable, "-m", "fixwitness", "check", "--base", base_sha, "--no-attacks",
           "--out-dir", str(dest / "out")] + (["--warehouse", warehouse] if warehouse else [])
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), DBT_SEND_ANONYMOUS_USAGE_STATS="false")
    try:
        proc = subprocess.run(cmd, cwd=work, capture_output=True, text=True, timeout=limit, env=env)
        code, log = proc.returncode, proc.stdout + proc.stderr
    except subprocess.TimeoutExpired as exc:
        code = -1
        log = f"timed out after {limit}s\n" + (exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or ""))
    (dest / "log.txt").write_text(log, encoding="utf-8")
    summary_path = dest / "out" / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.is_file() else None
    kind, verdicts = outcome(summary, code)
    diffs, cats, first, detail = 0, set(), "", ""
    for c in (summary or {}).get("checks", []):
        if c.get("reason"):
            detail = (detail + " | " if detail else "") + str(c["reason"])[:300]
        proof_path = c.get("proof")
        if proof_path and Path(proof_path).is_file():
            proof = json.loads(Path(proof_path).read_text(encoding="utf-8"))
            for d in proof.get("differences", []):
                diffs += 1
                cats.add(d.get("category", ""))
                if not first and d.get("kind") == "valid":
                    first = d.get("explanation") or "; ".join(d.get("details", [])[:2])
    if summary is None:
        detail = (log.strip().splitlines() or ["no output"])[-1][:300]
        kind = "not checked"
    if kind == "not checked":
        coverage = "inconclusive"
    else:
        coverage = "verdict"
    return {**res, "outcome": kind, "coverage": coverage, "verdicts": " ".join(v or "?" for v in verdicts),
            "differences": diffs, "categories": " ".join(sorted(cats)), "first_finding": first[:400],
            "detail": detail, "seconds": round(time.time() - start)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--clones", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--shards", default="1,6,11,16")
    ap.add_argument("--shard-count", type=int, default=20)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=1500)
    ap.add_argument("--warehouse", default=os.environ.get("FIXWITNESS_STUDY_WAREHOUSE"))
    ap.add_argument("--only", default="")
    args = ap.parse_args()
    args.clones, args.out = args.clones.resolve(), args.out.resolve()
    args.out.mkdir(parents=True, exist_ok=True)
    shards = {int(x) for x in args.shards.split(",") if x}
    rows = list(csv.DictReader((HERE.parent / "candidates.csv").open(encoding="utf-8")))
    jobs = []
    for i, r in enumerate(rows):
        s = i % args.shard_count
        if s in shards and (not args.only or r["id"] in args.only.split(",")):
            jobs.append((r, s))
    print(f"{len(jobs)} candidates in shards {sorted(shards)} of {args.shard_count}", flush=True)
    results = []
    path = args.out / "results_sample.csv"
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            futs = {ex.submit(run_candidate, r, s, args.clones, args.out, args.limit, args.warehouse): r["id"]
                    for r, s in jobs}
            for f in as_completed(futs):
                try:
                    res = f.result()
                except Exception:  # keep the run going; record the crash
                    res = {"id": futs[f], "outcome": "not checked", "coverage": "not checked: harness error",
                           "detail": traceback.format_exc()[-300:].replace("\n", " ")}
                results.append(res)
                w.writerow(res)
                fh.flush()
                print(f"{res.get('id',''):40} {res.get('outcome',''):12} {res.get('coverage',''):24} "
                      f"{res.get('seconds','')}s  {str(res.get('detail',''))[:100]}", flush=True)
    print("done", len(results), flush=True)


if __name__ == "__main__":
    main()
