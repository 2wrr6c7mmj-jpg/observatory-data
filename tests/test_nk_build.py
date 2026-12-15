"""nk.build（公開データの作り直し）の試験。公開データの中身に完全一致は求めない。"""
import json
import unittest
from pathlib import Path

from nk import build as B
from nk.schema import validate_event, validate_launch

ROOT = Path(__file__).resolve().parents[1]


def cns(date, time=None, facility="sohae", bearing=90, apogee=100, rng=500, missile=None, series=1):
    return {"date": date, "time_jst": time, "series": series, "missile": missile, "missile_name": None,
            "missile_type": None, "maneuver": None, "facility": facility, "landing": "sea-of-japan",
            "apogee_km": apogee, "range_km": rng, "bearing_deg": bearing, "outcome": None}


class TestCalc(unittest.TestCase):
    def test_impact_point_east(self):
        lon, lat = B.impact_point([125.0, 39.0], 90, 111.19)
        self.assertAlmostEqual(lon, 126.287, places=2)
        self.assertAlmostEqual(lat, 38.99, places=1)

    def test_impact_point_north(self):
        lon, lat = B.impact_point([125.0, 39.0], 0, 111.19)
        self.assertAlmostEqual(lon, 125.0, places=3)
        self.assertAlmostEqual(lat, 40.0, places=2)


class TestPairing(unittest.TestCase):
    def test_same_day_first_then_one_day_off(self):
        p = B.pair_days(["2022-04-17", "2024-05-28", "2023-01-01"], ["2022-04-16", "2024-05-28", "2023-01-02", "2023-01-01"])
        self.assertEqual(p, {"2022-04-17": "2022-04-16", "2024-05-28": "2024-05-28", "2023-01-01": "2023-01-01"})

    def test_cns_day_used_once(self):
        p = B.pair_days(["2022-04-16", "2022-04-17"], ["2022-04-16"])
        self.assertEqual(p, {"2022-04-16": "2022-04-16"})

    def test_match_rows_by_time_within_30_minutes(self):
        rows = [{"seq": 1, "time_jst": {"v": "16:04"}}, {"seq": 2, "time_jst": {"v": "16:16"}},
                {"seq": 3, "time_jst": {"v": "18:00"}}]
        cs = [cns("d", "16:15"), cns("d", "16:05"), cns("d", "21:00")]
        got = [(r["seq"], c["time_jst"] if c else None) for r, c in B.match_rows(rows, cs)]
        self.assertEqual(got, [(1, "16:05"), (2, "16:15"), (3, None)])


class TestBuildSmall(unittest.TestCase):
    """防衛省の発表の写し（tests/fixtures）と作った CNS の行で作る。"""

    @classmethod
    def setUpClass(cls):
        fix = ROOT / "tests" / "fixtures" / "nk" / "releases"
        index = json.loads((fix / "index.json").read_text(encoding="utf-8"))
        cls.parsed = []
        from nk.mod_parse import parse_release
        for name, v in index.items():
            if "2026_12_10" in name:
                r = parse_release((fix / name).read_text(encoding="utf-8"), v["url"])
                r["url"] = v["url"]
                cls.parsed.append(r)
        cls.sites = B.load_sites()
        cls.cns = [cns("2026-12-10", "16:04", "chunghwa", 72, 70, 560, "kn-25"),
                   cns("2026-12-10", "16:16", "chunghwa", 72, 70, 590, series=2),
                   cns("2016-02-07", "09:31", "sohae", 180, None, None, "unha-3"),
                   cns("1984-09", None, "tonghae")]
        cls.out = B.build(cls.parsed, cls.cns, cls.sites)

    def test_all_valid(self):
        for e in self.out["events"]:
            self.assertEqual(validate_event({k: v for k, v in e.items() if k != "source"}), [], e["id"])
        for r in self.out["launches"]:
            self.assertEqual(validate_launch(r), [], r["id"])

    def test_mod_values_kept_and_cns_fills_gaps(self):
        r = next(r for r in self.out["launches"] if r["id"] == "2026-12-10-a-1")
        self.assertEqual(r["apogee_km"], {"v": 70, "basis": "published", "qual": r["apogee_km"]["qual"]})
        self.assertEqual(r["site"]["key"], "chunghwa")
        self.assertEqual(r["site"]["basis"], "cns")
        self.assertEqual(r["bearing_deg"], {"v": 72, "basis": "cns"})
        self.assertEqual(r["missile"], {"key": "kn-25", "id_basis": "cns"})
        self.assertEqual(r["impact"]["basis"], "computed")
        self.assertEqual(r["sources"][0]["org"], "防衛省・内閣官房")

    def test_cns_only_event_is_marked(self):
        e = next(e for e in self.out["events"] if e["date"] == "2016-02-07")
        self.assertEqual(e["source"], "cns")
        r = next(r for r in self.out["launches"] if r["event"] == e["id"])
        self.assertEqual(r["sources"][0]["org"], B.CNS_ORG)
        self.assertEqual(r["site"]["basis"], "cns")
        self.assertIsNone(r["apogee_km"]["v"])

    def test_month_only_dates_are_kept_aside(self):
        self.assertEqual(self.out["month_only"], ["1984-09"])
        self.assertFalse(any(e["date"].startswith("1984-09") for e in self.out["events"]))

    def test_crosscheck(self):
        x = next(x for x in self.out["crosscheck"] if x["date"] == "2026-12-10")
        self.assertEqual(x["status"], "一致")
        self.assertEqual(x["cns"]["shots"], 2)
        # 防衛省の発表より前の CNS だけの回は、突き合わせに入れない
        self.assertFalse(any(x["date"] == "2016-02-07" for x in self.out["crosscheck"]))

    def test_stats_have_denominators(self):
        st = B.stats(self.out["events"], self.out["launches"])
        for key in ("hour_jst", "weekday", "shots_per_event", "days_between_events", "sites"):
            self.assertIn("n", st[key], key)


class TestPublished(unittest.TestCase):
    """公開データの形だけを見る（中身の数には完全一致を求めない）。"""

    def test_files_parse_and_validate(self):
        d = ROOT / "docs" / "data" / "nk"
        events = json.loads((d / "events.json").read_text(encoding="utf-8"))
        launches = json.loads((d / "launches.json").read_text(encoding="utf-8"))
        self.assertGreater(len(events), 100)
        ids = {e["id"] for e in events}
        for r in launches:
            self.assertEqual(validate_launch(r), [], r["id"])
            self.assertIn(r["event"], ids)
        for e in events:
            self.assertIn(e["source"], ("mod", "cns"))


if __name__ == "__main__":
    unittest.main()
