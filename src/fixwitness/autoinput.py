"""Automatic inputs for `fixwitness upgrade pandas --auto`: call a function from an INSTALLED package with
arguments built from the function's own code, under two library versions, and compare the outputs.

Nothing per function is written by hand. Arguments come from: the signature and defaults; string keys the code
subscripts with (column names, including module-level string constants); literals in the code; and the names of
parameters (path/file -> a generated file in the format of the reader the code calls; *index* -> datetimes;
column-name parameters -> a generated column). Missing columns are learned from the code's own error messages.
Six data patterns per call (regular rows, one outlier, empty cells plus the code's literals, negated values, small
mixed-sign values), the same on both versions.

A generic one-line rewrite (lost in-place edit, lost chained assignment, datetime -> int64 epoch) is applied to
the function text for the fix check: "proven" means the original output differs between versions and the
rewritten function on the new version gives back the old output.

Run inside an environment: python -m fixwitness.autoinput TARGET_JSON OUT_JSON [--fix]
TARGET_JSON: {"mod": "package.module", "fn": "func" or "Class.method"}.
"""
import ast, contextlib, copy, importlib, inspect, io, json, logging, math, os, re, sys, tempfile, textwrap, types, warnings

target = {}
STACK = "pandas"   # library being upgraded: pandas, polars or numpy (set from the target file)
OUT = None
FIX = False
N_ROWS = 40
DATE_WORDS = ("date", "time", "timestamp", "_at", "start", "end", "day")
STR_WORDS = ("name", "id", "set", "filename", "file", "label", "class", "cube", "system", "station", "metric",
             "text", "cat", "type", "code", "arm", "case", "activity", "word", "geo", "sex", "race", "degree")
EPOCH_RE = re.compile(r"astype\(\s*['\"]?(?:np\.|numpy\.)?int64['\"]?\s*\)|//\s*10\s*\*\*\s*9|/\s*10\s*\*\*\s*9|1_000_000_000|\b1e9\b")


# ------------------------------------------------------------------ find the function
class _Missing(type):
    """Stands in for a module the code imports but that cannot load here (GUI, Windows-only, optional): any attribute
    is another stand-in, a class can inherit from it, and it works as a decorator. Calling it to get a value fails
    loudly when the function under test really uses it, so nothing is made up."""
    def __getattr__(cls, n):
        if n.startswith("__"):
            raise AttributeError(n)
        return _missing(f"{cls.__name__}.{n}")

    def __call__(cls, *a, **k):
        if cls.__dict__.get("_fw_root"):
            if len(a) == 1 and not k and callable(a[0]):
                return a[0]                                   # used as a decorator: keep the function
            if not a and not k:
                return cls                                    # @decorator() with no arguments
            return lambda f=None, *x, **y: f if callable(f) else cls
        return type.__call__(cls, *a, **k)                    # a real class that inherits from a stand-in

    def __getitem__(cls, k):
        return cls


def _missing(name):
    return _Missing(name.split(".")[-1], (), {"_fw_root": True, "__module__": "fixwitness.missing"})


def _import_fallback(modname):
    """Execute the module's own source with import lines that fail dropped (GUI / Windows-only imports)."""
    rel = modname.replace(".", "/")
    origin = None
    for base in sys.path:
        for cand in (os.path.join(base, rel + ".py"), os.path.join(base, rel, "__init__.py")):
            if base and os.path.isfile(cand):
                origin = cand; break
        if origin: break
    spec = types.SimpleNamespace(origin=origin)
    src = open(spec.origin, encoding="utf-8").read()
    tree = ast.parse(src)
    keep, dropped = [], []
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            code = compile(ast.Module([node], []), spec.origin, "exec")
            ns = {"__name__": modname, "__package__": modname.rpartition(".")[0]}
            try:
                exec(code, ns)
                keep.append(node)
            except Exception:
                dropped.append(ast.unparse(node)[:80])
                for a in node.names:   # the name exists but is None, so a call through it fails loudly
                    nm = (a.asname or a.name).split('.')[0]
                    keep.append(ast.parse(f"{nm} = __fw_missing({nm!r})").body[0])
        else:
            keep.append(node)
    mod = types.ModuleType(modname)
    mod.__dict__["__fw_missing"] = _missing
    mod.__file__ = spec.origin
    mod.__package__ = modname.rpartition(".")[0]
    sys.modules[modname] = mod
    exec(compile(ast.Module(keep, []), spec.origin, "exec"), mod.__dict__)
    return mod, dropped


def resolve():
    notes = []
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            mod = importlib.import_module(target["mod"])
    except Exception as exc:
        notes.append(f"import fallback ({type(exc).__name__})")
        mod, dropped = _import_fallback(target["mod"])
        notes.append(f"dropped imports: {dropped}")
    parts = target["fn"].split(".")
    name = parts[-1]
    owner = None
    if len(parts) == 2:
        owner = getattr(mod, parts[0])
        raw = owner.__dict__[name]
    elif hasattr(mod, name) and inspect.isfunction(getattr(mod, name)):
        raw = getattr(mod, name)
    else:   # a method in some class of the module, maybe name-mangled
        raw = None
        for cname, c in vars(mod).items():
            if inspect.isclass(c) and getattr(c, "__module__", "") == mod.__name__:
                for k, v in c.__dict__.items():
                    if k == name or (name.startswith("__") and k == f"_{cname}{name}"):
                        owner, raw, name = c, v, k
                        break
            if raw is not None:
                break
        if raw is None:
            raise LookupError(f"{target['fn']} not found in {target['mod']}")
    return mod, owner, name, raw, notes


def unwrap(raw):
    if isinstance(raw, (staticmethod, classmethod)):
        return raw.__func__
    while hasattr(raw, "__wrapped__"):
        raw = raw.__wrapped__
    return getattr(raw, "py_func", raw)   # numba


# ------------------------------------------------------------------ generic fix rewrite (attribution only)
class Fixer(ast.NodeTransformer):
    """lost in-place: X.m(..., inplace=True) -> X = X.m(...); lost assignment: A[k][i] = v -> A.loc[i, k] = v;
    epoch unit: <datetimes>.astype(int64) -> .astype('datetime64[ns]').astype(int64)."""
    count = 0

    def visit_Expr(self, node):
        if STACK != "pandas":
            return self.generic_visit(node)
        c = node.value
        if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and \
                any(k.arg == "inplace" and isinstance(k.value, ast.Constant) and k.value.value is True for k in c.keywords):
            tgt = c.func.value
            if isinstance(tgt, (ast.Subscript, ast.Name, ast.Attribute)):
                c.keywords = [k for k in c.keywords if k.arg != "inplace"]
                self.count += 1
                import copy
                t2 = copy.deepcopy(tgt)
                t2.ctx = ast.Store()
                return ast.copy_location(ast.Assign(targets=[t2], value=c), node)
        return node

    def visit_Assign(self, node):
        if STACK != "pandas":
            return self.generic_visit(node)
        t = node.targets[0] if len(node.targets) == 1 else None
        if isinstance(t, ast.Subscript) and isinstance(t.value, ast.Subscript):
            inner = t.value   # A[k][i]
            self.count += 1
            loc = ast.Attribute(value=inner.value, attr="loc", ctx=ast.Load())
            if isinstance(inner.slice, ast.Compare) or isinstance(inner.slice, ast.BoolOp):   # A[mask][k] = v
                idx = ast.Tuple([inner.slice, t.slice], ast.Load())
            else:                                                                            # A[k][i] = v
                idx = ast.Tuple([t.slice, inner.slice], ast.Load())
            node.targets = [ast.Subscript(value=loc, slice=idx, ctx=ast.Store())]
        self.generic_visit(node)
        return node

    def visit_Compare(self, node):
        """`<dtype> == "object"` -> `<dtype> in ("object", "str")`: pandas 3 reads text as `str`."""
        self.generic_visit(node)
        if STACK != "pandas":
            return node
        if len(node.ops) == 1 and isinstance(node.ops[0], (ast.Eq, ast.NotEq)) and "dtype" in ast.unparse(node.left) \
                and isinstance(node.comparators[0], ast.Constant) and node.comparators[0].value in ("object", "O"):
            self.count += 1
            node.ops = [ast.In() if isinstance(node.ops[0], ast.Eq) else ast.NotIn()]
            node.comparators = [ast.Tuple([ast.Constant("object"), ast.Constant("O"), ast.Constant("str")], ast.Load())]
        return node

    def visit_Call(self, node):
        self.generic_visit(node)
        f = node.func
        if STACK == "polars":
            # Polars 2: explode() drops empty lists (was one null row); collect() picks the streaming engine, which
            # does not keep row order in joins and unpivot. The rewrites ask for the old behaviour explicitly.
            if isinstance(f, ast.Attribute) and f.attr == "explode" and not any(k.arg == "empty_as_null" for k in node.keywords):
                self.count += 1
                node.keywords = node.keywords + [ast.keyword(arg="empty_as_null", value=ast.Constant(True))]
            elif isinstance(f, ast.Attribute) and f.attr == "collect" and not node.args \
                    and not any(k.arg in ("engine", "streaming") for k in node.keywords):
                self.count += 1
                node.keywords = node.keywords + [ast.keyword(arg="engine", value=ast.Constant("in-memory"))]
            return node
        if STACK == "numpy":
            return node
        if ast.unparse(f).split(".")[-1] == "is_object_dtype" and len(node.args) == 1 and not node.keywords:
            self.count += 1   # also true for text that pandas 3 reads as `str`; never `str` on pandas 2
            wrap = ast.parse("(lambda _v: _f(_v) or str(getattr(_v, 'dtype', _v)) == 'str')").body[0].value
            wrap.body.values[0].func = f
            return ast.copy_location(ast.Call(func=wrap, args=node.args, keywords=[]), node)
        if isinstance(f, ast.Attribute) and f.attr == "astype" and node.args:
            a = node.args[0]
            s = ast.unparse(a)
            if s in ("'int64'", '"int64"', "np.int64", "numpy.int64", "int"):
                self.count += 1
                inner = ast.Call(func=ast.Attribute(value=f.value, attr="astype", ctx=ast.Load()),
                                 args=[ast.Constant("datetime64[ns]")], keywords=[])
                guard = ast.parse("(lambda _v: _v.astype('datetime64[ns]') if str(getattr(_v, 'dtype', '')).startswith('datetime64') "
                                  "else _v)").body[0].value
                return ast.Call(func=ast.Attribute(value=ast.Call(func=guard, args=[f.value], keywords=[]), attr="astype",
                                                   ctx=ast.Load()), args=node.args, keywords=node.keywords)
        return node


def apply_fix(mod, owner, name, raw):
    fn = unwrap(raw)
    src = textwrap.dedent(inspect.getsource(fn))
    tree = ast.parse(src)
    fd = tree.body[0]
    fd.decorator_list = []
    fd.returns = None   # annotations are not needed to run, and may name things imported only for type checking
    for a in fd.args.args + fd.args.kwonlyargs + fd.args.posonlyargs:
        a.annotation = None
    if fd.args.vararg: fd.args.vararg.annotation = None
    if fd.args.kwarg: fd.args.kwarg.annotation = None
    before_txt = ast.unparse(tree)
    fx = Fixer()
    fx.visit(tree)
    ast.fix_missing_locations(tree)
    g = fn.__globals__
    ns = {}
    import difflib
    FIX_DIFF[0] = "".join(difflib.unified_diff(before_txt.splitlines(True), ast.unparse(tree).splitlines(True),
                                               "original", "rewritten", n=0))[:3000]
    if owner is not None:
        # a method that calls super() needs the class cell: build it inside a function that holds __class__
        wrap = ast.parse("def __fw_make(__class__):\n    pass\n    return None")
        wrap.body[0].body = [fd, ast.Return(ast.Name(fd.name, ast.Load()))]
        ast.fix_missing_locations(wrap)
        exec(compile(wrap, f"<fixed {target['fn']}>", "exec"), g, ns)
        new = ns["__fw_make"](owner)
    else:
        exec(compile(tree, f"<fixed {target['fn']}>", "exec"), g, ns)
        new = ns[fd.name]
    if fn.__closure__:
        pass
    if isinstance(raw, staticmethod):
        new_raw = staticmethod(new)
    elif isinstance(raw, classmethod):
        new_raw = classmethod(new)
    else:
        new_raw = new
    if owner is not None:
        setattr(owner, name, new_raw)
    else:
        setattr(mod, name, new_raw)
    count = fx.count
    # the same rewrite in the module's helper functions the function calls (where the risky line often sits)
    for h in helpers_of(fn):
        try:
            hsrc = textwrap.dedent(inspect.getsource(h))
            ht = ast.parse(hsrc)
            hd = ht.body[0]
            hd.decorator_list = []
            hb = ast.unparse(ht)
            hx = Fixer()
            hx.visit(ht)
            if not hx.count:
                continue
            ast.fix_missing_locations(ht)
            hns = {}
            exec(compile(ht, f"<fixed {h.__name__}>", "exec"), h.__globals__, hns)
            h.__globals__[h.__name__] = hns[hd.name]
            count += hx.count
            FIX_DIFF[0] += "".join(difflib.unified_diff(hb.splitlines(True), ast.unparse(ht).splitlines(True),
                                                        f"original {h.__name__}", f"rewritten {h.__name__}", n=0))[:2000]
        except Exception:
            continue
    return new_raw, count


# ------------------------------------------------------------------ read the function
def helpers_of(fn, depth=2):
    """Functions of the same module that the function calls by name (and those they call, `depth` levels): the code
    that runs on the input is often there, e.g. a public function that dispatches to private ones."""
    seen, todo, out = {fn}, [(fn, 0)], []
    while todo:
        f, d = todo.pop()
        if d >= depth:
            continue
        try:
            t = ast.parse(textwrap.dedent(inspect.getsource(f)))
        except Exception:
            continue
        g = getattr(f, "__globals__", {})
        top = (getattr(fn, "__module__", "") or "").split(".")[0]
        for n in ast.walk(t):
            h = None
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
                h = g.get(n.id)
            elif isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and inspect.ismodule(g.get(n.value.id)):
                h = getattr(g.get(n.value.id), n.attr, None)   # helper in a sibling module: `dtypes.auto_dtype(...)`
            if inspect.isfunction(h) and h not in seen and (getattr(h, "__module__", None) or "").split(".")[0] == top:
                seen.add(h); out.append(h); todo.append((h, d + 1))
    return out


def module_strings(fns) -> list:
    """Text values of module-level constants the functions read (a str, or a set/list/tuple of str)."""
    out = []
    for f in fns:
        g = getattr(f, "__globals__", {})
        try:
            t = ast.parse(textwrap.dedent(inspect.getsource(f)))
        except Exception:
            continue
        for n in ast.walk(t):
            if isinstance(n, ast.Name):
                v = g.get(n.id)
                vals = [v] if isinstance(v, str) else (list(v) if isinstance(v, (set, frozenset, list, tuple)) else [])
                for x in vals:
                    if isinstance(x, str) and 0 < len(x) < 40 and x not in out:
                        out.append(x)
    return out[:40]


def value_sets(fns) -> list:
    """Module-level collections of text (sets, lists, tuples of 2+ strings) the functions read: values the code tests
    membership against, such as the words it reads as true or false."""
    out = []
    for f in fns:
        g = getattr(f, "__globals__", {})
        try:
            t = ast.parse(textwrap.dedent(inspect.getsource(f)))
        except Exception:
            continue
        for n in ast.walk(t):
            if isinstance(n, ast.Name):
                v = g.get(n.id)
                if isinstance(v, (set, frozenset, list, tuple)):
                    vals = sorted(x for x in v if isinstance(x, str) and 0 < len(x) < 40)
                    if len(vals) >= 2 and vals not in out:
                        out.append(vals)
    return out[:8]


def analyse(fn):
    global GLOBALS
    SELF_NESTED.clear(); PARAM_USES.clear(); LIST_COLS.clear()
    GLOBALS = getattr(fn, '__globals__', {})
    src = textwrap.dedent(inspect.getsource(fn))
    HELPERS[:] = helpers_of(fn)
    tree = ast.parse(src)
    for h in HELPERS:   # literals of the helpers the function calls count as the function's own
        try:
            for n in ast.walk(ast.parse(textwrap.dedent(inspect.getsource(h)))):
                tree.body.append(ast.Expr(n)) if isinstance(n, ast.Constant) else None
        except Exception:
            pass
    keys, nums, strs, self_attrs, self_cmp, param_keys, param_attrs = set(), [], [], set(), {}, {}, {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Subscript):
            s = n.slice
            ks = [s] if isinstance(s, (ast.Constant, ast.Name)) else (list(s.elts) if isinstance(s, (ast.List, ast.Tuple)) else [])
            ks = [ast.Constant(GLOBALS.get(k.id)) if isinstance(k, ast.Name) and isinstance(GLOBALS.get(k.id), str) else k for k in ks]
            for k in ks:
                if isinstance(k, ast.Constant) and isinstance(k.value, str):
                    keys.add(k.value)
                    if isinstance(n.value, ast.Name):
                        param_keys.setdefault(n.value.id, set()).add(k.value)
        if isinstance(n, ast.Call) and STACK == "polars" and isinstance(n.func, ast.Attribute):
            if (n.func.attr == "col" and ast.unparse(n.func.value) in ("pl", "polars")) or n.func.attr in POLARS_COL_ARGS:
                for a in list(n.args) + [k.value for k in n.keywords if k.arg in ("on", "left_on", "right_on", "by", "index", "subset")]:
                    for e in (a.elts if isinstance(a, (ast.List, ast.Tuple)) else [a]):
                        if isinstance(e, ast.Constant) and isinstance(e.value, str) and 0 < len(e.value) < 60:
                            keys.add(e.value)
        if isinstance(n, ast.Constant):
            if isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
                nums.append(n.value)
            elif isinstance(n.value, str) and 0 < len(n.value) < 40:
                strs.append(n.value)
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name):
            if n.value.id == "self":
                self_attrs.add(n.attr)
            param_attrs.setdefault(n.value.id, set()).add(n.attr)
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Attribute) and isinstance(n.value.value, ast.Name) \
                and n.value.value.id == "self":
            SELF_NESTED.setdefault(n.value.attr, set()).add(n.attr)   # self.settings.x: settings is an object
        if isinstance(n, ast.For) and isinstance(n.iter, ast.Name):
            PARAM_USES.setdefault(n.iter.id, set()).add("iter")
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("len", "list", "sorted", "enumerate", "zip", "set") \
                and n.args and isinstance(n.args[0], ast.Name):
            PARAM_USES.setdefault(n.args[0].id, set()).add("iter")
        if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name):
            PARAM_USES.setdefault(n.value.id, set()).add("sub")
            if isinstance(n.slice, ast.Tuple) and len(n.slice.elts) == 2:
                PARAM_USES[n.value.id].add("sub2d")   # x[i, a:b]: a two-dimensional array
        if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and isinstance(n.slice, ast.Constant) \
                and isinstance(n.slice.value, int):
            PARAM_USES.setdefault(n.value.id, set()).add("intsub")
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "explode":
            for a in n.args:
                for e in (a.elts if isinstance(a, (ast.List, ast.Tuple)) else [a]):
                    if isinstance(e, ast.Constant) and isinstance(e.value, str):
                        LIST_COLS.add(e.value)   # a column the code explodes holds lists (empty and null ones too)
                    elif isinstance(e, ast.Call) and ast.unparse(e.func) in ("pl.col", "polars.col") and e.args \
                            and isinstance(e.args[0], ast.Constant) and isinstance(e.args[0].value, str):
                        LIST_COLS.add(e.args[0].value)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name):
            PARAM_USES.setdefault(n.func.id, set()).add("called")
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name):
            PARAM_USES.setdefault(n.func.value.id, set()).add("method:" + n.func.attr)
        if isinstance(n, ast.Compare) and isinstance(n.left, ast.Attribute) and isinstance(n.left.value, ast.Name) \
                and n.left.value.id == "self":
            for c in n.comparators:
                if isinstance(c, ast.Constant) and isinstance(c.value, str):
                    self_cmp.setdefault(n.left.attr, []).append(c.value)
    stored, loaded = set(), set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Subscript) and isinstance(n.slice, ast.Constant) and isinstance(n.slice.value, str):
            (stored if isinstance(n.ctx, ast.Store) else loaded).add(n.slice.value)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("insert", "reset_index", "rename"):
            for a in list(n.args) + [k.value for k in n.keywords]:
                if isinstance(a, ast.Constant) and isinstance(a.value, str):
                    stored.add(a.value)
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str) \
                and any(isinstance(t, ast.Attribute) and t.attr == "name" for t in n.targets):
            stored.add(n.value.value)
    STORE_ONLY.clear(); STORE_ONLY.update(stored - (loaded - stored))
    # D3 a key used with .str, or with replace/split/lower given text, is a text column
    for n in ast.walk(tree):
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Subscript) and isinstance(n.value.slice, ast.Constant) \
                and isinstance(n.value.slice.value, str) and n.attr in ("str", "split", "lower", "upper", "strip"):
            TEXT_KEYS.add(n.value.slice.value)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "replace" \
                and isinstance(n.func.value, ast.Subscript) and isinstance(n.func.value.slice, ast.Constant) \
                and any(isinstance(a, ast.Constant) and isinstance(a.value, str) for a in n.args):
            TEXT_KEYS.add(n.func.value.slice.value)
    PARAM_ATTRS.clear(); PARAM_ATTRS.update({k: sorted(v) for k, v in param_attrs.items()})
    NUMS_SEEN[:] = nums
    stubs, col_attrs = table_stubs(tree) if STACK == "pandas" else ([], {})
    allsrc = src
    for h in HELPERS:
        try:
            allsrc += "\n" + textwrap.dedent(inspect.getsource(h))
        except Exception:
            pass
    VSETS[:] = value_sets([fn] + HELPERS)
    KEYS_NAMED.clear(); KEYS_NAMED.update(keys)
    for x in module_strings([fn] + HELPERS):
        if x not in strs:
            strs.append(x)
    return dict(src=src, allsrc=allsrc, stubs=stubs, col_attrs=col_attrs, keys=sorted(keys), nums=nums, strs=strs, self_attrs=sorted(self_attrs), self_cmp=self_cmp,
                param_keys={k: sorted(v) for k, v in param_keys.items()},
                param_attrs={k: sorted(v) for k, v in param_attrs.items()})


def table_stubs(tree):
    """`t = self.ranker.get(...)` followed by `t[self.name]`: the method hands back a table whose columns are named by
    attributes of self. Returns the (attribute, method) pairs and, for each naming attribute, its shape."""
    made = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) \
                and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Attribute):
            owner = n.value.func.value
            if isinstance(owner, ast.Attribute) and isinstance(owner.value, ast.Name) and owner.value.id == "self":
                made[n.targets[0].id] = (owner.attr, n.value.func.attr)

    def is_col(n):
        return isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and n.value.id in made \
            and isinstance(n.slice, ast.Attribute) and isinstance(n.slice.value, ast.Name) and n.slice.value.id == "self"

    stubs, cols = set(), {}
    for n in ast.walk(tree):
        if is_col(n):
            stubs.add(made[n.value.id])
            a = n.slice.attr
            cols.setdefault(a, {"many": bool(re.search(r"(names|cols|columns|keys|features|categories)_?$", a)),
                                "optional": False})
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and is_col(n.func.value) \
                and any(k.arg == "axis" for k in n.keywords):
            cols[n.func.value.slice.attr]["many"] = True   # reduced across columns: a list of names
        if isinstance(n, ast.If) and isinstance(n.test, ast.Attribute) and n.test.attr in cols:
            cols[n.test.attr]["optional"] = True
    return sorted(stubs), cols


def stub_table(obj, info, variant):
    """Give `obj` the naming attributes and the table-returning methods: word counts, one column per name."""
    names = []
    for attr, shape in sorted(info["col_attrs"].items()):
        if shape["many"]:
            k = 0 if shape["optional"] and variant % 2 == 0 else (1 if shape["optional"] else 2)
            val = [f"col{len(names) + i}" for i in range(k)]
            names += val
        else:
            val = f"col{len(names)}"
            names.append(val)
        setattr(obj, attr, val)
    rng = np.random.default_rng(4000 + variant)
    table = pd.DataFrame({c: rng.integers(1, 6 if variant % 3 == 1 else 60, N_ROWS) for c in names},
                         index=[f"term{i}" for i in range(N_ROWS)])
    holders = {}
    for attr, method in info["stubs"]:
        h = holders.setdefault(attr, types.SimpleNamespace())
        setattr(h, method, lambda *a, _t=table, **k: _t.copy())
    for attr, h in holders.items():
        setattr(obj, attr, h)


RARE = 8                # input pattern for code that handles categories (6 is the Polars large input)
RARE_ROWS = 200
RARE_RE = re.compile(r"value_counts|get_dummies|select_dtypes|nunique|CategoricalDtype|[\'\"]category[\'\"]")
GRAPH_RE = re.compile(r"\bobsp\b|connectivities|sc\.tl\.|sc\.pp\.neighbors|diffmap")
CELLS = [False]


def rare_text(rng):
    """Two common values and two that occur once each, in random order."""
    vals = ["north"] * 120 + ["south"] * (RARE_ROWS - 122) + ["east", "west"]
    return pd.Series([vals[i] for i in rng.permutation(RARE_ROWS)])   # dtype as the installed pandas reads text


def cell_data(info, variant, cols):
    """Single-cell data with a computed neighbor graph: cells along one path and, except in the first pattern, a
    small group far from it, so that the graph has two parts."""
    import anndata
    rng = np.random.default_rng(3000 + variant)
    n = 120
    far = 0 if variant == 0 else 18 + 4 * variant
    t = np.concatenate([np.linspace(0, 1, n - far), np.linspace(0, 1, far)])
    X = t[:, None] * np.linspace(1, 5, 10) + rng.normal(0, 0.05, (n, 10))
    X[n - far:] += 100.0
    types_ = [f"type{min(3, int(v * 4))}" for v in t[:n - far]] + ["type4"] * far
    obs = pd.DataFrame({"cell_type": pd.Categorical(types_), "batch": pd.Categorical([f"b{i % 2}" for i in range(n)])},
                       index=[f"cell{i}" for i in range(n)])
    for c in sorted((set(cols) - STORE_ONLY) | set(LEARNED) | info.get("key_defaults", set())):
        if c not in obs:
            obs[c] = t
    ad = anndata.AnnData(X=X.astype(np.float32), obs=obs)
    ad.obsm["X_pca"] = ad.X.copy()
    ad.obsm["X_emb"] = ad.X.copy()
    try:
        import scanpy
        scanpy.pp.neighbors(ad, use_rep="X")
    except Exception:
        pass
    return ad


# ------------------------------------------------------------------ build values
def _has(name, words):
    """Word match on name tokens: short words must be a whole token, longer ones may start or end a token."""
    toks = re.findall(r"[a-z]+", re.sub(r"([a-z])([A-Z])", r"\1_\2", name).lower())
    for w in words:
        w = w.strip("_")
        for t in toks:
            if t == w or (len(w) >= 4 and (t.startswith(w) or t.endswith(w))):
                return True
    return False


TEXT_KEYS = set()


def col_kind(name, epoch):
    if name in TEXT_KEYS:
        return "str"
    if _has(name, DATE_WORDS):
        return "date"
    if _has(name, STR_WORDS):
        return "str"
    return "float"


def datetimes(n, variant):
    """Datetimes as pandas creates them from text (unit inferred by the installed pandas) or from date_range."""
    base = ["2026-01-05 09:00:00", "2026-01-05 13:30:00", "2026-01-06 08:15:00", "2026-01-07 17:45:00"]
    txt = [pd.Timestamp(base[i % 4]) + pd.Timedelta(hours=7 * i) for i in range(n)]
    if variant % 2 == 0:
        return pd.to_datetime([t.strftime("%Y-%m-%d %H:%M:%S") for t in txt])
    return pd.date_range("2026-01-05", periods=n, freq="4h")


def column(name, kind, n, variant, lits, rng, pos=0):
    if variant == RARE:
        n = RARE_ROWS
        if kind == "str":
            return rare_text(rng)
        variant = 0
    if kind == "date":
        return pd.Series(datetimes(n, variant))
    if kind == "str":
        pool = [s for s in lits["strs"] if s.isidentifier() or s.replace(" ", "").isalnum()][:6] or ["a", "b"]
        if VALUE_SET[0] is not None:   # every value from one of the code's own value sets
            pool = VALUE_SET[0]
        vals = [pool[i % len(pool)] for i in range(n)]
        if variant >= 2:
            vals[1] = ""
        return pd.Series(vals, dtype=object)
    if VALUE_SET[0] is not None and kind == "float" and name not in KEYS_NAMED:
        return pd.Series([VALUE_SET[0][i % len(VALUE_SET[0])] for i in range(n)], dtype=object)
    # numbers: regular rising values, one outlier, the function's own literals, some empty cells
    v = np.arange(1, n + 1, dtype=float) * 1000.0 + rng.normal(0, 5, n).round(2)
    if variant >= 1:
        v[(n // 3 + 7 * pos) % n] += 700.0                                  # one outlier among regular rows
    lit = [x for x in lits["nums"] if abs(x) < 1e6][:4]
    for i, x in enumerate(lit):
        v[2 + i] = x                                        # the values the code replaces / compares with
    if variant >= 2:
        v[1] = np.nan
        v[n - 2] = np.nan                                   # empty cells (fillna / interpolate trigger)
    if variant == 3:
        v = -v                                              # negative values (clip / '< 0' trigger)
    if variant >= 4:
        v = v / (1000.0 * n) - 0.5                          # small values of both signs (log / power code)
    return pd.Series(v)


def frame(cols, n, variant, lits, rng, epoch, date_index=False):
    if variant == RARE:
        n = RARE_ROWS
        if not any(col_kind(c, epoch) == "str" for c in cols):
            cols = list(cols) + ["group"]
            TEXT_KEYS.add("group")
    d = {}
    for i, c in enumerate(cols):
        d[c] = column(c, col_kind(c, epoch), n, variant, lits, rng, i).values
    df = pd.DataFrame(d)
    if date_index:
        df.index = datetimes(n, variant)
    return df


SELF_PICK = [0]
SELF_NESTED = {}
PARAM_USES = {}
PARAM_ATTRS = {}
DEPTH = [0]
FRAME_WORDS = ("df", "data", "frame", "dataframe", "table", "annotations", "waves", "sumstats", "obs")
ARRAY_ATTRS = {"dtype", "astype", "loc", "iloc", "to_numpy", "fillna", "isna", "notna", "dropna"}
TEXT_ATTRS = {"lower", "upper", "strip", "startswith", "endswith", "split", "replace", "format", "encode"}


def _neutral_call(*a, **k):
    return a[0] if a else None


LIST_COLS = set()
NUMS_SEEN = []
POLARS_COL_ARGS = {"select", "group_by", "sort", "explode", "drop", "unique", "join", "unpivot", "pivot", "drop_nulls",
                   "fill_null", "with_columns_seq", "partition_by", "rolling", "group_by_dynamic", "get_column"}
LARGE = [False]
LARGE_ROWS = 200_000   # Polars 2 streaming reorders join output only on large inputs
POLARS_ATTRS = {"with_columns", "select", "filter", "group_by", "lazy", "collect", "height", "schema", "join", "unpivot",
                "explode", "to_pandas", "hstack", "vstack", "rows", "iter_rows", "with_row_index", "collect_schema",
                "sort", "unique", "rename", "drop", "head", "columns", "to_dicts", "pipe", "sql"}
PANDAS_ONLY_ATTRS = {"loc", "iloc", "iterrows", "itertuples", "apply", "applymap", "set_index", "reset_index", "values",
                     "fillna", "groupby", "merge", "pivot_table", "melt", "index", "at", "iat"}
NP_ATTRS = {"shape", "reshape", "ravel", "flatten", "ndim", "T", "size", "itemsize", "nbytes", "tobytes", "view",
            "cumsum", "argmax", "argmin", "nonzero"}
ARRAY_WORDS = ("img", "image", "images", "arr", "array", "mask", "pixels", "signal", "matrix", "mat", "vec", "vector",
               "buf", "buffer", "raw", "data", "x", "y", "values", "samples", "audio", "wave", "counts", "weights", "grid")
NP_DTYPES = ["float64", "uint8", "int16", "float32", "int8", "int32", "float64"]


def _np_array(values, variant):
    """NumPy stack: the same numbers in a different dtype per variant, near the top of small integer types, where
    NumPy 2's promotion rules (NEP 50) change results."""
    dt = NP_DTYPES[variant % len(NP_DTYPES)]
    v = np.asarray(pd.to_numeric(pd.Series(values), errors="coerce").fillna(0).to_numpy(), dtype="float64")
    n = len(v)
    i = np.arange(n)
    if dt.startswith("uint"):
        top = np.iinfo(dt).max
        k = min(n, 56)
        return (top - k + 1 + (i % k)).astype(dt)   # up to the type's maximum
    if dt.startswith("int"):
        info = np.iinfo(dt)
        sign = np.where(i % 2 == 0, 1, -1) if variant in (4, 5) else 1
        return ((info.max - 27 + (i % 28)) * sign).astype(dt)
    return v.astype(dt)


def stack_convert(pname, value, variant):
    """Turn a generated pandas value into what the upgraded library's code takes: a Polars frame or a NumPy array."""
    if STACK == "polars" and isinstance(value, (pd.DataFrame, pd.Series)):
        import polars as pl
        attrs = set(PARAM_ATTRS.get(pname, ()))
        ann = str(ANNOT.get(pname, ""))
        if attrs & PANDAS_ONLY_ATTRS and not (attrs & {"with_columns", "lazy", "collect", "group_by", "height"}) \
                and "pl." not in ann and "polars" not in ann:
            return value
        if isinstance(value, pd.Series):
            return pl.from_pandas(value)
        df = value
        if LARGE[0]:
            reps = -(-LARGE_ROWS // max(len(df), 1))
            df = pd.concat([df] * reps, ignore_index=True).iloc[:LARGE_ROWS]
            idx = np.arange(len(df))
            for c in df.columns:   # every value distinct, so joins on any column stay one-to-one, as in the 40-row input
                if pd.api.types.is_bool_dtype(df[c]):
                    continue
                if pd.api.types.is_numeric_dtype(df[c]):
                    df[c] = df[c].to_numpy(dtype="float64") + idx * 1e-3 if df[c].dtype.kind == "f" else df[c].to_numpy() + idx
                elif df[c].dtype == object or pd.api.types.is_string_dtype(df[c]):
                    df[c] = df[c].astype(str) + "_" + pd.Series(idx, index=df.index).astype(str)
        out = pl.from_pandas(df)
        for c in LIST_COLS & set(out.columns):
            n = out.height
            vals = [[1, 2], [], None, [3]] * (n // 4 + 1)
            out = out.with_columns(pl.Series(c, vals[:n], dtype=pl.List(pl.Int64)))
        if "collect" in attrs or "LazyFrame" in ann:
            return out.lazy()
        return out
    if STACK == "numpy":
        if "sub2d" in PARAM_USES.get(pname, set()) and isinstance(value, (pd.Series, np.ndarray)):
            nums = [int(x) for x in NUMS_SEEN if isinstance(x, (int, float)) and 0 <= x <= 4096]
            cols = max([64] + [x + 1 for x in nums])
            return _np_array(np.arange(4 * cols), variant).reshape(4, cols)   # rows of `cols` values
        if isinstance(value, pd.Series):
            return _np_array(value.to_numpy(), variant)
        if isinstance(value, np.ndarray) and value.dtype.kind in "fiu":
            return _np_array(value, variant)
    return value
MEM_ADDR = re.compile(r"0x[0-9a-fA-F]{6,}")
ENV_ROOTS = sorted({p for p in (sys.prefix, sys.exec_prefix, getattr(sys, "base_prefix", "")) if len(p) > 4}, key=len, reverse=True)
TMP_PATH = re.compile(re.escape(tempfile.gettempdir()) + r"/[\w.-]+")
ID_ATTR = re.compile(r"(^|_)u?id$", re.I)
ANNOT = {}
ORIG_ANNOT = {}   # annotations of the function as shipped (the fix run strips them from its rewritten copy)
KEYS_NAMED = set()
VSETS = []
VALUE_SET = [None]
HELPERS = []
PATTERNS = ["40 regular rows", "40 regular rows, one outlier", "outlier, 2 empty cells, the code's own literals",
            "as 2, all values negated", "small values of both signs (other column kind)", "small values of both signs"]
RARE_DESC = "200 rows, text with two common values and two rare ones"
FIX_DIFF = ['']
POS = [0]
LEARNED = []
STORE_ONLY = set()
PATH_WORDS = ("path", "file", "filename", "fname")


def value_for(pname, default, info, variant, rng, epoch, cols):
    l = pname.lower()
    keys = info["param_keys"].get(pname, [])
    attrs = info["param_attrs"].get(pname, [])
    if default is inspect.Parameter.empty:
        if variant == RARE and _has(pname, ("thresh", "threshold", "frac", "fraction", "ratio", "prop")):
            return 0.05
        if CELLS[0] and re.search(r"(label|cluster|cell_?type|group|ct)(_?key|_?col)?$", l):
            return "cell_type"
    if default is None:
        return None
    if variant == RARE and default is not inspect.Parameter.empty:
        return default      # unusual data, ordinary options
    if isinstance(default, (int, float)) and not isinstance(default, bool) and not math.isnan(default):
        lit = [x for x in info["nums"] if x != default]
        return lit[0] if (variant >= 2 and lit) else default
    if default is not inspect.Parameter.empty and not (isinstance(default, float) and math.isnan(default)):
        return default
    ann = ANNOT.get(pname, "")
    akind = annot_kind(ann)
    uses = PARAM_USES.get(pname, set())
    if "called" in uses and akind is None and not keys:
        return _neutral_call   # the code calls it: a function that hands back its first argument, same on both versions
    named = (_has(pname, PATH_WORDS) or "index" in l or _has(pname, ("series", "timestamp", "time", "date", "col",
             "column", "field", "key", "open", "high", "low", "close", "price", "volume", "peaks", "values", "x", "y")))
    if STACK == "numpy" and akind is None and not keys and not _has(pname, PATH_WORDS) and not (set(attrs) & DF_ATTRS) \
            and (set(attrs) & NP_ATTRS or _has(pname, ARRAY_WORDS)):
        akind = "ndarray"   # NumPy upgrade: an array the code does arithmetic on
    if akind is None and not named:
        if (set(attrs) & DF_ATTRS or (STACK == "polars" and set(attrs) & POLARS_ATTRS)) and not keys:
            akind = "frame"
        elif set(attrs) & (SERIES_ATTRS | ARRAY_ATTRS) or (STACK == "numpy" and set(attrs) & NP_ATTRS):
            akind = "series"
        elif set(attrs) and set(attrs) <= TEXT_ATTRS and not keys:
            akind = "str"
        elif ("iter" in uses or "intsub" in uses) and not attrs and not keys:
            akind = "list"
        elif attrs and not keys and "sub" not in uses and "df" not in l and not _has(pname, FRAME_WORDS) \
                and not (set(attrs) & {"items", "keys", "values"}) and DEPTH[0] < 2:
            # an object the code reads fields of (settings, args, a project): plain object, each field generated
            obj = types.SimpleNamespace()
            DEPTH[0] += 1
            try:
                for a in attrs:
                    setattr(obj, a, _neutral_call if f"method:{a}" in uses
                            else value_for(a, inspect.Parameter.empty, info, variant, rng, epoch, cols))
            finally:
                DEPTH[0] -= 1
            return obj
    if akind == "anndata" or (akind is None and l.startswith("adata") and {"obs", "obsp", "X", "obsm", "var", "uns"} & set(attrs)):
        try:
            import anndata
        except Exception:
            akind = "frame"
        else:   # single-cell data object: a numeric matrix with a generated cell table (obs) holding the code's keys
            if STACK == "pandas" and GRAPH_RE.search(info.get("allsrc", "")):
                return cell_data(info, variant, cols)
            use = sorted((set(cols) - STORE_ONLY) | set(LEARNED)) or ["value"]
            obs = frame(use, N_ROWS, variant, info, rng, epoch)
            obs.index = [f"cell{i}" for i in range(len(obs))]
            return anndata.AnnData(X=rng.random((len(obs), 6)), obs=obs)
    if akind in ("frame",) and not ({"items", "keys", "values"} & set(attrs)):
        use = sorted((set(keys) - STORE_ONLY) | set(cols if not keys else []) | set(LEARNED))
        return frame(use or ["value"], N_ROWS, variant, info, rng, epoch,
                     date_index=epoch and ("index" in attrs or variant % 2 == 1))
    if akind == "series":
        kind = "date" if (epoch or _has(pname, DATE_WORDS)) else ("str" if _has(pname, STR_WORDS) else "float")
        return column(pname, kind, N_ROWS, variant, info, rng, POS[0])
    if akind == "ndarray":
        return column(pname, "float", N_ROWS, variant, info, rng, POS[0]).to_numpy()
    if akind == "index":
        return pd.DatetimeIndex(datetimes(N_ROWS, variant)) if (epoch or _has(pname, DATE_WORDS)) else pd.Index(range(N_ROWS))
    if akind == "list":
        cl = sorted(set(cols) | set(LEARNED))
        if cl and (_has(pname, ("col", "column", "columns", "cols", "field", "fields", "key", "keys", "features", "names"))):
            return cl[:3]
        pool = [x for x in info["strs"] if x.replace(" ", "").isalnum()][:3]
        return pool or [1.0, 2.0, 3.0]
    if akind == "dict":
        attrs = list(attrs) + ["items"]
    if akind == "str":
        if _has(pname, ("col", "column", "field", "key", "target", "label")):
            akind = None   # handled by the column-name rule below
        else:
            return (info["strs"] or ["a"])[0]
    if akind == "int":
        return 6 if "decimal" in pname.lower() else 3
    if akind == "float":
        return 1.0 if variant < 2 else 0.5
    if akind == "bool":
        return variant % 2 == 1
    if {"items", "keys", "values"} & set(attrs):
        # a mapping the code walks: one entry per column of the generated frame (same default columns), values by kind
        use = sorted(set(cols) | set(LEARNED)) or ["value"]
        return {c: (info["strs"][0] if info["strs"] else "x") if col_kind(c, epoch) == "str"
                else (0.0 if variant < 2 else 1.0) for c in use}
    if _has(pname, PATH_WORDS):
        d = frame(cols or ["value"], N_ROWS, variant, info, rng, epoch)
        if "read_excel" in info["src"]:
            f = tempfile.mktemp(suffix=".xlsx"); d.to_excel(f, index=False)
        elif "read_parquet" in info["src"]:
            f = tempfile.mktemp(suffix=".parquet"); d.to_parquet(f, index=False)
        else:
            f = tempfile.mktemp(suffix=".csv"); d.to_csv(f, index=False)
        return f
    if keys or l in ("df", "data", "frame", "dataframe", "annotations", "table", "waves") or "df" in l:
        use = sorted((set(keys) - STORE_ONLY) | set(cols if not keys else []) | set(LEARNED))
        return frame(use or ["value"], N_ROWS, variant, info, rng, epoch,
                     date_index=epoch and ("index" in attrs or variant % 2 == 1))
    if "index" in l:
        return pd.DatetimeIndex(datetimes(N_ROWS, variant))
    if _has(pname, ("series", "timestamp", "time", "date")):
        kinds = [lambda: pd.Series(datetimes(N_ROWS, variant)), lambda: datetimes(N_ROWS, variant).values[0],
                 lambda: pd.DatetimeIndex(datetimes(N_ROWS, variant)), lambda: datetimes(N_ROWS, variant)[0]]
        return kinds[variant % 4]()
    if _has(pname, ("col", "column", "field", "key")):
        dates = [c for c in cols if col_kind(c, epoch) == "date"]
        nums = [c for c in cols if col_kind(c, epoch) == "float"]
        want_dates = epoch if variant != 4 else not epoch
        pick = (dates if want_dates else nums) or (["date"] if want_dates else cols) or ["value"]
        if pick == ["date"]:
            cols.append("date")
        return pick[0]
    if _has(pname, ("decimals", "n", "num", "count", "year", "mon", "month", "window", "limit")):
        return 6 if "decimal" in l else 3
    if _has(pname, ("open", "high", "low", "close", "price", "volume", "rpeaks", "peaks", "values", "x", "y")):
        return pd.Series(column(pname, "float", N_ROWS, variant, info, rng, POS[0]).values)
    if _has(pname, ("word", "geo", "name", "prefix", "label", "strategy")):
        return (info["strs"] or ["a"])[0]
    if _has(pname, ("factor", "factors", "list", "sets", "check")):
        pool = [x for x in info["strs"] if x.replace(" ", "").isalnum()][:2]
        return pool or [1]
    if variant in (2, 3) and info["strs"]:
        return info["strs"][0]
    return 1.0


DF_ATTRS = {"query", "merge", "columns", "pivot", "pivot_table", "set_index", "iterrows", "itertuples", "melt",
            "select_dtypes", "dtypes", "assign", "applymap"}   # only a DataFrame has these
SERIES_ATTRS = {"dt", "str", "value_counts", "cat"}   # a Series (or Index), not a DataFrame


def annot_kind(ann) -> str | None:
    """What a type annotation asks for: frame, series, ndarray, index, list, dict, str, int, float, bool or None."""
    t = ann if isinstance(ann, str) else getattr(ann, "__name__", None) or repr(ann)
    if not t or t in ("inspect._empty", "_empty"):
        return None
    t = str(t).replace("typing.", "").replace("Optional[", "").replace("| None", "").replace("None |", "").strip()
    for key, kind in (("AnnData", "anndata"), ("DataFrame", "frame"), ("LazyFrame", "frame"), ("IntoFrame", "frame"), ("Series", "series"), ("ndarray", "ndarray"), ("ArrayLike", "ndarray"),
                      ("DatetimeIndex", "index"), ("Index", "index")):
        if key in t:
            return kind
    head = t.split("[")[0].strip().lower()
    return {"str": "str", "int": "int", "float": "float", "bool": "bool", "list": "list", "sequence": "list",
            "iterable": "list", "tuple": "list", "dict": "dict", "mapping": "dict"}.get(head)


def _blank_instance():
    """An instance of the method's own class made without __init__, so the code's calls to its other methods work;
    None when the class cannot be made that way."""
    cls = OWNER[0]
    if not isinstance(cls, type):
        return None
    try:
        obj = cls.__new__(cls)
        obj.__dict__   # plain attribute storage needed
        return obj
    except Exception:
        return None


def make_self(info, variant, rng, epoch):
    try:
        return _make_self(info, variant, rng, epoch, _blank_instance())
    except (AttributeError, TypeError):
        return _make_self(info, variant, rng, epoch, None)


def _make_self(info, variant, rng, epoch, inst):
    obj = inst if inst is not None else types.SimpleNamespace()
    cols = info["keys"]
    for a in info["self_attrs"]:
        if inst is not None:
            try:
                static = inspect.getattr_static(type(inst), a)
                if callable(static) or isinstance(static, (property, classmethod, staticmethod)) or hasattr(static, "__get__"):
                    continue   # a method or property of the class: keep the real one
            except AttributeError:
                pass
        if a in info["self_cmp"]:
            opts = info["self_cmp"][a]
            setattr(obj, a, opts[(SELF_PICK[0]) % len(opts)])
        elif a in SELF_NESTED and not (SELF_NESTED[a] & (DF_ATTRS | SERIES_ATTRS)):
            sub = types.SimpleNamespace()   # self.settings.x: an object holding generated values
            for b in sorted(SELF_NESTED[a]):
                setattr(sub, b, value_for(b, inspect.Parameter.empty, info, variant, rng, epoch, cols))
            setattr(obj, a, sub)
        else:
            setattr(obj, a, value_for(a, inspect.Parameter.empty, info, variant, rng, epoch, cols))
    if info.get("stubs"):
        stub_table(obj, info, variant)
    return obj


OWNER = [None]


def call_variant(fn, bound_self, info, variant, epoch, extra_cols):
    rng = np.random.default_rng(1000 + variant)
    sig = inspect.signature(fn)
    ANNOT.clear()
    ANNOT.update(ORIG_ANNOT or {p.name: p.annotation for p in sig.parameters.values() if p.annotation is not inspect.Parameter.empty})
    cols = sorted(set(info["keys"]) | set(extra_cols))
    CELLS[0] = STACK == "pandas" and any(p.name.lower().startswith("adata") or "AnnData" in str(p.annotation) for p in sig.parameters.values())
    info["key_defaults"] = {p.default for p in sig.parameters.values()
                            if p.name.endswith("_key") and isinstance(p.default, str)}
    args, kwargs = [], {}
    for p in sig.parameters.values():
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        if p.kind == p.KEYWORD_ONLY:
            kwargs[p.name] = stack_convert(p.name, value_for(p.name, p.default, info, variant, rng, epoch, cols), variant)
            continue
        if p.name in ("self", "cls") and not args:
            args.append(bound_self if bound_self is not None else make_self(info, variant, rng, epoch))
            continue
        POS[0] = len(args) + 1
        args.append(stack_convert(p.name, value_for(p.name, p.default, info, variant, rng, epoch, cols), variant))
    import random as _random
    np.random.seed(variant)          # same random draws on both versions: code that samples is compared fairly
    _random.seed(variant)
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*args, **kwargs)


# ------------------------------------------------------------------ canonical output (values only)
def _canon_polars(v, depth):
    import polars as pl
    if isinstance(v, pl.LazyFrame):
        v = v.collect()   # default engine, as the caller's code would get it
    if isinstance(v, pl.DataFrame):
        rows = [[canon(x, depth + 1) for x in r] for r in v.iter_rows()]
        if len(rows) > 5000:   # large inputs: digests of the rows in order and sorted, so row order can be told apart
            import hashlib
            enc = [json.dumps(r, default=str) for r in rows]
            return {"cols": list(v.columns), "n": len(rows),
                    "ordered": hashlib.sha256("\n".join(enc).encode()).hexdigest(),
                    "sorted": hashlib.sha256("\n".join(sorted(enc)).encode()).hexdigest()}
        return {"cols": list(v.columns), "index": list(range(len(rows))), "rows": rows}
    if isinstance(v, pl.Series):
        return [canon(x, depth + 1) for x in v.to_list()]
    return None


def canon(v, depth=0):
    if depth > 4:
        return repr(type(v).__name__)
    if v is None or v is pd.NaT:
        return None
    if STACK == "polars" and type(v).__module__.startswith("polars"):
        c = _canon_polars(v, depth)
        if c is not None:
            return c
    if isinstance(v, pd.DataFrame):
        return {"cols": [str(c) for c in v.columns], "index": [canon(i, depth + 1) for i in v.index],
                "rows": [[canon(x, depth + 1) for x in r] for r in v.itertuples(index=False)]}
    if isinstance(v, (pd.Series, pd.Index)):
        return [canon(x, depth + 1) for x in list(v)]
    if isinstance(v, np.ndarray):
        return [canon(x, depth + 1) for x in v.tolist()] if v.dtype.kind != "M" else [canon(pd.Timestamp(x)) for x in v]
    if isinstance(v, (list, tuple, pd.api.extensions.ExtensionArray)):   # text arrays on pandas 3 are not ndarrays
        return [canon(x, depth + 1) for x in v]
    if isinstance(v, dict):
        return {str(k): canon(x, depth + 1) for k, x in v.items()}
    if isinstance(v, (pd.Timestamp, np.datetime64)):
        t = pd.Timestamp(v)
        return None if pd.isna(t) else "T:" + t.isoformat()
    if isinstance(v, (pd.Timedelta, np.timedelta64)):
        t = pd.Timedelta(v)
        return None if pd.isna(t) else "D:" + str(t.value if hasattr(t, "value") else t)
    if isinstance(v, np.generic):
        v = v.item()
    if isinstance(v, float):
        return None if math.isnan(v) else round(v, 9)
    if isinstance(v, str):
        # a memory address, the install folder and a temporary folder differ between the two runs: not results
        v = MEM_ADDR.sub("0x?", v)
        for root in ENV_ROOTS:
            v = v.replace(root, "<env>")
        return TMP_PATH.sub("<tmp>", v)
    if isinstance(v, (int, bool)):
        return v
    try:
        if pd.isna(v):
            return None
    except Exception:
        pass
    to_np = getattr(type(v), "to_numpy", None)
    if callable(to_np):   # array-like containers (xarray, others): compare their values
        try:
            arr = v.to_numpy()
            if isinstance(arr, np.ndarray):
                return {"type": type(v).__name__, "values": canon(arr, depth + 1)}
        except Exception:
            pass
    d = getattr(v, "__dict__", None)
    if isinstance(d, dict):    # an object built by a constructor: its plain attributes (not ids made from memory addresses)
        plain = {k: canon(x, depth + 1) for k, x in d.items() if isinstance(x, (int, float, str, bool, pd.Timestamp))
                 and not (ID_ATTR.search(str(k)) and isinstance(x, int) and not isinstance(x, bool))}
        if plain:
            return plain
    return repr(type(v).__name__)   # nothing plain to compare: only its type (an object without plain attributes)


def dtypes(v):
    if STACK == "polars" and type(v).__module__.startswith("polars"):
        import polars as pl
        if isinstance(v, pl.LazyFrame):
            v = v.collect()
        if isinstance(v, pl.DataFrame):
            return {str(c): str(t) for c, t in v.schema.items()}
        if isinstance(v, pl.Series):
            return str(v.dtype)
    if isinstance(v, np.generic):
        return str(v.dtype)
    if isinstance(v, pd.DataFrame):
        return {str(c): str(t) for c, t in v.dtypes.items()}
    if isinstance(v, (pd.Series, pd.Index, np.ndarray)):
        return str(v.dtype)
    return type(v).__name__


def learn_columns(exc, have):
    msg = str(exc)
    if type(exc).__name__ == "ColumnNotFoundError":   # Polars: '"x" not found' / 'unable to find column "x"; valid ...'
        m = re.search(r'column "([^"\n]{1,60})"', msg) or re.match(r'"([^"\n]{1,60})" not found', msg)
        return [m.group(1)] if m and m.group(1) not in have else []
    m = re.match(r"'DataFrame' object has no attribute '([^']+)'", msg) if isinstance(exc, AttributeError) else None
    if m:
        return [m.group(1)] if m.group(1) not in have else []
    if isinstance(exc, KeyError) and exc.args and isinstance(exc.args[0], str) and "[" not in exc.args[0]:
        names = [exc.args[0]]
    elif isinstance(exc, KeyError) or "column" in msg.lower():
        names = re.findall(r"'([^'\n]{1,60})'", msg)
        if not names and ":" in msg:   # "... misses the following required columns: a,b"
            names = [x.strip() for x in msg.rsplit(":", 1)[1].split(",") if x.strip()]
    else:
        return []
    bad = {"object", "int64", "float64", "columns", "index", "DataFrame", "str", "string", "int32", "float32", "bool",
           "category", "datetime64[ns]", "Series", "dtype"}   # type names in an error message are not columns
    return [n for n in dict.fromkeys(names) if n not in have and n not in bad and not n.startswith("dtype")][:30]


# ------------------------------------------------------------------ main
def main(argv=None):
    global target, OUT, FIX, np, pd
    argv = sys.argv[1:] if argv is None else argv
    target = json.load(open(argv[0])); OUT = argv[1]; FIX = "--fix" in argv
    global STACK
    STACK = target.get("stack", "pandas")
    warnings.simplefilter("ignore")
    logging.disable(50)
    import numpy as np
    import pandas as pd
    out = {"id": target["id"], "pandas": pd.__version__, "numpy": np.__version__, "fix": FIX, "variants": []}
    try:
        mod, owner, name, raw, notes = resolve()
        OWNER[0] = owner
    except Exception as exc:
        out.update(status="not_run", reason=f"cannot load: {type(exc).__name__}: {exc}"[:300])
        json.dump(out, open(OUT, "w")); return
    out["notes"] = notes
    fn = unwrap(raw)
    info = analyse(fn)
    out["risky_lines"] = [fn.__code__.co_firstlineno + l - 1 for l in risky_lines(info["src"])]
    for h in HELPERS:
        try:
            out["risky_lines"] += [f"{h.__name__}:{h.__code__.co_firstlineno + l - 1}"
                                   for l in risky_lines(inspect.getsource(h))]
        except Exception:
            pass
    out["read_from_code"] = {"columns": info["keys"][:30], "numbers": info["nums"][:12], "self_attrs": info["self_attrs"]}
    try:
        ORIG_ANNOT.update({p.name: p.annotation for p in inspect.signature(fn).parameters.values()
                           if p.annotation is not inspect.Parameter.empty})
    except (TypeError, ValueError):
        pass
    if FIX:
        try:
            raw2, cnt = apply_fix(mod, owner, name, raw)
            out["fix_rewrites"] = cnt
            out["fix_diff"] = FIX_DIFF[0]
            fn = unwrap(raw2)
        except Exception as exc:
            out.update(status="not_run", reason=f"fix rewrite failed: {type(exc).__name__}: {exc}"[:300])
            json.dump(out, open(OUT, "w")); return
    epoch = bool(EPOCH_RE.search(info["src"]))
    out["epoch_code"] = epoch
    is_method = owner is not None and not isinstance(raw, (staticmethod, classmethod))
    is_init = name == "__init__"
    nlit = max([len(v) for v in info["self_cmp"].values()] or [1])
    plan = [(v, k, None) for k in range(min(nlit, 4)) for v in range(6)] + [(0, 0, i) for i in range(len(VSETS))]
    if STACK == "pandas" and RARE_RE.search(info["allsrc"]):
        plan.append((RARE, 0, None))
    if STACK == "polars":
        plan.append((6, 0, None))   # large input: where Polars 2's streaming engine changes row order
    for variant, k, vs in plan:
        LARGE[0] = variant == 6
        if variant == 6:
            variant = 0
        SELF_PICK[0] = k
        VALUE_SET[0] = VSETS[vs] if vs is not None else None
        extra = LEARNED
        extra.clear()
        rec = {"variant": variant, "self_pick": k, "described": (f"{LARGE_ROWS:,} rows (40-row pattern repeated)" if LARGE[0]
               else RARE_DESC if variant == RARE else PATTERNS[variant] + (f", NumPy dtype {NP_DTYPES[variant]}" if STACK == "numpy" else ""))
               + (f", self literal #{k}" if nlit > 1 else "")
               + (f", text from the code's value set {VSETS[vs][:4]}" if vs is not None else "")}
        for attempt in range(9):
            try:
                if is_init:
                    obj = owner.__new__(owner)
                    call_variant(fn, obj, info, variant, epoch, extra)
                    res = obj
                elif isinstance(raw, classmethod) and owner is not None:
                    res = call_variant(fn, owner, info, variant, epoch, extra)
                elif is_method and list(inspect.signature(fn).parameters)[:1] == ["self"]:
                    res = call_variant(fn, None, info, variant, epoch, extra)
                else:
                    res = call_variant(fn, None, info, variant, epoch, extra)
                rec.update(status="ok", out=canon(res), dtypes=dtypes(res))
                if True:   # same input again on the same version: output that changes run to run is not compared
                    try:
                        if is_init:
                            obj2 = owner.__new__(owner); call_variant(fn, obj2, info, variant, epoch, extra); res2 = obj2
                        elif isinstance(raw, classmethod) and owner is not None:
                            res2 = call_variant(fn, owner, info, variant, epoch, extra)
                        else:
                            res2 = call_variant(fn, None, info, variant, epoch, extra)
                        if canon(res2) != rec["out"]:
                            rec["unstable"] = True
                    except Exception:
                        rec["unstable"] = True
                break
            except Exception as exc:
                new = learn_columns(exc, extra)
                if new and attempt < 8:
                    extra.extend(new)   # learn the columns from the code's own error and run again
                    continue
                rec.update(status="error", error=f"{type(exc).__name__}: {exc}"[:200]); break
        rec["learned_columns"] = list(extra)
        out["variants"].append(rec)
    out["status"] = "ran"
    json.dump(out, open(OUT, "w"), default=str)




SMALL_TYPES = re.compile(r"\b(u?int8|u?int16|uint32|float16|float32)\b")
POLARS_RISKY = {"explode", "unpivot", "to_struct", "is_in", "hash", "sql", "read_csv", "scan_csv"}


def risky_lines_other(src: str) -> list:
    """Polars 2 / NumPy 2: lines that use an API whose result the upgrade changes silently (from the upgrade guides)."""
    tree = ast.parse(textwrap.dedent(src))
    hits = []
    if STACK == "polars":
        has_join = any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("join", "unpivot")
                       for n in ast.walk(tree))
        for n in ast.walk(tree):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute):
                a = n.func.attr
                kw = {k.arg for k in n.keywords}
                if a == "explode" and "empty_as_null" in kw:
                    continue
                if a in POLARS_RISKY or (a == "collect" and has_join and "engine" not in kw) \
                        or (a in ("datetime", "repeat") and ast.unparse(n.func.value) in ("pl", "polars")):
                    hits.append(n.lineno)
            if isinstance(n, ast.Attribute) and n.attr == "UInt64":
                hits.append(n.lineno)
    elif STACK == "numpy":
        lines = textwrap.dedent(src).splitlines()
        for n in ast.walk(tree):
            if isinstance(n, (ast.BinOp, ast.AugAssign)) and isinstance(n.op, (ast.Add, ast.Sub, ast.Mult, ast.LShift, ast.RShift,
                                                                             ast.Pow, ast.BitOr, ast.BitAnd, ast.BitXor)):
                if any(SMALL_TYPES.search(lines[i - 1]) for i in range(max(1, n.lineno - 3), n.lineno + 1)):
                    hits.append(n.lineno)   # NEP 50: small integer and float32 types no longer widen next to a Python number
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "repr":
                hits.append(n.lineno)       # NumPy 2 scalars print as np.float64(1.0)
    return sorted(set(hits))


def risky_lines(src: str) -> list:
    """Lines the generic fix would rewrite: places where a pandas upgrade is known to change results."""
    if STACK != "pandas":
        return risky_lines_other(src)
    tree = ast.parse(textwrap.dedent(src))
    fx = Fixer()
    hits = []
    for n in ast.walk(tree):
        before = fx.count
        if isinstance(n, ast.Expr):
            fx.visit_Expr(n)
        elif isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Subscript) and isinstance(n.targets[0].value, ast.Subscript):
            fx.count += 1
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "astype" and n.args \
                and ast.unparse(n.args[0]) in ("'int64'", '"int64"', "np.int64", "numpy.int64"):
            fx.count += 1
        elif isinstance(n, ast.Compare) and "dtype" in ast.unparse(n) and any(
                ast.unparse(x) in ("'object'", '"object"', "object", "np.object_", "'O'", '"O"')
                for x in [n.left] + n.comparators):
            fx.count += 1   # pandas 3 reads text as `str`, not `object`: a branch on `dtype == object` flips
        elif isinstance(n, ast.Call) and ast.unparse(n.func).split(".")[-1] == "is_object_dtype":
            fx.count += 1
        if fx.count > before:
            hits.append(getattr(n, "lineno", 0))
    return sorted(set(hits))


# ================================================================== own tests: replay the package's shipped tests
def _from_text(v, depth=0):
    """The same value as it arrives after a text round trip (CSV, JSON): datetimes re-parsed by the installed pandas."""
    if depth > 4:
        return v
    if isinstance(v, pd.DataFrame):
        v = v.copy()
        for c in v.columns:
            if str(v[c].dtype).startswith("datetime64"):
                v[c] = pd.to_datetime(v[c].astype(str))
        return v
    if isinstance(v, pd.Series) and str(v.dtype).startswith("datetime64"):
        return pd.to_datetime(v.astype(str))
    if isinstance(v, (list, tuple)):
        return type(v)(_from_text(x, depth + 1) for x in v)
    if isinstance(v, dict):
        return {k: _from_text(x, depth + 1) for k, x in v.items()}
    d = getattr(v, "__dict__", None)
    if isinstance(d, dict) and depth < 3 and any(isinstance(x, (pd.DataFrame, pd.Series)) for x in d.values()):
        try:
            v2 = copy.copy(v)
            for k2, x in d.items():
                setattr(v2, k2, _from_text(x, depth + 1))
            return v2
        except Exception:
            return v
    return v


def record(*a, **k):
    r = fn(*a, **k)
    res = a[0] if name == "__init__" else r
    try:
        out["calls"].append(canon(res))
    except Exception as exc:
        out["calls"].append(f"uncanonical {type(exc).__name__}")
    try:   # second call, same arguments after a text round trip
        a2, k2 = _from_text(list(a[1:] if name == "__init__" else a)), _from_text(k)
        if name == "__init__":
            o2 = owner.__new__(owner)
            fn(o2, *a2, **k2)
            r2 = o2
        else:
            r2 = fn(*a2, **k2)
        out["calls"].append(canon(r2))
    except Exception as exc:
        out["calls"].append(f"error {type(exc).__name__}")
    return r




def tests_main(argv):
    """Run the installed package's own tests that name the target; record what the target returns on each call, and
    on the same arguments after a text round trip (datetimes re-parsed by the installed pandas)."""
    global target, OUT, FIX, np, pd, fn, owner, name, out, STACK
    import glob
    target = json.load(open(argv[0])); OUT = argv[1]; FIX = "--fix" in argv
    STACK = target.get("stack", "pandas")
    warnings.simplefilter("ignore")
    logging.disable(50)
    import numpy as np
    import pandas as pd
    site = os.path.dirname(os.path.dirname(pd.__file__))
    top = target["mod"].split(".")[0]
    short = target["fn"].split(".")[0]
    tests = sorted(f for f in glob.glob(os.path.join(site, top, "**", "test*.py"), recursive=True)
                   if short in open(f, encoding="utf-8", errors="ignore").read())
    out = {"id": target["id"], "pandas": pd.__version__, "tests": [os.path.relpath(t, site) for t in tests], "calls": []}
    if not tests:
        out["status"] = "no_tests"; json.dump(out, open(OUT, "w")); return
    mod, owner, name, raw, notes = resolve()
    if FIX:
        raw, cnt = apply_fix(mod, owner, name, raw)
        out["fix_rewrites"] = cnt
        out["fix_diff"] = FIX_DIFF[0]
    fn = unwrap(raw)
    setattr(owner if owner is not None else mod, name, record)
    import pytest
    class _Seed:   # each test starts from the same random state on both versions (tests that draw random data)
        @pytest.hookimpl(tryfirst=True)
        def pytest_runtest_setup(self, item):
            import random as _random
            np.random.seed(0)
            _random.seed(0)
    out["pytest_exit"] = int(pytest.main(["-q", "-p", "no:cacheprovider", "-W", "ignore"] + tests, plugins=[_Seed()]))
    out["status"] = "ran"
    json.dump(out, open(OUT, "w"), default=str)


# ================================================================== host side: two environments, four runs
def _side(python_exe: str, tgt: dict, fix: bool, workdir: str, tag: str, tests: bool = False) -> dict:
    import subprocess
    from pathlib import Path
    tf = os.path.join(workdir, "target.json")
    json.dump(tgt, open(tf, "w"))
    of = os.path.join(workdir, f"{tag}.json")
    if os.path.exists(of):
        os.remove(of)
    src_root = str(Path(__file__).resolve().parents[1])
    env = dict(os.environ, MPLBACKEND="Agg", PYTHONHASHSEED="0",
               PYTHONPATH=src_root + os.pathsep + os.environ.get("PYTHONPATH", ""))
    try:
        p = subprocess.run([python_exe, "-m", "fixwitness.autoinput"] + (["--tests"] if tests else []) + [tf, of]
                           + (["--fix"] if fix else []),
                           capture_output=True, text=True, timeout=900, env=env, cwd=workdir)
    except subprocess.TimeoutExpired:
        return {"status": "not_run", "reason": "timed out after 900 s"}
    if not os.path.exists(of):
        return {"status": "not_run", "reason": "worker died: " + (p.stderr or "")[-300:]}
    return json.load(open(of))


def _order_only(a, b) -> bool:
    """Same rows, different order (small frames: compare sorted rows; large ones: their digests)."""
    if not (isinstance(a, dict) and isinstance(b, dict)) or a.get("cols") != b.get("cols"):
        return False
    if "sorted" in a and "sorted" in b:
        return a["sorted"] == b["sorted"] and a.get("n") == b.get("n")
    if "rows" in a and "rows" in b:
        enc = lambda rows: sorted(json.dumps(r, default=str) for r in rows)
        return enc(a["rows"]) == enc(b["rows"])
    return False


def compare_sides(o: dict, n: dict, stack: str = "pandas") -> dict:
    """Variant-by-variant comparison of two worker results (same inputs on both versions)."""
    if o.get("status") != "ran" or n.get("status") != "ran":
        return {"verdict": "error", "detail": "could not run: " + str(o.get("reason") or n.get("reason"))[:300]}
    differ, one_side, both_err, unstable, order_only, dtype_only, mismatch = [], [], [], [], [], [], []
    for i, (vo, vn) in enumerate(zip(o["variants"], n["variants"])):
        if sorted(vo.get("learned_columns") or []) != sorted(vn.get("learned_columns") or []):
            mismatch.append(i)   # each version learned other columns from its own errors: not the same input
            continue
        if vo["status"] == vn["status"] == "ok":
            if vn.get("unstable") and not vo.get("unstable") and stack == "polars" and _order_only(vo["out"], vn["out"]):
                differ.append(i); order_only.append(i)   # stable order before, order that varies run to run after
            elif vo.get("unstable") or vn.get("unstable"):
                unstable.append(i)
            elif vo["out"] != vn["out"]:
                differ.append(i)
                if stack == "polars" and _order_only(vo["out"], vn["out"]):
                    order_only.append(i)
            elif stack != "pandas" and vo.get("dtypes") != vn.get("dtypes"):
                dtype_only.append(i)   # same values, different result type (NumPy 2 promotion, Polars 2 supertypes)
        elif (vo["status"] == "ok") != (vn["status"] == "ok"):
            one_side.append((i, vo.get("error") or vn.get("error")))
        else:
            both_err.append(vo.get("error"))
    ran = len(o["variants"]) - len(both_err) - len(one_side) - len(unstable) - len(mismatch)
    return {"differ": differ, "one_side": one_side, "both_err": both_err, "ran_both": ran,
            "unstable": unstable, "order_only": order_only, "dtype_only": dtype_only, "input_mismatch": mismatch,
            "total": len(o["variants"])}


def run_auto(stack: str, target: str, before: str, after: str, package: str, python: str | None = None,
             with_both: str = "", keep_dir: str | None = None) -> dict:
    """`fixwitness upgrade pandas MODULE:FUNC --auto --package PKG==V`: automatic inputs on an installed function."""
    from fixwitness.equiv.versiondiff import ensure_env, VersionDiffError
    if ":" not in target:
        return {"verdict": "error", "detail": "give MODULE:FUNCTION, e.g. pecos.utils:datetime_to_epochtime"}
    mod, fn = target.split(":", 1)
    tgt = {"id": fn, "mod": mod, "fn": fn, "stack": stack}
    extra = with_both.split() if with_both else []
    needs = ("openpyxl", "pytest") + (("pandas==2.3.3", "pyarrow") if stack == "polars" else ("pandas==2.3.3",) if stack == "numpy" else ())
    for need in needs:   # generated inputs are built with pandas (and handed over through pyarrow for Polars)   # generated .xlsx inputs; running the package's own tests
        if not any(re.split(r"[=<>!~ ]", x)[0] == re.split(r"[=<>!~ ]", need)[0] for x in extra):
            extra.append(need)
    py = f"python={python} " if python else ""
    sides, skipped_all = {}, {}
    for tag, ver in (("before", before), ("after", after)):
        spec = f"{py}{stack}=={ver} {package} {' '.join(extra)}".strip()
        try:
            sides[tag] = ensure_env(spec, override=[f"{stack}=={ver}", *extra])
        except VersionDiffError as exc:
            try:   # a dependency that cannot install here (Windows-only, no wheel): install the rest, record what was left out
                sides[tag], skipped = _lenient_env(f"{py}{stack}=={ver} {' '.join(extra)}".strip(), package,
                                                   [f"{stack}=={ver}", *extra])
                skipped_all[tag] = skipped
            except Exception as exc2:
                return {"verdict": "error", "detail": f"{exc}"[:400] + f" | lenient install also failed: {exc2}"[:200],
                        "from": before, "to": after, "path": target}
    work = keep_dir or tempfile.mkdtemp(prefix="fixwitness-auto-")
    os.makedirs(work, exist_ok=True)
    rec0 = {"format": "fixwitness.upgrade/1", "kind": stack, "mode": "auto", "path": target, "package": package,
            "from": before, "to": after}
    # 1. the package's own tests, where it ships tests that use the function
    ot, nt = _side(sides["before"], tgt, False, work, "before.tests", True), _side(sides["after"], tgt, False, work, "after.tests", True)
    if ot.get("status") == nt.get("status") == "ran" and ot.get("calls"):
        diff = [i for i, (a, b) in enumerate(zip(ot["calls"], nt["calls"])) if a != b]
        if diff:
            i = diff[0]
            nf = _side(sides["after"], tgt, True, work, "after_fixed.tests", True)
            ok = nf.get("status") == "ran" and len(nf.get("calls", [])) > i and nf["calls"][i] == ot["calls"][i]
            rec0.update(verdict="fail", inputs=f"the package's own tests ({', '.join(ot['tests'])}); every call also "
                        "repeated after a text round trip", inputs_compared=min(len(ot["calls"]), len(nt["calls"])),
                        inputs_differ=len(diff), proven=bool(ok),
                        counterexample={"input": f"own-test call {i // 2 + 1}" + (" after a text round trip" if i % 2 else ""),
                                        "before": _short(ot["calls"][i]), "after": _short(nt["calls"][i])},
                        fix={"rewrites": nf.get("fix_rewrites"), "fixed_after_equals_before": ok, "diff": nf.get("fix_diff")},
                        detail="the upgrade changes the output on the package's own test calls" + (
                            "; the generic rewrite gives back the old output" if ok else ""))
            return rec0
    # 2. inputs generated from the function's own code
    o = _side(sides["before"], tgt, False, work, "before")
    n = _side(sides["after"], tgt, False, work, "after")
    rec = {"format": "fixwitness.upgrade/1", "kind": stack, "mode": "auto", "path": target, "package": package,
           "from": before, "to": after, "inputs": "generated from the function's own code (no hand-written input)"}
    c = compare_sides(o, n, stack)
    rec["read_from_code"] = n.get("read_from_code") or o.get("read_from_code")
    rec["notes"] = (n.get("notes") or o.get("notes") or []) + (
        [f"dependencies left out (could not install here): {sorted(set(sum(skipped_all.values(), [])))}"] if skipped_all else [])
    if "verdict" in c:
        rec.update(c)
        return rec
    rec["inputs_compared"] = c["ran_both"]
    rec["inputs_total"] = c["total"]
    risky = n.get("risky_lines") or o.get("risky_lines") or []
    rec["risky_lines"] = risky
    if c["differ"]:
        real = [d for d in c["differ"] if d not in c["order_only"]]
        i = (real or c["differ"])[0]
        nf = _side(sides["after"], tgt, True, work, "after_fixed")
        of_ = _side(sides["before"], tgt, True, work, "before_fixed")
        ok_new = nf.get("status") == "ran" and nf["variants"][i]["status"] == "ok" and nf["variants"][i]["out"] == o["variants"][i]["out"]
        ok_old = of_.get("status") == "ran" and of_["variants"][i]["status"] == "ok" and of_["variants"][i]["out"] == o["variants"][i]["out"]
        rec.update(verdict="fail", inputs_differ=len(c["differ"]),
                   counterexample={"input": o["variants"][i].get("described"), "before": _short(o["variants"][i]["out"]),
                                   "after": _short(n["variants"][i]["out"])},
                   fix={"rewrites": nf.get("fix_rewrites"), "fixed_after_equals_before": ok_new,
                        "fixed_before_unchanged": ok_old, "diff": nf.get("fix_diff")},
                   proven=bool(ok_new),
                   detail=("the upgrade changes the output; the generic rewrite gives back the old output on the new "
                           "version" if ok_new else "the upgrade changes the output; the generic rewrite does not explain it"
                           if stack != "numpy" else "the upgrade changes the output (no generic rewrite for NumPy yet)"))
        if not real:
            rec["order_only"] = True
            rec["detail"] = ("the same rows come back in a different order (" + rec["detail"] + "); this matters only "
                             "if callers rely on row order")
        return rec
    if c["one_side"]:
        rec.update(verdict="unverified", detail=f"{len(c['one_side'])} input(s) crash on one version only (loud, not "
                   f"silent): {str(c['one_side'][0][1])[:200]}")
        return rec
    if c["unstable"]:
        rec["inputs_unstable"] = len(c["unstable"])
    if c.get("dtype_only"):
        i = c["dtype_only"][0]
        rec.update(verdict="unverified", detail=f"same values, but the result type changes on {len(c['dtype_only'])} "
                   f"input(s): {o['variants'][i].get('dtypes')} -> {n['variants'][i].get('dtypes')}")
        return rec
    if c["ran_both"] == 0 and c.get("input_mismatch") and not c["differ"]:
        rec.update(verdict="unverified", detail="the two versions failed on different column names and so got different "
                   f"inputs on {len(c['input_mismatch'])} input(s); no like-for-like comparison, not vouched for")
        return rec
    if c["ran_both"] == 0 and c["unstable"]:
        rec.update(verdict="unverified", detail="the output changes from one run to the next on the same version "
                   "(randomness, clock or ids the code does not let us seed), so versions cannot be compared")
        return rec
    if c["ran_both"] == 0:
        rec.update(verdict="error", detail="every generated input fails on both versions: " + str(c["both_err"][0])[:300])
        return rec
    if risky:
        # never PASS over code that holds a pattern a pandas upgrade is known to change
        what = {"pandas": "pandas upgrades change (in-place edit through a column, chained assignment, datetime to "
                          "int64, a branch on dtype == object)",
                "polars": "the Polars 2 upgrade changes (explode, row order after joins or unpivot, pl.datetime names, "
                          "is_in, CSV reading, UInt64, hashes, SQL)",
                "numpy": "the NumPy 2 upgrade changes (arithmetic on small integer or float32 types, repr of numbers)"}
        rec.update(verdict="unverified", detail=f"no generated input showed a difference, but line(s) {risky} hold a "
                   f"pattern {what.get(stack, what['pandas'])}; not vouched for")
        return rec
    rec.update(verdict="pass", detail=f"no difference on {c['ran_both']} generated inputs")
    return rec


def _lenient_env(base_spec: str, package: str, override: list) -> tuple:
    """Base environment from ensure_env, then the package without its dependencies, then each dependency on its own;
    the ones that cannot install here are left out and reported (a call that needs them then fails loudly)."""
    import hashlib, shutil, subprocess
    from fixwitness.equiv.versiondiff import ensure_env, _env_root
    base = ensure_env(base_spec, override=override)
    key = hashlib.sha256(f"lenient {base_spec} {package} {sorted(override)}".encode()).hexdigest()[:16]
    env = _env_root() / f"lenient-{key}"
    exe = env / "bin" / "python"
    if (env / ".ok").exists():
        return str(exe), json.loads((env / ".ok").read_text())
    uv = shutil.which("uv")
    if not uv:
        raise RuntimeError("needs uv")
    if env.exists():
        shutil.rmtree(env)
    py = subprocess.run([base, "-c", "import sys;print(sys.version.split()[0])"], capture_output=True, text=True).stdout.strip()
    subprocess.run([uv, "venv", "-q", "--python", py, str(env)], check=True, capture_output=True)
    ovf = env / "overrides.txt"
    ovf.write_text("\n".join(override) + "\n")
    pip = [uv, "pip", "install", "-q", "--python", str(exe), "--override", str(ovf)]
    subprocess.run(pip + override, check=True, capture_output=True)
    subprocess.run(pip + ["--no-deps", package], check=True, capture_output=True, text=True)
    name = re.split(r"[=<>!~ \[]", package)[0]
    reqs = json.loads(subprocess.run([str(exe), "-c", "import importlib.metadata as m,json,sys;"
                                      f"print(json.dumps(m.requires({name!r}) or []))"],
                                     capture_output=True, text=True, check=True).stdout)
    skipped = []
    for r in reqs:
        if "extra ==" in r:
            continue
        if subprocess.run(pip + [r], capture_output=True).returncode != 0:
            skipped.append(re.split(r"[=<>!~ ;\[]", r)[0])
    (env / ".ok").write_text(json.dumps(skipped))
    return str(exe), skipped


def _short(v, n=600):
    t = json.dumps(v, default=str)
    return t if len(t) <= n else t[:n] + " ..."


if __name__ == "__main__":
    if sys.argv[1:2] == ["--tests"]:
        tests_main(sys.argv[2:])
    else:
        main()
