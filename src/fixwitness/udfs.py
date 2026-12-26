"""SQL functions defined in the repository itself (BigQuery `.../dataset/name/udf.sql`): put their bodies in place
of the calls, so a query that uses them can run. JavaScript and external functions are left as they are."""
from __future__ import annotations

from pathlib import Path

_FILES = ("udf.sql", "udfs.sql", "stored_procedure.sql")


def _root(path: Path) -> Path | None:
    for parent in path.resolve().parents:
        if (parent / ".git").exists():
            return parent
    return None


def _definitions(root: Path, names: set) -> dict:
    """{(dataset, name): (parameter names, body)} for the wanted functions, and those their bodies call."""
    import sqlglot
    from sqlglot import exp
    files: dict = {}
    for f in root.rglob("*.sql"):
        if f.name in _FILES[:2]:
            files[(f.parent.parent.name.lower(), f.parent.name.lower())] = f
    found: dict = {}
    todo = list(names)
    while todo:
        key = todo.pop()
        if key in found or key not in files:
            continue
        try:
            statements = sqlglot.parse(files[key].read_text(encoding="utf-8"), read="bigquery",
                                       error_level=sqlglot.errors.ErrorLevel.IGNORE)
        except Exception:
            continue
        for tree in statements:
            if not isinstance(tree, exp.Create) or not isinstance(tree.this, exp.UserDefinedFunction):
                continue
            body = tree.expression
            if tree.this.this.name.lower() != key[1] or body is None or isinstance(body, (exp.Literal, exp.RawString)):
                continue   # a JavaScript body is a string
            params = [p.name.lower() for p in tree.this.expressions]
            found[key] = (params, body)
            todo += [k for k, _call, _args in _calls(body)]
            break
    return found


def _calls(tree):
    """((dataset, name), node, arguments) for each call written with at least a dataset in front of the name."""
    from sqlglot import exp
    out = []
    for dot in tree.find_all(exp.Dot):
        call = dot.expression
        if not isinstance(call, exp.Anonymous):
            continue
        path, node = [], dot.this
        while isinstance(node, exp.Dot):
            path.insert(0, node.expression.name)
            node = node.this
        path.insert(0, getattr(node, "name", ""))
        out.append(((path[-1].lower(), str(call.this).lower()), dot, list(call.expressions)))
    return out


def _inline(tree, defs: dict, depth: int = 0):
    from sqlglot import exp
    if depth > 6:
        return tree
    for key, node, args in reversed(_calls(tree)):   # inner calls first
        if key not in defs or len(defs[key][0]) != len(args):
            continue
        params, body = defs[key]
        given = dict(zip(params, args))
        holder = exp.Paren(this=body.copy())
        for col in list(holder.find_all(exp.Column)):
            if not col.table and col.name.lower() in given:
                col.replace(exp.Paren(this=given[col.name.lower()].copy()))
        node.replace(_inline(holder, defs, depth + 1))
    return tree


def expand(sql: str, path: Path, dialect: str | None) -> tuple[str, list[str]]:
    """(SQL with repository functions written out, their names). The text is unchanged when there is nothing to do."""
    if (dialect or "").lower() != "bigquery":
        return sql, []
    root = _root(path)
    if root is None:
        return sql, []
    try:
        import sqlglot
        trees = [t for t in sqlglot.parse(sql, read="bigquery") if t is not None]
        if len(trees) != 1:
            return sql, []
        wanted = {key for key, _node, _args in _calls(trees[0])}
        defs = _definitions(root, wanted) if wanted else {}
        used = sorted(".".join(k) for k in wanted if k in defs)
        if not used:
            return sql, []
        return _inline(trees[0], defs).sql(dialect="bigquery"), used
    except Exception:   # an extra step must never turn a check into an error
        return sql, []
