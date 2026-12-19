"""Split the untouched Gemini paste (ORIGINAL) into cases/<id>/{stg,int,mart}.sql + meta.json."""
import re, sys, json, hashlib
from pathlib import Path
here = Path(__file__).parent
text = (here / "ORIGINAL").read_text()
for m in re.finditer(r"=== FILE: (\S+) ===\n(.*?)\n=== END ===", text, re.S):
    p = here / "cases" / Path(m.group(1)).relative_to("lineage")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(m.group(2) + "\n")
print(len(list((here / "cases").glob("*/meta.json"))), "cases")
