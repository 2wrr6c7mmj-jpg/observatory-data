"""出来事の表（nk/source/signs/）の本物の材料。取り込みの前段には入れない（材料の誤りで発射の取り込みを止めない）。"""
import json
import unittest
from pathlib import Path

from nk import signs as SG

ROOT = Path(__file__).resolve().parents[1]


class TestRealSource(unittest.TestCase):
    def test_shape(self):
        SG.load(ROOT / "nk" / "source" / "signs")         # 形が悪ければ BadSource に理由が全部載る

    def test_fixed_days(self):
        rows = SG.rows_until(SG.load(ROOT / "nk" / "source" / "signs"), 2026)
        have = {(r["series"], r["start"]) for r in rows}
        self.assertLessEqual({("anniversary-core", "2012-04-15"), ("anniversary-core", "2015-02-08"), ("anniversary-core", "2026-10-10")}, have)
        self.assertNotIn(("anniversary-core", "2014-02-08"), have)
        self.assertNotIn(("anniversary-other", "2022-11-18"), have)

    def test_imagery(self):
        im = SG.load(ROOT / "nk" / "source" / "signs")["imagery"]
        self.assertGreaterEqual(min(r["published"] for r in im["rows"]), SG.IMAGERY_FROM)
        self.assertLessEqual(max(r["published"] for r in im["rows"]), im["checked"])
        self.assertTrue(all(r["source_url"].startswith(im["source_url"]) for r in im["rows"]))
        self.assertNotIn("2025-07-18", {r["start"] for r in SG.imagery_rows(im)})          # 解説として数えない（2026-12-22 に決めた）

    def test_published(self):
        d = json.loads((ROOT / "docs" / "data" / "nk" / "signs.json").read_text(encoding="utf-8"))
        self.assertEqual([s["key"] for s in d["series"]], [s["key"] for s in SG.SERIES])
        for s in d["series"]:
            for p in s["periods"]:
                self.assertLessEqual(p["with"], min(p["launch_days"], p["window_days"]), s["key"])
                self.assertEqual(p["power"] is None, p["verdict"] in (None, "few"), s["key"])
                self.assertEqual(p["shift_mean"] is None, p["verdict"] in (None, "few"), s["key"])
                if p["verdict"] in ("none", "weak"):
                    self.assertEqual(p["verdict"] == "weak", p["power"] < SG.POWER_MIN, s["key"])
                if p["verdict"] not in (None, "few"):
                    self.assertGreaterEqual(p["shift_ge"] + p["shift_le"], SG.SHIFT * 2, s["key"])


if __name__ == "__main__":
    unittest.main()
