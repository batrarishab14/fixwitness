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
        if len(node.ops) == 1 and isinstance(node.ops[0], (ast.Eq, ast.NotEq)) and "dtype" in ast.unparse(node.left) \
                and isinstance(node.comparators[0], ast.Constant) and node.comparators[0].value in ("object", "O"):
            self.count += 1
            node.ops = [ast.In() if isinstance(node.ops[0], ast.Eq) else ast.NotIn()]
            node.comparators = [ast.Tuple([ast.Constant("object"), ast.Constant("O"), ast.Constant("str")], ast.Load())]
        return node

    def visit_Call(self, node):
        self.generic_visit(node)
        f = node.func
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
    SELF_NESTED.clear(); PARAM_USES.clear()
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
        if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and isinstance(n.slice, ast.Constant) \
                and isinstance(n.slice.value, int):
            PARAM_USES.setdefault(n.value.id, set()).add("intsub")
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
    VSETS[:] = value_sets([fn] + HELPERS)
    KEYS_NAMED.clear(); KEYS_NAMED.update(keys)
    for x in module_strings([fn] + HELPERS):
        if x not in strs:
            strs.append(x)
    return dict(src=src, keys=sorted(keys), nums=nums, strs=strs, self_attrs=sorted(self_attrs), self_cmp=self_cmp,
                param_keys={k: sorted(v) for k, v in param_keys.items()},
                param_attrs={k: sorted(v) for k, v in param_attrs.items()})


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
DEPTH = [0]
FRAME_WORDS = ("df", "data", "frame", "dataframe", "table", "annotations", "waves", "sumstats", "obs")
ARRAY_ATTRS = {"dtype", "astype", "loc", "iloc", "to_numpy", "fillna", "isna", "notna", "dropna"}
TEXT_ATTRS = {"lower", "upper", "strip", "startswith", "endswith", "split", "replace", "format", "encode"}


def _neutral_call(*a, **k):
    return a[0] if a else None
ANNOT = {}
KEYS_NAMED = set()
VSETS = []
VALUE_SET = [None]
HELPERS = []
PATTERNS = ["40 regular rows", "40 regular rows, one outlier", "outlier, 2 empty cells, the code's own literals",
            "as 2, all values negated", "small values of both signs (other column kind)", "small values of both signs"]
FIX_DIFF = ['']
POS = [0]
LEARNED = []
STORE_ONLY = set()
PATH_WORDS = ("path", "file", "filename", "fname")


def value_for(pname, default, info, variant, rng, epoch, cols):
    l = pname.lower()
    keys = info["param_keys"].get(pname, [])
    attrs = info["param_attrs"].get(pname, [])
    if default is None:
        return None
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
    if akind is None and not named:
        if set(attrs) & DF_ATTRS and not keys:
            akind = "frame"
        elif set(attrs) & (SERIES_ATTRS | ARRAY_ATTRS):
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
    if akind == "anndata" or (akind is None and l.startswith("adata") and {"obs", "X", "obsm", "var", "uns"} & set(attrs)):
        try:
            import anndata
        except Exception:
            akind = "frame"
        else:   # single-cell data object: a numeric matrix with a generated cell table (obs) holding the code's keys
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
    for key, kind in (("AnnData", "anndata"), ("DataFrame", "frame"), ("Series", "series"), ("ndarray", "ndarray"), ("ArrayLike", "ndarray"),
                      ("DatetimeIndex", "index"), ("Index", "index")):
        if key in t:
            return kind
    head = t.split("[")[0].strip().lower()
    return {"str": "str", "int": "int", "float": "float", "bool": "bool", "list": "list", "sequence": "list",
            "iterable": "list", "tuple": "list", "dict": "dict", "mapping": "dict"}.get(head)


def make_self(info, variant, rng, epoch):
    obj = types.SimpleNamespace()
    cols = info["keys"]
    for a in info["self_attrs"]:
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
    return obj


def call_variant(fn, bound_self, info, variant, epoch, extra_cols):
    rng = np.random.default_rng(1000 + variant)
    sig = inspect.signature(fn)
    ANNOT.clear()
    ANNOT.update({p.name: p.annotation for p in sig.parameters.values() if p.annotation is not inspect.Parameter.empty})
    cols = sorted(set(info["keys"]) | set(extra_cols))
    args, kwargs = [], {}
    for p in sig.parameters.values():
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        if p.kind == p.KEYWORD_ONLY:
            kwargs[p.name] = value_for(p.name, p.default, info, variant, rng, epoch, cols)
            continue
        if p.name in ("self", "cls") and not args:
            args.append(bound_self if bound_self is not None else make_self(info, variant, rng, epoch))
            continue
        POS[0] = len(args) + 1
        args.append(value_for(p.name, p.default, info, variant, rng, epoch, cols))
    import random as _random
    np.random.seed(variant)          # same random draws on both versions: code that samples is compared fairly
    _random.seed(variant)
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*args, **kwargs)


# ------------------------------------------------------------------ canonical output (values only)
def canon(v, depth=0):
    if depth > 4:
        return repr(type(v).__name__)
    if v is None or v is pd.NaT:
        return None
    if isinstance(v, pd.DataFrame):
        return {"cols": [str(c) for c in v.columns], "index": [canon(i, depth + 1) for i in v.index],
                "rows": [[canon(x, depth + 1) for x in r] for r in v.itertuples(index=False)]}
    if isinstance(v, (pd.Series, pd.Index)):
        return [canon(x, depth + 1) for x in list(v)]
    if isinstance(v, np.ndarray):
        return [canon(x, depth + 1) for x in v.tolist()] if v.dtype.kind != "M" else [canon(pd.Timestamp(x)) for x in v]
    if isinstance(v, (list, tuple)):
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
    if isinstance(v, (int, str, bool)):
        return v
    try:
        if pd.isna(v):
            return None
    except Exception:
        pass
    d = getattr(v, "__dict__", None)
    if isinstance(d, dict):    # an object built by a constructor: its plain attributes
        return {k: canon(x, depth + 1) for k, x in d.items() if isinstance(x, (int, float, str, bool, pd.Timestamp))}
    return repr(type(v).__name__)


def dtypes(v):
    if isinstance(v, pd.DataFrame):
        return {str(c): str(t) for c, t in v.dtypes.items()}
    if isinstance(v, (pd.Series, pd.Index, np.ndarray)):
        return str(v.dtype)
    return type(v).__name__


def learn_columns(exc, have):
    msg = str(exc)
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
    bad = {"object", "int64", "float64", "columns", "index", "DataFrame"}
    return [n for n in dict.fromkeys(names) if n not in have and n not in bad and not n.startswith("dtype")][:30]


# ------------------------------------------------------------------ main
def main(argv=None):
    global target, OUT, FIX, np, pd
    argv = sys.argv[1:] if argv is None else argv
    target = json.load(open(argv[0])); OUT = argv[1]; FIX = "--fix" in argv
    warnings.simplefilter("ignore")
    logging.disable(50)
    import numpy as np
    import pandas as pd
    out = {"id": target["id"], "pandas": pd.__version__, "numpy": np.__version__, "fix": FIX, "variants": []}
    try:
        mod, owner, name, raw, notes = resolve()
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
    for variant, k, vs in plan:
        SELF_PICK[0] = k
        VALUE_SET[0] = VSETS[vs] if vs is not None else None
        extra = LEARNED
        extra.clear()
        rec = {"variant": variant, "self_pick": k, "described": PATTERNS[variant] + (f", self literal #{k}" if nlit > 1 else "")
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




def risky_lines(src: str) -> list:
    """Lines the generic fix would rewrite: places where a pandas upgrade is known to change results."""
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
    global target, OUT, FIX, np, pd, fn, owner, name, out
    import glob
    target = json.load(open(argv[0])); OUT = argv[1]; FIX = "--fix" in argv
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
    out["pytest_exit"] = int(pytest.main(["-q", "-p", "no:cacheprovider", "-W", "ignore"] + tests))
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


def compare_sides(o: dict, n: dict) -> dict:
    """Variant-by-variant comparison of two worker results (same inputs on both versions)."""
    if o.get("status") != "ran" or n.get("status") != "ran":
        return {"verdict": "error", "detail": "could not run: " + str(o.get("reason") or n.get("reason"))[:300]}
    differ, one_side, both_err, unstable = [], [], [], []
    for i, (vo, vn) in enumerate(zip(o["variants"], n["variants"])):
        if vo["status"] == vn["status"] == "ok":
            if vo.get("unstable") or vn.get("unstable"):
                unstable.append(i)
            elif vo["out"] != vn["out"]:
                differ.append(i)
        elif (vo["status"] == "ok") != (vn["status"] == "ok"):
            one_side.append((i, vo.get("error") or vn.get("error")))
        else:
            both_err.append(vo.get("error"))
    ran = len(o["variants"]) - len(both_err) - len(one_side) - len(unstable)
    return {"differ": differ, "one_side": one_side, "both_err": both_err, "ran_both": ran,
            "unstable": unstable, "total": len(o["variants"])}


def run_auto(stack: str, target: str, before: str, after: str, package: str, python: str | None = None,
             with_both: str = "", keep_dir: str | None = None) -> dict:
    """`fixwitness upgrade pandas MODULE:FUNC --auto --package PKG==V`: automatic inputs on an installed function."""
    from fixwitness.equiv.versiondiff import ensure_env, VersionDiffError
    if ":" not in target:
        return {"verdict": "error", "detail": "give MODULE:FUNCTION, e.g. pecos.utils:datetime_to_epochtime"}
    mod, fn = target.split(":", 1)
    tgt = {"id": fn, "mod": mod, "fn": fn}
    extra = with_both.split() if with_both else []
    for need in ("openpyxl", "pytest"):   # generated .xlsx inputs; running the package's own tests
        if not any(x.startswith(need) for x in extra):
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
    c = compare_sides(o, n)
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
        i = c["differ"][0]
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
                           "version" if ok_new else "the upgrade changes the output; the generic rewrite does not explain it"))
        return rec
    if c["one_side"]:
        rec.update(verdict="unverified", detail=f"{len(c['one_side'])} input(s) crash on one version only (loud, not "
                   f"silent): {str(c['one_side'][0][1])[:200]}")
        return rec
    if c["unstable"]:
        rec["inputs_unstable"] = len(c["unstable"])
    if c["ran_both"] == 0 and c["unstable"]:
        rec.update(verdict="unverified", detail="the output changes from one run to the next on the same version "
                   "(randomness, clock or ids the code does not let us seed), so versions cannot be compared")
        return rec
    if c["ran_both"] == 0:
        rec.update(verdict="error", detail="every generated input fails on both versions: " + str(c["both_err"][0])[:300])
        return rec
    if risky:
        # never PASS over code that holds a pattern a pandas upgrade is known to change
        rec.update(verdict="unverified", detail=f"no generated input showed a difference, but line(s) {risky} hold a "
                   "pattern pandas upgrades change (in-place edit through a column, chained assignment, datetime to "
                   "int64, a branch on dtype == object); not vouched for")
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
