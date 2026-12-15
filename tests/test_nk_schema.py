"""北朝鮮の発射記録の形（nk.schema）の試験。"""
import copy
import json
import unittest
from pathlib import Path

from nk import schema

ROOT = Path(__file__).resolve().parents[1]


def launch():
    return {
        "id": "2026-12-10-a-1", "event": "2026-12-10-a", "seq": 1,
        "date": "2026-12-10",
        "time_jst": {"v": "16:04", "basis": "published"},
        "time_text": "16時4分頃",
        "kind": "ballistic", "kind_certain": True, "kind_text": "弾道ミサイル",
        "missile": {"key": None, "id_basis": None},
        "site": {"key": None, "lat": None, "lon": None, "basis": None,
                 "text": "北朝鮮西岸付近"},
        "bearing_deg": {"v": None, "basis": None}, "direction_text": "東方向",
        "apogee_km": {"v": 70, "basis": "published", "qual": "約…程度"},
        "range_km": {"v": 560, "basis": "published", "qual": "約…を超えて"},
        "impact": {"lat": None, "lon": None, "basis": None,
                   "area_text": "日本海", "eez": "外"},
        "irregular": None, "outcome": None,
        "sources": [{"org": "防衛省・内閣官房",
                     "url": "https://www.mod.go.jp/j/press/news/2026/12/10d.html",
                     "edition": "初報"}],
    }


def event():
    return {
        "id": "2026-12-10-a", "date": "2026-12-10",
        "shots": 2, "min_shots": 2, "shots_text": "少なくとも2発",
        "launches": ["2026-12-10-a-1", "2026-12-10-a-2"],
        "editions": [{"url": "https://www.mod.go.jp/j/press/news/2026/12/10d.html",
                      "edition": "初報", "published_jst": None}],
    }


class TestConstants(unittest.TestCase):
    def test_words(self):
        self.assertEqual(set(schema.BASIS),
                         {"published", "figure", "computed", "provisional"})
        self.assertEqual(set(schema.ID_BASIS), {"official", "dprk", "hq"})


class TestLaunch(unittest.TestCase):
    def bad(self, row, part):
        errs = schema.validate_launch(row)
        self.assertTrue(errs, "誤りが出ない")
        self.assertTrue(any(part in e for e in errs), errs)

    def test_sample_passes(self):
        self.assertEqual(schema.validate_launch(launch()), [])

    def test_does_not_modify_row(self):
        row = launch()
        before = copy.deepcopy(row)
        schema.validate_launch(row)
        self.assertEqual(row, before)

    def test_not_a_dict(self):
        self.assertTrue(schema.validate_launch([]))
        self.assertTrue(schema.validate_launch(None))

    def test_missing_field(self):
        for key in ("id", "event", "seq", "date", "time_jst", "kind", "missile",
                    "site", "bearing_deg", "apogee_km", "range_km", "impact",
                    "irregular", "outcome", "sources"):
            row = launch()
            del row[key]
            self.bad(row, key)

    def test_basis_word(self):
        for key in ("time_jst", "apogee_km", "range_km", "bearing_deg"):
            row = launch()
            row[key]["basis"] = "guess"
            self.bad(row, key)
        for key in ("site", "impact"):
            row = launch()
            row[key]["basis"] = "guess"
            self.bad(row, key)

    def test_all_four_basis_words_pass(self):
        for word in ("published", "figure", "computed", "provisional"):
            row = launch()
            row["apogee_km"]["basis"] = word
            self.assertEqual(schema.validate_launch(row), [], word)

    def test_value_without_basis(self):
        row = launch()
        row["apogee_km"]["basis"] = None
        self.bad(row, "apogee_km")
        row = launch()
        del row["range_km"]["basis"]
        self.bad(row, "range_km")
        row = launch()
        row["bearing_deg"]["v"] = 90
        self.bad(row, "bearing_deg")
        row = launch()
        row["time_jst"]["basis"] = None
        self.bad(row, "time_jst")

    def test_zero_is_a_value(self):
        row = launch()
        row["range_km"] = {"v": 0, "basis": None}
        self.bad(row, "range_km")
        row["range_km"] = {"v": 0, "basis": "published"}
        self.assertEqual(schema.validate_launch(row), [])

    def test_position_without_basis(self):
        row = launch()
        row["site"]["lat"], row["site"]["lon"] = 39.0, 125.7
        self.bad(row, "site")
        row["site"]["basis"] = "provisional"
        self.assertEqual(schema.validate_launch(row), [])
        row = launch()
        row["impact"]["lat"], row["impact"]["lon"] = 40.0, 132.0
        self.bad(row, "impact")

    def test_position_half(self):
        row = launch()
        row["site"].update(lat=39.0, lon=None, basis="figure")
        self.bad(row, "site")

    def test_position_range(self):
        row = launch()
        row["site"].update(lat=139.0, lon=35.0, basis="figure")
        self.bad(row, "site")

    def test_time_format(self):
        for v in ("16時4分", "4:04", "24:00", "16:60", "16:04:00", 1604):
            row = launch()
            row["time_jst"]["v"] = v
            self.bad(row, "time_jst")
        row = launch()
        row["time_jst"] = {"v": None, "basis": None}
        self.assertEqual(schema.validate_launch(row), [])
        row["time_jst"] = {"v": "00:00", "basis": "published"}
        self.assertEqual(schema.validate_launch(row), [])

    def test_number_type(self):
        for v in ("70", True):
            row = launch()
            row["apogee_km"]["v"] = v
            self.bad(row, "apogee_km")
        row = launch()
        row["range_km"]["v"] = -1
        self.bad(row, "range_km")
        row = launch()
        row["bearing_deg"] = {"v": 360, "basis": "computed"}
        self.bad(row, "bearing_deg")

    def test_kind(self):
        for v in ("cruise", "弾道ミサイル", None):
            row = launch()
            row["kind"] = v
            self.bad(row, "kind")
        row = launch()
        row["kind"] = "slv"
        self.assertEqual(schema.validate_launch(row), [])

    def test_kind_certain(self):
        row = launch()
        row["kind_certain"] = "yes"
        self.bad(row, "kind_certain")

    def test_eez(self):
        for v in ("内", "外", "不明", None):
            row = launch()
            row["impact"]["eez"] = v
            self.assertEqual(schema.validate_launch(row), [], v)
        for v in ("EEZ外", "outside", "", False):
            row = launch()
            row["impact"]["eez"] = v
            self.bad(row, "eez")

    def test_sources(self):
        row = launch()
        row["sources"] = []
        self.bad(row, "sources")
        row = launch()
        row["sources"] = None
        self.bad(row, "sources")
        row = launch()
        row["sources"] = [{"org": "防衛省・内閣官房", "url": "", "edition": "初報"}]
        self.bad(row, "sources")

    def test_missile_id_basis(self):
        row = launch()
        row["missile"] = {"key": "hwasong-18", "id_basis": None}
        self.bad(row, "missile")
        row["missile"]["id_basis"] = "guess"
        self.bad(row, "missile")
        for word in ("official", "dprk", "hq"):
            row["missile"]["id_basis"] = word
            self.assertEqual(schema.validate_launch(row), [], word)

    def test_id_matches_event_and_seq(self):
        row = launch()
        row["seq"] = 2
        self.bad(row, "id")
        row = launch()
        row["seq"] = 0
        self.bad(row, "seq")

    def test_date(self):
        for v in ("2026-13-01", "2026/12/10", "20261210", None):
            row = launch()
            row["date"] = v
            self.bad(row, "date")


class TestEvent(unittest.TestCase):
    def bad(self, ev, part):
        errs = schema.validate_event(ev)
        self.assertTrue(errs, "誤りが出ない")
        self.assertTrue(any(part in e for e in errs), errs)

    def test_sample_passes(self):
        self.assertEqual(schema.validate_event(event()), [])

    def test_not_a_dict(self):
        self.assertTrue(schema.validate_event("2026-12-10-a"))

    def test_missing_field(self):
        for key in ("id", "date", "shots", "min_shots", "shots_text",
                    "launches", "editions"):
            ev = event()
            del ev[key]
            self.bad(ev, key)

    def test_more_launches_than_shots(self):
        ev = event()
        ev["launches"].append("2026-12-10-a-3")
        self.bad(ev, "launches")

    def test_fewer_launches_than_shots_passes(self):
        ev = event()
        ev["launches"] = ["2026-12-10-a-1"]
        self.assertEqual(schema.validate_event(ev), [])

    def test_shots_unknown(self):
        ev = event()
        ev.update(shots=None, min_shots=2, shots_text="複数発",
                  launches=["2026-12-10-a-1", "2026-12-10-a-2", "2026-12-10-a-3"])
        self.assertEqual(schema.validate_event(ev), [])

    def test_shots_unknown_needs_min_and_text(self):
        ev = event()
        ev.update(shots=None, min_shots=None, shots_text="複数発")
        self.bad(ev, "min_shots")
        ev = event()
        ev.update(shots=None, min_shots=2, shots_text=None)
        self.bad(ev, "shots_text")

    def test_shots_type(self):
        for v in ("2", 0, 2.5, True):
            ev = event()
            ev["shots"] = v
            self.bad(ev, "shots")

    def test_min_shots_over_shots(self):
        ev = event()
        ev["min_shots"] = 3
        self.bad(ev, "min_shots")

    def test_launch_ids(self):
        ev = event()
        ev["launches"] = ["2026-12-10-a-1", "2026-12-10-a-1"]
        self.bad(ev, "launches")
        ev = event()
        ev["launches"] = ["2026-12-10-b-1"]
        self.bad(ev, "launches")

    def test_editions(self):
        ev = event()
        ev["editions"] = []
        self.bad(ev, "editions")
        ev = event()
        ev["editions"][0]["url"] = None
        self.bad(ev, "editions")


class TestMeta(unittest.TestCase):
    def setUp(self):
        self.meta = json.loads(
            (ROOT / "docs/data/nk/meta.json").read_text(encoding="utf-8"))

    def test_words_match_schema(self):
        self.assertEqual(set(self.meta["basis"]), set(schema.BASIS))
        self.assertEqual(set(self.meta["id_basis"]), set(schema.ID_BASIS))

    def test_fields_match_samples(self):
        self.assertEqual(set(self.meta["launch_fields"]), set(launch()))
        self.assertEqual(set(self.meta["event_fields"]), set(event()))

    def test_source(self):
        self.assertIn("https://www.mod.go.jp/j/surround/northKorea/index.html",
                      self.meta["source"]["urls"])


if __name__ == "__main__":
    unittest.main()
