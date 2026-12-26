"""SQL inside Python code (Airflow tasks, scripts): extract the SQL text a function builds, old and new, so verify can compare it.

Plain string constants and f-strings are read; `{expr}` in an f-string is accepted only in two positions where the value is
known to be a name or a string, and everything else is refused with a reason (never guessed):

  * a whole relation name after FROM / JOIN / INTO / UPDATE / TABLE (backticks and a dotted prefix allowed), not followed by "(";
  * a whole quoted string compared with =, <> or !=.

The result is conditional on the placeholders: it says the two queries agree (or not) when the runtime values are the same
on both sides and are plain table names / strings. Not handled: .format templates, concatenation, runtime-built SQL.
"""
from __future__ import annotations

import ast
import hashlib
import re
from dataclasses import dataclass, field

_SQLISH = re.compile(r"\bselect\b[\s\S]{3,}?\bfrom\b|\bmerge\s+into\b|\binsert\s+into\b[\s\S]+\bselect\b|\bwith\b\s+\w+\s+as\s*\(", re.I)
_STARTS = re.compile(r"^\s*(?:\(\s*)*(?:select|with|insert|merge|create|update|delete|replace|copy|call|explain)\b", re.I)
_TABLE_CTX = re.compile(r"\b(?:from|join|into|update|table|overwrite)\s+(?:if\s+(?:not\s+)?exists\s+)?`?[\w.`-]*$", re.I)
_LITERAL_CTX = re.compile(r"(?:=|<>|!=)\s*'$")

# Text a database driver (not the SQL engine) fills in at run time: %s, %(x)s, %%, :name, ${x}.
_DRIVER_MARKER = re.compile(r"%s\b|%\(|%%|(?<![:\w\\]):[A-Za-z_]\w*|\$\{")
_COMMENT_OR_STRING = re.compile(r"'(?:[^'\\]|''|\\.)*'|\"[^\"]*\"|`[^`]*`|(--[^\n]*|/\*[\s\S]*?(?:\*/|\Z)|#[^\n]*)")


def marker_problem(text: str) -> str | None:
    """Why the text is not the SQL the engine will see: a driver parameter marker, or Jinja inside a SQL comment."""
    m = _DRIVER_MARKER.search(text)
    if m:
        return f"driver parameter marker {m.group(0)!r}: the value put there at run time is unknown"
    for m in _COMMENT_OR_STRING.finditer(text):
        if m.group(1) and re.search(r"\{\{|\{%|\{#", m.group(1)):
            return "Jinja inside a SQL comment: it still runs, and what it renders can end the comment"
    return None


def _tag(src: str) -> str:
    """An identifier part that is different for every expression text, also after SQL folds the case and Postgres cuts names
    at 63 characters: `a.b` -> a_2e_b, `a_b` -> a__b, `A` -> _41_. Long ones become a digest."""
    enc = "".join(c if c.isascii() and (c.islower() or c.isdigit()) else "__" if c == "_" else f"_{ord(c):x}_" for c in src)
    if len(enc) > 24:
        return "h_" + hashlib.sha256(src.encode()).hexdigest()[:20]
    return "_" + enc


@dataclass
class Template:
    owner: str
    ordinal: int
    text: str                               # SQL with placeholders
    exprs: tuple = ()                       # unparsed expressions, in order of first use
    placeholders: dict = field(default_factory=dict)   # placeholder -> "table" | "literal"
    refused: str | None = None              # reason when the f-string cannot be turned into SQL


def _owner_name(node, parents) -> str:
    parts = []
    n = node
    while n in parents:
        n = parents[n]
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            parts.append(n.name)
        elif isinstance(n, ast.Assign) and n.targets and isinstance(n.targets[0], ast.Name) and not parts:
            parts.append(n.targets[0].id)
    return ".".join(reversed(parts)) or "module"


def _fstring(node: ast.JoinedStr):
    """(text, exprs, placeholders, refusal)."""
    out, exprs, ph = "", [], {}
    parts = node.values
    if any(isinstance(p, ast.Constant) and re.search(r"fw_[tv]", str(p.value), re.I) for p in parts):
        return None, (), {}, "the SQL already holds a name that looks like a placeholder of this tool"
    for i, part in enumerate(parts):
        if isinstance(part, ast.Constant):
            out += str(part.value)
            continue
        if part.conversion != -1 or part.format_spec is not None:
            return None, (), {}, "f-string uses a conversion or format spec"
        e = part.value
        if not all(isinstance(x, (ast.Name, ast.Attribute, ast.Subscript, ast.Constant, ast.expr_context)) for x in ast.walk(e)):
            return None, (), {}, "an f-string expression is a call, a conditional or a computation (value unknown)"
        src = ast.unparse(e)
        nxt = str(parts[i + 1].value) if i + 1 < len(parts) and isinstance(parts[i + 1], ast.Constant) else ""
        if _TABLE_CTX.search(out) and not nxt.lstrip().startswith("("):
            tag, kind = "fw_t" + _tag(src), "table"
        elif _LITERAL_CTX.search(out) and nxt.startswith("'"):
            tag, kind = "fw_v" + _tag(src), "literal"
        else:
            return None, (), {}, f"placeholder position not supported for {{{src}}}"
        ph[tag] = kind
        if src not in exprs:
            exprs.append(src)
        out += tag
    return out, tuple(exprs), ph, None


def extract(source: str) -> list[Template]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    parents = {c: n for n in ast.walk(tree) for c in ast.iter_child_nodes(n)}
    docstrings = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and n.body \
                and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant):
            docstrings.add(n.body[0].value)
    inside_f = {c for n in ast.walk(tree) if isinstance(n, ast.JoinedStr) for c in ast.walk(n) if c is not n}
    ords: dict[str, int] = {}
    out: list[Template] = []
    for n in ast.walk(tree):
        if n in inside_f:
            continue
        if n in docstrings:
            continue
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and len(n.value) > 30 and _SQLISH.search(n.value) and _STARTS.match(n.value):
            text, exprs, ph, bad = n.value, (), {}, None
        elif isinstance(n, ast.JoinedStr):
            lit = "".join(str(v.value) for v in n.values if isinstance(v, ast.Constant))
            if not _SQLISH.search(lit) or not _STARTS.match(lit):
                continue
            text, exprs, ph, bad = _fstring(n)
        else:
            continue
        bad = bad or marker_problem(text)
        owner = _owner_name(n, parents)
        ords[owner] = ords.get(owner, 0) + 1
        out.append(Template(owner, ords[owner], text or "", exprs, ph, bad))
    return out


def _bindings(source: str, owner: str, names: set[str]) -> str:
    """The dumped assignments to `names` inside the owner function (or module): a change means the same text is a new value."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return "?"
    scope: ast.AST = tree
    for part in owner.split("."):
        for n in ast.walk(scope):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name == part:
                scope = n
                break
    dumps = []
    for n in ast.walk(scope):
        tgts = []
        if isinstance(n, ast.Assign):
            tgts = [t for t in n.targets if isinstance(t, ast.Name)]
        elif isinstance(n, (ast.AnnAssign, ast.AugAssign)) and isinstance(n.target, ast.Name):
            tgts = [n.target]
        if any(t.id in names for t in tgts):
            dumps.append(ast.dump(n))
    return "\n".join(sorted(dumps))


def pair(old_src: str, new_src: str) -> tuple[list[tuple[Template, Template]], list[dict]]:
    """Pairs of (old, new) templates whose SQL text changed, and a list of {owner, reason} refusals."""
    o, n = extract(old_src), extract(new_src)
    by_o: dict[str, list[Template]] = {}
    by_n: dict[str, list[Template]] = {}
    for t in o:
        by_o.setdefault(t.owner, []).append(t)
    for t in n:
        by_n.setdefault(t.owner, []).append(t)
    pairs, refusals = [], []
    for owner in sorted(set(by_o) & set(by_n)):
        a, b = by_o[owner], by_n[owner]
        if len(a) != len(b):
            refusals.append({"owner": owner, "reason": f"{len(a)} SQL texts before, {len(b)} after: not paired"})
            continue
        for x, y in zip(a, b):
            if x.text == y.text and not (x.refused or y.refused):
                continue
            if x.refused or y.refused:
                refusals.append({"owner": owner, "reason": x.refused or y.refused})
                continue
            if set(x.exprs) != set(y.exprs):
                refusals.append({"owner": owner, "reason": f"expression changed: {sorted(x.exprs)} -> {sorted(y.exprs)}"})
                continue
            names = {m for e in x.exprs for m in re.findall(r"[A-Za-z_]\w*", e)}
            if _bindings(old_src, owner, names) != _bindings(new_src, owner, names):
                refusals.append({"owner": owner, "reason": "a name used in a placeholder expression is assigned differently"})
                continue
            pairs.append((x, y))
    return pairs, refusals
