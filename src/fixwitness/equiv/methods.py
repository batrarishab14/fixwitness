"""`file.py:Class.method` for scikit-learn style classes: build the class, fit it on the input, call the method."""

from __future__ import annotations

import inspect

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
    if needed:
        raise ValueError(f"{cls_name}() needs {', '.join(needed)}: write a function that builds it and calls {method}, "
                         "or use --from-tests")
    kwargs = {"random_state": 0} if "random_state" in params else {}
    fit = getattr(cls, "fit", None) if method not in ("fit", "fit_transform") else None
    takes_y = False
    if fit is not None or method in ("fit", "fit_transform"):
        y = inspect.signature(fit or getattr(cls, method)).parameters.get("y")
        takes_y = y is not None and y.default is y.empty

    def call(df):
        obj = cls(**kwargs)
        args = []
        if takes_y:
            import pandas as pd
            args = [pd.Series([i % 3 for i in range(len(df))], index=df.index, dtype="int64")]
        if fit is not None:
            obj.fit(df.copy(), *args)
            return getattr(obj, method)(df)
        return getattr(obj, method)(df, *args)

    built = f"{cls_name}({', '.join(f'{k}={v!r}' for k, v in kwargs.items())})"
    call.__name__ = method
    call.__module__ = mod.__name__
    call.__fw_schema__ = dict(DEFAULT_SCHEMA)
    call.__fw_note__ = (f"built {built}" + (", fitted it on each input" if fit is not None else "") +
                        (" with a generated target (0, 1, 2)" if takes_y else "") + f", then called {method}")
    return call
