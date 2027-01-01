"""AST purity/determinism scan and standalone repro.py generator for Python functions."""

from __future__ import annotations

import ast
import datetime as _dt
import decimal as _dec
import math as _math


_IMPURE_MODULES = {
    "requests", "urllib", "urllib3", "httpx", "aiohttp", "socket",
    "subprocess", "shutil", "tempfile", "sqlite3", "pickle", "shelve",
    "ftplib", "smtplib", "boto3", "botocore", "secrets", "ctypes",
}

# Standard library modules import each other (`re.enum.sys`), so these names are refused wherever they hang off a module.
_REACHED_MODULES = _IMPURE_MODULES | {"importlib", "os", "sys", "builtins", "__builtins__", "bltns", "_os", "_sys", "_builtins"}
_ESCAPE_DUNDERS = {"__globals__", "__builtins__", "__subclasses__"}

_IMPURE_BUILTINS = {"open", "input", "exec", "eval", "compile", "__import__"}

_IMPURE_DOTTED_PREFIXES = (
    "os.environ", "os.getenv", "os.putenv", "os.unsetenv",
    "os.system", "os.popen", "os.exec", "os.spawn", "os.fork", "os.kill",
    "os.listdir", "os.scandir", "os.walk", "os.stat", "os.remove", "os.unlink",
    "os.rename", "os.mkdir", "os.makedirs", "os.rmdir", "os.chdir", "os.getcwd",
    "os.urandom", "os.path.",
    "pathlib.Path", "glob.", "shutil.", "tempfile.", "sqlite3.", "pickle.",
    "subprocess.", "importlib.import_module", "importlib.__import__", "importlib.reload", "importlib.machinery.",
    "importlib.util.",
    "requests.", "urllib.", "urllib3.", "httpx.", "aiohttp.", "socket.",
    "random.", "numpy.random.", "secrets.",
)

_IMPURE_DOTTED_EXACT = {
    "datetime.datetime.now", "datetime.datetime.utcnow", "datetime.datetime.today",
    "datetime.date.today",
    "time.time", "time.time_ns", "time.monotonic", "time.monotonic_ns",
    "time.perf_counter", "time.perf_counter_ns", "time.process_time", "time.process_time_ns",
    "time.gmtime", "time.localtime", "time.ctime", "time.sleep",
    "pandas.Timestamp.now", "pandas.Timestamp.today",
    "uuid.uuid1", "uuid.uuid4",
    "sys.exit",
}

_IO_READER_PREFIXES = (
    "pandas.read_",
    "polars.read_",
    "polars.scan_",
)

_IO_METHODS = {
    "to_csv", "to_parquet", "to_json", "to_excel", "to_sql", "to_feather",
    "to_pickle", "to_hdf", "to_clipboard",
    "write_csv", "write_parquet", "write_json", "write_ndjson", "write_ipc",
    "write_excel", "write_database", "write_delta",
    "sink_parquet", "sink_csv", "sink_ipc", "sink_ndjson",
    "read_text", "write_text", "read_bytes", "write_bytes",
    "unlink", "rmdir", "touch", "iterdir",
}


def _dotted_name(node: ast.AST, aliases: dict[str, str], imported: dict[str, str],
                 shadowed: frozenset = frozenset()) -> str | None:
    parts: list[str] = []
    cur = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if not isinstance(cur, ast.Name):
        return None
    root = cur.id
    parts.reverse()
    if root in shadowed and root not in imported and root not in aliases:
        return None  # a parameter named like a module (`requests`, `socket`) is data, not the module
    if root in imported:
        base = imported[root]
        return ".".join([base, *parts]) if parts else base
    if root in aliases:
        base = aliases[root]
        return ".".join([base, *parts]) if parts else base
    return ".".join([root, *parts]) if parts else root


def _collect_imports(nodes: list[ast.AST], aliases: dict[str, str], imported: dict[str, str]) -> str | None:
    for node in nodes:
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".", 1)[0]
                if top in _IMPURE_MODULES:
                    return f"imports {alias.name} (external I/O or nondeterminism)"
                asname = alias.asname or top
                aliases[asname] = alias.name if alias.asname else top
        elif isinstance(node, ast.ImportFrom) and node.module:
            top = node.module.split(".", 1)[0]
            if top in _IMPURE_MODULES:
                return f"imports from {node.module} (external I/O or nondeterminism)"
            for alias in node.names:
                if alias.name == "*":
                    continue
                if alias.name in _REACHED_MODULES or (node.module == "sys" and alias.name == "modules"):
                    return f"imports {alias.name} from {node.module} (external I/O or nondeterminism)"
                asname = alias.asname or alias.name
                imported[asname] = f"{node.module}.{alias.name}"
    return None


def _check_dotted(dotted: str) -> str | None:
    if dotted in _IMPURE_DOTTED_EXACT:
        return f"calls/uses {dotted}"
    for prefix in _IMPURE_DOTTED_PREFIXES:
        if dotted.startswith(prefix) or dotted == prefix.rstrip("."):
            return f"calls/uses {dotted}"
    for prefix in _IO_READER_PREFIXES:
        if dotted.startswith(prefix):
            return f"calls {dotted}() (file/database I/O)"
    return None


def _check_reach(node: ast.AST, aliases: dict[str, str], imported: dict[str, str],
                 shadowed: frozenset) -> str | None:
    """A module reached through another one: `re.enum.sys`, `sys.modules`, `getattr(re, "enum")`."""
    if isinstance(node, ast.Attribute):
        if node.attr in _ESCAPE_DUNDERS:
            return f"accesses {node.attr}"
        dotted = _dotted_name(node, aliases, imported, shadowed)
        root = node
        while isinstance(root, ast.Attribute):
            root = root.value
        if dotted and isinstance(root, ast.Name) and (root.id in aliases or root.id in imported):
            if dotted == "sys.modules" or any(p in _REACHED_MODULES for p in dotted.split(".")[1:]):
                return f"reaches another module through {dotted}"
    elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("getattr", "vars"):
        first = node.args[0] if node.args else None
        if isinstance(first, ast.Name) and first.id in aliases and first.id not in shadowed:
            if node.func.id == "getattr" and aliases[first.id] == "hashlib" and len(node.args) > 1 \
                    and not isinstance(node.args[1], ast.Constant):
                return None   # picking a hash algorithm by name
            if node.func.id == "vars" or not (len(node.args) > 1 and isinstance(node.args[1], ast.Constant)
                                              and node.args[1].value not in _REACHED_MODULES):
                return f"calls {node.func.id}() on module {aliases[first.id]}"
    return None


def _follow_module_names(nodes: list[ast.AST], aliases: dict[str, str], imported: dict[str, str]) -> None:
    """`m = re` or `e = re.enum` hands the module a new name; record it so later uses are still seen."""
    assigns = sorted((n for root in nodes for n in ast.walk(root) if isinstance(n, ast.Assign)),
                     key=lambda n: (n.lineno, n.col_offset))
    for node in assigns:
        root = node.value
        while isinstance(root, ast.Attribute):
            root = root.value
        if not isinstance(root, ast.Name) or (root.id not in aliases and root.id not in imported):
            continue
        dotted = _dotted_name(node.value, aliases, imported)
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id != dotted:
                if isinstance(node.value, ast.Name) and root.id in aliases:
                    aliases[target.id] = dotted
                else:
                    imported[target.id] = dotted


def _imports_by_literal_name(nodes: list[ast.AST]) -> set[int]:
    """`importlib.import_module(x)` calls that only ever load a literal, pure module: a literal name, or a helper's
    first parameter when every call of the helper passes one (`import_or_none("dask.dataframe")`)."""
    def pure(n) -> bool:
        return isinstance(n, ast.Constant) and isinstance(n.value, str) and not set(n.value.split(".")) & _REACHED_MODULES

    def imports(n) -> bool:
        return (isinstance(n, ast.Call) and len(n.args) == 1 and not n.keywords
                and ast.unparse(n.func) == "importlib.import_module")

    calls = [n for root in nodes for n in ast.walk(root) if isinstance(n, ast.Call)]
    out = {id(n) for n in calls if imports(n) and pure(n.args[0])}
    for fn in nodes:
        if not isinstance(fn, ast.FunctionDef) or not fn.args.args:
            continue
        first = fn.args.args[0].arg
        if any(isinstance(n, ast.Name) and n.id == first and isinstance(n.ctx, ast.Store) for n in ast.walk(fn)):
            continue
        uses = [c for c in calls if isinstance(c.func, ast.Name) and c.func.id == fn.name]
        named = [n for root in nodes for n in ast.walk(root) if isinstance(n, ast.Name) and n.id == fn.name]
        if uses and len(uses) == len(named) and all(c.args and pure(c.args[0]) for c in uses):
            out |= {id(n) for n in ast.walk(fn) if imports(n) and isinstance(n.args[0], ast.Name) and n.args[0].id == first}
    return out


def _assigns(fn, names: list[str]) -> bool:
    """`global X` only matters when X is then assigned; reading a module constant needs no declaration to be pure."""
    return any(isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)) and n.id in names
               or isinstance(n, (ast.Import, ast.ImportFrom)) and any((a.asname or a.name) in names for a in n.names)
               or isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)) and n is not fn and n.name in names
               for n in ast.walk(fn))


def check_purity(source: str, func_name: str | None = None) -> str | None:
    """Conservatively check a Python source string for file/network/env/time/random/global impurity.

    Returns None when no impurity is detected, or a short reason string otherwise.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None

    aliases: dict[str, str] = {}
    imported: dict[str, str] = {}

    top_funcs = {
        n.name: n for n in tree.body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    module_stmts = [
        n for n in tree.body
        if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    ]
    imp_err = _collect_imports(module_stmts, aliases, imported)
    if imp_err:
        return imp_err

    targets: list[ast.FunctionDef | ast.AsyncFunctionDef] = []
    if func_name and func_name in top_funcs:
        targets.append(top_funcs[func_name])
    else:
        public = [f for name, f in top_funcs.items() if not name.startswith("_")]
        targets.extend(public if public else list(top_funcs.values()))

    # Include helper functions in the same module transitively called by targets.
    seen_funcs: set[str] = {t.name for t in targets}
    queue = list(targets)
    while queue:
        fn = queue.pop()
        for sub in ast.walk(fn):
            if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name):
                callee = sub.func.id
                if callee in top_funcs and callee not in seen_funcs:
                    seen_funcs.add(callee)
                    helper = top_funcs[callee]
                    targets.append(helper)
                    queue.append(helper)

    inspect_nodes: list[ast.AST] = list(module_stmts) + list(targets)
    named = _imports_by_literal_name(inspect_nodes)
    for root_node in inspect_nodes:
        local_aliases = dict(aliases)
        local_imported = dict(imported)
        if isinstance(root_node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            fn_imp = _collect_imports(list(ast.walk(root_node)), local_aliases, local_imported)
            if fn_imp:
                return fn_imp

        _follow_module_names([*module_stmts, root_node], local_aliases, local_imported)

        shadowed: frozenset = frozenset()
        if isinstance(root_node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            a = root_node.args
            shadowed = frozenset(x.arg for x in [*a.posonlyargs, *a.args, *a.kwonlyargs, *filter(None, [a.vararg, a.kwarg])])

        for node in ast.walk(root_node):
            if isinstance(node, ast.Global) and (not isinstance(root_node, (ast.FunctionDef, ast.AsyncFunctionDef))
                                                 or _assigns(root_node, node.names)):
                return "mutates global state"
            reach = _check_reach(node, local_aliases, local_imported, shadowed)
            if reach:
                return reach
            if isinstance(node, ast.Attribute):
                dotted = _dotted_name(node, local_aliases, local_imported, shadowed)
                if dotted and (dotted.startswith("os.environ") or dotted in ("sys.stdin", "sys.argv")):
                    return f"accesses {dotted}"
            if isinstance(node, ast.Call) and id(node) not in named:
                if isinstance(node.func, ast.Name):
                    name = node.func.id
                    if name in local_imported:
                        dotted = local_imported[name]
                        hit = _check_dotted(dotted)
                        if hit:
                            return hit
                    elif name in _IMPURE_BUILTINS:
                        return f"calls {name}()"
                dotted = _dotted_name(node.func, local_aliases, local_imported, shadowed)
                if dotted:
                    hit = _check_dotted(dotted)
                    if hit:
                        return hit
                    if dotted == "pandas.to_datetime" and node.args:
                        arg0 = node.args[0]
                        if isinstance(arg0, ast.Constant) and arg0.value in ("now", "today"):
                            return f"calls pandas.to_datetime({arg0.value!r}) (wall-clock time)"
                if isinstance(node.func, ast.Attribute):
                    attr = node.func.attr
                    if attr in _IO_METHODS:
                        return f"calls .{attr}() (file/database I/O)"
                    if attr == "sample" and dotted not in ("random.sample",):
                        if not any(kw.arg in ("random_state", "seed") for kw in node.keywords):
                            return "calls .sample() without random_state/seed (randomness)"
    return None


def _parse_safe_literal(expr_str: str):
    """Safely parse repr() strings produced by _jsonable for date/datetime/Decimal."""
    tree = ast.parse(expr_str, mode="eval").body

    def _eval(node: ast.AST):
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            val = _eval(node.operand)
            return -val if isinstance(node.op, ast.USub) else +val
        if isinstance(node, ast.Call):
            parts: list[str] = []
            cur = node.func
            while isinstance(cur, ast.Attribute):
                parts.append(cur.attr)
                cur = cur.value
            if isinstance(cur, ast.Name):
                parts.append(cur.id)
                parts.reverse()
                name = ".".join(parts)
                args = [_eval(a) for a in node.args]
                kwargs = {kw.arg: _eval(kw.value) for kw in node.keywords if kw.arg}
                if name == "datetime.datetime":
                    return _dt.datetime(*args, **kwargs)
                if name == "datetime.date":
                    return _dt.date(*args, **kwargs)
                if name == "datetime.timezone":
                    return _dt.timezone(*args, **kwargs)
                if name == "datetime.timedelta":
                    return _dt.timedelta(*args, **kwargs)
                if name == "Decimal":
                    return _dec.Decimal(*args, **kwargs)
        raise ValueError(f"unsupported literal: {expr_str!r}")

    return _eval(tree)


def _decode_cell(val, kind: str | None):
    if val is None:
        return None
    if kind == "float":
        if val == "nan":
            return float("nan")
        if val == "inf":
            return float("inf")
        if val == "-inf":
            return float("-inf")
        return float(val)
    if kind == "int":
        return int(val)
    if kind == "bool":
        return bool(val)
    if kind == "timestamp" and isinstance(val, str):
        if val.startswith("datetime.datetime("):
            return _parse_safe_literal(val)
        return _dt.datetime.fromisoformat(val)
    if kind == "date" and isinstance(val, str):
        if val.startswith("datetime.date("):
            return _parse_safe_literal(val)
        return _dt.date.fromisoformat(val)
    if kind == "decimal" and isinstance(val, str):
        if val.startswith("Decimal("):
            return _parse_safe_literal(val)
        return _dec.Decimal(val)
    return val


def _cell_literal(val) -> str:
    if val is None:
        return "None"
    if isinstance(val, bool):
        return repr(val)
    if isinstance(val, float):
        if _math.isnan(val):
            return 'float("nan")'
        if _math.isinf(val):
            return 'float("inf")' if val > 0 else 'float("-inf")'
        return repr(val)
    if isinstance(val, _dt.datetime):
        tz_part = ""
        if val.tzinfo is not None:
            offset = val.utcoffset()
            if offset == _dt.timedelta(0):
                tz_part = ", tzinfo=_fw_dt.timezone.utc"
            elif offset is not None:
                tz_part = f", tzinfo=_fw_dt.timezone(_fw_dt.timedelta(seconds={int(offset.total_seconds())}))"
        return (
            f"_fw_dt.datetime({val.year}, {val.month}, {val.day}, "
            f"{val.hour}, {val.minute}, {val.second}, {val.microsecond}{tz_part})"
        )
    if isinstance(val, _dt.date):
        return f"_fw_dt.date({val.year}, {val.month}, {val.day})"
    if isinstance(val, _dec.Decimal):
        return f"_fw_dec.Decimal({str(val)!r})"
    return repr(val)


def _prepare_side(source: str, func_name: str | None, prefix: str) -> tuple[list[str], str, str]:
    """Extract __future__ lines and rename target function in source verbatim to <prefix>_<name>."""
    tree = ast.parse(source)
    lines = source.splitlines(keepends=True)

    future_lines: list[str] = []
    skip_lines: set[int] = set()
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module == "__future__":
            end = getattr(node, "end_lineno", node.lineno)
            chunk = "".join(lines[node.lineno - 1 : end]).strip()
            if chunk:
                future_lines.append(chunk)
            for ln in range(node.lineno, end + 1):
                skip_lines.add(ln)

    funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
    target = None
    if func_name:
        for f in funcs:
            if f.name == func_name:
                target = f
                break
    if target is None:
        pub = [f for f in funcs if not f.name.startswith("_")]
        if len(pub) == 1:
            target = pub[0]
        elif len(funcs) == 1:
            target = funcs[0]
        else:
            raise ValueError("could not determine single target function for repro_py")

    orig_name = target.name
    renamed = f"{prefix}_{orig_name}"
    end_ln = getattr(target, "end_lineno", len(lines))

    # Rename `def <orig_name>` on target.lineno and recursive calls inside target body.
    def_idx = target.lineno - 1
    line = lines[def_idx]
    head, tail = line[: target.col_offset], line[target.col_offset :]
    tail = tail.replace(f"def {orig_name}", f"def {renamed}", 1)
    lines[def_idx] = head + tail

    for sub in ast.walk(target):
        if isinstance(sub, ast.Name) and sub.id == orig_name and isinstance(sub.ctx, ast.Load):
            lidx = sub.lineno - 1
            if target.lineno <= sub.lineno <= end_ln:
                ltext = lines[lidx]
                lines[lidx] = ltext[: sub.col_offset] + renamed + ltext[sub.col_offset + len(orig_name) :]

    cleaned = "".join(l for idx, l in enumerate(lines, start=1) if idx not in skip_lines).strip()
    return future_lines, cleaned, renamed


def _pandas_df_code(var_name: str, cols: list[str], decoded_rows: list[list], schema: dict) -> list[str]:
    out = ["import pandas as _fw_pd"]
    col_entries = []
    for j, c in enumerate(cols):
        vals = [_cell_literal(r[j]) for r in decoded_rows]
        col_entries.append(f"    {c!r}: [{', '.join(vals)}],")
    out.append(f"{var_name} = _fw_pd.DataFrame({{")
    out.extend(col_entries)
    out.append(f"}}, columns={cols!r})")
    for j, c in enumerate(cols):
        kind = schema.get(c)
        col_vals = [r[j] for r in decoded_rows]
        if kind == "timestamp":
            out.append(f"{var_name}[{c!r}] = _fw_pd.to_datetime({var_name}[{c!r}], utc=True)")
        elif kind == "date":
            out.append(f"{var_name}[{c!r}] = _fw_pd.to_datetime({var_name}[{c!r}])")
        elif kind == "int":
            has_null = any(v is None for v in col_vals) or not col_vals
            if has_null:
                out.append(f"{var_name}[{c!r}] = _fw_pd.array({var_name}[{c!r}].tolist(), dtype='Int64')")
            else:
                out.append(f"{var_name}[{c!r}] = _fw_pd.array({var_name}[{c!r}].tolist(), dtype='Int64').to_numpy(dtype='int64')")
        elif kind == "float":
            out.append(f"{var_name}[{c!r}] = {var_name}[{c!r}].astype('float64')")
    return out


def _polars_df_code(var_name: str, cols: list[str], decoded_rows: list[list], schema: dict) -> list[str]:
    out = [
        "import polars as _fw_pl",
        "_fw_pl_dtypes = {'int': _fw_pl.Int64, 'float': _fw_pl.Float64, 'str': getattr(_fw_pl, 'String', None) or _fw_pl.Utf8, "
        "'bool': _fw_pl.Boolean, 'date': _fw_pl.Date, 'timestamp': _fw_pl.Datetime('us', 'UTC'), "
        "'decimal': _fw_pl.Decimal(38, 2)}",
        f"{var_name} = _fw_pl.DataFrame({{",
    ]
    for j, c in enumerate(cols):
        kind = schema.get(c)
        vals = []
        for r in decoded_rows:
            v = r[j]
            if kind == "timestamp" and isinstance(v, _dt.datetime) and v.tzinfo is None:
                v = v.replace(tzinfo=_dt.timezone.utc)
            vals.append(_cell_literal(v))
        dtype_expr = f"_fw_pl_dtypes[{kind!r}]" if kind in ("int", "float", "str", "bool", "date", "timestamp", "decimal") else "None"
        out.append(f"    {c!r}: _fw_pl.Series({c!r}, [{', '.join(vals)}], dtype={dtype_expr}, strict=False),")
    out.append("})")
    return out


_REPRO_COMPARE_RUNTIME = '''
def _fw_norm(v):
    if v is None:
        return None
    if type(v).__name__ in ("NAType", "NaTType"):
        return None
    if hasattr(v, "to_pydatetime"):
        v = v.to_pydatetime()
    if hasattr(v, "item") and not isinstance(v, (str, bytes)):
        try:
            v = v.item()
        except (ValueError, TypeError):
            pass
    if isinstance(v, float) and _fw_math.isnan(v):
        return None
    if isinstance(v, bool):
        return v
    if isinstance(v, _fw_dec.Decimal):
        return None if v.is_nan() else v.normalize()
    if isinstance(v, _fw_dt.datetime):
        if v.tzinfo is not None:
            return ("aware", v.astimezone(_fw_dt.timezone.utc).replace(tzinfo=None))
        return ("naive", v)
    if isinstance(v, _fw_dt.date):
        return v
    if isinstance(v, (int, float, str)):
        return v
    return str(v)


def _fw_as_number(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, _fw_dec.Decimal):
        try:
            return float(v)
        except (_fw_dec.InvalidOperation, ValueError):
            return None
    return None


def _fw_cells_equal(a, b) -> bool:
    x, y = _fw_norm(a), _fw_norm(b)
    if x is None or y is None:
        return x is None and y is None
    if isinstance(x, tuple) or isinstance(y, tuple):
        return x == y
    nx, ny = _fw_as_number(x), _fw_as_number(y)
    if nx is not None and ny is not None:
        if _fw_math.isinf(nx) or _fw_math.isinf(ny):
            return nx == ny
        return _fw_math.isclose(nx, ny, rel_tol=1e-9, abs_tol=1e-12)
    return type(x) is type(y) and x == y


def _fw_to_table(res):
    if type(res).__module__.startswith("numpy") and hasattr(res, "ndim") and hasattr(res, "tolist"):
        if res.ndim == 0:
            return ["value"], [(_fw_norm(res.item()),)]
        if res.ndim == 1:
            return ["value"], [(_fw_norm(v),) for v in res.tolist()]
        if res.ndim == 2:
            return [str(i) for i in range(res.shape[1])], [tuple(_fw_norm(v) for v in r) for r in res.tolist()]
    if hasattr(res, "collect") and type(res).__name__ == "LazyFrame":
        res = res.collect()
    if hasattr(res, "to_frame") and type(res).__name__ == "Series":
        nm = getattr(res, "name", None)
        res = res.to_frame(nm if nm is not None and nm != "" else "value")
    if hasattr(res, "itertuples") and hasattr(res, "index"):
        idx = res.index
        has_named = type(idx).__name__ == "MultiIndex" or any(n is not None for n in getattr(idx, "names", []))
        is_default = (
            type(idx).__name__ == "RangeIndex"
            and getattr(idx, "start", None) == 0
            and getattr(idx, "step", None) == 1
            and getattr(idx, "name", None) is None
        )
        if has_named or (not is_default and list(idx) != list(range(len(res)))):
            if "index" in res.columns and getattr(idx, "name", None) is None and type(idx).__name__ != "MultiIndex":
                res = res.copy()
                res.index.name = "__index__"
            res = res.reset_index()
        cols = ["/".join(map(str, c)) if isinstance(c, tuple) else str(c) for c in res.columns]
        rows = [tuple(_fw_norm(v) for v in r) for r in res.itertuples(index=False, name=None)]
        return cols, rows
    if hasattr(res, "rows") and hasattr(res, "columns"):
        cols = [str(c) for c in res.columns]
        rows = [tuple(_fw_norm(v) for v in r) for r in res.rows()]
        return cols, rows
    return ["value"], [(_fw_norm(res),)]


def _fw_same(before_res, after_res, ordered: bool = False) -> bool:
    cols_b, rows_b = _fw_to_table(before_res)
    cols_a, rows_a = _fw_to_table(after_res)
    if cols_b != cols_a or len(rows_b) != len(rows_a):
        return False
    if not ordered:
        rows_b = sorted(rows_b, key=lambda r: tuple("" if _fw_norm(c) is None else repr(c) for c in r))
        rows_a = sorted(rows_a, key=lambda r: tuple("" if _fw_norm(c) is None else repr(c) for c in r))
    for rb, ra in zip(rows_b, rows_a):
        for cb, ca in zip(rb, ra):
            if not _fw_cells_equal(cb, ca):
                return False
    return True
'''.strip()


def repro_py(result: dict, before_source: str, after_source: str) -> str:
    """Build a standalone repro.py script for a FAIL_DIVERGENCE result using plain pandas/Polars."""
    ce = result.get("counterexample")
    if result.get("verdict") != "FAIL" or not ce:
        raise ValueError("repro_py requires a FAIL_DIVERGENCE result with a counterexample")

    if any(str(x).startswith(("arguments chosen", "frames after the first")) for x in result.get("limits") or []):
        raise ValueError("a standalone reproducer is not written for functions that take more than one DataFrame or extra arguments")
    if (ce.get("difference") or {}).get("kind") == "part":
        raise ValueError("a standalone reproducer compares return values only; this difference is inside a returned "
                         "container or in an argument the function changes")
    diff = ce.get("difference") or {}
    if str(result.get("adapter") or "") == "polars" and "NaN" in (diff.get("before"), diff.get("after")):
        raise ValueError("a standalone reproducer treats NaN and null as the same; this difference is between them")
    record = result.get("record") or {}
    schema = record.get("schema") or {}
    ordered = bool(record.get("ordered", False))
    adapter_str = str(result.get("adapter") or record.get("adapter") or "")

    from .engine import split_target  # lazy: engine imports this module (avoid cycle)

    _, suffix_a = split_target(str(result.get("path") or ""))
    _, suffix_b = split_target(str(record.get("before_path") or ""))
    func_a = suffix_a.lstrip(":") or None
    func_b = suffix_b.lstrip(":") or func_a

    fut_b, src_b, old_fn = _prepare_side(before_source, func_b, "old")
    fut_a, src_a, new_fn = _prepare_side(after_source, func_a, "new")

    futures = list(dict.fromkeys(fut_b + fut_a))
    inp = ce["input"]
    cols = list(inp["columns"])
    decoded_rows = [[_decode_cell(v, schema.get(c)) for c, v in zip(cols, row)] for row in inp["rows"]]

    old_is_polars = adapter_str == "polars" or adapter_str.startswith("polars->")
    new_is_polars = adapter_str == "polars" or adapter_str.endswith("->polars")

    out: list[str] = []
    if futures:
        out.extend(futures)
    out.extend([
        "# fixwitness reproducer: runs with plain pandas/Polars (fixwitness is not needed).",
        "import datetime as _fw_dt",
        "import decimal as _fw_dec",
        "import math as _fw_math",
        "",
        src_b,
        "",
        src_a,
        "",
    ])

    if old_is_polars == new_is_polars:
        if old_is_polars:
            out.extend(_polars_df_code("_fw_df", cols, decoded_rows, schema))
            out.extend([
                "_fw_old_in = _fw_df.clone()",
                "_fw_new_in = _fw_df.clone()",
            ])
        else:
            out.extend(_pandas_df_code("_fw_df", cols, decoded_rows, schema))
            out.extend([
                "_fw_old_in = _fw_df.copy(deep=True)",
                "_fw_new_in = _fw_df.copy(deep=True)",
            ])
    else:
        out.extend(_polars_df_code("_fw_old_in", cols, decoded_rows, schema) if old_is_polars
                   else _pandas_df_code("_fw_old_in", cols, decoded_rows, schema))
        out.extend(_polars_df_code("_fw_new_in", cols, decoded_rows, schema) if new_is_polars
                   else _pandas_df_code("_fw_new_in", cols, decoded_rows, schema))

    has_variant = "__variant" in list((ce.get("before") or {}).get("columns", [])) or "__variant" in list((ce.get("after") or {}).get("columns", []))
    if has_variant and old_is_polars != new_is_polars and not ce.get("variant_input"):
        raise ValueError("a reproducer for a non-default-index divergence needs pandas on both sides")
    out.extend([
        "",
        _REPRO_COMPARE_RUNTIME,
        "",
        "def _fw_case(_fw_old_in, _fw_new_in):",
        f"    _fw_old_res = {old_fn}(_fw_old_in)",
        "    print('old result:')",
        "    print(_fw_old_res)",
        "    try:",
        f"        _fw_new_res = {new_fn}(_fw_new_in)",
        "        print('new result:')",
        "        print(_fw_new_res)",
        f"        return _fw_same(_fw_old_res, _fw_new_res, ordered={ordered!r})",
        "    except Exception as _fw_exc:",
        "        print(f'new raised: {type(_fw_exc).__name__}: {_fw_exc}')",
        "        return False",
        "",
        "_fw_ok = _fw_case(_fw_old_in, _fw_new_in)",
    ])
    # the index variant (rotated / shuffled index) exists only for pandas; a pandas-only or Polars-only reproducer has no index to set
    if has_variant and not (old_is_polars or new_is_polars):
        out.extend([
            "# same data with a non-default (rotated, reversed) index, as fixwitness also checks",
            "_fw_n = len(_fw_old_in)",
            "_fw_idx = list(range(_fw_n))",
            "_fw_idx = _fw_idx[_fw_n // 2:] + _fw_idx[:_fw_n // 2]",
            "_fw_idx = _fw_idx[::-1] if _fw_n % 2 else _fw_idx",
            "_fw_old2, _fw_new2 = _fw_old_in.copy(deep=True), _fw_new_in.copy(deep=True)",
            "_fw_old2.index = _fw_idx",
            "_fw_new2.index = _fw_idx",
            "print('--- non-default index ---')",
            "_fw_ok = _fw_case(_fw_old2, _fw_new2) and _fw_ok",
        ])
    out.append("print('SAME' if _fw_ok else 'DIVERGENT')")
    return "\n".join(out) + "\n"
