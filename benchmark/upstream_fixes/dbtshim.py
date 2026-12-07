"""Minimal dbt/Jinja shim: render a package macro (at a git revision) to DuckDB SQL.

Not dbt. It supports what the dbt-utils / dbt-expectations / dbt-date / audit_helper macros in this benchmark need;
anything else raises ShimError and the case is excluded (and counted as excluded, with the reason)."""
import re, subprocess, tempfile, os
import jinja2


ORDER = {"default": ("duckdb__", "default__", "postgres__"), "postgres": ("postgres__", "duckdb__", "default__")}


class ShimError(Exception):
    pass


class MacroReturn(Exception):
    def __init__(self, v):
        self.v = v


class Rel:
    def __init__(self, name, cols=None):
        self.name, self.identifier, self.schema, self.database, self.cols = name, name, "main", "memory", cols or []
        self.type = "table"
    def __str__(self): return self.name
    def include(self, **k): return self
    def quote(self, **k): return self
    def render(self): return self.name
    def __getattr__(self, a):
        raise ShimError(f"relation attribute {a}")


class Col:
    def __init__(self, name, dt="varchar"):
        self.name, self.column, self.quoted, self.data_type, self.dtype = name, name, f'"{name}"', dt, dt
    def is_string(self): return self.dtype in ("varchar", "text")
    def is_number(self): return self.dtype in ("integer", "numeric", "double", "bigint")


_PLAIN = {"type_string": "varchar", "type_int": "integer", "type_bigint": "bigint", "type_float": "double",
          "type_numeric": "numeric", "type_timestamp": "timestamp", "type_boolean": "boolean"}


def _builtin_dbt(rels):
    def concat(fields): return "(" + " || ".join(fields) + ")"
    d = {k: (lambda v=v: v) for k, v in _PLAIN.items()}
    d.update(_get_utils_namespaces=lambda: ['dbt_utils'], _get_namespaces=lambda: ['dbt_expectations'], _is_relation=lambda o, m=None: True, _is_ephemeral=lambda o, m=None: False)
    d.update(
        concat=concat,
        hash=lambda f: f"md5(cast({f} as varchar))",
        string_literal=lambda s: "'" + str(s).replace("'", "''") + "'",
        escape_single_quotes=lambda s: str(s).replace("'", "''"),
        safe_cast=lambda field=None, type=None, **k: f"try_cast({field} as {type})",
        cast_bool_to_text=lambda f: f"case when {f} then 'true' when not {f} then 'false' end",
        length=lambda f: f"length({f})",
        replace=lambda f, a, b: f"replace({f}, {a}, {b})",
        split_part=lambda s, d, n: f"split_part({s}, {d}, {n})",
        position=lambda sub, s: f"strpos({s}, {sub})",
        right=lambda s, n: f"right({s}, {n})", left=lambda s, n: f"left({s}, {n})",
        datediff=lambda a, b, dp: f"datediff('{dp}', {a}, {b})",
        dateadd=lambda dp, n, f: f"({f} + to_{str(dp).strip(chr(39))}s(cast({n} as integer)))" if str(dp).strip(chr(39)) in ("day", "month", "year", "hour", "minute", "second") else _bad("dateadd " + dp),
        date_trunc=lambda dp, f: f"date_trunc('{dp}', {f})",
        bool_or=lambda f: f"bool_or({f})",
        any_value=lambda f: f"any_value({f})",
        last_day=lambda f, dp: f"last_day({f})",
        array_construct=lambda ins, **k: "[" + ", ".join(ins) + "]",
        listagg=lambda m, d, o=None, l=None: f"string_agg({m}, {d})",
    )
    return d


def _bad(w): raise ShimError(w)


def render(files: dict, macro: str, args=(), kwargs=None, tables=None, extra=None, pref="default"):
    """files: {path: text} of every macro file at one revision. Returns (sql, fail_calc_or_None)."""
    kwargs, tables = kwargs or {}, tables or {}
    cfg = {}
    srcs = []
    allf = dict(extra or {}); allf.update(files)
    for p, t in sorted(allf.items()):
        t = re.sub(r"\{%-?\s*materialization.*?\{%-?\s*endmaterialization\s*-?%\}", "", t, flags=re.S)
        t = re.sub(r"\{%-?\s*snapshot.*?\{%-?\s*endsnapshot\s*-?%\}", "", t, flags=re.S)
        t = re.sub(r"\{%-?\s*docs.*?\{%-?\s*enddocs\s*-?%\}", "", t, flags=re.S)
        t = re.sub(r"\{%(-?)\s*test\s+(\w+)", r"{%\1 macro test_\2", t)
        t = re.sub(r"\{%(-?)\s*endtest\s*(-?)%\}", r"{%\1 endmacro \2%}", t)
        srcs.append(t)
    env = jinja2.Environment(extensions=["jinja2.ext.do", "jinja2.ext.loopcontrols"], undefined=jinja2.Undefined)
    holder = {}

    def lookup(name):
        mod = holder["mod"]
        v = getattr(mod, name, None) if mod else None
        return v

    class NS:
        def __init__(self, extra=None): self.extra = extra or {}
        def __getattr__(self, n):
            if n in self.extra: return self.extra[n]
            m = lookup(n)
            if m is None:
                m = lookup("default__" + n)
            if m is None: raise ShimError("macro not found: " + n)
            return wrap(m)

    def wrap(m):
        def f(*a, **k):
            try:
                return m(*a, **k)
            except MacroReturn as r:
                return r.v
        return f

    def _dispatch(name, pkg=None, *a, **k):
        for pre in ORDER[pref]:
            m = lookup(pre + name)
            if m is not None:
                return wrap(m)
        raise ShimError("dispatch target missing: " + name)

    def ret(v): raise MacroReturn(v)

    def adapter_macro(name, *a, **k):
        base = name.split(".")[-1]
        for pre in ORDER[pref]:
            m = lookup(pre + base)
            if m is not None: return wrap(m)(*a, **k)
        raise ShimError("adapter_macro target missing: " + name)

    def _get_cols(rel, *a):
        r = tables.get(str(a[-1] if a else rel))
        if r is None: raise ShimError("columns of unknown relation " + str(rel))
        return [Col(n, t) for n, t in r.items()]

    class Adapter:
        dispatch = staticmethod(_dispatch)
        quote = staticmethod(lambda x: f'"{x}"')
        get_columns_in_relation = staticmethod(_get_cols)
        get_columns_in_table = staticmethod(_get_cols)
        def __getattr__(self, n): raise ShimError("adapter." + n)

    class Exc:
        def raise_compiler_error(self, m): raise ShimError("compiler error: " + str(m)[:80])
        def warn(self, m): return ""

    def config(**k):
        cfg.update(k); return ""

    def _var(n, d=None):
        if d is None: raise ShimError("var " + n)
        return d

    g = dict(adapter_macro=adapter_macro, adapter=Adapter(), config=config, execute=True, ref=lambda *a: Rel(a[-1]), source=lambda *a: Rel(a[-1]),
             var=_var, log=lambda *a, **k: "", exceptions=Exc(), **{"return": ret},
             target=type("T", (), {"type": "duckdb", "name": "dev", "schema": "main", "database": "memory"})(),
             dbt=NS(_builtin_dbt(tables)), dbt_utils=NS(_builtin_dbt(tables)), dbt_expectations=NS(_builtin_dbt(tables)), dbt_date=NS(_builtin_dbt(tables)), audit_helper=NS(),
             env_var=lambda *a: _bad("env_var"), run_query=lambda *a: _bad("run_query"),
             modules=type("M", (), {"datetime": __import__("datetime"), "re": re})(),
             flags=type("F", (), {"WHICH": "test"})(), model=type("Mo", (), {"config": {}, "name": "m"})(),
             is_incremental=lambda: False, should_store_failures=lambda: False, current_timestamp=lambda: 'current_timestamp', load_result=lambda *a: _bad("load_result"),
             statement=lambda *a: _bad("statement"), builtins=type("B", (), {"ref": lambda *a: Rel(a[-1])})(),
             api=type("A", (), {"Relation": type("R", (), {"create": staticmethod(lambda **k: Rel(k.get("identifier", "t")))})})(),
             graph={"nodes": {}}, tojson=lambda x: str(x), fromjson=lambda x: x)
    env.globals.update(g)
    try:
        tmpl = env.from_string("\n".join(srcs))
        mod = tmpl.make_module()
    except jinja2.TemplateSyntaxError as e:
        raise ShimError("syntax: " + str(e)[:80])
    holder["mod"] = mod
    m = lookup(macro)
    if m is None: raise ShimError("macro not found: " + macro)
    try:
        out = wrap(m)(*args, **kwargs)
    except ShimError:
        raise
    except jinja2.exceptions.UndefinedError as e:
        raise ShimError("undefined: " + str(e)[:80])
    except Exception as e:
        raise ShimError(f"{type(e).__name__}: {str(e)[:80]}")
    return str(out).strip(), cfg.get("fail_calc")


def files_at(repo: str, rev: str, subdir="macros") -> dict:
    ls = subprocess.run(["git", "-C", repo, "ls-tree", "-r", "--name-only", rev, subdir], capture_output=True, text=True, check=True).stdout.split()
    out = {}
    for p in ls:
        if p.endswith(".sql"):
            out[p] = subprocess.run(["git", "-C", repo, "show", f"{rev}:{p}"], capture_output=True, text=True).stdout
    return out
