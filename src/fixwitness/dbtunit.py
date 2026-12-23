"""dbtunit: turn a DIFFERS counterexample into a ready-to-commit dbt unit test (dbt 1.8+ `unit_tests:` YAML).

The test gives the counterexample's input rows and expects the OLD model's output on them, so it passes on the old
model and fails on the edit that changed the result. Commit it next to the model to keep the old behaviour pinned;
if the change was intended, update or delete the `expect` rows.

Every fixture value is written as a quoted string and NULL as `null`: dbt casts each value to the column's type, so no
type is guessed here (checked on dbt-core 1.12.8 with dbt-duckdb 1.12.0). Every direct parent of the model gets a
`given` (dbt stops otherwise); a parent the counterexample does not need gets `rows: []`. dbt needs the parents' columns,
so build them first (`dbt run --select +MODEL --empty`) before `dbt test --select test_type:unit`.

No dependency: the YAML is written by hand (JSON-style quoted scalars, which every YAML reader accepts).
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

_SAFE = re.compile(r"[^A-Za-z0-9_]+")


def read_csv(text: str) -> tuple[list[str], list[dict]]:
    """(columns, rows) from a fixwitness CSV: a bare empty field is NULL (None), a quoted "" is the empty string."""
    lines = _split_records(text)
    if not lines:
        return [], []
    cols = [c if c is not None else "" for c in _fields(lines[0])]
    rows = []
    for ln in lines[1:]:
        vals = _fields(ln)
        vals += [None] * (len(cols) - len(vals))
        rows.append(dict(zip(cols, vals)))
    return cols, rows


def _split_records(text: str) -> list[str]:
    """Records of a CSV text, keeping quoted newlines inside their field."""
    out, cur, quoted = [], [], False
    for ch in text:
        if ch == '"':
            quoted = not quoted
        if ch == "\n" and not quoted:
            out.append("".join(cur).rstrip("\r"))
            cur = []
        else:
            cur.append(ch)
    if cur:
        out.append("".join(cur).rstrip("\r"))
    return out


def _fields(line: str) -> list[str | None]:
    """One CSV record: a field that was quoted is a string (maybe empty); an unquoted empty field is None."""
    out: list[str | None] = []
    i, n = 0, len(line)
    while True:
        if i < n and line[i] == '"':
            i += 1
            buf = []
            while i < n:
                if line[i] == '"':
                    if i + 1 < n and line[i + 1] == '"':
                        buf.append('"')
                        i += 2
                        continue
                    i += 1
                    break
                buf.append(line[i])
                i += 1
            j = line.find(",", i)
            out.append("".join(buf) + (line[i:j] if j >= 0 else line[i:]))
        else:
            j = line.find(",", i)
            raw = line[i:j] if j >= 0 else line[i:]
            out.append(raw if raw != "" else None)
        if j < 0:
            return out
        i = j + 1


def dbt_inputs(manifest: dict, model: str) -> dict[str, str]:
    """{lower relation name: dbt input} for each direct parent of `model`: "ref('x')" for models, seeds and snapshots,
    "source('s', 't')" for sources. {} when the model is not in the manifest."""
    nodes = manifest.get("nodes") or {}
    sources = manifest.get("sources") or {}
    project = (manifest.get("metadata") or {}).get("project_name")
    cands = [n for n in nodes.values() if isinstance(n, dict) and n.get("resource_type") == "model" and n.get("name") == model]
    if not cands:
        return {}
    node = next((n for n in cands if n.get("package_name") == project), cands[0])
    out: dict[str, str] = {}
    for uid in (node.get("depends_on") or {}).get("nodes") or []:
        if uid in sources:
            s = sources[uid]
            key = _relation_key(s, s.get("identifier") or s.get("name"))
            out[key] = f"source('{s.get('source_name')}', '{s.get('name')}')"
        elif uid in nodes:
            p = nodes[uid]
            if p.get("resource_type") not in ("model", "seed", "snapshot"):
                continue
            key = _relation_key(p, p.get("alias") or p.get("name"))
            out[key] = f"ref('{p.get('name')}')"
    return out


def _relation_key(node: dict, fallback: str | None) -> str:
    rel = node.get("relation_name")
    if isinstance(rel, str) and rel.strip():
        last = rel.strip().split(".")[-1].strip().strip('"`[]')
        if last:
            return last.lower()
    return str(fallback or "").lower()


def unit_test(model: str, counterexample: dict, *, inputs: dict[str, str] | None = None, why: str = "",
              name: str | None = None) -> dict:
    """{"status": "written", "name", "yaml"} or {"status": "skipped", "reason"}.

    inputs: {table name in the counterexample: dbt input} for every direct parent of the model (dbt_inputs); None means
    each counterexample table is `ref('<table>')` (a plain SQL file, no manifest)."""
    old = counterexample.get("old_result")
    reason = str(counterexample.get("why") or "")
    if not isinstance(old, str) or reason.startswith("the old query fails") or old.lower().startswith("error"):
        return {"status": "skipped", "reason": "the old model fails on these rows, so there is no old output to expect"}
    tables = counterexample.get("tables") or {}
    if inputs is None:
        mapping = {t: f"ref('{t}')" for t in tables}
    else:
        low = {k.lower(): v for k, v in inputs.items()}
        missing = [t for t in tables if t.lower() not in low]
        if missing:
            parents = ", ".join(sorted(low)) or "nothing"
            return {"status": "skipped",
                    "reason": f"{model} reads {parents} directly, but the difference was found on rows of "
                              f"{', '.join(sorted(missing))}; a dbt unit test can only give rows to direct parents"}
        mapping = {t: low[t.lower()] for t in tables}
    old_cols, old_rows = read_csv(old)
    if len(set(old_cols)) != len(old_cols):
        return {"status": "skipped", "reason": "the old output has two columns with the same name"}
    new = counterexample.get("new_result")
    if isinstance(new, str) and not new.lower().startswith("error"):
        new_cols, new_rows = read_csv(new)
        if new_cols == old_cols and _bag(old_rows) == _bag(new_rows):
            return {"status": "skipped",
                    "reason": "old and new give the same rows in another order; a dbt unit test compares rows without order"}
    given = [{"input": mapping[t], "rows": read_csv(tables[t])[1]} for t in tables]
    used = {g["input"] for g in given}
    for inp in sorted(set((inputs or {}).values()) - used):
        given.append({"input": inp, "rows": []})
    expect = {"rows": old_rows}
    digest = hashlib.sha256(json.dumps([model, given, expect], sort_keys=True).encode("utf-8")).hexdigest()[:8]
    name = name or f"fixwitness_{_SAFE.sub('_', model).strip('_') or 'model'}_{digest}"
    why = why.split(" [schema INFERRED")[0]
    desc = ("fixwitness: the edit changes this model's output on these rows"
            + (f" ({why.strip()[:240]})" if why.strip() else "")
            + ". Expected rows are the old model's output. If the change is intended, update or delete this test.")
    test = {"name": name, "description": desc, "model": model, "given": given, "expect": expect}
    return {"status": "written", "name": name, "yaml": to_yaml([test])}


def _bag(rows: list[dict]) -> list:
    return sorted(json.dumps(list(r.values())) for r in rows)


def to_yaml(tests: list[dict]) -> str:
    """The `unit_tests:` document for these tests (deterministic)."""
    q = json.dumps
    out = ["unit_tests:"]
    for t in tests:
        out.append(f"  - name: {q(t['name'])}")
        out.append(f"    description: {q(t['description'])}")
        out.append(f"    model: {q(t['model'])}")
        out.append("    given:")
        for g in t["given"]:
            out.append(f"      - input: {q(g['input'])}")
            out.extend(_rows(g["rows"], "        "))
        out.append("    expect:")
        out.extend(_rows(t["expect"]["rows"], "      "))
    return "\n".join(out) + "\n"


def _rows(rows: list[dict], pad: str) -> list[str]:
    if not rows:
        return [pad + "rows: []"]
    out = [pad + "rows:"]
    for r in rows:
        cells = ", ".join(f"{json.dumps(str(k))}: {'null' if v is None else json.dumps(str(v))}" for k, v in r.items())
        out.append(f"{pad}  - {{{cells}}}")
    return out


def _parent_rows(model: str, row: dict, record: dict, old_manifest: dict, new_manifest: dict,
                 inputs: dict[str, str]) -> tuple[dict[str, str], str | None]:
    """Counterexample tables for the direct parents of `model` that are models: each unchanged parent model is run on
    the counterexample's base-table rows (the same engine and schema the check used), and its output becomes that
    parent's given rows. Returns (extra tables {parent relation: CSV}, None) or ({}, reason it cannot be done)."""
    from fixwitness import checkedits, dbtmode, sqlequiv
    from fixwitness.dbtimpact import _load_graph
    try:
        g0, _ = _load_graph(old_manifest, None)
        g1, _ = _load_graph(new_manifest, None)
    except Exception as exc:
        return {}, f"could not read the manifests to run the parent models: {type(exc).__name__}"
    schema = record.get("schema") or {}
    dialect = (record.get("new") or {}).get("dialect") or g1.adapter
    ce_tables = row.get("input_tables") or {}
    have = {t.lower() for t in ce_tables}
    bare0 = {m: dbtmode.bare_sql(g0, m) for m in g0.models}
    bare1 = {m: dbtmode.bare_sql(g1, m) for m in g1.models}
    by_name = {}
    for key, inp in inputs.items():
        if key in have or not inp.startswith("ref("):
            continue
        name = inp[5:-2]
        if name not in g1.models:
            return {}, f"{model} reads {name}, which is not a model fixwitness can run"
        by_name[key] = name
    if not by_name:
        return {}, None
    try:
        raw = {t: read_csv(v)[1] for t, v in ce_tables.items()}
        rows = sqlequiv.coerce_sample_rows({t: r for t, r in raw.items() if t in schema}, schema)
    except Exception as exc:
        return {}, f"could not load the counterexample rows: {type(exc).__name__}: {exc}"
    out: dict[str, str] = {}
    for key, name in sorted(by_name.items()):
        if name not in g0.models:
            return {}, f"{model} reads {name}, which is new in this change"
        try:
            o = checkedits._inline(bare0[name], bare0, dialect, (name,))
            n = checkedits._inline(bare1[name], bare1, dialect, (name,))
        except ValueError as exc:
            return {}, f"could not inline {name}: {exc}"
        if " ".join(o.split()) != " ".join(n.split()):
            return {}, (f"{model} reads {name}, whose results this change also changes; the unit test of the edited model "
                        "upstream covers it")
        st, res = sqlequiv._run(n, dialect, schema, rows)
        if st != "ok":
            return {}, f"running {name} on the counterexample rows failed: {str(res)[:200]}"
        out[key] = sqlequiv._table_csv(res)
    return out, None


def from_impact(result: dict, manifest: dict | None, out_dir: str | Path, old_manifest: dict | None = None) -> list[dict]:
    """Write fixwitness_<model>.yml in out_dir for every DIFFERS model of a dbt-impact result. Each model row gets
    `unit_test` (the file) or `unit_test_skipped` (why not). Returns [{"model", "status", "path" | "reason"}].

    With old_manifest and the row's proof record (`record_path`, written by dbt-impact --out), a parent that is an
    unchanged model gets its own output on the counterexample rows as given rows, so models that read other models get
    a test too."""
    done = []
    out = Path(out_dir)
    for row in result.get("models") or []:
        if row.get("status") != "DIFFERS" or "input_tables" not in row or "old_result" not in row:
            continue
        m = row["model"]
        if manifest is None:
            res = {"status": "skipped", "reason": "no compiled manifest to name the model's dbt inputs: pass --manifest "
                                                  "(target/manifest.json from dbt compile)"}
        else:
            inputs = dbt_inputs(manifest, m)
            tables = dict(row["input_tables"])
            if old_manifest is not None and row.get("record_path") and Path(row["record_path"]).is_file():
                record = json.loads(Path(row["record_path"]).read_text(encoding="utf-8"))
                extra, why_not = _parent_rows(m, row, record, old_manifest, manifest, inputs)
                if why_not:
                    res = {"status": "skipped", "reason": why_not}
                else:
                    keep = {k.lower() for k in inputs}
                    tables = {t: v for t, v in tables.items() if t.lower() in keep}
                    tables.update(extra)
                    res = None
            else:
                res = None
            if res is None:
                ce = {"tables": tables, "old_result": row["old_result"], "new_result": row.get("new_result"),
                      "why": row.get("reason", "")}
                res = unit_test(m, ce, inputs=inputs, why=str(row.get("reason") or ""))
        if res["status"] == "written" and row.get("inputs_source") in ("inferred", "mixed"):
            res["yaml"] = ("# Column types were inferred from the SQL (no catalog.json or declared columns). If this test also\n"
                           "# fails on the old model, a real column type differs from the inferred one (e.g. 2.5 in an integer\n"
                           "# column): rerun with the catalog (dbt docs generate) to get rows that fit your real types.\n"
                           + res["yaml"])
            row["unit_test_types"] = "inferred"
        if res["status"] == "written":
            out.mkdir(parents=True, exist_ok=True)
            p = out / f"fixwitness_{_SAFE.sub('_', m).strip('_') or 'model'}.yml"
            p.write_text(res["yaml"], encoding="utf-8")
            row["unit_test"] = str(p)
            done.append({"model": m, "status": "written", "path": str(p)})
        else:
            row["unit_test_skipped"] = res["reason"]
            done.append({"model": m, "status": "skipped", "reason": res["reason"]})
    return done


def from_cli(result: dict, base_manifest: str | None, manifest: str | None, out_dir: str | Path, records=None) -> None:
    """dbt-impact --unit-tests: from_impact with the manifest files, then drop the links to proof records kept only in
    a temporary folder (records: that tempfile.TemporaryDirectory, cleaned here)."""
    def load(p):
        return json.loads(Path(p).read_text(encoding="utf-8")) if p else None
    try:
        from_impact(result, load(manifest), out_dir, old_manifest=load(base_manifest))
    finally:
        if records is not None:
            for r in result.get("models") or []:
                r.pop("record_path", None)
                r.pop("replay", None)
            records.cleanup()
