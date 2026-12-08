"""Whole-pipeline view of a dbt change: every changed model, what reads it, what else changed around it.

Reads the old and new manifest.json (dicts or files) and answers three questions in one report:

1. What changed: each model added, removed, edited (compiled SQL), or changed only in config or declared columns;
   changed seeds; output columns removed, added, renamed or retyped; materialization, schema and incremental settings
   (the findings of `schemadiff`, reused as they are).
2. What it reaches: the models downstream of every change (transitive, through ephemeral and Python models too), and
   which downstream model still reads a column that was removed or renamed.
3. What was NOT checked: said plainly, so a clean report is never read as "everything is fine".

No data and no warehouse are needed. `compared` (the models a data run compared) is optional and only used to show
which affected models were not compared by the sampled run.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from fixwitness import schemadiff
from fixwitness.schemadiff import HIGH, INFO, MEDIUM, Finding, _load, _output_columns


@dataclass
class PipelineReport:
    changes: list[dict] = field(default_factory=list)            # {"model", "change"}
    findings: list[Finding] = field(default_factory=list)
    affected: dict[str, list[str]] = field(default_factory=dict)  # changed model -> models downstream of it
    not_compared: list[str] = field(default_factory=list)         # affected but not compared by the data run
    not_checked: list[str] = field(default_factory=list)

    @property
    def verdict(self) -> str:
        return schemadiff.verdict(self.findings)

    def to_dict(self) -> dict:
        return {"verdict": self.verdict, "changes": self.changes, "findings": [f.__dict__ for f in self.findings],
                "affected": self.affected, "not_compared": self.not_compared, "not_checked": self.not_checked}


def _nodes(manifest: dict) -> dict[str, dict]:
    return {uid: n for uid, n in (manifest.get("nodes") or {}).items() if n.get("resource_type") in ("model", "seed")}


def _by_name(manifest: dict, kind: str) -> dict[str, tuple[str, dict]]:
    return {n["name"]: (uid, n) for uid, n in _nodes(manifest).items() if n.get("resource_type") == kind}


def _norm(code: str | None) -> str:
    return re.sub(r"\s+", " ", re.sub(r"--[^\n]*|/\*.*?\*/", "", code or "", flags=re.S)).strip().lower()


def _readers(manifest: dict) -> dict[str, set[str]]:
    """model/seed unique id -> unique ids of the models that read it."""
    out: dict[str, set[str]] = {}
    for uid, n in (manifest.get("nodes") or {}).items():
        if n.get("resource_type") != "model":
            continue
        for d in (n.get("depends_on") or {}).get("nodes") or []:
            out.setdefault(d, set()).add(uid)
    return out


def _downstream(manifest: dict, uid: str) -> list[str]:
    readers, seen, todo = _readers(manifest), set(), [uid]
    while todo:
        for r in readers.get(todo.pop(), ()):
            if r not in seen:
                seen.add(r)
                todo.append(r)
    nodes = manifest.get("nodes") or {}
    return sorted(nodes[r]["name"] for r in seen if r in nodes)


def _reads_column(node: dict, upstream: dict, column: str) -> str | None:
    """'yes' / 'maybe' when the reader's compiled SQL uses `column` of the upstream model; None when it does not."""
    code = node.get("compiled_code") or node.get("compiled_sql")
    if not code:
        return None
    try:
        import sqlglot
        from sqlglot import exp
        tree = sqlglot.parse_one(code)
    except Exception:
        return "maybe" if re.search(rf"\b{re.escape(column)}\b", code, re.I) else None
    if tree is None:
        return None
    names = {upstream["name"].lower()}
    rel = (upstream.get("relation_name") or "").replace('"', "").replace("`", "").split(".")[-1]
    if rel:
        names.add(rel.lower())
    aliases, tables = set(), 0
    for t in tree.find_all(exp.Table):
        tables += 1
        if t.name.lower() in names:
            aliases |= {t.name.lower(), (t.alias or t.name).lower()}
    hits = [c for c in tree.find_all(exp.Column) if c.name.lower() == column.lower()]
    for c in hits:
        if c.table and c.table.lower() in aliases:
            return "yes"
        if not c.table and tables == 1 and aliases:
            return "yes"
    return "maybe" if hits else None


def analyze(old, new, compared: list[str] | None = None) -> PipelineReport:
    old, new = _load(old), _load(new)
    rep = PipelineReport()
    rep.findings = list(schemadiff.diff_manifests(old, new))
    om, nm = _by_name(old, "model"), _by_name(new, "model")
    os_, ns = _by_name(old, "seed"), _by_name(new, "seed")
    changed: dict[str, str] = {}
    for name in sorted(set(om) | set(nm)):
        if name not in om:
            changed[name] = "added"
        elif name not in nm:
            changed[name] = "removed"
        else:
            o, n = om[name][1], nm[name][1]
            if _norm(o.get("compiled_code") or o.get("compiled_sql")) != _norm(n.get("compiled_code") or n.get("compiled_sql")):
                changed[name] = "edited"
            elif any(f.model == name for f in rep.findings):
                changed[name] = "config_or_columns"
    for name in sorted(set(os_) & set(ns)):
        a, b = (os_[name][1].get("checksum") or {}).get("checksum"), (ns[name][1].get("checksum") or {}).get("checksum")
        if a and b and a != b:
            changed[name] = "seed_changed"
            rep.findings.append(Finding(name, "seed_changed", MEDIUM, "seed file contents changed: every model reading it gets different data"))
    for name in sorted(set(os_) ^ set(ns)):
        changed[name] = "seed_added" if name in ns else "seed_removed"
    rep.changes = [{"model": m, "change": c} for m, c in changed.items()]

    # Downstream reach, read from the new graph (and the old graph for what was removed).
    for name, kind in changed.items():
        if kind in ("removed", "seed_removed"):
            src, uid = old, (om.get(name) or os_.get(name))[0]
        else:
            src, uid = new, (nm.get(name) or ns.get(name))[0]
        down = _downstream(src, uid)
        if down:
            rep.affected[name] = down
            if kind in ("removed", "seed_removed") and not any(f.model == name and f.kind == "model_removed" for f in rep.findings):
                rep.findings.append(Finding(name, "model_removed", HIGH, "no longer exists; anything reading it breaks"))
    for f in list(rep.findings):
        if f.kind == "model_removed" and rep.affected.get(f.model):
            rep.findings.append(Finding(f.model, "removed_model_has_readers", HIGH,
                                        "still read by " + ", ".join(rep.affected[f.model]) + " in the old project"))

    # Column removed or renamed: who still reads it in the new project?
    for f in list(rep.findings):
        if f.kind != "column_removed" or f.model not in nm:
            continue
        col = f.detail.split()[2]
        uid, up = nm[f.model]
        for r in sorted((_readers(new).get(uid) or ())):
            node = new["nodes"][r]
            hit = _reads_column(node, up, col)
            if hit:
                rep.findings.append(Finding(node["name"], "reads_removed_column", HIGH if hit == "yes" else MEDIUM,
                                            f"reads column {col}, which {f.model} no longer outputs" + ("" if hit == "yes" else " (possibly)")))

    # Renames: one column gone and one new at the same position.
    for name in sorted(set(om) & set(nm)):
        co, cn = _output_columns(om[name][1]), _output_columns(nm[name][1])
        if co and cn and len(co) == len(cn):
            gone, new_ = [c for c in co if c not in cn], [c for c in cn if c not in co]
            if len(gone) == 1 and len(new_) == 1 and co.index(gone[0]) == cn.index(new_[0]):
                rep.findings.append(Finding(name, "column_renamed", HIGH,
                                            f"column {gone[0]} looks renamed to {new_[0]} (same position); readers of the old name break"))

    # Contracts.
    for name in sorted(set(om) & set(nm)):
        eo = bool(((om[name][1].get("config") or {}).get("contract") or {}).get("enforced"))
        en = bool(((nm[name][1].get("config") or {}).get("contract") or {}).get("enforced"))
        if eo != en:
            rep.findings.append(Finding(name, "contract_changed", MEDIUM, f"model contract enforced {eo} -> {en}: builds now {'fail on' if en else 'ignore'} column and type mismatches"))

    # Not compared / not checked.
    if compared is not None:
        every = {m for ds in rep.affected.values() for m in ds} | {m for m, c in changed.items() if c in ("edited",)}
        rep.not_compared = sorted(every - set(compared))
    unknown = sorted(n for n, (_, node) in nm.items() if _output_columns(node) is None and n in {m for ds in rep.affected.values() for m in ds} | set(changed))
    py = sorted(n for n, (_, node) in nm.items() if node.get("language", "sql") != "sql")
    if unknown:
        rep.not_checked.append("columns not known (select * and no declared columns), so column changes cannot be seen in: " + ", ".join(unknown))
    if py:
        rep.not_checked.append("Python models are not read, only their dependencies: " + ", ".join(py))
    rep.not_checked += ["dbt tests, documentation, exposures, grants and hooks",
                        "how the warehouse treats a new materialization or type (only the declared change is reported)",
                        "who queries the changed relations outside dbt (dashboards, other tools)"]
    return rep


def render(rep: PipelineReport) -> str:
    head = {"different": "fixwitness pipeline-diff: schema, config or reach changed",
            "equivalent": "fixwitness pipeline-diff: no schema or config problem found"}[rep.verdict]
    lines = [head]
    if rep.changes:
        lines.append("changed: " + ", ".join(f"{c['model']} ({c['change']})" for c in rep.changes))
    for m, ds in rep.affected.items():
        lines.append(f"  {m} reaches: {', '.join(ds)}")
    for f in rep.findings:
        lines.append(f"  [{f.severity}] {f.model}: {f.kind} - {f.detail}")
    if rep.not_compared:
        lines.append("affected but not compared by the data run: " + ", ".join(rep.not_compared))
    lines.append("not checked:")
    lines += [f"  - {n}" for n in rep.not_checked]
    return "\n".join(lines)


def markdown(d: dict) -> list[str]:
    """Lines for the proof report from PipelineReport.to_dict(): empty when nothing changed around the queries."""
    if not (d.get("findings") or d.get("not_compared")):
        return []
    lines = ["**Schema and config changes (read from the manifests, no data):**", ""]
    for f in d["findings"]:
        lines.append(f"- [{f['severity']}] `{f['model']}`: {f['kind'].replace('_', ' ')} - {f['detail']}")
    for m, ds in (d.get("affected") or {}).items():
        lines.append(f"- `{m}` reaches: {', '.join(f'`{x}`' for x in ds)}")
    if d.get("not_compared"):
        lines.append("- affected but not compared by the data run: " + ", ".join(f"`{x}`" for x in d["not_compared"]))
    lines += ["", "_Not checked: " + "; ".join(d["not_checked"]) + "._", ""]
    return lines
