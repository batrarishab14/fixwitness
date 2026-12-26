"""`verify --dialect databricks --spark-local`: run both Databricks/Spark queries, as written, on a local Spark session.

Nothing is translated and no workspace is contacted. PASS is strict: the same column names, types and rows with ANSI mode
on and off, in UTC and in a zone with clock changes, and with the input rows reversed; in every one of those settings at
least MIN_LEGAL_INPUTS inputs on which both queries succeed and MIN_ROW_INPUTS on which both return rows; and no coverage
blocker. Only functions on an allowlist run. A construct whose result depends on row order (row_number over ties, first,
collect_list, LIMIT ...) can show a real difference but never a PASS.

Not proved here: Photon, Delta and Unity Catalog behaviour, a Databricks runtime whose Spark version differs from the
installed one, workspace settings other than ANSI mode and time zone, and row orders of a multi-partition run.
"""
from __future__ import annotations

import itertools
import re

from fixwitness import nativeengine, sparkrun
from fixwitness.sparkrun import Mode

MIN_ROW_INPUTS = 3
DST_ZONE = "Europe/Berlin"     # its clocks change on 2024-03-31, a date the input generator already uses
MAX_ORDERS = 60
CHUNK = 4 * sparkrun.WORKERS
ZONE_SAMPLE = 60         # inputs run in the second zone when no date or time is read by either query

# Functions with one documented behaviour in open-source Spark SQL and Databricks SQL, that read nothing but their arguments
# and do not depend on row order. Anything not listed is refused, whatever it is.
_FUNCTIONS = frozenset("""
abs acos asin atan atan2 bround cbrt ceil ceiling cos degrees e exp factorial floor greatest least ln log log10 log1p log2
mod negative pi pmod positive pow power radians rint round sign signum sin sqrt tan width_bucket
coalesce equal_null if ifnull isnan isnotnull isnull nanvl nullif nvl nvl2 zeroifnull nullifzero
cast try_cast bigint boolean date decimal double float int smallint string timestamp tinyint
ascii bit_length btrim char char_length character_length chr concat concat_ws contains crc32 endswith find_in_set format_number
initcap instr lcase left len length levenshtein locate lower lpad ltrim md5 octet_length position regexp_count regexp_extract
regexp_like regexp_replace regexp_substr replace reverse right rlike rpad rtrim sha sha1 sha2 split split_part startswith substr
substring substring_index translate trim ucase upper
add_months date_add date_diff date_format date_part date_sub date_trunc dateadd datediff datepart day dayname dayofmonth
dayofweek dayofyear extract from_unixtime from_utc_timestamp hour last_day make_date make_timestamp minute month monthname
months_between next_day quarter second timestampadd timestampdiff timestamp_micros timestamp_millis timestamp_seconds to_date
to_timestamp to_timestamp_ntz to_unix_timestamp to_utc_timestamp trunc try_to_timestamp unix_date unix_micros unix_millis
unix_seconds unix_timestamp weekday weekofyear year
avg any bool_and bool_or corr count count_if covar_pop covar_samp every max mean median min percentile skewness some std stddev
stddev_pop stddev_samp sum try_avg try_sum var_pop var_samp variance kurtosis
try_add try_divide try_multiply try_subtract
array array_contains array_join array_size array_sort cardinality element_at explode explode_outer named_struct posexplode
posexplode_outer size slice sort_array struct try_element_at get_json_object
cume_dist dense_rank percent_rank rank
grouping grouping_id rollup cube
""".split())
# Allowed to run, but the result can depend on row order: they can show a difference and never a PASS.
_ORDER_DEPENDENT = frozenset("""any_value array_agg collect_list collect_set first first_value last last_value listagg max_by
min_by mode string_agg row_number ntile lag lead nth_value""".split())
_COLLECT = ("collect_list", "collect_set", "array_agg")
_ORDER_FREE_WRAPPERS = ("sort_array", "array_sort", "size", "cardinality", "array_size")
# Words that may stand before "(" without being a function call.
_WORDS = frozenset("""in exists and or not as on using over filter values from where having select distinct all union except
intersect minus when then else case join by between like ilike rlike regexp any some limit offset lateral group order partition
qualify with within sets decimal numeric dec is div interval end""".split())
_CLOCK = frozenset("""current_date current_timestamp current_time current_user current_catalog current_database current_schema
current_timezone localtimestamp localtime session_user now curdate""".split())
_FILE_SOURCES = frozenset("parquet delta json csv text orc avro iceberg binaryfile jdbc xml system information_schema global_temp".split())
_TIME_WORDS = frozenset(w for w in _FUNCTIONS if re.search(r"date|time|day|month|year|week|hour|minute|second|unix|micros|millis|utc", w)
                        ) | {"extract", "quarter", "trunc", "interval", "timestamp_ntz", "timestamp_ltz"}
_WINDOW_AGGREGATES = frozenset("""sum count avg mean min max stddev stddev_pop stddev_samp variance var_pop var_samp count_if
bool_and bool_or any every some std median""".split())
_RANKS = ("rank", "dense_rank", "percent_rank", "cume_dist")


# Generated values rarely hit the few on which two such functions part (round and bround differ only on exact halves), so a
# PASS needs the same calls on both sides. These are the exceptions: they choose, group or test values and compute none.
_STRUCTURAL = frozenset("""coalesce if ifnull isnan isnotnull isnull nvl nvl2 nullif equal_null zeroifnull nullifzero greatest least
count count_if sum min max avg any every bool_and bool_or some array struct named_struct explode explode_outer posexplode
posexplode_outer rank dense_rank grouping grouping_id rollup cube cast""".split())
_SAME_FUNCTION = {"ceiling": "ceil", "len": "length", "char_length": "length", "character_length": "length", "lcase": "lower",
                  "ucase": "upper", "substr": "substring", "pow": "power", "std": "stddev", "stddev_samp": "stddev", "mean": "avg",
                  "var_samp": "variance", "dayofmonth": "day", "date_diff": "datediff", "signum": "sign", "sha": "sha1"}
_CAST_CALLS = {"bigint": "bigint", "boolean": "boolean", "date": "date", "double": "double", "float": "float", "int": "int",
               "smallint": "smallint", "string": "string", "timestamp": "timestamp", "tinyint": "tinyint"}


class Refused(Exception):
    """No verdict, with the reason."""


class NeedsSchema(Refused):
    """No verdict: the columns of a table are not known."""


def available() -> bool:
    """True when pyspark can be imported and Java is present."""
    return sparkrun.unavailable_reason() is None


# ---------------------------------------------------------------- what may run

def _tokens(sql: str) -> list:
    from sqlglot.dialects.databricks import Databricks
    return Databricks().tokenize(sql)


def _parse(sql: str):
    import sqlglot
    try:
        trees = [t for t in sqlglot.parse(sql, read="databricks") if t is not None]
    except Exception as exc:
        raise Refused(f"could not read the SQL: {str(exc).splitlines()[0][:160]}") from exc
    return trees


def _call_names(sql: str) -> list[tuple[str, str, str]]:
    """[(called name, name of the call directly around it, next token)] for every `name(` in the text, as written."""
    toks = _tokens(sql)
    out = []
    for i, t in enumerate(toks[:-1]):
        if toks[i + 1].token_type.name != "L_PAREN":
            continue
        word = t.text.lower()
        if not re.fullmatch(r"\w+", word):
            if re.fullmatch(r"[\w ]+", word) and t.token_type.name not in ("STRING", "IDENTIFIER"):   # GROUP BY, GROUPING SETS
                continue
            if t.token_type.name == "IDENTIFIER":
                raise Refused(f"`{t.text}`(): not a function this check can run")
            continue   # punctuation or an operator
        if i and toks[i - 1].token_type.name == "DOT":
            raise Refused(f"{word}(): a user-defined function is not run")
        if t.token_type.name == "STRING":
            raise Refused("a string directly before a parenthesis: this syntax is not read here")
        around = toks[i - 2].text.lower() if i >= 2 and toks[i - 1].token_type.name == "L_PAREN" else ""
        out.append((word, around, toks[i + 2].token_type.name if i + 2 < len(toks) else ""))
    return out


def _name_of(node) -> str:
    from sqlglot import exp
    while isinstance(node, (exp.IgnoreNulls, exp.RespectNulls, exp.Filter, exp.WithinGroup)):
        node = node.this
    if isinstance(node, exp.Anonymous):
        return str(node.this).lower()
    return node.sql(dialect="databricks").split("(", 1)[0].strip().lower()


def _text(e) -> str:
    return e.sql(dialect="databricks").lower()


def _group_keys(sel) -> set[str] | None:
    """The plain GROUP BY keys of a SELECT (each output row has its own), or None."""
    g = sel.args.get("group")
    if g is None or not g.expressions or any(v for k, v in g.args.items() if k != "expressions" and v):
        return None
    out = set()
    for e in g.expressions:
        if e.is_int:
            i = int(e.name) - 1
            if not 0 <= i < len(sel.expressions):
                return None
            e = sel.expressions[i].unalias()
        out.add(_text(e))
    return out


def order_positions(sql: str) -> list[int] | None:
    """Output column numbers of the top-level ORDER BY keys, or None when there is no ORDER BY or a key is not an output column."""
    from sqlglot import exp
    try:
        tree = _parse(sql)[0]
    except (Refused, IndexError):
        return None
    while isinstance(tree, exp.Subquery) and not tree.args.get("order"):
        tree = tree.this
    return _positions(tree)


def _positions(sel) -> list[int] | None:
    from sqlglot import exp
    order = sel.args.get("order")
    if not isinstance(sel, exp.Select) or order is None or any(e.is_star for e in sel.expressions):
        return None
    out = []
    for item in order.expressions:
        key = item.this if isinstance(item, exp.Ordered) else item
        if key.is_int:
            i = int(key.name) - 1
            if not 0 <= i < len(sel.expressions):
                return None
            out.append(i)
            continue
        plain = isinstance(key, exp.Column) and not key.table
        hits = [i for i, e in enumerate(sel.expressions) if plain and e.alias_or_name.lower() == key.name.lower()]
        hits = hits or [i for i, e in enumerate(sel.expressions) if _text(e.unalias()) == _text(key)]
        if len(hits) != 1:
            return None
        out.append(hits[0])
    return out


def _fully_ordered(sel) -> bool:
    """Every tie of the ORDER BY is between identical output rows, or the keys hold every GROUP BY key."""
    from sqlglot import exp
    if not isinstance(sel, exp.Select) or sel.args.get("order") is None:
        return False
    pos = _positions(sel)
    if pos is not None and set(pos) == set(range(len(sel.expressions))):
        return True
    keys = _group_keys(sel)
    if not keys:
        return False
    have = {_text(i.this) for i in sel.args["order"].expressions if isinstance(i, exp.Ordered)}
    have |= {_text(sel.expressions[i].unalias()) for i in pos or []}
    # `order by a` means an output column named a before the input column a
    renamed = {e.alias.lower() for e in sel.expressions if e.alias and _text(e.unalias()) != e.alias.lower()}
    return keys <= have - renamed


def review(sql: str) -> tuple[list[tuple[str, str]], list[str]]:
    """([(schema path, table)] read, [why the result can depend on row order]). Raises Refused for anything that is not one
    repeatable read-only query made of constructs that are the same in open-source Spark and Databricks."""
    from sqlglot import exp
    from sqlglot.optimizer.scope import traverse_scope
    if "${" in sql:
        raise Refused("${...}: a variable of the session or the job is not known here")
    trees = _parse(sql)
    if len(trees) != 1:
        raise Refused("the file must hold exactly one query")
    tree = trees[0]
    if not isinstance(tree, exp.Query):
        kind = type(tree).__name__.upper() if not isinstance(tree, exp.Command) else str(tree.this).upper()
        raise Refused(f"{kind}: only a single read-only SELECT query is run")
    if "|>" in sql:
        raise Refused("pipe syntax (|>) is not read here")
    bad = {exp.Insert: "INSERT", exp.Update: "UPDATE", exp.Delete: "DELETE", exp.Merge: "MERGE", exp.Command: "a command",
           exp.Into: "INTO", exp.Lock: "FOR UPDATE", exp.Create: "CREATE", exp.Drop: "DROP", exp.Alter: "ALTER",
           exp.TableSample: "TABLESAMPLE", exp.Version: "time travel", exp.HistoricalData: "time travel", exp.Pivot: "PIVOT/UNPIVOT",
           exp.QueryTransform: "TRANSFORM ... USING", exp.Lambda: "a lambda function", exp.Sort: "SORT BY", exp.Cluster: "CLUSTER BY",
           exp.Distribute: "DISTRIBUTE BY", exp.JSONExtract: "a : path", exp.Parameter: "a parameter",
           exp.Placeholder: "a parameter", exp.SessionParameter: "a session variable", exp.Set: "SET"}
    named_windows = False
    soft: list[str] = []
    T = exp.DataType.Type
    fine_types = {T.TINYINT, T.SMALLINT, T.INT, T.BIGINT, T.FLOAT, T.DOUBLE, T.DECIMAL, T.BOOLEAN, T.TEXT, T.DATE, T.TIMESTAMPTZ,
                  T.TIMESTAMPNTZ, T.TIMESTAMPLTZ, T.TIMESTAMP}   # the last one: how sqlglot reads to_timestamp(x)
    for node in tree.walk():
        for cls, what in bad.items():
            if isinstance(node, cls) and not (cls is exp.JSONExtract and "get_json_object" in sql.lower()):
                raise Refused(f"{what}: not run by this check")
        if isinstance(node, exp.With) and node.args.get("recursive"):
            raise Refused("WITH RECURSIVE: not run by this check")
        if isinstance(node, (exp.Cast, exp.TryCast)) and node.to.this not in fine_types:
            raise Refused(f"CAST to {node.to.sql(dialect='databricks')}: this type is not compared here")
        if isinstance(node, exp.Column) and node.name.lower() in _CLOCK | {"user"} and not node.table:
            raise Refused(f"{node.name}: the result depends on the session or the clock")
        if isinstance(node, exp.Literal) and node.is_string and node.this.strip().lower() in ("now", "today", "tomorrow", "yesterday"):
            raise Refused(f"'{node.this}': the result changes between runs")
        if isinstance(node, exp.Pad) and not (node.expression.is_int and int(node.expression.name) <= 10000):
            raise Refused("lpad/rpad to a length that is not a small number: it can exhaust memory")
        if isinstance(node, exp.Select) and node.args.get("windows"):
            named_windows = True
        if isinstance(node, (exp.Limit, exp.Fetch, exp.Offset)) and not (node.parent is not None and _fully_ordered(node.parent)):
            soft.append("LIMIT/OFFSET without an ORDER BY that decides every tie: which rows are kept is not defined")
        if isinstance(node, exp.Window) and isinstance(node.parent, exp.Select) and node.arg_key == "windows":
            continue
        if isinstance(node, exp.Window):
            name = _name_of(node.this)
            order, spec = node.args.get("order"), node.args.get("spec")
            by_rows = spec is not None and str(spec.args.get("kind") or "").upper() != "RANGE"
            if name in _RANKS and order is not None or name in _WINDOW_AGGREGATES and not by_rows and not node.args.get("alias"):
                continue
            sel = node.find_ancestor(exp.Select)
            keys = _group_keys(sel) if sel is not None else None
            by = {_text(e) for e in node.args.get("partition_by") or []} | {_text(o.this) for o in order.expressions} if order else set()
            if keys and keys <= by and name not in _COLLECT and not named_windows:
                node._fw_total = True
                continue
            soft.append(f"{name}() over an ordering that may have ties: which row comes first is not defined")
    totals = {_name_of(w.this) for w in tree.find_all(exp.Window) if getattr(w, "_fw_total", False)}
    partial = {_name_of(w.this) for w in tree.find_all(exp.Window) if not getattr(w, "_fw_total", False)}
    for tok in _tokens(sql):
        if tok.text.lower() in _CLOCK and tok.token_type.name not in ("STRING", "IDENTIFIER"):
            raise Refused(f"{tok.text}: the result depends on the session or the clock")
    for name, around, following in _call_names(sql):
        if name in _WORDS or name in _FUNCTIONS:
            if name in ("unix_timestamp", "to_unix_timestamp", "to_date", "to_timestamp") and following == "R_PAREN":
                raise Refused(f"{name}(): the result depends on the clock")
            continue
        if name in _ORDER_DEPENDENT:
            if name in _COLLECT and around in _ORDER_FREE_WRAPPERS and name not in partial:
                continue
            if name in totals - partial and name not in _COLLECT:
                continue
            if not any(s.startswith(f"{name}()") for s in soft):
                soft.append(f"{name}(): the result depends on row order")
            continue
        raise Refused(f"{name}(): not on the list of functions known to behave the same in open-source Spark and Databricks")
    refs = []
    for scope in traverse_scope(tree):
        for source in scope.sources.values():
            if isinstance(source, exp.Table):
                if not isinstance(source.this, exp.Identifier):
                    if isinstance(source.this, exp.Func):
                        continue   # its name was checked above
                    raise Refused(f"{source.sql(dialect='databricks')}: not a table that can be created for the test")
                path = [p.name.lower() for p in source.parts[:-1]]
                if len(path) > 2 or _FILE_SOURCES & set(path):
                    raise Refused(f"{source.sql(dialect='databricks')}: not a table that can be created for the test")
                refs.append((".".join(path), source.name.lower()))
    return list(dict.fromkeys(refs)), list(dict.fromkeys(soft))


def changed_calls(old: str, new: str) -> list[str]:
    """Value-computing functions and cast targets that only one query has, or has more often."""
    from collections import Counter
    from sqlglot import exp

    def calls(sql):
        out = Counter()
        for name, _, _ in _call_names(sql):
            name = _SAME_FUNCTION.get(name, name)
            if name in _CAST_CALLS:
                out[f"cast as {_CAST_CALLS[name]}"] += 1
            elif name in _FUNCTIONS and name not in _STRUCTURAL and name != "decimal":
                out[f"{name}()"] += 1
        for t in (c.to for c in _parse(sql)[0].find_all(exp.Cast, exp.TryCast)):
            text = t.sql(dialect="databricks").lower()
            if f"cast as {text}" not in out or not re.search(rf"\b{text}\s*\(", sql, re.I):   # date(x) was counted above
                out[f"cast as {text}"] += 1
        return out
    a, b = calls(old), calls(new)
    return sorted((a - b) + (b - a))


def _same_text(old: str, new: str) -> bool:
    """The same tokens: only comments and spacing differ. The case of names counts, since it names the output columns."""
    def key(sql):
        return [(t.token_type.name, " ".join(sql[t.start:t.end + 1].split()) if t.token_type.name not in ("STRING", "IDENTIFIER")
                 else sql[t.start:t.end + 1]) for t in _tokens(sql) if t.token_type.name != "SEMICOLON"]
    return key(old) == key(new)


def localise(sql: str, views: dict[str, str]) -> str:
    """The text with each qualified table name replaced by its temp view, under the short name the query uses for its columns.
    Everything else stays as written; the result is parsed again to confirm that."""
    from sqlglot import exp
    if all(view == table for table, view in views.items()):
        return sql
    trees = _parse(sql)
    edits = []
    for tbl in trees[0].find_all(exp.Table):
        if not tbl.db or not isinstance(tbl.this, exp.Identifier):
            continue
        spans = [p.meta for p in tbl.parts]
        view = views[tbl.name.lower()]
        if any("start" not in m or "end" not in m for m in spans):
            raise Refused(f"{tbl.sql(dialect='databricks')}: could not place this name in the text")
        text = sparkrun.quote(view) + ("" if tbl.alias else f" AS {sparkrun.quote(tbl.name)}")
        edits.append((min(m["start"] for m in spans), max(m["end"] for m in spans) + 1, text))
        if not tbl.alias:
            tbl.set("alias", exp.TableAlias(this=exp.to_identifier(tbl.name, quoted=True)))
        tbl.set("db", None)
        tbl.set("catalog", None)
        tbl.set("this", exp.to_identifier(view, quoted=True))
    out = sql
    for start, end, text in sorted(edits, reverse=True):
        out = out[:start] + text + out[end:]
    if edits and _parse(out)[0].sql(dialect="databricks") != trees[0].sql(dialect="databricks"):
        raise Refused("the qualified table names could not be replaced safely")
    return out


# ---------------------------------------------------------------- the declared types

_KINDS = {"TINYINT": "integer", "SMALLINT": "integer", "INT": "integer", "BIGINT": "integer", "FLOAT": "number", "DOUBLE": "number",
          "STRING": "text", "BOOLEAN": "boolean", "DATE": "date", "TIMESTAMP": "timestamp", "TIMESTAMP_NTZ": "timestamp"}


def _spark_type(dt, where: str) -> str:
    from sqlglot import exp
    T = exp.DataType.Type
    plain = {T.TINYINT: "TINYINT", T.SMALLINT: "SMALLINT", T.INT: "INT", T.BIGINT: "BIGINT", T.FLOAT: "FLOAT", T.DOUBLE: "DOUBLE",
             T.TEXT: "STRING", T.BOOLEAN: "BOOLEAN", T.DATE: "DATE", T.TIMESTAMPTZ: "TIMESTAMP", T.TIMESTAMPLTZ: "TIMESTAMP",
             T.TIMESTAMPNTZ: "TIMESTAMP_NTZ"}
    args = [e.name for e in dt.expressions] if dt is not None else []
    if dt is not None and dt.this in plain and not args:
        return plain[dt.this]
    if dt is not None and dt.this == T.DECIMAL and len(args) <= 2 and all(a.isdigit() for a in args):
        p, s = (args + ["10", "0"][len(args):])[:2]
        if 1 <= int(p) <= 38 and int(s) <= int(p):
            return f"DECIMAL({int(p)},{int(s)})"
    if dt is not None and dt.this == T.VARCHAR and len(args) == 1 and args[0].isdigit():
        return f"VARCHAR({args[0]})"
    raise Refused(f"{where} is declared {dt.sql(dialect='databricks') if dt is not None else 'with no type'}: "
                  "a column of this type cannot be loaded here")


def _kind(ty: str) -> str:
    if ty.startswith("DECIMAL"):
        return "integer" if ty.endswith(",0)") else "number"
    return "text" if ty.startswith("VARCHAR") else _KINDS[ty]


def read_schema(text: str, wanted: dict[str, str]) -> tuple[dict, dict]:
    """({table: {column: Spark type}}, {table: {NOT NULL columns}}) for the tables in `wanted` ({table: schema path})."""
    import json
    from sqlglot import exp
    found: dict[str, list] = {}
    if text.strip().startswith("{"):
        try:
            body = json.loads(text)
            for name, cols in body.items():
                *path, short = [p.strip("`").lower() for p in name.split(".")]
                found.setdefault(short, []).append((path, [(c, exp.DataType.build(str(t), dialect="databricks"), []) for c, t in cols.items()]))
        except Exception as exc:
            raise Refused(f"the schema could not be read: {str(exc).splitlines()[0][:120]}") from exc
    else:
        for tree in _parse(text):
            if isinstance(tree, exp.Create) and isinstance(tree.this, exp.Schema):
                tbl = tree.this.this
                cols = [(c.name, c.args.get("kind"), c.args.get("constraints") or []) for c in tree.this.expressions
                        if isinstance(c, exp.ColumnDef)]
                found.setdefault(tbl.name.lower(), []).append(([p.name.lower() for p in tbl.parts[:-1]], cols))
    types, required = {}, {}
    for table, path in wanted.items():
        given = found.get(table) or []
        if len(given) > 1:   # keep the one whose schema path agrees with the query's
            want = path.split(".") if path else []
            given = [g for g in given if want and g[0][-len(want):] == want]
            if len(given) != 1:
                raise Refused(f"the schema declares table {table} more than once")
        if not given or not given[0][1]:
            raise NeedsSchema(f"no columns known for table {table}")
        want, have = path.split(".") if path else [], given[0][0]
        n = min(len(want), len(have))
        if n and want[-n:] != have[-n:]:
            raise NeedsSchema(f"the schema declares {'.'.join(have + [table])}, but the query reads {path}.{table}")
        cols = given[0][1]
        if len({c.lower() for c, _, _ in cols}) != len(cols):
            raise Refused(f"the schema of {table} names a column twice")
        types[table], required[table] = {}, set()
        for c, dt, constraints in cols:
            if any(isinstance(k.kind, exp.CollateColumnConstraint) for k in constraints):
                raise Refused(f"{table}.{c} has a collation: not supported here")
            types[table][c] = _spark_type(dt, f"{table}.{c}")
            if any(isinstance(k.kind, exp.NotNullColumnConstraint) and not k.kind.args.get("allow_null") for k in constraints):
                required[table].add(c)
    return types, required


_GUESS = {"integer": ("BIGINT", "INT"), "number": ("DOUBLE", "DECIMAL(18,4)"), "text": ("STRING", "STRING"),
          "boolean": ("BOOLEAN", "BOOLEAN"), "date": ("DATE", "DATE"), "timestamp": ("TIMESTAMP", "TIMESTAMP_NTZ")}


# ---------------------------------------------------------------- the check

def _result(verdict: str, status: str, detail: str, **more) -> dict:
    return dict(verdict=verdict, status=status, detail=detail, **more)


def verify_spark(old_text: str, new_text: str, schema_text: str | None = None, max_inputs: int = 200, seed: int = 1337,
                 ordered: bool = False, budget_s: float = 600) -> dict:
    """The same record shape as pgverify.verify_postgres: verdict, status (PASS, FAIL_DIVERGENCE, ORDER_DIVERGENCE, UNSURE,
    NEEDS_SCHEMA), detail, notes, and a counterexample when the queries differ on an input."""
    try:
        return _verify(old_text, new_text, schema_text, max_inputs, seed, ordered, budget_s)
    except NeedsSchema as exc:
        return _result("unverified", "NEEDS_SCHEMA", f"nothing was run: {exc}")
    except Refused as exc:
        return _result("unverified", "UNSURE", f"nothing was run: {exc}")
    except sparkrun.Unavailable as exc:
        return _result("error", "UNSURE", f"nothing was run: {exc}")
    except sparkrun.ResourceError as exc:
        return _result("unverified", "UNSURE", f"no verdict: {exc}")


def _swap(old_refs, new_refs) -> None:
    before, after = {t for _, t in old_refs}, {t for _, t in new_refs}
    gone, came = sorted(before - after), sorted(after - before)
    if gone and came:
        raise Refused(f"the new query reads {', '.join(came)} instead of {', '.join(gone)}: nothing here says whether those "
                      "hold the same rows")


_DB_NAME = re.compile(r"(?i)(\b(?:from|join)\s+)\$(\{)?([a-z_]\w*)(?(2)\})(?=\s*\.)")


def database_placeholders(sql: str) -> tuple[str, list[str]]:
    """`FROM $inventory.tables` / `JOIN ${schema}.t`: a database name filled in when the file is deployed. It is read as a
    database of that name, the same in both files. A placeholder anywhere else stays a parameter and is refused."""
    names = [m.group(3).lower() for m in _DB_NAME.finditer(sql)]
    if not names:
        return sql, []
    if "fw_ph_" in sql.lower():
        raise Refused("the text already uses the name fw_ph_, which this check needs")
    out = _DB_NAME.sub(lambda m: f"{m.group(1)}fw_ph_{m.group(3).lower()}", sql)
    texts = lambda q: [t.text for t in _tokens(q) if t.token_type.name == "STRING"]
    if texts(out) != texts(sql):
        raise Refused("a $ placeholder stands inside a quoted string")
    return out, names


def split_wrapper(sql: str) -> tuple[str, list]:
    """(the query inside `CREATE [OR REPLACE] [MATERIALIZED] VIEW|TABLE name ... AS`, the statement's head). The head is not
    run. A column list or a streaming table can change what is stored, so neither is accepted."""
    toks = _tokens(sql)
    if not toks or toks[0].text.lower() != "create":
        return sql, []
    for i, t in enumerate(toks):
        if t.token_type.name == "L_PAREN":
            break
        if t.text.lower() == "as" and i + 1 < len(toks):
            words = [x.text.lower() for x in toks[:i]]
            if {"view", "table", "materialized view"} & set(words) and not {"streaming", "function"} & set(words):
                head = [(x.token_type.name, sql[x.start:x.end + 1] if x.token_type.name == "STRING"
                         else " ".join(sql[x.start:x.end + 1].lower().split())) for x in toks[:i]]
                return sql[toks[i + 1].start:toks[-1].end + 1], head
            break
    return sql, []


def _verify(old_text, new_text, schema_text, max_inputs, seed, ordered, budget_s) -> dict:
    old, new = (t.strip().rstrip(";").rstrip() for t in (old_text, new_text))
    (old, old_head), (new, new_head) = split_wrapper(old), split_wrapper(new)
    if old_head != new_head:
        raise Refused("the CREATE statement around the query changed, and it is not run")
    (old, old_ph), (new, new_ph) = database_placeholders(old), database_placeholders(new)
    (old_refs, old_soft), (new_refs, new_soft) = review(old), review(new)
    if _same_text(old, new):
        return _result("equivalent", "PASS", "the queries are identical apart from comments and layout; nothing was run",
                       notes=["comment or layout change only"])
    _swap(old_refs, new_refs)
    paths: dict[str, set] = {}
    for path, table in old_refs + new_refs:
        paths.setdefault(table, set()).add(path)
    clash = sorted(t for t, ps in paths.items() if len(ps) > 1)
    if clash:
        raise Refused(f"table {clash[0]} is read under two different schema names")
    if not paths:
        raise Refused("the queries read no table, so there is nothing to vary")
    where = {t: next(iter(ps)) for t, ps in paths.items()}
    guessed, notes = not schema_text, []
    if schema_text:
        types, required = read_schema(schema_text, where)
        alt = types
    else:
        from fixwitness.standalone import InferenceError, infer_sql_schema
        try:
            # without comments: a dashboard title block with {{ }} in it is not templating
            bare = [" ".join(q[t.start:t.end + 1] for t in _tokens(q)) for q in (old, new)]
            kinds, _ = infer_sql_schema(*bare, dialect="databricks")
        except InferenceError as exc:
            raise NeedsSchema(str(exc)) from exc
        kinds = {t.lower(): cols for t, cols in kinds.items()}
        missing = sorted(t for t in where if t not in kinds)
        if missing:
            raise NeedsSchema(f"no columns known for table {missing[0]}")
        odd = [f"{t}.{c}" for t in where for c, k in kinds[t].items() if k not in _GUESS]
        if odd:
            raise NeedsSchema(f"the type of {odd[0]} cannot be guessed (pass --schema)")
        types, alt = ({t: {c: _GUESS[k][i] for c, k in kinds[t].items()} for t in where} for i in (0, 1))
        required = {}
        listed = "; ".join(f"{t}({', '.join(f'{c} {k}' for c, k in cols.items())})" for t, cols in types.items())
        notes.append(f"column types were GUESSED from the SQL (pass --schema for the real ones): {listed}")
    views = {t: (f"fw_{i}_{re.sub(r'[^a-z0-9]', '_', t)}" if where[t] else t) for i, t in enumerate(sorted(where))}
    schema = {t: {c: _kind(ty) for c, ty in cols.items()} for t, cols in types.items()}
    if old_ph or new_ph:
        notes.append("$" + ", $".join(sorted(set(old_ph + new_ph))) + " before a table name is taken to be one database, "
                     "the same for both files")
    soft = list(dict.fromkeys(old_soft + new_soft))
    if ordered and not all(_fully_ordered(_parse(q)[0]) for q in (old, new)):
        soft.append("row order was asked for, but the ORDER BY does not decide every tie")
    engine = sparkrun.Engine(types, alt, views, lambda q: localise(q, views), (old, new), Mode(True, "UTC"), budget_s)
    try:
        with nativeengine.using(engine):
            rec = _Check(engine, old, new, schema, required, guessed, soft, ordered, max_inputs, seed).verdict()
    finally:
        engine.close()
    import pyspark
    rec["engine"] = f"spark {pyspark.__version__} (local)"
    rec["queries_run"] = engine.queries
    rec["notes"] = [n for n in rec.get("notes", []) if n != "order not defined by the query"] + notes + [
        f"both queries run as written on {rec['engine']}, not on Databricks: Photon, Delta and other runtime versions are not tested"]
    if any(ty.startswith("DECIMAL") for cols in types.values() for ty in cols.values()):
        rec["notes"].append("generated decimals are rounded to the declared scale when they are stored")
    for k in ("format", "repro_sql", "versions"):
        rec.pop(k, None)   # proof replay and repro.sql run on DuckDB, which this verdict did not use
    rec["status"] = rec.get("status") or {"equivalent": "PASS", "different": "FAIL_DIVERGENCE"}.get(rec["verdict"], "UNSURE")
    return rec


class _Check:
    def __init__(self, engine, old, new, schema, required, guessed, soft, ordered, max_inputs, seed):
        self.e, self.old, self.new, self.schema, self.required = engine, old, new, schema, required
        self.guessed, self.soft, self.ordered, self.max_inputs, self.seed = guessed, soft, ordered, max_inputs, seed
        self.sorted = [self._has_order(q) for q in (old, new)]

    @staticmethod
    def _has_order(sql) -> bool:
        from sqlglot import exp
        tree = _parse(sql)[0]
        while isinstance(tree, exp.Subquery) and not tree.args.get("order"):
            tree = tree.this
        return tree.args.get("order") is not None

    def verdict(self) -> dict:
        from fixwitness import sqlequiv
        modes = [Mode(True, "UTC"), Mode(False, "UTC"), Mode(True, DST_ZONE), Mode(False, DST_ZONE)]
        stop = self._shapes(modes)
        if stop:
            return stop
        def shared_check():
            self.e.mode = modes[0]
            return sqlequiv.check_equivalence(self.old, self.new, self.schema, "databricks", "databricks", self.max_inputs,
                                              self.seed, self.ordered, prove=False, planner=True, require_coverage=True,
                                              literal_gate=True)
        # the shared generator makes the inputs; every setting is compared on them first, and only when all agree are the
        # shared check's coverage probes worth their time
        self.e.capturing = True
        rec = {"schema": self.schema, "seed": self.seed, "max_inputs": self.max_inputs, "ordered": self.ordered,
               "old": {"sql": self.old, "dialect": "databricks"}, "new": {"sql": self.new, "dialect": "databricks"}}
        try:
            shared_check()
        except sparkrun.Captured:
            pass
        self.e.capturing = False
        if not self.e.expected:
            return self._unsure(rec, "no inputs were generated")
        rec["inputs_run"] = len(self.e.expected)
        # every setting once; with ANSI mode on and with it off, one run has the input rows reversed
        runs = [(modes[0], False), (modes[1], True), (modes[2], True), (modes[3], False)]
        zoned = self._zone_matters()
        if self.guessed:
            runs.append((Mode(True, "UTC", alt_types=True), False))
        doubts: list[str] = []
        for mode, backward in runs:
            found, doubt = self._scan(mode, backward, mode.zone == "UTC" or zoned)
            if self.e.resource_error:
                return self._unsure(rec, f"a run stopped for a reason outside the queries: {self.e.resource_error}")
            if found and mode.alt_types:
                doubts.append("the answer depends on the column types, which were guessed (pass --schema)")
            elif found:
                got = self._confirm(mode, *found)
                if self.e.resource_error:
                    return self._unsure(rec, f"a run stopped for a reason outside the queries: {self.e.resource_error}")
                if isinstance(got, dict):
                    return {**rec, **got}
                doubts.append(got)
                break
            if doubt:
                doubts.append(doubt)
        if self.soft:
            return self._unsure(rec, f"no difference was found, but {self.soft[0]}")
        if doubts:
            return self._unsure(rec, doubts[0])
        swapped = changed_calls(self.old, self.new)
        if swapped:
            return self._unsure(rec, f"no difference on {len(self.e.expected)} generated inputs, but the functions used changed "
                                f"({', '.join(swapped[:4])}) and generated values may miss the few on which they differ")
        rec = shared_check()
        if self.e.resource_error:
            return self._unsure(rec, f"a run stopped for a reason outside the queries: {self.e.resource_error}")
        if rec["verdict"] == "different":   # every setting was scanned above and agreed: the two disagree, so say nothing
            return self._unsure(rec, "the runs of this check contradict each other")
        if rec["verdict"] != "equivalent":
            return rec
        rec["detail"] = (f"no difference on {len(self.e.expected)} generated inputs, each run with ANSI mode on and off, in UTC and "
                         f"{DST_ZONE}, and with the input rows reversed")
        return rec

    def _unsure(self, rec: dict, detail: str) -> dict:
        rec = {k: v for k, v in rec.items() if k not in ("counterexample", "order_divergence")}
        rec.update(verdict="unverified", status="UNSURE", detail=detail)
        return rec

    # ---- names and types, before any row

    def _shapes(self, modes) -> dict | None:
        """A result when the output columns settle it (or Spark rejects a query); None to go on."""
        all_modes = modes + ([Mode(True, "UTC", alt_types=True)] if self.guessed else [])
        shapes = []
        for m in all_modes:
            pair = []
            for side, q in (("old", self.old), ("new", self.new)):
                try:
                    pair.append(self.e.shape(q, m))
                except sparkrun.ResourceError:
                    raise
                except Exception as exc:
                    raise Refused(f"local Spark does not accept the {side} query ({m}): {str(exc)[:200]}") from exc
            shapes.append((m, *pair))
        for m, o, n in shapes:
            on, nn = [c for c, _ in o], [c for c, _ in n]
            if on == nn:
                continue
            if [c.lower() for c in on] == [c.lower() for c in nn]:
                raise Refused(f"only the case of output column names changed ({on} -> {nn}), and whether that matters depends on the reader")
            if len(on) == len(nn) and not all(re.fullmatch(r"\w+", c) for a, b in zip(on, nn) if a != b for c in (a, b)):
                raise Refused(f"the name Spark makes up for an unnamed output column changed ({on} -> {nn}): give it an alias")
            return _result("different", "FAIL_DIVERGENCE", f"output column names changed: {on} -> {nn}", notes=[])
        for m, o, n in shapes:
            odd = [f"{c} ({t[1:]})" for c, t in o + n if t.startswith("!")]
            if odd:
                raise Refused(f"output column {odd[0]}: values of this type are not compared here")
        for m, o, n in shapes:
            changed = [f"{c} {a} -> {b}" for (c, a), (_, b) in zip(o, n) if a != b]
            if changed:
                text = f"output column types changed: {', '.join(changed)} ({m})"
                if self.guessed:
                    raise Refused(f"{text}; the input types were guessed, so this may not be real (pass --schema)")
                return _result("different", "FAIL_DIVERGENCE", text, notes=[])
        return None

    def _zone_matters(self) -> bool:
        """False only when no value in either query can be a date or a time: a type like that comes from an input column, a
        typed literal, a cast or a function, and each of those leaves a word in the text. The session zone acts on nothing else."""
        from sqlglot import exp
        words = {t.text.lower() for q in (self.old, self.new) for t in _tokens(q)}
        timed = {c.lower() for cols in self.e.types.values() for c, ty in cols.items() if ty.startswith(("DATE", "TIMESTAMP"))}
        star = bool(timed) and any(isinstance(s.parent, (exp.Select, exp.Column)) for q in (self.old, self.new)
                                   for s in _parse(q)[0].find_all(exp.Star))
        return bool(star or words & (timed | _TIME_WORDS) or any(re.match(r"(date|time|interval)", w) for w in words))

    # ---- one setting over every input

    def _pair(self, rows, mode: Mode):
        self.e.mode = mode
        out = []
        for q in (self.old, self.new):
            try:
                out.append(("ok", self.e.run(q, self.schema, rows)))
            except Exception as exc:
                out.append(("error", f"{type(exc).__name__}: {exc}"[:300]))
        return out

    def _scan(self, mode: Mode, backward: bool, every_input: bool = True):
        """((input, backward, by order) that differs or None, why this setting does not support a PASS or None)."""
        from fixwitness import sqlequiv
        both = with_rows = 0
        ran = [0, 0]
        one_sided = order = None
        inputs = self.e.expected
        if not every_input:   # the zone cannot matter: a spread sample confirms it
            inputs = inputs[::max(1, len(inputs) // ZONE_SAMPLE)]
        if backward:
            inputs = [(inp, {t: rs[::-1] for t, rs in rows.items()}) for inp, rows in inputs]
        for at, (inp, rows) in enumerate(inputs):
            if at % CHUNK == 0:
                self.e.mode = mode
                self.e.prefetch([r for _, r in inputs[at:at + CHUNK]])
            o, n = self._pair(rows, mode)
            if self.e.resource_error:
                return None, None
            ran[0] += o[0] == "ok"
            ran[1] += n[0] == "ok"
            if o[0] != n[0]:
                one_sided = one_sided or inp
                continue
            if o[0] == "error":
                continue
            if sqlequiv.compare(o, n, self.ordered):
                return (inp, backward, False), None
            both += 1
            with_rows += bool(o[1].rows and n[1].rows)
            if any(self.sorted) and order is None and sqlequiv.compare(o, n, True):
                order = inp
        if one_sided is not None:
            if all(ran):
                return (one_sided, backward, False), None
            return None, f"one query fails on every input with {mode}, so nothing could be compared"
        if order is not None:
            if all(self.sorted):
                return (order, backward, True), None
            return None, "the same rows come back, but only one query has a final ORDER BY and their row orders differ"
        if both < sqlequiv.MIN_LEGAL_INPUTS or with_rows < MIN_ROW_INPUTS:
            return None, (f"no difference, but too little was exercised to say so: with {mode}, both queries ran on {both} inputs "
                          f"and returned rows on {with_rows}")
        return None, None

    # ---- is the difference real?

    def _confirm(self, mode: Mode, inp, backward: bool, by_order: bool):
        """The record of a real difference, or the reason it is not one."""
        from fixwitness import sqlequiv, whrules
        self.e.mode = mode
        run = (lambda q, tb: sqlequiv._run(q, "databricks", self.schema, tb))
        tables = {t: (list(reversed(r)) if backward else list(r)) for t, r in inp.tables.items() if t in self.schema}
        ordered = self.ordered or by_order
        assert not whrules.rows_reversed()
        small = sqlequiv._shrink(self.schema, tables, self.old, self.new, "databricks", "databricks", ordered)
        o, n = run(self.old, small), run(self.new, small)
        why = sqlequiv.compare(o, n, ordered)
        if not why:
            return "a difference did not repeat when it was run again"
        if any(r[c] is None for t, cols in self.required.items() for c in cols for r in small.get(t, [])):
            return "the queries differ only when a column declared NOT NULL holds NULL"
        if by_order and not (self.e.strict_total_order(self.old, o[1]) and self.e.strict_total_order(self.new, n[1])):
            return "the same rows come back in a different order, and the final ORDER BY does not decide every tie"
        rows = {t: [tuple(r[c] for c in self.schema[t]) for r in small.get(t, [])] for t in self.schema}
        order_free = self._holds_for_every_order(rows, mode, ordered)
        if order_free is not True:
            return order_free
        if self.guessed:
            if "error" in (o[0], n[0]):
                return f"{why}; the column types were guessed, so this may not be real (pass --schema)"
            ao, an = self._pair(rows, Mode(mode.ansi, mode.zone, alt_types=True))
            if "error" in (ao[0], an[0]) or not sqlequiv.compare(ao, an, ordered):
                return "the queries differ with one guess of the column types and not with another (pass --schema)"
        ce = {"label": inp.label + (", rows reversed" if backward else ""),
              "tables": {t: sqlequiv._csv(self.schema[t], r).decode() for t, r in small.items()},
              "old_result": o[1] if isinstance(o[1], str) else sqlequiv._table_csv(o[1]),
              "new_result": n[1] if isinstance(n[1], str) else sqlequiv._table_csv(n[1]), "why": why, "setting": str(mode)}
        if by_order:
            return _result("different", "ORDER_DIVERGENCE", f"the same rows come back in a different order ({mode})", counterexample=ce)
        return _result("different", "FAIL_DIVERGENCE", f"{why} ({mode})", counterexample=ce)

    def _holds_for_every_order(self, rows: dict, mode: Mode, ordered: bool):
        """True when no order of the input rows makes the old query return what the new one returns in some other order."""
        from fixwitness import sqlequiv
        ways = [list(dict.fromkeys(itertools.permutations(rs))) if len(rs) <= 5 else None for rs in rows.values()]
        total = 1
        for w in ways:
            total = total * len(w) if w and total else 0
        if not total or total > MAX_ORDERS:
            if self.soft:
                return f"the queries differ, but {self.soft[0]}, and there are too many row orders to rule that out"
            orders = [rows, {t: rs[::-1] for t, rs in rows.items()}]
        else:
            orders = [dict(zip(rows, map(list, combo))) for combo in itertools.product(*ways)]
        olds, news = zip(*(self._pair(r, mode) for r in orders))
        for a in olds:
            for b in news:
                if a[0] == b[0] and (a[0] == "error" or not sqlequiv.compare(a, b, ordered)):
                    return "the queries differ for one order of the input rows and agree for another: " + (
                        self.soft[0] if self.soft else "the result depends on row order")
        return True
