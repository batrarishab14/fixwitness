"""An argument that is an object of one of the checked code's own classes: build it from its annotations.

A built object holds one of a few sets of made-up values. Calls with it can show that the two versions differ. They
cannot show that they are the same, so a check that found no difference with one is answered as unverified.
"""
from __future__ import annotations

import collections.abc
import enum
import inspect
import types
import typing

from . import namespaces

PICKS = 6        # sets of values tried
_MAX_DEPTH = 2   # an object that takes an object that takes an object
_VALUES = {int: [2, 0, 1, 3, -1], float: [0.5, 0.0, 1.5, -1.0], str: ["a", "b", "", "A b"], bool: [True, False],
           bytes: [b"a", b""]}


class Pick(int):
    """Which set of values to build with: an argument variant (callargs)."""


_CHOSEN: dict = {}   # (what, which set) -> the name picked first, so that the other version gets the same one


def reset() -> None:
    _CHOSEN.clear()


def _named(what: str, pick: int, names: list) -> str:
    """The same choice for both versions, also when one of them lists its choices differently."""
    got = _CHOSEN.get((what, pick))
    if got not in names:
        got = _CHOSEN[(what, pick)] = names[pick % len(names)]
    return got


def _optional(tp) -> tuple:
    """(the type without None, whether None is allowed)."""
    if typing.get_origin(tp) in (typing.Union, types.UnionType):
        rest = [a for a in typing.get_args(tp) if a is not type(None)]
        if len(rest) == 1:
            return rest[0], len(rest) < len(typing.get_args(tp))
    return tp, False


def _hints(obj) -> dict:
    try:
        return typing.get_type_hints(obj)
    except Exception:   # a name that only type checkers import, say
        return {}


def _own(tp) -> bool:
    return inspect.isclass(tp) and namespaces._checked_module(getattr(tp, "__module__", None)) \
        and not issubclass(tp, BaseException)


def own_class_of(fn, name: str) -> type | None:
    """The checked code's class that parameter `name` of `fn` is annotated with (also as `X | None`), else None."""
    tp = _hints(fn).get(name)
    if tp is None:
        parameter = inspect.signature(fn).parameters.get(name)
        tp = parameter.annotation if parameter is not None else None
    tp = _optional(tp)[0]
    return tp if _own(tp) else None


def _value(tp, pick: int, depth: int):
    tp = _optional(tp)[0]   # a value is always passed: None is what leaving a setting out already tries
    if tp in _VALUES:   # fixed pools: values read out of one version's code would differ between the two
        return _VALUES[tp][pick % len(_VALUES[tp])]
    origin, args = typing.get_origin(tp), typing.get_args(tp)
    if origin is typing.Literal:
        names = {repr(a): a for a in args}
        return names[_named("Literal", pick, list(names))]
    container = origin or tp
    if container in (list, set, frozenset, tuple, collections.abc.Sequence, collections.abc.Iterable):
        inner = args[0] if args else str
        items = [_value(inner, pick + k, depth) for k in range(2 if pick % 2 == 0 else 1)]
        return items if container in (list, collections.abc.Sequence, collections.abc.Iterable) else container(items)
    if container in (dict, collections.abc.Mapping):
        return {}
    if _own(tp) and depth < _MAX_DEPTH:
        return build(tp, pick, depth + 1)
    raise TypeError(f"no value for {tp!r}")


def arguments(cls, pick: int = 0, depth: int = 0) -> tuple[list, dict]:
    """(positional, keyword) arguments to construct `cls` with: the required ones only, so that a setting one version
    adds keeps its default. Raises when a required one has no known type."""
    hints = {**_hints(cls), **_hints(getattr(cls, "__init__", None))}
    args, kwargs = [], {}
    for p in inspect.signature(cls).parameters.values():
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD) or p.default is not p.empty:
            continue
        value = _value(hints.get(p.name, p.annotation), pick, depth)
        if p.kind is p.POSITIONAL_ONLY:
            args.append(value)
        else:
            kwargs[p.name] = value
    return args, kwargs


def build(cls, pick: int = 0, depth: int = 0):
    """An object of `cls` holding the `pick`th set of values."""
    if issubclass(cls, enum.Enum):
        return cls[_named(cls.__name__, pick, [m.name for m in cls])]
    args, kwargs = arguments(cls, pick, depth)
    return cls(*args, **kwargs)


def buildable(fn, name: str) -> type | None:
    """The class of parameter `name` when an object of it can be built here, else None. A table or column of the
    code's own is not one: it holds the generated data."""
    cls = own_class_of(fn, name)
    if cls is None or any(base.__module__.split(".")[0] in ("pandas", "polars") for base in cls.__mro__):
        return None
    try:
        build(cls)
    except Exception:
        return None
    return cls
