import unittest
from datetime import date

from exercises import forecast as F


def rows(name, starts):
    return [{"name": name, "start": s} for s in starts]


class Forecast(unittest.TestCase):
    def test_names_are_normalised(self):
        for t in ("Joint Sea-2025", "海上联合-2024", "Морское взаимодействие-2021"):
            self.assertEqual(F.series_of(t), "joint-sea")
        self.assertIsNone(F.series_of("日米共同訓練"))

    def test_one_occurrence_per_year_the_earliest(self):
        occ = F.occurrences(rows("Keen Sword 24", ["2024-10-23", "2024-11-01"]) + [{"name": "Keen Sword", "start": None}])
        self.assertEqual(occ["keen-sword"], {2024: date(2024, 10, 23)})

    def test_biennial_series_called_in_its_window_with_the_denominator(self):
        occ = F.occurrences(rows("Keen Sword", [f"{y}-10-{d}" for y, d in ((2016, 30), (2018, 29), (2020, 26), (2022, 28), (2024, 23))]))
        calls = F.forecast(occ, date(2026, 10, 1))
        self.assertEqual([c["series"] for c in calls], ["keen-sword"])
        c = calls[0]
        self.assertEqual((c["year"], c["period_years"]), (2026, 2))
        self.assertTrue(c["window_start"] <= "2026-10-23" <= c["window_end"])
        self.assertIn("隔年の機会6回のうち5回", c["basis"])
        self.assertEqual(F.forecast(occ, date(2027, 10, 1)), [], "not in the off year")

    def test_evidence_gives_the_occurrences_used_with_their_urls(self):
        rs = [{"name": "Keen Sword", "start": "2016-10-30", "sourceUrls": ["https://www.mod.go.jp/2016.html"]},
              {"name": "Keen Sword", "start": "2018-10-29", "sourceUrls": ["https://observatory-watch.pages.dev/x", "https://www.mod.go.jp/2018.html"]},
              {"name": "Keen Sword", "start": "2018-11-05", "sourceUrls": ["https://www.mod.go.jp/later.html"]},
              {"name": "Keen Sword", "start": "2020-10-26", "sources": [{"url": "https://www.navy.mil/2020"}]},
              {"name": "Keen Sword", "start": "2022-10-28", "sources": [{"url": "javascript:x"}]},
              {"name": "Keen Sword", "start": "2024-10-23", "sources": ["https://github.com/o/r"]}]
        urls = {}
        occ = F.occurrences(rs, urls)
        self.assertEqual(occ, F.occurrences(rs))
        c = F.forecast(occ, date(2026, 10, 1), urls)[0]
        self.assertEqual(c["evidence"], [
            {"year": 2024, "start": "2024-10-23", "url": None}, {"year": 2022, "start": "2022-10-28", "url": None},
            {"year": 2020, "start": "2020-10-26", "url": "https://www.navy.mil/2020"},
            {"year": 2018, "start": "2018-10-29", "url": "https://www.mod.go.jp/2018.html"},
            {"year": 2016, "start": "2016-10-30", "url": "https://www.mod.go.jp/2016.html"}])
        self.assertTrue(all(e["url"] is None for e in F.forecast(occ, date(2026, 10, 1))[0]["evidence"]))

    def test_too_few_years_or_no_season_is_not_called(self):
        few = F.occurrences(rows("Ulchi Freedom Shield", ["2016-08-22", "2017-08-21", "2018-08-20", "2019-08-19"]))
        self.assertEqual(F.forecast(few, date(2026, 8, 1)), [])
        spread = F.occurrences(rows("Malabar", ["2018-06-08", "2019-09-26", "2020-11-03", "2021-08-23", "2022-11-08", "2023-08-11"]))
        self.assertEqual(F.forecast(spread, date(2026, 8, 1)), [])

    def test_a_call_is_scored_after_its_window(self):
        log = [{"series": "keen-sword", "year": 2026, "window_start": "2026-10-14", "window_end": "2026-11-08", "probability": 0.8, "outcome": None},
               {"series": "rimpac", "year": 2026, "window_start": "2026-06-01", "window_end": "2026-07-10", "probability": 0.9, "outcome": None}]
        occ = {"keen-sword": {2026: date(2026, 10, 20)}}
        F.score(log, occ, date(2026, 11, 24))
        self.assertEqual([f["outcome"] for f in log], [1, 0])
        b = F.brier(log)
        self.assertEqual(b["2026-11"], {"n": 1, "brier": 0.04})
        self.assertEqual(b["2026-07"], {"n": 1, "brier": 0.81})


    def test_excluded_events_are_not_read(self):
        # events/excluded.json holds what the rules take for accidents or agreements: not the record of recurring exercises
        import json
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            ev = Path(d) / "events"
            ev.mkdir()
            (ev / "2026.json").write_text(json.dumps({"events": [{"name": "Keen Sword", "start": "2026-10-20"}]}))
            (ev / "excluded.json").write_text(json.dumps({"events": [{"name": None, "titleJa": "戦車砲弾爆発事故", "start": "2026-04-21",
                                                                      "excluded": "not_an_exercise"}]}))
            (ev / "index.json").write_text(json.dumps({"years": [2026]}))
            got = [r for r in F.load_rows(Path(d), []) if r.get("start") in ("2026-10-20", "2026-04-21")]
            self.assertEqual([r["name"] for r in got], ["Keen Sword"])
            self.assertFalse(any(r.get("excluded") for r in F.load_rows(Path(d), [])))


if __name__ == "__main__":
    unittest.main()
