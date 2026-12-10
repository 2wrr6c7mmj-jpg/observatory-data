import unittest
from datetime import date

from exercises import extract, merge, regions, sources
from exercises.text import html_to_text

PLAIN = {"title": "共同訓練について", "summary": ""}
DOC = {"title": "令和８年度機雷戦訓練（日向灘）及び掃海特別訓練（日米共同訓練）について", "summary": ""}
TEXT = ("２ 期 間 令和８年１１月１６日（月）～１１月２６日（木） ３ 訓練海空域 日向灘 "
        "４ 参加予定部隊等 （１）海上自衛隊 艦艇１６隻（掃海母艦×１隻、掃海艦×３隻） 航空機２機（ＭＣＨ－１０１×２機）")


def answer(**kw):
    base = {"relevant": True, "kind": "exercise", "name": None, "titleJa": "日向灘で機雷戦訓練", "countries": ["日本", "米国"],
            "region": "kyushu", "place": "日向灘", "forces": "海自 艦艇16隻", "ships": 16, "aircraft": 2, "personnel": None,
            "content": "機雷敷設・掃海", "start": "2026-11-16", "end": "2026-11-26",
            "dateEvidence": "令和８年１１月１６日（月）～１１月２６日（木）", "status": "planned"}
    base.update(kw)
    return base


class ValidateTest(unittest.TestCase):
    def test_keeps_supported_fields(self):
        v = extract.validate(answer(), DOC, TEXT, "2026-11-09")
        self.assertTrue(v["relevant"])
        self.assertEqual((v["start"], v["end"]), ("2026-11-16", "2026-11-26"))
        self.assertEqual((v["ships"], v["aircraft"]), (16, 2))

    def test_dates_without_evidence_are_dropped(self):
        v = extract.validate(answer(dateEvidence="November 16 to 26"), DOC, TEXT, "2026-11-09")
        self.assertIsNone(v["start"])
        self.assertIsNone(v["end"])

    def test_counts_not_in_text_are_dropped(self):
        v = extract.validate(answer(ships=20, personnel=1200), DOC, TEXT, "2026-11-09")
        self.assertIsNone(v["ships"])
        self.assertIsNone(v["personnel"])

    def test_name_must_appear(self):
        self.assertIsNone(extract.validate(answer(name="Keen Sword 27"), DOC, TEXT, "2026-11-09")["name"])

    def test_not_relevant(self):
        self.assertEqual(extract.validate(answer(relevant=False), DOC, TEXT, "2026-11-09"), {"relevant": False})
        self.assertEqual(extract.validate(answer(kind="port_visit"), DOC, TEXT, "2026-11-09"), {"relevant": False})

    def test_place_words_decide_the_area(self):
        v = extract.validate(answer(region="taiwan-strait", place="沖縄本島北西の東シナ海上の空域"), DOC, TEXT, "2026-11-09")
        self.assertEqual(v["region"], "east-china-sea")
        self.assertEqual(regions.from_place("日向灘"), "kyushu")
        self.assertIsNone(regions.from_place("某所"))

    def test_lowercase_description_is_not_a_name(self):
        t = TEXT + " silent drills without a name. Keen Sword 27"
        self.assertIsNone(extract.validate(answer(name="silent drills without a name"), DOC, t, "2026-11-09")["name"])
        self.assertEqual(extract.validate(answer(name="Keen Sword 27"), DOC, t, "2026-11-09")["name"], "Keen Sword 27")

    def test_name_from_the_headline_quotes(self):
        doc = {"title": "中俄“海上联合-2026”联合演习防空反导演练侧记", "summary": ""}
        self.assertEqual(extract.validate(answer(name=None), doc, TEXT, "2026-11-14")["name"], "海上联合-2026")
        self.assertIsNone(extract.quoted_name("Japan and US hold drills"))
        self.assertEqual(extract.quoted_name("「海峡雷霆-2025A」演習"), "海峡雷霆-2025A")

    def test_countries_must_be_named(self):
        doc = {"title": "中巴“喀喇昆仑-2026”联合反恐演习", "summary": ""}
        v = extract.validate(answer(countries=["中国", "バーレーン"], place=None, region="china", name=None), doc,
                             "中巴两国军队在新疆库尔勒举行联合演习。", "2026-10-20")
        self.assertEqual(v["countries"], ["中国"])
        self.assertEqual(v["region"], "china")
        v = extract.validate(answer(countries=["中国", "インド", "インドネシア"], place=None), PLAIN, "中国和印尼特种部队", "2026-11-01")
        self.assertEqual(v["countries"], ["中国", "インドネシア"])

    def test_country_names_in_other_languages(self):
        v = extract.validate(answer(countries=["中国", "越南"], place=None), PLAIN, "中越两国公安部队举行联合训练", "2026-11-14")
        self.assertEqual(v["countries"], ["中国", "ベトナム"])
        v = extract.validate(answer(countries=["中华人民共和国", "俄罗斯"], place=None), PLAIN, "中俄海军在黄海举行联合演习", "2026-11-14")
        self.assertEqual(v["countries"], ["中国", "ロシア"])
        self.assertEqual(extract.canonical_country("Russia"), "ロシア")

    def test_interior_from_place(self):
        self.assertEqual(regions.from_place("新疆の高原"), "china")

    def test_model_area_needs_a_word_in_the_text(self):
        v = extract.validate(answer(region="korea", place=None), PLAIN, "中越两国公安部队举行联合训练", "2026-11-14")
        self.assertEqual(v["region"], "other")
        v = extract.validate(answer(region="east-china-sea", place=None), PLAIN, "Algeria and China drill in the Mediterranean", "2026-11-14")
        self.assertEqual(v["region"], "other")

    def test_forces_numbers_must_be_in_the_text(self):
        v = extract.validate(answer(forces="海自 艦艇16隻（掃海艦3・掃海艇8）、MCH-101×2", place=None), PLAIN,
                             "中俄海军开封舰与瓦良格号导弹巡洋舰在黄海演练", "2026-11-14")
        self.assertIsNone(v["forces"])
        v = extract.validate(answer(forces="F-15×2、F-22×4"), DOC, "F-15 two and four F-22", "2026-11-14")
        self.assertEqual(v["forces"], "F-15×2、F-22×4")

    def test_names_that_are_not_names(self):
        self.assertIsNone(extract.plausible_name("Type 15 light tanks in live-fire training"))
        self.assertIsNone(extract.plausible_name("Plateau Live-Fire Drill 2026-11-01"))
        self.assertIsNone(extract.plausible_name("米軍・日本軍共同訓練"))
        self.assertIsNone(extract.plausible_name("Justice Mission 2025", "2026"))
        self.assertEqual(extract.plausible_name("Justice Mission 2025", "2025"), "Justice Mission 2025")
        self.assertEqual(extract.plausible_name("海上联合-2026", "2026"), "海上联合-2026")
        self.assertEqual(extract.plausible_name("Keen Sword 27", "2026"), "Keen Sword 27")

    def test_official_release_of_own_part(self):
        doc = {"title": "仏軍主催多国間訓練「赤道２６」への参加について", "summary": "", "source": "jso"}
        v = extract.validate(answer(countries=["フランス", "豪州"], place=None), doc, "フランス 豪州 オーストラリア", "2026-11-13")
        self.assertEqual(v["countries"], ["日本", "フランス", "豪州"])

    def test_unknown_region(self):
        self.assertEqual(extract.validate(answer(region="mars", place=None), PLAIN, TEXT, "2026-11-09")["region"], "other")


def ev(src, kind="報道", at=1_794_000_000_000, **kw):
    doc = {"url": "https://x/" + src, "title": src, "source": src, "sourceName": src, "kind": kind, "publishedAt": at}
    return merge.event_from(doc, extract.validate(answer(**kw), PLAIN, TEXT + " Keen Sword 27 Balikatan 沖縄", "2026-11-09"))


class MergeTest(unittest.TestCase):
    def test_same_name_merges(self):
        out = merge.merge_all([ev("a", name="Keen Sword 27"), ev("b", name="Keen Sword 27", start=None)])
        self.assertEqual(len(out), 1)
        self.assertEqual(len(out[0]["sources"]), 2)

    def test_different_names_stay_apart(self):
        self.assertEqual(len(merge.merge_all([ev("a", name="Keen Sword 27"), ev("b", name="Balikatan")])), 2)

    def test_generic_name_is_not_a_name(self):
        e = merge.event_from({"url": "u", "kind": "公式", "publishedAt": 1}, {**answer(name="日米共同訓練")})
        self.assertIsNone(e["name"])

    def test_unnamed_same_area_overlapping(self):
        self.assertEqual(len(merge.merge_all([ev("a"), ev("b")])), 1)

    def test_unnamed_other_area(self):
        self.assertEqual(len(merge.merge_all([ev("a"), ev("b", region="nansei", place=None)])), 2)

    def test_neighbouring_areas_merge_when_unnamed(self):
        def raw(src, region, kind, at):
            return merge.event_from({"url": "https://x/" + src, "source": src, "kind": "報道", "publishedAt": at},
                                    answer(region=region, kind=kind, countries=["中国"], start=None, end=None, name=None, place=None))
        a, b = raw("a", "taiwan", "deployment", 1_794_000_000_000), raw("b", "philippine-sea", "exercise", 1_794_300_000_000)
        self.assertEqual(len(merge.merge_all([a, b])), 1)
        c = raw("c", "south-china-sea", "exercise", 1_794_000_000_000)
        self.assertEqual(len(merge.merge_all([a, c])), 2)

    def test_official_fields_win_and_confidence(self):
        out = merge.merge_all([ev("news", forces="艦艇10隻"), ev("msdf", kind="公式", forces="海自 艦艇16隻")])
        self.assertEqual(out[0]["forces"], "海自 艦艇16隻")
        level, why = merge.confidence(out[0])
        self.assertEqual(level, "高")
        self.assertIn("msdf", why)

    def test_phase(self):
        e = ev("a")
        self.assertEqual(merge.phase(e, date(2026, 11, 14)), "next")
        self.assertEqual(merge.phase(e, date(2026, 11, 20)), "now")
        self.assertEqual(merge.phase(e, date(2026, 11, 30)), "done")
        undated = ev("b", start=None, end=None, dateEvidence=None, status="ongoing")   # reported 2026-11-06
        self.assertEqual(merge.phase(undated, date(2026, 11, 12)), "done")   # no period: never under way
        planned = {**undated, "status": "planned"}
        self.assertEqual(merge.phase(planned, date(2026, 11, 12)), "next")
        self.assertEqual(merge.phase(planned, date(2026, 11, 15)), "done")   # 7 days after the last report
        open_ended = {**ev("c", status="ongoing"), "end": None}   # 11-16 with no end, reported 11-06
        self.assertEqual(merge.phase(open_ended, date(2026, 11, 18)), "now")
        self.assertEqual(merge.phase(open_ended, date(2026, 11, 22)), "done")   # 3 days after the start (the report came before it)
        self.assertEqual(merge.phase(open_ended, date(2026, 11, 19)), "now")    # 3 days after the start
        self.assertEqual(merge.phase(open_ended, date(2026, 11, 20)), "done")
        self.assertEqual(merge.phase({**open_ended, "lastReported": 1_795_200_000_000}, date(2026, 11, 22)), "now")   # reported 11-20
        self.assertEqual(merge.phase({**open_ended, "lastReported": 1_795_200_000_000}, date(2026, 11, 24)), "done")
        self.assertEqual(merge.phase({**open_ended, "lastReported": 1_795_200_000_000, "status": "completed"}, date(2026, 11, 22)), "done")
        no_pub = {**undated, "_pub": False}
        self.assertEqual(merge.phase(no_pub, date(2026, 11, 12)), "unknown")

    def test_confidence_reasons(self):
        def src(s, kind):
            return {"url": "https://x/" + s, "source": s, "sourceName": s, "kind": kind, "publishedAt": 1}
        e = {"countries": ["中国"], "start": "2026-11-01", "sources": [src("cn-mod", "公式")]}
        self.assertEqual(merge.confidence(e), ("高", "公式：cn-mod（実施国の発表）"))
        undated = {**e, "start": None}
        self.assertEqual(merge.confidence(undated), ("中", "公式（期間の記載なし）：cn-mod（実施国の発表）"))
        e = {"countries": ["中国"], "start": "2026-11-01", "sources": [src("jso", "公式")]}
        self.assertEqual(merge.confidence(e)[1], "公式：jso（観測した国の発表）")
        e = {"countries": ["中国"], "sources": [src("xinhua", "国営メディア"), src("globaltimes", "国営・党系メディア")]}
        self.assertEqual(merge.confidence(e), ("低", "1 系列のみ：中国国営"))
        e = {"countries": ["中国"], "sources": [src("xinhua", "国営メディア"), src("scmp-china", "報道")]}
        self.assertEqual(merge.confidence(e)[0], "中")

    def test_scope_leaves_out_far_areas(self):
        self.assertIn("taiwan", regions.IN_SCOPE)
        self.assertIn("hawaii", regions.IN_SCOPE)
        for r in ("other", "us-mainland", "india", "indian-ocean", "bay-of-bengal", "russia"):
            self.assertNotIn(r, regions.IN_SCOPE)

    def test_finish_has_region_name_and_stable_id(self):
        a = merge.finish(ev("a", name="Keen Sword 27"), date(2026, 11, 14))
        b = merge.finish(ev("b", name="Keen Sword 27"), date(2026, 11, 14))
        self.assertEqual(a["regionName"], "九州周辺")
        self.assertEqual(a["id"], b["id"])


class DatesTest(unittest.TestCase):
    def test_stated_dates(self):
        from exercises.dates import parse
        self.assertEqual(parse("令和８年１１月１７日（火）から同月２０日（金）までの間", "2026-11-13"), ("2026-11-17", "2026-11-20", "day"))
        self.assertEqual(parse("9月中旬至10月上旬", "2026-10-12"), ("2026-09-11", "2026-10-10", "part"))
        self.assertEqual(parse("Oct. 24–30, 2026", "2026-11-10"), ("2026-10-24", "2026-10-30", "day"))
        self.assertEqual(parse("19 to 29 October 2026", None), ("2026-10-19", "2026-10-29", "day"))
        self.assertEqual(parse("September 26 to October 12", "2026-11-11"), ("2026-09-26", "2026-10-12", "day"))
        self.assertEqual(parse("12月29日", "2026-01-05"), ("2025-12-29", "2025-12-29", "day"))

    def test_words_that_are_not_dates(self):
        from exercises.dates import parse
        for words in ("日前", "Tuesday", "early this month", "Rotation 27-01", "2026-11-07 16:07", "27日"):
            self.assertIsNone(parse(words, "2026-11-13"), words)
        self.assertIsNone(parse("11月上中旬", None))          # no year and no publication day
        self.assertIsNone(parse("2026-10-29", "2026-10-29"))  # the page's own date

    def test_validate_uses_the_rule_not_the_model(self):
        v = extract.validate(answer(start="2026-11-14", end=None, dateEvidence="日前", place=None), PLAIN,
                             "中俄海军日前在黄海举行联合演习", None)
        self.assertEqual((v["start"], v["dateText"]), (None, "日前"))
        v = extract.validate(answer(start="2026-11-14", end="2026-11-14", dateEvidence="11月上中旬", place=None), PLAIN,
                             "中越两国11月上中旬举行联合训练", "2026-11-14")
        self.assertEqual((v["start"], v["end"], v["datePrecision"]), ("2026-11-01", "2026-11-20", "part"))


class DatesYearTest(unittest.TestCase):
    def test_a_month_far_ahead_is_the_past_one(self):
        from exercises.dates import parse
        # 2026-11-19 report of an accident on "4月21日": April 2026, not April 2027
        self.assertEqual(parse("4月21日", "2026-11-19")[0], "2026-04-21")
        # a coming month within AHEAD_DAYS is still the next one
        self.assertEqual(parse("1月10日", "2026-11-29")[0], "2027-01-10")
        self.assertEqual(parse("12月5日から", "2026-11-19")[0], "2026-12-05")


class RunFilesTest(unittest.TestCase):
    def test_stale_year_files_are_removed(self):
        import json
        import tempfile
        from pathlib import Path
        from unittest import mock
        from exercises import run
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            (out / "events").mkdir()
            (out / "events" / "2027.json").write_text(json.dumps({"year": 2027, "rules": run.RULES, "events": []}))
            (out / "analyses.json").write_text(json.dumps({"rules": run.RULES, "items": {}}))
            with mock.patch.object(run.sources, "get_json", return_value={"records": [], "sources": []}), \
                    mock.patch.object(run.sources, "official_candidates", return_value=[]):
                run.main(["--out", d, "--minutes", "0"])
            self.assertFalse((out / "events" / "2027.json").exists())
            # only the years of the ledger's past exercises are left
            ledger_years = sorted({int(e["start"][:4]) for e in json.loads(run.LEDGER.read_text(encoding="utf-8"))["events"]})
            self.assertEqual(json.loads((out / "events" / "index.json").read_text())["years"], ledger_years)


class PageDayTest(unittest.TestCase):
    def test_page_day(self):
        from exercises.run import page_day
        self.assertEqual(page_day('<meta name="PubDate" content="2026-11-12 10:32">'), "2026-11-12")
        self.assertEqual(page_day("<p>发布时间：2026年11月3日 09:00</p>"), "2026-11-03")
        self.assertIsNone(page_day("<p>no date</p>"))


class SourcesTest(unittest.TestCase):
    def test_candidate_filter(self):
        self.assertTrue(sources.is_candidate("US, Japan kick off Keen Sword drills near Okinawa"))
        self.assertTrue(sources.is_candidate("東部战区 台岛周边 联合演训"))
        self.assertFalse(sources.is_candidate("Airmen complete training at Dyess AFB, Texas"))
        self.assertFalse(sources.is_candidate("China and Japan hold trade talks"))

    def test_feed_candidates(self):
        feed = {"sources": [{"id": "usni", "kind": "専門報道", "name": "USNI"}],
                "records": [{"id": "1", "url": "https://n/1", "title": "PLA drills around Taiwan", "source": "usni",
                             "publishedAt": 2},
                            {"id": "2", "url": "https://n/2", "title": "Budget hearing", "source": "usni", "publishedAt": 3}]}
        out = sources.feed_candidates(feed)
        self.assertEqual([d["url"] for d in out], ["https://n/1"])
        self.assertEqual(out[0]["kind"], "専門報道")

    def test_list_links_dates(self):
        html = ('<a href="/theaters/asia_pacific/2026-11-13/keen-sword-drill-23451056.html">Keen Sword drill</a>'
                '<a href="/2025xb/C_251453/TE/16494628.html">PLA Navy training</a>')
        a = sources.list_links(html, "https://www.stripes.com/", r"/theaters/")
        self.assertEqual(a[0][2], "2026-11-13")
        b = sources.list_links(html, "http://eng.chinamil.com.cn/", r"/TE/\d+")
        self.assertIsNone(b[0][2])

    def test_list_links(self):
        html = ('<li>2026/11/09 <a href="/msdf/release/202611/20261109.pdf">機雷戦訓練（日向灘）について</a></li>'
                '<li><a href="/msdf/about/">about</a></li>')
        links = sources.list_links(html, "https://www.mod.go.jp/msdf/release/", r"/msdf/release/\d{6}/\d{8}\.pdf")
        self.assertEqual(links, [("https://www.mod.go.jp/msdf/release/202611/20261109.pdf",
                                  "機雷戦訓練（日向灘）について", "2026-11-09")])


class TextTest(unittest.TestCase):
    def test_html_to_text(self):
        html = ("<html><script>var x=1</script><nav>menu menu menu menu menu menu</nav>"
                "<p>The exercise began on Monday off Okinawa with 12 ships.</p><p>short</p></html>")
        self.assertEqual(html_to_text(html), "The exercise began on Monday off Okinawa with 12 ships.")


class RegionsTest(unittest.TestCase):
    def test_ids_unique_and_other_last(self):
        self.assertEqual(len(regions.IDS), len(set(regions.IDS)))
        self.assertEqual(regions.IDS[-1], "other")


if __name__ == "__main__":
    unittest.main()


class LedgerTest(unittest.TestCase):
    def test_ledger_events_load_and_merge_once(self):
        from exercises import run
        ev = run.ledger_events()
        self.assertGreaterEqual(len(ev), 7)
        self.assertTrue(all(e["start"] and e["end"] and e["region"] in regions.IN_SCOPE for e in ev))
        self.assertEqual(len(merge.merge_all(ev + ev)), len(ev))   # stored copies and the ledger are one event each
        done = [merge.finish(e, date(2026, 11, 15)) for e in ev]
        self.assertTrue(all(f["phase"] == "done" and f["confidence"] in ("高", "中") for f in done))
