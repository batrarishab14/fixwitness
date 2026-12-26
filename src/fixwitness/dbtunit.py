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

import contextlib
import hashlib
import json
import re
from pathlib import Path

UPSTREAM = "whose results this change also changes"   # in the reason of a test not written because a parent changed too
OLD_FAILS = "the old model fails on these rows, so there is no old output to expect"
OWN_SAME = ("the difference comes from the models it reads, which this change also changes: given the same parent rows, the old "
            "and the new SQL of this model showed no difference. The unit tests of those models cover it")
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


def dbt_inputs(manifest: dict, model: str, relations: dict[str, str] | None = None) -> dict[str, str]:
    """{lower relation name: dbt input} for each direct parent of `model`: "ref('x')" for models, seeds and snapshots,
    "source('s', 't')" for sources. {} when the model is not in the manifest.
    relations: {relation name: table name} as the check names its tables (dbtmode.Graph.relations), for a model with an
    alias or a source that shares its name."""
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
            key = _relation_key(s, s.get("identifier") or s.get("name"), relations)
            out[key] = f"source('{s.get('source_name')}', '{s.get('name')}')"
        elif uid in nodes:
            p = nodes[uid]
            if p.get("resource_type") not in ("model", "seed", "snapshot"):
                continue
            key = _relation_key(p, p.get("alias") or p.get("name"), relations)
            ver = p.get("version")
            out[key] = f"ref('{p.get('name')}')" if ver is None else f"ref('{p.get('name')}', v={ver})"
    return out


def _all_inputs(manifest: dict) -> set[str]:
    """Every dbt input the project offers, written as dbt_inputs writes it."""
    ids = [u for u, n in (manifest.get("nodes") or {}).items() if n.get("resource_type") in ("model", "seed", "snapshot")]
    everything = {"resource_type": "model", "name": "", "depends_on": {"nodes": ids + list(manifest.get("sources") or {})}}
    return set(dbt_inputs({**manifest, "nodes": {**(manifest.get("nodes") or {}), "": everything}}, "").values())


def _relation_key(node: dict, fallback: str | None, relations: dict[str, str] | None = None) -> str:
    rel = node.get("relation_name")
    if relations and rel in relations:
        return relations[rel].lower()
    if isinstance(rel, str) and rel.strip():
        last = rel.strip().split(".")[-1].strip().strip('"`[]')
        if last:
            return last.lower()
    return str(fallback or "").lower()


def unit_test(model: str, counterexample: dict, *, inputs: dict[str, str] | None = None, why: str = "",
              name: str | None = None, column_types: dict[str, str] | None = None,
              overrides: dict | None = None, given_types: dict[str, dict[str, str]] | None = None,
              output_types_new: dict[str, str] | None = None, strict_types: bool = False) -> dict:
    """{"status": "written", "name", "yaml"} or {"status": "skipped", "reason"}.

    inputs: {table name in the counterexample: dbt input} for every direct parent of the model (dbt_inputs); None means
    each counterexample table is `ref('<table>')` (a plain SQL file, no manifest).
    column_types: {lower output column: SQL type} of the old output (and of columns the edit adds), needed only when the
    edit adds columns and changes nothing else: the expected output is then written as SQL, the one form in which dbt compares every column.
    overrides: {macro call: its text} for `overrides: macros:` (see dbtoverrides).
    given_types: {table: {lower column: SQL type}}: write the given rows as SQL with these types. Rows written as values
    are cast by dbt to the types of the table in the warehouse, which must then exist, have those columns, and hold types
    the rows fit; rows written as SQL depend on none of that.
    output_types_new: the same for the new output; strict_types: the engine refuses to compare two types (Postgres), so a
    column that only changed its type can be noticed."""
    old = counterexample.get("old_result")
    reason = str(counterexample.get("why") or "")
    if not isinstance(old, str) or reason.startswith("the old query fails") or old.lower().startswith("error"):
        return {"status": "skipped", "reason": OLD_FAILS}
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
    if len({c.lower() for c in old_cols}) != len(old_cols):
        return {"status": "skipped", "reason": "the old output has two columns with the same name"}
    new = counterexample.get("new_result")
    added: list[str] = []
    expect: dict = {"rows": old_rows}
    retyped_note = ""
    if isinstance(new, str) and not new.lower().startswith("error") and not reason.startswith("the new query fails"):
        new_cols, new_rows = read_csv(new)
        low_old, low_new = {c.lower(): c for c in old_cols}, {c.lower(): c for c in new_cols}
        if set(low_old) <= set(low_new) and _bag(old_rows, low_old) == _bag(new_rows, low_old):
            added = [c for c in new_cols if c.lower() not in low_old]
            old_types, new_types = column_types or {}, output_types_new or {}
            retyped = [c for c in low_old if c in old_types and new_types.get(c, old_types[c]) != old_types[c]]
            if not added and retyped:
                what = ", ".join(f"{low_old[c]} ({old_types[c]} to {new_types[c]})" for c in retyped)
                typed = _expect_sql(old_cols, old_rows, [], [], column_types) if strict_types else None
                if typed is None:
                    return {"status": "skipped", "reason": f"the edit changes only the type of {what}; the values read the same, "
                                                           "and a dbt unit test compares values as text"}
                expect = {"format": "sql", "rows": typed}
                retyped_note = f". The edit changes the type of {what}: dbt stops there with a type error"
            elif not added:
                return {"status": "skipped",
                        "reason": "old and new give the same rows in another order; a dbt unit test compares rows without order"}
        if set(low_old) - set(low_new) and not old_rows:
            return {"status": "skipped", "reason": "the edit removes " + ", ".join(sorted(set(low_old) - set(low_new)))
                                                   + ", and no generated input gives an output row; a dbt unit test sees columns "
                                                   "through rows only"}
    if added:   # dbt compares only the columns named in `expect` rows, so a test on rows alone would pass on the edit
        sql = _expect_sql(old_cols, old_rows, added, new_rows, column_types)
        if sql is None:
            return {"status": "skipped", "reason": "the edit only adds " + ", ".join(added) + ", and the column types needed "
                                                   "for a dbt unit test that notices added columns could not be read"}
        expect = {"format": "sql", "rows": sql}
    given = []
    for t in tables:
        cols, rows = read_csv(tables[t])
        types = (given_types or {}).get(t) or {}
        if cols and all(c.lower() in types for c in cols):
            given.append({"input": mapping[t], "format": "sql", "rows": _no_jinja(_select_rows(cols, rows, types))})
        else:
            given.append({"input": mapping[t], "rows": rows})
    used = {g["input"] for g in given}
    for inp in sorted(set((inputs or {}).values()) - used):   # a parent the compiled SQL never reads
        given.append({"input": inp, "format": "sql", "rows": "select 1 as not_read where 1 = 0"} if given_types
                     else {"input": inp, "rows": []})
    digest = hashlib.sha256(json.dumps([model, given, expect], sort_keys=True).encode("utf-8")).hexdigest()[:8]
    name = name or f"fixwitness_{(_SAFE.sub('_', model).strip('_') or 'model')[:43]}_{digest}"   # Postgres names end at 63
    why = why.split(" [schema INFERRED")[0]
    desc = ("fixwitness: the edit changes this model's output on these rows"
            + (f" ({why.strip()[:240]})" if why.strip() else "")
            + (f". The edit adds {', '.join(added)}, which the old model does not have" if added else "")
            + retyped_note
            + ". Expected rows are the old model's output. If the change is intended, update or delete this test.")
    test = {"name": name, "description": desc, "model": model, "given": given, "expect": expect}
    if overrides:
        test["overrides"] = overrides
    return {"status": "written", "name": name, "yaml": to_yaml([test])}


def _no_jinja(sql: str) -> str:
    """dbt renders the SQL of a given input as a template: keep braces in a value as they are."""
    return "{% raw %}" + sql + "{% endraw %}" if any(x in sql for x in ("{{", "{%", "{#")) else sql


def _bag(rows: list[dict], cols=None) -> list:
    """The rows as a sorted bag, over `cols` (lower-case names), in name order: column order is not a difference."""
    low = [{k.lower(): v for k, v in r.items()} for r in rows]
    return sorted(json.dumps([r[c] for c in sorted(cols if cols is not None else r)]) for r in low)


def _expect_sql(old_cols: list[str], old_rows: list[dict], added: list[str], new_rows: list[dict],
                types: dict[str, str] | None) -> str | None:
    """The old output as a SELECT with every column cast to its type. With `format: sql` dbt compares every column the
    model has now. An added column that holds a value on these rows is expected to be NULL, so the test fails on that
    value; if none does, the added columns are left out and dbt stops on the unknown column. The old model has none of
    them, and dbt then never looks at them. None when a type is unknown."""
    types = types or {}
    if any(c.lower() not in types for c in old_cols):
        return None
    full = [c for c in added if c.lower() in types]
    if len(full) < len(added) or not any(r.get(c) is not None for r in new_rows for c in added):
        full = []

    cols = old_cols + full
    return _select_rows(cols, [{**dict.fromkeys(full), **r} for r in old_rows], types)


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
            out.extend(_fixture(g, "        "))
        out.append("    expect:")
        out.extend(_fixture(t["expect"], "      "))
        if t.get("overrides"):
            out.append("    overrides:")
            out.append("      macros:")
            out.extend(f"        {q(k)}: {q(v)}" for k, v in t["overrides"].items())
    return "\n".join(out) + "\n"


def _fixture(f: dict, pad: str) -> list[str]:
    """The rows of one fixture: as values, or as SQL in a block scalar when YAML can hold it as written."""
    if f.get("format") != "sql":
        return _rows(f["rows"], pad)
    lines = f["rows"].split("\n")
    if any(not ln.strip() or ln != ln.rstrip() or not ln.isprintable() for ln in lines) or lines[0].startswith(" "):
        return [pad + "format: sql", pad + "rows: " + json.dumps(f["rows"])]
    return [pad + "format: sql", pad + "rows: |-", *(pad + "  " + ln for ln in lines)]


def _rows(rows: list[dict], pad: str) -> list[str]:
    if not rows:
        return [pad + "rows: []"]
    out = [pad + "rows:"]
    for r in rows:
        cells = ", ".join(f"{json.dumps(str(k))}: {'null' if v is None else json.dumps(str(v))}" for k, v in r.items())
        out.append(f"{pad}  - {{{cells}}}")
    return out


def _parent_rows(model: str, row: dict, record: dict, old_manifest: dict, new_manifest: dict,
                 inputs: dict[str, str], on_its_own: bool = False) -> tuple[dict[str, str], dict[str, dict[str, str]], str | None]:
    """Counterexample tables for the direct parents of `model` that are models: each unchanged parent model is run on
    the counterexample's base-table rows (the same engine and schema the check used), and its output becomes that
    parent's given rows. A parent that is new in the change is run as the change has it. A seed or source the
    counterexample does not hold is one the SQL never reads, so it gets no rows.
    An ephemeral parent has no table: dbt puts its SQL in the model, so the check only knows the tables behind it, and its
    rows are made from those. on_its_own: the model was checked on its own, so only ephemeral parents are missing.
    Returns (extra tables {parent relation: CSV}, their column types, None) or ({}, {}, reason it cannot be done)."""
    from fixwitness import checkedits, dbtmode, sqlequiv
    from fixwitness.dbtimpact import _load_graph
    try:
        g0, _ = _load_graph(old_manifest, None)
        g1, _ = _load_graph(new_manifest, None)
    except Exception as exc:
        return {}, {}, f"could not read the manifests to run the parent models: {type(exc).__name__}"
    schema = record.get("schema") or {}
    dialect = (record.get("new") or {}).get("dialect") or g1.adapter
    ce_tables = row.get("input_tables") or {}
    have = {t.lower() for t in ce_tables}
    bare0 = {m: dbtmode.bare_sql(g0, m) for m in g0.models}
    bare1 = {m: dbtmode.bare_sql(g1, m) for m in g1.models}
    inlined0, inlined1 = _ephemeral_sql(old_manifest, g0), _ephemeral_sql(new_manifest, g1)
    by_name = {}
    for key, inp in inputs.items():
        if key in have or not inp.startswith("ref("):
            continue
        name = re.match(r"ref\('([^']+)'", inp).group(1)
        if name in inlined0 or name in inlined1 or not on_its_own and (name in g1.models or name in g0.models):
            by_name[key] = name
    if not by_name:
        return {}, {}, None
    try:
        raw = {t: read_csv(v)[1] for t, v in ce_tables.items()}
        rows = sqlequiv.coerce_sample_rows({t: r for t, r in raw.items() if t in schema}, schema)
    except Exception as exc:
        return {}, {}, f"could not load the counterexample rows: {type(exc).__name__}: {exc}"
    out: dict[str, str] = {}
    types: dict[str, dict[str, str]] = {}
    for key, name in sorted(by_name.items()):
        try:
            n, o = (None if name not in own and name not in bare
                    else (own.get(name) or bare[name]) if on_its_own
                    else checkedits._inline(own.get(name) or bare[name], bare, dialect, (name,))
                    for own, bare in ((inlined1, bare1), (inlined0, bare0)))
            o = o if o is not None else n
            n = n if n is not None else o   # a parent the change removed: only the old model reads it
        except ValueError as exc:
            return {}, {}, f"could not inline {name}: {exc}"
        if " ".join(o.split()) != " ".join(n.split()):
            return {}, {}, (f"{model} reads {name}, {UPSTREAM}; the unit test of the edited model upstream covers it")
        st, res = sqlequiv._run(n, dialect, schema, rows)
        if st != "ok":
            return {}, {}, f"running {name} on the counterexample rows failed: {str(res)[:200]}"
        out[key] = sqlequiv._table_csv(res)
        types[key] = _typeof(n, dialect, schema, rows, list(res.columns))
    return out, types, None


def parent_catalogs(row: dict, old_manifest: dict, new_manifest: dict) -> tuple[dict, dict]:
    """The column types of the model's direct parent models, old and new, in the shape of a dbt catalog.json's `nodes`:
    each parent is run on the row's counterexample and the engine is asked for its types. Used to check the model on its
    own: without them the types of its parents' columns are guessed from its SQL alone. ({}, {}) when they cannot be told."""
    from fixwitness import checkedits, dbtmode, sqlequiv
    from fixwitness.dbtimpact import _load_graph
    out: tuple[dict, dict] = ({}, {})
    if not row.get("record_path") or not Path(row["record_path"]).is_file():
        return out
    record = json.loads(Path(row["record_path"]).read_text(encoding="utf-8"))
    schema = record.get("schema") or {}
    dialect = (record.get("new") or {}).get("dialect")
    if not _native(dialect):
        return out
    for cat, manifest in zip(out, (old_manifest, new_manifest)):
        try:
            g = _load_graph(manifest, None)[0]
            bare = {m: dbtmode.bare_sql(g, m) for m in g.models}
            rows = sqlequiv.coerce_sample_rows({t: read_csv(v)[1] for t, v in row["input_tables"].items() if t in schema}, schema)
            uids = {n["name"]: u for u, n in manifest["nodes"].items() if n.get("resource_type") == "model"}
        except Exception:
            continue
        for name in sorted(g.depends.get(row["model"], ())):
            try:
                sql = checkedits._inline(bare[name], bare, dialect, (name,))
                st, res = sqlequiv._run(sql, dialect, schema, rows)
                types = _typeof(sql, dialect, schema, rows, list(res.columns)) if st == "ok" else {}
            except Exception:   # the counterexample need not hold every table this parent reads
                continue
            if types:
                cat[uids[name]] = {"columns": {c: {"name": c, "type": t} for c, t in types.items()}}
    return out


def _ephemeral_sql(manifest: dict, g) -> dict[str, str]:
    """{name: compiled SQL with bare table names} of the ephemeral models."""
    out = {}
    for n in (manifest.get("nodes") or {}).values():
        code = n.get("compiled_code") or n.get("compiled_sql")
        if n.get("resource_type") == "model" and code and (n.get("config") or {}).get("materialized") == "ephemeral":
            for rel in sorted(g.relations, key=len, reverse=True):
                code = code.replace(rel, _quoted(g.relations[rel]))
            out[n["name"]] = code
    return out


def _native(dialect: str | None) -> bool:
    """True when the check ran on the project's own engine, so its type names can go in the test."""
    from fixwitness import pgrun
    return pgrun.active(dialect) or (dialect or "duckdb") == "duckdb"


def _typeof(sql: str, dialect: str | None, schema: dict, rows: dict, cols: list[str]) -> dict[str, str]:
    """{lower column: SQL type} of a query's output, asked from the engine; {} when it cannot be told."""
    from fixwitness import pgrun, sqlequiv
    if not _native(dialect) or not cols:
        return {}
    typeof = "cast(pg_typeof(fw_q.{0}) as text)" if pgrun.active(dialect) else "typeof(fw_q.{0})"
    picked = ", ".join(typeof.format(_quoted(c)) + f" as t{i}" for i, c in enumerate(cols))
    st, res = sqlequiv._run(f"select {picked} from (select 1 as fw_one) as fw_o left join (\n{sql.strip().rstrip(';')}\n) as fw_q "
                            "on true limit 1", dialect, schema, rows)
    if st != "ok" or not res.rows:
        return {}
    return {c.lower(): "INTEGER" if str(t) == '"NULL"' else "text" if str(t) == "unknown" else str(t) for c, t in zip(cols, res.rows[0])}


def _quoted(c: str) -> str:
    return '"' + c.replace('"', '""') + '"'


def _table_types(record: dict) -> dict[str, dict[str, str]]:
    """{table: {lower column: SQL type}} the check loaded its rows with; {} when they are not the project's own types."""
    from fixwitness import pgrun
    from fixwitness.sql import _column_type
    dialect = (record.get("new") or {}).get("dialect")
    if not _native(dialect):
        return {}
    pg = pgrun.active(dialect)
    out = {}
    for t, cols in (record.get("schema") or {}).items():
        out[t] = {c.lower(): (pgrun.column_type(t, c, k) if pg else k[len("nested:"):] if k.startswith("nested:")
                              else _column_type(k, "duckdb")) for c, k in cols.items()}
    return out


def _select_rows(cols: list[str], rows: list[dict], types: dict[str, str]) -> str:
    """Rows as a SELECT with every value cast to its type."""
    def cell(v: str | None, c: str) -> str:
        return f"cast({'null' if v is None else chr(39) + v.replace(chr(39), chr(39) * 2) + chr(39)} as {types[c.lower()]}) as {_quoted(c)}"
    if not rows:
        return "select " + ", ".join(cell(None, c) for c in cols) + " where 1 = 0"
    return "\nunion all\n".join("select " + ", ".join(cell(r[c], c) for c in cols) for r in rows)


def _output_types(record: dict, row: dict) -> tuple[dict[str, str], dict[str, str]]:
    """{lower output column: SQL type} of the old and of the new query on the counterexample rows; {} when unknown."""
    from fixwitness import sqlequiv
    schema = record.get("schema") or {}
    out = []
    try:
        raw = {t: read_csv(v)[1] for t, v in (row.get("input_tables") or {}).items()}
        rows = sqlequiv.coerce_sample_rows({t: r for t, r in raw.items() if t in schema}, schema)
        for side, result in (("old", "old_result"), ("new", "new_result")):
            d = record[side].get("dialect")
            out.append(_typeof(sqlequiv.sanitize_refs(record[side]["sql"], schema, d), d, schema, rows, read_csv(row[result])[0]))
    except Exception:
        return {}, {}
    return out[0], out[1]


def from_impact(result: dict, manifest: dict | None, out_dir: str | Path, old_manifest: dict | None = None,
                engine=None, recheck=None) -> list[dict]:
    """Write fixwitness_<model>.yml in out_dir for every DIFFERS model of a dbt-impact result. Each model row gets
    `unit_test` (the file) or `unit_test_skipped` (why not). Returns [{"model", "status", "path" | "reason"}].

    With old_manifest and the row's proof record (`record_path`, written by dbt-impact --out), a parent that is an
    unchanged model gets its own output on the counterexample rows as given rows, so models that read other models get
    a test too. A model checked on its own (`dbt-impact --local`) already has its parents' rows in the counterexample.
    engine: a context manager factory that puts the check's Postgres server back in use (dbtimpact.postgres_engine); the
    parents of a model checked on Postgres run there too.
    recheck: recheck(old manifest, new manifest, model) checks that one model on its own and returns its row; needed for a
    model whose edit is in the text of a macro that a unit test cannot run (see dbtoverrides)."""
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
            with (engine() if engine and row.get("engine") == "postgres" else contextlib.nullcontext()):
                res = _one_test(m, row, manifest, old_manifest, recheck)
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
            row.pop("unit_test_skipped", None)
            done.append({"model": m, "status": "written", "path": str(p)})
        else:
            row["unit_test_skipped"] = res["reason"]
            if res.get("upstream"):
                row["difference_from"] = "upstream"
            done.append({"model": m, "status": "skipped", "reason": res["reason"]})
    return done


def _relations(manifest: dict) -> dict[str, str]:
    from fixwitness.dbtimpact import _load_graph
    try:
        return _load_graph(manifest, None)[0].relations
    except Exception:
        return {}


def _node(manifest: dict | None, model: str) -> dict | None:
    """The manifest node of the model called `model` (the root project's own when a package has one too)."""
    if manifest is None:
        return None
    project = (manifest.get("metadata") or {}).get("project_name")
    nodes = [n for n in (manifest.get("nodes") or {}).values()
             if isinstance(n, dict) and n.get("resource_type") == "model" and n.get("name") == model]
    return next((n for n in nodes if n.get("package_name") == project), nodes[0] if nodes else None)


def _with_sql(manifest: dict, node: dict, sql: str) -> dict:
    """The manifest with this one node's compiled SQL replaced."""
    uid = next(u for u, n in manifest["nodes"].items() if n is node)
    return {**manifest, "nodes": {**manifest["nodes"], uid: {**node, "compiled_code": sql}}}


def _one_test(m: str, row: dict, manifest: dict, old_manifest: dict | None, recheck=None) -> dict:
    """unit_test() for one DIFFERS row of a dbt-impact result."""
    from fixwitness import dbtoverrides
    inputs = dbt_inputs(manifest, m, _relations(manifest))
    if old_manifest is not None:   # a parent only the old model reads is needed too, or the test cannot run on the old model
        was = dbt_inputs(old_manifest, m, _relations(old_manifest))
        still = _all_inputs(manifest)
        gone = sorted(set(was.values()) - set(inputs.values()) - still)
        if gone:
            return {"status": "skipped", "reason": f"the old {m} reads {', '.join(gone)}, which this change deletes from the project, "
                                                   "so no dbt unit test can run on both the old and the new model"}
        inputs = {**was, **inputs}
    if (manifest.get("metadata") or {}).get("adapter_type") in ("postgres", "redshift"):
        long = [i for i in inputs.values() if len(_cte_name(i)) > 63]
        if long:
            return {"status": "skipped", "reason": f"{m} reads {long[0]}: dbt cannot run a unit test there, because the name it "
                                                   "gives the test rows is longer than the 63 characters Postgres allows"}
    n0, n1 = _node(old_manifest, m), _node(manifest, m)
    overrides: dict = {}
    if any("flags.WHICH" in (n.get("raw_code") or "") for n in (n0, n1) if n):
        return {"status": "skipped", "reason": f"{m} branches on the dbt command (flags.WHICH): under `dbt test` it renders "
                                               "differently from `dbt run`, so a unit test would not test what runs"}
    if n0 and n1:
        incremental = _incremental(n0, n1, m, inputs)
        if isinstance(incremental, str):
            return {"status": "skipped", "reason": incremental}
        overrides.update(incremental)
        relations = {n["relation_name"] for mf in (old_manifest, manifest) for s in ("nodes", "sources")
                     for n in (mf.get(s) or {}).values() if n.get("relation_name")}
        try:
            plans = dbtoverrides.plans(n0, n1, old_manifest, manifest, relations, overrides.get(dbtoverrides.INCREMENTAL))
        except dbtoverrides.CannotPlan as exc:
            return {"status": "skipped", "reason": f"{m} uses a macro that asks the warehouse for its columns or rows, which a "
                                                   f"dbt unit test cannot do: {exc}"}
        if plans and plans[0].changed:
            return _test_under_plans(m, row, plans, n0, n1, old_manifest, manifest, inputs, overrides, recheck)
        if plans:
            overrides.update(plans[0].macros)
    res = _test_from_row(m, row, manifest, old_manifest, inputs, overrides)
    on_its_own = row.get("mode") == "local" or row.get("checked") == "direct"
    if UPSTREAM in res.get("reason", "") and on_its_own and recheck is not None and n0 and n1:
        return _with_ephemeral_as_tables(m, row, n0, n1, old_manifest, manifest, inputs, overrides, recheck) or res
    return res


_CTE = "__dbt__cte__"


def _cte_name(inp: str) -> str:
    """The name dbt gives a given input inside the test's SQL."""
    return _CTE + "__".join(re.findall(r"'([^']*)'", inp))


def no_own_difference(row: dict) -> bool:
    """The model checked on its own showed no difference: the same, or none on the generated inputs. (The model's answer
    stays "different": this only says where the difference shown comes from.)"""
    return row.get("status") == "SAME" or str(row.get("reason") or "").startswith("no difference on ")


def _with_ephemeral_as_tables(m: str, row: dict, n0: dict, n1: dict, old_manifest: dict, manifest: dict, inputs: dict[str, str],
                              overrides: dict, recheck) -> dict | None:
    """An ephemeral parent that the change also edits: dbt wrote its SQL into the model, so even the model on its own
    carries the parent's difference. Take that SQL out, check the model with the parent as a table of its own, and give
    the test rows for the parent. None when the SQL cannot be split."""
    import sqlglot
    from sqlglot import exp
    dialect = (manifest.get("metadata") or {}).get("adapter_type") or "duckdb"
    sides = []
    for n in (n0, n1):
        try:
            tree = sqlglot.parse_one(n.get("compiled_code") or n.get("compiled_sql") or "", read=dialect)
        except Exception:
            return None
        w = tree.args.get("with_") or tree.args.get("with")
        for cte in list(w.expressions) if w is not None else []:
            if cte.alias.lower().startswith(_CTE):
                cte.pop()
        if w is not None and not w.expressions:
            w.pop()
        sides.append((tree.sql(dialect=dialect), {t.name.lower() for t in tree.find_all(exp.Table) if t.name.lower().startswith(_CTE)}))
    read = sides[0][1] | sides[1][1]
    direct = {}
    for key, inp in inputs.items():
        name = re.match(r"ref\('([^']+)'", inp)
        cte = _CTE + (name.group(1).lower() if name else "")
        direct[cte if cte in read else key] = inp
    if not read or not read <= set(direct):
        return None
    types = _ephemeral_types(row, old_manifest, manifest)
    again = recheck(*(_with_tables(_with_sql(mf, n, sql), {t: types.get(t[len(_CTE):], {}) for t in read})
                      for mf, n, (sql, _) in ((old_manifest, n0, sides[0]), (manifest, n1, sides[1]))), m)
    if no_own_difference(again):
        return {"status": "skipped", "reason": OWN_SAME, "upstream": True}
    if again.get("status") != "DIFFERS" or "input_tables" not in again:
        return None
    return _test_from_row(m, again, manifest, old_manifest, direct, overrides)


def _with_tables(manifest: dict, tables: dict[str, dict[str, str]]) -> dict:
    """The manifest with these tables ({name: {column: type}}) added as sources, so the check knows their types."""
    extra = {f"source.fixwitness.{t}": {"resource_type": "source", "source_name": "fixwitness", "name": t, "identifier": t,
                                        "relation_name": _quoted(t), "columns": {c: {"name": c, "data_type": ty} for c, ty in cols.items()}}
             for t, cols in tables.items()}
    return {**manifest, "sources": {**(manifest.get("sources") or {}), **extra}}


def _ephemeral_types(row: dict, old_manifest: dict, manifest: dict) -> dict[str, dict[str, str]]:
    """{ephemeral model: {column: type}} on the row's counterexample, the new version's types last."""
    from fixwitness import sqlequiv
    from fixwitness.dbtimpact import _load_graph
    if not row.get("record_path") or not Path(row["record_path"]).is_file():
        return {}
    record = json.loads(Path(row["record_path"]).read_text(encoding="utf-8"))
    schema, dialect = record.get("schema") or {}, (record.get("new") or {}).get("dialect")
    out: dict[str, dict[str, str]] = {}
    try:
        rows = sqlequiv.coerce_sample_rows({t: read_csv(v)[1] for t, v in row["input_tables"].items() if t in schema}, schema)
        for mf in (old_manifest, manifest):
            for name, sql in _ephemeral_sql(mf, _load_graph(mf, None)[0]).items():
                st, res = sqlequiv._run(sql, dialect, schema, rows)
                if st == "ok":
                    out.setdefault(name.lower(), {}).update(_typeof(sql, dialect, schema, rows, list(res.columns)))
    except Exception:
        pass
    return out


def _incremental(n0: dict, n1: dict, m: str, inputs: dict[str, str]) -> dict | str:
    """The `is_incremental` override for a model that calls it, matching the branch dbt compiled: the incremental one reads
    the model's own table, which becomes the input `this` (added to `inputs`). A reason (str) when old and new took
    different branches."""
    raws = [n.get("raw_code") or n.get("raw_sql") or "" for n in (n0, n1)]
    if not any("is_incremental" in r for r in raws):
        return {}
    own = [bool(n.get("relation_name")) and n["relation_name"] in (n.get("compiled_code") or n.get("compiled_sql") or "")
           for n in (n0, n1)]
    used = {o for o, r in zip(own, raws) if "is_incremental" in r}
    if len(used) > 1:
        return f"{m} was compiled as an incremental run on one side and as a full build on the other"
    if any(own):
        inputs[m.lower()] = "this"
    return {"is_incremental": used.pop()}


def _why(row: dict) -> str:
    """The row's reason without the note that the model was checked on its own."""
    return re.sub(r"^checked on the rows of the tables it reads directly \([^)]*\): ", "", str(row.get("reason") or ""))


def _old_fails(row: dict) -> bool:
    why = _why(row)
    return str(row["old_result"]).lower().startswith("error") or why.startswith("the old query fails")


def _better_rows(record: dict, row: dict) -> dict:
    """The check stops at the first input on which old and new differ. For two kinds of difference a dbt unit test needs
    another one, so look on: an edit that adds or removes columns differs on empty tables already, but a test sees columns
    through output rows only (and a value in an added column); and when the old query fails, there is no output to expect,
    so an input on which it runs is needed. Returns the row with such an input, made small, or as it was."""
    from fixwitness import sqlequiv
    from fixwitness.equiv.sql_adapter import time_budget
    old_fails = _old_fails(row)
    if str(row.get("new_result")).lower().startswith("error"):
        return row
    added: set[str] = set()
    removed: set[str] = set()
    if not old_fails:
        (old_cols, old_rows), (new_cols, new_rows) = read_csv(row["old_result"]), read_csv(row["new_result"])
        added = {c.lower() for c in new_cols} - {c.lower() for c in old_cols}
        removed = {c.lower() for c in old_cols} - {c.lower() for c in new_cols}
        if (not removed or old_rows) and (removed or not added
                                          or any(r[c] is not None for r in new_rows for c in r if c.lower() in added)):
            return row
    schema = record["schema"]
    sides = [(sqlequiv.sanitize_refs(record[x]["sql"], schema, record[x].get("dialect")), record[x].get("dialect")) for x in ("old", "new")]
    texts, d = [q for q, _ in sides], sides[1][1]

    def results(tables):
        got = [sqlequiv._run(sql, dialect, schema, tables) for sql, dialect in sides]
        if got[0][0] != "ok":
            return None
        if old_fails:
            return got if sqlequiv.compare(got[0], got[1], False, columns_by_name=True) else None
        if got[1][0] != "ok" or removed and not got[0][1].rows:
            return None
        at = [i for i, c in enumerate(got[1][1].columns) if c.lower() in added]
        return got if removed or any(r[i] is not None for r in got[1][1].rows for i in at) else None

    try:
        with time_budget(90):
            inputs = sqlequiv.generate_inputs(
                schema, record.get("seed") or 1337, 300, sqlequiv.harvest_dates(*texts), sqlequiv.harvest_strings(*texts, dialect=d),
                sqlequiv.join_key_classes(schema, *texts, dialect=d), None, sqlequiv.harvest_bounds(*texts, dialect=d),
                sqlequiv.harvest_agg_thresholds(*texts, dialect=d), witness_sqls=tuple(texts), witness_dialect=d)
            found = next((i.tables for i in inputs if results(i.tables) is not None), None)
            if found is None:
                return row
            small = {t: list(r) for t, r in found.items()}
            budget = 60
            for t in small:
                i = 0
                while i < len(small[t]) and budget:
                    budget -= 1
                    cand = {**small, t: small[t][:i] + small[t][i + 1:]}
                    if results(cand) is None:
                        i += 1
                    else:
                        small = cand
            got = results(small)
            return dict(row, input_tables={t: sqlequiv._csv(schema[t], r).decode() for t, r in small.items()},
                        old_result=sqlequiv._table_csv(got[0][1]),
                        new_result=got[1][1] if isinstance(got[1][1], str) else sqlequiv._table_csv(got[1][1]),
                        reason=sqlequiv.compare(got[0], got[1], False, columns_by_name=True) if old_fails else row.get("reason"))
    except Exception:   # time budget reached, or an input the queries cannot take: keep the rows the check found
        pass
    return row


def _test_from_row(m: str, row: dict, manifest: dict, old_manifest: dict | None, inputs: dict[str, str], overrides: dict) -> dict:
    """unit_test() on better rows when the check's own do not suit a unit test (see _better_rows), else on the check's own."""
    record = {}
    if row.get("record_path") and Path(row["record_path"]).is_file():
        record = json.loads(Path(row["record_path"]).read_text(encoding="utf-8"))
        better = _better_rows(record, row)
        if better is not row:
            res = _test_on(m, better, record, manifest, old_manifest, inputs, overrides)
            if res["status"] == "written":   # else: a parent model cannot run on those rows, say
                return res
    return _test_on(m, row, record, manifest, old_manifest, inputs, overrides)


def _as_loaded(record: dict, table: str, text: str) -> str:
    """The table's CSV with its numbers as Postgres stored them: the check loads the float 1.0 into a numeric column as 1,
    while the text '1.0' becomes 1.0, and arithmetic keeps that scale, so the output would read 1.0 instead of 1."""
    from decimal import Decimal
    from fixwitness import pgrun, sqlequiv
    kinds = record["schema"].get(table) or {}
    numeric = {c for c, k in kinds.items() if k == "number" and re.fullmatch(r"numeric|decimal", pgrun.column_type(table, c, k), re.I)}
    cols, rows = read_csv(text)
    if not numeric or not cols:
        return text
    for r in rows:
        for c in numeric & set(r):
            if r[c] is not None:
                try:
                    r[c] = format(Decimal(f"{float(r[c]):.15g}"), "f")
                except (ValueError, ArithmeticError):
                    pass
    return sqlequiv._csv({c: "text" for c in cols}, rows).decode()


def _test_on(m: str, row: dict, record: dict, manifest: dict, old_manifest: dict | None, inputs: dict[str, str],
             overrides: dict) -> dict:
    if _old_fails(row):
        return {"status": "skipped", "reason": OLD_FAILS}
    tables = dict(row["input_tables"])
    on_its_own = row.get("mode") == "local" or row.get("checked") == "direct"
    types = _table_types(record) if record else {}
    # values are easier to read, but dbt casts them to the warehouse's types: only when those are known to be the check's
    as_values = bool(row.get("typed_inputs")) and not on_its_own and _same_parents(m, manifest, old_manifest)
    extra: dict[str, str] = {}
    if old_manifest is not None and record:
        extra, extra_types, why_not = _parent_rows(m, row, record, old_manifest, manifest, inputs, on_its_own)
        if why_not:
            return {"status": "skipped", "reason": why_not}
        keep = {k.lower() for k in inputs}
        if extra or not on_its_own:
            tables = {t: v for t, v in tables.items() if t.lower() in keep}
        tables.update(extra)
        types.update(extra_types)
    if as_values and not any("[" in ty for t in tables for ty in types.get(t, {}).values()):   # dbt-postgres cannot cast to an array column
        # Postgres refuses a value that does not fit, and a computed parent's columns need not have the check's types
        types = {t: v for t, v in types.items() if t in extra and row.get("engine") == "postgres"}
    if row.get("engine") == "postgres" and record:
        own = set(row["input_tables"])
        tables = {t: _as_loaded(record, t, v) if t in own and t in record["schema"] else v for t, v in tables.items()}
    ce = {"tables": tables, "old_result": row["old_result"], "new_result": row.get("new_result"), "why": _why(row)}
    was, now = _output_types(record, row) if record else ({}, {})
    return unit_test(m, ce, inputs=inputs, why=str(row.get("reason") or ""), column_types={**now, **was}, output_types_new=now,
                     strict_types=row.get("engine") == "postgres", overrides=overrides, given_types=types)


def _same_parents(m: str, manifest: dict, old_manifest: dict | None) -> bool:
    return old_manifest is None or dbt_inputs(old_manifest, m) == dbt_inputs(manifest, m)


def _test_under_plans(m: str, row: dict, plans: list, n0: dict, n1: dict, old_manifest: dict, manifest: dict,
                      inputs: dict[str, str], overrides: dict, recheck) -> dict:
    """A test for a model whose warehouse-asking macro gave another text on each side. Pin one text, check the model again
    with it in both versions, and use the rows that check finds. When the edit is only in that text, no pinned test can
    see it: then leave the macro alone and give rows of NULLs, on which a column the macro cannot find (NULL in a unit
    test) and the real one give the same."""
    if recheck is None:
        return {"status": "skipped", "reason": f"the edit changes the text of a macro in {m} that a dbt unit test cannot run; "
                                               "fixwitness dbt-check can look for a test that works without it"}
    for p in plans:
        again = recheck(_with_sql(old_manifest, n0, p.old_sql), _with_sql(manifest, n1, p.new_sql), m)
        if again.get("status") == "DIFFERS" and "input_tables" in again:
            res = _test_from_row(m, again, manifest, old_manifest, inputs, {**overrides, **p.macros})
            if res["status"] == "written":
                return res
    own = recheck(old_manifest, manifest, m)
    nulls = _on_null_rows(own)
    if nulls is not None:
        return _test_from_row(m, nulls, manifest, old_manifest, inputs, overrides)
    return {"status": "skipped", "reason": f"the edit is in the columns {', '.join(sorted(plans[0].macros))} reads from the "
                                           "warehouse, and a dbt unit test cannot show it: there the macro finds no columns"}


def _on_null_rows(row: dict) -> dict | None:
    """The checked row with its counterexample replaced by one row of NULLs in every table, when old and new differ on it."""
    from fixwitness import sqlequiv
    if row.get("status") != "DIFFERS" or not row.get("record_path") or not Path(row["record_path"]).is_file():
        return None
    record = json.loads(Path(row["record_path"]).read_text(encoding="utf-8"))
    schema = record.get("schema") or {}
    rows = {t: [{c: None for c in cols}] for t, cols in schema.items()}
    got = []
    for side in ("old", "new"):
        d = record[side].get("dialect")
        got.append(sqlequiv._run(sqlequiv.sanitize_refs(record[side]["sql"], schema, d), d, schema, rows))
    if any(g[0] != "ok" for g in got):
        return None
    why = sqlequiv.compare(got[0], got[1], False, columns_by_name=True)
    if not why:
        return None
    return dict(row, input_tables={t: sqlequiv._csv(cols, rows[t]).decode() for t, cols in schema.items()}, reason=why,
                old_result=sqlequiv._table_csv(got[0][1]), new_result=sqlequiv._table_csv(got[1][1]))


def from_cli(result: dict, base_manifest: str | None, manifest: str | None, out_dir: str | Path, records=None,
             engine=None) -> None:
    """dbt-impact --unit-tests: from_impact with the manifest files, then drop the links to proof records kept only in
    a temporary folder (records: that tempfile.TemporaryDirectory, cleaned here)."""
    def load(p):
        return json.loads(Path(p).read_text(encoding="utf-8")) if p else None
    try:
        from_impact(result, load(manifest), out_dir, old_manifest=load(base_manifest), engine=engine)
    finally:
        if records is not None:
            for r in result.get("models") or []:
                r.pop("record_path", None)
                r.pop("replay", None)
            records.cleanup()
