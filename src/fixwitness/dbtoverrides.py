"""Models whose macros ask the warehouse: how a dbt unit test for them is still written.

A dbt unit test gives the model its parents as CTEs. A macro that asks the warehouse for a table's columns, runs a query
or walks dbt's `graph` finds nothing there, so the model is rendered without its real columns or not at all, and a test
written from the compiled SQL fails on the old model too. dbt's own answer is `overrides: macros:`, the text such a macro
returned. This module finds those macro calls in the model's source and reads their text out of the compiled SQL.

plan(...) gives, for one model, the overrides to try: when old and new got the same text from every such macro one plan
is enough; when the text differs (the edit is in the columns such a macro lists), the new text and the old text are each
tried on both sides, and the caller must check again that old and new still differ under it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# what a macro cannot do inside a dbt unit test
_ASKS = re.compile(r"\bgraph\s*[.\[]|\brun_query\s*\(|\bstatement\s*\(|\bget_columns_in_relation\s*\(|\bget_relation\s*\(|"
                   r"\bload_relation\s*\(|\bget_columns_in_query\s*\(|\bget_relations_by_\w+\s*\(")
_TAG = re.compile(r"\{\{-?(.*?)-?\}\}|\{%-?\s*(.*?)\s*-?%\}|\{#.*?#\}", re.S)
_CALL = re.compile(r"\s*([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)?)\s*\(")
_OPENS = ("if", "for", "call", "filter", "macro", "raw")
_SOLID = re.compile(r"[A-Za-z]\w*")
INCREMENTAL = "is_incremental"
_IF_INCREMENTAL = re.compile(r"\{%-?\s*if\s+is_incremental\(\s*\)\s*-?%\}")


class CannotPlan(Exception):
    """The macro text cannot be told from the compiled SQL; the message says why, in the user's words."""


@dataclass
class Expr:
    code: str
    name: str | None    # the macro called, as written: "pkg.macro" or "macro"


@dataclass
class Block:
    kind: str
    body: list | None   # what is inside, for `if` without else; None = anything
    src: str = ""       # as written, to recognise the same block elsewhere


def asking_macros(manifest: dict) -> set[str]:
    """Unique ids of the macros that ask the warehouse or read dbt's graph, directly or through a macro they call."""
    macros = manifest.get("macros") or {}
    bad = {u for u, m in macros.items() if _ASKS.search(m.get("macro_sql") or "")}
    users: dict[str, list[str]] = {}
    for u, m in macros.items():
        for d in (m.get("depends_on") or {}).get("macros") or []:
            users.setdefault(d, []).append(u)
    todo = list(bad)
    while todo:
        for u in users.get(todo.pop(), []):
            if u not in bad:
                bad.add(u)
                todo.append(u)
    return bad


def _resolve(name: str, node: dict, manifest: dict) -> str | None:
    macros = manifest.get("macros") or {}
    root = (manifest.get("metadata") or {}).get("project_name")
    adapter = (manifest.get("metadata") or {}).get("adapter_type")
    if "." in name:
        pkg, m = name.split(".")
        cands = [pkg, f"dbt_{adapter}"] if pkg == "dbt" else [pkg]
    else:
        m, cands = name, [node.get("package_name"), root, f"dbt_{adapter}", "dbt"]
    return next((f"macro.{p}.{m}" for p in cands if f"macro.{p}.{m}" in macros), None)


def parse(raw: str, incremental: bool | None = None) -> list:
    """The template as a list of literal text (str), Expr and Block, comments and `set`/`config` lines left out.
    incremental: what is_incremental() is pinned to, so `{% if is_incremental() %}` is known to be there or not."""
    stack: list[tuple[str | None, list, int]] = [(None, [], 0)]
    pos = 0
    for t in _TAG.finditer(raw):
        if t.start() > pos:
            stack[-1][1].append(raw[pos:t.start()])
        pos = t.end()
        if t.group(1) is not None:
            code = t.group(1).strip()
            call = _CALL.match(code)
            name = call.group(1) if call else None
            if name != "config":
                stack[-1][1].append(Expr(code, name))
        elif t.group(2) is not None:
            word = (re.match(r"\w+", t.group(2)) or [""])[0]
            if word in _OPENS or (word == "set" and "=" not in t.group(2)):
                stack.append((word, [], t.start()))
            elif word in ("else", "elif"):
                stack[-1] = ("else", stack[-1][1], stack[-1][2])
            elif word.startswith("end") and len(stack) > 1:
                kind, items, at = stack.pop()
                if kind == "if" and incremental is not None and _IF_INCREMENTAL.match(raw, at):
                    stack[-1][1].extend(items if incremental else [])
                elif kind != "set":
                    stack[-1][1].append(Block(kind or "", items if kind == "if" else None, " ".join(raw[at:pos].split())))
    if pos < len(raw):
        stack[-1][1].append(raw[pos:])
    if len(stack) != 1:
        raise CannotPlan("its template could not be read")
    return stack[0][1]


def _text_re(text: str) -> str:
    return r"\s*" + r"\s+".join(re.escape(w) for w in text.split()) + r"\s*"


def _items_re(items: list, known: dict[str, str] | None = None) -> str:
    out = []
    for it in items:
        if isinstance(it, str):
            out.append(_text_re(it))
        elif isinstance(it, Block):
            out.append(_block_re(it, known or {}))
        else:
            out.append(r"[\s\S]*?")
    return "".join(out)


def _block_re(b: Block, known: dict[str, str]) -> str:
    """What a conditional block may have rendered to: its text where the same block stands alone elsewhere in the model;
    else its body or nothing, when the body has words of its own to know it by; else nothing."""
    if b.src in known:
        return _text_re(known[b.src]) if known[b.src].strip() else r"\s*"
    if b.body is None:
        return r"[\s\S]*?"
    return f"(?:{_items_re(b.body, known)})?" if any(_solid(x) for x in b.body) else r"\s*"


def _solid(it) -> bool:
    return isinstance(it, str) and len("".join(it.split())) >= 4 and bool(_SOLID.search(it))


def spans(raw: str, compiled: str, wanted: set[str], incremental: bool | None = None) -> dict[str, tuple[int, int, list[str]]]:
    """{call as written: (start, end, other calls that sit in the same text)} of each wanted call in the compiled SQL.
    Calls that follow each other with nothing between them cannot be told apart, so they share one text: the wanted one
    takes it all and the others are overridden with nothing."""
    items = parse(raw, incremental)
    names = [n.name for n in _exprs(items)]
    out: dict[str, tuple[int, int, list[str]]] = {}
    runs: list[tuple[list, int, int]] = []    # what stands between two pieces of literal text, and where its text is
    pos, i = 0, 0
    while i < len(items):
        j = i
        while j < len(items) and not _solid(items[j]):
            j += 1
        end = start_next = len(compiled)
        if j < len(items):
            m = re.compile(_text_re(items[j])).search(compiled, pos)
            if not m or (j == 0 and compiled[:m.start()].strip()):
                raise CannotPlan("its compiled SQL does not line up with its template")
            end, start_next = m.start(), m.end()
        if j > i:
            runs.append((items[i:j], pos, end))
        pos, i = start_next, j + 1
    known = {}
    for run, a, b in runs:
        solo = [x for x in run if not (isinstance(x, str) and not x.strip())]
        if len(solo) == 1 and isinstance(solo[0], Block):
            known[solo[0].src] = compiled[a:b]
    for run, a, b in runs:
        _run_of(run, compiled, a, b, wanted, names, out, known)
    missing = sorted(w for w in wanted if w not in out)
    if missing:
        raise CannotPlan(f"it calls {', '.join(missing)} inside a condition or a loop")
    return out


def _exprs(items: list):
    for it in items:
        if isinstance(it, Expr):
            yield it
        elif isinstance(it, Block) and it.body:
            yield from _exprs(it.body)


def _run_of(run: list, compiled: str, start: int, end: int, wanted: set[str], names: list, out: dict,
            known: dict[str, str]) -> None:
    hit = [k for k, it in enumerate(run) if isinstance(it, Expr) and it.name in wanted]
    if not hit:
        return
    if len(hit) > 1:
        raise CannotPlan("two macros that ask the warehouse follow each other")
    k = hit[0]
    lo = hi = k
    while lo > 0 and (isinstance(run[lo - 1], Expr) or isinstance(run[lo - 1], str) and not run[lo - 1].strip()):
        lo -= 1
    while hi + 1 < len(run) and (isinstance(run[hi + 1], Expr) or isinstance(run[hi + 1], str) and not run[hi + 1].strip()):
        hi += 1
    others = [it.name or "" for x, it in enumerate(run[lo:hi + 1], lo) if isinstance(it, Expr) and x != k]
    if any(not o or names.count(o) > 1 for o in others):
        raise CannotPlan(f"the text of {run[k].name} cannot be told from the text next to it")
    m = re.compile(_items_re(run[:lo], known) + r"([\s\S]*?)" + _items_re(run[hi + 1:], known)).fullmatch(compiled, start, end)
    if not m:
        raise CannotPlan("its compiled SQL does not line up with its template")
    name = run[k].name
    if name in out and compiled[out[name][0]:out[name][1]].split() != m.group(1).split():
        raise CannotPlan(f"it calls {name} more than once, with different results")
    if name in out:
        raise CannotPlan(f"it calls {name} more than once")
    out[name] = (m.start(1), m.end(1), others)


@dataclass
class Plan:
    macros: dict[str, object]           # for `overrides: macros:`
    old_sql: str                        # the old compiled SQL as dbt renders it under the overrides
    new_sql: str
    changed: bool                       # the text differed between old and new, so old and new must be compared again


def _code(node: dict) -> tuple[str, str]:
    return node.get("raw_code") or node.get("raw_sql") or "", node.get("compiled_code") or node.get("compiled_sql") or ""


def asked(node: dict, manifest: dict, bad: set[str], incremental: bool | None = None) -> set[str]:
    """The calls in this model's template that cannot run in a unit test: the macro asks the warehouse, or its
    arguments do (`fill_staging_columns(source_columns=adapter.get_columns_in_relation(...))`)."""
    out = set()
    for e in _exprs(parse(_code(node)[0], incremental)):
        if e.name and e.name not in ("ref", "source", "var", "this", "env_var"):
            uid = _resolve(e.name, node, manifest)
            if uid in bad or (uid and _ASKS.search(e.code)):
                out.add(e.name)
    return out


_ANY_CALL = re.compile(r"\b([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)?)\s*\(")


# set on a manifest node by dbt-check: {macro name: what it returned while dbt compiled that model}
RETURNS_KEY = "fixwitness_returns"
_COLUMNS_INTO = re.compile(r"set\s+(\w+)\s*=\s*adapter\.get_columns_in_relation\s*\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\)")


def _asking_in(code: str, node: dict, manifest: dict, bad: set[str]) -> list[str]:
    """The calls in one {% ... %} tag that ask the warehouse."""
    out = []
    for name in _ANY_CALL.findall(code):
        if name.split(".")[-1] == INCREMENTAL or name in ("ref", "source", "var", "config", "env_var"):
            continue
        if (name in ("run_query", "statement", "adapter.get_columns_in_relation", "adapter.get_relation")
                or _resolve(name, node, manifest) in bad):
            out.append(name)
    return out


def tag_macros(node: dict, manifest: dict, bad: set[str]) -> set[str]:
    """The warehouse-asking macros (not adapter methods) this model calls inside {% ... %} tags, as written."""
    return {name for t in _TAG.finditer(_code(node)[0]) if t.group(2) is not None
            for name in _asking_in(t.group(2), node, manifest, bad) if _resolve(name, node, manifest) in bad}


def _given_to(var: str, raw: str, at: int) -> set[str] | None:
    """The macro calls a column list held in `var` is handed to; None when the template also uses it any other way (a
    loop, a condition, plain text), where no override could stand in for it. at: where the `set` tag starts."""
    calls: set[str] = set()
    for t in _TAG.finditer(raw):
        code = t.group(1) if t.group(1) is not None else t.group(2)
        if t.start() == at or code is None or not re.search(rf"(?<![\w.'\"]){re.escape(var)}(?![\w'\"]|\s*=[^=])", code):
            continue
        head = _CALL.match(code.strip())
        if t.group(1) is None or not head or head.group(1) in ("ref", "source", "var", "return", "log"):
            return None
        calls.add(head.group(1))
    return calls


def _in_tags(node: dict, manifest: dict, bad: set[str], returned: dict) -> tuple[dict, set[str]]:
    """What the {% ... %} tags take from the warehouse, when an override can still stand in for it:
    ({macro call: the value it returned while compiling}, the macro calls a column list is handed to). Raises
    CannotPlan when a value steers the template and cannot be told."""
    raw = _code(node)[0]
    values: dict = {}
    handed: set[str] = set()
    for t in _TAG.finditer(raw):
        if t.group(2) is None:
            continue
        code = t.group(2).strip()
        for name in _asking_in(code, node, manifest, bad):
            columns = _COLUMNS_INTO.fullmatch(code) if name == "adapter.get_columns_in_relation" else None
            calls = _given_to(columns.group(1), raw, t.start()) if columns else None
            if calls is not None:
                handed |= calls
            elif _resolve(name, node, manifest) in bad and name.split(".")[-1] in returned:
                values[name] = returned[name.split(".")[-1]]
            else:
                raise CannotPlan(f"{name} decides there what SQL is written")
    return values, handed


def plans(old: dict, new: dict, old_manifest: dict, new_manifest: dict, relations: set[str],
          incremental: bool | None = None) -> list[Plan]:
    """The overrides to try for one model (its old and new manifest nodes), best first; [] when none is needed.
    relations: quoted relation names of the project; a macro text that reads one of them cannot be pinned, because the
    test would then read the warehouse's table instead of the rows it is given. Raises CannotPlan."""
    sides = []
    values: dict = {}
    for node, manifest in ((old, old_manifest), (new, new_manifest)):
        raw, compiled = _code(node)
        returned = node.get(RETURNS_KEY) or {}
        found, handed = _in_tags(node, manifest, asking_macros(manifest), returned)
        want = (asked(node, manifest, asking_macros(manifest), incremental) | handed) - {INCREMENTAL}
        try:
            at = spans(raw, compiled, want, incremental) if want else {}
        except CannotPlan:   # not to be told from the compiled SQL: what each macro returned while compiling says it
            if not all(n.split(".")[-1] in returned for n in want):
                raise
            at = {}
            found.update({n: returned[n.split(".")[-1]] for n in want})
        for name, value in found.items():
            if name in values and values[name] != value:
                raise CannotPlan(f"{name} returned something else for the old model than for the new one")
            values[name] = value
        sides.append((compiled, at))
    if not sides[0][1] and not sides[1][1]:
        return [Plan(values, sides[0][0], sides[1][0], False)] if values else []
    texts = []
    for compiled, found in sides:
        t: dict[str, str] = {}
        for name, (a, b, others) in found.items():
            t[name] = compiled[a:b].strip()
            t.update({o: "" for o in others})
            if any(r in t[name] for r in relations):
                raise CannotPlan(f"its SQL comes from {name}, which picks the warehouse table itself, and a dbt unit test "
                                 "cannot give that macro its rows")
        texts.append(t)
    calls = [{e.name for e in _exprs(parse(_code(n)[0], incremental))} for n in (old, new)]
    for a, b in ((0, 1), (1, 0)):   # a call silenced on one side because its text is part of its neighbour's
        lost = [n for n, v in texts[a].items() if not v and n in calls[b] and texts[b].get(n) != ""]
        if lost:
            raise CannotPlan(f"the text of {lost[0]} cannot be told from the text next to it")
    both = {n for n in texts[0] if n in texts[1]}
    differ = {n for n in both if texts[0][n].split() != texts[1][n].split()}
    out = []
    for first, second in ((texts[1], texts[0]), (texts[0], texts[1])):
        pinned = {**second, **first}
        out.append(Plan({**values, **pinned}, _apply(sides[0], pinned), _apply(sides[1], pinned), bool(differ)))
        if not differ:
            break
    return out


def _apply(side: tuple[str, dict], pinned: dict[str, str]) -> str:
    compiled, found = side
    for name, (a, b, _) in sorted(found.items(), key=lambda kv: -kv[1][0]):
        compiled = compiled[:a] + " " + pinned[name] + " " + compiled[b:]
    return compiled
