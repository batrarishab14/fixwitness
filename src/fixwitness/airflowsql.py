"""Read the SQL statements out of a Python file (an Airflow DAG) without importing or running it.

String constants, +, f-strings, .format, %, psycopg `sql.SQL(...).format(...)`, dedent and names bound once in their
scope are folded. A part that is only known at run time is replaced by a placeholder and listed, so a result can say
what it assumed. Airflow date templates are filled with a fixed date. Nothing here executes the file.
"""
from __future__ import annotations

import ast
import re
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

    def param(m):
        before = sql[max(0, m.start() - 60):m.start()]
        assumed.add("query parameters given fixed values")
        dated = _DATEISH.search(m.group("name") or "") or re.search(
            r"(?i)(date|time|dt|day|month)\w*(\W*(=|<|>|between|and|::)\W*|\s+between\s+\S+\s+and\s+)$", before)
        value = f"'{DATE}'" if dated else "'1'"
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
        return m[1] + (f"'{DATE}'" if _DATEISH.search(m[2][4:]) else "'1'")

    # a list that the file builds as text, such as a tuple of ids or the rows of an insert
    sql = re.sub(r"(?i)(\b(?:in|values)\s+)(fwx_\w+)\b(?![.(])",
                 lambda m: m[0] if m.string[:m.start()].count("'") % 2 else m[1] + "('1')", sql)
    sql = re.sub(r"(?i)((?:=|<>|!=|<=|>=|<|>|\bin\s*\(|\bbetween\b|\blike\b|\blimit\b)\s*)(fwx_\w+)\b(?![.(])", value, sql)
    return re.sub(r"(?<!%)%(\((?P<name>[\w:.-]+)\))?s", param, sql).replace("%%", "%")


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
    found, inner = [], set()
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
