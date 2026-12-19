"""Human-readable summaries of a proof record (Markdown, for terminals and pull requests)."""

from __future__ import annotations

import json
from pathlib import Path


def _mark(ok: bool) -> str:
    return "PASS" if ok else "FAIL"


def _clip(text: str | None, limit: int = 90) -> str:
    if not text:
        return "no detail"
    line = [x for x in text.strip().splitlines() if x.strip()][-1] if text.strip() else text
    line = line.replace("|", "/").strip()
    return line if len(line) <= limit else line[: limit - 3] + "..."


def _what(proof: dict) -> str:
    inp = proof["inputs"]
    if inp.get("mode") == "git":
        target = f"`{inp['target']}`" if inp.get("target") else "your command"
        files = ", ".join(f"`{c['path']}`" for c in inp["changed"][:5])
        more = f" and {len(inp['changed']) - 5} more" if len(inp["changed"]) > 5 else ""
        return (f"{target}: commit `{inp['base_commit'][:12]}` (original) vs working tree (fix); "
                f"changed: {files}{more}")
    if "dbt_upgrade" in inp:
        up = inp["dbt_upgrade"]
        side = lambda s: ", ".join(f"{k} {v}" for k, v in s["installed"].items())  # noqa: E731
        return (f"dbt project `{up['project']}` built with two sets of package versions: "
                f"original ({side(up['original'])}) vs new ({side(up['new'])})")
    if "base_manifest" in inp:
        return f"dbt manifest `{inp['base_manifest']['name']}` (original) vs `{inp['manifest']['name']}` (fix)"
    return f"`{inp['before']['name']}` (original) vs `{inp['after']['name']}` (fix)"


def _answer(proof: dict, proof_file: str | None) -> list[str]:
    """The answer in plain words, before any table: what is wrong, one example, and how to reproduce it."""
    v = proof["verdict"]
    reasons = proof.get("reasons") or []
    if v == "PASS" or not reasons:
        return []
    first = reasons[0][:1].upper() + reasons[0][1:]
    out = [f"**{first}.**", ""]
    if v == "FAIL":
        diffs = [d for d in proof.get("differences", []) if d.get("kind") != "review" and d.get("explanation")]
        if diffs:
            out += [f"For example: {diffs[0]['explanation']}", ""]
        if proof_file:
            out += [f"Reproduce it: `fixwitness replay {proof_file}`", ""]
    return out


# The notes a reader must see in the terminal, not only in report.html: the ones that change how the result
# is read, or that name a one-line fix (an install, a flag) for a first-time user.
_VISIBLE_NOTES = ("ran ", "SQL engine: sqlite", "dbt: dbt-core", "SQL dialect auto-detected", "dialect transfer: this verdict")


def visible_notes(proof: dict) -> list[str]:
    return [n for n in proof.get("notes", []) if ("migration profile is applied" in n or n.startswith(_VISIBLE_NOTES))]


def markdown(proof: dict, proof_file: str | None = None) -> str:
    v = proof["verdict"]
    conf = proof["confidence"]
    sec = proof["security"]
    beh = proof["behavior"]
    lines = [f"## fixwitness: PASS, confidence {conf['score']}/100 ({conf['level']})" if v == "PASS"
             else f"## fixwitness: {v}", ""]
    if v == "PASS" and conf.get("limitation"):
        lines += [f"_{conf['limitation']}_", ""]
        k = conf.get("components", {}).get("kinds_of_change_checked")
        if conf.get("level") != "HIGH" and k:
            lines += [f"_Why the score is {conf['level']}: the {conf['components'].get('valid_inputs_identical')} inputs cover only "
                      f"{k} different kinds of change (a column x a kind of edit case); a sample with more columns and rows "
                      "raises it._", ""]
    lines += _answer(proof, proof_file)
    from fixwitness.receipt import fields as _receipt
    rec = _receipt(proof)
    lines += [f"Reason code: `{rec['reason_code']}`", ""]
    if rec["coverage"]:
        lines += [f"Coverage: {rec['coverage']}", ""]
    run_after = proof["config"].get("run_after")
    inp = proof["inputs"]
    if "tables" in inp:
        tables = ", ".join(f"`{n}` ({t['name']})" for n, t in inp["tables"].items())
        sql = proof["config"].get("sql") or {}
        extra = (f", written for {sql['dialect']}" if sql.get("dialect") else "") + \
                (f", outputs {', '.join(f'`{o}`' for o in sql['outputs'])}" if sql.get("outputs") else "")
        frame = proof["config"].get("frame")
        if frame:
            libs = frame["libraries"]
            lib = libs[0] if libs[0] == libs[1] else f"{libs[0]} (original) and {libs[1]} (fix)"
            lines.append(f"{_what(proof)}, Python function `{frame['function']}()` on {lib} DataFrames, tables {tables}")
        elif inp.get("dbt_upgrade"):
            dbt = inp["dbt"]
            lines.append(f"{_what(proof)}. Compared {', '.join(f'`{m}`' for m in dbt['compared'])}; SQL on "
                         f"{inp.get('engine', 'sqlite')}; tables {tables}")
        elif inp.get("dbt"):
            dbt = inp["dbt"]
            lines.append(f"{_what(proof)}. dbt project: changed {', '.join(f'`{m}`' for m in dbt['changed_models'])}; "
                         f"compared {', '.join(f'`{m}`' for m in dbt['compared'])}; SQL on "
                         f"{inp.get('engine', 'sqlite')}{extra.split(', outputs')[0]}; tables {tables}")
        else:
            lines.append(f"{_what(proof)}, SQL on {inp.get('engine', 'sqlite')}{extra}, tables {tables}")
    else:
        lines.append(f"{_what(proof)}, sample `{inp['sample']['name']}`, run `{proof['config']['run']}`"
                     + (f" (fix: `{run_after}`)" if run_after else ""))
    lines += ["", "| Check | Result |", "|---|---|"]
    inc = proof.get("incident")
    if inc:
        det = proof.get("incident_details") or {}
        if inc["status"] == "resolved":
            text = (f"PASS: the original failed on `{inc['file']}` ({_clip(det.get('original'))}); "
                    + ("the fix gives the expected output" if "expected output" in inc.get("checks", [])
                       else "the fix processes it"))
        elif inc["status"] == "still-failing":
            text = f"FAIL: the fix still fails on `{inc['file']}` ({_clip(det.get('fix'))})"
        elif inc["status"] == "resolved-incorrectly":
            text = (f"FAIL: the fix processes `{inc['file']}`, but "
                    + "; ".join(_clip(p, 160) for p in det.get("problems", [])))
        else:
            text = f"PASS: the fix processes `{inc['file']}` (note: the original did not fail on it either)"
        lines.append(f"| Incident resolved | {text} |")
    if sec.get("checked", True):
        fams = f": {', '.join(sec['families_reproduced'])}" if sec.get("families_reproduced") else ""
        lines.append(f"| Hole closed | {_mark(sec['hole_closed'])}: {sec['fix_exploited']} of {sec['payloads']} attack "
                     f"payloads worked on the fix ({sec['original_exploited']} worked on the original{fams}) |")
    # (no row when attack payloads are off: a data change has no security question to answer)
    same = beh["changed"] == 0 and beh["identical"] > 0
    apart = " apart from the expected change" if proof["config"].get("expect_change") else ""
    if v == "REVIEW":
        lines.append(f"| Data unchanged | same output on the sample as given and on {beh['identical']} generated inputs "
                     f"of kinds your data contains |")
        lines.append(f"| Edge cases your data does not contain | **REVIEW**: {beh['changed']} generated inputs differ "
                     f"({beh.get('unseen_edge_differences', beh['changed'])} of them on a case the data lacks today) |")
    elif beh["identical"] + beh["changed"] == 0:
        lines.append("| Data unchanged | not decided: no generated input could be compared |")
    else:
        lines.append(f"| Data unchanged | {_mark(same)}: {beh['identical']} of {beh['identical'] + beh['changed']} "
                     f"comparable valid inputs give the same output{apart} |")
    if proof["config"].get("expect_change"):
        cols = ", ".join(f"`{c}`" for c in proof["config"]["expect_change"])
        lines.append(f"| Expected change | {beh.get('expected_change', 0)} inputs changed only {cols} |")
    if beh["not_comparable"]:
        lines.append(f"| Not comparable | {beh['not_comparable']} valid inputs made the original fail too |")
    if beh["review_inputs"]:
        acc = proof["config"].get("accepted") or []
        what = ", ".join(proof["config"]["review"] + [f"{a['category']}" + (f" in {a['column']}" if a.get("column") else "")
                                                     + " (marked as intended)" for a in acc]
                         + ([f"inputs that break your dbt tests ({'; '.join(proof['config']['contracts'][:4])})"]
                            if proof["config"].get("contracts") else []))
        lines.append(f"| Needs review | {beh['review_differences']} of {beh['review_inputs']} inputs in review "
                     f"categories ({what}) differ |")
    lines.append("")
    # the first reason is already the answer at the top of a FAIL or INCONCLUSIVE; list only the others
    rest = proof["reasons"][1:] if v != "PASS" else proof["reasons"]
    if rest:
        lines += ["**Also:** " + "; ".join(rest) + ".", ""] if v != "PASS" else ["**Why:** " + "; ".join(rest) + ".", ""]
    shown = visible_notes(proof)
    for n in shown:
        lines.append(f"- Note: {n}")
    for w in proof.get("warnings", []):
        lines.append(f"- Note: {w}")
    if shown or proof.get("warnings"):
        lines.append("")

    pipe = (inp.get("dbt") or {}).get("pipeline")
    if pipe:
        from fixwitness import pipeline as _pipeline
        lines += _pipeline.markdown(pipe)

    diffs = [d for d in proof["differences"] if d["kind"] != "review"][:8]
    if diffs:
        from fixwitness.explain import IMPACTS
        lines += ["**Where it differs (your data does not contain these cases today; exit code 0):**" if v == "REVIEW"
                  else "**What could go wrong:**", ""]
        # The same effect on several inputs is one finding: show it once, then name the other inputs.
        groups: dict[str, list[dict]] = {}
        for d in diffs:
            groups.setdefault(_effect_key(d), []).append(d)
        diffs = [g[0] for g in groups.values()]
        for d in diffs:
            label = f"still exploitable ({d['family']})" if d["status"] == "still-exploitable" else d["status"]
            impact = IMPACTS.get(d.get("impact") or "", "Security" if d.get("impact") == "security" else None)
            if d.get("explanation"):
                lines.append(f"- {'**' + impact + '.** ' if impact else ''}{d['explanation']}")
                lines.append(f"  - case {d['id']}: `{d['category']}` input {d['value']!r}"
                             + (f" in `{d['column']}`" if d.get("column") else "") + f" ({label})"
                             + ("; input shrunk to the rows that show it" if d.get("shrunk") else ""))
            else:
                lines.append(f"- `{d['category']}` input {d['value']!r} in `{d['column']}`: {label}")
            if d.get("unseen_edge"):
                lines.append(f"  - your data does not contain this case today: {d['unseen_edge']}")
            for detail in d["details"][:2]:
                lines.append(f"  - {_clip(detail, 200)}")
            more = groups[_effect_key(d)][1:]
            if more:
                lines.append(f"  - the same change on {len(more)} more input(s): "
                             + ", ".join(f"case {m['id']} ({_clip(str(m['value']).strip('<>'), 40)})" for m in more[:5])
                             + (", ..." if len(more) > 5 else ""))
        lines.append("")
    shown = proof.get("expected_changes") or []
    if shown:
        lines += ["**What the fix changes (as expected):**", ""]
        for e in shown[:3]:
            lines.append(f"- case {e['id']}: `{e['category']}` input {e['value']!r} in `{e['column']}`")
            for detail in e["details"][:3]:
                lines.append(f"  - {_clip(detail, 200)}")
        lines.append("")
    if v == "PASS":
        c = conf["components"]
        lines += [f"Confidence: {c['valid_inputs_identical']} valid inputs gave the same output, evidence strength "
                  f"{c['evidence_strength']} (rule of three), reproduction factor {c['reproduction_factor']}.", ""]
    lines.append(f"Proof ID `{proof['proof_id'][:16]}`"
                 + (f" · re-check with `fixwitness replay {proof_file}`" if proof_file else ""))
    return "\n".join(lines) + "\n"


def _effect_key(d: dict) -> str:
    """What a difference does, without the input that shows it ('..., `orders` for 'west' changes from 1 to 0.')."""
    text = d.get("explanation") or ""
    return (d.get("impact") or "") + "|" + (text.split(", ", 1)[1] if ", " in text else text or d["id"])


def plan_text(summary: dict) -> str:
    lines = ["fixwitness plan (nothing has been compared yet)", ""]
    lines.append(f"  mode      {summary['mode']}")
    lines.append(f"  run       {summary['run']}")
    lines.append(f"  sample    {summary['sample']}")
    lines.append(f"  output    compared as {summary['output']}")
    if summary.get("incident"):
        lines.append(f"  incident  {summary['incident']} (the original should fail on it; the fix must handle it)")
    if summary.get("attacks") is False:
        lines.append("  attacks   off (repair mode)")
    ct = summary["column_types"]
    if ct and all(isinstance(v, dict) for v in ct.values()):  # SQL: one entry per table
        types = "; ".join(f"{t}: " + ", ".join(f"{k} ({v})" for k, v in cols.items()) for t, cols in ct.items())
    else:
        types = ", ".join(f"{k} ({v})" for k, v in ct.items())
    lines.append(f"  columns   {summary['columns'] if summary['columns'] != 'all' else 'all'}  [{types}]")
    if summary["auto_ignored_columns"]:
        lines.append(f"  ignored   {', '.join(summary['auto_ignored_columns'])} (not deterministic in the original)")
    total = sum(summary["cases"].values())
    lines.append(f"  cases     {total}: " + ", ".join(f"{k} {n}" for k, n in sorted(summary["cases"].items())))
    if summary["inputs"].get("mode") == "git":
        lines.append(f"  original  commit {summary['inputs']['base_commit'][:12]}")
        lines.append("  changed   " + ", ".join(c["path"] for c in summary["inputs"]["changed"][:8]))
    for n in summary["notes"]:
        lines.append(f"  note      {n}")
    for w in summary.get("warnings", []):
        lines.append(f"  warning   {w}")
    return "\n".join(lines) + "\n"


def _command(inv, script: str | None, input_path: str, output_path: str) -> str:
    import shlex
    from fixwitness.runner import build_command
    cmd = build_command(inv.template, script, input_path, output_path, True, inv.require_script)
    text = shlex.join(cmd.argv) + (f" < {shlex.quote(input_path)}" if cmd.stdin_from_input else "") \
        + (f" > {shlex.quote(output_path)}" if cmd.output_from == "stdout" else "")
    env = " ".join(f"{k}={shlex.quote(v)}" for k, v in inv.env.items())
    return f"{env} {text}" if env else text


def write_repros(proof: dict, out_dir: Path) -> list[Path]:
    """For each difference: the input, both outputs and the commands that produce them."""
    import shlex
    import shutil
    from fixwitness.core import REPRO
    info = REPRO.get(proof["proof_id"])
    root = out_dir / "repro"
    shutil.rmtree(root, ignore_errors=True)
    if not info or not info["kept"]:
        return []
    by_id = {d["id"]: d for d in proof["differences"]}
    inv_b, inv_a = info["invocations"]
    side_b, side_a = info["sides"]
    written = []
    for cid, k in info["kept"].items():
        d = root / cid
        d.mkdir(parents=True, exist_ok=True)
        case, b, a = k["case"], k["original"], k["fix"]
        inp = d / f"input{inv_b.input_suffix}"
        inp.write_bytes(case.content)
        if info["tables"]:
            from fixwitness.sql import read_bundle
            tables, _ = read_bundle(case.content)
            for name, text in tables.items():
                (d / "tables").mkdir(exist_ok=True)
                (d / "tables" / f"{name}.csv").write_text(text, encoding="utf-8")
        outs = {}
        for label, r, inv in (("original", b, inv_b), ("fix", a, inv_a)):
            if r.ok and r.output is not None:
                outs[label] = d / f"{label}{inv.output_suffix}"
                outs[label].write_bytes(r.output)
            else:
                outs[label] = d / f"{label}_error.txt"
                err = r.stderr.decode("utf-8", "replace") if isinstance(r.stderr, bytes) else (r.stderr or "")
                outs[label].write_text((r.error or ("timed out" if r.timed_out else err) or "no output").strip()
                                       + "\n", encoding="utf-8")
        diff = by_id.get(cid, {})
        lines = [f"# Case {cid}: {diff.get('category', case.category)}", "",
                 f"- Input: `{inp.name}`" + (" (and each table under `tables/`)" if info["tables"] else "")
                 + (f", value {case.value!r} in `{case.column}`" if case.column else f", {case.value}"),
                 f"- Result: {diff.get('status', '?')}"]
        lines += [f"  - {x}" for x in diff.get("details", [])[:5]]
        lines += ["", "## Re-run each side", ""]
        tmp_b, tmp_a = d / f"rerun_original{inv_b.output_suffix}", d / f"rerun_fix{inv_a.output_suffix}"
        if info["mode"] == "git":
            inp, tmp_b, tmp_a = inp.resolve(), tmp_b.resolve(), tmp_a.resolve()
            wt = f"/tmp/fixwitness-original-{info['base_commit'][:12]}"
            lines += ["From the repository root (your working tree is the fix):", "", "```bash",
                      f"git worktree add {wt} {info['base_commit'][:12]}   # the original",
                      f"(cd {wt} && {_command(inv_b, str(side_b.script) if side_b.script else None, str(inp), str(tmp_b))})",
                      _command(inv_a, str(side_a.script) if side_a.script else None, str(inp), str(tmp_a)),
                      f"git worktree remove {wt}", "```"]
        else:
            lines += ["```bash", f"cd {shlex.quote(str(d))}",
                      _command(inv_b, str(side_b.script) if side_b.script else None, inp.name, tmp_b.name),
                      _command(inv_a, str(side_a.script) if side_a.script else None, inp.name, tmp_a.name), "```"]
        lines += ["", f"The outputs fixwitness saw are `{outs['original'].name}` and `{outs['fix'].name}`."]
        (d / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        written.append(d)
    return written


PROOF_SCHEMA = "https://raw.githubusercontent.com/batrarishab14/fixwitness/main/docs/proof.schema.json"


def write_outputs(proof: dict, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    ignore = out_dir / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n", encoding="utf-8")
    proof_path = out_dir / "proof.json"
    record = {"$schema": PROOF_SCHEMA, **proof}  # the format, for tools that read proofs
    from fixwitness.proofenvelope import add
    record = add(record, proof_path=proof_path)  # one extra key, `envelope`; nothing else changes
    proof_path.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    repros = write_repros(proof, out_dir)
    text = markdown(proof, str(proof_path))
    if repros:
        text += (f"\nEach difference above has a runnable reproduction (its input, both outputs and the commands) "
                 f"in `{out_dir / 'repro'}/<case>/`.\n")
    (out_dir / "report.md").write_text(text, encoding="utf-8")
    try:
        from fixwitness.htmlreport import write_single
        write_single(proof, out_dir)
    except Exception as exc:  # the HTML page is a convenience; the proof and report.md are the record
        (out_dir / "report.html").write_text(f"<!doctype html><p>report.html could not be built: {exc}</p>",
                                             encoding="utf-8")
    return proof_path
