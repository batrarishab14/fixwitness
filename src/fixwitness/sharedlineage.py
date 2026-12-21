"""Shared lineage for `fixwitness verify --shared-lineage` (off by default).

Without this, a standalone check generates inputs for every table a query reads, so a model and the model it is
built from (`orders` and `stg_orders`) get unrelated random data and a refactor that moves a reader from one to the
other looks like a divergence. With the flag on, every project model both queries read is replaced by its own query
(from the dbt manifest of `dbt parse`), recursively, so only root relations (sources and seeds) are left and inputs
are generated for those alone. A table that is neither a model nor a root has unknown lineage: nothing is run.
"""

from __future__ import annotations

NOTE = "shared lineage: inputs generated for root tables only ({roots}); derived models computed from them"
NOTE_NOT_NEEDED = ("shared lineage: no table the queries read is built from another table they read; "
                   "inputs generated as without the flag")


class _Models(dict):
    """name (lower case) -> rendered SQL of that dbt model; a model is rendered the first time it is read."""

    def __init__(self, project, exclude: str | None):
        super().__init__()
        self._project = project
        self._raw: dict[str, tuple[str, str]] = {}
        self.opaque: dict[str, str] = {}
        graph = getattr(project, "graph", None) or {}
        for node in (graph.get("nodes") or {}).values():
            if not isinstance(node, dict) or node.get("resource_type") != "model":
                continue
            name = node.get("name")
            if not name or (exclude and name.lower() == exclude.lower()):
                continue
            if (node.get("language") or "sql") != "sql":
                continue
            raw = node.get("raw_code") or node.get("raw_sql")
            if raw:
                self._raw[name.lower()] = (name, raw)

    def __contains__(self, key) -> bool:
        """True for a model that renders. One that does not (a macro the offline renderer lacks) is kept as an
        opaque table and listed in `opaque`; inline_lineage then checks that none of its ancestors is also read."""
        if key not in self._raw:
            return False
        if key in self.opaque:
            return False
        if not dict.__contains__(self, key):
            from fixwitness import dbtrender
            name, raw = self._raw[key]
            try:
                dict.__setitem__(self, key, dbtrender.render_model(raw, self._project, name))
            except dbtrender.RenderError as exc:
                self.opaque[key] = str(exc)
                return False
        return True

    def __getitem__(self, key):
        if key in self:
            return dict.__getitem__(self, key)
        raise KeyError(key)

    def names(self) -> set[str]:
        return set(self._raw)


def roots_of(project) -> set[str]:
    """Lower-cased relation names of the seeds and sources of a dbt graph."""
    graph = getattr(project, "graph", None) or {}
    out: set[str] = set()
    for node in (graph.get("nodes") or {}).values():
        if isinstance(node, dict) and node.get("resource_type") == "seed" and node.get("name"):
            out.add(str(node["name"]).lower())
    for src in (graph.get("sources") or {}).values():
        if isinstance(src, dict):
            for k in ("name", "identifier"):
                if src.get(k):
                    out.add(str(src[k]).lower())
    return out


def _ancestors(project, name: str) -> set[str]:
    """Lower-cased names of everything a dbt node reads, directly or not (from the manifest's depends_on)."""
    graph = getattr(project, "graph", None) or {}
    nodes = graph.get("nodes") or {}
    by_name = {}
    for uid, n in list(nodes.items()) + list((graph.get("sources") or {}).items()):
        if isinstance(n, dict) and n.get("name"):
            by_name.setdefault(str(n["name"]).lower(), uid)
            if n.get("identifier"):
                by_name.setdefault(str(n["identifier"]).lower(), uid)
    todo = [by_name.get(name)]
    seen: set[str] = set()
    out: set[str] = set()
    while todo:
        uid = todo.pop()
        if uid is None or uid in seen:
            continue
        seen.add(uid)
        node = nodes.get(uid) or (graph.get("sources") or {}).get(uid) or {}
        for dep in (node.get("depends_on") or {}).get("nodes") or []:
            dn = nodes.get(dep) or (graph.get("sources") or {}).get(dep)
            if isinstance(dn, dict) and dn.get("name"):
                out.add(str(dn["name"]).lower())
                if dn.get("identifier"):
                    out.add(str(dn["identifier"]).lower())
            todo.append(dep)
    return out


def inline_lineage(old_sql: str, new_sql: str, project_old, project_new, dialect: str | None,
                   model_name: str | None) -> tuple[str, str, list[str] | None, str | None]:
    """(old, new, root tables read, None) with every project model inlined; (old, new, None, None) when no table
    the queries read is built from another one they read (inlining would only change the SQL the checks see, so
    nothing is done); or (old, new, [], reason) when the lineage cannot be established: the caller returns UNSURE."""
    from fixwitness import checkedits
    po = project_old if getattr(project_old, "graph", None) else None
    pn = project_new if getattr(project_new, "graph", None) else None
    po, pn = po or pn, pn or po
    if po is None:
        tables = sorted(checkedits._reads(old_sql, dialect) | checkedits._reads(new_sql, dialect))
        return old_sql, new_sql, [], (f"nothing was run: lineage of {tables[0] if tables else 'the query'} is unknown "
                                      "(no dbt graph); pass --dbt-parse or a manifest")
    models_old, models_new = _Models(po, model_name), _Models(pn, model_name)
    roots = roots_of(po) | roots_of(pn)
    direct = checkedits._reads(old_sql, dialect) | checkedits._reads(new_sql, dialect)
    known = roots | models_old.names() | models_new.names()
    for t in sorted(direct):
        if t not in known:
            return old_sql, new_sql, [], (f"nothing was run: lineage of {t} is unknown "
                                          "(not a model, seed or source in the dbt graph); pass --dbt-parse or a manifest")
    if not any((_ancestors(po, t) | _ancestors(pn, t)) & direct for t in direct):
        return old_sql, new_sql, None, None
    try:
        inl_old = checkedits._inline(old_sql, models_old, dialect, ())
        inl_new = checkedits._inline(new_sql, models_new, dialect, ())
    except ValueError as exc:
        msg = str(exc)
        return old_sql, new_sql, [], msg if msg.startswith("nothing was run") else "nothing was run: " + msg
    except Exception as exc:  # a query sqlglot cannot parse is not a lineage fact
        return old_sql, new_sql, [], f"nothing was run: could not inline the models ({type(exc).__name__}: {exc})"
    read = checkedits._reads(inl_old, dialect) | checkedits._reads(inl_new, dialect)
    opaque = {k: v for m, p in ((models_old, po), (models_new, pn)) for k, v in m.opaque.items() if k in read}
    for t in sorted(read):
        if t not in roots and t not in opaque:
            return inl_old, inl_new, [], (f"nothing was run: lineage of {t} is unknown "
                                          "(not a model, seed or source in the dbt graph); pass --dbt-parse or a manifest")
    for t in sorted(opaque):
        mixed = sorted((_ancestors(po, t) | _ancestors(pn, t)) & read)
        if mixed:
            return inl_old, inl_new, [], (f"nothing was run: model {t} could not be rendered ({opaque[t]}) and its "
                                          f"upstream {', '.join(mixed)} is read too, so their inputs would disagree")
    return inl_old, inl_new, sorted(read), None
