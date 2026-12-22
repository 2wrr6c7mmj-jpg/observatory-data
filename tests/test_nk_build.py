"""nk.build（公開データの作り直し）の試験。公開データの中身に完全一致は求めない。"""
import contextlib
import io
import json
import unittest
from pathlib import Path

from nk import build as B
from nk import specs as SP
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


def dec10():
    """2026-12-10 の発表の写し（初報・落下推定・続報。発は 16:04 と 16:16 の 2 つ）。"""
    from nk.mod_parse import parse_release
    fix = ROOT / "tests" / "fixtures" / "nk" / "releases"
    index = json.loads((fix / "index.json").read_text(encoding="utf-8"))
    out = []
    for name, v in index.items():
        if "2026_12_10" in name:
            r = parse_release((fix / name).read_text(encoding="utf-8"), v["url"])
            r["url"] = v["url"]
            out.append(r)
    return out


def table(*keys):
    """弾種の表（nk/specs.json）の見本。鍵だけを持つ。"""
    return {"missiles": [{"key": k} for k in keys], "launchers": []}


class TestUnknownKeys(unittest.TestCase):
    """表に無い弾種・地点の鍵が CNS の記録に来た時：その発は弾種不明・発射地なしで載り、鍵と発の数が残る。"""

    @classmethod
    def setUpClass(cls):
        cls.sites = B.load_sites()

    def check_valid(self, out):
        for e in out["events"]:
            self.assertEqual(validate_event({k: v for k, v in e.items() if k != "source"}), [], e["id"])
        for r in out["launches"]:
            self.assertEqual(validate_launch(r), [], r["id"])

    def test_unknown_missile_key_is_dropped_and_listed(self):
        # 防衛省の回を補う側（fill_from_cns）
        cs = [cns("2026-12-10", "16:04", "chunghwa", 72, 70, 560, "zz-new"),
              cns("2026-12-10", "16:16", "chunghwa", 72, 70, 590, "zz-new", series=2)]
        out = B.build(dec10(), cs, self.sites, table("kn-25"))
        self.assertEqual([r["missile"] for r in out["launches"]], [{"key": None, "id_basis": None}] * 2)
        self.assertEqual(out["unknown_keys"], {"missiles": {"zz-new": 2}, "sites": {}})
        self.assertEqual([r["site"]["key"] for r in out["launches"]], ["chunghwa", "chunghwa"])  # ほかの欄は補う
        self.check_valid(out)
        # CNS だけの回（cns_row）
        cs = [cns("2016-02-07", "09:31", "sohae", 180, None, None, "zz-new"),
              cns("2016-02-07", "09:40", "sohae", 180, None, None, "zz-new", series=2)]
        out = B.build([], cs, self.sites, table("kn-25"))
        self.assertEqual([r["missile"] for r in out["launches"]], [{"key": None, "id_basis": None}] * 2)
        self.assertEqual(out["unknown_keys"], {"missiles": {"zz-new": 2}, "sites": {}})
        self.check_valid(out)

    def test_unknown_missile_key_is_kept_out_of_the_estimate_rules(self):
        cs = [cns(f"2016-02-0{d}", "09:31", "sohae", 180, 100, 500, "zz-new") for d in (1, 3, 5)]
        self.assertIn("zz-new", B.build([], cs, self.sites)["rules"]["range_by_missile"])  # 表を渡さなければ通す
        out = B.build([], cs, self.sites, table("kn-25"))
        self.assertNotIn("zz-new", out["rules"]["range_by_missile"])
        self.assertEqual(out["unknown_keys"]["missiles"], {"zz-new": 3})

    def test_unknown_site_key_is_listed(self):
        # CNS だけの回
        out = B.build([], [cns("2016-02-07", "09:31", "zz-site", 180, None, None, "kn-25")], self.sites, table("kn-25"))
        site = out["launches"][0]["site"]
        self.assertEqual((site["key"], site["lat"], site["lon"], site["basis"]), (None, None, None, None))
        self.assertEqual(out["unknown_keys"], {"missiles": {}, "sites": {"zz-site": 1}})
        self.assertEqual(out["launches"][0]["missile"], {"key": "kn-25", "id_basis": "cns"})
        self.check_valid(out)
        # 防衛省の回を補う側：発射地は発表の言い回しだけが残る
        cs = [cns("2026-12-10", "16:04", "zz-site", 72, 70, 560, "kn-25"),
              cns("2026-12-10", "16:16", "chunghwa", 72, 70, 590, "kn-25", series=2)]
        out = B.build(dec10(), cs, self.sites, table("kn-25"))
        first, second = out["launches"]
        self.assertEqual((first["site"]["key"], first["site"]["lat"], first["site"]["lon"], first["site"]["basis"]),
                         (None, None, None, None))
        self.assertEqual(second["site"]["key"], "chunghwa")
        self.assertEqual(out["unknown_keys"], {"missiles": {}, "sites": {"zz-site": 1}})
        self.check_valid(out)

    def test_keys_are_listed_in_name_order(self):
        cs = [cns("2016-02-07", "09:31", "zz-site", 180, None, None, "zz-b"),
              cns("2016-02-08", "09:31", "aa-site", 180, None, None, "zz-a"),
              cns("2016-02-09", "09:31", "zz-site", 180, None, None, "zz-b")]
        out = B.build([], cs, self.sites, table("kn-25"))
        self.assertEqual(list(out["unknown_keys"]["missiles"].items()), [("zz-a", 1), ("zz-b", 2)])
        self.assertEqual(list(out["unknown_keys"]["sites"].items()), [("aa-site", 1), ("zz-site", 2)])

    def test_no_unknown_keys(self):
        cs = [cns("2026-12-10", "16:04", "chunghwa", 72, 70, 560, "kn-25"),
              cns("2026-12-10", "16:16", "chunghwa", 72, 70, 590, series=2),
              cns("2016-02-07", "09:31", "sohae", 180, None, None, "unha-3"),
              cns("2016-02-08", "09:31", None, 180, None, None, None)]
        out = B.build(dec10(), cs, self.sites, table("kn-25", "unha-3"))
        self.assertEqual(out["unknown_keys"], {"missiles": {}, "sites": {}})
        # 表を渡さない呼び方では、弾種の鍵をすべて通す
        out = B.build([], [cns("2016-02-07", "09:31", "sohae", 180, None, None, "zz-new")], self.sites)
        self.assertEqual(out["launches"][0]["missile"], {"key": "zz-new", "id_basis": "cns"})
        self.assertEqual(out["unknown_keys"], {"missiles": {}, "sites": {}})

    def test_status_carries_unknown_keys(self):
        """表に無い鍵のある写しでも main は止まらず、status.json に鍵と発の数を書く（一時の出力先で）。"""
        import tempfile
        fix = ROOT / "tests" / "fixtures" / "nk" / "releases"
        index = json.loads((fix / "index.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as d:
            src, out = Path(d) / "source", Path(d) / "out"
            src.mkdir()
            lines = [json.dumps({"url": v["url"], "fetched_utc": v["fetched_utc"], "sha256": v["sha256"],
                                 "format": "html", "event_date": "2026-12-10", "published_jst": None, "label": None,
                                 "html": (fix / name).read_text(encoding="utf-8")}, ensure_ascii=False)
                     for name, v in index.items() if "2026_12_10" in name]
            (src / "releases.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
            rows = [cns("2026-12-10", "16:04", "chunghwa", 72, 70, 560, "zz-new"),
                    cns("2026-12-10", "16:16", "zz-site", 72, 70, 590, "zz-new", series=2),
                    cns("2016-02-07", "09:31", "sohae", 180, None, None, "unha-3")]
            (src / "cns.json").write_text(json.dumps({"source": {}, "rows": rows}, ensure_ascii=False), encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()) as said:
                self.assertEqual(B.main(src=src, out=out), 0)
            self.assertIn("回 2・発 3", said.getvalue())
            self.assertIn("表に無い鍵：弾種 zz-new（2 発）・地点 zz-site（1 発）", said.getvalue())
            st = json.loads((out / "status.json").read_text(encoding="utf-8"))
            self.assertEqual(st["unknown_keys"], {"missiles": {"zz-new": 2}, "sites": {"zz-site": 1}})
            self.assertEqual(st["launches"], 3)
            launches = json.loads((out / "launches.json").read_text(encoding="utf-8"))
            self.assertEqual([r["missile"]["key"] for r in launches], ["unha-3", None, None])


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

    def test_specs_published(self):
        d = ROOT / "docs" / "data" / "nk"
        doc = json.loads((d / "specs.json").read_text(encoding="utf-8"))
        self.assertEqual(SP.validate(doc), [])
        for r in doc["missiles"] + doc["launchers"]:
            self.assertIsInstance(r["images"], list, r["key"])
            for im in r["images"]:
                self.assertTrue((d / im["file"]).is_file(), im["file"])
                self.assertTrue(im["license"])
        st = json.loads((d / "status.json").read_text(encoding="utf-8"))["estimates"]
        self.assertEqual(sum(st["range_km_by_rule"].values()), st["range_km"])


def row(missile="kn-25", rng=None, apo=None, irregular=None, outcome=None, kind="ballistic", direction=None, bearing=None):
    return {"missile": {"key": missile, "id_basis": "cns"}, "kind": kind, "outcome": outcome, "irregular": irregular,
            "direction_text": direction, "site": {"lat": 39.0, "lon": 125.0},
            "bearing_deg": {"v": bearing, "basis": "cns" if bearing is not None else None},
            "range_km": {"v": rng, "basis": "published" if rng else None, "qual": None},
            "apogee_km": {"v": apo, "basis": "published" if apo else None, "qual": None},
            "impact": {"lat": None, "lon": None, "basis": None}}


class TestEstimate(unittest.TestCase):
    def rules(self):
        known = [row(rng=r, apo=a) for r, a in ((350, 90), (400, 100), (300, 75), (380, 95))]
        known += [row("scud-c", 500, 120), row("scud-c", 480, None)]
        return B.estimate_rules(known)

    def test_rules_need_three_samples(self):
        r = self.rules()
        self.assertEqual(r["range_by_missile"]["kn-25"], (365.0, 4))
        self.assertNotIn("scud-c", r["range_by_missile"])
        self.assertEqual(r["range_per_apogee"][1], 5)

    def test_range_from_missile_median(self):
        x = row(bearing=90)
        B.estimate(x, self.rules())
        self.assertEqual(x["range_km"]["v"], 365)
        self.assertEqual(x["range_km"]["basis"], "provisional")
        self.assertIn("n=4", x["range_km"]["qual"])
        B.add_impact(x)
        self.assertEqual(x["impact"]["basis"], "provisional")

    def test_range_from_apogee_only_for_normal_trajectory(self):
        x = row(missile="new", apo=100, bearing=90)
        B.estimate(x, self.rules())
        self.assertEqual(x["range_km"]["basis"], "provisional")
        y = row(missile="new", apo=50, irregular=True, bearing=90)
        B.estimate(y, self.rules())
        self.assertIsNone(y["range_km"]["v"])

    def test_failure_and_satellite_not_estimated(self):
        for x in (row(outcome="failure"), row(kind="slv")):
            B.estimate(x, self.rules())
            self.assertIsNone(x["range_km"]["v"])

    def test_bearing_from_direction_text(self):
        x = row(rng=300, direction="北東方向")
        B.estimate(x, self.rules())
        self.assertEqual(x["bearing_deg"], {"v": 45, "basis": "provisional"})

    def spec_rules(self, **m):
        specs = {"missiles": [dict({"key": "kn-02", "range_km": {"min": 120, "max": 170}, "range_flown_km": None}, **m)]}
        return B.estimate_rules([row(rng=r, apo=a) for r, a in ((350, 90), (400, 100), (300, 75))], specs)

    def test_order_median_then_spec_then_apogee(self):
        rules = self.spec_rules()
        x = row(bearing=90)  # kn-25：実績の中央値が先
        self.assertEqual(B.estimate(x, rules), "missile_median")
        y = row(missile="kn-02", apo=100, bearing=90)
        y["impact"]["area_text"] = "日本海"
        self.assertEqual(B.estimate(y, rules), "spec_low")
        self.assertEqual(y["range_km"], {"v": 120, "basis": "provisional", "qual": "諸元の射程（範囲の小さい側、nk/specs.json）"})
        B.add_impact(y)
        self.assertEqual(y["impact"]["basis"], "provisional")
        z = row(missile="new", apo=100, bearing=90)
        self.assertEqual(B.estimate(z, rules), "apogee_ratio")

    def test_spec_flown_value_first(self):
        y = row(missile="kn-02", bearing=90)
        y["impact"]["area_text"] = "日本海"
        self.assertEqual(B.estimate(y, self.spec_rules(range_flown_km=150)), "spec_flown")
        self.assertEqual(y["range_km"]["v"], 150)

    def test_spec_needs_landing_area(self):
        y = row(missile="kn-02", apo=40, bearing=90)
        self.assertEqual(B.estimate(y, self.spec_rules()), "apogee_ratio")
        w = row(missile="kn-02", bearing=90)
        self.assertIsNone(B.estimate(w, self.spec_rules()))
        self.assertIsNone(w["range_km"]["v"])

    def test_spec_not_for_failure(self):
        y = row(missile="kn-02", outcome="failure", bearing=90)
        y["impact"]["area_text"] = "日本海"
        self.assertIsNone(B.estimate(y, self.spec_rules()))
        self.assertIsNone(y["range_km"]["v"])

    def test_published_values_untouched(self):
        x = row(rng=300, apo=60, bearing=80)
        B.estimate(x, self.rules())
        self.assertEqual((x["range_km"]["basis"], x["apogee_km"]["basis"], x["bearing_deg"]["basis"]),
                         ("published", "published", "cns"))


if __name__ == "__main__":
    unittest.main()
