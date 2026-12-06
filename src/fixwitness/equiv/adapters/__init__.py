"""Built-in adapters. Importing this package imports every module in it; each module registers its adapter.

To add a stack, drop a module here that calls `fixwitness.equiv.register(YourAdapter())`. A module whose
optional dependency is missing is skipped, not fatal.
"""
import importlib
import pkgutil

for _m in pkgutil.iter_modules(__path__):
    try:
        importlib.import_module(f"{__name__}.{_m.name}")
    except ImportError:
        pass
