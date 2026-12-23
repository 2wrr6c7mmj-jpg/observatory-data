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
        self.assertEqual((r["missile"]["key"], r["missile"]["id_basis"]), ("kn-25", "cns"))
        self.assertEqual(r["impact"]["basis"], "computed")
        self.assertEqual(r["sources"][0]["org"], "防衛省・内閣官房")

    def test_cns_only_event_is_marked(self):
        e = next(e for e in self.out["events"] if e["date"] == "2016-02-07")
        self.assertEqual(e["source"], "cns")
        r = next(r for r in self.out["launches"] if r["event"] == e["id"])
        self.assertEqual(r["sources"][0]["org"], B.CNS_ORG)
        self.assertEqual(r["site"]["basis"], "cns")
        self.assertIsNone(r["apogee_km"]["v"])

    def test_cns_shots_of_each_event(self):
        got = {e["date"]: e["cns_shots"] for e in self.out["events"]}
        self.assertEqual(got, {"2026-12-10": 2, "2016-02-07": 1})
        # CNS に同じ回が無ければ null。CNS の方が多くても、防衛省の発数は動かない
        only = B.build(self.parsed, [], self.sites)["events"][0]
        self.assertEqual((only["shots"], only["cns_shots"]), (2, None))
        many = B.build(self.parsed, [cns("2026-12-10", f"16:{m:02}", "chunghwa", 72, 70, 560, series=m) for m in range(4, 16)],
                       self.sites)["events"][0]
        self.assertEqual((many["shots"], many["cns_shots"]), (2, 12))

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


NO_MISSILE = {"key": None, "id_basis": None, "class": None, "class_basis": None, "text": None}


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
        self.assertEqual([r["missile"] for r in out["launches"]], [NO_MISSILE] * 2)
        self.assertEqual(out["unknown_keys"], {"missiles": {"zz-new": 2}, "sites": {}})
        self.assertEqual([r["site"]["key"] for r in out["launches"]], ["chunghwa", "chunghwa"])  # ほかの欄は補う
        self.check_valid(out)
        # CNS だけの回（cns_row）
        cs = [cns("2016-02-07", "09:31", "sohae", 180, None, None, "zz-new"),
              cns("2016-02-07", "09:40", "sohae", 180, None, None, "zz-new", series=2)]
        out = B.build([], cs, self.sites, table("kn-25"))
        self.assertEqual([r["missile"] for r in out["launches"]], [NO_MISSILE] * 2)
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
        self.assertEqual(out["launches"][0]["missile"], dict(NO_MISSILE, key="kn-25", id_basis="cns"))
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
        self.assertEqual(out["launches"][0]["missile"], dict(NO_MISSILE, key="zz-new", id_basis="cns"))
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


def release(url, *lines, event_date=None, published=None):
    """発表の見本：1 行目は公表の日。"""
    from nk.mod_parse import parse_release
    r = parse_release("<html><body><h1>北朝鮮のミサイル等関連情報</h1>" + "".join(f"<p>{x}</p>" for x in lines)
                      + "</body></html>", url)
    r.update(url=url, published_jst=published)
    if event_date:
        r["event_date"] = event_date
    return r


NEWS = "https://www.mod.go.jp/j/press/news/"
EMPTY = release(NEWS + "2020/03/02a.html", "令和２年３月２日", "防衛省", "北朝鮮による発射事案については、我が国の領域への飛来は確認されていません。")


class TestEmptyEvents(unittest.TestCase):
    """防衛省の回で本文から発が読めない時は、同じ回の CNS の発で行を作る。"""

    def build(self, parsed, cs, **k):
        out = B.build(parsed, cs, B.load_sites(), {"missiles": [{"key": "kn-25", "class": "SRBM"}], "launchers": []}, **k)
        for e in out["events"]:
            self.assertEqual(validate_event({k: v for k, v in e.items() if k != "source"}), [], e["id"])
        for r in out["launches"]:
            self.assertEqual(validate_launch(r), [], r["id"])
        return out

    def test_rows_come_from_cns_with_both_sources(self):
        cs = [cns("2020-03-02", "12:37", missile="kn-25", series=i) for i in (1, 2)]
        out = self.build([EMPTY], cs)
        e, = out["events"]
        self.assertEqual((e["source"], e["shots"], e["min_shots"], e["launches"]),
                         ("mod", 2, 2, ["2020-03-02-a-1", "2020-03-02-a-2"]))
        r = out["launches"][0]
        self.assertEqual((r["missile"]["key"], r["missile"]["id_basis"], r["time_jst"]), ("kn-25", "cns", {"v": "12:37", "basis": "cns"}))
        self.assertEqual([s["org"] for s in r["sources"]], ["防衛省・内閣官房", B.CNS_ORG])
        self.assertEqual(r["sources"][0]["url"], EMPTY["url"])

    def test_without_cns_the_event_stays_empty(self):
        out = self.build([EMPTY], [])
        self.assertEqual((out["events"][0]["launches"], out["events"][0]["shots"], out["launches"]), ([], None, []))

    def test_shots_of_the_ministry_come_first(self):
        said = release(NEWS + "2022/10/28c.html", "令和４年１０月２８日", "本日昼頃、北朝鮮はミサイルを２発発射しました。")
        cs = [cns("2022-10-28", t, series=i) for i, t in enumerate(("11:59", "12:18", "12:30"), start=1)]
        out = self.build([said], cs)
        self.assertEqual((out["events"][0]["shots"], len(out["launches"])), (2, 2))    # 防衛省の 2 発を超えて行を作らない
        self.assertEqual(out["crosscheck"][0]["diffs"], [{"field": "shots", "mod": 2, "cns": 3}])
        some = release(NEWS + "2026/04/19b.html", "令和８年４月１９日", "北朝鮮は、本日、複数発の弾道ミサイルを発射しました。")
        out = self.build([some], [cns("2026-04-19", "06:10", series=i) for i in range(1, 6)])
        e = out["events"][0]
        self.assertEqual((e["shots"], e["min_shots"], e["shots_text"], len(e["launches"])), (None, 5, "複数発", 5))


class TestRowsAndShots(unittest.TestCase):
    """行の足りない回・発数の直し・発表の種別の言い方。"""

    def build(self, parsed, cs, **k):
        return TestEmptyEvents.build(self, parsed, cs, **k)

    def test_missing_rows_are_added_from_the_remaining_cns_rows(self):
        said = release(NEWS + "2022/01/16a.html", "令和４年１月１６日", "北朝鮮は、１４日１４時５０分頃までに、弾道ミサイルを２発発射しました。約４００ｋｍ程度飛翔しました。")
        cs = [cns("2022-01-14", "14:41", series=1), cns("2022-01-14", "14:52", series=2)]
        out = self.build([said], cs)
        rows = out["launches"]
        self.assertEqual([(r["seq"], r["time_jst"]["v"], r["time_jst"]["basis"], len(r["sources"])) for r in rows],
                         [(1, "14:41", "cns", 2), (2, "14:50", "published", 1)])
        self.assertEqual(out["events"][0]["launches"], [r["id"] for r in rows])
        self.assertEqual(self.build([said], cs[1:])["events"][0]["launches"], ["2022-01-14-a-1"])   # 残りが無ければそのまま

    def test_at_least_n_does_not_pick_from_more_cns_rows(self):
        """発表が「少なくとも」で、残りの CNS の発が足りない数より多い時は、どれかを選んで足さない。"""
        said = release(NEWS + "2022/11/02b.html", "令和４年１１月２日", "北朝鮮は、本日８時５１分頃、少なくとも２発の弾道ミサイルを発射しました。")
        cs = [cns("2022-11-02", t, series=i) for i, t in enumerate(("08:40", "08:51", "08:51"), start=1)]
        self.assertEqual(len(self.build([said], cs)["launches"]), 1)
        self.assertEqual(len(self.build([said], cs[1:])["launches"]), 2)          # 数がちょうどなら足す

    def apart(self, count, times=("08:21", "08:22", "06:51", "08:51"), shots=None, types=None):
        said = release(NEWS + "2022/11/02b.html", "令和４年１１月２日", f"北朝鮮は、本日８時５１分頃、{count}の弾道ミサイルを発射しました。")
        cs = [cns("2022-11-02", t, series=i) for i, t in enumerate(times, start=1)]
        out = B.build([said], cs, B.load_sites(), types=types, shots=shots)
        for e in out["events"]:
            self.assertEqual(validate_event({k: v for k, v in e.items() if k != "source"}), [])
        return out["events"][0], out["launches"]

    def test_lower_bound_keeps_salvos_at_another_time(self):
        """下限しか分からない回は、時刻が 30 分以上違う CNS の発を残す（29 分は残さない）。防衛省の数は mod_shots に残る。"""
        for count, stated, shots_min in (("少なくとも１発", 1, 3), ("複数発", None, 3)):
            e, rows = self.apart(count)
            self.assertEqual([r["time_jst"]["v"] for r in rows], ["06:51", "08:21", "08:51"], count)
            self.assertEqual((e["shots"], e["min_shots"], e["mod_shots"]), (None, shots_min, stated))
            self.assertEqual([[s["org"][:3] for s in r["sources"]] for r in rows], [["CNS"], ["CNS"], ["防衛省"]])

    def test_no_number_in_the_release(self):
        """発数の記載が無い発表に、離れた時刻の CNS の発を足しても、形の検査を通る。"""
        said = release(NEWS + "2026/10/29b.html", "令和８年１０月２９日", "北朝鮮は、本日１２時３６分頃、弾道ミサイルを発射しました。最高高度約５０ｋｍ程度で、約２５０ｋｍ程度飛翔しました。")
        for more in (1, 2, 5):
            out = B.build([said], [cns("2026-10-29", "12:36")] + [cns("2026-10-29", "14:00", series=i) for i in range(more)], B.load_sites())
            e = out["events"][0]
            self.assertEqual((e["shots"], e["shots_text"], e["min_shots"], len(e["launches"])), (None, None, more + 1, more + 1))
            self.assertEqual(validate_event({k: v for k, v in e.items() if k != "source"}), [])

    def test_added_salvo_cites_the_release_that_tells_it(self):
        """本文が述べた時刻（「７時２３分頃」「８時台」）の斉射は防衛省の発表も出典に入れ、述べていなければ CNS だけ。"""
        said = release(NEWS + "2024/09/18b.html", "令和６年９月１８日",
                       "本日６時５３分頃及び７時２３分頃並びに９時台、北朝鮮内陸部から発射された北朝鮮による複数発の弾道ミサイル発射事案については、分析中です。")
        rows = B.build([said], [cns("2024-09-18", t, series=i) for i, t in enumerate(("06:53", "07:23", "09:40", "11:00"))], B.load_sites())["launches"]
        self.assertEqual({r["time_jst"]["v"]: [s["org"][:3] for s in r["sources"]] for r in rows},
                         {"06:53": ["防衛省"], "07:23": ["防衛省", "CNS"], "09:40": ["防衛省", "CNS"], "11:00": ["CNS"]})
        self.assertEqual({r["kind_text"] for r in rows if r["time_jst"]["v"] in ("07:23", "09:40")}, {"弾道ミサイル"})
        self.assertEqual(B.said_times("公表は１６時８分\n本日８時台、発射しました。\n総理には、９時５分に発射を報告しました。\n１０時０分頃、発射しました。"), [(480, 539)])

    def test_stated_number_is_not_changed(self):
        e, rows = self.apart("１発")
        self.assertEqual((e["shots"], e["mod_shots"], len(rows)), (1, 1, 1))
        e, rows = self.apart("少なくとも１発", shots={"2022-11-02": 1})             # 防衛省の表が 1 発と言い切った回
        self.assertEqual((e["shots"], e["mod_shots"], len(rows)), (1, 1, 1))

    def test_hour_wording_is_not_paired_with_another_salvo(self):
        """「16時台」の発に、朝の斉射の発射地を入れない。"""
        said = release(NEWS + "2022/11/02e.html", "令和４年１１月２日", "北朝鮮は、本日１６時台、少なくとも１発の弾道ミサイルを発射しました。最高高度約５０ｋｍ程度で飛翔しました。")
        rows = B.build([said], [cns("2022-11-02", "06:51")], B.load_sites())["launches"]
        self.assertEqual([(r["time_jst"]["v"], r["time_text"], r["site"]["key"]) for r in rows], [("06:51", None, "sohae"), (None, "16時台", None)])

    def test_type_of_the_day_is_for_the_rows_of_the_ministry(self):
        t = {"date": "2022-11-02", "time": None, "text": "短距離弾道ミサイル", "class": "SRBM", "key": None}
        self.assertEqual([r["missile"]["text"] for r in self.apart("複数発", types=[t])[1]], [None, None, "短距離弾道ミサイル"])

    def test_certain_wording_wins_over_a_flash_listed_later(self):
        a = release(NEWS + "2026/04/19b.html", "令和８年４月１９日", "北朝鮮は、本日、複数の弾道ミサイルを発射しました。")
        b = release(NEWS + "2026/04/19c.html", "令和８年４月１９日", "先ほど発射された弾道ミサイルの可能性があるものは、すでに落下したと推定されます。")
        out = self.build([a, b], [cns("2026-04-19", "06:10")])
        self.assertEqual([(r["kind_certain"], r["kind_text"]) for r in out["launches"]], [(True, "弾道ミサイル")])

    def test_zone_wording_is_not_a_landing_area(self):
        for said, want in (("落下したのは、我が国の排他的経済水域（ＥＥＺ）外と推定されます。", None),
                           ("落下したのは、北朝鮮東岸の日本海であり、我が国の排他的経済水域（ＥＥＺ）外と推定されます。", "北朝鮮東岸の日本海")):
            r = release(NEWS + "2021/03/25c.html", "令和３年３月２５日", "北朝鮮は、本日７時４分頃、１発の弾道ミサイルを発射しました。" + said)
            self.assertEqual((r["launches"][0]["impact"]["area_text"], r["launches"][0]["impact"]["eez"]), (want, "外"))

    def test_two_launches_in_the_same_minute_stay_two(self):
        said = release(NEWS + "2024/03/18b.html", "令和６年３月１８日", "北朝鮮は本日７時台から８時台、３発の弾道ミサイルを発射しました。",
                       "① ７時４４分頃発射し、約３５０ｋｍ程度飛翔。", "② ７時４４分頃発射し、約３５０ｋｍ程度飛翔。", "③ ８時２１分頃発射し、約３５０ｋｍ程度飛翔。")
        again = dict(said, url=NEWS + "2024/03/18c.html")
        out = self.build([said, again], [])
        self.assertEqual([r["time_jst"]["v"] for r in out["launches"]], ["07:44", "07:44", "08:21"])
        self.assertEqual({len(r["sources"]) for r in out["launches"]}, {2})      # 続報の同じ発は 1 つにまとめる

    def test_shots_of_the_table(self):
        said = release(NEWS + "2021/10/19d.html", "令和３年１０月１９日", "北朝鮮は、本日１０時１５分頃、２発の弾道ミサイルを発射しました。うち１発は、約６００ｋｍ程度飛翔しました。")
        cs = [cns("2021-10-19", "10:17", rng=590)]
        out = self.build([said], cs, shots={"2021-10-19": 1})
        e, r = out["events"][0], out["launches"][0]
        self.assertEqual((e["shots"], e["min_shots"], e["shots_text"], len(out["launches"])), (1, 1, "2発", 1))
        self.assertEqual((r["range_km"]["v"], r["range_km"]["basis"], r["bearing_deg"]["basis"]), (600, "published", "cns"))
        self.assertEqual(self.build([said], cs + cs, shots={"2021-10-19": 3})["events"][0]["shots"], 3)

    def test_rows_without_values_are_dropped_first_when_the_table_has_fewer(self):
        said = release(NEWS + "2021/10/19d.html", "令和３年１０月１９日", "北朝鮮は、本日、２発の弾道ミサイルを発射しました。",
                       "① １０時１５分頃発射。", "② 約６００ｋｍ程度飛翔。")
        said["launches"][0]["time_jst"] = {"v": None, "basis": None}
        out = self.build([said], [], shots={"2021-10-19": 1})
        self.assertEqual([(r["id"], r["range_km"]["v"]) for r in out["launches"]], [("2021-10-19-a-1", 600)])

    def test_kind_follows_the_release(self):
        for said, want in (("昨日（４月１６日）、北朝鮮は、何らかのミサイルを発射したと考えられます。", (False, "何らかのミサイル")),
                           ("昨日（４月１６日）、北朝鮮から弾道ミサイルの可能性があるものが発射されました。", (False, "弾道ミサイルの可能性があるもの")),
                           ("昨日（４月１６日）、北朝鮮は弾道ミサイルを発射しました。", (True, "弾道ミサイル"))):
            out = self.build([release(NEWS + "2022/04/17a.html", "令和４年４月１７日", said)], [cns("2022-04-16", "18:00")])
            self.assertEqual([(r["kind_certain"], r["kind_text"]) for r in out["launches"]], [want], said)

    def test_pdf_lines_are_joined_into_paragraphs(self):
        text = "（お知らせ）\n\n     令和２年３月２９日\n     防   衛   省\n\n\n１．本日６時１０分頃、北朝鮮の東岸より、２発の弾道ミサイルとみ\n られるものが発射され、最大約２５\n ０ｋｍ程度飛翔した。\n\n２．総理には、\n ① 情報収集\n   を行う\n\x0c"
        self.assertEqual(B.pdf_paragraphs(text), ["（お知らせ）", "令和２年３月２９日", "防 衛 省",
                         "１．本日６時１０分頃、北朝鮮の東岸より、２発の弾道ミサイルとみられるものが発射され、最大約２５０ｋｍ程度飛翔した。",
                         "２．総理には、", "① 情報収集を行う"])


class TestOfficialTypes(unittest.TestCase):
    """防衛省の弾種の表（nk/source/mod_types.json）。"""

    SPECS = {"missiles": [{"key": "kn-25", "class": "SRBM"}, {"key": "hwasong-15", "class": "ICBM"},
                          {"key": "hwasong-17", "class": "ICBM"}, {"key": "hwasong-11e", "class": "MRBM"}], "launchers": []}

    def one(self, key, *types, parsed=(), day="2022-03-24"):
        out = B.build(list(parsed), [cns(day, "14:34", missile=key)], B.load_sites(), self.SPECS, list(types))
        for r in out["launches"]:
            self.assertEqual(validate_launch(r), [], r["id"])
        return out

    def t(self, key=None, cls=None, text="原文", time=None, date="2022-03-24"):
        return {"date": date, "time": time, "text": text, "class": cls, "key": key}

    def test_order_of_key_and_class(self):
        def m(out):
            x = out["launches"][0]["missile"]
            return x["key"], x["id_basis"], x["class"], x["class_basis"], x["text"]
        self.assertEqual(m(self.one("kn-25")), ("kn-25", "cns", "SRBM", "cns", None))
        self.assertEqual(m(self.one(None)), (None, None, None, None, None))
        self.assertEqual(m(self.one(None, self.t("kn-25", "SRBM"))), ("kn-25", "official", "SRBM", "official", "原文"))
        self.assertEqual(m(self.one("kn-25", self.t(None, "SRBM"))), ("kn-25", "cns", "SRBM", "official", "原文"))
        self.assertEqual(m(self.one("kn-25", self.t())), ("kn-25", "cns", "SRBM", "cns", "原文"))
        self.assertEqual(m(self.one("hwasong-11e", self.t(None, "SRBM"))), (None, None, "SRBM", "official", "原文"))   # 区分が食い違う

    def test_difference_from_cns_is_in_the_crosscheck(self):
        said = release(NEWS + "2022/03/24a.html", "令和４年３月２４日", "北朝鮮は、本日１４時３３分頃、１発の弾道ミサイルを発射しました。")
        out = self.one("hwasong-15", self.t("hwasong-17", "ICBM"), parsed=[said])
        self.assertIn({"field": "missile", "seq": 1, "mod": "hwasong-17", "cns": "hwasong-15"}, out["crosscheck"][0]["diffs"])
        self.assertEqual(out["crosscheck"][0]["status"], "値の差")
        out = self.one("hwasong-11e", self.t(None, "SRBM"), parsed=[said])
        self.assertIn({"field": "missile", "seq": 1, "mod": "SRBM", "cns": "hwasong-11e"}, out["crosscheck"][0]["diffs"])

    def test_row_with_a_time_goes_to_that_launch_and_unmatched_rows_are_returned(self):
        cs = [cns("2022-10-06", "06:00"), cns("2022-10-06", "06:15")]
        types = [self.t("kn-25", "SRBM", time="06:00", date="2022-10-06"), self.t("hwasong-17", "ICBM", time="07:00", date="2022-10-06"),
                 self.t(None, "SRBM", date="2022-10-07")]
        out = B.build([], cs, B.load_sites(), self.SPECS, types)
        self.assertEqual([r["missile"]["key"] for r in out["launches"]], ["kn-25", None])
        self.assertEqual([(x["date"], x["time"]) for x in out["mod_types_unmatched"]], [("2022-10-06", "07:00"), ("2022-10-07", None)])

    def test_copy_of_the_table_is_well_formed(self):
        doc = json.loads((ROOT / "nk" / "source" / "mod_types.json").read_text(encoding="utf-8"))
        table = {m["key"]: m["class"] for m in SP.load()["missiles"]}
        self.assertTrue(doc["source"]["url"].startswith("https://www.mod.go.jp/"))
        seen = set()
        for r in doc["rows"]:
            self.assertEqual(set(r), {"date", "time", "text", "class", "key"})
            self.assertTrue(r["text"])
            if r["key"]:
                self.assertEqual(table[r["key"]], r["class"], r)
            self.assertNotIn((r["date"], r["time"]), seen)
            seen.add((r["date"], r["time"]))


class TestPastDates(unittest.TestCase):
    """過去の発表（変わらない事実）：発の日付は本文が書く発射の日、回の日付は 1 発目の発射の日。"""

    def test_dates_of_past_events(self):
        from nk.mod_collect import merge_editions
        ev = {e["id"]: e for e in merge_editions(B.load_releases())}
        for day, times in (("2022-01-17", ["08:49", "08:52"]), ("2022-02-27", ["07:51"]), ("2022-03-05", ["08:47"]),
                           ("2023-07-24", ["23:54", "23:59"]), ("2023-08-30", ["23:38", "23:46"]), ("2023-11-21", ["22:43"]),
                           ("2023-12-17", ["22:37"]), ("2024-05-27", ["22:43"])):
            rows = ev[f"{day}-a"]["rows"]
            self.assertEqual([(r["date"], r["time_jst"]["v"]) for r in rows], [(day, t) for t in times][:len(rows)], day)
        self.assertEqual(len(ev["2023-07-24-a"]["editions"]), 2)
        self.assertIn("2022-04-16-a", ev)                              # 「昨日（４月１６日）」
        for gone in ("2023-07-25-a", "2024-05-28-a", "2022-04-17-a"):
            self.assertNotIn(gone, ev)
        for e in ev.values():                                          # 回と日が違うのは、日付をまたぐ回の 2 発目以降だけ
            if e["rows"]:
                self.assertEqual(e["rows"][0]["date"], e["date"], e["id"])


class TestPastShots(unittest.TestCase):
    """過去の回の発数（変わらない事実）。"""

    def test_shots_of_past_events(self):
        out = B.build(B.load_releases(), [], B.load_sites(), None, None, B.load_shots())
        ev = {e["date"]: e for e in out["events"]}
        for day, shots in (("2020-03-09", 2), ("2020-03-21", 2), ("2020-03-29", 2), ("2021-09-15", 2), ("2021-10-19", 1),
                           ("2022-06-05", 8), ("2024-03-18", 3)):
            self.assertEqual(ev[day]["shots"], shots, day)
        self.assertIn("2発", ev["2021-10-19"]["shots_text"])
        r, = [r for r in out["launches"] if r["date"] == "2021-10-19"]
        self.assertEqual(r["range_km"]["v"], 600)
        self.assertEqual(sum(r["date"] == "2024-03-18" for r in out["launches"]), 3)


class TestLaunchDay(unittest.TestCase):
    def days(self, *releases):
        from nk.mod_collect import merge_editions
        return [(e["id"], [(r["date"], r["time_jst"]["v"]) for r in e["rows"]]) for e in merge_editions(list(releases))]

    def test_day_written_in_the_text(self):
        for said, want in (("北朝鮮は、１７日８時４９分頃、１発の弾道ミサイルを発射しました。", "2022-01-17"),
                           ("北朝鮮は１月１７日２３時１０分頃、１発の弾道ミサイルを発射しました。", "2022-01-17"),
                           ("北朝鮮は、昨日２２時４３分頃、１発の弾道ミサイルを発射しました。", "2022-01-17"),
                           ("北朝鮮は、３１日２２時４３分頃、１発の弾道ミサイルを発射しました。", "2021-12-31"),
                           ("北朝鮮は、１２月３１日２２時４３分頃、１発の弾道ミサイルを発射しました。", "2021-12-31"),
                           ("北朝鮮は、本日８時４９分頃、１発の弾道ミサイルを発射しました。", "2022-01-18"),
                           ("北朝鮮は、８時４９分頃、１発の弾道ミサイルを発射しました。", "2022-01-18")):
            day = "2022-01-01" if "３１日" in said else "2022-01-18"
            head = "令和４年１月１日" if "３１日" in said else "令和４年１月１８日"
            got = self.days(release(NEWS + day.replace("-", "/") + "a.html", head, said))
            self.assertEqual([(d, x[0][0]) for d, x in got], [(want + "-a", want)], said)

    def test_no_day_in_the_text_takes_the_event_day(self):
        r = release(NEWS + "2022/01/18a.html", "令和４年１月１８日", "北朝鮮は、８時４９分頃、１発の弾道ミサイルを発射しました。", event_date="2022-01-17")
        self.assertEqual(self.days(r), [("2022-01-17-a", [("2022-01-17", "08:49")])])

    def test_earlier_launch_named_first_is_not_taken(self):
        """前の発射に触れてから当日の発射を述べる文：日も時刻も、当日の発射の物を採る。"""
        for said in ("北朝鮮は、昨日に引き続き、本日７時１０分頃、１発の弾道ミサイルを発射しました。",
                     "北朝鮮は、１２月９日１６時２７分頃の発射に続き、本日７時１０分頃、１発の弾道ミサイルを発射しました。",
                     "昨日の２発の弾道ミサイルの発射に続いて、北朝鮮は、本日７時１０分頃、１発の弾道ミサイルを発射しました。",
                     "北朝鮮は、昨日１６時２７分頃の発射に加え、１０日７時１０分頃、１発の弾道ミサイルを発射しました。",
                     "昨日も発射がありましたが、北朝鮮は、本日７時１０分頃、１発の弾道ミサイルを発射しました。"):
            r = release(NEWS + "2026/12/10a.html", "令和８年１２月１０日", said)
            self.assertEqual(self.days(r), [("2026-12-10-a", [("2026-12-10", "07:10")])], said)
            self.assertEqual(r["shots"], 1, said)

    def test_event_over_midnight(self):
        r = release(NEWS + "2027/01/06a.html", "令和９年１月６日", "北朝鮮は、１月５日２３時５０分頃から、２発の弾道ミサイルを発射しました。",
                    "① １月５日２３時５０分頃発射し、約３００ｋｍ程度飛翔。", "② １月６日０時１０分頃発射し、約３００ｋｍ程度飛翔。")
        self.assertEqual(self.days(r), [("2027-01-05-a", [("2027-01-05", "23:50"), ("2027-01-06", "00:10")])])


class TestPlaces(unittest.TestCase):
    def test_places(self):
        sites = B.load_sites()
        shots = {"pyongyang": 9, "sunan": 3, "chunghwa": 2, "ryokpo": 2, "baegun": 1, "kusong": 4, "wonsan": 5}
        launches = [{"site": {"key": k}} for k, n in shots.items() for _ in range(n)] + [{"site": {"key": None}}]
        places = B.places(launches, sites)
        by = {s: p for p in places for s in p["sites"]}
        self.assertEqual(sorted(by), sorted(sites))
        self.assertEqual(sum(len(p["sites"]) for p in places), len(sites))    # どの地点もちょうど 1 つ
        for a, b, key in (("pyongyang", "sunan", "pyongyang"), ("chunghwa", "ryokpo", "chunghwa"), ("baegun", "kusong", "kusong")):
            self.assertIs(by[a], by[b])
            self.assertEqual(by[a]["key"], key)                               # 発の多い方。同数なら鍵の順
            self.assertEqual((by[a]["name"], by[a]["lat"], by[a]["lon"]), (sites[key]["name_ja"], sites[key]["lat"], sites[key]["lon"]))
        self.assertEqual(by["wonsan"]["sites"], ["wonsan"])
        self.assertEqual(by["samsok-test"]["sites"], ["samsok-test"])          # 発の無い地点はつながない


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
            self.assertIn(e["source"], ("mod", "cns", "jcs"))
            self.assertEqual(validate_event({k: v for k, v in e.items() if k != "source"}), [], e["id"])
            if e["source"] == "cns":
                self.assertEqual(e["cns_shots"], e["shots"], e["id"])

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
