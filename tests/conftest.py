"""pytest setup: make src/ importable so every test module collects on its own (unittest got this by accident
from test_browser_playground inserting it into sys.path)."""
import sys
from pathlib import Path

import pytest

SRC = str(Path(__file__).resolve().parent.parent / "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)


def pytest_configure(config):
    config.addinivalue_line("markers", "needs(*modules): skip when an optional package is not installed")


def pytest_runtest_setup(item):
    for mark in item.iter_markers("needs"):
        for module in mark.args:
            pytest.importorskip(module)
