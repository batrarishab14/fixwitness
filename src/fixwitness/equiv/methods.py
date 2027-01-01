"""`file.py:Class.method` for scikit-learn style classes: build the class, fit it on the input, call the method."""

from __future__ import annotations

import inspect

from . import objects

# columns given to a method that names none itself (it takes whatever frame it is fitted on)
DEFAULT_SCHEMA = {"a": "float", "b": "int", "c": "float", "d": "str"}


def method_target(mod, name: str):
    """A one-frame function running `Class.method`, with what it chose in `__fw_note__`."""
    cls_name, method = name.split(".", 1)
    cls = getattr(mod, cls_name)
    if not inspect.isclass(cls):
        raise ValueError(f"{cls_name} is not a class")
    raw = inspect.getattr_static(cls, method)
    if isinstance(raw, (staticmethod, classmethod)):
        return getattr(cls, method)
    params = inspect.signature(cls).parameters
    needed = [p.name for p in params.values()
              if p.default is p.empty and p.kind not in (p.VAR_POSITIONAL, p.VAR_KEYWORD)]
    positional, made = [], {}
    if needed:
        try:
            positional, made = objects.arguments(cls)
        except Exception:
            raise ValueError(f"{cls_name}() needs {', '.join(needed)}: write a function that builds it and calls {method}, "
                             "or use --from-tests") from None
        if positional:
            raise ValueError(f"{cls_name}() takes positional arguments only: write a function that builds it")
    kwargs = {**made, **({"random_state": 0} if "random_state" in params else {})}
    fit = getattr(cls, "fit", None) if method not in ("fit", "fit_transform") else None
    takes_y = False
    if fit is not None or method in ("fit", "fit_transform"):
        y = inspect.signature(fit or getattr(cls, method)).parameters.get("y")
        takes_y = y is not None and y.default is y.empty

    one_column = any("SingleColumn" in base.__name__ for base in cls.__mro__[1:])

    series_args = _series_method_args(getattr(cls, method))

    def call(df):
        if series_args is not None:
            return {(kind, *extra): _attempt(column, extra)
                    for kind, column in _columns(df).items() for extra in series_args}
        if one_column:
            return {kind: _attempt(column) for kind, column in _columns(df).items()}
        obj = cls(**kwargs)
        args = []
        if takes_y:
            import pandas as pd
            args = [pd.Series([i % 3 for i in range(len(df))], index=df.index, dtype="int64")]
        if fit is not None:
            try:
                obj.fit(df.copy(), *args)
            except ValueError as exc:
                if args or "target" not in str(exc):   # a supervised class whose y has a default still needs one
                    raise
                import pandas as pd
                obj.fit(df.copy(), pd.Series([i % 3 for i in range(len(df))], index=df.index, dtype="int64"))
            drop = call.__fw_drop__
            if drop is not None:   # the method is given less than it was fitted on
                return getattr(obj, method)(df.drop(columns=df.columns[drop]))
            return getattr(obj, method)(df)
        return getattr(obj, method)(df, *args)

    def _attempt(column, extra=()):
        try:
            return getattr(cls(**kwargs), method)(column, *extra)
        except Exception as exc:
            return f"raises {type(exc).__name__}"

    built = f"{cls_name}({', '.join(f'{k}={v!r}' for k, v in kwargs.items())})"
    call.__fw_drop__ = None
    call.__fw_built__ = f"self ({cls_name})" if needed else None
    call.__fw_can_drop__ = fit is not None and not one_column and series_args is None
    call.__fw_lines__ = inspect.unwrap(getattr(cls, method))   # whose changed lines a PASS must have run
    call.__name__ = method
    call.__module__ = mod.__name__
    call.__fw_schema__ = dict(DEFAULT_SCHEMA)
    if one_column or series_args is not None:
        call.__fw_note__ = f"built {built}, gave {method} text, date objects and numbers one column at a time"
    else:
        call.__fw_note__ = (f"built {built}" + (", fitted it on each input" if fit is not None else "")
                            + (" with a generated target (0, 1, 2)" if takes_y else "") + f", then called {method}")
    return call


def _series_method_args(func) -> list[tuple] | None:
    """For a method whose first parameter is annotated as a Series, the values tried for its other required
    parameters. None for any other method, or when a required parameter is not a number or a flag."""
    import itertools
    params = list(inspect.signature(func).parameters.values())[1:]
    if not params or not str(params[0].annotation).rstrip("'>]").endswith("Series"):
        return None
    tried = {"float": (0.5, 2.0, 0.0), "int": (1, 2), "bool": (True, False)}
    values = []
    for p in params[1:]:
        if p.default is not p.empty or p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        name = getattr(p.annotation, "__name__", str(p.annotation))
        if name not in tried or p.kind is p.KEYWORD_ONLY:
            return None
        values.append(tried[name])
    return list(itertools.product(*values))


def _columns(df) -> dict:
    """The single columns a one-column transformer is given: text, `datetime.date` objects (which pandas keeps as
    `object`), and numbers. The dates are made from the int column, so they follow the generated values."""
    import datetime

    import pandas as pd
    days = [None if pd.isna(v) else datetime.date(2020, 1, 1) + datetime.timedelta(days=int(v) % 800) for v in df["b"]]
    numbers = df["a"].rename("col")
    return {"text": df["d"].rename("col"), "dates": pd.Series(days, index=df.index, dtype=object, name="col"),
            "numbers": numbers,
            # rows left after filtering keep their own labels, which are not 0, 1, 2
            "labelled numbers": numbers.set_axis(range(10, 10 + 2 * len(numbers), 2))}
