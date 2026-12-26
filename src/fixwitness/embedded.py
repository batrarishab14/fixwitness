"""Check the SQL inside a changed Python file (Airflow DAGs, scripts that use hooks): `check_py(old, new, dialect)`.

SAME means: the two files have the same Python syntax tree except for SQL strings, and every SQL string that changed was
run against its old version and found equal. The strings are matched by their position in the tree, never by their text.
Anything that cannot be shown to be the whole SQL an engine runs is UNVERIFIED, with the reason.

What a SQL string may be: the whole sql= / bql= / hql= / query= argument of a known operator or hook call, or a name bound
once and used only there. A `{table}` in an f-string is taken as a plain table name (the result holds for any such name).
Airflow's date macros ('{{ ds }}' and friends) are replaced by several dates in turn, and the two must agree on each one.
In a script of several statements, or an INSERT ... SELECT, only the one SELECT that changed is run, on arbitrary table
contents, so what the other statements put in the tables cannot make a SAME wrong.
"""
from __future__ import annotations

import ast
import json
import re
import time
from dataclasses import dataclass, field
from datetime import date, timedelta

from fixwitness import pysql

# class name -> (engine, None when the class does not say which)
_OPERATORS = {
    "PostgresOperator": "postgres?", "RedshiftSQLOperator": "redshift", "RedshiftDataOperator": "redshift",
    "SnowflakeOperator": "snowflake", "SnowflakeSqlApiOperator": "snowflake", "SnowflakeCheckOperator": "snowflake",
    "SnowflakeValueCheckOperator": "snowflake",
    "BigQueryOperator": "bigquery", "BigQueryExecuteQueryOperator": "bigquery", "BigQueryCheckOperator": "bigquery",
    "BigQueryValueCheckOperator": "bigquery",
    "DatabricksSqlOperator": "databricks", "SparkSqlOperator": "spark", "HiveOperator": "hive",
    "MySqlOperator": "mysql", "MsSqlOperator": "tsql", "OracleOperator": "oracle", "SqliteOperator": "sqlite",
    "TrinoOperator": "trino", "PrestoOperator": "presto", "AthenaOperator": "athena", "AWSAthenaOperator": "athena",
    "ClickHouseOperator": "clickhouse", "DuckDBOperator": "duckdb",
    "SQLExecuteQueryOperator": None, "SQLCheckOperator": None, "SQLValueCheckOperator": None, "CheckOperator": None,
    "ValueCheckOperator": None, "SQLThresholdCheckOperator": None, "BranchSQLOperator": None, "SqlSensor": None,
}
_HOOKS = {
    "PostgresHook": "postgres?", "RedshiftSQLHook": "redshift", "SnowflakeHook": "snowflake", "BigQueryHook": "bigquery",
    "DatabricksSqlHook": "databricks", "MySqlHook": "mysql", "MsSqlHook": "tsql", "OracleHook": "oracle",
    "SqliteHook": "sqlite", "TrinoHook": "trino", "PrestoHook": "presto", "DuckDBHook": "duckdb",
    "ClickHouseHook": "clickhouse",
}
_SQL_ARGS = ("sql", "bql", "hql", "query")
_HOOK_METHODS = {"get_records", "get_first", "get_pandas_df", "get_df", "run"}
_READERS = {"read_sql", "read_sql_query"}
_ALIASES = {"postgresql": "postgres", "pg": "postgres", "mssql": "tsql", "sqlserver": "tsql", "sparksql": "spark"}
_PG_CONN = re.compile(r"(?:^|[^a-z])(?:postgres|postgresql|pg)(?:[^a-z]|$)", re.I)
_SQL_WORDS = {"select", "with", "insert", "merge", "create", "update", "delete", "replace", "drop", "truncate", "begin", "set",
              "use", "alter", "call", "copy", "explain", "grant", "analyze", "vacuum", "commit", "start", "declare", "refresh",
              "optimize", "unload", "execute", "do", "if"}
_RAW_SQL = re.compile(r"\bselect\b[\s\S]+?\bfrom\b|\binsert\s+(?:into|overwrite)\b|\bmerge\s+into\b", re.I)


class Refused(Exception):
    """No verdict, with the reason."""


# ---------------------------------------------------------------- finding the SQL in the Python tree

@dataclass
class Slot:
    node: ast.AST                    # the Constant or JoinedStr that holds the SQL
    owner: str                       # function (or module) the call is in
    task: str                        # operator or hook method, with its task_id or the bound name
    engine: str | None               # engine the class names; "postgres?" may also be Redshift
    pg_conn: bool = False
    is_operator: bool = False        # Airflow renders Jinja only in operator arguments
    legacy: str | None = None        # BigQuery call that may run legacy SQL
    text: str = ""
    exprs: tuple = ()
    refused: str | None = None
    call_refused: str | None = None

    @property
    def key(self):
        return self.owner, self.task


@dataclass
class _File:
    tree: ast.Module
    slots: dict = field(default_factory=dict)       # id(node) -> Slot
    rejected: dict = field(default_factory=dict)    # id(node) -> why its SQL is not a slot
    has_sql: bool = False


def _starts_like_sql(text: str) -> bool:
    t = re.sub(r"^(?:\s+|--[^\n]*(?:\n|$)|#[^\n]*(?:\n|$)|/\*[\s\S]*?\*/|\()+", "", text)
    m = re.match(r"[A-Za-z]+", t)
    return bool(m and m.group(0).lower() in _SQL_WORDS and re.search(r"\s", t.strip()) and not text.strip().lower().endswith(".sql"))


def _const_text(node) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(str(v.value) if isinstance(v, ast.Constant) else "x" for v in node.values)
    return ""


def _any_sql(node) -> bool:
    return any(_starts_like_sql(_const_text(n)) or _RAW_SQL.search(_const_text(n)) for n in ast.walk(node))


def _kw(call: ast.Call, name: str):
    return next((k.value for k in call.keywords if k.arg == name), None)


def _func_name(call: ast.Call) -> str:
    return call.func.id if isinstance(call.func, ast.Name) else call.func.attr if isinstance(call.func, ast.Attribute) else ""


def _is_none(node) -> bool:
    return node is None or isinstance(node, ast.Constant) and node.value is None


def _query_job(conf) -> dict | None:
    """The `configuration["query"]` settings of a BigQueryInsertJobOperator, when both dictionaries are written out with
    plain distinct keys (no ** and no computed key, which could replace the query). None otherwise."""
    def literal(node):
        if not isinstance(node, ast.Dict) or not all(isinstance(k, ast.Constant) and isinstance(k.value, str) for k in node.keys):
            return None
        keys = [k.value for k in node.keys]
        return dict(zip(keys, node.values)) if len(set(keys)) == len(keys) else None
    outer = literal(conf)
    inner = literal(outer.get("query")) if outer else None
    return inner if inner and "query" in inner else None


def _sql_outside_slots(f: _File) -> list:
    """Every string that looks like SQL and is not the SQL of a recognised call, as written."""
    return sorted(ast.dump(n) for n in ast.walk(f.tree)
                  if isinstance(n, (ast.Constant, ast.JoinedStr)) and id(n) not in f.slots and _starts_like_sql(_const_text(n)))


def _scan(source: str) -> _File:
    tree = ast.parse(source)
    f = _File(tree)
    parents = {c: n for n in ast.walk(tree) for c in ast.iter_child_nodes(n)}
    # names that do not mean Airflow's class here: defined in this file, or imported from outside airflow
    foreign = {n.name for n in ast.walk(tree) if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}
    # every place a name is bound, and every place it is read, in the whole file (scopes are not told apart: stricter)
    binds: dict[str, list] = {}
    loads: dict[str, int] = {}
    dynamic = False
    default_parameters = False
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom):
            for a in n.names:
                binds.setdefault(a.asname or a.name, []).append(n)
                if not (n.module or "").startswith("airflow") or n.level or a.asname not in (None, a.name):
                    foreign.add(a.asname or a.name)
        elif isinstance(n, ast.Import):
            for a in n.names:
                binds.setdefault((a.asname or a.name).split(".")[0], []).append(n)
        elif isinstance(n, ast.Name):
            if isinstance(n.ctx, ast.Load):
                loads[n.id] = loads.get(n.id, 0) + 1
                dynamic |= n.id in ("globals", "locals", "vars", "exec", "eval")
            else:
                binds.setdefault(n.id, []).append(n)
                foreign.add(n.id)
        elif isinstance(n, ast.arg):
            binds.setdefault(n.arg, []).append(n)
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            binds.setdefault(n.name, []).append(n)
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            for name in n.names:
                binds.setdefault(name, []).append(n)
        elif isinstance(n, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)) and n.name:
            binds.setdefault(n.name, []).append(n)
        elif isinstance(n, ast.MatchMapping) and n.rest:
            binds.setdefault(n.rest, []).append(n)
        elif isinstance(n, ast.Dict):
            default_parameters |= any(isinstance(k, ast.Constant) and k.value == "parameters" for k in n.keys)

    macros_overridden = any(isinstance(n, ast.keyword) and n.arg in ("user_defined_macros", "user_defined_filters",
                                                                    "jinja_environment_kwargs") for n in ast.walk(tree))

    def airflows(call: ast.Call) -> bool:
        """The class called is Airflow's: `X(...)` with X not from elsewhere, or `mod.X(...)` with mod imported from airflow."""
        if isinstance(call.func, ast.Name):
            return call.func.id not in foreign
        root = call.func
        while isinstance(root, ast.Attribute):
            root = root.value
        b = binds.get(root.id, []) if isinstance(root, ast.Name) else []
        return bool(b) and all(isinstance(x, ast.ImportFrom) and (x.module or "").startswith("airflow") and not x.level or
                               isinstance(x, ast.Import) and all(a.name.startswith("airflow") for a in x.names) for x in b)

    def scope_of(node):
        n = parents.get(node)
        while n is not None and not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda, ast.Module)):
            n = parents.get(n)
        return n

    def owner_of(node) -> str:
        parts, n = [], node
        while n in parents:
            n = parents[n]
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                parts.append(n.name)
        return ".".join(reversed(parts)) or "module"

    def assigned_value(name: str):
        """The value of the only binding of `name` (a plain `name = value` in a function or the module), or None."""
        b = binds.get(name, [])
        if len(b) != 1 or not isinstance(b[0], ast.Name):
            return None
        st = parents.get(b[0])
        plain = isinstance(st, ast.Assign) and st.targets == [b[0]] or isinstance(st, ast.AnnAssign) and st.target is b[0]
        return st.value if plain and st.value is not None and not isinstance(scope_of(st), ast.ClassDef) else None

    def hook_class(node):
        """(engine, conn is clearly Postgres) of a hook object, or None."""
        if isinstance(node, ast.Call):
            name = _func_name(node)
            return (_HOOKS[name], _pg_conn(node)) if name in _HOOKS and airflows(node) else None
        if isinstance(node, ast.Name):
            found = set()
            for b in binds.get(node.id, []):
                st = parents.get(b)
                got = hook_class(st.value) if isinstance(st, ast.Assign) and st.targets == [b] and isinstance(st.value, ast.Call) else None
                found.add(got)
            return found.pop() if len(found) == 1 else None
        return None

    for call in [n for n in ast.walk(tree) if isinstance(n, ast.Call)]:
        name = _func_name(call)
        arg, engine, pg, operator, why, job = None, None, False, False, None, None
        extra = list(call.args)
        if name == "BigQueryInsertJobOperator" and airflows(call):
            job = _query_job(_kw(call, "configuration"))
            if job is None or call.args:
                continue
            operator, engine, extra = True, "bigquery", []
            arg = job.get("query")
        elif name in _OPERATORS and airflows(call):
            operator, engine, pg = True, _OPERATORS[name], _pg_conn(call)
            given = [k for k in call.keywords if k.arg in _SQL_ARGS]
            arg = given[0].value if len(given) == 1 and not call.args else None
            extra = []
        elif isinstance(call.func, ast.Attribute):
            recv = call.func.value
            rname = recv.id if isinstance(recv, ast.Name) else recv.attr if isinstance(recv, ast.Attribute) else ""
            hook = hook_class(recv)
            if name in _HOOK_METHODS and (hook or name not in ("run", "get_df")):
                engine, pg = hook or (None, False)
            elif name in _READERS:
                extra = extra[:1] + extra[2:]     # the second one is the connection
            elif name == "sql" and rname == "spark":
                engine = "spark"
            elif name == "execute" and rname in ("cur", "cursor"):
                pass
            else:
                continue
            arg = extra[0] if extra else next((v for v in (_kw(call, a) for a in _SQL_ARGS) if v is not None), None)
            extra = [a for a in extra[1:] if not (isinstance(a, ast.Constant) and (a.value is None or isinstance(a.value, bool)))]
            if name == "sql" and call.keywords:
                why = "spark.sql(...) has arguments that are filled into the SQL"
        else:
            continue
        if arg is None:
            continue
        if any(k.arg is None for k in call.keywords) or any(isinstance(a, ast.Starred) for a in call.args):
            why = "the call takes **kwargs or *args, which may hold query parameters"
        elif not _is_none(_kw(call, "parameters")) or not operator and not _is_none(_kw(call, "params")) or extra:
            why = "the call passes query parameters to the database driver"
        elif operator and default_parameters:
            why = 'a dictionary in this file sets "parameters", which may be passed to the database driver'
        elif operator and macros_overridden:
            why = "the DAG defines its own Jinja macros, filters or Jinja settings"
        elif job and ("queryParameters" in job or "parameterMode" in job):
            why = "the BigQuery job passes query parameters, whose values are not in the SQL"
        bound = ""
        value = arg
        if isinstance(arg, ast.Name):
            bound = arg.id
            value = assigned_value(bound)
            if value is None or loads.get(bound) != 1 or dynamic or not isinstance(value, (ast.Constant, ast.JoinedStr)):
                reason = f"the SQL name `{bound}` is bound more than once, used elsewhere, or not a plain string"
                for b in binds.get(bound, []):
                    f.rejected[id(getattr(parents.get(b), "value", None) or b)] = reason
                f.has_sql |= any(_any_sql(parents.get(b, b)) for b in binds.get(bound, []) if isinstance(b, ast.Name))
                continue
        if not isinstance(value, (ast.Constant, ast.JoinedStr)) or not _const_text(value):
            f.rejected[id(value)] = "the SQL argument is computed (concatenation, .format, %, a call or a list), not one plain string"
            continue
        if not _starts_like_sql(_const_text(value)):
            continue
        task = _kw(call, "task_id")
        label = task.value if isinstance(task, ast.Constant) else bound or ""
        slot = Slot(value, owner_of(call), f"{name}({label})", engine, pg, operator, call_refused=why)
        if engine == "bigquery":
            leg = job.get("useLegacySql") if job else _kw(call, "use_legacy_sql")
            if not (isinstance(leg, ast.Constant) and leg.value is False) and \
                    not re.match(r"\s*#standardsql\b", _const_text(value), re.I):
                slot.legacy = "this BigQuery call may run legacy SQL (use_legacy_sql=False is not set in the call)" if not job \
                    else "this BigQuery job may run legacy SQL (useLegacySql: False is not set in its query settings)"
        if isinstance(value, ast.JoinedStr):
            text, exprs, ph, bad = pysql._fstring(value)
            if not bad and "literal" in ph.values():
                bad = "an f-string value inside a quoted string: its run-time value is unknown and one made-up value proves nothing"
            if not bad:
                bad = _not_table_names(value, binds, parents)
            slot.text, slot.exprs, slot.refused = text or "", tuple(sorted(exprs)), bad
        else:
            slot.text = value.value
        if not slot.refused:
            slot.refused = pysql.marker_problem(slot.text)
        if id(value) in f.slots:      # cannot happen for a name used once; kept so that one text never stands for two calls
            slot.refused = "one SQL text is used by several calls"
        f.slots[id(value)] = slot
    f.has_sql = f.has_sql or bool(f.slots) or bool(pysql.extract(source)) or any(
        _any_sql(n) for n in ast.walk(tree) if id(n) in f.rejected)
    return f


def _not_table_names(node: ast.JoinedStr, binds, parents) -> str | None:
    """A placeholder whose name is visibly bound to a string that is not a plain table name."""
    for p in node.values:
        if isinstance(p, ast.FormattedValue) and isinstance(p.value, ast.Name):
            for b in binds.get(p.value.id, []):
                v = getattr(parents.get(b), "value", None) if isinstance(b, ast.Name) else None
                if isinstance(v, ast.Constant) and not (isinstance(v.value, str) and re.fullmatch(r"[\w.`\"-]+", v.value)):
                    return f"{{{p.value.id}}} is not a plain table name"
    return None


def _pg_conn(call: ast.Call) -> bool:
    for name in ("postgres_conn_id", "conn_id"):
        v = _kw(call, name)
        if isinstance(v, ast.Constant) and isinstance(v.value, str):
            return bool(_PG_CONN.search(v.value)) and "redshift" not in v.value.lower()
    return False


# ---------------------------------------------------------------- comparing the two trees

def _walk_pair(a, b, fa: _File, fb: _File, pairs: list, reasons: list) -> bool:
    """True when the trees are the same outside SQL slots at the same position. Fills `pairs`, and `reasons` for known non-slots."""
    sa, sb = fa.slots.get(id(a)), fb.slots.get(id(b))
    if sa and sb:
        pairs.append((sa, sb))
        return True
    if isinstance(a, ast.AST) and isinstance(b, ast.AST):
        same = type(a) is type(b) and all(
            [_walk_pair(getattr(a, k, None), getattr(b, k, None), fa, fb, pairs, reasons) for k in a._fields if k != "kind"])
    elif isinstance(a, list) and isinstance(b, list):
        same = len(a) == len(b) and all([_walk_pair(x, y, fa, fb, pairs, reasons) for x, y in zip(a, b)])
    else:
        return type(a) is type(b) and repr(a) == repr(b)
    if not same:
        why = fa.rejected.get(id(a)) or fb.rejected.get(id(b))
        if why and why not in reasons:
            reasons.append(why)
    return same


def _pairs_by_key(fa: _File, fb: _File) -> list:
    """Pairs of the same task in files whose Python differs: only keys that are unique on both sides."""
    def table(f):
        t: dict = {}
        for s in f.slots.values():
            t.setdefault(s.key, []).append(s)
        return t
    ta, tb = table(fa), table(fb)
    return [(ta[k][0], tb[k][0]) for k in ta if len(ta[k]) == 1 and len(tb.get(k, [])) == 1 and not k[1].endswith("()")]


# ---------------------------------------------------------------- Airflow date macros

_MACRO = re.compile(r"\{\{\s*(ds|ds_nodash|next_ds|next_ds_nodash|data_interval_(?:start|end)\s*\|\s*(?:ds|ds_nodash))\s*\}\}")
# (date, days to the end of the interval): one of each weekday, and mid-month, month start, year end, leap day, month end,
# year start (ISO week 53), last day of a leap year
_DATES = [date(2024, 5, 15), date(2024, 7, 1), date(2023, 12, 31), date(2024, 2, 29), date(2024, 8, 31), date(2021, 1, 1),
          date(2024, 12, 31)]
_WIDE_DATES = (date(2024, 5, 15), date(2024, 7, 1), date(2024, 8, 31))
_DATE_IN_TEXT = re.compile(r"(?<!\d)((?:19|20)\d\d)(?:-?([01]\d)-?([0-3]\d))?(?!\d)")


def _macro(m) -> tuple[str, bool]:
    """(variable, without dashes)."""
    src = re.sub(r"\s+", "", m.group(1))
    var = {"ds": "ds", "ds_nodash": "ds", "next_ds": "next", "next_ds_nodash": "next"}.get(src)
    return var or ("start" if "start" in src else "end"), src.endswith("nodash")


def _macros(text: str) -> set:
    return {_macro(m) for m in _MACRO.finditer(text)}


def _render(text: str, day: date, gap: int) -> str:
    def value(m):
        var, nodash = _macro(m)
        d = day + timedelta(days=gap) if var in ("next", "end") else day
        return d.strftime("%Y%m%d") if nodash else d.isoformat()
    return _MACRO.sub(value, text)


def _sentinel(text: str) -> tuple[str, list]:
    marks: list = []

    def value(m):
        var, nodash = _macro(m)
        marks.append(f"fwjinja_{var}{'_n' if nodash else ''}")
        return marks[-1]
    return _MACRO.sub(value, text), marks


def _runs(old: str, new: str) -> list[tuple[date | None, int]]:
    """The macro values to try, as (date, interval length)."""
    vars_ = {v for v, _ in _macros(old) | _macros(new)}
    if not vars_:
        return [(None, 0)]
    if {"ds", "start"} <= vars_ or {"next", "end"} <= vars_:
        raise Refused("ds and data_interval_start (or next_ds and data_interval_end) in one query: they can be different dates")
    near = set()
    for text in (_MACRO.sub("", old), _MACRO.sub("", new)):
        for y, m, d in _DATE_IN_TEXT.findall(text):
            try:
                near.add(date(int(y), int(m or 1), int(d or 1)))
            except ValueError:
                pass
    if len(near) > 2:
        raise Refused("the SQL holds a run date and more than two fixed dates: too many orders of those dates to try")
    days = _DATES + [n + timedelta(days=k) for n in sorted(near) for k in (-1, 0, 1)]
    runs = [(d, 1) for d in dict.fromkeys(days)]
    if len(vars_) == 2:
        runs += [(_DATES[0], 7), (_DATES[0], 31), (_DATES[0], 0)]
    return runs


# ---------------------------------------------------------------- one statement out of a script

def _toks(sql: str, dialect: str) -> list:
    import sqlglot
    try:
        return sqlglot.Dialect.get_or_raise(dialect).tokenize(sql)
    except Exception as exc:
        raise Refused(f"could not read the SQL as {dialect}: {str(exc).splitlines()[0][:160]}") from exc


def _raw(toks: list, sql: str) -> tuple:
    """Tokens exactly as written: comments and spacing are dropped, nothing else (not even case) is."""
    return tuple(sql[t.start:t.end + 1] for t in toks)


def _split(sql: str, dialect: str) -> list[list]:
    out, cur = [], []
    for t in _toks(sql, dialect):
        if t.token_type.name == "SEMICOLON":
            out.append(cur)
            cur = []
        else:
            cur.append(t)
    return [s for s in out + [cur] if s]


def _words(stmt: list) -> list[str]:
    return [t.text.lower() if t.token_type.name not in ("STRING", "IDENTIFIER") else "'" for t in stmt]


def _check_other(stmt: list) -> None:
    """A statement around the changed one: only kinds that act on tables, never ones that change how the SELECT is read."""
    w = _words(stmt)
    if w[0] in ("begin", "commit", "end", "start"):
        if len(w) > 2 or w[1:] and w[1] not in ("transaction", "work"):
            raise Refused("the script holds a BEGIN block")
        return
    if w[0] == "create" and not ({"temp", "temporary", "function", "procedure", "volatile", "macro"} & set(w)) and {"table", "view"} & set(w[:6]):
        return
    if w[0] in ("delete", "truncate", "insert", "update", "analyze", "vacuum", "comment", "grant") and "set_config" not in w:
        return
    if w[0] == "drop" and len(w) > 2 and w[1] in ("table", "view"):
        return
    raise Refused(f"the script holds {' '.join(w[:3]).upper()}, which may change how the query runs")


def _depths(stmt: list):
    d = 0
    for t in stmt:
        n = t.token_type.name
        if n == "R_PAREN":
            d -= 1
        yield d
        if n == "L_PAREN":
            d += 1


def _body_start(stmt: list) -> tuple[int, str]:
    """(index of the first token of the SELECT, "query" | "insert" | "create")."""
    w, depth = _words(stmt), list(_depths(stmt))
    if w[0] in ("select", "with", "("):
        return 0, "query"
    if w[0] == "insert":
        i = 1
        if w[i:i + 1] not in (["into"], ["overwrite"]):
            raise Refused("this form of INSERT is not supported")
        i += 1
        while w[i:i + 1] and w[i] in ("into", "table"):
            i += 1
        j = i + 1
        while j + 1 < len(w) and w[j] == ".":     # a.b.c
            j += 2
        if j < len(w) and w[j] == "partition" and j + 1 < len(w) and w[j + 1] == "(":
            j = _close(w, depth, j + 1) + 1
        if j + 1 < len(w) and w[j] == "(" and w[j + 1] not in ("select", "with", "("):
            j = _close(w, depth, j) + 1
        if j >= len(w) or w[j] not in ("select", "with"):
            raise Refused("only INSERT INTO table [(columns)] SELECT ... is supported")
        for k in range(j, len(w)):
            if depth[k] == 0 and (w[k] == "returning" or w[k] in ("conflict", "duplicate") and w[k - 1] == "on"):
                raise Refused("INSERT with ON CONFLICT, ON DUPLICATE KEY or RETURNING")
        return j, "insert"
    if w[0] == "create":
        k = next((k for k in range(1, len(w)) if depth[k] == 0 and w[k] == "as"), None)
        head = set(w[:k or 0])
        if k is None or k + 1 >= len(w) or not {"table", "view"} & head or {"temp", "temporary", "function", "procedure", "volatile"} & head:
            raise Refused("only CREATE TABLE/VIEW ... AS SELECT (not temporary) is supported")
        return k + 1, "create"
    raise Refused(f"the changed statement is {w[0].upper()}, not a SELECT, INSERT ... SELECT or CREATE TABLE ... AS")


def _close(w: list, depth: list, i: int) -> int:
    for k in range(i + 1, len(w)):
        if w[k] == ")" and depth[k] == depth[i]:
            return k
    raise Refused("unbalanced parentheses")


@dataclass
class _Body:
    old: str
    new: str
    kind: str
    written: set                      # tables other statements of the script write


def _written(stmts: list, skip: int, sql: str) -> set:
    """Last name parts of every table named in a statement that writes (over-counts: only used to hold back a DIFFERS)."""
    out: set = set()
    for i, s in enumerate(stmts):
        if i != skip and _words(s)[0] not in ("select", "with", "begin", "commit"):
            out |= {t.text.lower().split(".")[-1].strip('`"') for t in s if t.token_type.name in ("VAR", "IDENTIFIER")
                    or re.fullmatch(r"\w+", t.text)}
    return out


def _isolate(old: str, new: str, dialect: str) -> _Body | None:
    """The one SELECT that changed; None when the two texts differ only in comments and layout."""
    so, sn = _split(old, dialect), _split(new, dialect)
    if not so or not sn or len(so) != len(sn):
        raise Refused("the number of SQL statements changed")
    if re.search(r"/\*[!+]", old + new):
        raise Refused("a comment that the engine reads (/*! or a hint)")
    diff = [i for i, (a, b) in enumerate(zip(so, sn)) if _raw(a, old) != _raw(b, new)]
    if not diff:
        return None
    if len(diff) > 1:
        raise Refused("more than one SQL statement of the script changed")
    i = diff[0]
    for j, s in enumerate(so):
        if j != i:
            _check_other(s)
    a, b = so[i], sn[i]
    (ia, ka), (ib, kb) = _body_start(a), _body_start(b)
    if ka != kb or _raw(a[:ia], old) != _raw(b[:ib], new):
        raise Refused("the INSERT or CREATE head changed (table, columns or options), and it is not run")
    if ka == "create" and any(_words(s)[0] != "drop" for j, s in enumerate(so) if j != i):
        raise Refused("CREATE TABLE ... AS is only supported alone or after DROP TABLE/VIEW")
    return _Body(old[a[ia].start:a[-1].end + 1], new[b[ib].start:b[-1].end + 1], ka, _written(so, i, old))


# ---------------------------------------------------------------- what may run

_FOLDS = {"postgres", "redshift", "snowflake", "oracle", "trino", "presto", "athena", "duckdb", "sqlite", "databricks", "spark", "hive"}
_MORE_VOLATILE = {"getdate", "sysdate", "systimestamp", "sysdatetime", "getutcdate", "newid", "rand", "randn", "uuid", "uuid_string",
                  "generate_uuid", "today", "yesterday", "curdate", "curtime", "unix_timestamp", "current_datetime", "random",
                  "monotonically_increasing_id", "any_value", "first", "last", "arbitrary", "collect_list", "collect_set", "first_value_ignore",
                  "session_user", "current_role", "last_query_id", "seq4", "seq8", "rownum"}
_PICKY = ("AnyValue", "First", "Last", "Rand", "Randn", "Uuid", "UnixTimestamp", "SessionUser")


def _check_body(sql: str, dialect: str, marks: list) -> tuple[set, set]:
    """Refuse a body whose result is not fixed by its tables. Returns (full names of tables read, quoted identifiers)."""
    import sqlglot
    from sqlglot import exp
    from sqlglot.optimizer.scope import traverse_scope
    from fixwitness import pgverify
    try:
        trees = [t for t in sqlglot.parse(sql, read=dialect) if t is not None]
    except Exception as exc:
        raise Refused(f"could not read the SQL as {dialect}: {str(exc).splitlines()[0][:160]}") from exc
    if len(trees) != 1 or not isinstance(trees[0], exp.Query):
        raise Refused("the changed statement does not hold one plain SELECT")
    tree = trees[0]
    for node in tree.walk():
        kind = type(node).__name__
        if isinstance(node, (exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Command, exp.Into, exp.Lock, exp.Create, exp.Drop, exp.Alter)):
            raise Refused(f"the query holds {kind.upper()}: only reading is supported")
        if isinstance(node, (exp.Placeholder, exp.Parameter, exp.SessionParameter)):
            raise Refused("the query holds a parameter whose value is unknown")
        name = ""
        if isinstance(node, exp.Anonymous):
            name = str(node.this).lower()
        elif isinstance(node, exp.Func):
            name = node.sql_name().lower()
        elif isinstance(node, exp.Column) and not node.table and not node.this.args.get("quoted") and \
                node.name.lower() in ("sysdate", "systimestamp", "rownum", "current_date", "current_timestamp", "current_user"):
            name = node.name.lower()
        if name in pgverify._VOLATILE or name in _MORE_VOLATILE or kind.startswith("Current") or kind in _PICKY:
            raise Refused(f"{name or kind}: its value depends on when or how the query runs")
        if (isinstance(node, (exp.ArrayAgg, exp.GroupConcat)) or name in pgverify._UNORDERED_AGG) and \
                not node.find(exp.Order) and not isinstance(node.parent, exp.WithinGroup):
            raise Refused("an aggregate that joins values without ORDER BY: the result order is not defined")
        if isinstance(node, exp.Literal) and node.is_string:
            if node.this.strip().lower() in ("now", "today", "tomorrow", "yesterday"):
                raise Refused(f"'{node.this}': its value depends on when the query runs")
            if node.this in marks:
                _check_run_date_use(node, exp)
        if isinstance(node, exp.Identifier) and "fw_t" in node.name.lower() and not (
                isinstance(node.parent, exp.Table) or isinstance(node.parent, exp.Dot) and node.find_ancestor(exp.Table)):
            raise Refused("an f-string value is used as something other than a table name")
    fold = dialect in _FOLDS
    names, quoted = set(), {n.name for n in tree.find_all(exp.Identifier) if n.args.get("quoted")}
    try:
        for scope in traverse_scope(tree):
            for src in scope.sources.values():
                if isinstance(src, exp.Table) and src.name:
                    parts = [p for p in src.parts if isinstance(p, exp.Identifier)]
                    names.add(tuple(p.name.lower() if fold and not (p.args.get("quoted") and p.name != p.name.lower()) else p.name
                                    for p in parts))
    except Exception as exc:
        raise Refused(f"could not work out which tables the query reads: {exc}"[:200]) from exc
    return names, quoted


def _check_run_date_use(node, exp) -> None:
    """A run date must be compared with table data. A test on the run date alone splits the calendar in ways that a few dates
    cannot show, so it is refused."""
    child, up = node, node.parent
    while up is not None and not isinstance(up, (exp.Select, exp.Subquery, exp.SetOperation)):
        if isinstance(up, (exp.Greatest, exp.Least, exp.Nullif)) or isinstance(up, exp.Case) and up.this is child or \
                type(up).__name__ in ("DecodeCase", "Decode"):
            raise Refused("the run date goes through GREATEST, LEAST, NULLIF or CASE, so a few dates cannot stand for all")
        if isinstance(up, exp.Predicate):
            if not up.find(exp.Column):
                raise Refused("a condition on the run date alone: a few dates cannot stand for all")
            return
        child, up = up, up.parent


def _names(sql: str, dialect: str) -> list | None:
    import sqlglot
    from sqlglot import exp
    tree = sqlglot.parse_one(sql, read=dialect)
    if any(isinstance(e, exp.Star) or e.find(exp.Star) and not e.find(exp.Count) for e in tree.selects):
        return None
    return [n.lower() for n in tree.named_selects]


def _prepare(old: str, new: str, dialect: str) -> _Body | None:
    """Every refusal that does not depend on the macro values. Returns the bodies with the macros still in them."""
    left = _MACRO.sub("", old), _MACRO.sub("", new)
    if any(re.search(r"\{\{|\}\}|\{%|%\}|\{#", t) for t in left):
        raise Refused("Jinja other than the date macros ({{ ds }}, {{ next_ds }}, {{ ds_nodash }}, {{ data_interval_start | ds }}): "
                      "its value is unknown")
    if "fwjinja_" in old + new:
        raise Refused("the SQL already holds a name that looks like a placeholder of this tool")
    if _macros(old) != _macros(new):
        raise Refused("the run-date macros differ between the two versions")
    for text in (old, new):
        plain, marks = _sentinel(text)
        whole = [t for t in _toks(plain, dialect) if t.token_type.name == "STRING" and t.text in marks
                 and plain[t.start + 1:t.end] == t.text]
        if len(whole) != len(marks):
            raise Refused("a run-date macro is not a whole quoted string (or is inside a comment)")
    (so, marks), (sn, _) = _sentinel(old), _sentinel(new)
    body = _isolate(so, sn, dialect)
    if body is None:
        return None
    (to, qo), (tn, qn) = (_check_body(q, dialect, marks) for q in (body.old, body.new))
    gone, came = sorted(to - tn), sorted(tn - to)
    if gone and came and (dialect != "postgres" or body.written):
        raise Refused(f"the new query reads {'.'.join(came[0])} instead of {'.'.join(gone[0])}: nothing here says whether they hold the same rows")
    short: dict = {}
    for t in to | tn:
        short.setdefault(t[-1].lower(), set()).add(t)
    clash = sorted(k for k, v in short.items() if len(v) > 1)
    if clash:
        raise Refused(f"table {clash[0]} is read under two different names")
    if dialect in ("snowflake", "oracle") and qo != qn:
        raise Refused("quoted names changed: quoting changes which column or table is meant")
    if dialect == "postgres" and any(len(n) > 63 for n in re.findall(r"\w+", body.old + " " + body.new) if "fw_t" in n):
        raise Refused("a table name with a placeholder is longer than Postgres keeps")
    if body.kind == "query":
        from fixwitness import sqlequiv
        if sqlequiv._top_level_order_sig(body.old, dialect) != sqlequiv._top_level_order_sig(body.new, dialect):
            body.kind = "query, order changed"
    if body.kind == "insert" and dialect in ("postgres", "redshift", "snowflake", "duckdb"):
        no, nn = _names(body.old, dialect), _names(body.new, dialect)
        if no and nn and no != nn and len(no) == len(nn):     # INSERT goes by position: the names are not part of the result
            cols = ", ".join(f"c{i}" for i in range(len(no)))
            body.old, body.new = (f"SELECT * FROM ({q}) AS fw_ins({cols})" for q in (body.old, body.new))
    return body


def _unsentinel(text: str, day: date | None, gap: int) -> str:
    if day is None:
        return text

    def value(m):
        d = day + timedelta(days=gap) if m.group(1) in ("next", "end") else day
        return d.strftime("%Y%m%d") if m.group(2) else d.isoformat()
    return re.sub(r"fwjinja_(ds|start|next|end)(_n)?\b", value, text)


# ---------------------------------------------------------------- running

def _engine_run(old: str, new: str, dialect: str, schema_text, max_inputs, seed, budget) -> dict:
    """{"status": SAME|DIFFERS|UNVERIFIED, "reason", "engine", "record"}."""
    budget = max(1, int(budget))
    if dialect == "postgres":
        from fixwitness import pgverify
        rec = pgverify.verify_postgres(old, new, schema_text, max_inputs, seed, False, budget)
        engine = rec.get("engine", "postgres")
    elif dialect in ("databricks", "spark"):
        try:
            from fixwitness import sparkverify
        except ImportError:
            return _out("UNVERIFIED", "nothing was run: the local Spark check is not in this version of fixwitness", "none")
        ok = sparkverify.available()
        if not (ok[0] if isinstance(ok, tuple) else ok):
            return _out("UNVERIFIED", "nothing was run: PySpark is not available here (pip install 'fixwitness-data[pyspark]')", "none")
        rec = sparkverify.verify_spark(old, new, schema_text, max_inputs, seed, False, budget)
        engine = rec.get("engine", "spark")
    else:
        from fixwitness import standalone
        rec = standalone.verify_sql(old, new, schema_text, dialect=dialect, max_cases=max_inputs, seed=seed, time_budget_seconds=budget)
        if rec.get("status") == "PASS":
            rec = _second_look(rec, old, new, dialect, schema_text, max_inputs, seed, budget)
        engine = "duckdb" if dialect == "duckdb" else f"duckdb (translated from {dialect})"
    status = {"PASS": "SAME", "FAIL_DIVERGENCE": "DIFFERS", "ORDER_DIVERGENCE": "DIFFERS"}.get(rec.get("status"), "UNVERIFIED")
    if status == "SAME" and rec.get("verdict") != "equivalent":
        status = "UNVERIFIED"
    out = _out(status, str(rec.get("detail", "")), engine)
    out["record"] = rec
    return out


def _second_look(first: dict, old, new, dialect, schema_text, max_inputs, seed, budget) -> dict:
    """verify_sql can pass `amt > 40` against `amt >= 41` on a decimal column: no input holds 40.5. The planner's inputs and the
    coverage gate (what the Postgres check uses) must agree before this module says SAME."""
    from fixwitness import sqlequiv
    from fixwitness.constraints import parse_constraints
    constraints = parse_constraints(schema_text, dialect) if schema_text else None
    rec = sqlequiv.check_equivalence(old, new, first["schema"], dialect, dialect, max_inputs, seed, False, None, False,
                                     constraints or None, require_coverage=True, literal_gate=True, time_limit=budget)
    rec["status"] = {"equivalent": "PASS", "different": "FAIL_DIVERGENCE"}.get(rec["verdict"], "UNSURE")
    if rec["status"] == "PASS" and (rec.get("order_divergence") or rec.get("inputs_run", 0) - rec.get("inputs_both_failed", 0) < sqlequiv.MIN_LEGAL_INPUTS):
        rec["status"] = "UNSURE"
    return rec


def _out(status: str, reason: str, engine: str) -> dict:
    return {"status": status, "reason": reason, "engine": engine, "record": {}}


_COUNT_NAME = re.compile(r"^id$|_id$|(?:^|_)(?:count|cnt)$", re.I)


def _wider(old: str, new: str, dialect: str) -> str | None:
    """The guessed schema with every guess that hides values widened (date -> timestamp, integer -> decimal), as JSON; None when
    there is nothing to widen. `created::date <= x` and `created <= x` agree on dates and not on timestamps."""
    from fixwitness.standalone import infer_sql_schema
    schema, _ = infer_sql_schema(old, new, dialect=dialect)
    changed = False
    out: dict = {}
    for t, cols in schema.items():
        out[t] = {}
        for c, k in cols.items():
            if k == "date":
                k, changed = "timestamp", True
            elif k == "integer" and not _COUNT_NAME.search(c):
                k, changed = "number", True
            elif k.startswith("nested:"):
                k = k[len("nested:"):]
            out[t][c] = k
    return json.dumps(out) if changed else None


def _check_sql(old: str, new: str, dialect: str, schema_text, max_inputs, seed, deadline) -> dict:
    body = _prepare(old, new, dialect)
    if body is None:
        return _out("SAME", "the SQL differs only in comments and layout", "none (token comparison)")
    runs = _runs(old, new)

    def run(day, gap, schema):
        left = deadline - time.monotonic()
        if left <= 1:
            return _out("UNVERIFIED", "the time budget ran out before every date was tried", "none")
        return _engine_run(_unsentinel(body.old, day, gap), _unsentinel(body.new, day, gap), dialect, schema, max_inputs, seed, left)

    ambiguous = "whether the result changes depends on a column type that was guessed (date or timestamp, integer or decimal); pass --schema"
    last = unsure = None
    for day, gap in runs:
        at = "" if day is None else f" (run date {day.isoformat()}{f', interval of {gap} days' if gap != 1 else ''})"
        got = run(day, gap, schema_text)
        if got["status"] == "SAME" and body.kind == "query, order changed":
            return _out("UNVERIFIED", "the same rows, but ORDER BY changed, so the order the caller gets is not the same", got["engine"])
        wide = None
        if not schema_text and got["status"] != "UNVERIFIED" and (day is None or day in _WIDE_DATES or got["status"] == "DIFFERS"):
            text = _wider(_unsentinel(body.old, day, gap), _unsentinel(body.new, day, gap), dialect)
            wide = run(day, gap, text) if text else None
        if got["status"] == "DIFFERS":
            if gap != 1 and day is not None:
                return _out("UNVERIFIED", f"differs only when the run interval is not one day{at}: {got['reason']}", got["engine"])
            if len({v for v, _ in _macros(old)}) == 2 and run(day, 7, schema_text)["status"] != "DIFFERS":
                return _out("UNVERIFIED", f"differs for a one-day interval but not shown for a longer one{at}", got["engine"])
            if wide and wide["status"] == "SAME":
                return _out("UNVERIFIED", f"{ambiguous}{at}", got["engine"])
            hit = _reads(body, dialect) & body.written
            if hit:
                return _out("UNVERIFIED", f"differs on made-up rows of {sorted(hit)[0]}, but other statements of the script write that "
                            "table, so such rows may never be there", got["engine"])
            if body.kind == "insert" and (got["record"].get("order_divergence") or got["reason"].startswith("output column names")):
                return _out("UNVERIFIED", f"only the row order or column names differ, which this INSERT may ignore: {got['reason']}", got["engine"])
            got["reason"] += at
            return got
        if got["status"] == "UNVERIFIED":
            got["reason"] += at
            if day is None or not got["record"].get("inputs_run"):
                return unsure or got
            unsure = unsure or got      # another run date may still show a difference
            continue
        if wide and wide["status"] != "SAME":
            why = ambiguous if wide["status"] == "DIFFERS" else f"not confirmed with wider column types than the guessed ones: {wide['reason']}; pass --schema"
            return _out("UNVERIFIED", f"{why}{at}", got["engine"])
        last = got
    if unsure:
        return unsure
    if runs[0][0] is not None:
        last["reason"] += f"; the same on {len(runs)} run dates (mid-month, month start and end, leap day, year end, ...)"
    return last


def _reads(body: _Body, dialect: str) -> set:
    return {t[-1].lower() for q in (body.old, body.new) for t in _check_body(q, dialect, [])[0]}


# ---------------------------------------------------------------- the public check

def _pick_dialect(slot: Slot, dialect: str | None) -> str:
    want = _ALIASES.get((dialect or "").lower(), (dialect or "").lower()) or None
    known = slot.engine
    if known == "postgres?":
        if want:
            if want not in ("postgres", "redshift"):
                raise Refused(f"--dialect {dialect} does not fit {slot.task.split('(')[0]}")
            return want
        if slot.pg_conn:
            return "postgres"
        raise Refused("this Postgres class is also used for Redshift; pass --dialect postgres or --dialect redshift")
    if known:
        if want and want != known and {want, known} != {"spark", "databricks"}:
            raise Refused(f"--dialect {dialect} does not fit {slot.task.split('(')[0]}, which runs on {known}")
        return known
    if not want:
        raise Refused("the call does not say which database runs this SQL; pass --dialect (postgres, snowflake, bigquery, databricks, ...)")
    import sqlglot
    try:
        sqlglot.Dialect.get_or_raise(want)
    except Exception as exc:
        raise Refused(f"unknown dialect {dialect}") from exc
    return want


def _check_pair(a: Slot, b: Slot, dialect, schema_text, max_inputs, seed, deadline) -> dict:
    from fixwitness.standalone import InferenceError
    try:
        for s in (a, b):
            why = s.refused or s.call_refused
            if why:
                raise Refused(why)
            if not s.is_operator and re.search(r"\{\{|\{%|\{#", s.text):
                raise Refused("Jinja in a hook call: Airflow renders templates only in operator arguments")
            if s.legacy or s.engine == "bigquery" and re.search(r"#legacysql", s.text, re.I):
                raise Refused(s.legacy or "the text asks for BigQuery legacy SQL")
        if a.exprs != b.exprs:
            raise Refused(f"the f-string values changed: {list(a.exprs)} -> {list(b.exprs)}")
        da, db = _pick_dialect(a, dialect), _pick_dialect(b, dialect)
        if da != db:
            raise Refused(f"the engine changed from {da} to {db}")
        got = _check_sql(a.text, b.text, da, schema_text, max_inputs, seed, deadline)
        if got["status"] != "UNVERIFIED" and not schema_text and got["record"]:
            schema = got["record"].get("schema") or {}
            listed = "; ".join(f"{t}({', '.join(f'{c} {k}' for c, k in cols.items())})" for t, cols in schema.items())
            got["reason"] += f"; column types were GUESSED from the SQL (pass --schema for the real ones): {listed}"
        if got["status"] == "SAME" and a.exprs:
            got["reason"] += f"; holds when {', '.join('{' + e + '}' for e in a.exprs)} is a plain table name"
        return got
    except Refused as exc:
        return _out("UNVERIFIED", str(exc), "none")
    except InferenceError as exc:
        return _out("UNVERIFIED", f"nothing was run: {exc}; pass --schema", "none")
    except Exception as exc:   # an engine or parser failure is never a verdict
        return _out("UNVERIFIED", f"the check failed: {type(exc).__name__}: {str(exc)[:200]}", "none")


def _named_queries(f: _File) -> dict:
    """Query strings assigned to a plain name (QUERY = "select ...") that are not the SQL of a recognised call, by
    (enclosing function or class, name). Only names assigned one such string. f-strings, dict entries and call
    arguments are left out: what reaches the database from those is not known."""
    found: dict = {}

    def visit(node, scope):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            scope = f"{scope}{node.name}."
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            value = node.value
            if len(targets) == 1 and isinstance(targets[0], ast.Name) and isinstance(value, ast.Constant) \
                    and isinstance(value.value, str) and id(value) not in f.slots and id(value) not in f.rejected \
                    and re.match(r"(?:\s|--[^\n]*\n|\()*(select|with)\b", value.value, re.I):
                found.setdefault((scope, targets[0].id), []).append(value.value)
        for child in ast.iter_child_nodes(node):
            visit(child, scope)

    visit(f.tree, "")
    return {k: v[0] for k, v in found.items() if len(v) == 1}


def _different_query_text(fa: _File, fb: _File, dialect, schema_text, max_inputs, seed, deadline) -> tuple | None:
    """In a file whose other Python changed: the first named query that now gives different results, or None.
    Never a SAME: how, and whether, the program runs the text was not checked."""
    from fixwitness.standalone import InferenceError
    old, new = _named_queries(fa), _named_queries(fb)
    for key in old:
        if key not in new or old[key] == new[key] or time.monotonic() >= deadline - 1:
            continue
        try:
            got = _check_sql(old[key], new[key], dialect, schema_text, max_inputs, seed, deadline)
        except (Refused, InferenceError):
            continue
        except Exception:   # an engine or parser failure is never a verdict
            continue
        if got["status"] == "DIFFERS":
            return f"{key[0]}{key[1]}", got
    return None


def _final(status: str, reason: str, pairs: list, **more) -> dict:
    engines = list(dict.fromkeys(p["engine"] for p in pairs if p["engine"] != "none"))
    return {"status": status, "reason": reason, "engine": ", ".join(engines) or "none", "pairs": pairs, **more}


def check_py(old_src: str, new_src: str, dialect: str | None, schema_text: str | None = None, max_inputs: int = 200,
             seed: int = 1337, budget_s: float = 600) -> dict | None:
    """Compare the SQL in two versions of a Python file. None when neither holds SQL. See the module docstring."""
    deadline = time.monotonic() + budget_s
    try:
        fa, fb = _scan(old_src), _scan(new_src)
    except (SyntaxError, ValueError, RecursionError) as exc:
        if _RAW_SQL.search(old_src) or _RAW_SQL.search(new_src):
            return _final("UNVERIFIED", f"the Python file could not be read: {exc}", [])
        return None
    if not (fa.has_sql or fb.has_sql):
        return None
    if schema_text is not None and not schema_text.strip():
        schema_text = None
    pairs: list = []
    reasons: list = []
    same_python = _walk_pair(fa.tree, fb.tree, fa, fb, pairs, reasons)
    if not same_python:
        pairs = _pairs_by_key(fa, fb)
    changed = [(a, b) for a, b in pairs if a.text != b.text or a.exprs != b.exprs or
               (a.refused or b.refused) and ast.dump(a.node) != ast.dump(b.node)]
    outside = "" if same_python else "Python code outside the checked SQL also changed, and it was not checked" + \
        (f" ({'; '.join(reasons[:2])})" if reasons else "")
    if outside and _sql_outside_slots(fa) != _sql_outside_slots(fb):
        outside += ". SQL text also changed where it is not the SQL argument of a known operator or hook call, so it is not " \
                   "known how it runs"
    results = []
    for a, b in changed:
        if not same_python and a.exprs:
            got = _out("UNVERIFIED", "an f-string query in a file whose other Python changed: its values may have changed too", "none")
        else:
            got = _check_pair(a, b, dialect, schema_text, max_inputs, seed, deadline)
        results.append({"owner": b.owner, "task": b.task, "old_line": a.node.lineno, "new_line": b.node.lineno,
                        "status": got["status"], "reason": got["reason"], "engine": got["engine"],
                        "inputs_run": got["record"].get("inputs_run", 0)})
        if got["status"] == "DIFFERS":
            rec = got["record"]
            ce = rec.get("counterexample") or rec.get("order_divergence") or {}
            return _final("DIFFERS", f"{b.task} in {b.owner}: {got['reason']}" + (f". {outside}" if outside else ""), results,
                          input_tables=ce.get("tables", {}), old_result=ce.get("old_result", ""),
                          new_result=ce.get("new_result", ""), owner=b.owner)
    if outside:
        found = _different_query_text(fa, fb, dialect, schema_text, max_inputs, seed, deadline) if dialect else None
        if found:
            name, got = found
            rec = got["record"]
            ce = rec.get("counterexample") or rec.get("order_divergence") or {}
            return _final("DIFFERS", f"the query bound to {name} gives different results: {got['reason']}. Only the query text was "
                          f"compared, not how the program runs it. {outside}", results, input_tables=ce.get("tables", {}),
                          old_result=ce.get("old_result", ""), new_result=ce.get("new_result", ""), owner=name)
        return _final("UNVERIFIED", outside, results)
    if not results:
        return _final("UNVERIFIED", "no SQL text changed and the Python code is the same: there was nothing to run", results)
    bad = [r for r in results if r["status"] != "SAME"]
    if bad:
        return _final("UNVERIFIED", f"{bad[0]['task']} in {bad[0]['owner']}: {bad[0]['reason']}", results)
    return _final("SAME", f"the Python code is the same and every changed SQL text ({len(results)}) gives the same result: "
                  + "; ".join(f"{r['task']}: {r['reason']}" for r in results), results)
