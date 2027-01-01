"""Both versions live in one process, and a library keeps one set of names on its classes.

`@pl.api.register_dataframe_namespace("x")`, a pandas accessor or a method patched onto `DataFrame` belongs to the
class, not to the module that added it. Loading the second version therefore replaces what the first one added: both
then run the new code and agree, whatever the edit did. Some libraries refuse the second registration instead, and
the version does not load at all.

So each side's additions are taken off again before the other side loads, and put back while that side runs. Only what
comes from the checked code is moved. What an installed package adds stays: it is imported once and would not come back.
"""
from __future__ import annotations

import contextlib
import importlib
import inspect
import sys
from pathlib import Path

from . import repoload

_SHARED = {
    "pandas": (("pandas", ("DataFrame", "Series", "Index")),
               ("pandas.core.groupby.generic", ("DataFrameGroupBy", "SeriesGroupBy"))),
    "polars": (("polars", ("DataFrame", "Series", "Expr", "LazyFrame")),
               ("polars.dataframe.group_by", ("GroupBy",)),
               ("polars.lazyframe.group_by", ("LazyGroupBy",))),
}
_MISSING = object()
_original: dict = {}   # (class, name) -> what the class held before any checked code changed it


def _classes() -> list:
    out = []
    for groups in _SHARED.values():
        for module_name, names in groups:
            module = sys.modules.get(module_name)
            for name in names if module is not None else ():
                cls = getattr(module, name, None)
                if isinstance(cls, type):
                    out.append(cls)
    return out


def _checked_module(name) -> bool:
    """Loaded from the file under check or from its repository, not from an installed package."""
    if not isinstance(name, str):
        return False
    if name.startswith("fw_"):
        return True
    file = getattr(sys.modules.get(name), "__file__", None)
    if not file:
        return False
    path = Path(file).resolve()
    return "site-packages" not in path.parts and any(root in path.parents for root in repoload._ROOTS)


def _from_checked_code(value) -> bool:
    # a pandas accessor keeps its class in `_accessor`, a Polars namespace in `_ns`, a property its function in `fget`
    for owner in (value, *(getattr(value, attr, None) for attr in ("_accessor", "_ns", "fget", "__func__", "func"))):
        if owner is None or isinstance(owner, str):
            continue
        if _checked_module(getattr(owner, "__module__", None)):
            return True
        if inspect.isclass(owner):   # pandas_flavor wraps the function in a class of its own
            if any(inspect.isfunction(f) and _checked_module(f.__module__) for f in vars(owner).values()):
                return True
    return False


def use(view: dict) -> None:
    """Give the shared classes the names of one side (`{}`: of neither)."""
    for key, original in _original.items():
        cls, name = key
        value = view.get(key, original)
        if value is _MISSING:
            if name in cls.__dict__:
                delattr(cls, name)
        elif cls.__dict__.get(name, _MISSING) is not value:
            setattr(cls, name, value)


@contextlib.contextmanager
def loading(library: str):
    """Load one side inside this. The yielded dict is filled with what that side added to the library's classes."""
    for module_name, _ in _SHARED.get(library, ()):
        with contextlib.suppress(ImportError):
            importlib.import_module(module_name)
    use({})
    was = {cls: dict(cls.__dict__) for cls in _classes()}
    view: dict = {}
    try:
        yield view
    finally:
        for cls in _classes():
            before = was.get(cls, {})
            for name, value in list(cls.__dict__.items()):
                old = before.get(name, _MISSING)
                if value is not old and _from_checked_code(value):
                    _original.setdefault((cls, name), old)
                    view[(cls, name)] = value
        use({})
