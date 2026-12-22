"""出来事の表（nk/source/signs/）の本物の材料。取り込みの前段には入れない（材料の誤りで発射の取り込みを止めない）。"""
import json
import unittest
from pathlib import Path
from unittest import mock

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
        d = json.loads((ROOT / "docs" / "data" / "nk" / "signs2.json").read_text(encoding="utf-8"))
        self.assertEqual([s["key"] for s in d["series"]], [s["key"] for s in SG.SERIES])
        for s in d["series"]:
            for p in s["periods"]:
                self.assertLessEqual(p["with"], min(p["launch_days"], p["window_days"]), s["key"])
                self.assertLessEqual(p["clusters"], p["launch_days"], s["key"])
                for k in ("moved_mean", "p_more", "p_less", "power"):
                    self.assertEqual(p[k] is None, p["verdict"] in (None, "few"), s["key"])
                if p["power"]:
                    self.assertAlmostEqual(p["p_more"] + p["p_less"], 1, places=4, msg=s["key"])
                    # p は小数 5 桁に丸めてある。判定は丸める前の値なので、丸めの幅の両端のどちらかと合えばよい
                    near = {SG.judge(p["p_more"] + e, p["p_less"] - e, p["power"]) for e in (-6e-6, 0, 6e-6)}
                    self.assertIn(p["verdict"], near, s["key"])

    def test_launch_just_before_an_event(self):
        """本物の材料に、記念日の直前の発射を足した写し：数えた出来事が、全部一覧にもある。"""
        src = SG.load(ROOT / "nk" / "source" / "signs")
        have = [e["date"] for e in json.loads((ROOT / "docs" / "data" / "nk" / "events.json").read_text(encoding="utf-8"))]
        for day in ("2026-12-24", "2027-01-05", "2027-02-14"):
            with mock.patch.object(SG, "POWER_SETS", 1):
                d = SG.count(src, [*have, day], {})
            hi = SG._day(d["asof"])
            for s in d["series"]:
                spans = [(SG._day(r["start"]), SG._day(r["end"])) for r in d["events"] if r["series"] == s["key"]]
                for p in s["periods"]:
                    self.assertEqual(len(SG.windows(spans, s["window"], SG._day(p["from"]), hi)), p["events"], (day, s["key"], p["from"]))

    def test_first_version_is_kept(self):
        """第 1 版の最後の結果。もう作り直さない。"""
        d = json.loads((ROOT / "docs" / "data" / "nk" / "signs.json").read_text(encoding="utf-8"))
        self.assertEqual(d["rule"]["shifts"], 364)


if __name__ == "__main__":
    unittest.main()
