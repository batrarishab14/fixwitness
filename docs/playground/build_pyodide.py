"""Write fixwitness-py.zip, the Python that pyodide.html runs in the browser.

    python3 docs/playground/build_pyodide.py

The zip holds src/fixwitness as it is in this checkout, plus fw_browser.py (the in-browser runner).
Re-run it after changing the package so the browser playground runs the current code. The zip is
reproducible: the same sources give the same bytes.
"""
import zipfile
from pathlib import Path

here = Path(__file__).resolve().parent
src = here.parent.parent / "src" / "fixwitness"
files = sorted(p for p in src.rglob("*")
               if p.is_file() and "__pycache__" not in p.parts and p.suffix not in (".pyc", ".pyo"))
out = here / "fixwitness-py.zip"
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
    for p in files + [here / "fw_browser.py"]:
        name = p.name if p.parent == here else "fixwitness/" + p.relative_to(src).as_posix()
        info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        info.external_attr = 0o644 << 16
        zf.writestr(info, p.read_bytes())
print(f"wrote {out.relative_to(here.parent.parent)}: {len(files) + 1} files, {out.stat().st_size} bytes")
