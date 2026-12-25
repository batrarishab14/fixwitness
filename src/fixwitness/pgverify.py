"""`verify --postgres-local`: run both queries, as written, on a throwaway Postgres (see fixwitness.pglocal).

Nothing is translated and only one read-only query per file is ever executed. A file may wrap it in
`DROP TABLE/VIEW IF EXISTS x; CREATE TABLE/VIEW x AS`, which is not executed and must be the same in OLD and NEW.
PASS is strict: at least MIN_LEGAL_INPUTS inputs on which both queries succeed, MIN_ROW_INPUTS of them returning
rows, the same answer with the input rows reversed, and no coverage blocker. Anything else is no verdict.
"""
from __future__ import annotations

import re
import time

from fixwitness import pglocal, pgrun

MIN_ROW_INPUTS = 3
_VOLATILE = {"now", "random", "clock_timestamp", "statement_timestamp", "transaction_timestamp", "timeofday",
             "gen_random_uuid", "uuid_generate_v4", "current_timestamp", "current_date", "current_time", "localtime",
             "localtimestamp", "current_datetime", "age", "setseed", "txid_current", "current_user", "session_user"}
_SIDE_EFFECT_PREFIX = ("pg_", "dblink", "lo_", "set_config", "current_setting", "nextval", "setval", "currval",
                       "query_to_xml", "table_to_xml", "copy")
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


def split_file(text: str) -> tuple[str, tuple]:
    """(the query exactly as written, the wrapper around it). Raises Refused."""
    try:
        stmts = _statements(text)
    except Exception as exc:
        raise Refused(f"could not read the SQL: {exc}"[:200]) from exc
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


def _result(verdict: str, status: str, detail: str, **more) -> dict:
    return dict(verdict=verdict, status=status, detail=detail, **more)


def verify_postgres(old_text: str, new_text: str, schema_text: str | None = None, max_inputs: int = 200,
                    seed: int = 1337, ordered: bool = False, budget_s: int = 600) -> dict:
    try:
        return _verify(old_text, new_text, schema_text, max_inputs, seed, ordered, budget_s)
    except Refused as exc:
        return _result("unverified", "UNSURE", f"nothing was run: {exc}")
    except pglocal.Unavailable as exc:
        return _result("error", "UNSURE", f"nothing was run: {exc}")


def _verify(old_text, new_text, schema_text, max_inputs, seed, ordered, budget_s) -> dict:
    """A query that switched to a differently named table would differ on any made-up data, because the two tables get
    different rows. So it is checked as if the new table held the old one's rows: a difference is then real, and
    agreement is not a PASS."""
    (old_q, old_wrap), (new_q, new_wrap) = split_file(old_text), split_file(new_text)
    before, after = ({t for _, t in check_query(q)} for q in (old_q, new_q))
    gone, came = sorted(before - after), sorted(after - before)
    if not (gone and came):
        return _check(old_text, new_text, schema_text, max_inputs, seed, ordered, budget_s)
    renamed = _swapped_table(old_q, new_q, gone, came)
    head = new_text.index(new_q)
    rec = _check(old_text, new_text[:head] + renamed + new_text[head + len(new_q):], schema_text, max_inputs, seed,
                 ordered, budget_s)
    swap = f"assuming {came[0]} holds the same rows as {gone[0]}"
    if rec["status"] == "PASS":
        rec.update(verdict="unverified", status="UNSURE",
                   detail=f"same result {swap}, but nothing here shows that it does")
    else:
        rec["detail"] = f"{rec['detail']} ({swap})"
    return rec


def _check(old_text, new_text, schema_text, max_inputs, seed, ordered, budget_s) -> dict:
    from fixwitness import sqlequiv
    from fixwitness.standalone import InferenceError, infer_sql_schema
    (old_q, old_wrap), (new_q, new_wrap) = split_file(old_text), split_file(new_text)
    refs = check_query(old_q) + check_query(new_q)
    moved = ""
    if old_wrap != new_wrap:
        if _unqualified(old_wrap) != _unqualified(new_wrap):
            raise Refused("the DROP/CREATE statements around the query changed, and they are not run")
        moved = " (the schema of the table or view being written also changed; that is not tested)"
    if _key(_tokens(old_q), old_q) == _key(_tokens(new_q), new_q):
        return _result("equivalent", "PASS", "the queries are identical apart from comments and layout; nothing was run" + moved,
                       notes=["comment or layout change only"])
    where: dict[str, set] = {}
    for db, table in refs:
        where.setdefault(table, set()).add(db)
    clash = sorted(t for t, dbs in where.items() if len(dbs) > 1)
    if clash:
        raise Refused(f"table {clash[0]} is read under two different schema names")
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
    schemas = {t: next(iter(dbs)) for t, dbs in where.items()}

    with pglocal.cluster() as con:
        version = con.info.server_version
        state = {"con": con, "declared": {}, "schemas": schemas, "deadline": time.monotonic() + budget_s,
                 "rows_seen": set(), "resource_error": "", "counted": (old_q, new_q), "columns": {}}
        with pgrun.local(state):
            def check(o, n):
                return sqlequiv.check_equivalence(o, n, schema, "postgres", "postgres", max_inputs, seed, ordered,
                                                  prove=False, require_coverage=True, literal_gate=True)
            rec = check(old_q, new_q)
            if rec["verdict"] in ("equivalent", "different"):
                from fixwitness import whrules
                with whrules.reversed_rows():
                    again = check(old_q, new_q)
                if again["verdict"] != rec["verdict"]:
                    rec = _result("unverified", "UNSURE", f"{rec['verdict']} with rows as generated but {again['verdict']} "
                                  "with rows reversed: the result depends on row order", inputs_run=rec.get("inputs_run", 0))
    for k in ("format", "repro_sql"):
        rec.pop(k, None)   # proof replay and repro.sql run on DuckDB, which this verdict did not use
    rec["engine"] = f"postgres {version // 10000}.{version % 10000}"
    rec["notes"] = list(rec.get("notes", [])) + notes + [f"both queries run as written on a throwaway {rec['engine']}"]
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
    rec["detail"] = f"{rec.get('detail', '')}{moved}"
    rec["status"] = {"equivalent": "PASS", "different": "FAIL_DIVERGENCE"}.get(rec["verdict"], "UNSURE")
    if rec.get("order_divergence") and rec["verdict"] == "different":
        rec["status"] = "ORDER_DIVERGENCE"
    return rec
