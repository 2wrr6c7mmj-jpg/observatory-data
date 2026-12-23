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
        "missile": {"key": None, "id_basis": None, "class": None, "class_basis": None, "text": None},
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
        "shots": 2, "min_shots": 2, "mod_shots": 2, "shots_text": "少なくとも2発", "cns_shots": 2,
        "launches": ["2026-12-10-a-1", "2026-12-10-a-2"],
        "editions": [{"url": "https://www.mod.go.jp/j/press/news/2026/12/10d.html",
                      "edition": "初報", "published_jst": None}],
    }


class TestConstants(unittest.TestCase):
    def test_words(self):
        self.assertEqual(set(schema.BASIS),
                         {"published", "figure", "computed", "provisional", "cns", "jcs"})
        self.assertEqual(set(schema.ID_BASIS), {"official", "dprk", "hq", "cns"})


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
        for key in schema.LAUNCH_FIELDS:
            row = launch()
            del row[key]
            self.bad(row, key)

    def test_missing_nested_field(self):
        for outer in ("time_jst", "missile", "site", "bearing_deg",
                      "apogee_km", "range_km", "impact"):
            for key in schema.NESTED_FIELDS[outer]:
                row = launch()
                del row[outer][key]
                self.bad(row, f"{outer}.{key}：欄が無い")
        for key in schema.NESTED_FIELDS["sources"]:
            row = launch()
            del row["sources"][0][key]
            self.bad(row, f"sources[0].{key}：欄が無い")

    def test_sample_has_every_field(self):
        row = launch()
        self.assertEqual(set(row), set(schema.LAUNCH_FIELDS))
        for outer in ("time_jst", "missile", "site", "bearing_deg",
                      "apogee_km", "range_km", "impact"):
            self.assertEqual(set(row[outer]), set(schema.NESTED_FIELDS[outer]), outer)
        self.assertEqual(set(row["sources"][0]), set(schema.NESTED_FIELDS["sources"]))

    def test_unknown_field(self):
        row = launch()
        row["apogee"] = {"v": 1, "basis": "published"}
        self.bad(row, "apogee：表に無い欄")
        row = launch()
        row["time_jst"]["qual"] = "頃"
        self.bad(row, "time_jst.qual：表に無い欄")
        row = launch()
        row["site"]["latitude"] = 39.0
        self.bad(row, "site.latitude")
        row = launch()
        row["impact"]["text"] = "日本海"
        self.bad(row, "impact.text")
        row = launch()
        row["missile"]["name"] = "x"
        self.bad(row, "missile.name")
        row = launch()
        row["sources"][0]["published_jst"] = None
        self.bad(row, "sources[0].published_jst")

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
        row["bearing_deg"]["v"] = 90
        self.bad(row, "bearing_deg")
        row = launch()
        row["time_jst"]["basis"] = None
        self.bad(row, "time_jst")

    def test_zero_is_a_value(self):
        row = launch()
        row["range_km"] = {"v": 0, "basis": None, "qual": None}
        self.bad(row, "range_km")
        row["range_km"] = {"v": 0, "basis": "published", "qual": None}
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

    def test_basis_without_value(self):
        row = launch()
        row["bearing_deg"] = {"v": None, "basis": "published"}
        self.bad(row, "bearing_deg")
        row = launch()
        row["apogee_km"] = {"v": None, "basis": "provisional", "qual": None}
        self.bad(row, "apogee_km")
        row = launch()
        row["impact"]["basis"] = "computed"
        self.bad(row, "impact")
        row = launch()
        row["site"]["basis"] = "figure"
        self.bad(row, "site")

    def test_site_key_alone_may_have_basis(self):
        row = launch()
        row["site"].update(key="sunan", basis="provisional")
        self.assertEqual(schema.validate_launch(row), [])
        row["site"]["basis"] = None
        self.assertEqual(schema.validate_launch(row), [])
        row["site"]["basis"] = "guess"
        self.bad(row, "site.basis")

    def test_position_half(self):
        row = launch()
        row["site"].update(lat=39.0, lon=None, basis="figure")
        self.bad(row, "site")

    def test_position_range(self):
        row = launch()
        row["site"].update(lat=139.0, lon=35.0, basis="figure")
        self.bad(row, "site")

    def test_time_format(self):
        for v in ("16時4分", "4:04", "24:00", "16:60", "16:04:00", 1604,
                  "1６:0４", "16:04\n", " 16:04"):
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

    def test_nan_and_infinity(self):
        for v in (float("nan"), float("inf"), float("-inf")):
            for key in ("apogee_km", "range_km"):
                row = launch()
                row[key]["v"] = v
                self.bad(row, f"{key}.v")
            row = launch()
            row["bearing_deg"] = {"v": v, "basis": "computed"}
            self.bad(row, "bearing_deg.v")
            row = launch()
            row["site"].update(lat=v, lon=125.7, basis="figure")
            self.bad(row, "site.lat")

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

    def test_source_url(self):
        for url in ("https://", "http:///a.html", "ftp://www.mod.go.jp/a.html",
                    "www.mod.go.jp/a.html", "https://www.mod.go.jp/a.html\n",
                    "https://[x/a", None, 5):
            row = launch()
            row["sources"][0]["url"] = url
            self.bad(row, "sources[0].url")
        row = launch()
        row["sources"][0]["url"] = "http://www.mod.go.jp/a.html"
        self.assertEqual(schema.validate_launch(row), [])

    def test_irregular(self):
        for v in (True, False, None):
            row = launch()
            row["irregular"] = v
            self.assertEqual(schema.validate_launch(row), [], v)
        for v in (1, 0, "true", "変則軌道", {}):
            row = launch()
            row["irregular"] = v
            self.bad(row, "irregular")

    def test_outcome(self):
        for v in ("success", "failure", None):
            row = launch()
            row["outcome"] = v
            self.assertEqual(schema.validate_launch(row), [], v)
        for v in ("失敗", "fail", True, {}, ""):
            row = launch()
            row["outcome"] = v
            self.bad(row, "outcome")

    def test_missile_class_and_text(self):
        """区分（class）は決まった語で、出どころ（class_basis）と必ず組。原文（text）は文字列か null。"""
        row = launch()
        for good in ({"class": "SRBM", "class_basis": "official", "text": "短距離弾道ミサイル"},
                     {"class": "ICBM", "class_basis": "cns"}, {"text": "新型弾道ミサイル"}):
            row["missile"] = dict(launch()["missile"], **good)
            self.assertEqual(schema.validate_launch(row), [], good)
        for bad in ({"class": "SRBM"}, {"class_basis": "cns"}, {"class": "短距離", "class_basis": "cns"},
                    {"class": "SRBM", "class_basis": "hq"}, {"text": 3}):
            row["missile"] = dict(launch()["missile"], **bad)
            self.bad(row, "missile")

    def test_missile_id_basis(self):
        row = launch()
        row["missile"] = dict(row["missile"], id_basis="hq")
        self.bad(row, "missile")
        row["missile"] = dict(row["missile"], key="hwasong-18", id_basis=None)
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
        for v in ("2026-13-01", "2026/12/10", "20261210", None,
                  "２０２６-１２-１０", "2026-12-10\n"):
            row = launch()
            row["date"] = v
            self.bad(row, "date")

    def test_event_id_form(self):
        for ev in ("２０２６-１２-１０-a", "2026-12-10-a\n", "2026-13-45-a",
                   "2026-02-30-a", "2026-12-10", "2026-12-10-A", "2026-12-10-1"):
            row = launch()
            row["event"], row["id"] = ev, f"{ev}-1"
            self.bad(row, "event")

    def test_date_same_day_or_next_day_of_event(self):
        row = launch()
        row["date"] = "2026-12-11"
        self.assertEqual(schema.validate_launch(row), [])
        for v in ("2026-12-09", "2026-12-12", "2025-12-10"):
            row = launch()
            row["date"] = v
            self.bad(row, "date")
        row = launch()
        row.update(event="2026-12-31-a", id="2026-12-31-a-1", date="2027-01-01")
        self.assertEqual(schema.validate_launch(row), [])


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
        for key in schema.EVENT_FIELDS:
            ev = event()
            del ev[key]
            self.bad(ev, key)
        for key in schema.NESTED_FIELDS["editions"]:
            ev = event()
            del ev["editions"][0][key]
            self.bad(ev, f"editions[0].{key}：欄が無い")

    def test_cns_shots(self):
        for good in (None, 1, 18):
            self.assertEqual(schema.validate_event(dict(event(), cns_shots=good)), [])
        for wrong in (0, -1, 2.0, "2", True):
            self.bad(dict(event(), cns_shots=wrong), "cns_shots")

    def test_sample_has_every_field(self):
        ev = event()
        self.assertEqual(set(ev), set(schema.EVENT_FIELDS))
        self.assertEqual(set(ev["editions"][0]), set(schema.NESTED_FIELDS["editions"]))

    def test_unknown_field(self):
        ev = event()
        ev["shot"] = 2
        self.bad(ev, "shot：表に無い欄")
        ev = event()
        ev["editions"][0]["org"] = "防衛省"
        self.bad(ev, "editions[0].org")

    def test_id_form(self):
        for eid in ("２０２６-１２-１０-a", "2026-12-10-a\n", "2026-13-45-a",
                    "2026-12-10"):
            ev = event()
            ev["id"] = eid
            ev["launches"] = [f"{eid}-1", f"{eid}-2"]
            self.bad(ev, "id")

    def test_date_matches_id(self):
        for v in ("2026-12-11", "2026-12-09"):
            ev = event()
            ev["date"] = v
            self.bad(ev, "date")
        ev = event()
        ev["date"] = "2026-12-10\n"
        self.bad(ev, "date")

    def test_launch_seq_over_shots(self):
        ev = event()
        ev["launches"] = ["2026-12-10-a-1", "2026-12-10-a-3"]
        self.bad(ev, "連番")
        ev = event()
        ev["launches"] = ["2026-12-10-a-99"]
        self.bad(ev, "連番")
        ev = event()
        ev.update(shots=None, shots_text="複数発", launches=["2026-12-10-a-9"])
        self.assertEqual(schema.validate_event(ev), [])

    def test_min_shots_under_launches(self):
        ev = event()
        ev.update(shots=None, min_shots=2, shots_text="複数発",
                  launches=["2026-12-10-a-1", "2026-12-10-a-2", "2026-12-10-a-3"])
        self.bad(ev, "min_shots")
        ev = event()
        ev.update(shots=3, min_shots=1, shots_text="3発")
        self.bad(ev, "min_shots")

    def test_launch_id_form(self):
        for x in ("2026-12-10-a-１", "2026-12-10-a-01", "2026-12-10-a-1\n",
                  "2026-12-10-a-0", "2026-12-10-a"):
            ev = event()
            ev["launches"] = [x]
            self.bad(ev, "launches")

    def test_published_jst(self):
        ev = event()
        ev["editions"][0]["published_jst"] = "2026-12-10T16:12"
        self.assertEqual(schema.validate_event(ev), [])
        for v in ("2026-12-10 16:12", "2026-12-10T16:12:00", "2026-12-10T24:00",
                  "2026-02-30T10:00", "２０２６-12-10T16:12", "2026-12-10T16:12\n",
                  "2026-12-10", 5, "でたらめ"):
            ev = event()
            ev["editions"][0]["published_jst"] = v
            self.bad(ev, "published_jst")

    def test_edition_url(self):
        for url in ("https://", "mailto:a@b", "", None):
            ev = event()
            ev["editions"][0]["url"] = url
            self.bad(ev, "editions[0].url")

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
                  launches=["2026-12-10-a-1", "2026-12-10-a-2"])
        self.assertEqual(schema.validate_event(ev), [])
        ev["launches"] = ["2026-12-10-a-1"]
        self.assertEqual(schema.validate_event(ev), [])
        ev.update(min_shots=3, launches=[
            "2026-12-10-a-1", "2026-12-10-a-2", "2026-12-10-a-3"])
        self.assertEqual(schema.validate_event(ev), [])

    def test_shots_unknown_needs_min_and_text(self):
        ev = event()
        ev.update(shots=None, min_shots=None, shots_text="複数発")
        self.bad(ev, "min_shots")
        ev = event()
        ev.update(shots=None, min_shots=2, shots_text=None)
        self.assertEqual(schema.validate_event(ev), [])          # 発の行が 2 つあるので、言い回しは無くてよい
        ev["launches"] = ["2026-12-10-a-1"]
        self.bad(ev, "shots_text")
        ev = copy.deepcopy(ev)
        ev.update(shots=None, min_shots=1, shots_text=None, launches=[])
        self.assertEqual(schema.validate_event(ev), [])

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

    def test_fields_match_schema(self):
        self.assertEqual(set(self.meta["launch_fields"]), set(schema.LAUNCH_FIELDS))
        self.assertEqual(set(self.meta["event_fields"]), set(schema.EVENT_FIELDS))
        nested = self.meta["nested_fields"]
        self.assertEqual(set(nested), set(schema.NESTED_FIELDS))
        for outer, fields in schema.NESTED_FIELDS.items():
            self.assertEqual(set(nested[outer]), set(fields), outer)

    def test_nested_tables_belong_to_a_record(self):
        for outer in schema.NESTED_FIELDS:
            self.assertIn(outer, schema.LAUNCH_FIELDS + schema.EVENT_FIELDS)

    def test_source(self):
        self.assertIn("https://www.mod.go.jp/j/surround/northKorea/index.html",
                      self.meta["source"]["urls"])
        self.assertEqual(self.meta["source"]["reliability"], "A")
        self.assertEqual(self.meta["source"]["credibility"], "2")
        self.assertTrue(self.meta["source"]["rating_note"])


if __name__ == "__main__":
    unittest.main()
