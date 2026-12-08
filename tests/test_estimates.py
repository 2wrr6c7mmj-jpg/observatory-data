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
    kw.setdefault("pub_date", date)
    kw.setdefault("units", " / ".join(f"艦({h})" for h in hulls.split()))
    return dict(sighting_id=sid, release_id=rel, nation=nation, date=date, strait=strait, strait_jp=strait,
                waters_from=frm, waters_to=to, hulls=hulls, activity=None, url=URL.format(rel), has_aor=0, has_cv=0,
                has_agi=0, **kw)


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

    def test_sat_count_needs_known_sites_and_a_known_op(self):
        c = {"type": "sat_count", "sites": ["ZJG", "XXX"], "op": "change>=", "value": 2, "from": "2026-12-10", "to": "2026-12-20"}
        e = self.errs(item(check=c))
        self.assertTrue(any("unknown site 'XXX'" in x for x in e))
        c.update(sites=["ZJG"], baseline_days=200)
        self.assertTrue(any("baseline_days" in x for x in self.errs(item(check=c))))
        c.update(baseline_days=30, op="==")
        self.assertTrue(any("op" in x for x in self.errs(item(check=c))))

    def test_the_period_starts_on_or_after_the_day_it_was_written(self):
        # 審査 #237-1: an estimate cannot be scored on a period before it was written
        e = self.errs(item(check=chk(**{"from": "2026-12-08"})))
        self.assertTrue(any("created" in x for x in e))
        self.assertEqual(self.errs(item(check=chk(**{"from": "2026-12-09"}))), [])

    def test_toward_is_required_for_transits(self):
        c = chk()
        del c["toward"]
        self.assertTrue(any("toward" in x for x in self.errs(item(check=c))))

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

    def judge(self, rows, today, last="2027-12-31", **kw):
        return judge.judge(item(**kw), {"passages": [self.TRIG] + rows, "jso_last_release": last}, D(today))

    def test_hit_in_the_period(self):
        r = self.judge([passage(2, "2027-01-20", "miyako", "太平洋", "東シナ海", "339 343")], "2027-01-25")
        self.assertEqual(r["status"], "hit")
        self.assertEqual(r["evidence"][0]["url"], URL.format("2026/p20270120_02"))

    def test_open_until_the_grace_after_the_end_then_miss(self):
        self.assertEqual(judge.GRACE_DAYS, 10)  # 審査 #237-6: about 5% of releases since 2020 came 4+ days late
        self.assertEqual(self.judge([], "2027-03-10")["status"], "open")   # to + 10 days
        r = self.judge([], "2027-03-11")
        self.assertEqual((r["status"], r["due"]), ("miss", "2027-03-10"))

    def test_absence_is_not_scored_while_the_collection_lags(self):
        # 審査 #237-4: the newest release must reach the due date before "no passage" counts
        r = self.judge([], "2027-03-20", last="2027-03-01")
        self.assertEqual(r["status"], "open")
        self.assertIn("2027-03-01", r["reason"])
        self.assertEqual(self.judge([], "2027-03-20", last="2027-03-10")["status"], "miss")

    def test_a_match_before_the_period_is_a_miss_on_timing(self):
        r = self.judge([passage(2, "2026-12-12", "miyako", "太平洋", "東シナ海", "339"),
                        passage(3, "2027-01-20", "miyako", "太平洋", "東シナ海", "339")], "2027-01-25")
        self.assertEqual(r["status"], "miss")
        self.assertIn("時期", r["reason"])

    def test_only_releases_published_after_the_estimate_count(self):
        # 審査 #237-1: a passage published before the estimate was written is known, not foreseen
        old = passage(2, "2026-12-20", "miyako", "太平洋", "東シナ海", "339", pub_date="2026-12-08")
        self.assertEqual(self.judge([old], "2027-01-25")["status"], "open")

    def test_wrong_strait_direction_navy_or_trigger_does_not_count(self):
        rows = [passage(2, "2027-01-10", "tsushima", "東シナ海", "日本海", "339"),       # strait not listed
                passage(3, "2027-01-11", "miyako", "東シナ海", "太平洋", "339"),         # heading out
                passage(4, "2027-01-12", "miyako", "太平洋", "東シナ海", "339", nation="CN")]
        self.assertEqual(self.judge(rows, "2027-01-25")["status"], "open")

    def test_a_joint_release_counts_only_ships_of_the_same_navy(self):
        # 審査 #237-10: CN and RU hull numbers overlap (548); the class decides in a joint CN-RU release
        known = [passage(5, "2026-06-01", "tsushima", "東シナ海", "日本海", "548", nation="RU", units="ウダロイⅠ級駆逐艦(548)"),
                 passage(6, "2026-06-02", "osumi", "東シナ海", "太平洋", "548", nation="CN", units="ジャンカイⅠ級フリゲート(548)")]
        joint = passage(7, "2027-01-20", "miyako", "太平洋", "東シナ海", "548 101", nation="CNRU",
                        units="ジャンカイⅠ級フリゲート(548) / レンハイ級ミサイル駆逐艦(101)")
        c = chk(hulls=["548"])
        self.assertEqual(self.judge(known + [joint], "2027-01-25", check=c, hulls=["548"])["status"], "open")
        self.assertEqual(self.judge(known + [joint], "2027-01-25", check=c, hulls=["548"], nation="CN")["status"], "hit")

    def test_match_all_needs_every_hull_in_one_passage(self):
        c = chk(hulls=["339", "343"], match="all")
        self.assertEqual(self.judge([passage(2, "2027-01-20", "miyako", "太平洋", "東シナ海", "339")], "2027-03-20",
                                    check=c)["status"], "miss")
        self.assertEqual(self.judge([passage(2, "2027-01-20", "miyako", "太平洋", "東シナ海", "339 343")], "2027-01-21",
                                    check=c)["status"], "hit")

    def test_no_transit(self):
        c = chk(type="no_transit")
        self.assertEqual(self.judge([], "2027-03-10", check=c)["status"], "open")
        self.assertEqual(self.judge([], "2027-03-11", check=c)["status"], "hit")
        self.assertEqual(self.judge([], "2027-03-11", check=c, last="2027-02-01")["status"], "open")
        self.assertEqual(self.judge([passage(2, "2027-01-20", "miyako", "太平洋", "東シナ海", "339")], "2027-01-21",
                                    check=c)["status"], "miss")


def series(site, pairs):
    return [scene(f"{d}T10:48:00Z", n, site) for d, n in pairs]


class SatCount(unittest.TestCase):
    # created 2026-12-09: the baseline is the 30 days before it
    ZJG = series("ZJG", [("2026-11-12", 18), ("2026-11-20", 16), ("2026-11-25", 10), ("2026-12-01", 11), ("2026-12-02", 17),
                         ("2026-12-11", 9), ("2026-12-14", 8), ("2026-12-20", 9), ("2026-12-27", 12)])
    SYL = series("SYL", [("2026-11-19", 7), ("2026-12-01", 6), ("2026-12-05", 7), ("2026-12-13", 5), ("2026-12-26", 6)])

    def run_check(self, today, sat=None, **c):
        base = {"type": "sat_count", "sites": ["ZJG"], "op": "<=", "value": 10, "from": "2026-12-10", "to": "2026-12-25"}
        base.update(c)
        return judge.judge(item(check=base), {"sat": sat or {"ZJG": self.ZJG, "SYL": self.SYL}}, D(today))

    def test_median_of_every_scene_in_the_period(self):
        # 審査 #237-3: one scene swings 16 -> 10 -> 11; the median of the period's scenes decides (9, 8, 9 -> 9)
        early = {"ZJG": [r for r in self.ZJG if r["date"] <= "2026-12-20"]}
        self.assertEqual(self.run_check("2026-12-24", sat=early)["status"], "open")   # the period is not over in the data
        r = self.run_check("2026-12-28")
        self.assertEqual((r["status"], r["value"]), ("hit", 9))
        self.assertEqual(r["evidence"][0]["scenes"], 3)
        self.assertEqual(self.run_check("2026-12-28", op=">=", value=10)["status"], "miss")

    def test_absolute_count_with_a_port_without_a_scene_is_void(self):
        # 審査 #237-2
        sat = {"ZJG": self.ZJG, "SYL": series("SYL", [("2026-11-19", 7), ("2026-12-26", 6)])}
        r = self.run_check("2027-01-10", sat=sat, sites=["ZJG", "SYL"], op=">=", value=5)
        self.assertEqual(r["status"], "void")
        self.assertIn("SYL", r["reason"])
        r = self.run_check("2026-12-28", sites=["ZJG", "SYL"], op=">=", value=14)
        self.assertEqual((r["status"], r["value"]), ("hit", 14))   # 9 + 5

    def test_change_against_the_baseline_median_and_its_spread(self):
        # baseline (11-09..12-08): ZJG 18 16 10 11 17 -> median 16, p10..p90 about 10..18
        swing = series("ZJG", [("2026-11-12", 18), ("2026-11-20", 16), ("2026-11-25", 10), ("2026-12-01", 11),
                               ("2026-12-02", 17), ("2026-12-11", 11), ("2026-12-14", 10), ("2026-12-20", 12),
                               ("2026-12-27", 12)])
        r = self.run_check("2026-12-28", sat={"ZJG": swing}, op="change<=", value=-3)
        self.assertEqual((r["status"], r["value"]), ("void", -5))  # 11 lies inside the baseline's own swing 10.4..17.6
        self.assertIn("揺れ", r["reason"])
        steady = series("ZJG", [("2026-11-12", 16), ("2026-11-20", 16), ("2026-11-25", 15), ("2026-12-01", 16),
                                ("2026-12-11", 9), ("2026-12-14", 8), ("2026-12-20", 9), ("2026-12-27", 12)])
        r = self.run_check("2026-12-28", sat={"ZJG": steady}, op="change<=", value=-3)
        self.assertEqual((r["status"], r["value"]), ("hit", -7))

    def test_change_uses_the_ports_with_both_and_says_so(self):
        steady = series("ZJG", [("2026-11-12", 16), ("2026-11-20", 16), ("2026-11-25", 15), ("2026-12-01", 16),
                                ("2026-12-11", 9), ("2026-12-27", 12)])
        syl = series("SYL", [("2026-12-26", 6)])   # no baseline
        r = self.run_check("2026-12-28", sat={"ZJG": steady, "SYL": syl}, sites=["ZJG", "SYL"], op="change<=", value=-3)
        self.assertEqual(r["status"], "hit")
        self.assertIn("SYL", r["reason"])

    def test_no_scene_waits_for_the_data_then_is_void(self):
        sat = {"ZJG": series("ZJG", [("2026-12-01", 20)])}
        self.assertEqual(self.run_check("2027-01-10", sat=sat)["status"], "open")   # the data stops before the end
        sat = {"ZJG": series("ZJG", [("2026-12-01", 20), ("2026-12-27", 20)])}
        r = self.run_check("2027-01-10", sat=sat, **{"to": "2026-12-12"})
        self.assertEqual(r["status"], "void")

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
        data = {"passages": [], "sat": {}, "round_trips": [], "sightings": [], "jso_last_release": "2027-03-20"}
        out = {r["id"]: r["result"] for r in judge.score_all([a, b], data, D("2027-03-20"))[0]}
        self.assertEqual(out["2026-12-09-ru339-return"]["status"], "superseded")
        self.assertEqual(out["2026-12-09-ru339-return"]["judged"], "miss")
        self.assertEqual(out["2026-12-15-ru339-return-2"]["status"], "miss")


class Ledger(unittest.TestCase):
    """審査 #237-7: a result, once given, is kept as it was."""

    def test_a_settled_result_does_not_change_when_the_data_does(self):
        data = {"passages": [], "sat": {}, "round_trips": [], "sightings": [], "jso_last_release": "2027-03-20"}
        scored, ledger, failed = judge.score_all([item()], data, D("2027-03-20"))
        self.assertEqual(scored[0]["result"]["status"], "miss")
        self.assertIn("2026-12-09-ru339-return", ledger)
        data["passages"] = [passage(2, "2027-01-20", "miyako", "太平洋", "東シナ海", "339", pub_date="2027-03-19")]
        again, ledger2, _ = judge.score_all([item()], data, D("2027-03-21"), ledger)
        self.assertEqual(again[0]["result"]["status"], "miss")
        self.assertEqual(again[0]["result"]["settled_utc"], ledger["2026-12-09-ru339-return"]["settled_utc"])
        self.assertEqual(judge.score_all([item()], data, D("2027-03-21"))[0][0]["result"]["status"], "hit")

    def test_open_results_are_not_kept(self):
        data = {"passages": [], "sat": {}, "round_trips": [], "sightings": [], "jso_last_release": "2027-03-20"}
        _, ledger, _ = judge.score_all([item()], data, D("2027-01-01"))
        self.assertEqual(ledger, {})

    def test_one_failing_item_does_not_stop_the_others(self):
        # 審査 #237-9
        bad = item(id="2026-12-09-bad")
        bad["check"] = dict(bad["check"], hulls=None)   # breaks the matcher
        data = {"passages": [], "sat": {}, "round_trips": [], "sightings": [], "jso_last_release": "2027-03-20"}
        scored, _, failed = judge.score_all([item(), bad], data, D("2027-03-20"))
        self.assertEqual([r["id"] for r in scored], ["2026-12-09-ru339-return"])
        self.assertEqual([f["id"] for f in failed], ["2026-12-09-bad"])


class Check(unittest.TestCase):
    """審査 #237-1・7: CI refuses changes to estimates already on main and a created time after the commit."""

    def test_changed_or_deleted_items_on_main_are_refused(self):
        base = {"a.json": '{"x": 1}', "b.json": '{"y": 2}'}
        now = {"a.json": '{"x": 1}', "c.json": '{"z": 3}'}
        self.assertEqual(judge.frozen_errors(base, now), ["b.json: main にある見積もりは消せない（置き換えは supersedes）"])
        now["b.json"] = '{"y": 3}'
        self.assertEqual(judge.frozen_errors(base, now), ["b.json: main にある見積もりは変えられない（置き換えは supersedes）"])
        now["b.json"] = '{ "y": 2 }'   # formatting only
        self.assertEqual(judge.frozen_errors(base, now), [])

    def test_created_must_not_be_after_the_commit(self):
        it = item()
        now = dt.datetime(2026, 12, 10, tzinfo=dt.timezone.utc)
        self.assertEqual(judge.created_errors(it, "2026-12-09T01:00:00+00:00", now), [])   # 10:00 JST
        self.assertTrue(judge.created_errors(it, "2026-12-09T00:00:00+00:00", now))        # 09:00 JST < 09:30
        self.assertTrue(judge.created_errors(it, None, dt.datetime(2026, 12, 8, tzinfo=dt.timezone.utc)))  # future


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
        ps += [passage(16, "2024-05-01", "yonaguni_iriomote", "太平洋", "東シナ海", "601"),   # an inbound out leg
               passage(17, "2024-05-03", "yonaguni_iriomote", "東シナ海", "太平洋", "601")]
        rt = [trip(10, 11, "2026-02-16", "yonaguni_iriomote", "2026-04-22", "yonaguni_iriomote", 65),
              trip(16, 17, "2024-05-01", "yonaguni_iriomote", "2024-05-03", "yonaguni_iriomote", 2),
              trip(77, 78, "2024-06-01", "yonaguni_iriomote", "2024-06-03", "yonaguni_iriomote", 2),   # no out row
              trip(12, 13, "2025-03-01", "yonaguni_iriomote", "2025-04-20", "miyako", 50),
              trip(14, 15, "2025-11-01", "yonaguni_iriomote", "2025-12-10", "yonaguni_iriomote", 39),
              trip(1, 2, "2026-12-02", "tsushima", "2026-12-04", "yonaguni_iriomote", 2, direction="継続")]
        sights = [dict(sighting_id=99, release_id="2026/p20261207_01", nation="RU", date="2026-12-05", time="10:00",
                       place="宮古島の南約100km", lat=None, lon=None, heading="東進", activity="発着艦", activity_count=None,
                       text="ヘリの発着艦を確認した。", url=URL.format("2026/p20261207_01"), units="艦(339)", hulls="339")]
        ctx = [dict(date_start="2026-12-10", date_end="2026-12-12", actor="USJP", category="exercise", name="演習A",
                    region="pacific", notes="", source_url="https://example.org/a"),
               dict(date_start="2026-12-08", date_end="2026-12-08", actor="CN", category="exercise", name="中国だけ",
                    region="taiwan", notes="", source_url="https://example.org/c"),
               dict(date_start="2026-10-01", date_end="2026-10-02", actor="CN", category="exercise", name="遠い",
                    region="taiwan", notes="", source_url="https://example.org/b")]
        news = [dict(date="2026-12-05", nation="RU", hulls="339", title="報道", reporter="MEDIA", strait="luzon",
                     units="艦(339)", url="https://example.org/n"),
                dict(date="2019-05-05", nation="RU", hulls="339", title="古い", reporter="MEDIA", strait="luzon",
                     units="艦(339)", url="https://example.org/old")]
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
        self.assertEqual((s["straits"], s["years"], s["months"], s["period_count"]), (["yonaguni_iriomote"], [2021, 2025], [12], 1))

    def test_item_season_counts_the_check_months_and_straits(self):
        a = history.for_item(item(), self.data(), D("2026-12-09"))["season"]
        self.assertEqual((a["straits"], a["months"]), (["miyako", "yonaguni_iriomote"], [12, 1, 2]))
        self.assertEqual(a["period_count"], 1)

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
            data["jso_last_release"] = "2026-12-12"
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
        self.assertEqual(sorted(out), ["estimates.json", "ledger.json", "status.json", "summary.json", "tracks.json"])
        res = {i["id"]: i["result"]["status"] for i in out["estimates.json"]["items"]}
        self.assertEqual(res, {"2026-12-09-ru339-return": "open", "2026-12-09-zjg-count": "open"})
        self.assertEqual(out["status.json"]["invalid"][0]["file"], "2026-12-10-broken.json")
        self.assertEqual(out["summary.json"]["all"]["hit_rate"], None)
        self.assertEqual(out["ledger.json"]["entries"], {})
        ru = next(i for i in out["estimates.json"]["items"] if i["nation"] == "RU")
        self.assertEqual(ru["auto"]["open_leg"]["days_out"], 8)

    def test_meta_describes_every_file_and_status(self):
        meta = json.loads((judge.OUT / "meta.json").read_text(encoding="utf-8"))
        for k in ("estimates.json", "summary.json", "tracks.json", "status.json", "ledger.json"):
            self.assertIn(k, meta["files"])
        for s in judge.STATUSES:
            self.assertIn(s, meta["statuses"])


if __name__ == "__main__":
    unittest.main()
