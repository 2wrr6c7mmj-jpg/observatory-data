import datetime as dt
import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from estimates import history, judge

D = dt.date.fromisoformat
FIX = Path(__file__).parent / "fixtures" / "estimates" / "items"
STRAITS = {"tsushima", "miyako", "yonaguni_iriomote", "yonaguni_taiwan", "osumi", "soya"}
SITES = {"ZJG", "SYL"}
URL = "https://www.mod.go.jp/js/pdf/{}.pdf"


def item(**kw):
    base = {"id": "2026-12-09-ru339-return", "created": "2026-12-09T09:30:00+09:00", "trigger": ["2026/p20261207_01"],
            "nation": "RU", "hulls": ["339"], "title": "t", "estimate": "e",
            "basis": [{"text": "b", "url": "https://www.mod.go.jp/js/pdf/2026/p20261207_01.pdf"}], "confidence": "中",
            "check": {"type": "transit", "hulls": ["339"], "match": "any", "straits": ["yonaguni_iriomote", "miyako"],
                      "toward": "東シナ海", "from": "2026-12-20", "to": "2027-02-28"}}
    base.update(kw)
    return base


def chk(**kw):
    c = dict(item()["check"])
    c.update(kw)
    return c


def passage(sid, date, strait, frm, to, hulls, nation="RU", rel=None, **kw):
    rel = rel or f"2026/p{date.replace('-', '')}_0{sid % 10}"
    return dict(sighting_id=sid, release_id=rel, nation=nation, date=date, strait=strait, strait_jp=strait,
                waters_from=frm, waters_to=to, hulls=hulls, units=" / ".join(f"艦({h})" for h in hulls.split()),
                activity=None, url=URL.format(rel), has_aor=0, has_cv=0, has_agi=0, **kw)


def scene(utc, n, site="ZJG"):
    return dict(acquired_utc=utc, date=judge.scene_date(utc), warship_median=n, p10=n - 2, p90=n + 2,
                mask_version=f"{site}-land-v2", est2_version="est-2.1", file=f"https://example.org/{site}.csv")


class Validate(unittest.TestCase):
    def errs(self, it, name="2026-12-09-ru339-return"):
        return judge.validate(it, STRAITS, SITES, name)

    def test_a_good_item_has_no_error(self):
        self.assertEqual(self.errs(item()), [])

    def test_fixtures_are_valid_against_the_real_straits_and_sites(self):
        files = sorted(FIX.glob("*.json"))
        self.assertGreaterEqual(len(files), 2)
        for p in files:
            self.assertEqual(judge.validate(json.loads(p.read_text(encoding="utf-8")), judge.strait_keys(),
                                            set(judge.site_keys()), p.stem), [], p.name)

    def test_missing_and_unknown_fields(self):
        it = item()
        del it["basis"], it["confidence"]
        it["extra"] = 1
        e = self.errs(it)
        self.assertIn("missing basis", e)
        self.assertIn("missing confidence", e)
        self.assertIn("unknown field extra", e)

    def test_id_must_be_the_file_name_and_created_jst(self):
        e = self.errs(item(created="2026-12-09T00:30:00Z"), "other-name")
        self.assertTrue(any("file name" in x for x in e))
        self.assertTrue(any("+09:00" in x for x in e))

    def test_unknown_strait_basin_and_reversed_period(self):
        e = self.errs(item(check=chk(straits=["kanmon"], toward="黄海", **{"from": "2027-03-01"})))
        self.assertTrue(any("unknown strait 'kanmon'" in x for x in e))
        self.assertTrue(any("toward" in x for x in e))
        self.assertTrue(any("is after to" in x for x in e))

    def test_sat_count_needs_known_sites_and_a_baseline_for_change(self):
        c = {"type": "sat_count", "sites": ["ZJG", "XXX"], "op": "change>=", "value": 2, "from": "2026-12-10", "to": "2026-12-20"}
        e = self.errs(item(check=c))
        self.assertTrue(any("unknown site 'XXX'" in x for x in e))
        self.assertTrue(any("baseline_date" in x for x in e))
        c.update(sites=["ZJG"], baseline_date="2026-12-12")
        self.assertTrue(any("before from" in x for x in self.errs(item(check=c))))
        c.update(baseline_date="2026-12-01", op="==")
        self.assertTrue(any("op" in x for x in self.errs(item(check=c))))

    def test_bad_basis_url_and_confidence(self):
        e = self.errs(item(basis=[{"text": "x", "url": "mod.go.jp"}], confidence="大"))
        self.assertTrue(any(x.startswith("basis") for x in e))
        self.assertTrue(any(x.startswith("confidence") for x in e))


class LoadItems(unittest.TestCase):
    def test_a_broken_item_is_skipped_and_the_rest_are_kept(self):
        with tempfile.TemporaryDirectory() as d:
            for p in FIX.glob("*.json"):
                shutil.copy(p, d)
            Path(d, "2026-12-10-broken.json").write_text("{not json", encoding="utf-8")
            Path(d, "2026-12-10-bad-check.json").write_text(json.dumps(item(id="2026-12-10-bad-check",
                                                                            check=chk(straits=["nowhere"]))), encoding="utf-8")
            Path(d, "2026-12-10-orphan.json").write_text(json.dumps(item(id="2026-12-10-orphan",
                                                                         supersedes="2026-01-01-none")), encoding="utf-8")
            good, bad = judge.load_items(Path(d), judge.strait_keys(), set(judge.site_keys()))
        self.assertEqual(sorted(i["id"] for i in good), ["2026-12-09-ru339-return", "2026-12-09-zjg-count"])
        self.assertEqual(sorted(b["file"] for b in bad),
                         ["2026-12-10-bad-check.json", "2026-12-10-broken.json", "2026-12-10-orphan.json"])


class Transit(unittest.TestCase):
    TRIG = passage(1, "2026-12-04", "yonaguni_iriomote", "東シナ海", "太平洋", "339", rel="2026/p20261207_01")

    def judge(self, rows, today, **kw):
        return judge.judge(item(**kw), {"passages": [self.TRIG] + rows}, D(today))

    def test_hit_in_the_period(self):
        r = self.judge([passage(2, "2027-01-20", "miyako", "太平洋", "東シナ海", "339 343")], "2027-01-25")
        self.assertEqual(r["status"], "hit")
        self.assertEqual(r["evidence"][0]["url"], URL.format("2026/p20270120_02"))

    def test_open_until_the_grace_after_the_end_then_miss(self):
        self.assertEqual(self.judge([], "2027-03-03")["status"], "open")   # to + 3 days
        r = self.judge([], "2027-03-04")
        self.assertEqual((r["status"], r["due"]), ("miss", "2027-03-03"))

    def test_a_match_before_the_period_is_a_miss_on_timing(self):
        r = self.judge([passage(2, "2026-12-12", "miyako", "太平洋", "東シナ海", "339"),
                        passage(3, "2027-01-20", "miyako", "太平洋", "東シナ海", "339")], "2027-01-25")
        self.assertEqual(r["status"], "miss")
        self.assertIn("時期", r["reason"])

    def test_wrong_strait_direction_navy_or_trigger_does_not_count(self):
        rows = [passage(2, "2027-01-10", "tsushima", "東シナ海", "日本海", "339"),       # strait not listed
                passage(3, "2027-01-11", "miyako", "東シナ海", "太平洋", "339"),         # heading out
                passage(4, "2027-01-12", "miyako", "太平洋", "東シナ海", "339", nation="CN")]
        self.assertEqual(self.judge(rows, "2027-01-25")["status"], "open")

    def test_match_all_needs_every_hull_in_one_passage(self):
        c = chk(hulls=["339", "343"], match="all")
        self.assertEqual(self.judge([passage(2, "2027-01-20", "miyako", "太平洋", "東シナ海", "339")], "2027-03-10",
                                    check=c)["status"], "miss")
        self.assertEqual(self.judge([passage(2, "2027-01-20", "miyako", "太平洋", "東シナ海", "339 343")], "2027-01-21",
                                    check=c)["status"], "hit")

    def test_no_transit(self):
        c = chk(type="no_transit")
        self.assertEqual(self.judge([], "2027-03-01", check=c)["status"], "open")
        self.assertEqual(self.judge([], "2027-03-04", check=c)["status"], "hit")
        self.assertEqual(self.judge([passage(2, "2027-01-20", "miyako", "太平洋", "東シナ海", "339")], "2027-01-21",
                                    check=c)["status"], "miss")


class SatCount(unittest.TestCase):
    SAT = {"ZJG": [scene("2026-12-01T10:48:44Z", 20), scene("2026-12-11T10:48:44Z", 16), scene("2026-12-14T10:41:00Z", 15)],
           "SYL": [scene("2026-12-01T10:48:15Z", 7, "SYL"), scene("2026-12-13T10:48:15Z", 5, "SYL")]}

    def run_check(self, today, sat=None, **c):
        base = {"type": "sat_count", "sites": ["ZJG"], "op": "<=", "value": 16, "from": "2026-12-10", "to": "2026-12-25"}
        base.update(c)
        return judge.judge(item(check=base), {"sat": sat or self.SAT}, D(today))

    def test_first_new_scene_decides(self):
        r = self.run_check("2026-12-12")
        self.assertEqual((r["status"], r["value"]), ("hit", 16))
        self.assertEqual(r["evidence"][0]["acquired_utc"], "2026-12-11T10:48:44Z")
        self.assertEqual(self.run_check("2026-12-12", op=">=", value=17)["status"], "miss")

    def test_sites_are_summed_when_all_have_a_scene(self):
        r = self.run_check("2026-12-20", sites=["ZJG", "SYL"], op=">=", value=21)
        # SYL's first scene is 12-13; ZJG's latest by then is 12-11 (16) -> 21
        self.assertEqual((r["status"], r["value"]), ("hit", 21))

    def test_change_from_the_baseline(self):
        r = self.run_check("2026-12-20", op="change<=", value=-3, baseline_date="2026-12-01")
        self.assertEqual((r["status"], r["value"]), ("hit", -4))
        self.assertEqual(self.run_check("2026-12-20", op="change<=", value=-3, baseline_date="2026-11-30")["status"], "void")

    def test_no_scene_is_open_then_void(self):
        sat = {"ZJG": [scene("2026-12-01T10:48:44Z", 20)]}
        self.assertEqual(self.run_check("2026-12-20", sat=sat)["status"], "open")
        self.assertEqual(self.run_check("2026-12-29", sat=sat)["status"], "void")

    def test_a_site_without_a_scene_waits_then_the_others_decide(self):
        sat = {"ZJG": self.SAT["ZJG"], "SYL": [scene("2026-12-01T10:48:15Z", 7, "SYL")]}
        self.assertEqual(self.run_check("2026-12-20", sat=sat, sites=["ZJG", "SYL"])["status"], "open")
        r = self.run_check("2026-12-29", sat=sat, sites=["ZJG", "SYL"], op="<=", value=15)
        self.assertEqual((r["status"], r["value"]), ("hit", 15))  # ZJG's latest in the period
        self.assertIn("SYL", r["reason"])

    def test_scene_date_is_jst(self):
        self.assertEqual(judge.scene_date("2026-12-09T16:00:00Z"), "2026-12-10")


class Summary(unittest.TestCase):
    def test_rate_leaves_out_void_open_and_superseded(self):
        rows = [dict(item(), result={"status": s}) for s in ("hit", "hit", "miss", "void", "open", "superseded")]
        s = judge.summary(rows)
        self.assertEqual((s["all"]["judged"], s["all"]["hit_rate"]), (3, 0.667))
        self.assertEqual(s["by_type"]["sat_count"]["hit_rate"], None)

    def test_superseded_keeps_its_own_judgement(self):
        a, b = item(), item(id="2026-12-15-ru339-return-2", supersedes="2026-12-09-ru339-return")
        data = {"passages": [], "sat": {}, "round_trips": [], "sightings": []}
        out = {r["id"]: r["result"] for r in judge.score_all([a, b], data, D("2027-03-10"))}
        self.assertEqual(out["2026-12-09-ru339-return"]["status"], "superseded")
        self.assertEqual(out["2026-12-09-ru339-return"]["judged"], "miss")
        self.assertEqual(out["2026-12-15-ru339-return-2"]["status"], "miss")


def trip(out_sid, in_sid, od, ost, idt, ist, days, nation="RU", units="艦(339)", direction="進出→帰投"):
    return dict(method="stated", out_sighting=str(out_sid), in_sighting=str(in_sid), out_date=od, out_strait=ost,
                out_strait_jp=ost, in_date=idt, in_strait=ist, in_strait_jp=ist, days_away=str(days), direction=direction,
                nation=nation, units=units, with_aor="0", has_cv="0", out_release="r", in_release="r",
                in_url="https://www.mod.go.jp/js/pdf/x.pdf", shared_hulls="")


class History(unittest.TestCase):
    def data(self):
        ps = [passage(10, "2026-02-16", "yonaguni_iriomote", "東シナ海", "太平洋", "333 343"),
              passage(11, "2026-04-22", "yonaguni_iriomote", "太平洋", "東シナ海", "333 343"),
              passage(12, "2025-03-01", "yonaguni_iriomote", "東シナ海", "太平洋", "548"),
              passage(13, "2025-04-20", "miyako", "太平洋", "東シナ海", "548"),
              passage(14, "2025-11-01", "yonaguni_iriomote", "東シナ海", "太平洋", "339"),
              passage(15, "2025-12-10", "yonaguni_iriomote", "太平洋", "東シナ海", "339"),
              passage(1, "2026-12-02", "tsushima", "日本海", "東シナ海", "339"),
              passage(2, "2026-12-04", "yonaguni_iriomote", "東シナ海", "太平洋", "339", pla_ex_offset=3, pla_ex_name="X")]
        rt = [trip(10, 11, "2026-02-16", "yonaguni_iriomote", "2026-04-22", "yonaguni_iriomote", 65),
              trip(12, 13, "2025-03-01", "yonaguni_iriomote", "2025-04-20", "miyako", 50),
              trip(14, 15, "2025-11-01", "yonaguni_iriomote", "2025-12-10", "yonaguni_iriomote", 39),
              trip(1, 2, "2026-12-02", "tsushima", "2026-12-04", "yonaguni_iriomote", 2, direction="継続")]
        sights = [dict(sighting_id=99, release_id="2026/p20261207_01", nation="RU", date="2026-12-05", time="10:00",
                       place="宮古島の南約100km", lat=None, lon=None, heading="東進", activity="発着艦", activity_count=None,
                       text="ヘリの発着艦を確認した。", url=URL.format("2026/p20261207_01"), units="艦(339)", hulls="339")]
        ctx = [dict(date_start="2026-12-10", date_end="2026-12-12", actor="CN", category="exercise", name="演習A",
                    region="taiwan", notes="", source_url="https://example.org/a"),
               dict(date_start="2026-10-01", date_end="2026-10-02", actor="CN", category="exercise", name="遠い",
                    region="taiwan", notes="", source_url="https://example.org/b")]
        news = [dict(date="2026-12-05", nation="RU", hulls="339", title="報道", reporter="MEDIA", strait="luzon",
                     units="艦(339)", url="https://example.org/n")]
        return {"passages": ps, "round_trips": rt, "sightings": sights, "context": ctx, "exercises": [], "news": news}

    def test_history_newest_first_with_sightings_and_pairs(self):
        h = history.history({"339"}, "RU", self.data(), D("2026-12-09"))
        self.assertEqual([(r["kind"], r["date"]) for r in h],
                         [("sighting", "2026-12-05"), ("passage", "2026-12-04"), ("passage", "2026-12-02")])
        self.assertEqual(h[1]["pairs"][0]["direction"], "継続")
        self.assertEqual(h[0]["activity"], "発着艦")

    def test_open_leg_counts_days_out(self):
        o = history.open_leg({"339"}, "RU", self.data(), D("2026-12-09"))
        self.assertEqual((o["since"], o["days_out"], o["strait"]), ("2026-12-04", 5, "yonaguni_iriomote"))
        d = self.data()
        d["round_trips"].append(trip(2, 20, "2026-12-04", "yonaguni_iriomote", "2027-01-10", "miyako", 37))
        self.assertIsNone(history.open_leg({"339"}, "RU", d, D("2026-12-09")))

    def test_base_rates_from_like_trips(self):
        b = history.bundle({"339"}, "RU", self.data(), D("2026-12-09"))["base_rates"]
        self.assertEqual(b["reference"]["date"], "2026-12-04")
        self.assertEqual(b["days_to_return"], {"n": 3, "median": 50, "p25": 44.5, "p75": 57.5, "min": 39, "max": 65})
        self.assertEqual(b["return_straits"][0], {"strait_jp": "yonaguni_iriomote", "n": 2, "share": 0.667})
        self.assertEqual(b["same_season"]["n"], 1)          # 2025-11-01 is within a month of December
        self.assertEqual([x["out_date"] for x in b["same_hulls"]], ["2025-11-01"])
        self.assertTrue(b["examples"][0]["out_url"].startswith("https://www.mod.go.jp/"))

    def test_context_news_and_season(self):
        b = history.bundle({"339"}, "RU", self.data(), D("2026-12-09"))
        self.assertEqual([e["name"] for e in b["context"]["events"]], ["演習A"])
        self.assertEqual(b["context"]["events"][0]["offset"], 6)
        self.assertEqual(b["context"]["nearest_in_passages"]["pla_ex"], {"offset": 3, "name": "X"})
        self.assertEqual([n["url"] for n in b["news"]], ["https://example.org/n"])
        s = b["season"]
        self.assertEqual((s["strait"], s["years"], s["this_month"]), ("yonaguni_iriomote", [2021, 2025], 1))

    def test_groups_join_ships_named_in_one_release(self):
        d = self.data()
        d["passages"].append(passage(3, "2026-12-01", "tsushima", "日本海", "東シナ海", "343 335",
                                     rel="2026/p20261202_01"))
        gs = sorted((n, sorted(h)) for n, h in history.groups(d, D("2026-12-09")))
        self.assertEqual(gs, [("RU", ["335", "339", "343"])])  # 339 shares the 12-02 release

    def test_tracks_link_estimates(self):
        scored = [dict(item(), result={"status": "open"})]
        t = history.tracks(self.data(), D("2026-12-09"), scored)
        self.assertEqual([(g["id"], g["estimates"]) for g in t["groups"]], [("RU-339", ["2026-12-09-ru339-return"])])


class Run(unittest.TestCase):
    def test_run_writes_every_file_and_skips_broken_items(self):
        with tempfile.TemporaryDirectory() as d:
            items = Path(d) / "items"
            items.mkdir()
            for p in FIX.glob("*.json"):
                shutil.copy(p, items)
            (items / "2026-12-10-broken.json").write_text("[", encoding="utf-8")
            data = History().data()
            data["sat"] = {"ZJG": [scene("2026-12-01T10:48:44Z", 20), scene("2026-12-11T10:48:44Z", 16)]}
            old = (judge.ITEMS, judge.load_data)
            judge.ITEMS, judge.load_data = items, lambda: data
            try:
                buf = io.StringIO()
                with redirect_stdout(buf):
                    judge.run(D("2026-12-12"), out=Path(d) / "out")
            finally:
                judge.ITEMS, judge.load_data = old
            out = {p.name: json.loads(p.read_text(encoding="utf-8")) for p in (Path(d) / "out").glob("*.json")}
        self.assertIn("::warning title=estimates::2026-12-10-broken.json", buf.getvalue())
        self.assertEqual(sorted(out), ["estimates.json", "status.json", "summary.json", "tracks.json"])
        res = {i["id"]: i["result"]["status"] for i in out["estimates.json"]["items"]}
        self.assertEqual(res, {"2026-12-09-ru339-return": "open", "2026-12-09-zjg-count": "hit"})
        self.assertEqual(out["status.json"]["invalid"][0]["file"], "2026-12-10-broken.json")
        self.assertEqual(out["summary.json"]["all"]["hit_rate"], 1.0)
        ru = next(i for i in out["estimates.json"]["items"] if i["nation"] == "RU")
        self.assertEqual(ru["auto"]["open_leg"]["days_out"], 8)

    def test_meta_describes_every_file_and_status(self):
        meta = json.loads((judge.OUT / "meta.json").read_text(encoding="utf-8"))
        for k in ("estimates.json", "summary.json", "tracks.json", "status.json"):
            self.assertIn(k, meta["files"])
        for s in judge.STATUSES:
            self.assertIn(s, meta["statuses"])


if __name__ == "__main__":
    unittest.main()
