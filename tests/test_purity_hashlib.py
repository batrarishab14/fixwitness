from fixwitness.equiv.repro import check_purity


def test_picking_a_hash_by_name_is_pure():
    assert check_purity("import hashlib\ndef f(name, x):\n    return getattr(hashlib, name)(x).hexdigest()\n", "f") is None


def test_getattr_on_other_modules_is_still_refused():
    assert check_purity("import os\ndef f(name):\n    return getattr(os, name)()\n", "f")
    assert check_purity("import re\ndef f(name):\n    return getattr(re, name)\n", "f")
