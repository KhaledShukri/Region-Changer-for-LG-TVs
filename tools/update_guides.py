"""Writes the code table of both guides from app/regions.py, so the program and the guides always agree."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import regions as r  # noqa: E402

MARKS = {"en": {r.TESTED: "✔ Tested", r.REPORTED: "● Reported", r.LISTED: "▲ Listed"}, "ar": {r.TESTED: "✔ متجرب", r.REPORTED: "● اتبلّغ عنه", r.LISTED: "▲ من القايمة"}}
HEAD = {"en": "| Code | Region | Hardware group | Status |", "ar": "| الكود | المنطقة | مجموعة الهاردوير | الحالة |"}
for lang, name in (("en", "README.md"), ("ar", "README.ar.md")):
    rows = [f"| `{x.code}` | {x.ar if lang == 'ar' else x.en} | {r.decode(x.code)[2]} | {MARKS[lang][x.status]} |" for x in r.REGIONS]
    path = ROOT / name
    text = path.read_text(encoding="utf-8")
    table = "\n".join(["<!-- codes -->", HEAD[lang], "|---|---|---|---|", *rows, "<!-- /codes -->"])
    path.write_text(re.sub(r"<!-- codes -->.*?<!-- /codes -->", lambda _m: table, text, flags=re.S), encoding="utf-8", newline="\n")
