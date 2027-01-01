from fixwitness.equiv.repro import check_purity


def test_picking_a_hash_by_name_is_pure():
    assert check_purity("import hashlib\ndef f(name, x):\n    return getattr(hashlib, name)(x).hexdigest()\n", "f") is None


def test_getattr_on_other_modules_is_still_refused():
    assert check_purity("import os\ndef f(name):\n    return getattr(os, name)()\n", "f")
    assert check_purity("import re\ndef f(name):\n    return getattr(re, name)\n", "f")


def test_an_unused_dynamic_import_helper_does_not_refuse_the_module():
    source = "import importlib\ndef load(n):\n    return importlib.import_module(n)\ndef f(x):\n    return x + 1\n"
    assert check_purity(source, "f") is None


def test_a_function_that_imports_by_name_is_refused():
    for body in ("import importlib\ndef f(n):\n    return importlib.import_module(n)\n",
                 "from importlib import import_module\ndef f(n):\n    return import_module(n).getcwd()\n",
                 "import importlib\ndef load(n):\n    return importlib.import_module(n)\ndef f(n):\n    return load(n)\n"):
        assert check_purity(body, "f")


def test_a_helper_that_only_loads_literal_pure_modules_is_pure():
    helper = "import importlib\ndef opt(n):\n    return importlib.import_module(n)\n"
    assert check_purity(helper + "def f(x):\n    return opt('dask.dataframe'), x\n", "f") is None
    for body in ("def f(x):\n    return opt('os')\n", "def f(x):\n    return opt(x)\n",
                 "def f(x):\n    return opt('pandas'), list(map(opt, x))\n"):
        assert check_purity(helper + body, "f"), body
