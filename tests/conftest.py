"""pytest setup: make src/ importable so every test module collects on its own (unittest got this by accident
from test_browser_playground inserting it into sys.path)."""
import sys
from pathlib import Path

SRC = str(Path(__file__).resolve().parent.parent / "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)
