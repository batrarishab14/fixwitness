"""`verify --engine`: run the old and the new SQL script on a real SQL Server, MySQL, Oracle or Db2.

Nothing is translated. Both scripts run as written, each on the same generated rows in a new database, and
everything they produce is compared: the result sets, and every table (rows and column types) left behind.

The answer is "same" only when both scripts ran on enough inputs, the old script's output varied between them,
and no input, the empty ones included, told the two apart. Anything less is no verdict.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import decimal
import random
import re

from fixwitness import serverdb

MIN_BOTH_OK = 10          # inputs on which both scripts succeeded
MIN_DISTINCT = 3          # different outputs seen from the old script
_REFUSED = re.compile(r"\b(xp_cmdshell|sp_configure|openrowset|opendatasource|openquery|bulk\s+insert|shutdown|"
                      r"load_file|into\s+outfile|into\s+dumpfile|load\s+data|utl_http|utl_file|utl_tcp|dbms_scheduler|"
                      r"create\s+(database|server|login|user)|drop\s+(database|server|login|user)|backup|restore\s+database|"
                      r"sp_addlinkedserver|external\s+name)\b", re.I)
_USE = re.compile(r"(?im)(?:^|(?<=;))[ \t]*use[ \t]+(?!(?:index|key)\b)[\[`\"]?\w+[\]`\"]?[ \t]*(?:;|$)")   # leaves the test database
_SCHEMA_DB = re.compile(r"(?i)\b(create|drop)\s+schema\b")                                  # in MySQL, a database
# statements of --schema that act on the server rather than the test database
_SERVER = re.compile(r"(?im)(?:^|(?<=;))[ \t]*(?:(?:create|drop|alter)\s+(?:database|server|login|user)|shutdown|backup|"
                     r"restore|load\s+data|exec(?:ute)?\s+(?:xp_cmdshell|sp_configure|sp_addlinkedserver))\b")
# what a server answers when a script reaches for something the limited login of --engine-url may not touch
_DENIED = re.compile(r"(?i)command denied|access denied|permission was denied|not able to access the database|"
                     r"do(es)? not have permission|ORA-01031|ORA-41900|\b1419\b")
_CHANGING = re.compile(r"\b(getdate|getutcdate|sysdatetime|sysutcdatetime|sysdatetimeoffset|current_timestamp|"
                       r"current_date|current_time|sysdate|systimestamp|curdate|curtime|utc_timestamp|utc_date|"
                       r"newid|newsequentialid|sys_guid|uuid|uuid_short|rand|dbms_random|crypt_gen_random)\b|"
                       r"\b(now|localtime|localtimestamp|unix_timestamp)\s*\(", re.I)
_CLOCK = re.compile(r"\b(current_timestamp|current_date|current_time|curdate|curtime|utc_timestamp|utc_date)\b|"
                    r"\b(now|localtime|localtimestamp|unix_timestamp)\b(?:\s*\()?", re.I)   # follow MySQL's SET timestamp
_DEFAULTS = re.compile(r"(?i)\b(default|on\s+update)\s+(\(\s*)?(current_timestamp|now|localtimestamp|localtime)\b")
_NOISE = re.compile(r"'(?:[^']|'')*'|--[^\n]*|/\*.*?\*/", re.S)     # strings and comments


class Refused(Exception):
    """No verdict, with the reason."""


# -- the script text -----------------------------------------------------------------------------------------------
def _braced(text: str, start: int) -> int:
    """The index of the brace that closes the one at `start`, or -1."""
    depth = 0
    for i in range(start, len(text)):
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        if not depth:
            return i
    return -1


def _truth(condition: str) -> bool | None:
    """A SqlRender condition once its parameters are filled in; None when it cannot be told."""
    c = condition.strip()
    while c.startswith("(") and c.endswith(")"):
        c = c[1:-1].strip()
    for op, combine in (("|", any), ("&", all)):
        if op in c:
            found = [_truth(part) for part in c.split(op)]
            return None if None in found else combine(found)
    if c.startswith("!") and not c.startswith("!="):
        inner = _truth(c[1:])
        return None if inner is None else not inner
    if c.lower() in ("true", "1", "false", "0"):
        return c.lower() in ("true", "1")
    if "@" in c:
        return None
    bare = lambda v: v.strip().strip("'\"").lower()
    m = re.match(r"(.*?)\s+in\s*\((.*)\)$", c, re.I | re.S)
    if m:
        return bare(m.group(1)) in [bare(v) for v in m.group(2).split(",")]
    m = re.match(r"(.*?)(==|!=|<>)(.*)$", c, re.S)
    if m:
        return (bare(m.group(1)) == bare(m.group(3))) == (m.group(2) == "==")
    return None


def conditionals(text: str) -> str:
    """Resolve SqlRender's `{condition} ? {then} : {else}`. One that cannot be told is left as written."""
    at = 0
    while (start := text.find("{", at)) >= 0:
        end = _braced(text, start)
        m = re.compile(r"\s*\?\s*\{").match(text, end + 1) if end >= 0 else None
        then_end = _braced(text, m.end() - 1) if m else -1
        truth = _truth(text[start + 1:end]) if then_end >= 0 else None
        if truth is None:
            at = start + 1
            continue
        then, other, stop = text[m.end():then_end], "", then_end + 1
        o = re.compile(r"\s*:\s*\{").match(text, stop)
        if o and (other_end := _braced(text, o.end() - 1)) >= 0:
            other, stop = text[o.end():other_end], other_end + 1
        text = text[:start] + (then if truth else other) + text[stop:]
        at = start
    return text


_SQLPLUS = re.compile(r"(?im)^[ \t]*(?:(?:rem|remark|prompt|spool|whenever|accept)\b[^\n]*|col(?:umn)?[ \t]+\S+[ \t]+(?:format|for|heading|noprint|wrap(?:ped)?|clear)\b[^\n]*|"
                      r"set[ \t]+(?:serveroutput|echo|pages|pagesize|linesize|lines|line|lin|feedback|trimspool|trimout|long|"
                      r"longchunksize|numwidth|tab|define|verify|heading|sqlblanklines|termout|timing)\b[^\n]*)$")


def without_sqlplus(text: str) -> str:
    """The script without the lines only the SQL*Plus client reads."""
    return _SQLPLUS.sub("", text)


def fill(text: str, variables: dict[str, str]) -> str:
    """Replace `{{ name }}` and `@name` with the values given by --var. Schema placeholders that are not given
    (`@cdmDatabaseSchema.`, `{{ target_schema }}.`) mean the database the check creates, so they are removed."""
    for name, value in re.findall(r"\{DEFAULT\s+@(\w+)\s*=\s*([^}]*)\}", text, re.I):
        variables = {name: value.strip().strip("'"), **variables}
    text = re.sub(r"\{DEFAULT\s+@[^}]*\}", "", text, flags=re.I)
    for name in sorted(variables, key=len, reverse=True):
        value = variables[name]
        text = re.sub(r"\{\{\s*" + re.escape(name) + r"\s*\}\}", lambda _: value, text)
        text = re.sub(r"(?<!@)@" + re.escape(name), lambda _: value, text, flags=re.I)
    text = re.sub(r"(@\w*schema\b|\{\{\s*\w*schema\s*\}\})(@schemaDelim)?\.?", "", text, flags=re.I)
    text = re.sub(r"@schemaDelim", "", text, flags=re.I)
    return conditionals(re.sub(r"@\w*prefix(?=_|\b)", "fw", text, flags=re.I))


def moved_schemas(old: str, new: str) -> list[str]:
    """Tables the two scripts qualify with different schema placeholders. One test database cannot show what that
    changes, so the scripts are not called the same."""
    def uses(text):
        found: dict[str, set] = {}
        for schema, table in re.findall(r"(@\w*schema\b|\{\{\s*\w*schema\s*\}\})(?:@schemaDelim)?\.?(\w+)", text, re.I):
            found.setdefault(table.lower(), set()).add("".join(schema.split()).lower())
        return found

    a, b = uses(old), uses(new)
    return [f"{t}: {', '.join(sorted(a[t]))} -> {', '.join(sorted(b[t]))}" for t in sorted(set(a) & set(b)) if a[t] != b[t]]


def missing_parameters(text: str, engine: str) -> list[str]:
    """Template parameters left in the script, which only the caller can fill."""
    bare = _NOISE.sub(" ", text)
    found = [m.group(0) for m in re.finditer(r"\{\{[^}]*\}\}|\{%.*?%\}", bare)]
    if re.search(r"\}\s*\?\s*\{", bare):
        found.append("{condition}?{...}")
    if engine not in ("oracle", "db2"):
        declared = {n.lower() for n in re.findall(r"(?:declare|set|,|into)\s+@(\w+)", bare, re.I)}
        declared |= {n.lower() for n in re.findall(r"@(\w+)\s*(?::=|(?:n?varchar|int|bigint|date|datetime|decimal|numeric|bit|float|table)\b)", bare, re.I)}
        declared |= {n.lower() for n in re.findall(r"@(\w+)\s+(?:as\s+)?(?:smallint|tinyint|uniqueidentifier|datetime2|smalldatetime|datetimeoffset|"
                                                   r"money|n?char|n?text|xml|sysname|varbinary)\b", bare, re.I)}
        declared |= {n.lower() for n in re.findall(r"\bexec(?:ute)?\s+[\w.\[\]]+\s+@(\w+)\s*=", bare, re.I)}
        found += ["@" + n for n in re.findall(r"(?<![@\w])@(\w+)", bare) if n.lower() not in declared]
    else:
        found += ["@" + n for n in re.findall(r"(?<![@\w])@(\w+)\.", bare)]
    return sorted(set(found))


def unmatched_values(text: str, variables: dict[str, str]) -> list[str]:
    """--var values that none of the script's `{@name == "..."}` branches ask for. Every such branch is then left
    out, which often leaves a statement that cannot run. A lone on/off switch is not reported."""
    tested: dict[str, list[str]] = {}
    for name, value in re.findall(r"@(\w+)\s*==\s*(\"[^\"]*\"|'[^']*'|[\w.]+)", text):
        tested.setdefault(name.lower(), []).append(value.strip("\"'"))
    given = {k.lower(): v for k, v in variables.items()}
    return [f"{name}={given[name]} is none of the values the script tests for ({', '.join(dict.fromkeys(values))}), "
            "so those blocks were left out" for name, values in tested.items()
            if name in given and len({v.lower() for v in values}) > 1
            and given[name].strip("\"'").lower() not in {v.lower() for v in values}]


_TABLE_PLACE = re.compile(r"(?is)(?:\b(?:from|join|into|update|table(?:\s+if\s+(?:not\s+)?exists)?)\s+|"
                          r"object_id\s*\(\s*N?'(?P<temp>tempdb\.\.)?)(?:[\[\"]?@?\w+[\]\"]?\.){0,2}$")


def table_name_values(missing: list[str], *texts: str) -> dict[str, str]:
    """A value to offer for each missing parameter that the scripts only ever use as the name of a table. It is
    offered, not applied: the scripts may treat a temporary and an ordinary table differently."""
    offered = {}
    for parameter in missing:
        if not parameter.startswith("@"):
            continue
        name, places = parameter[1:], []
        for text in texts:
            bare = re.sub(r"--[^\n]*|/\*.*?\*/", " ", text, flags=re.S)
            places += [_TABLE_PLACE.search(bare[: m.start()][-160:])
                       for m in re.finditer(r"(?<!@)@" + re.escape(name) + r"(?!\w)", bare, re.I)]
        if places and all(places):
            offered[name] = ("#" if any(p.group("temp") for p in places) else "") + "fw_" + name
    return offered


_ADDS = re.compile(r"(?i)\badd\s+(?:(?P<index>(?:unique|fulltext|spatial)(?:\s+(?:index|key))?\b|(?:index|key)\b)|column\b)?\s*"
                   r"(?:if\s+not\s+exists\s+)?[`\[\"]?(?P<name>\w+)")
_NOT_COLUMNS = {"index", "key", "primary", "unique", "constraint", "fulltext", "spatial", "foreign", "check",
                "partition", "period", "column"}


def _added(text: str) -> set[tuple[str, str, str]]:
    """{(kind, table, name)} of the columns and indexes a script adds to a table."""
    found = set()
    for statement in _NOISE.sub(" ", text).split(";"):
        altered = re.search(r"(?i)\balter\s+(?:ignore\s+|online\s+)?table\s+(?:if\s+exists\s+)?([\w.`\[\]\"]+)", statement)
        if altered:
            table = altered.group(1).strip('`[]"')
            for m in _ADDS.finditer(statement, altered.end()):
                if m.group("name").lower() not in _NOT_COLUMNS:
                    found.add(("index" if m.group("index") else "column", table, m.group("name")))
        made = re.search(r"(?i)\bcreate\s+(?:unique\s+|fulltext\s+|spatial\s+)?(?:(?:non)?clustered\s+)?index\s+"
                         r"[`\[\"]?(\w+)[`\]\"]?\s+on\s+([\w.`\[\]\"]+)", statement)
        if made:
            found.add(("index", made.group(2).strip('`[]"'), made.group(1)))
    return found


def added_by_both(old: str, new: str, schema_text: str, engine) -> tuple[list[str], list[str]]:
    """Statements that take out of the test schema the columns and indexes both scripts add, and their names. A
    schema written after the change already holds them, so neither script could run: as with a table both create,
    the scripts are left to make them."""
    statements, names = [], []
    for kind, table, name in sorted(_added(old) & _added(new)):
        if not re.search(r"(?<![\w@])" + re.escape(name) + r"(?!\w)", _NOISE.sub(" ", schema_text), re.I):
            continue
        if kind == "column":
            statements.append(f"ALTER TABLE {engine.quote(table)} DROP COLUMN {engine.quote(name)}")
        else:
            statements.append(f"DROP INDEX {engine.quote(name)} ON {engine.quote(table)}")
        names.append(f"{table}.{name}")
    return statements, names


_DROP = re.compile(r"(?i)\bdrop\s+(table|view|materialized\s+view|procedure|proc|function|trigger|index|sequence|"
                   r"synonym|type|schema)\s+(?:if\s+exists\s+)?([\w.#\[\]\"`]+(?:\s*,\s*[\w.#\[\]\"`]+)*)")


def _drops(text: str) -> set[tuple[str, str]]:
    found = set()
    for kind, names in _DROP.findall(_NOISE.sub(" ", text)):
        kind = " ".join(kind.lower().split()).replace("procedure", "proc")
        found |= {(kind, n.strip().split(".")[-1].strip('[]"`').lower()) for n in names.split(",")}
    return found


def unseen_drops(old: str, new: str, tables: set[str]) -> list[str]:
    """Objects that only one of the scripts drops and that the test database does not hold. `DROP ... IF EXISTS`
    then does nothing on either side, so running cannot show the difference."""
    seen = {t.split(".")[-1].lower() for t in tables} | _creates(old) | _creates(new)
    return sorted(f"{kind} {name}" for kind, name in _drops(old) ^ _drops(new) if kind != "table" or name not in seen)


_MYSQL = re.compile(r"""(?i:^[ \t]*delimiter[ \t][^\n]*)|'(?:[^'\\]|\\.|'')*'|"(?:[^"\\]|\\.|"")*"|`[^`]*`|(?:\#|--(?=\s|$))[^\n]*|/\*.*?\*/""", re.S | re.M)


_STRING_OR_BARE = re.compile(r"('(?:[^'\\]|\\.|'')*'|\"(?:[^\"\\]|\\.|\"\")*\"|`[^`]*`|/\*.*?\*/|(?:\#|--\s)[^\n]*)|"
                             r"^[ \t]*--(?=[A-Za-z])[^\n]*", re.S | re.M)
_STRING_OR_TRAILING = re.compile(_STRING_OR_BARE.pattern + r"|(?<=[ \t,(])--(?=[A-Za-z])[^\n]*", re.S | re.M)


def bare_comments(text: str, pattern: re.Pattern = _STRING_OR_BARE) -> tuple[str, int]:
    """The script without lines that start `--` with no space, and how many there were. MySQL does not read them as
    comments, but the loaders of projects that write them drop them; as a statement they can only fail."""
    found = 0

    def one(m):
        nonlocal found
        if m.group(1) is not None:
            return m.group(1)
        found += 1
        return ""
    return pattern.sub(one, text), found


def mysql_text(text: str) -> str:
    """A MySQL script in the form the rest of this module reads: comments dropped, the body of a `/*! */` comment kept
    (the server runs it), and every string in single quotes with a quote written as two."""
    def one(m):
        token = m.group(0)
        if token.lstrip()[:9].lower() == "delimiter":
            return token
        if token[0] in "'\"":
            def inner(c):                       # `''` is one quote in '...' and two characters in "..."
                pair = c.group(0)
                if pair == "''":
                    return "''" if token[0] == "'" else "''''"
                if pair == '""':
                    return '"' if token[0] == '"' else '""'
                return {"\\'": "''", '\\"': '"', "'": "''"}.get(pair, pair)
            body = re.sub(r"\\.|''|\"\"|'", inner, token[1:-1], flags=re.S)
            return f"'{body}'"
        if token[0] == "`" or token.startswith("/*+"):
            return token
        if token.startswith("/*!"):
            return " " + _MYSQL.sub(one, re.sub(r"^/\*!\d*|\*/$", "", token)) + " "
        return " "
    return _MYSQL.sub(one, text)


def _split_mysql(text: str) -> list[str]:
    """Statements end at `;`, or at whatever the last `DELIMITER` line names."""
    parts, start, at, end = [], 0, 0, ";"
    while True:
        m = re.compile(r"""(?P<set>^[ \t]*delimiter[ \t]+(?P<new>\S+)[^\n]*$)|'(?:[^']|'')*'|`[^`]*`|(?P<end>""" +
                       re.escape(end) + ")", re.I | re.M).search(text, at)
        if not m:
            break
        at = m.end()
        if m.group("set") or m.group("end"):
            parts.append(text[start:m.start()])
            start = at
            end = m.group("new") or end
    parts.append(text[start:])
    return [p.strip() for p in parts if p.strip()]


def split_script(text: str, engine: str) -> list[str]:
    """The pieces the server is sent one at a time: T-SQL batches (`GO`), otherwise single statements."""
    if engine == "sqlserver":
        return [p.strip() for p in re.split(r"(?im)^[ \t]*GO[ \t]*;?[ \t]*$", text) if p.strip()]
    if engine == "oracle":
        return _split_oracle(text)
    if engine == "mysql":
        return _split_mysql(text)
    parts, start = [], 0
    for m in re.finditer(r"'(?:[^']|'')*'|\"[^\"]*\"|`[^`]*`|--[^\n]*|/\*.*?\*/|;", text, re.S):
        if m.group(0) == ";":
            parts.append(text[start:m.start()])
            start = m.end()
    parts.append(text[start:])
    return [p.strip() for p in parts if _NOISE.sub(" ", p).strip()]


_PLSQL = re.compile(r"(?i)\s*(begin|declare|create\s+(or\s+replace\s+)?((non)?editionable\s+)?"
                    r"(procedure|function|trigger|package|type))\b")


def _split_oracle(text: str) -> list[str]:
    """SQL statements end at `;`; a PL/SQL block ends at a line holding only `/`."""
    parts, at, size = [], 0, len(text)
    skip = re.compile(r"(?:\s+|--[^\n]*|/\*.*?\*/|^[ \t]*/[ \t]*$)*", re.S | re.M)
    token = re.compile(r"'(?:[^']|'')*'|\"[^\"]*\"|--[^\n]*|/\*.*?\*/|;|^[ \t]*/[ \t]*$", re.S | re.M)
    while True:
        at = skip.match(text, at).end()
        if at >= size:
            return parts
        ends = ("/",) if _PLSQL.match(text, at) else (";", "/")
        stop, after = size, size
        for m in token.finditer(text, at):
            if m.group(0).strip() in ends:
                stop, after = m.start(), m.end()
                break
        parts.append(text[at:stop].strip())
        at = after


_TSQL_NOW = re.compile(r"('(?:[^']|'')*'|\"[^\"]*\"|\[[^\]]*\]|--[^\n]*|/\*.*?\*/)|(?<![\w.@#])(?:(getdate|getutcdate|"
                       r"sysdatetime|sysutcdatetime|sysdatetimeoffset)\s*\(\s*\)|(current_timestamp)\b)", re.S | re.I)
# one value for each function, so that a script that swaps one for another still differs
_TSQL_TIMES = {"getdate": ("2030-01-01T00:00:00", "datetime"), "getutcdate": ("2030-01-01T05:00:00", "datetime"),
               "sysdatetime": ("2030-01-01T00:00:00.0000001", "datetime2"),
               "sysutcdatetime": ("2030-01-01T05:00:00.0000001", "datetime2"),
               "sysdatetimeoffset": ("2030-01-01T00:00:00.0000001-05:00", "datetimeoffset")}


_ORACLE_NOW = re.compile(r"('(?:[^']|'')*'|\"[^\"]*\"|--[^\n]*|/\*.*?\*/)|(?<![\w.@#$:])(sysdate|systimestamp|"
                         r"current_date|current_timestamp|localtimestamp)\b(?![\w$#])(?!\s*\()", re.S | re.I)
_ORACLE_TIMES = {"sysdate": "TO_DATE('2030-01-01 00:00:00', 'YYYY-MM-DD HH24:MI:SS')",
                 "current_date": "TO_DATE('2030-01-01 05:00:00', 'YYYY-MM-DD HH24:MI:SS')",
                 "systimestamp": "TO_TIMESTAMP_TZ('2030-01-01 00:00:00.000001 +00:00', 'YYYY-MM-DD HH24:MI:SS.FF TZH:TZM')",
                 "current_timestamp": "TO_TIMESTAMP_TZ('2030-01-01 05:00:00.000001 +05:00', 'YYYY-MM-DD HH24:MI:SS.FF TZH:TZM')",
                 "localtimestamp": "TO_TIMESTAMP('2030-01-01 05:00:00.000002', 'YYYY-MM-DD HH24:MI:SS.FF')"}


def fixed_clock(text: str, engine: str = "sqlserver") -> tuple[str, int]:
    """The script with the functions that read the current time replaced by fixed values, and how many were. SQL
    Server and Oracle have no setting for "now" that a test login may use, and every run needs the same one."""
    found = 0

    def one(m):
        nonlocal found
        if m.group(1) is not None:
            return m.group(1)
        found += 1
        if engine == "oracle":
            return _ORACLE_TIMES[m.group(2).lower()]
        value, kind = _TSQL_TIMES[(m.group(2) or "getdate").lower()]
        return f"CAST('{value}' AS {kind})"
    return (_ORACLE_NOW if engine == "oracle" else _TSQL_NOW).sub(one, text), found


def check_text(text: str, engine: str = "") -> None:
    bare = _NOISE.sub(" ", text)
    bad = _REFUSED.search(bare)
    if engine in ("mysql", "sqlserver"):
        bad = bad or _USE.search(bare) or (engine == "mysql" and _SCHEMA_DB.search(bare))
    if bad:
        raise Refused(f"the script holds {bad.group(0).upper()}, which is not run")
    changing = _CHANGING.search(_CLOCK.sub(" ", bare) if engine == "mysql" else bare)
    if changing:
        raise Refused(f"{changing.group(0).rstrip('( ')}: the result changes between runs")


# the server could not parse the statement, or its column lists do not match
_SYNTAX = re.compile(r"^\((102|105|109|110|120|121|156|205|319|1064|1136)\b|\bORA-009(00|06|07|13|17|23|33|36|47)\b|"
                     r"\bSQL0(104|117|421)N\b")


_TEXT_DEFAULT = re.compile(r"(?i)(\b(?:(?:tiny|medium|long)?(?:text|blob)|json)\b[^,\n]*?)\s+default\s+'(?:[^']|'')*'")


# for a --schema that could only be created with zero dates allowed: a server that holds those tables allows them
_ZERO_DATES = "SET SESSION sql_mode = REPLACE(REPLACE(@@SESSION.sql_mode, 'NO_ZERO_DATE', ''), 'NO_ZERO_IN_DATE', '')"


def _creates(text: str) -> set[str]:
    """Names (without schema, lower-case) of the tables a piece of SQL creates."""
    bare = _NOISE.sub(" ", text)
    found = re.findall(r"(?i)\bcreate\s+table\s+(?:if\s+not\s+exists\s+)?([\w.#\[\]\"`]+)", bare)
    found += re.findall(r"(?i)\bselect\b[^;]*?\binto\s+([\w.#\[\]\"`]+)\s", bare)
    return {n.split(".")[-1].strip('[]"`').lower() for n in found}


def _creates_anew(text: str) -> set[str]:
    """The tables a script creates and has not altered before that: only those can be missing when it starts."""
    bare, out = _NOISE.sub(" ", text), set()
    for name in _creates(text):
        to_it = r"(?:[\w\[\]\"`]+\.)?[\[\"`]?" + re.escape(name) + r"(?![\w$#])"
        altered = re.search(r"(?i)\balter\s+table\s+(?:if\s+exists\s+)?" + to_it, bare)
        made = re.search(r"(?i)\bcreate\s+table\s+(?:if\s+not\s+exists\s+)?" + to_it, bare)
        if not (altered and made and altered.start() < made.start()):
            out.add(name)
    return out


def reads_clock(text: str) -> bool:
    """The script uses the current time somewhere other than a column default."""
    return bool(_CLOCK.search(_DEFAULTS.sub(" ", _NOISE.sub(" ", text))))


def definitions_of(text: str) -> list[str]:
    """The statements that define something whose definition is not compared by running (constraints, defaults,
    indexes, views, routines, grants). `CREATE TABLE ... AS SELECT` is not one: its result is compared."""
    bare = re.sub(r"--[^\n]*|/\*.*?\*/", " ", text, flags=re.S)
    # the ends of statements are looked for with the insides of strings blanked; the text kept is the original
    masked = re.sub(r"'(?:[^']|'')*'", lambda m: "'" + "_" * (len(m.group(0)) - 2) + "'", bare)
    found = []
    for m in re.finditer(r"(?i)\b(create|alter|comment\s+on|grant|revoke)\b", masked):
        rest, whole = masked[m.start():], bare[m.start():]
        if re.match(r"(?i)create\s+(or\s+(replace|alter)\s+)?(\w+\s+)?(procedure|proc|function|trigger|package)\b", rest):
            end = re.search(r"(?im)^[ \t]*(go|/)[ \t]*$", rest)
        elif table := re.match(r"(?i)create\s+((global\s+)?temporary\s+)?table\s+(if\s+not\s+exists\s+)?[^\s(]+\s*", rest):
            if not rest.startswith("(", table.end()):
                continue                        # CREATE TABLE ... AS SELECT
            depth, at = 0, table.end()
            for at in range(table.end(), len(rest)):
                depth += {"(": 1, ")": -1}.get(rest[at], 0)
                if not depth:
                    break
            found.append(plain(whole[:at + 1 + re.match(r"[^;\n]*", rest[at + 1:]).end()]))
            continue
        else:
            end = re.search(r"(?im);|^[ \t]*go[ \t]*$", rest)
        found.append(plain(whole[:end.start()] if end else whole))
    return found


def views_used(definitions: list[str], used: str) -> dict[str, str]:
    """{name: text} of the views in --schema that `used` reads, directly or through another view."""
    views = {}
    for statement in definitions:
        m = re.search(r"(?i)\bcreate\s+(?:or\s+(?:replace|alter)\s+)?(?:force\s+)?view\s+([\w.#\[\]\"`]+)", statement)
        if m:
            views[m.group(1).split(".")[-1].strip('[]"`').lower()] = statement[m.end():]
    found: dict[str, str] = {}
    texts = [_NOISE.sub(" ", used).lower()]
    while texts:
        text = texts.pop()
        for name, body in views.items():
            if name not in found and re.search(r"(?<![\w#@])" + re.escape(name) + r"(?!\w)", text):
                found[name] = body
                texts.append(_NOISE.sub(" ", body).lower())
    return found


def _unspaced(definitions: list[str]) -> list[str]:
    """The definitions with no spacing around brackets and commas outside strings."""
    return ["".join(p if p.startswith("'") else re.sub(r"\s*([(),])\s*", r"\1", p)
                    for p in re.split(r"('(?:[^']|'')*')", d)) for d in definitions]


def plain(text: str) -> str:
    """The script without comments, spacing or letter case outside string literals."""
    out, last = [], 0
    for m in re.finditer(r"'(?:[^']|'')*'|--[^\n]*|/\*.*?\*/", text, re.S):
        out.append(text[last:m.start()].lower())
        out.append(m.group(0) if m.group(0).startswith("'") else " ")
        last = m.end()
    out.append(text[last:].lower())
    return " ".join("".join(out).split()).rstrip("; ")


# -- generated rows ------------------------------------------------------------------------------------------------
_NAME = r"(?:[\w\]\[\"`]+\.)?[\[\"`]?(\w+)[\]\"`]?"
_JOINED = re.compile(r"(?i)\b\w+\.[\[\"`]?(\w+)[\]\"`]?\s*=\s*\w+\.[\[\"`]?(\w+)")
_COMPARED = re.compile(r"(?i)" + _NAME + r"\s*(?:=|<>|!=|>=|<=|<|>|\bin\s*\(|\blike\b)\s*"
                       r"((?:'(?:[^']|'')*'|-?\d+(?:\.\d+)?)(?:\s*,\s*(?:'(?:[^']|'')*'|-?\d+))*)")


def column_hints(text: str) -> tuple[dict, dict]:
    """({column: values the scripts compare it with}, {column: the name of its join group}). A row that is to get
    past a filter or meet a row of another table needs these values."""
    bare = re.sub(r"--[^\n]*|/\*.*?\*/", " ", text, flags=re.S)
    group: dict[str, str] = {}

    def root(c):
        while group.setdefault(c, c) != c:
            c = group[c]
        return c

    listed_in = re.findall(r"(?i)\b(?:\w+\.)?(\w+)\s+in\s*\(\s*select\s+(?:distinct\s+)?(?:\w+\.)?(\w+)\s+from\b", bare)
    for a, b in _JOINED.findall(bare) + listed_in:
        group[root(a.lower())] = root(b.lower())
    groups = {c: root(c) for c in list(group)}
    wanted: dict[str, list] = {}
    for column, listed in _COMPARED.findall(bare):
        column = column.lower()
        for lit in re.findall(r"'((?:[^']|'')*)'|(-?\d+(?:\.\d+)?)", listed):
            value = lit[0].replace("''", "'") if lit[1] == "" else float(lit[1]) if "." in lit[1] else int(lit[1])
            wanted.setdefault(groups.get(column, column), []).append(value)
    for column, low, high in re.findall(r"(?i)" + _NAME + r"\s+between\s+(-?\d+)\s+and\s+(-?\d+)", bare):
        lo, hi = int(low), int(high)
        inside = [v for v in (lo, hi, lo + 1, hi - 1, (lo + hi) // 2) if lo <= v <= hi]
        wanted.setdefault(groups.get(column.lower(), column.lower()), []).extend(inside)
    # a column shifted by a constant before it is compared (`2003 - born`, `price + 5`): the values that land on the
    # other numbers in the text
    literals = list(dict.fromkeys(int(n) for n in re.findall(r"(?<![\w.@])\d{1,9}(?![\w.])", bare)))[:12]
    # only where the shifted value is compared, directly or under the name it is given
    compared = {m[0].lower() for m in _COMPARED.findall(bare)} | {m[0].lower() for m in re.findall(
        r"(?i)" + _NAME + r"\s+between\b", bare)}
    tail = r"(?![\w.])(?=\s*(?P<op>[<>=!]|between\b)|\s+(?:as\s+)?(?P<alias>\w+))"
    shifted = [(m["col"], int(m["k"]), -1) for m in re.finditer(
        r"(?i)(?<![\w.])(?P<k>\d+)\s*-\s*(?:\w+\.)?(?P<col>[a-z_]\w*)" + tail, bare)
        if m["op"] or m["alias"].lower() in compared]
    shifted += [(m["col"], int(m["k"]) * (-1 if m["sign"] == "+" else 1), 1) for m in re.finditer(
        r"(?i)(?<![\w.])(?:\w+\.)?(?P<col>[a-z_]\w*)\s*(?P<sign>[+-])\s*(?P<k>\d+)" + tail, bare)
        if m["op"] or m["alias"].lower() in compared]
    for column, k, sign in shifted:
        name = groups.get(column.lower(), column.lower())
        wanted.setdefault(name, []).extend(k + sign * n + step for n in literals if n != abs(k) for step in (-1, 0, 1))
    return wanted, groups


class Values:
    def __init__(self, old: str, new: str, dialect: str, seed: int):
        from fixwitness import sqlequiv
        self.rnd = random.Random(seed)
        text = old + "\n" + new
        self.strings = list(dict.fromkeys(re.findall(r"'((?:[^']|''){0,60})'", text)))[:30]
        try:
            self.strings += [s for s in sqlequiv.harvest_strings(old, new, dialect=dialect) if s not in self.strings][:20]
        except Exception:
            pass
        self.numbers = sorted({int(n) for n in re.findall(r"(?<![\w.@])(\d{1,9})(?![\w.])", _NOISE.sub(" ", text))})[:40]
        dates = []
        for y, m, d in re.findall(r"(\d{4})-?(\d\d)-?(\d\d)", " ".join(self.strings)):
            try:
                day = dt.date(int(y), int(m), int(d))
                dates += [day - dt.timedelta(1), day, day + dt.timedelta(1)]
            except (ValueError, OverflowError):
                pass
        self.dates = dates
        self.wanted, self.groups = column_hints(text)
        self.nulls = 0.15
        self.dense = False           # rows that mostly pass the filters and meet the rows of joined tables

    def make(self, column: str, kind: str, nullable: bool, length: int | None):
        rnd, name = self.rnd, column.lower()
        if nullable and rnd.random() < (0.02 if self.dense else self.nulls):
            return None
        base = kind.split("(")[0].strip()
        group = self.groups.get(name, name)
        numeric = base in ("tinyint", "smallint", "int", "integer", "bigint", "mediumint", "number", "decimal", "numeric",
                           "float", "real", "double", "double precision", "money", "smallmoney", "decfloat")
        textual = "char" in base or "text" in base or "clob" in base
        near = [v for v in self.wanted.get(group, []) if (textual and isinstance(v, str)) or
                (numeric and not isinstance(v, str))]
        if near and rnd.random() < (0.97 if self.dense else 0.7):
            value = rnd.choice(near)
            if textual:
                return value.replace("%", "a").replace("_", "_")[: length if length and length > 0 else None]
            if base == "tinyint":
                value = min(max(value, 0), 255)
            if base in ("tinyint", "smallint", "int", "integer", "bigint"):
                return int(value)
            digits = re.search(r"\((\d+),?(\d*)\)", kind)
            top = 10 ** (int(digits.group(1)) - int(digits.group(2) or 0)) - 1 if digits else None
            return value if top is None else min(max(value, -top), top)
        if textual and name in self.groups and rnd.random() < (1 if self.dense else 0.85):   # joined text keys
            return rnd.choice(["1", "2"] if self.dense else ["1", "2", "3"])[: length if length and length > 0 else None]
        key = name == "id" or name.endswith(("_id", "id", "_key")) or name in self.groups
        if base in ("bit", "boolean"):
            return rnd.choice([0, 1])
        if base in ("tinyint", "smallint", "int", "integer", "bigint", "mediumint", "number", "decimal", "numeric",
                    "float", "real", "double", "double precision", "money", "smallmoney", "decfloat"):
            scale = re.search(r",(\d+)\)", kind)
            whole = base in ("tinyint", "smallint", "int", "integer", "bigint", "mediumint") or (
                base in ("number", "decimal", "numeric") and (not scale or scale.group(1) == "0"))
            if key and "concept" not in name:
                return rnd.choice([1, 2] if self.dense else [1, 2, 3, 4])
            if "year" in name:
                return rnd.choice([1950, 1980, 2001, 2019, 2020])
            if "month" in name:
                return rnd.choice([1, 2, 6, 12])
            pool = [0, 1, 2, 3, 12, 100]
            if self.numbers and rnd.random() < (0.7 if "concept" in name or "code" in name or "type" in name else 0.3):
                value = rnd.choice(self.numbers) + rnd.choice([0, 0, 0, 1, -1])
            else:
                value = rnd.choice(pool + [-1])
            if base == "tinyint":
                value = min(max(value, 0), 255)
            if base == "smallint":
                value = min(max(value, -32768), 32767)
            digits = re.search(r"\((\d+),?(\d*)\)", kind)
            if digits and base in ("number", "decimal", "numeric"):
                top = 10 ** (int(digits.group(1)) - int(digits.group(2) or 0)) - 1
                value = min(max(value, -top), top)
            return value if whole else value + rnd.choice([0, 0.5, 0.25])
        if base.startswith(("date", "datetime", "timestamp", "smalldatetime")):
            day = rnd.choice(self.dates) if self.dates and rnd.random() < 0.6 else \
                dt.date(2020, 1, 1) + dt.timedelta(rnd.choice([0, 1, 14, 30, 31, 59, 60, 365, 366, 800, -30]))
            if base == "date" and "oracle" not in kind:
                return day
            return dt.datetime.combine(day, rnd.choice([dt.time(), dt.time(), dt.time(12, 30), dt.time(23, 59, 59)]))
        if base == "time":
            return rnd.choice([dt.time(), dt.time(12, 30), dt.time(23, 59, 59)])
        if base == "uniqueidentifier":
            return f"00000000-0000-0000-0000-00000000000{rnd.randint(1, 4)}"
        if "binary" in base or "blob" in base or base == "image":
            return rnd.choice([b"a", b"b"])
        near = [s for s in self.strings if s]
        value = rnd.choice(near) if near and rnd.random() < 0.6 else rnd.choice(["a", "b", "A", " a", "10", "1", ""])
        if length and length > 0:
            value = value[:length]
        return value


def datasets(tables: dict, values: Values, count: int) -> list[tuple[str, dict]]:
    """(label, {table: rows}) inputs: all tables empty, each table empty in turn, then growing random sizes."""
    def rows(table, n):
        return [tuple(values.make(c, k, null, size) for c, k, null, size in tables[table]) for _ in range(n)]

    out = [("all tables empty", {t: [] for t in tables})]
    for empty in list(tables)[:6]:
        if len(tables) > 1:
            out.append((f"{empty} empty", {t: [] if t == empty else rows(t, 6) for t in tables}))
    sizes = [1, 2, 3, 5, 8, 12, 16, 25, 40]
    i = 0
    while len(out) < count:
        n = sizes[i % len(sizes)]
        values.dense = i % 4 >= 2
        data = {t: rows(t, n if i % 2 else values.rnd.choice(sizes[:i % len(sizes) + 1])) for t in tables}
        if i % 3 == 2:     # repeated rows: DISTINCT, grouping and join fan-out
            data = {t: r + r[: max(1, len(r) // 2)] for t, r in data.items()}
        out.append((f"random rows #{i + 1}", data))
        i += 1
    values.dense = False
    return out


def changed_words(old: str, new: str) -> set[str]:
    """Words of the lines that differ between the two scripts."""
    import difflib
    a, b = ([plain(line) for line in text.splitlines() if plain(line)] for text in (old, new))
    lines = [line[1:] for line in difflib.unified_diff(a, b, lineterm="", n=0)
             if line[:1] in "+-" and line[:3] not in ("+++", "---")]
    return set(re.findall(r"[a-z_]\w*", _NOISE.sub(" ", "\n".join(lines))))


def written_as_null(script: str, column: str) -> bool:
    """The script sets this column to a literal NULL, so staying NULL says nothing about what was tested."""
    return bool(re.search(r"\bnull(\s+as\s+\w+\s*(\([\d, ]*\))?\s*\))?\s+(as\s+)?" + re.escape(column.lower()) + r"\b",
                          plain(script)))


# -- definitions no file gives -------------------------------------------------------------------------------------
_NO_TABLE = re.compile(r"(?i)invalid object name '([^']+)'|table '[\w]+\.(\w+)' doesn't exist")
_NO_COLUMN = re.compile(r"(?i)invalid column name '([^']+)'|unknown column '(?:\w+\.)?(\w+)'")


def _guessed_type(column: str) -> str:
    name = column.lower()
    if "date" in name or name.endswith(("_time", "_begin", "_end", "_start")):
        return "date"
    if name == "id" or name.endswith(("_id", "_key", "_count", "_year", "_month", "_day", "_seq", "_num")):
        return "int"
    return "int" if re.search(r"count|year|month|number|age|value", name) else "varchar(50)"


def learn_tables(runner, old_pieces: list[str], new_pieces: list[str], declared: set[str] = frozenset(),
                 attempts: int = 40) -> dict:
    """Create the tables the scripts read that nothing defines (a temporary table an earlier step leaves behind),
    taking their names and columns from the server's own errors. Returns {table: [columns]} as guessed."""
    guessed: dict[str, list[str]] = {}
    nothing = {t: [] for t in runner.tables}
    for pieces in (old_pieces, new_pieces):
        for _ in range(attempts):
            result = runner.run(pieces, nothing)
            if result[0] != "err":
                break
            table, column = _NO_TABLE.search(result[1]), _NO_COLUMN.search(result[1])
            if table:
                name = next(g for g in table.groups() if g).split(".")[-1]
                # a table --schema declares but the server refused is not replaced by a guess at its columns
                if name.lower() in declared | {t.lower() for t in runner.tables}:
                    break
                runner.define(name, [("fw_row", "int")])
                guessed[name] = []
            elif column and guessed:
                name, new = list(guessed)[-1], next(g for g in column.groups() if g)
                if new.lower() in (c.lower() for c in guessed[name]):
                    break
                guessed[name].append(new)
                runner.define(name, [("fw_row", "int")] + [(c, _guessed_type(c)) for c in guessed[name]])
            else:
                break
    return guessed


# -- running -------------------------------------------------------------------------------------------------------
def printed(value):
    """A value with every digit the server gave it. The upgrade checks compare these: a version that prints a number
    differently gives its readers a different result."""
    if isinstance(value, float) and value == value:
        return "0" if value == 0 else repr(value).removesuffix(".0")
    if isinstance(value, decimal.Decimal):
        return format(value, "f")
    return cell(value)


def cell(value):
    if isinstance(value, float):
        return "NaN" if value != value else repr(float(f"{value:.12g}"))
    if isinstance(value, decimal.Decimal):
        return repr(float(f"{value:.15g}")) if value.as_tuple().exponent < 0 else str(value)
    if isinstance(value, bytes):
        return "0x" + value.hex()
    if hasattr(value, "read"):
        value = value.read()
    return "NULL" if value is None else repr(value) if isinstance(value, str) else str(value)


def _short(exc: Exception) -> str:
    text = str(exc)
    m = re.search(r"DB-Lib error message.*$", text, re.S)
    text = text[: m.start()] if m else text
    return " ".join(text.split())[:240]


class Runner:
    def __init__(self, engine: serverdb.Engine, ordered: bool):
        self.engine, self.ordered = engine, ordered
        self.tables: dict = {}
        self.temporary: list[str] = []    # temporary tables the scripts create; compared if still there at the end
        self.failed: list[str] = []      # statements of --schema the server rejected
        self.left_out: list[str] = []    # columns and indexes of --schema that both scripts add themselves
        self.shared: set[str] = set()    # statements that both scripts hold
        self.skipped: dict = {}          # those of them that --schema had already applied: statement -> error
        self.uncommented: set = set()    # --schema statements that ran only without their `--text` comments
        self.zero_dates = False          # --schema has a default that today's strict mode refuses
        self.narrow = False              # --schema has tables too wide for MySQL's default character set
        self.fresh = False               # the scripts define or alter objects, so each run needs a new space
        self._setup: list = []           # the calls that build a space, to repeat in a new one
        self._runs = 0
        self.constrained = False         # --schema has keys, foreign keys or checks that random rows can break

    def renew(self) -> None:
        """Leave behind everything the last run defined: views, routines, indexes, altered columns."""
        e = self.engine
        with contextlib.suppress(Exception):
            e.drop_space()
        base = e.space.split("_r")[0]
        self._runs += 1
        login = e.unlimit()
        if login:
            e.forget(login)
        e.database, e.space = None, f"{base}_r{self._runs}"
        e.create_space()
        if login:
            e.limit()
        steps, self._setup, failed = self._setup, [], list(self.failed)
        for method, args in steps:
            getattr(self, method)(*args)
        self.failed = failed

    def create(self, schema_statements: list[str], made_by_script: set[str]) -> None:
        self._setup.append(("create", (schema_statements, made_by_script)))
        con = self.engine.connect()
        cur = con.cursor()
        mysql = self.engine.name == "mysql"
        if mysql:                     # a schema file may name a parent table after its child
            cur.execute("SET foreign_key_checks = 0")
        if self.narrow:
            cur.execute(f"ALTER DATABASE {self.engine.space} CHARACTER SET latin1")
        failed = len(self.failed)
        for batch in schema_statements:
            # everything goes into the test database, and nothing outside it is touched
            if self.engine.name in ("mysql", "sqlserver"):
                batch = _USE.sub("", batch)
            bare = _NOISE.sub(" ", batch)
            if not bare.strip() or (mysql and _SCHEMA_DB.search(bare)):
                continue
            # T-SQL needs no semicolons, so a batch is sent whole and split only when the server rejects it
            made = _creates(batch)
            if not (made & made_by_script) and not _SERVER.search(bare):
                try:
                    cur.execute(batch)
                    while getattr(cur, "nextset", None) and self.engine.name == "sqlserver" and cur.nextset():
                        pass
                    continue
                except Exception:
                    pass
            for statement in [batch] if mysql else split_script(batch, "statements"):
                if self.engine.name == "sqlserver":   # CREATE TABLE x AS SELECT, which other databases accept
                    statement = re.sub(r"(?is)^((?:\s|--[^\n]*\n)*)create\s+table\s+([\w.\[\]]+)\s+as\s+(select\b.*)$",
                                       r"\1SELECT * INTO \2 FROM (\3) AS fw_ctas", statement)
                made = _creates(statement)
                if made and made <= made_by_script or _SERVER.search(_NOISE.sub(" ", statement)):
                    continue
                try:
                    if mysql:
                        self._create_mysql(cur, statement)
                    else:
                        cur.execute(statement)
                except Exception as exc:
                    if re.match(r"\s*create\s+(or\s+replace\s+)?table", _NOISE.sub(" ", statement), re.I) \
                            and "already" not in str(exc).lower():
                        self.failed.append(_short(exc))
        # a key or row that is too long in utf8mb4 fitted on the server these tables come from, so build them all in
        # latin1: one table alone could not keep its foreign keys
        if mysql and not self.narrow and any(f.startswith(("(1071,", "(1118,")) for f in self.failed[failed:]):
            cur.execute("SELECT table_name, table_type FROM information_schema.tables WHERE table_schema = database()")
            for name, kind in cur.fetchall():
                cur.execute(f"DROP {'VIEW' if kind == 'VIEW' else 'TABLE'} IF EXISTS {self.engine.quote(name)}")
            con.close()
            del self.failed[failed:]
            self._setup.pop()
            self.narrow = True
            return self.create(schema_statements, made_by_script)
        con.close()

    def _create_mysql(self, cur, statement: str) -> None:
        """Run a --schema statement, allowing what MySQL rejects today in schema files that install elsewhere."""
        try:
            cur.execute(statement)
        except Exception as exc:
            if "Invalid default value" in str(exc):               # zero dates, from before strict mode
                self.zero_dates = True
                cur.execute("SET @fw_mode = @@SESSION.sql_mode, SESSION sql_mode = ''")
                try:
                    cur.execute(statement)
                finally:
                    cur.execute("SET SESSION sql_mode = @fw_mode")
            elif "can't have a default value" in str(exc):        # MariaDB allows these defaults
                cur.execute(_TEXT_DEFAULT.sub(r"\1", statement))
            else:
                # `name varchar(20)  --note`: only once the server has refused it, as `1 --x` is arithmetic
                cut, found = bare_comments(statement, _STRING_OR_TRAILING)
                if not found or "syntax" not in str(exc).lower():
                    raise
                self.uncommented.add(statement)
                self._create_mysql(cur, cut)

    def define(self, table: str, columns: list[tuple[str, str]]) -> None:
        """(Re)create an input table with these columns."""
        self._setup.append(("define", (table, columns)))
        e = self.engine
        con = e.connect()
        cur = con.cursor()
        if table in e.tables(cur):
            e.drop_table(cur, table)
        cur.execute(f"CREATE TABLE {e.quote(table)} ({', '.join(f'{e.quote(c)} {k} NULL' for c, k in columns)})")
        self.tables[table] = e.columns(cur, table)
        con.close()

    def read_tables(self, used: str, views: dict[str, str] | None = None) -> dict:
        """The created tables a script names, with their columns. A view is filled through the tables it reads."""
        views = views or {}
        used = "\n".join([used, *views.values()])
        con = self.engine.connect()
        cur = con.cursor()
        # MySQL scripts often name a table only inside a string they PREPARE; their comments are already gone
        bare = (used if self.engine.name == "mysql" else _NOISE.sub(" ", used)).lower()
        for t in self.engine.tables(cur):
            if t.split(".")[-1].lower() not in views and re.search(r"(?<![\w#@])" + re.escape(t.split(".")[-1].lower()) + r"(?!\w)", bare):
                self.tables[t] = self.engine.columns(cur, t)
        con.close()
        return self.tables

    def load(self, data: dict) -> dict:
        """Put these rows in the input tables and return the ones the server took. A row that breaks a constraint of
        --schema (key, unique, foreign key, check) is left out: real data could not hold it either."""
        con = self.engine.connect()
        cur = con.cursor()
        e = self.engine
        if self.zero_dates:
            cur.execute(_ZERO_DATES)
        tables, unchecked = list(data), False
        while tables:                     # a parent cannot be emptied before its children
            stuck, why = [], None
            for table in tables:
                try:
                    cur.execute(f"DELETE FROM {e.quote(table)}")
                except Exception as exc:
                    stuck.append(table)
                    why = exc
            if len(stuck) == len(tables):
                if e.name != "mysql" or unchecked:
                    raise why
                cur.execute("SET foreign_key_checks = 0")     # tables that point at each other, or at themselves
                unchecked = True
            tables = stuck
        if unchecked:
            cur.execute("SET foreign_key_checks = 1")
        took: dict = {table: [] for table in data}
        pending = []                      # (table, row) still to be put in
        for table, rows in data.items():
            if not rows:
                continue
            names = ", ".join(e.quote(c[0]) for c in self.tables[table])
            marks = ", ".join(e.mark.format(i + 1) for i in range(len(self.tables[table])))
            sql = f"INSERT INTO {e.quote(table)} ({names}) VALUES ({marks})"
            if not self.constrained:
                if e.name == "db2":
                    for row in rows:
                        cur.execute(sql, row)
                else:
                    cur.executemany(sql, rows)
                took[table] = list(rows)
            else:
                pending += [(table, sql, i, row) for i, row in enumerate(rows)]
        kept = []
        while pending:                    # again after a parent row arrives
            rejected = []
            for item in pending:
                try:
                    cur.execute(item[1], item[3])
                    kept.append(item)
                except Exception:
                    rejected.append(item)
            if len(rejected) == len(pending):
                break
            pending = rejected
        for table, _, _, row in sorted(kept, key=lambda item: item[2]):
            took[table].append(row)
        if e.name == "mysql":
            # DELETE leaves the counter where the last run took it, so new ids would differ from run to run
            cur.execute("SELECT table_name FROM information_schema.columns WHERE table_schema = database() "
                        "AND extra LIKE '%auto_increment%'")
            counted = {r[0] for r in cur.fetchall()}
            for table in data:
                if table in counted:
                    cur.execute(f"ALTER TABLE {e.quote(table)} AUTO_INCREMENT = 1")   # the next id after those loaded
        con.close()
        return took

    def run(self, pieces: list[str], data: dict) -> tuple:
        """("ok", [(label, columns, rows)]) or ("err", message), leaving the database as it was."""
        if self.fresh:
            self.renew()
        try:
            self.load(data)
        except Exception as exc:
            return "load", _short(exc)
        e = self.engine
        con = e.connect()
        cur = con.cursor()
        before = set(e.tables(cur))
        loaded = {t: self._snapshot(cur, t) for t in self.tables}
        out, error = [], None
        if e.name == "mysql":
            cur.execute("SET timestamp = 1893456000")     # the same "now" for both scripts and every run
            if self.zero_dates:
                cur.execute(_ZERO_DATES)
        try:
            for piece in pieces:
                try:
                    cur.execute(piece)
                except Exception as exc:
                    if not (e.name == "mysql" and getattr(exc, "args", None) and exc.args[0] in _ALREADY
                            and plain(piece) in self.shared):
                        raise
                    self.skipped[plain(piece)] = _short(exc)
                    continue
                while True:
                    if cur.description:
                        cols = [(d[0].lower(), _result_type(e.name, d[1])) for d in cur.description]
                        out.append((f"result {len(out) + 1}", cols, self._rows(cur.fetchall())))
                    if not (getattr(cur, "nextset", None) and e.name in ("sqlserver", "mysql") and cur.nextset()):
                        break
            if e.name == "sqlserver":         # temporary tables vanish with the session: read them first
                for name in self.temporary:
                    cur.execute("SELECT c.name, t.name, c.max_length, c.is_nullable FROM tempdb.sys.columns c JOIN "
                                "tempdb.sys.types t ON t.user_type_id = c.user_type_id WHERE c.object_id = "
                                "OBJECT_ID(%s) ORDER BY c.column_id", (f"tempdb..{name}",))
                    cols = [(c[0].lower(), f"{c[1]}({c[2]})" + ("" if c[3] else " not null")) for c in cur.fetchall()]
                    if cols:
                        cur.execute(f"SELECT * FROM [{name}]")
                        out.append((f"temporary table {name}", cols, self._rows(cur.fetchall())))
        except Exception as exc:
            error = _short(exc)
        con.close()                       # ends the session: temporary tables and open transactions go with it
        con = e.connect()
        cur = con.cursor()
        made = sorted(set(e.tables(cur)) - before)
        if error is None:
            left = set(e.tables(cur))
            for t in made + sorted(self.tables):
                if t not in left:
                    out.append((f"table {t.lower()}", [("dropped", "")], []))
                    continue
                now = self._snapshot(cur, t)
                if now != loaded.get(t):                  # an input table counts only when the script changed it
                    out.append((f"table {t.lower()}", *now))
        gone = [t for t in self.tables if t not in set(e.tables(cur))]
        for t in gone:                    # a script dropped an input table: make it again for the next run
            defs = ", ".join(f"{e.quote(c)} {k}{'' if null else ' NOT NULL'}" for c, k, null, _ in self.tables[t])
            cur.execute(f"CREATE TABLE {e.quote(t)} ({defs})")
        pending = list(made)
        for _ in range(3):
            for t in list(pending):
                try:
                    e.drop_table(cur, t)
                    pending.remove(t)
                except Exception:
                    pass
        con.close()
        return ("err", error) if error is not None else ("ok", out)

    def _snapshot(self, cur, table: str) -> tuple:
        cols = [(c[0].lower(), c[1] + ("" if c[2] else " not null")) for c in self.engine.columns(cur, table)]
        cur.execute(f"SELECT * FROM {self.engine.quote(table)}")
        return cols, self._rows(cur.fetchall())

    def _rows(self, rows) -> list:
        out = [tuple(cell(v) for v in r) for r in rows]
        return out if self.ordered else sorted(out)


# MySQL: table exists, unknown table, column exists, index exists, second primary key, nothing to drop, foreign
# key exists
_ALREADY = (1050, 1051, 1060, 1061, 1068, 1091, 1826)


# pymssql names a result column's type only by a number that stands for a family of types
_MSSQL_KINDS = {1: "text", 2: "binary", 3: "number", 4: "date or time", 5: "decimal"}


def _result_type(engine: str, code) -> str:
    return _MSSQL_KINDS.get(code, str(code)) if engine == "sqlserver" else str(code)


def _one_spelling(result: tuple, ordered: bool):
    """The values of a result with letter case and trailing spaces set aside, as a case-insensitive collation does."""
    if result[0] != "ok":
        return result[0]
    fold = lambda v: re.sub(r"\s+'$", "'", v.casefold())
    arrange = list if ordered else sorted          # with --ordered, the order of rows is part of the answer
    return [(label, [c[0] for c in cols], arrange(tuple(fold(v) for v in r) for r in rows))
            for label, cols, rows in result[1]]


def _values_only(result: tuple):
    """The rows without column types."""
    if result[0] != "ok":
        return result[0]
    return [(label, [c[0] for c in cols], rows) for label, cols, rows in result[1]]


def _describe(a: tuple, b: tuple) -> str:
    if a[0] == "err":
        return f"the old script fails and the new one runs: {a[1]}"
    if b[0] == "err":
        return f"the new script fails: {b[1]}"
    old, new = {x[0]: x for x in a[1]}, {x[0]: x for x in b[1]}
    if set(old) != set(new):
        return f"they produce different things: only old {sorted(set(old) - set(new))}, only new {sorted(set(new) - set(old))}"
    for label, (_, cols, rows) in old.items():
        _, ncols, nrows = new[label]
        if ("dropped", "") in (cols[:1] or [None]) + (ncols[:1] or [None]) and cols != ncols:
            side = "new" if ncols[:1] == [("dropped", "")] else "old"
            return f"{label}: only the {side} script drops it"
        if [c[0] for c in cols] != [c[0] for c in ncols]:
            return f"{label}: the columns changed from {[c[0] for c in cols]} to {[c[0] for c in ncols]}"
        if rows != nrows:
            return f"{label}: {len(rows)} rows before, {len(nrows)} after, and they are not the same rows"
    return "the column types changed"


def _type_changes(a: tuple, b: tuple) -> list[str]:
    new = {x[0]: x[1] for x in b[1]}
    return [f"{label}.{c[0]} {c[1]} -> {n[1]}" for label, cols, _ in a[1]
            for c, n in zip(cols, new.get(label, [])) if c[1] != n[1]]


def _data_types_differ(change: str) -> bool:
    """`label.column old -> new`: more than whether the column may be NULL."""
    old, _, new = change.rpartition(" -> ")
    return not old.endswith(" " + new.removesuffix(" not null")) and \
        not old.removesuffix(" not null").endswith(" " + new.removesuffix(" not null"))


def _typed(result: tuple) -> str:
    return "\n".join(f"{label} ({', '.join(f'{c[0]} {c[1]}' for c in cols)})" for label, cols, _ in result[1])


def _show(result: tuple, other: tuple) -> str:
    if result[0] == "err":
        return "error: " + result[1]
    rest = {x[0]: x for x in other[1]} if other[0] == "ok" else {}
    parts = []
    for label, cols, rows in result[1]:
        if label in rest and rest[label][1:] == (cols, rows):
            continue
        head = ", ".join(c[0] for c in cols)
        body = "\n".join(", ".join(r) for r in rows[:12]) or "(no rows)"
        parts.append(f"{label} ({head})\n{body}" + (f"\n... {len(rows)} rows" if len(rows) > 12 else ""))
    return "\n".join(parts)


def _shrink(differs, data: dict, attempts: int = 60) -> dict:
    for table in list(data):
        rows = list(data[table])
        size = max(1, len(rows) // 2)
        while rows and size and attempts > 0:
            i = 0
            while i < len(rows) and attempts > 0:
                trial = rows[:i] + rows[i + size:]
                attempts -= 1
                if differs({**data, table: trial}):
                    rows = trial
                else:
                    i += size
            size //= 2
        data = {**data, table: rows}
    return data


def _literal(value, engine: str) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bytes):
        return f"X'{value.hex()}'" if engine != "sqlserver" else "0x" + value.hex()
    if isinstance(value, (int, float)):
        return str(value)
    if engine == "oracle" and isinstance(value, dt.datetime):
        return f"TIMESTAMP '{value}'"
    if engine == "oracle" and isinstance(value, dt.date):
        return f"DATE '{value}'"
    text = value.isoformat() if isinstance(value, (dt.date, dt.time)) else str(value)
    return "'" + text.replace("'", "''") + "'"


def _repro(runner: Runner, data: dict, old: str, new: str) -> str:
    e = runner.engine
    lines = [f"-- fixwitness: run on an empty {e.name} database"]
    for table, cols in runner.tables.items():
        defs = ", ".join(f"{e.quote(c)} {k}{'' if null else ' NOT NULL'}" for c, k, null, _ in cols)
        lines.append(f"CREATE TABLE {e.quote(table)} ({defs});")
        for row in data.get(table, []):
            lines.append(f"INSERT INTO {e.quote(table)} VALUES ({', '.join(_literal(v, e.name) for v in row)});")
    return "\n".join(lines + ["", "-- old", old.strip(), "", "-- new (run after removing what old created)", new.strip(), ""])


def _result(verdict: str, status: str, detail: str, **more) -> dict:
    return dict(verdict=verdict, status=status, detail=detail, **more)


def verify_engine(old_text: str, new_text: str, engine_name: str, schema_text: str | None = None,
                  max_inputs: int = 40, seed: int = 1337, ordered: bool = False, budget_s: int = 600,
                  url: str | None = None, variables: dict[str, str] | None = None) -> dict:
    # a byte-order mark, as editors on Windows write it, is not part of the script
    old_text, new_text = old_text.lstrip("\ufeff"), new_text.lstrip("\ufeff")
    schema_text = schema_text and schema_text.lstrip("\ufeff")
    moved = moved_schemas(old_text, new_text)
    try:
        old, new = (fill(t, dict(variables or {})) for t in (old_text, new_text))
        if engine_name == "oracle":
            old, new = without_sqlplus(old), without_sqlplus(new)
        schema = fill(schema_text or "", dict(variables or {}))
        dropped_lines = 0
        if engine_name == "mysql":
            (old, a), (new, b), (schema, c) = bare_comments(old), bare_comments(new), bare_comments(schema)
            dropped_lines = a + b + c
            old, new, schema = mysql_text(old), mysql_text(new), mysql_text(schema)
        if plain(old) == plain(new) and not moved:
            filled = " with these --var values" if variables else ""
            return _result("equivalent", "PASS", f"the scripts are identical{filled}, apart from comments, layout and the "
                           "case of words outside strings; nothing was run")
        missing = missing_parameters(old, engine_name) or []
        missing = sorted(set(missing) | set(missing_parameters(new, engine_name)))
        if missing:
            offered = table_name_values(missing, old, new)
            hint = "" if not offered else ". Used only as a table name, so a made-up one will do: " + \
                " ".join(f"--var {k}={v}" for k, v in offered.items())
            return _result("unverified", "NEEDS_INPUT", f"nothing was run: give a value for {', '.join(missing[:8])} "
                           f"(--var NAME=VALUE){hint}", **({"suggested_vars": offered} if offered else {}))
        clocks = 0
        if engine_name in ("sqlserver", "oracle"):
            (old, a), (new, b), (schema, c) = (fixed_clock(t, engine_name) for t in (old, new, schema))
            clocks = a + b + c
        check_text(old, engine_name)
        check_text(new, engine_name)
        if not schema_text and not (_creates(old) and _creates(new)):    # self-contained scripts need none
            return _result("unverified", "NEEDS_SCHEMA", "nothing was run: --engine needs the table definitions "
                           "(--schema FILE with CREATE TABLE statements)")
        dialect = {"sqlserver": "tsql", "mysql": "mysql", "oracle": "oracle"}.get(engine_name)
        with serverdb.server(engine_name, url) as engine:
            rec = _check(engine, old, new, schema, dialect, max_inputs, seed,
                         ordered, budget_s)
        if moved and rec["verdict"] == "equivalent":
            rec.update(verdict="unverified", status="UNSURE", detail="the scripts now name a different schema, which one "
                       "test database cannot show: " + "; ".join(moved[:6]))
        if rec["verdict"] == "equivalent" and _unspaced(definitions_of(old)) != _unspaced(definitions_of(new)):
            rec.update(verdict="unverified", status="UNSURE", detail="same rows and columns, but a definition changed "
                       "that running does not compare (constraints, defaults, indexes, views, routines or grants)")
        elif rec["verdict"] == "equivalent" and (clocks or engine_name == "mysql" and (reads_clock(old) or
                                                                                      reads_clock(new))):
            rec.update(verdict="unverified", status="UNSURE", detail="no difference with the clock held at one fixed "
                       "time, but the scripts use the current time and other times were not tried")
        if clocks:
            rec.setdefault("notes", []).append("the current time was read as a fixed time on 1 January 2030")
        if dropped_lines:
            rec.setdefault("notes", []).append(f"{dropped_lines} line(s) starting with -- and no space were read as "
                                               "comments, which the MySQL server itself does not do")
        unmatched = dict.fromkeys(n for t in (old_text, new_text) for n in unmatched_values(t, dict(variables or {})))
        if unmatched:
            rec["detail"] += ". Note: " + "; ".join(unmatched)
        return rec
    except Refused as exc:
        return _result("unverified", "UNSURE", f"nothing was run: {exc}")
    except serverdb.Unavailable as exc:
        return _result("error", "UNSURE", f"nothing was run: {exc}")


def _check(engine, old: str, new: str, schema_text: str, dialect, max_inputs: int, seed: int, ordered: bool,
           budget_s: int) -> dict:
    runner = Runner(engine, ordered)
    rec = _compare(runner, old, new, schema_text, dialect, max_inputs, seed, budget_s)
    if runner.uncommented:
        rec.setdefault("notes", []).append(f"{len(runner.uncommented)} statement(s) in --schema ran only with their "
                                           "`--` comments that have no space removed, which the MySQL server itself "
                                           "does not do")
    if runner.zero_dates:
        rec.setdefault("notes", []).append("--schema holds defaults that MySQL's strict mode refuses today, so "
                                           "they were allowed")
    if runner.narrow:
        rec.setdefault("notes", []).append("tables in --schema are too wide for MySQL's default utf8mb4 character set, "
                                           "so the test database used latin1")
    if runner.skipped:
        first, why = next(iter(runner.skipped.items()))
        rec.setdefault("notes", []).append(f"{len(runner.skipped)} statement(s) that both scripts hold were left out "
                                           f"because --schema already has their effect, for example: {first[:80]} ({why})")
    if runner.left_out:
        rec.setdefault("notes", []).append("both scripts add these, so the test tables were built without them: " +
                                           ", ".join(runner.left_out[:8]))
    if rec["verdict"] == "equivalent" and (unseen := unseen_drops(old, new, set(runner.tables))):
        rec.update(verdict="unverified", status="UNSURE", detail="only one script drops " + ", ".join(unseen[:6]) +
                   ", which the test database does not hold, so running shows no difference either way (define it "
                   "in --schema)")
    if rec.get("guessed"):
        listed = "; ".join(f"{t.replace('fw_temp_', '#')}({', '.join(c)})" for t, c in rec.pop("guessed").items())
        rec["detail"] += f" (definitions guessed for {listed})"
    rec["engine"] = engine.name
    if runner.failed:
        rec.setdefault("notes", []).append(f"{len(runner.failed)} table(s) in --schema could not be created: "
                                           f"{runner.failed[0]}")
    return rec


def _compare(runner: Runner, *args) -> dict:
    guessed: dict = {}
    rec = _compare_inputs(runner, *args, guessed=guessed)
    return dict(rec, guessed=guessed) if guessed else rec


def _compare_inputs(runner: Runner, old: str, new: str, schema_text: str, dialect, max_inputs: int, seed: int,
             budget_s: int, guessed: dict) -> dict:
    import time
    deadline = time.monotonic() + budget_s
    engine = runner.engine
    definitions = split_script(schema_text, engine.name)
    taken_out, added = added_by_both(old, new, schema_text, engine)
    definitions += taken_out
    runner.constrained = bool(re.search(r"(?i)\b((references|primary\s+key|unique)\b|check\s*\()", _NOISE.sub(" ", schema_text)))
    runner.fresh = any(not d.lower().startswith("create table") for d in definitions_of(old) + definitions_of(new))
    old_p, new_p = split_script(old, engine.name), split_script(new, engine.name)
    runner.left_out = added
    runner.shared = {plain(p) for p in old_p} & {plain(p) for p in new_p}
    runner.create(definitions, _creates_anew(old) & _creates_anew(new))
    views = views_used(definitions, old + "\n" + new)
    tables = runner.read_tables(old + "\n" + new, views)
    if engine.name in ("sqlserver", "mysql"):
        # a temporary table from an earlier step cannot outlive a connection, so it becomes an ordinary one
        # (`#name` is T-SQL; in MySQL `#` starts a comment)
        made = _creates(old) | _creates(new)
        borrowed = {n for n in re.findall(r"#(\w+)", _NOISE.sub(" ", old + new)) if "#" + n.lower() not in made} \
            if engine.name == "sqlserver" else set()
        for n in borrowed:
            old_p, new_p = ([re.sub(rf"#{n}\b", f"fw_temp_{n}", p) for p in ps] for ps in (old_p, new_p))
        guessed.update(learn_tables(runner, old_p, new_p, _creates(schema_text)))
        tables = runner.tables
    if not tables and not (_creates(old) | _creates(new)):
        return _result("unverified", "NEEDS_SCHEMA", "nothing was run: --schema defines none of the tables the scripts name")
    runner.temporary = sorted(n for n in _creates(old) | _creates(new) if n.startswith("#") and not n.startswith("##"))
    behind = "".join("\n;\n" + re.split(r"(?i)\bas\b", body, maxsplit=1)[-1] for body in views.values())   # joins, literals
    values = Values(old + behind, new + behind, dialect, seed)
    ran_ok, seen, failures, types, unstable, total, load_errors = 0, set(), {}, set(), 0, 0, ""
    new_failures: dict = {}
    retyped = None                       # the first input that showed a column with another data type
    either_way = 0                       # inputs on which both scripts picked letter case arbitrarily
    outputs: list = []
    filled: dict = {}                    # (output, column) -> whether it ever held a value

    def pair(data):
        return runner.run(old_p, data), runner.run(new_p, data)

    def accepted(data):
        if runner.constrained:
            try:
                return runner.load(data)
            except Exception:
                pass                      # run() reports why the rows cannot be loaded
        return data

    def repeated(data, a, b):
        """The same answers again, also with the rows stored in reverse order. Returns (they are, and the runs)."""
        again, reverse = pair(data), pair({t: r[::-1] for t, r in data.items()})
        same = again == (a, b) and _values_only(reverse[0]) == _values_only(a) \
            and _values_only(reverse[1]) == _values_only(b)
        return same, again, reverse

    def only_spelling(a, b, again, reverse):
        """Both scripts answer alike apart from letter case, and each picks the case by chance: a case-insensitive
        collation treats the values as one, so this input cannot tell the scripts apart."""
        if engine.name not in ("sqlserver", "mysql") or len(
                {repr(_one_spelling(r, runner.ordered)) for r in (a, b, *again, *reverse)}) != 1:
            return False
        return all(len({repr(_values_only(r)) for r in (side, again[i], reverse[i])}) > 1
                   for i, side in enumerate((a, b)))

    for label, data in datasets(tables, values, max_inputs if tables else 1):
        if time.monotonic() > deadline:
            break
        data = accepted(data)
        a, b = pair(data)
        if getattr(runner.engine, "admin", None) and any(x[0] == "err" and _DENIED.search(x[1]) for x in (a, b)):
            why = a[1] if a[0] == "err" else b[1]
            return _result("unverified", "UNSURE", "a script needs rights outside the test database, which a server "
                           f"given by --engine-url does not grant: {why}")
        if "load" in (a[0], b[0]):
            load_errors = a[1] if a[0] == "load" else b[1]
            continue
        total += 1
        if a[0] == "err" and b[0] == "err":
            failures[a[1]] = failures.get(a[1], 0) + 1
            new_failures[b[1]] = new_failures.get(b[1], 0) + 1
            if total >= 6 and not ran_ok:
                break
            continue
        if _values_only(a) != _values_only(b):
            same, again, reverse = repeated(data, a, b)
            if not same:
                if only_spelling(a, b, again, reverse):
                    either_way += 1
                    continue
                unstable += 1
                if unstable >= 3:
                    return _result("unverified", "UNSURE", "a script gives different results on the same rows (row "
                                   "order or something that changes between runs), so a difference proves nothing")
                continue

            def differs(d):
                x, y = pair(d)
                return "load" not in (x[0], y[0]) and x[0] == a[0] and y[0] == b[0] and _values_only(x) != _values_only(y)

            small = accepted(_shrink(differs, data))
            x, y = pair(small)
            if "load" in (x[0], y[0]) or _values_only(x) == _values_only(y):
                small = data                     # a difference that does not survive fewer rows: show it on all of them
                x, y = pair(small)
                if _values_only(x) == _values_only(y):
                    unstable += 1
                    continue
            if guessed and "err" in (x[0], y[0]):
                return _result("unverified", "UNSURE", f"{_describe(x, y)}; with guessed table definitions this may "
                               "not be real (give them in --schema)", inputs_run=total)
            shown = {t: (", ".join(c[0] for c in runner.tables[t]) + "\n" +
                         ("\n".join(", ".join(cell(v) for v in r) for r in small[t][:12]) or "(no rows)"))
                     for t in small}
            detail = _describe(x, y)
            if any(v is None for rows in small.values() for r in rows for v in r):
                values.nulls = 0                 # does it also show on rows without any NULL?
                full = datasets(tables, values, 12)
                if not any(rows for _, d in full[:1] for rows in d.values()):
                    full = full[1:]
                if all(_values_only(p) == _values_only(q) for p, q in (pair(d) for _, d in full)):
                    detail += " (seen only when a column is NULL: real only if your data has NULLs there)"
            return _result("different", "FAIL_DIVERGENCE", detail, inputs_run=total,
                           counterexample={"label": label, "tables": shown, "old_result": _show(x, y),
                                           "new_result": _show(y, x)},
                           repro_sql=_repro(runner, small, old, new))
        if a[0] == "ok":
            ran_ok += 1
            seen.add(repr(_values_only(a)))
            outputs += a[1]
            for label, cols, rows in a[1] + b[1]:
                for i, c in enumerate(cols):
                    filled[label, c[0]] = filled.get((label, c[0]), False) or any(r[i] != "NULL" for r in rows)
            changes = _type_changes(a, b)
            types.update(changes)
            if retyped is None and any(map(_data_types_differ, changes)):
                retyped = (label, data, a, b)
    if not ran_ok and not unstable and not either_way:
        why = max(failures, key=failures.get) if failures else load_errors or "no input could be loaded"
        other = max(new_failures, key=new_failures.get) if new_failures else why
        if re.search(r"invalid object name|doesn't exist|does not exist|is an undefined name|ORA-00942", why, re.I):
            return _result("unverified", "NEEDS_SCHEMA", f"neither script ran: {why} Add the definition (or the script "
                           "that creates it) to --schema", inputs_run=total)
        unreadable = _SYNTAX.search(why) and _SYNTAX.search(other)
        if other != why:
            why += f"; the new one: {other}"
        if unreadable:
            why += " (the server cannot read either script as filled in, so there is nothing to compare)"
        return _result("unverified", "UNSURE", f"neither script ran: {why}", inputs_run=total)
    if retyped:                           # a fact about the columns, however little of the change was exercised
        label, data, a, b = retyped
        detail = "the column types changed: " + "; ".join(sorted(filter(_data_types_differ, types))[:8])
        if guessed:
            return _result("unverified", "UNSURE", f"{detail}; with guessed table definitions this may not be real "
                           "(give them in --schema)", inputs_run=total)
        shown = {t: ", ".join(c[0] for c in runner.tables[t]) + "\n" +
                 ("\n".join(", ".join(cell(v) for v in r) for r in data[t][:12]) or "(no rows)") for t in data}
        return _result("different", "FAIL_DIVERGENCE", detail, inputs_run=total,
                       counterexample={"label": label, "tables": shown, "old_result": _typed(a), "new_result": _typed(b)},
                       repro_sql=_repro(runner, data, old, new))
    only_drops = outputs and all(cols == [("dropped", "")] for _, cols, _ in outputs)
    if unstable:
        return _result("unverified", "UNSURE", "a difference appeared that did not repeat on the same rows",
                       inputs_run=total)
    if tables and not only_drops and (ran_ok < MIN_BOTH_OK or len(seen) < MIN_DISTINCT):
        return _result("unverified", "UNSURE", f"no difference, but too little was exercised to say the scripts are the "
                       f"same: both ran on {ran_ok} inputs and the old one gave {len(seen)} different outputs",
                       inputs_run=total)
    touched = changed_words(old, new)
    idle = sorted({c for (_, c), held in filled.items() if not held and c.lower() in touched
                   and not (written_as_null(old, c) and written_as_null(new, c))})
    if idle and tables:
        return _result("unverified", "UNSURE", "no difference, but the change touches column "
                       f"{', '.join(idle[:5])}, which was NULL or absent in every output row, so it was not tested",
                       inputs_run=total)
    if types:
        return _result("unverified", "UNSURE", "same values and data types, but whether a column may be NULL "
                       "changed: " + "; ".join(sorted(types)[:8]), inputs_run=total)
    if not tables:
        return _result("equivalent", "PASS", "the scripts read no tables and leave the same results and tables behind",
                       inputs_run=total)
    left_out = f"; {either_way} inputs left out, where the database picks letter case by chance" if either_way else ""
    return _result("equivalent", "PASS", f"no difference on {ran_ok} inputs, the old script gave {len(seen)} different "
                   f"outputs on them (not a proof){left_out}", inputs_run=total)
