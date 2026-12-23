"""The list of codes, the sentences, and the tables in the guides."""
import re
import string
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import regions, texts  # noqa: E402


class RegionTest(unittest.TestCase):
    def test_codes(self):
        self.assertEqual(len(regions.BY_CODE), len(regions.REGIONS))
        self.assertEqual(regions.decode(4971), (107, "JA", "AJ JA IL"))
        self.assertEqual(regions.decode(22282), (10, "US", "US"))
        for region in regions.REGIONS:
            self.assertTrue(regions.valid(region.code), region)
            self.assertEqual(regions.encode(*regions.decode(region.code)), region.code)
        for bad in (0, -1, 65536, "4971", None, 30 << 7 | 5, 9 << 12 | 5):
            self.assertFalse(regions.valid(bad), bad)

    def test_script_knows_the_same_groups(self):
        script = (ROOT / "change_region.sh").read_text(encoding="utf-8")
        for name, values in (("LC", regions.GROUPS), ("HW", regions.HARDWARE)):
            self.assertEqual(re.findall(r'"([^"]+)"', re.search(rf"var {name}=\[(.*?)\];", script)[1]), values)
        self.assertEqual(set(regions.GROUP_NAMES), set(regions.GROUPS))

    def test_every_sentence_in_both_languages(self):
        fields = lambda text: sorted(f for _a, f, _b, _c in string.Formatter().parse(text) if f)
        for key, (english, arabic) in texts.TEXTS.items():
            self.assertEqual(fields(english), fields(arabic), key)
            self.assertTrue(english and arabic, key)

    def test_problems(self):
        keys = set()
        for file in (ROOT / "app").glob("*.py"):
            for call in re.findall(r"TVError\(([^\n]*)", file.read_text(encoding="utf-8")):
                keys |= {k for k in re.findall(r'"([a-z_]+)"', call.split(", ")[0])}
        keys -= {"status", "login", "key"}
        self.assertGreater(len(keys), 25)
        self.assertEqual({k for k in keys if k not in texts.PROBLEMS}, set())
        self.assertLessEqual(texts.NOTICES, set(texts.PROBLEMS))
        for key, parts in texts.PROBLEMS.items():
            self.assertTrue(len(parts) == 4 and all(parts), key)
            self.assertEqual([bool(re.search("[\u0600-\u06ff]", p)) for p in parts], [False, False, True, True], key)
            texts.problem(key, "ar"), texts.problem(key, "en")

    def test_what_the_check_expects_is_what_the_script_writes(self):
        script = (ROOT / "change_region.sh").read_text(encoding="utf-8")
        for name, table in (("COUNTRY", regions.COUNTRY), ("LANGGRP", regions.LANGUAGE)):
            self.assertEqual(dict(re.findall(r'([A-Z]+):"(\w+)"', re.search(rf"var {name}=\{{(.*?)\}};", script)[1])), table)

    def test_guides_list_every_code(self):
        for name in ("README.md", "README.ar.md"):
            rows = re.findall(r"^\| `(\d+)` \| ([^|]+?) \|", (ROOT / name).read_text(encoding="utf-8"), re.M)
            self.assertEqual([(int(code), text) for code, text in rows], [(r.code, r.ar if ".ar" in name else r.en) for r in regions.REGIONS], name)


if __name__ == "__main__":
    unittest.main()
