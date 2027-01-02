"""Read the SQL statements out of a Python file (an Airflow DAG) without importing or running it.

String constants, +, f-strings, .format, %, psycopg `sql.SQL(...).format(...)`, dedent and names bound once in their
scope are folded. A part that is only known at run time is replaced by a placeholder and listed, so a result can say
what it assumed. Airflow date templates are filled with a fixed date. Nothing here executes the file.
"""
from __future__ import annotations

import ast
import collections
import re
import sys
from dataclasses import dataclass, field

DATE = "2024-01-05"
_LIMIT = 200_000
_VERB = re.compile(
    r"^(\(\s*)*(select|with|insert|update|delete|create|merge|truncate|refresh|drop|alter|call|comment|grant|revoke|"
    r"copy|vacuum|analyze|analyse|do|lock|set|begin|commit|rollback|msck|export)\b", re.I)
_SHAPE = {   # what must follow the verb, so that English text ("Update the table") is not taken for SQL
    "select": r"select\b.+?(\bfrom\b|\(|::|'|\b\d)", "with": r"with\b.+?\bas\s*(not\s+materialized\s*|materialized\s*)?\(",
    "insert": r"insert\s+into\b", "update": r"update\s+[\w.\"{}]+(\s+(as\s+)?\w+)?\s+set\b", "delete": r"delete\s+from\b",
    "create": r"create\s+(or\s+replace\s+)?((global|local)\s+)?(temp|temporary|unlogged)?\s*(table|view|materialized|index|"
              r"unique|schema|function|procedure|type|sequence|extension|trigger)\b",
    "merge": r"merge\s+into\b", "truncate": r"truncate\s+(table\s+)?[\w.\"{}]+", "refresh": r"refresh\s+materialized\b",
    "drop": r"drop\s+(table|view|materialized|index|schema|function|type|sequence)\b",
    "alter": r"alter\s+(table|view|materialized|index|schema|function|type|sequence)\b",
    "call": r"call\s+[\w.\"]+\s*\(", "comment": r"comment\s+on\b", "grant": r"grant\b.+\bon\b.+\bto\b",
    "revoke": r"revoke\b.+\bon\b.+\bfrom\b", "copy": r"copy\b.+\b(from|to)\b", "vacuum": r"vacuum\b",
    "analyze": r"analy[sz]e\b\s*[\w.\"]*\s*;?\s*$", "analyse": r"analy[sz]e\b\s*[\w.\"]*\s*;?\s*$",
    "do": r"do\s+(\$|language\b)", "lock": r"lock\s+table\b", "set": r"set\s+\w+[\w.]*\s*(=|to\b)",
    "msck": r"msck\s+(repair\s+)?table\b", "export": r"export\s+data\b",
    "begin": r"begin\s*;?\s*$", "commit": r"commit\s*;?\s*$", "rollback": r"rollback\s*;?\s*$",
}
_MESSAGE_CALLS = {"debug", "info", "warning", "warn", "error", "critical", "exception", "print", "log", "fail",
                  "send_slack_msg", "format_exc"}
_DATEISH = re.compile(r"(?i)(^|_|\.|\b)(ds|date|dt|start|end|day|month|execution_date|logical_date|data_interval\w*)($|_|\.|\b)")
_SHELL = re.compile(r"""(?:\bpsql\b[^\n]*?\s-c|\s-sql)\s+(?:"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)')""", re.S)


@dataclass
class Statement:
    text: str
    line: int
    assumed: tuple = field(default=())


def _placeholder(node) -> str:
    return "fwx_" + (re.sub(r"\W+", "_", ast.unparse(node))[:40].strip("_").lower() or "value")


class _Scopes:
    """Where each name is bound once, scope by scope."""

    def __init__(self, tree):
        self.parent = {c: n for n in ast.walk(tree) for c in ast.iter_child_nodes(n)}
        self.bound: dict = {}
        self.calls: dict = {}    # function name -> the calls written to it
        self.keyed: dict = {}    # dict key -> the values it is given in dict literals
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                self.calls.setdefault(node.func.id, []).append(node)
            elif isinstance(node, ast.Dict):
                for key, value in zip(node.keys, node.values):
                    if isinstance(key, ast.Constant) and isinstance(key.value, str):
                        self.keyed.setdefault(key.value, []).append(value)
            targets = []
            if isinstance(node, ast.Assign):
                targets = [(t, node.value) for t in node.targets]
            elif isinstance(node, ast.AnnAssign):
                targets = [(node.target, node.value)]
            elif isinstance(node, (ast.AugAssign, ast.For, ast.AsyncFor, ast.comprehension)):
                targets = [(node.target, None)]
            elif isinstance(node, ast.arg):
                self.bound.setdefault((self.scope(node), node.arg), []).append(None)
            for target, value in targets:
                if isinstance(target, ast.Name):
                    self.bound.setdefault((self.scope(node), target.id), []).append(value)
                else:
                    for name in ast.walk(target):
                        if isinstance(name, ast.Name):
                            self.bound.setdefault((self.scope(node), name.id), []).append(None)

    def scope(self, node):
        node = self.parent.get(node)
        while node is not None and not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module)):
            node = self.parent.get(node)
        return node

    def keyed_value(self, key: str):
        """The one literal every dict in the file gives `key`, such as a DAG's params, or None."""
        given = self.keyed.get(key, [])
        if given and all(isinstance(v, ast.Constant) and isinstance(v.value, str) and v.value == given[0].value for v in given):
            return given[0]
        return None

    def passed(self, function, name: str, depth: int = 0):
        """The one literal every call in the file passes for the parameter `name`, or None."""
        if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)) or depth > 3:
            return None
        params = [a.arg for a in function.args.posonlyargs + function.args.args]
        got = []
        for call in self.calls.get(function.name, []):
            arg = next((k.value for k in call.keywords if k.arg == name), None)
            if arg is None and name in params and params.index(name) < len(call.args):
                arg = call.args[params.index(name)]
            if isinstance(arg, ast.Name):
                arg = self.value(arg, depth + 1)
            if not (isinstance(arg, ast.Constant) and isinstance(arg.value, str)):
                return None
            got.append(arg)
        return got[0] if got and len({a.value for a in got}) == 1 else None

    def value(self, use, depth: int = 0):
        """The one value `use` (a Name) can hold, or None."""
        scope = self.scope(use)
        while scope is not None:
            found = self.bound.get((scope, use.id))
            if found is not None:
                if len(found) != 1:
                    return None
                return found[0] if found[0] is not None else self.passed(scope, use.id, depth)
            scope = self.scope(scope)
        return None


class _Fold:
    def __init__(self, scopes):
        self.scopes = scopes

    def __call__(self, node, assumed: set, depth: int = 0) -> str | None:
        """The string `node` evaluates to, or None when nothing of it is known."""
        if depth > 12 or node is None:
            return None
        out = self._fold(node, assumed, depth + 1)
        return None if out is None or len(out) > _LIMIT else out

    def part(self, node, assumed, depth) -> str:
        got = self(node, assumed, depth)
        if got is not None:
            return got
        for _ in range(4):   # `c = f(x)` then `{c}` is the same part as `{f(x)}`
            bound = self.scopes.value(node) if isinstance(node, ast.Name) else None
            if not isinstance(bound, ast.Call):
                break
            node = bound
        assumed.add(ast.unparse(node)[:80])
        return DATE if _DATEISH.search(ast.unparse(node)) else _placeholder(node)

    def _fold(self, node, assumed, depth):
        if isinstance(node, ast.Constant):
            if isinstance(node.value, str):
                return node.value
            return str(node.value) if type(node.value) in (int, float) else None
        if isinstance(node, ast.Name):
            return self(self.scopes.value(node), assumed, depth)
        if isinstance(node, ast.JoinedStr):
            return "".join(p.value if isinstance(p, ast.Constant) else self.part(p.value, assumed, depth) for p in node.values)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            a, b = self(node.left, assumed, depth), self(node.right, assumed, depth)
            if a is None and b is None:
                return None
            return (a if a is not None else self.part(node.left, assumed, depth)) + \
                (b if b is not None else self.part(node.right, assumed, depth))
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
            text = self(node.left, assumed, depth)
            if text is None:
                return None
            args = node.right.elts if isinstance(node.right, ast.Tuple) else [node.right]
            values = iter(self.part(a, assumed, depth) for a in args)
            return re.sub(r"%[sdr]", lambda m: next(values, m[0]), text)
        if isinstance(node, ast.Call):
            return self._call(node, assumed, depth)
        if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str) \
                and re.match(r"(context|kwargs|params)\b", ast.unparse(node.value)):
            return self(self.scopes.keyed_value(node.slice.value), assumed, depth)
        return None

    def _call(self, node, assumed, depth):
        name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
        if name == "Identifier":
            parts = [self.part(a, assumed, depth) for a in node.args]
            return ".".join('"' + p.replace('"', '""') + '"' for p in parts) if parts else None
        if name == "Literal" and len(node.args) == 1:
            return "'" + self.part(node.args[0], assumed, depth).replace("'", "''") + "'"
        if name in ("SQL", "text", "dedent", "cleandoc") and node.args:
            return self(node.args[0], assumed, depth)
        if not isinstance(node.func, ast.Attribute):
            return None
        base = self(node.func.value, assumed, depth)
        if base is None:
            return None
        if name in ("strip", "lstrip", "rstrip", "lower", "upper") and not node.args:
            return getattr(base, name)()
        if name == "format":
            positional = [self.part(a, assumed, depth) for a in node.args]
            named = {k.arg: self.part(k.value, assumed, depth) for k in node.keywords if k.arg}
            count = iter(range(len(positional) + _LIMIT))

            def put(m):
                if m[0] in ("{{", "}}"):
                    return m[0][0]
                key = m[1]
                index = next(count) if key == "" else int(key) if key.isdigit() else None
                if index is not None and index < len(positional):
                    return positional[index]
                if key in named:
                    return named[key]
                assumed.add("{" + key + "}")
                return "fwx_" + (re.sub(r"\W+", "_", key).strip("_") or "value")

            return re.sub(r"\{\{|\}\}|\{(\w*)[^{}]*\}", put, base)
        return None


def _templates(sql: str, assumed: set) -> str:
    """Airflow/Jinja templates and driver parameters, filled with fixed values."""
    def jinja(m):
        inner = m[1].strip()
        if "nodash" in inner:
            return DATE.replace("-", "")
        if _DATEISH.search(inner):
            return DATE
        assumed.add("{{ " + inner[:60] + " }}")
        name = "fwx_" + (re.sub(r"\W+", "_", inner)[:40].strip("_").lower() or "value")
        before = m.string[max(0, m.start() - 20):m.start()]
        if before.count("'") % 2 == 0 and re.search(r"(=|<|>|\(|,|\bbetween|\band|\bin|\bthen|\belse)\s*$", before, re.I):
            return "'1'"   # a value, not a name
        return name

    sql = re.sub(r"\{#.*?#\}", " ", sql, flags=re.S)
    if "{%" in sql:
        assumed.add("{% ... %} blocks removed")
        sql = re.sub(r"\{%.*?%\}", " ", sql, flags=re.S)
    sql = re.sub(r"\{\{(.*?)\}\}", jinja, sql, flags=re.S)

    def cast_to_a_date(m):
        return re.match(r"(?i)\s*\)?\s*::\s*(timestamp|date)", m.string[m.end():]) \
            or re.search(r"(?i)\bcast\s*\(\s*$", m.string[:m.start()]) \
            and re.match(r"(?i)\s+as\s+(timestamp|date)", m.string[m.end():])

    def param(m):
        before = sql[max(0, m.start() - 60):m.start()]
        assumed.add("query parameters given fixed values")
        dated = _DATEISH.search(m.groupdict().get("name") or "") or re.search(
            r"(?i)(date|time|dt|day|month)\w*(\W*(=|<|>|between|and|::)\W*|\s+between\s+\S+\s+and\s+)$", before)
        dated = dated or cast_to_a_date(m)
        value = f"'{DATE}'" if dated else "'1'"
        if re.search(r"(?i)\boffset\s*$", before):   # a first page starts at row 0, so no row is skipped
            return "0"
        if re.search(r"(?i)\b(any|all)\s*\(\s*$", before):   # the parameter is a list
            return "'{" + (DATE if dated else "1") + "}'"
        if re.search(r"(?i)\bin\s*$", before):   # `IN %s` is given a tuple
            return f"({value})"
        head = re.sub(r"--[^\n]*|/\*.*?\*/", " ", sql[:m.start()], flags=re.S)
        columns = re.search(r"(?is)\binsert\s+into\s+[\w.\"]+\s*\(([^()]*)\)\s*values\s*$", head)
        if columns:   # execute_values: one placeholder stands for the whole list of rows
            return "(" + ", ".join(["'1'"] * len(columns[1].split(","))) + ")"
        return value

    def brace(m):
        """A {name} left in the string: it is filled somewhere else in the file."""
        name = m[1]
        dated = bool(_DATEISH.search(name))
        if m.string[:m.start()].count("'") % 2:
            if not name or not (dated or name.isidentifier()):
                return m[0]
            assumed.add("{" + name + "}")
            return DATE if dated else "fwx_" + name
        assumed.add("{" + name + "}")
        return f"'{DATE}'" if dated else "fwx_" + (name or "value")

    sql = re.sub(r"(?<!\{)\{([A-Za-z_]\w*)?\}(?!\})", brace, sql)

    def bare_date(m):
        """A date filled in with no quotes around it is arithmetic to the database, so it is quoted."""
        return m[0] if m.string[:m.start()].count("'") % 2 else f"'{m[0]}'"

    sql = re.sub(rf"(?<![\w.'-]){DATE}(?![\w'-])", bare_date, sql)

    def value(m):
        """A stand-in that is compared with something is a value, not the name of a column."""
        if m.string[:m.start()].count("'") % 2:
            return m[0]
        return m[1] + (f"'{DATE}'" if _DATEISH.search(m[2][4:]) or cast_to_a_date(m) else "'1'")

    # a list that the file builds as text, such as a tuple of ids or the rows of an insert
    sql = re.sub(r"(?i)(\b(?:in|values)\s+)(fwx_\w+)\b(?![.(])",
                 lambda m: m[0] if m.string[:m.start()].count("'") % 2 else m[1] + "('1')", sql)
    sql = re.sub(r"(?i)((?:=|<>|!=|<=|>=|<|>|\bin\s*\(|\bbetween\b|\blike\b|\blimit\b)\s*)(fwx_\w+)\b(?![.(])", value, sql)
    sql = re.sub(r"(?<!%)%(\((?P<name>[\w:.-]+)\))?s", param, sql).replace("%%", "%")
    if re.match(r"(?is)\s*(create|prepare)\b", sql):   # there $1 is an argument of the thing being defined
        return sql
    return re.sub(r"(?s)('(?:[^']|'')*'|\$(\w*)\$.*?\$\2\$)|\$\d+\b", lambda m: m[0] if m[1] else param(m), sql)


def _strip_comments(sql: str) -> str:
    return re.sub(r"\A(\s+|--[^\n]*(\n|\Z)|/\*.*?\*/)+", "", sql, flags=re.S)


def looks_like_sql(text: str) -> bool:
    body = _strip_comments(text)
    verb = _VERB.match(body)
    return bool(verb) and bool(re.match(_SHAPE[verb[2].lower()], body[verb.start(2):], re.I | re.S))


_BLOCK = re.compile(r"(?is)begin(?:\s+(?:transaction|work))?\s*;?\s*"
                    r"(?=(?:truncate|delete|insert|update|merge)\b)(.*?)(?:\bend\b\s*;?\s*/?\s*)?$")


def _unblock(text: str) -> str:
    """The statements inside `BEGIN ... END` (or after `BEGIN;`), read as if they were written alone."""
    m = _BLOCK.match(_strip_comments(text))
    return m[1].strip() if m and looks_like_sql(m[1]) else text


def _is_message(node, parent) -> bool:
    while node in parent:
        node = parent[node]
        if isinstance(node, ast.Raise):
            return True
        if isinstance(node, ast.Call):
            name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            if name in _MESSAGE_CALLS:
                return True
        if isinstance(node, ast.stmt):
            return False
    return False


_MESSAGE_LISTS = re.compile(r"(?i)(\w*_)?(lines|messages?|msg)")


def _message_lists(tree) -> set:
    """The parts appended to a list of message lines (one that also holds text that is not SQL): the SQL written
    there is shown to a person, not run."""
    parts: dict = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) \
                and isinstance(node.value, ast.List):
            name, given = node.targets[0].id, node.value.elts
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "append" \
                and isinstance(node.func.value, ast.Name) and len(node.args) == 1:
            name, given = node.func.value.id, node.args
        else:
            continue
        if _MESSAGE_LISTS.fullmatch(name):
            parts.setdefault(name, []).extend(given)

    def words(part) -> bool:
        if isinstance(part, ast.JoinedStr):
            text = "".join(v.value if isinstance(v, ast.Constant) else "x" for v in part.values)
        else:
            text = part.value if isinstance(part, ast.Constant) and isinstance(part.value, str) else ""
        return bool(text.strip()) and not looks_like_sql(text.strip())

    return {n for given in parts.values() if any(map(words, given)) for part in given for n in ast.walk(part)}


def _insert_rows(node, fold, assumed: set) -> str | None:
    """The INSERT a hook's insert_rows(table, rows, target_fields) runs, when the table and the columns are written out."""
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "insert_rows"):
        return None
    given = dict(zip(("table", "rows", "target_fields"), node.args))
    given.update((k.arg, k.value) for k in node.keywords if k.arg)
    replace, index = given.get("replace"), given.get("replace_index")
    upsert = replace is not None and not (isinstance(replace, ast.Constant) and not replace.value)
    keys = []
    if upsert:   # Postgres needs the columns that tell which row is replaced
        if isinstance(index, ast.Name):
            index = fold.scopes.value(index)
        keys = index.elts if isinstance(index, (ast.List, ast.Tuple)) else [index]
        if not keys or not all(isinstance(k, ast.Constant) and isinstance(k.value, str) for k in keys):
            return None
        keys = [k.value for k in keys]
    table, columns = fold(given.get("table"), assumed), given.get("target_fields")
    if isinstance(columns, ast.Name):
        columns = fold.scopes.value(columns)
    if table is None or not isinstance(columns, (ast.List, ast.Tuple)) \
            or not all(isinstance(c, ast.Constant) and isinstance(c.value, str) for c in columns.elts) or not columns.elts:
        return None
    names = [c.value for c in columns.elts]
    sql = f"INSERT INTO {table} ({', '.join(names)}) VALUES ({', '.join(['%s'] * len(names))})"
    if upsert:
        rest = ", ".join(f"{n} = EXCLUDED.{n}" for n in names if n not in keys)
        sql += f" ON CONFLICT ({', '.join(keys)}) " + (f"DO UPDATE SET {rest}" if rest else "DO NOTHING")
    return sql


def _join_appends(tree) -> None:
    """Fold `q = a` and a later `q += b` into `q = a + b` when nothing between them uses `q`."""
    for node in ast.walk(tree):
        for _, body in ast.iter_fields(node):
            if not (isinstance(body, list) and body and isinstance(body[0], ast.stmt)):
                continue
            kept: list = []
            open_: dict = {}   # name -> the assignment that can still be appended to
            for stmt in body:
                if isinstance(stmt, ast.AugAssign) and isinstance(stmt.op, ast.Add) and isinstance(stmt.target, ast.Name) \
                        and stmt.target.id in open_:
                    last = open_[stmt.target.id]
                    last.value = ast.copy_location(ast.BinOp(last.value, ast.Add(), stmt.value), last.value)
                    continue
                for used in {n.id for n in ast.walk(stmt) if isinstance(n, ast.Name)} & set(open_):
                    del open_[used]
                if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
                    open_[stmt.targets[0].id] = stmt
                kept.append(stmt)
            body[:] = kept


_SQL_INSIDE = re.compile(r"(?is)\b(select\s.{0,400}?\sfrom\s|insert\s+into\s|delete\s+from\s|alter\s+table\s|drop\s+(table|view|index)\s"
                         r"|create\s+((unique\s+)?(non)?clustered\s+)?(table|view|index|procedure)\s|merge\s+\S+\s+(as\s+\w+\s+)?using\s)")


def unread_sql(source: str) -> list[str]:
    """Text in the file that looks to hold SQL but is not read as a statement, such as SQL after other words."""
    tree = ast.parse(source)
    scopes = _Scopes(tree)
    docs = {n.value for n in ast.walk(tree) if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)}
    found = []
    for node in ast.walk(tree):
        if node in docs or not isinstance(node, (ast.Constant, ast.JoinedStr)):
            continue
        if isinstance(node, ast.JoinedStr):
            text = "".join(p.value if isinstance(p, ast.Constant) else "fwx" for p in node.values)
        elif isinstance(node.value, str) and not isinstance(scopes.parent.get(node), ast.JoinedStr):
            text = node.value
        else:
            continue
        if _SQL_INSIDE.search(text) and not looks_like_sql(_unblock(text)) and not _is_message(node, scopes.parent):
            found.append(" ".join(text.split()))
    return sorted(found)


def statements(source: str) -> list[Statement]:
    """Every SQL string in the file, in file order. Raises SyntaxError when the file is not Python 3."""
    tree = ast.parse(source)
    _join_appends(tree)
    scopes = _Scopes(tree)
    fold = _Fold(scopes)
    docs = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            docs.add(node.value)
    found, inner = [], _message_lists(tree)
    for node in ast.walk(tree):   # breadth first: an outer expression is seen before its parts
        if node in inner or node in docs or not isinstance(node, (ast.Constant, ast.JoinedStr, ast.BinOp, ast.Call)):
            continue
        assumed: set = set()
        text = _insert_rows(node, fold, assumed) or fold(node, assumed)
        if text is None:
            continue
        shell = [a or b for a, b in _SHELL.findall(text)]
        texts = [t.replace('\\"', '"') for t in shell] if shell else [text]
        texts = [_unblock(t) for t in texts]
        if not any(looks_like_sql(t) for t in texts):
            if isinstance(node, ast.JoinedStr):   # a piece between two filled values is not a statement of its own
                inner.update(v for v in node.values if isinstance(v, ast.Constant))
            continue
        inner.update(ast.walk(node))
        if _is_message(node, scopes.parent):
            continue
        for t in texts:
            noted = set(assumed)
            t = _templates(t, noted).strip()
            if looks_like_sql(t):
                found.append(Statement(t, node.lineno, tuple(sorted(noted))))
    return sorted(found, key=lambda s: s.line)


# ---- how the file runs its tasks: schedule, tasks, their settings and their order, read without running it

_WORDS_ONLY = re.compile(r"^(doc(_\w+)?|description|tags|owner|owner_links|\w*display_name)$")   # change nothing that runs
_RENAMED = {"schedule_interval": "schedule", "timetable": "schedule", "concurrency": "max_active_tasks",
            "DummyOperator": "EmptyOperator"}
_WRITTEN = "bash_command as written"   # a command with parts only known at run time
_FROM_FUNCTION = (_WRITTEN, "bash_command", "python_callable", "op_args", "op_kwargs")


@dataclass
class Shape:
    dags: list                  # each {setting: (compared, shown)}
    tasks: dict | None          # task id -> {setting: (compared, shown)}; None when some id cannot be told
    edges: set | None           # (before, after); None when some end of an arrow cannot be told
    functions: dict = field(default_factory=dict)   # name -> its code, to see a pure rename
    known: dict = field(default_factory=dict)       # the tasks whose id is written once, even when not all are
    bodies: dict = field(default_factory=dict)      # task id -> its code, for a function used as a task
    untold: list = field(default_factory=list)      # the code that makes tasks whose id cannot be told
    repeated: dict = field(default_factory=dict)    # (function, task id) -> settings, for an id written in several


def _squash(text: str) -> str:
    return " ".join(text.split()).rstrip("; ")


def _call_name(node) -> str:
    func = node.func if isinstance(node, ast.Call) else node
    return func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")


def _render(node, scopes, depth: int = 0) -> str:
    """`node` as text, with names bound once replaced by what they hold and layout inside strings removed."""
    if depth > 6:
        return ast.unparse(node)
    again = lambda n: _render(n, scopes, depth + 1)
    if isinstance(node, ast.Constant):
        return repr(_squash(node.value)) if isinstance(node.value, str) else repr(node.value)
    if isinstance(node, ast.Name):
        value = scopes.value(node)
        return node.id if value is None else again(value)
    if isinstance(node, ast.JoinedStr):
        parts = []
        for p in node.values:
            text = p.value if isinstance(p, ast.Constant) else again(p.value)
            if not isinstance(p, ast.Constant):   # a part that is only known at run time says nothing about a change
                text = text[1:-1] if text[:1] in "'\"" else "{...}"
            parts.append(str(text))
        return repr(_squash("".join(parts)))
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return "[" + ", ".join(map(again, node.elts)) + "]"
    if isinstance(node, ast.Dict):
        return "{" + ", ".join(f"{again(k) if k else '**'}: {again(v)}" for k, v in zip(node.keys, node.values)) + "}"
    if isinstance(node, ast.Call):
        args = [again(a) for a in node.args] + [f"{k.arg or '**'}={again(k.value)}" for k in node.keywords]
        return f"{ast.unparse(node.func)}({', '.join(args)})"
    return ast.unparse(node)


_UNKNOWN = ("?", "?")   # a setting that is there, with a value only known at run time


def _unknown(node, scopes, depth: int = 0) -> bool:
    """Whether what `node` holds is not written in the file: a parameter, a loop variable, a name bound twice."""
    if depth > 6 or isinstance(node, (ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
        return True
    if isinstance(node, ast.Name):
        value = scopes.value(node)
        if value is not None:
            return _unknown(value, scopes, depth + 1)
        scope = scopes.scope(node)
        while scope is not None:
            if (scope, node.id) in scopes.bound:
                return True
            scope = scopes.scope(scope)
        return False   # a function or an import, named the same way on both sides
    if isinstance(node, ast.keyword):
        return node.arg is None or _unknown(node.value, scopes, depth + 1)
    return any(_unknown(c, scopes, depth + 1) for c in ast.iter_child_nodes(node) if isinstance(c, (ast.expr, ast.keyword)))


def _settings(call, scopes, skip=()) -> dict:
    out = {}
    pairs = [(f"argument {i + 1}", a) for i, a in enumerate(call.args)]
    for k in call.keywords:
        bundle = scopes.value(k.value) if k.arg is None and isinstance(k.value, ast.Name) else None
        if isinstance(bundle, ast.Dict) and all(isinstance(x, ast.Constant) and isinstance(x.value, str) for x in bundle.keys):
            pairs += [(x.value, v) for x, v in zip(bundle.keys, bundle.values)]   # `**config`, written out in the file
        else:
            pairs.append((k.arg or "**", k.value))
    for name, value in pairs:
        name = _RENAMED.get(name, name)
        if name in skip or _WORDS_ONLY.match(name):
            continue
        held = scopes.value(value) if isinstance(value, ast.Name) else value
        if name in ("default_args", "params") and isinstance(held, ast.Dict) \
                and all(isinstance(k, ast.Constant) for k in held.keys):
            for key, item in zip(held.keys, held.values):
                if not _WORDS_ONLY.match(str(key.value)):
                    text = _render(item, scopes)
                    out[f"{name}.{key.value}"] = _UNKNOWN if _unknown(item, scopes) else (text, text)
            continue
        if name == "**" or _unknown(value, scopes):
            out[name] = _UNKNOWN
            if name == "bash_command" and isinstance(value, ast.JoinedStr):   # its written words can still be compared
                written = _render(value, scopes)
                out[_WRITTEN] = (written, written)
            continue
        text = _render(value, scopes)
        out[name] = (text, value.id if name == "python_callable" and isinstance(value, ast.Name) else text)
    return out


def _id_pattern(node) -> str | None:
    """What an id built as f"load_{name}" can come out as; None when it could be anything."""
    if not isinstance(node, ast.JoinedStr) or not any(isinstance(p, ast.Constant) for p in node.values):
        return None
    return "".join(re.escape(str(p.value)) if isinstance(p, ast.Constant) else ".*" for p in node.values)


def _cannot_make(other: Shape, mine: Shape, task_id: str) -> bool:
    """Whether none of the code in `other` whose ids cannot be told could make `task_id`, beyond what `mine` has too."""
    shared = {code for code, _ in mine.untold}
    return all(code in shared or pattern is not None and not re.fullmatch(pattern, task_id) for code, pattern in other.untold)


_LIBRARIES = {"airflow", "pendulum", "cosmos", "astro", "pandas", "numpy", "requests", "boto3", "psycopg2", "sqlalchemy",
              "yaml", "pyspark", "google", "great_expectations", "snowflake", "duckdb", "dotenv", "databricks", "psycopg",
              "clickhouse_connect", "clickhouse_driver", "clickhouse_provider", "pymysql", "pyodbc", "mysql", "oracledb",
              "redshift_connector", "trino", "asyncpg", "sqlmodel", "botocore", "kafka", "confluent_kafka", "pyarrow",
              "polars", "dbt", "minio"}   # libraries: none holds your SQL or makes your tasks


def _own_imports(tree) -> set:
    """The names the file imports from the project's own code."""
    theirs = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                top = (getattr(node, "module", None) or alias.name).split(".")[0]
                if getattr(node, "level", 0) or top not in sys.stdlib_module_names | _LIBRARIES:
                    theirs.add(alias.asname or alias.name.split(".")[0])
    return theirs


def _root(node) -> str | None:
    while isinstance(node, (ast.Attribute, ast.Call)):
        node = node.value if isinstance(node, ast.Attribute) else node.func
    return node.id if isinstance(node, ast.Name) else None


_RUNNERS = {"execute", "executemany", "exec_driver_sql", "run", "get_records", "get_first", "get_pandas_df", "get_df",
            "get_scalar", "command", "query", "read_sql"}
_SQLISH = re.compile(r"(?i)(^|_)(sql|query|queries|ddl|dml)($|_)")


def outside_sql(source: str) -> set:
    """Where the file takes SQL it runs from somewhere else: a project module or a file. A statement that one version
    writes out and the other takes from there may be the same one, moved."""
    tree = ast.parse(source)
    scopes, theirs = _Scopes(tree), _own_imports(tree)
    handed = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            handed += [k.value for k in node.keywords if k.arg in ("sql", "query", "statement")]
            if node.args and _call_name(node) in _RUNNERS:
                handed.append(node.args[0])
        elif isinstance(node, ast.Dict):
            handed += [v for k, v in zip(node.keys, node.values)
                       if isinstance(k, ast.Constant) and k.value in ("sql", "query")]
    found = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id in theirs and _SQLISH.search(n.id)
             and not re.match(r"(execute|run|fetch|log)_", n.id)}   # those run the SQL they are handed
    for value in handed:
        bound = scopes.value(value) if isinstance(value, ast.Name) else None
        value = value if bound is None else bound
        if isinstance(value, ast.Constant) and isinstance(value.value, str) and value.value.strip().endswith(".sql"):
            found.add(value.value.strip())
        elif isinstance(value, ast.Call) and _call_name(value) in ("read", "read_text"):
            found.add(ast.unparse(value))
        elif isinstance(value, (ast.Name, ast.Attribute, ast.Call)) and _root(value) in theirs \
                and not re.fullmatch(r"[A-Z][a-z]\w*", _root(value)):   # a model class, as in session.query(User)
            found.add(ast.unparse(value.func if isinstance(value, ast.Call) else value))
    return found


def _at_this_level(body):
    """The nodes of a DAG's own lines; what is written inside a function there runs later, as part of a task."""
    left = list(ast.iter_child_nodes(body))
    while left:
        node = left.pop(0)
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            yield node
            left = list(ast.iter_child_nodes(node)) + left


def _helper_calls(tree) -> list:
    """Calls, inside a DAG, to a function imported from the project's own code: it may make tasks of any name."""
    theirs = _own_imports(tree)
    bodies = []
    for node in ast.walk(tree):
        if isinstance(node, ast.With) and any(isinstance(i.context_expr, ast.Call) and
                                              _call_name(i.context_expr) in ("DAG", "TaskGroup") for i in node.items):
            bodies.append(node)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(
                ast.unparse(m.func if isinstance(m, ast.Call) else m).split(".")[-1] in ("dag", "task_group")
                for m in node.decorator_list):
            bodies.append(node)
    dags = {t.id for n in ast.walk(tree) if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call)
            and _call_name(n.value) == "DAG" for t in n.targets if isinstance(t, ast.Name)}

    def helper(node) -> bool:
        if not isinstance(node, ast.Call):
            return False
        root = node.func
        while isinstance(root, ast.Attribute):
            root = root.value
        return isinstance(root, ast.Name) and root.id in theirs

    placed = []   # written where a task goes: on a line of its own, beside an arrow, or handed the DAG
    for body in bodies:
        here = list(_at_this_level(body))
        arrows = [n for n in here if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.RShift, ast.LShift))]
        ends = [e for a in arrows for side in (a.left, a.right)
                for e in (side.elts if isinstance(side, (ast.List, ast.Tuple)) else [side])]
        named = {e.id for e in ends if isinstance(e, ast.Name)}
        placed += [e for e in ends if helper(e)]
        for node in here:
            if isinstance(node, ast.Expr) and helper(node.value):
                placed.append(node.value)
            elif isinstance(node, ast.Assign) and helper(node.value) and any(
                    isinstance(n, ast.Name) and n.id in named for target in node.targets for n in ast.walk(target)):
                placed.append(node.value)
    for node in ast.walk(tree):
        if helper(node) and any(isinstance(a, ast.Name) and a.id in dags
                                for a in [*node.args, *(k.value for k in node.keywords)]):
            placed.append(node)
    return [n for n in dict.fromkeys(placed) if not (re.search(r"(Operator|Sensor)$", _call_name(n)) or
                                                    any(k.arg == "task_id" for k in n.keywords))]


def _returned_command(function, fold) -> dict:
    returns = [n for n in ast.walk(function) if isinstance(n, ast.Return)]
    if len(returns) != 1 or returns[0].value is None:
        return {}
    assumed: set = set()
    text = fold(returns[0].value, assumed)
    if text is None or assumed:   # part of it is only known at run time
        return {"bash_command": _UNKNOWN}
    written = repr(_squash(text))   # as an operator's own command is held
    return {"bash_command": (written, written)}


def shape(source: str) -> Shape:
    """The DAGs, tasks and arrows written in the file."""
    tree = ast.parse(source)
    scopes = _Scopes(tree)
    fold = _Fold(scopes)
    dags, tasks, ids, variables, functions = [], {}, {}, {}, {}
    told = ordered = True
    bodies: dict = {}
    twice: set = set()
    untold: list = []
    marks: set = set()   # decorators already read with their function
    owners = {child: fn.name for fn in ast.walk(tree) if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
              for child in ast.walk(fn) if isinstance(child, ast.Call)}
    placed: dict = collections.defaultdict(list)

    def add(task_id, settings):
        nonlocal told
        if task_id in tasks:
            told = False
            twice.add(task_id)
        tasks[task_id] = settings

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            body = [s for s in node.body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
            functions[node.name] = ast.dump(node.args) + "".join(map(ast.dump, body))
            for mark in node.decorator_list:
                spelled = ast.unparse(mark.func if isinstance(mark, ast.Call) else mark)
                if spelled == "task" or spelled.startswith("task."):   # a function used as a task; its arrows are calls
                    given = _settings(mark, scopes, ("task_id",)) if isinstance(mark, ast.Call) else {}
                    named = next((k.value for k in getattr(mark, "keywords", []) if k.arg == "task_id"), None)
                    marks.add(mark)
                    assumed: set = set()
                    task_id = fold(named, assumed) if named else node.name
                    ordered = False
                    if task_id is None or assumed:
                        told = False
                        untold.append((ast.dump(node), _id_pattern(named)))
                        continue
                    if spelled == "task.bash":   # what the function returns is the command the task runs
                        given.update(_returned_command(node, fold))
                    add(task_id, {"kind": (spelled, spelled), **given})
                    bodies[task_id] = functions[node.name]
        if not isinstance(node, ast.Call) or node in marks:
            continue
        name, keywords = _call_name(node), {k.arg: k.value for k in node.keywords if k.arg}
        if name in ("DAG", "dag"):
            settings = _settings(node, scopes)
            if name == "DAG" and node.args:
                settings["dag_id"] = settings.pop("argument 1")
            dags.append(settings)
        elif name == "override":
            told = False
        elif "task_id" in keywords or re.search(r"(Operator|Sensor)$", name):
            kind = _call_name(node.func.value) if name == "partial" and isinstance(node.func, ast.Attribute) else name
            assumed: set = set()
            task_id = fold(keywords.get("task_id"), assumed)
            if task_id is None or assumed:   # made in a loop or a helper: which tasks there are cannot be told
                told = False
                untold.append((ast.dump(node), _id_pattern(keywords.get("task_id"))))
                continue
            kind = _RENAMED.get(kind, kind)
            add(task_id, {"kind": (kind, kind), **_settings(node, scopes, ("task_id", "dag"))})
            if node in owners:
                placed[owners[node], task_id].append(tasks[task_id])
            ids[node] = task_id

    for node in _helper_calls(tree):
        told = False
        untold.append((ast.dump(node), None))
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and node.value in ids:
            for target in node.targets:
                if isinstance(target, ast.Name):
                    if variables.setdefault(target.id, ids[node.value]) != ids[node.value]:
                        ordered = False
    edges: set = set()

    def ends(node) -> list:
        nonlocal ordered
        if node in ids:
            return [ids[node]]
        if isinstance(node, ast.Name) and node.id in variables:
            return [variables[node.id]]
        if isinstance(node, (ast.List, ast.Tuple)):
            return [i for e in node.elts for i in ends(e)]
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.RShift, ast.LShift)):
            left, right = ends(node.left), ends(node.right)
            join(left, right) if isinstance(node.op, ast.RShift) else join(right, left)
            return right
        ordered = False
        return []

    def join(before, after):
        edges.update((a, b) for a in before for b in after)

    for node in ast.walk(tree):
        if not (isinstance(node, ast.Expr)):
            continue
        value = node.value
        if isinstance(value, ast.BinOp) and isinstance(value.op, (ast.RShift, ast.LShift)):
            ends(value)
        elif isinstance(value, ast.Call) and _call_name(value) in ("set_upstream", "set_downstream") \
                and isinstance(value.func, ast.Attribute) and len(value.args) == 1:
            here, there = ends(value.func.value), ends(value.args[0])
            join(there, here) if value.func.attr == "set_upstream" else join(here, there)
        elif isinstance(value, ast.Call) and _call_name(value) == "chain":
            steps = [ends(a) for a in value.args]
            for a, b, x, y in zip(steps, steps[1:], value.args, value.args[1:]):
                if isinstance(x, ast.List) and isinstance(y, ast.List):
                    edges.update(zip(a, b))
                else:
                    join(a, b)
        elif isinstance(value, ast.Call) and _call_name(value) == "cross_downstream":
            ordered = False
    known = {k: v for k, v in tasks.items() if k is not None and k not in twice}
    return Shape(dags, tasks if told else None, edges if told and ordered else None, functions, known, bodies,
                 untold,
                 {key: made[0] for key, made in placed.items() if key[1] in twice and len(made) == 1})


def _short(text: str) -> str:
    return text if len(text) <= 60 else text[:57] + "..."


_PRESETS = {"'@hourly'": "'0 * * * *'", "'@daily'": "'0 0 * * *'", "'@weekly'": "'0 0 * * 0'",
            "'@monthly'": "'0 0 1 * *'", "'@yearly'": "'0 0 1 1 *'", "'@annually'": "'0 0 1 1 *'"}
# what Airflow uses when a DAG's default_args leave these out
_DEFAULTS = {"depends_on_past": "False", "wait_for_downstream": "False", "do_xcom_push": "True",
             "trigger_rule": "'all_success'"}


def _same_value(name: str, text: str) -> str:
    """One way of writing a value that can be written in several: midnight or UTC left out or written, a span of
    time in other units, a cron preset."""
    if name in ("schedule", "schedule_interval"):
        text = _PRESETS.get(text, text)
    text = re.sub(r", tz(info)?=('UTC'|pendulum\.timezone\('UTC'\)|timezone\.utc)(?=\))", "", text)
    text = re.sub(r"\b(pendulum|datetime)\.(?=(datetime|timedelta|duration)\()", "", text)
    units = {"weeks": 604800, "days": 86400, "hours": 3600, "minutes": 60, "seconds": 1,
             "milliseconds": 0.001, "microseconds": 0.000001}
    order = ["days", "seconds", "microseconds", "milliseconds", "minutes", "hours", "weeks"]   # as timedelta takes them

    def span(m):
        total = 0.0
        for i, part in enumerate(p for p in m[2].split(", ") if p):
            unit, _, number = part.rpartition("=")
            unit = unit or (order[i] if i < len(order) else "?")
            if unit not in units or not re.fullmatch(r"\d+(\.\d+)?", number):
                return m[0]
            total += float(number) * units[unit]
        return f"timedelta({total:g})"

    text = re.sub(r"\b(timedelta|duration)\(([^()]*)\)", span, text)

    def midnight(m):
        parts = [p for p in m[2].split(", ") if not re.fullmatch(r"(hour|minute|second|microsecond)=0", p)]
        parts = [re.sub(r"^(year|month|day)=", "", p) for p in parts]
        while len(parts) > 3 and parts[3] == "0":
            del parts[3]
        return f"{m[1]}({', '.join(parts)})"

    return re.sub(r"\b(datetime)\(((?:[^()]|\((?:[^()]|\([^()]*\))*\))*)\)", midnight, text)


def _is_value(text: str) -> bool:
    """Whether the setting is written out in full, so that two of them can be told apart by what they are."""
    def value(node) -> bool:
        if isinstance(node, ast.Constant):
            return True
        if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            return all(map(value, node.elts))
        if isinstance(node, ast.Dict):
            return all(k is not None and value(k) and value(v) for k, v in zip(node.keys, node.values))
        if isinstance(node, ast.UnaryOp):
            return value(node.operand)
        return isinstance(node, ast.Call) and ast.unparse(node.func).split(".")[-1] in ("timedelta", "datetime", "duration",
                                                                                      "timezone", "date") \
            and all(map(value, [*node.args, *(k.value for k in node.keywords)]))

    try:
        return "{...}" not in text and value(ast.parse(text, mode="eval").body)
    except (SyntaxError, ValueError, RecursionError):
        return False


def _only_in(what: str, side: str) -> str:
    """What one file writes and the other does not; whether it still runs is not something the files can tell."""
    return f"{what} is written only in the {side} file"


def _changed_settings(old: dict, new: dict, where: str, a: Shape, b: Shape) -> list[str]:
    out = []
    names = set(old) | set(new)
    if "**" in names:   # settings handed over as a bundle: one that is not written out may still be there
        names = set(old) & set(new)
    for group in ("default_args", "params"):
        if group in names:   # the whole group is filled elsewhere
            names = {n for n in names if not n.startswith(group + ".") and n != group} \
                | ({group} if group in old and group in new else set())
    for name in sorted(names):
        before, after = old.get(name), new.get(name)
        if name.startswith("params.") and (before is None) != (after is None) and _UNKNOWN in (before, after):
            out.append(_only_in(where + name, "new" if before is None else "old"))   # named, whatever it holds
            continue
        if _UNKNOWN in (before, after):
            continue
        group, _, key = name.rpartition(".")
        if group == "default_args" and bool(before) != bool(after) and (before or after)[0] == _DEFAULTS.get(key):
            continue
        if before and after:
            if _same_value(key, before[0]) == _same_value(key, after[0]):
                continue
            if name == "python_callable":   # a function that was only renamed is not a change
                x, y = a.functions.get(before[1]), b.functions.get(after[1])
                if before[1] == after[1] or (x is not None and x == y):
                    continue
        if name == _WRITTEN:
            if not (before and after) or before[0].count("{...}") != after[0].count("{...}"):
                continue
            out.append(f"{where}bash_command is written differently")
            continue
        shown = [_short(v[1]) if v else "not set" for v in (before, after)]
        values = key in ("kind", "schedule", "schedule_interval") or all(not v or _is_value(v[0]) for v in (before, after))
        how = name if values or not (before and after) else f"{name} is written differently"
        if shown[0] == shown[1]:   # a long text that differs further on
            out.append(f"{where}{name}: the two differ" if values else f"{where}{how}")
        else:
            out.append(f"{where}{how}: {shown[0]} -> {shown[1]}")
    return out


def _task_changes(task_id: str, a: Shape, b: Shape) -> list[str]:
    old, new = a.known[task_id], b.known[task_id]
    if (task_id in a.bodies) != (task_id in b.bodies):   # a function used as a task gives some of these itself
        hidden = [k for k in _FROM_FUNCTION if k not in old or k not in new]
        old, new = ({k: v for k, v in side.items() if k not in hidden} for side in (old, new))
    return _changed_settings(old, new, f"task {task_id} ", a, b)


def run_changes(old_source: str, new_source: str) -> list[str]:
    """What an edit changes in when and how the tasks run. Only what can be told from both files is named."""
    a, b = shape(old_source), shape(new_source)
    out: list = []
    if len(a.dags) == len(b.dags) == 1:
        out += _changed_settings(a.dags[0], b.dags[0], "", a, b)
    else:
        named = [{d["dag_id"][0]: d for d in s.dags if "dag_id" in d} for s in (a, b)]
        if len(named[0]) == len(a.dags) and len(named[1]) == len(b.dags):
            out += [_only_in(f"DAG {i}", "old") for i in sorted(set(named[0]) - set(named[1]))]
            out += [_only_in(f"DAG {i}", "new") for i in sorted(set(named[1]) - set(named[0]))]
            for i in sorted(set(named[0]) & set(named[1])):
                out += _changed_settings(named[0][i], named[1][i], f"DAG {i} ", a, b)
    if a.tasks is None or b.tasks is None:   # which tasks there are cannot be told; those written once can be compared
        for task_id in sorted(set(a.known) & set(b.known)):
            out += _task_changes(task_id, a, b)
        for key in sorted(set(a.repeated) & set(b.repeated)):
            out += _changed_settings(a.repeated[key], b.repeated[key], f"task {key[1]} (in {key[0]}) ", a, b)
        for side, other, source, word in ((a, b, new_source, "old"), (b, a, old_source, "new")):
            out += [_only_in(f"task {t}", word) for t in sorted(set(side.known) - set(other.known))
                    if not re.search(rf"(?<!\w){re.escape(t)}(?!\w)", source) and _cannot_make(other, side, t)]
        return out
    gone, came = sorted(set(a.tasks) - set(b.tasks)), sorted(set(b.tasks) - set(a.tasks))

    def same(x, y):   # the same settings and, for a function used as a task, the same code
        return b.tasks[y] == a.tasks[x] and a.bodies.get(x) == b.bodies.get(y) and _UNKNOWN not in a.tasks[x].values()

    renamed = [(x, y) for x in gone for y in came
               if same(x, y) and sum(same(x, n) for n in came) == 1 == sum(same(g, y) for g in gone)]
    for x, y in renamed:
        out.append(f"task {x} is written as {y} in the new file, with the same settings")
        gone.remove(x)
        came.remove(y)
    out += [_only_in(f"task {t}", "old") for t in gone] + [_only_in(f"task {t}", "new") for t in came]
    for task_id in sorted(set(a.tasks) & set(b.tasks)):
        out += _task_changes(task_id, a, b)
    if a.edges is not None and b.edges is not None:
        both = set(a.tasks) & set(b.tasks)
        kept = [{e for e in s.edges if set(e) <= both} for s in (a, b)]
        out += [_only_in(f"the order {x} >> {y}", "old") for x, y in sorted(kept[0] - kept[1])]
        out += [_only_in(f"the order {x} >> {y}", "new") for x, y in sorted(kept[1] - kept[0])]
    return out
