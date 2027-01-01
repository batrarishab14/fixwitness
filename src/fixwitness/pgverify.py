"""`verify --postgres-local`: run both queries, as written, on a throwaway Postgres (see fixwitness.pglocal).

Nothing is translated and only one read-only query per file is ever executed. A file may wrap it in
`DROP TABLE/VIEW IF EXISTS x; CREATE TABLE/VIEW x AS`, which is not executed and must be the same in OLD and NEW.
PASS is strict: at least MIN_LEGAL_INPUTS inputs on which both queries succeed, MIN_ROW_INPUTS of them returning
rows, the same answer with the input rows reversed, and no coverage blocker. Anything else is no verdict.
"""
from __future__ import annotations

import json
import re
import time

from fixwitness import pglocal, pgoptin, pgrun, pgsetup

MIN_ROW_INPUTS = 3
_VOLATILE = {"now", "random", "clock_timestamp", "statement_timestamp", "transaction_timestamp", "timeofday",
             "gen_random_uuid", "uuid_generate_v4", "current_timestamp", "current_date", "current_time", "localtime",
             "localtimestamp", "current_datetime", "age", "setseed", "txid_current", "current_user", "session_user"}
_SIDE_EFFECT_PREFIX = ("pg_", "dblink", "lo_", "set_config", "current_setting", "nextval", "setval", "currval",
                       "query_to_xml", "table_to_xml", "copy")
_COMMENT = re.compile(r"--[^\n]*|/\*.*?\*/", re.S)
# declared column types that generated values can be stored in; any other type cannot be tested
_LOADABLE = re.compile(r"^(smallint|integer|int|int2|int4|int8|bigint|(numeric|decimal)(\s*\(\s*\d+\s*(,\s*\d+\s*)?\))?|real|float4|float8|float|"
                       r"double precision|double|text|(var)?char(acter)?( varying)?(\s*\(\s*\d+\s*\))?|bpchar|boolean|bool|date|"
                       r"timestamp(tz)?(\s*\(\s*[0-6]\s*\))?( with time zone| without time zone)?)$", re.I)
_SECOND_ZONE, _SECOND_COLLATION = "America/New_York", "und-x-icu"
_UNORDERED_AGG = {"array_agg", "string_agg", "json_agg", "jsonb_agg", "xmlagg", "json_object_agg", "jsonb_object_agg"}


class Refused(Exception):
    """No verdict, with the reason."""


def _tokens(text: str):
    from sqlglot.tokens import Tokenizer
    from sqlglot.dialects.postgres import Postgres
    return Postgres().tokenize(text)


def _statements(text: str) -> list:
    out, cur = [], []
    for t in _tokens(text):
        if t.token_type.name == "SEMICOLON":
            out.append(cur)
            cur = []
        else:
            cur.append(t)
    out.append(cur)
    return [s for s in out if s]


_BARE_WORD = re.compile(r"[A-Za-z_][A-Za-z_0-9]*(\s+[A-Za-z_]+)*")


def _key(tokens, text: str) -> tuple:
    """A statement compared without comments, spacing or the case of bare words (keywords and unquoted names, which
    Postgres folds). Everything else, every kind of string literal included, is compared exactly as written."""
    out = []
    for t in tokens:
        raw = text[t.start:t.end + 1]
        out.append((t.token_type.name, " ".join(raw.lower().split()) if _BARE_WORD.fullmatch(raw) else raw))
    return tuple(out)


def _unqualified(wrapper: tuple) -> tuple:
    """The wrapper with `schema.` taken off the names, so a target that only moved schema can be told apart."""
    out = []
    for stmt in wrapper:
        kept: list = []
        for tok in stmt:
            if tok[0] == "DOT" and kept:
                kept.pop()
            else:
                kept.append(tok)
        out.append(tuple(kept))
    return tuple(out)


def _cannot_change_rows(tokens) -> bool:
    """A statement repositories put beside a view that no query result depends on. It is never run."""
    words = [t.text.lower() for t in tokens]
    if words[0] in ("grant", "revoke", "analyze") or words[:2] == ["comment", "on"]:
        return True
    return words[0] == "alter" and words[-3:-1] == ["owner", "to"]


def split_file(text: str) -> tuple[str, tuple]:
    """(the query exactly as written, the wrapper around it). Raises Refused."""
    try:
        stmts = _statements(text)
    except Exception as exc:
        raise Refused(f"could not read the SQL: {exc}"[:200]) from exc
    stmts = [s for s in stmts if not _cannot_change_rows(s)]
    if not stmts:
        raise Refused("the file holds no query")
    wrapper = []
    while stmts and stmts[0][0].text.lower() == "drop":
        words = [t.text.lower() for t in stmts[0]]
        if len(words) < 3 or words[1] not in ("table", "view") or "," in words:
            raise Refused("only DROP TABLE/VIEW of one name may come before the query")
        wrapper.append(_key(stmts.pop(0), text))
    if len(stmts) != 1:
        raise Refused("the file must hold exactly one query (optionally inside CREATE TABLE/VIEW ... AS)")
    toks = stmts[0]
    start = 0
    if toks[0].text.lower() == "create":
        depth = 0
        for i, t in enumerate(toks):
            if t.token_type.name == "L_PAREN":
                depth += 1
            elif t.token_type.name == "R_PAREN":
                depth -= 1
            elif depth == 0 and t.text.lower() == "as":
                start = i + 1
                break
        head = [t.text.lower() for t in toks[:start]]
        if not start or start >= len(toks) or not ({"table", "view"} & set(head)):
            raise Refused("only CREATE TABLE/VIEW ... AS may wrap the query")
        wrapper.append(_key(toks[:start], text))
    return text[toks[start].start:toks[-1].end + 1], tuple(wrapper)


def check_query(sql: str) -> list[tuple[str, str]]:
    """Refuse anything that is not one plain, repeatable, read-only query. Returns the (schema, table) names it reads."""
    import sqlglot
    from sqlglot import exp
    from sqlglot.optimizer.scope import traverse_scope
    try:
        trees = [t for t in sqlglot.parse(sql, read="postgres") if t is not None]
    except Exception as exc:
        raise Refused(f"could not read the SQL: {str(exc).splitlines()[0][:160]}") from exc
    if len(trees) != 1 or not isinstance(trees[0], exp.Query):
        raise Refused("not a single SELECT query")
    tree = trees[0]
    for node in tree.walk():
        if isinstance(node, (exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Command, exp.Into, exp.Lock, exp.Create,
                             exp.Drop, exp.Alter)):
            raise Refused(f"the query holds {type(node).__name__.upper()}: only reading is allowed")
        name = ""
        if isinstance(node, exp.Anonymous):
            name = str(node.this).lower()
        elif isinstance(node, exp.Func):
            name = node.sql_name().lower()
        elif isinstance(node, exp.Column) and not node.table:
            name = node.name.lower() if node.name.lower() in ("current_date", "current_timestamp", "current_user",
                                                             "localtime", "localtimestamp", "current_time") else ""
        if name in _VOLATILE or isinstance(node, (exp.CurrentTimestamp, exp.CurrentDate, exp.Rand, exp.Uuid)):
            raise Refused(f"{name or type(node).__name__}: the result changes between runs")
        if name.startswith(_SIDE_EFFECT_PREFIX):
            raise Refused(f"{name}: server functions are not run")
        if isinstance(node, (exp.ArrayAgg, exp.GroupConcat)) or name in _UNORDERED_AGG:
            if not node.find(exp.Order):
                raise Refused("array_agg/string_agg without ORDER BY: the result order is not defined")
        if isinstance(node, exp.Literal) and node.is_string and node.this.strip().lower() in ("now", "today", "tomorrow", "yesterday"):
            raise Refused(f"'{node.this}': the result changes between runs")
    names = []
    for scope in traverse_scope(tree):
        for source in scope.sources.values():
            if isinstance(source, exp.Table):
                if source.catalog or source.db.lower().startswith(("pg_", "information_schema", "fw_marker")) \
                        or source.name.lower().startswith("pg_"):
                    raise Refused(f"{source.sql()}: not a table that can be created for the test")
                if source.name:
                    names.append((source.db.lower(), source.name.lower()))
    return list(dict.fromkeys(names))


def _swapped_table(old_q: str, new_q: str, gone: list, came: list) -> str:
    """`new_q` with the one new table renamed back to the one it replaced, or raise Refused."""
    what = f"the new query reads {', '.join(came)} instead of {', '.join(gone)}"
    if len(gone) != 1 or len(came) != 1:
        raise Refused(f"{what}: nothing here says whether those hold the same rows")
    out, last = [], 0
    for t in _tokens(new_q):
        raw = new_q[t.start:t.end + 1]
        if raw.strip('"').lower() == came[0]:
            out.append(new_q[last:t.start] + gone[0])
            last = t.end + 1
    return "".join(out) + new_q[last:]


def _declared_types(schema_text: str) -> dict[str, dict[str, str]]:
    """{table: {column: the type as declared}} from CREATE TABLE statements or JSON (lower-case names)."""
    text = schema_text.strip()
    if text.startswith("{"):
        return {t.split(".")[-1].lower(): {c.lower(): str(ty) for c, ty in cols.items()} for t, cols in json.loads(text).items()}
    import sqlglot
    from sqlglot import exp
    out: dict[str, dict[str, str]] = {}
    for tree in sqlglot.parse(text, read="postgres"):
        if not isinstance(tree, exp.Create) or not isinstance(tree.this, exp.Schema):
            continue
        out[tree.this.this.name.lower()] = {col.name.lower(): col.args["kind"].sql(dialect="postgres")
                                            for col in tree.this.expressions
                                            if isinstance(col, exp.ColumnDef) and col.args.get("kind") is not None}
    return out


def _typed(schema: dict, declared: dict, queries: tuple) -> dict:
    """`schema` without the columns whose declared type cannot be tested and that neither query can see; Refused when
    a query can see one."""
    import sqlglot
    from sqlglot import exp
    trees = [sqlglot.parse_one(q, read="postgres") for q in queries]
    names = {c.name.lower() for t in trees for c in t.find_all(exp.Column)}
    names |= {i.name.lower() for t in trees for j in t.find_all(exp.Join) for i in (j.args.get("using") or [])}
    tables = {x.lower() for t in trees for tb in t.find_all(exp.Table) for x in (tb.name, tb.alias_or_name)}
    all_columns = any(isinstance(s.parent, (exp.Select, exp.Column)) for t in trees for s in t.find_all(exp.Star)) \
        or bool(names & tables) or any(j.method == "NATURAL" for t in trees for j in t.find_all(exp.Join))
    out = {}
    for table, cols in schema.items():
        kept = {}
        for c, k in cols.items():
            ty = declared.get(table, {}).get(c.lower())
            if ty and not _LOADABLE.match(ty.strip()):
                if all_columns or c.lower() in names:
                    raise Refused(f"column {table}.{c} is declared {ty}: fixwitness cannot make values of that type to test with")
                continue
            kept[c] = k
        out[table] = kept
    return out


def _needs_second_setting(schema: dict, declared: dict, queries: tuple) -> bool:
    """Could the answer depend on the server's time zone or text collation? The first run pins UTC and the C locale."""
    text = " ".join(queries)
    types = " ".join(ty for cols in declared.values() for ty in cols.values()).lower()
    if "timestamptz" in types or "with time zone" in types or re.search(r"timestamptz|time zone|timezone", text, re.I):
        return True
    kinds = {k for cols in schema.values() for k in cols.values()}
    return "text" in kinds and bool(re.search(r"\border\s+by\b|[<>](?!>)|\bbetween\b|\b(min|max|greatest|least)\s*\("
                                         r"|\b(upper|lower|initcap)\s*\(|\bilike\b|~\*", text, re.I))


_PLACEHOLDER = re.compile(r"\{\{\s*([A-Za-z_][\w.]*)\s*\}\}")


def fill(text: str, variables: dict[str, str], used: set) -> str:
    """`text` with each `{{ name }}` the caller gave a value for replaced by it. Anything else is left, and refused
    further on: no template code is ever run."""
    def put(m):
        if m.group(1) not in variables:
            return m.group(0)
        used.add(m.group(1))
        return str(variables[m.group(1)])
    return _PLACEHOLDER.sub(put, text) if variables else text


def _rewritten(text: str, change) -> str:
    """`text` with `change(query, tokens)` applied to its query; the statements around it stay as they are."""
    query = split_file(text)[0]
    return text.replace(query, change(query, _tokens(query)), 1)


def _with_options(old_text: str, new_text: str, freeze: bool, arrays: bool, verify) -> dict:
    """`verify(old, new)` after the opt-in rewrites, with what was used named in the answer."""
    used = []
    try:
        if arrays:
            (a, a_set), (b, b_set) = (pgoptin.array_shape(split_file(t)[0]) for t in (old_text, new_text))
            if a or b:
                if a_set != b_set:
                    raise Refused("one version puts an array in a set order and the other does not")
                old_text, new_text = (_rewritten(t, pgoptin.order_arrays) for t in (old_text, new_text))
                used.append("ignore-array-order")
        runs = [(old_text, new_text)]
        if freeze:
            frozen = [tuple(_rewritten(t, lambda q, k, at=at: pgoptin.freeze_clock(q, k, at))
                            for t in (old_text, new_text)) for at in pgoptin.INSTANTS]
            if frozen[0] != (old_text, new_text):
                runs = frozen
                used.append("freeze-clock")
    except pgoptin.NotSafe as exc:
        raise Refused(str(exc)) from exc
    if not used:
        return verify(old_text, new_text)
    held, at = None, None
    for i, (old, new) in enumerate(runs):
        rec = verify(old, new)
        if rec["verdict"] == "different":
            held, at = rec, i
            break
        if held is None or held["verdict"] == "equivalent":
            held = rec
    rec = held
    said = []
    if "freeze-clock" in used:
        said.append(f"with the clock fixed at {pgoptin.INSTANTS[at]} UTC" if at is not None
                    else f"with the clock fixed, at {len(runs)} moments only")
    if "ignore-array-order" in used:
        said.append("ignoring the order inside arrays and joined strings")
    rec["options_used"] = used
    rec["detail"] = f"{rec['detail']} ({'; '.join(said)})"
    return rec


def _result(verdict: str, status: str, detail: str, **more) -> dict:
    return dict(verdict=verdict, status=status, detail=detail, **more)


def verify_postgres(old_text: str, new_text: str, schema_text: str | None = None, max_inputs: int = 200,
                    seed: int = 1337, ordered: bool = False, budget_s: int = 600,
                    setup: list[str] | None = None, search_path: list[str] | None = None,
                    tables_from: str | None = None, variables: dict[str, str] | None = None,
                    freeze_clock: bool = False, ignore_array_order: bool = False) -> dict:
    """`setup`: .sql files or folders whose functions and types are created first. `search_path`: the schemas a bare
    table name can mean in the database these queries run on. `tables_from`: a folder whose CREATE TABLE statements
    give the column types, instead of `schema_text`. `variables`: values for `{{ name }}` in both queries."""
    used: set = set()
    try:
        old_text, new_text = (fill(t, variables or {}, used) for t in (old_text, new_text))
        try:
            definitions = pgsetup.read_setup(setup) if setup else []
        except OSError as exc:
            raise Refused(str(exc)[:200]) from exc
        world = {"definitions": definitions, "search_path": [s.lower() for s in search_path or []]}
        if tables_from and not schema_text:
            refs = [r for t in (old_text, new_text) for r in check_query(split_file(t)[0])]
            try:
                schema_text = pgsetup.tables_for(tables_from, refs, world["search_path"])
            except OSError as exc:
                raise Refused(str(exc)[:200]) from exc
        world["any_array_order"] = ignore_array_order
        rec = _with_options(old_text, new_text, freeze_clock, ignore_array_order,
                            lambda o, n: _verify(o, n, schema_text, max_inputs, seed, ordered, budget_s, world))
        if used:
            with_values = ", ".join(f"{n}={variables[n]}" for n in sorted(used))
            rec["detail"] = f"{rec['detail']} (checked only with {with_values})"
        return rec
    except Refused as exc:
        return _result("unverified", "UNSURE", f"nothing was run: {exc}")
    except pglocal.Unavailable as exc:
        return _result("error", "UNSURE", f"nothing was run: {exc}")


def _verify(old_text, new_text, schema_text, max_inputs, seed, ordered, budget_s, world) -> dict:
    """A query that switched to a differently named table would differ on any made-up data, because the two tables get
    different rows. So it is checked as if the new table held the old one's rows: a difference is then real, and
    agreement is not a PASS."""
    (old_q, old_wrap), (new_q, new_wrap) = split_file(old_text), split_file(new_text)
    before, after = ({t for _, t in check_query(q)} for q in (old_q, new_q))
    gone, came = sorted(before - after), sorted(after - before)
    if not (gone and came):
        return _check(old_text, new_text, schema_text, max_inputs, seed, ordered, budget_s, world)
    renamed = _swapped_table(old_q, new_q, gone, came)
    head = new_text.index(new_q)
    rec = _check(old_text, new_text[:head] + renamed + new_text[head + len(new_q):], schema_text, max_inputs, seed,
                 ordered, budget_s, world)
    swap = f"assuming {came[0]} holds the same rows as {gone[0]}"
    if rec["status"] == "PASS":
        rec.update(verdict="unverified", status="UNSURE",
                   detail=f"same result {swap}, but nothing here shows that it does")
    else:
        rec["detail"] = f"{rec['detail']} ({swap})"
    return rec


def _homes(old_refs: list, new_refs: list, search_path: list) -> tuple[dict, list]:
    """The schema each table is created in ("" for none), and the (table, schema) pairs where one query wrote the bare
    name and the other the qualified one. Those are one table only if the search path says so, which the caller
    reports. Two qualified names, or both spellings inside one query, may be two tables: Refused."""
    where: dict[str, set] = {}
    for db, table in old_refs + new_refs:
        where.setdefault(table, set()).add(db)
    homes, assumed = {}, []
    for table, dbs in where.items():
        if len(dbs) > 1:
            mixed = any(len({d for d, t in refs if t == table}) > 1 for refs in (old_refs, new_refs))
            if mixed or len(dbs) > 2 or "" not in dbs:
                raise Refused(f"table {table} is read under two different schema names")
            assumed.append((table, max(dbs)))
        homes[table] = max(dbs)
    return homes, assumed


def _check(old_text, new_text, schema_text, max_inputs, seed, ordered, budget_s, world) -> dict:
    from fixwitness import sqlequiv
    from fixwitness.constraints import parse_constraints
    from fixwitness.standalone import InferenceError, infer_sql_schema
    (old_q, old_wrap), (new_q, new_wrap) = split_file(old_text), split_file(new_text)
    old_refs, new_refs = check_query(old_q), check_query(new_q)
    refs = old_refs + new_refs
    moved = ""
    if old_wrap != new_wrap:
        if _unqualified(old_wrap) != _unqualified(new_wrap):
            raise Refused("the DROP/CREATE statements around the query changed, and they are not run")
        moved = " (the schema of the table or view being written also changed; that is not tested)"
    if old_text != new_text and any(m in c for text in (old_text, new_text) for c in _COMMENT.findall(text)
                                    for m in ("{{", "{%")):
        raise Refused("a comment holds templating ({{ }} or {% %}) that a renderer would still run, so comments cannot be ignored")
    if _key(_tokens(old_q), old_q) == _key(_tokens(new_q), new_q):
        return _result("equivalent", "PASS", "the queries are identical apart from comments and layout; nothing was run" + moved,
                       notes=["comment or layout change only"])
    where: dict[str, set] = {}
    for db, table in refs:
        where.setdefault(table, set()).add(db)
    homes, assumed = _homes(old_refs, new_refs, world["search_path"])
    if schema_text:
        schema = sqlequiv.parse_schema(schema_text, "postgres")
        notes = []
    else:
        try:
            schema, inferred = infer_sql_schema(old_q, new_q, dialect="postgres")
        except InferenceError as exc:
            return _result("unverified", "NEEDS_SCHEMA", f"nothing was run: {exc}")
        listed = "; ".join(f"{t}({', '.join(f'{c} {k}' for c, k in cols.items())})" for t, cols in schema.items())
        notes = [f"column types were GUESSED from the SQL (pass --schema for the real ones): {listed}"]
    schema = {t.lower(): cols for t, cols in schema.items()}
    missing = sorted(t for t in where if t not in schema)
    if missing:
        return _result("unverified", "NEEDS_SCHEMA", f"nothing was run: no columns known for table {missing[0]}")
    schema = {t: cols for t, cols in schema.items() if t in where}
    declared = _declared_types(schema_text) if schema_text else {}
    if declared:
        schema = _typed(schema, declared, (old_q, new_q))
    schemas = homes
    constraints = parse_constraints(schema_text, "postgres") if schema_text else None

    with pglocal.cluster() as con:
        version = con.info.server_version
        setup_note = pgsetup.install(con, world["definitions"]) if world["definitions"] else ""
        search = list(dict.fromkeys(world["search_path"] + [schemas[t] for t, _ in assumed]))
        state = {"con": con, "declared": declared, "schemas": schemas, "deadline": time.monotonic() + budget_s,
                 "search_path": search,
                 "rows_seen": set(), "resource_error": "", "counted": (old_q, new_q), "columns": {}}
        with pgrun.local(state):
            def check(o, n, columns=None):
                return sqlequiv.check_equivalence(o, n, columns or schema, "postgres", "postgres", max_inputs, seed,
                                                  ordered, prove=False, require_coverage=True, literal_gate=True,
                                                  constraints=constraints)
            rec = check(old_q, new_q)
            if rec["verdict"] in ("equivalent", "different"):
                from fixwitness import whrules
                with whrules.reversed_rows():
                    again = check(old_q, new_q)
                if again["verdict"] != rec["verdict"]:
                    rec = _result("unverified", "UNSURE", f"{rec['verdict']} with rows as generated but {again['verdict']} "
                                  "with rows reversed: the result depends on row order", inputs_run=rec.get("inputs_run", 0))
            if rec["verdict"] == "equivalent":
                # a PASS must also hold wherever the run assumed something: another time zone and text collation, and,
                # when the column types were guessed, the other types those columns could plausibly have
                others = []
                if _needs_second_setting(schema, declared, (old_q, new_q)):
                    others.append((f"time zone {_SECOND_ZONE} and collation {_SECOND_COLLATION}", None,
                                   {"timezone": _SECOND_ZONE, "collation": _SECOND_COLLATION}))
                if not schema_text:
                    for was, now in (("integer", "number"), ("date", "timestamp")):
                        if any(was in cols.values() for cols in schema.values()):
                            alt = {t: {c: now if k == was else k for c, k in cols.items()} for t, cols in schema.items()}
                            others.append((f"guessed {was} columns held as {now}", alt, {}))
                    if any("number" in cols.values() for cols in schema.values()):
                        others.append(("guessed number columns held as double precision", None, {"declared": {
                            t: {c.lower(): "double precision" for c, k in cols.items() if k == "number"}
                            for t, cols in schema.items()}}))
                base = dict(state)
                for label, columns, settings in others:
                    state.update(settings)
                    other = check(old_q, new_q, columns)
                    state.update({"declared": base["declared"], "timezone": None, "collation": None})
                    if other["verdict"] == "different":
                        rec = _result("unverified", "UNSURE", f"the same on the first run but not with {label}: "
                                      f"{other.get('detail', '')}"[:400], inputs_run=rec.get("inputs_run", 0))
                        break
    for k in ("format", "repro_sql"):
        rec.pop(k, None)   # proof replay and repro.sql run on DuckDB, which this verdict did not use
    rec["engine"] = f"postgres {version // 10000}.{version % 10000}"
    rec["notes"] = list(rec.get("notes", [])) + notes + [f"both queries run as written on a throwaway {rec['engine']}"]
    if setup_note:
        rec["notes"].append(setup_note)
    types = [state["columns"].get(q) for q in (old_q, new_q)]
    ran_ok = rec.get("inputs_run", 0) - rec.get("inputs_both_failed", 0)
    if state["resource_error"]:
        rec.update(verdict="unverified", detail=f"a query hit a server limit: {state['resource_error']}")
    elif rec["verdict"] == "equivalent" and (ran_ok < sqlequiv.MIN_LEGAL_INPUTS or len(state["rows_seen"]) < MIN_ROW_INPUTS):
        rec.update(verdict="unverified", detail=f"no difference, but too little was exercised to say so: both queries ran "
                   f"on {ran_ok} inputs and returned rows on {len(state['rows_seen'])}")
    elif rec["verdict"] == "equivalent" and rec.get("order_divergence"):
        ce = rec["order_divergence"]
        rec.update(verdict="different", counterexample=ce, detail=f"the same rows come back in a different order ({ce['label']})")
    elif rec["verdict"] == "equivalent" and all(types) and types[0] != types[1]:
        changed = ", ".join(f"{a[0]} {a[1]} -> {b[1]}" for a, b in zip(*types) if a[1] != b[1])
        rec.update(verdict="unverified", detail=f"same values, but the output column types changed: {changed}")
    elif rec["verdict"] == "different" and not schema_text and str(rec.get("detail", "")).startswith("the ") \
            and "query fails on this input" in rec["detail"]:
        rec.update(verdict="unverified", detail=f"{rec['detail']}; with guessed column types this may not be real "
                   "(pass --schema)")
    unproven = [(t, s) for t, s in assumed if s not in world["search_path"]]
    if unproven:
        same = ", ".join(f"{t} is {s}.{t}" for t, s in unproven)
        if rec["verdict"] == "equivalent":
            rec.update(verdict="unverified", detail=f"same result assuming {same}, but nothing here shows that it is "
                       f"(pass --search-path {','.join(sorted({s for _, s in unproven}))} if so)")
        else:
            rec["detail"] = f"{rec.get('detail', '')} (assuming {same})"
    rec["detail"] = f"{rec.get('detail', '')}{moved}"
    rec["status"] = {"equivalent": "PASS", "different": "FAIL_DIVERGENCE"}.get(rec["verdict"], "UNSURE")
    if rec.get("order_divergence") and rec["verdict"] == "different":
        rec["status"] = "ORDER_DIVERGENCE"
    return rec
