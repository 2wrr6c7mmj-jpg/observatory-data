import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from transits import build, collect, read
from transits import schema as S

ARTICLE = {"title": "Taiwan says three Chinese warships sailed north through Taiwan Strait", "summary": "",
           "url": "https://example.com/news/1", "source": "example", "sourceName": "Example News", "kind": "報道"}
TEXT = ("TAIPEI, Nov 13 - Taiwan's Ministry of National Defense said on Thursday that three PLA Navy vessels, "
        "a Type 055 destroyer (hull number 102), a Jiangkai II frigate (hull number 546) and a Fuchi supply ship, "
        "sailed north through the Taiwan Strait on Nov. 12, heading north into the East China Sea. "
        "The ministry said it monitored the ships with its own forces. The ships were not tracked by AIS.")
PUB = "2026-11-13"


def answer(**kw):
    base = {"relevant": True, "strait": "taiwan_strait", "channel": None, "nation": "CN", "force": "navy",
            "dateText": "Nov. 12", "dir": "N", "nShips": 3,
            "units": [{"cls": "Type 055", "hull": "102"}, {"cls": "Jiangkai II", "hull": "546"}, {"cls": "Fuchi", "hull": None}],
            "names": [], "has_cv": None, "has_aor": True, "has_agi": None, "has_sub": None,
            "attributedTo": ["TW_MND"], "attributionQuote": "Ministry of National Defense said", "tracker": False,
            "noteJa": "中国海軍の艦艇3隻が台湾海峡を北上"}
    base.update(kw)
    return base


def row(**kw):
    base = {"event_id": "2026-11-12-taiwan_strait-1", "date": "2026-11-12", "date_end": "", "date_precision": "day",
            "pub_date": "2026-11-13", "nation": "CN", "force": "navy", "strait": "taiwan_strait", "channel": "", "dir": "N",
            "waters_from": "南シナ海", "waters_to": "東シナ海", "units": "レンハイ級ミサイル駆逐艦(102) / ジャンカイⅡ級フリゲート(546)",
            "names": "", "n_units": "2", "hulls": "102 546", "has_cv": "", "has_aor": "", "has_agi": "", "has_sub": "",
            "reporter": "TW_MND MEDIA", "basis": "official_via_media", "confidence": "高", "url": "https://example.com/a",
            "title": "t", "more_urls": "", "note": "", "checked": "2026-11-30"}
    base.update(kw)
    return base


class LedgerCheckTest(unittest.TestCase):
    def check(self, **kw):
        return build.check_row(row(**kw), ledger=True)

    def test_good_row(self):
        r, why = self.check()
        self.assertEqual(why, [])
        self.assertEqual(r["n_units"], 2)
        self.assertIsNone(r["channel"])
        self.assertIsNone(r["has_cv"])

    def test_bad_values_are_dropped_with_reasons(self):
        for kw, word in [({"date": "2026-13-01"}, "date"), ({"strait": "tsushima"}, "strait"), ({"nation": "US"}, "nation"),
                         ({"channel": "bashi"}, "channel"), ({"hulls": "10x"}, "hulls"), ({"has_cv": "2"}, "has_cv"),
                         ({"reporter": "TW_MND XX"}, "reporter"), ({"url": "http://example.com"}, "url"),
                         ({"units": "謎の艦(102)"}, "units"), ({"n_units": "1"}, "n_units"),
                         ({"confidence": "低"}, "confidence"), ({"basis": "media"}, "confidence"),
                         ({"event_id": "2026-11-13-taiwan_strait-1"}, "event_id"), ({"date_precision": "days"}, "date_precision"),
                         ({"waters_to": "南シナ海"}, "waters"), ({"units": "レンハイ級ミサイル駆逐艦(999)"}, "hull 999"),
                         ({"reporter": "JP_JSO", "strait": "yonaguni_taiwan", "event_id": "2026-11-12-yonaguni_taiwan-1"}, "統幕"),
                         ({"date_end": "2026-11-10", "date_precision": "days"}, "date_end")]:
            r, why = self.check(**kw)
            self.assertIsNone(r, kw)
            self.assertTrue(any(word in w for w in why), (kw, why))

    def test_known_special_units(self):
        r, why = self.check(units="中国海警船(3301)", hulls="3301", n_units="1", force="coast_guard")
        self.assertEqual(why, [])
        r, why = self.check(units="調査船「向陽紅10」", hulls="", n_units="", force="research")
        self.assertEqual(why, [])

    def test_generic_types_counts_and_unknown_classes(self):
        from collections import Counter
        u = Counter()
        ok = ["クズネツォフ級空母 / ミサイル駆逐艦×2 / フリゲート", "艦艇×4", "駆逐艦 / 補給艦 / 護衛艦", "ルーヤンⅢ級ミサイル駆逐艦×2(123)",
              "調査船「向陽紅10」×1", "海警船×3", "ジン級弾道ミサイル原子力潜水艦 / 艦艇", "ナゾ級駆逐艦×2 / ナゾ級駆逐艦(102)"]
        for units in ok:
            r, why = build.check_row(row(units=units, hulls="102 123", n_units="", reporter="TW_MND MEDIA"), ledger=True, unknown=u)
            self.assertEqual(why, [], units)
        self.assertEqual(dict(u), {"ナゾ級駆逐艦": 2})
        for units in ["謎の船", "駆逐艦x2", "×2", "駆逐艦×2×3", "駆逐艦(1 2)", "ナゾ駆逐艦", "艦艇 ×2"]:
            r, why = build.check_row(row(units=units, hulls="102"), ledger=True)
            self.assertIsNone(r, units)
        r, why = build.check_row(row(units="駆逐艦(999)", hulls="102"), ledger=True)
        self.assertTrue(any("hull 999" in w for w in why))

    def test_generic_types_do_not_merge_rows(self):
        a = led(units="艦艇×2", hulls="", n_units="2")
        b = auto(units="艦艇×2", hulls="", n_units="2", url="https://example.com/g")
        self.assertEqual(build.unify([a], [b])[1], 0)

    def test_month_and_luzon_channel(self):
        r, why = self.check(date="2026-11-01", date_precision="month", event_id="2026-11-01-luzon-1", strait="luzon",
                            channel="bashi", dir="W", waters_from="太平洋", waters_to="南シナ海")
        self.assertEqual(why, [])

    def test_ledger_header_has_the_design_columns(self):
        # only the header is checked: the ledger's rows are replaced by hand and must not stop the Tests step
        with open(S.LEDGER, encoding="utf-8", newline="") as f:
            self.assertEqual(next(csv.reader(f)), S.LEDGER_COLUMNS)

    def test_confidence_and_basis_need_their_evidence(self):
        r, why = self.check(confidence="中", basis="media", reporter="MEDIA")
        self.assertTrue(any("two or more sources" in w for w in why), why)
        r, why = self.check(confidence="中", basis="media", reporter="MEDIA", more_urls="https://example.com/b")
        self.assertEqual(why, [])
        r, why = self.check(reporter="MEDIA")
        self.assertTrue(any("public body" in w for w in why), why)


def auto(**kw):
    r, why = build.check_row(row(**{"event_id": "", **kw}), ledger=False)
    assert r, why
    r["origin"] = "auto"
    r["event_id"] = None
    return r


def led(**kw):
    r, why = build.check_row(row(**kw), ledger=True)
    assert r, why
    r["origin"] = "ledger"
    return r


class MergeTest(unittest.TestCase):
    def test_ledger_wins_and_sources_are_combined(self):
        a = auto(date="2026-11-13", url="https://example.com/auto", basis="media", confidence="低", reporter="MEDIA",
                 hulls="102", units="レンハイ級ミサイル駆逐艦(102)", n_units="1", dir="S", pub_date="2026-11-14")
        rows, merges = build.unify([led()], [a])
        self.assertEqual((len(rows), merges), (1, 1))
        r = rows[0]
        self.assertEqual((r["origin"], r["event_id"], r["date"], r["dir"], r["n_units"]), ("ledger", "2026-11-12-taiwan_strait-1", "2026-11-12", "N", 2))
        self.assertEqual(r["url"], "https://example.com/a")
        self.assertEqual(r["more_urls"], "https://example.com/auto")
        self.assertEqual(r["basis"], "official_via_media")
        self.assertEqual(r["confidence"], "高")
        self.assertEqual(r["pub_date"], "2026-11-13")

    def test_auto_row_never_raises_the_ledgers_confidence(self):
        weak = led(basis="media", confidence="低", reporter="MEDIA", pub_date="2026-11-15")
        strong = auto(date="2026-11-12", url="https://example.com/s", hulls="102", n_units="1", units="")
        rows, merges = build.unify([weak], [strong])
        r = rows[0]
        self.assertEqual(merges, 1)
        self.assertEqual((r["basis"], r["confidence"], r["reporter"], r["pub_date"]), ("media", "低", "MEDIA", "2026-11-15"))
        self.assertEqual((r["url"], r["more_urls"]), ("https://example.com/a", "https://example.com/s"))

    def test_ledger_blank_is_not_filled(self):
        a = auto(date="2026-11-12", url="https://example.com/auto", hulls="102", n_units="1", units="", names="")
        rows, _ = build.unify([led(names="", has_cv="")], [a])
        self.assertIsNone(rows[0]["has_cv"])

    def test_no_merge_without_overlap_or_far_apart(self):
        far = auto(date="2026-11-15", hulls="102 546", url="https://example.com/x")
        other_strait = auto(strait="luzon", hulls="102 546", url="https://example.com/y", waters_from="", waters_to="", dir="")
        no_common = auto(hulls="777", units="ルーヤンⅢ級ミサイル駆逐艦(777)", n_units="1", url="https://example.com/z")
        other_nation = auto(nation="RU", hulls="102 546", url="https://example.com/w", units="", n_units="")
        rows, merges = build.unify([led()], [far, other_strait, no_common, other_nation])
        self.assertEqual((len(rows), merges), (5, 0))

    def test_class_overlap_merges_without_hulls(self):
        a = auto(date="2026-11-11", hulls="", units="レンハイ級ミサイル駆逐艦", n_units="", url="https://example.com/c")
        rows, merges = build.unify([led()], [a])
        self.assertEqual((len(rows), merges), (1, 1))

    def test_two_media_make_confidence_middle_and_ids_are_numbered(self):
        a = auto(url="https://example.com/1", basis="media", confidence="低", reporter="MEDIA", pub_date="2026-11-13")
        b = auto(url="https://example.com/2", basis="media", confidence="低", reporter="MEDIA", pub_date="2026-11-14")
        c = auto(date="2026-11-12", hulls="900", units="", n_units="", url="https://example.com/3", basis="osint", confidence="低",
                 reporter="OSINT")
        rows, merges = build.unify([], [a, b, c])
        self.assertEqual(merges, 1)
        by = {r["url"]: r for r in rows}
        self.assertEqual(by["https://example.com/1"]["confidence"], "中")
        self.assertEqual(by["https://example.com/1"]["more_urls"], "https://example.com/2")
        self.assertEqual(sorted(r["event_id"] for r in rows), ["2026-11-12-taiwan_strait-1", "2026-11-12-taiwan_strait-2"])

    def test_confidence_rule(self):
        self.assertEqual(build.confidence("official", 1), "高")
        self.assertEqual(build.confidence("media", 2), "中")
        self.assertEqual(build.confidence("osint", 1), "低")
        self.assertEqual(build.confidence("media", 1, "中"), "中")


class JsoLinkTest(unittest.TestCase):
    def test_before_and_after_by_hull(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "passages.csv"
            p.write_text("sighting_id,nation,date,hulls,strait\n"
                         "10,CN,2026-10-20,102 117\n11,CN,2026-11-02,546\n12,CN,2026-11-20,102\n13,CN,2026-11-25,102\n"
                         "19,CN,2026-11-12,102,tsushima\n14,RU,2026-11-05,102\n15,CN,2026-06-01,102\n16,CN,2026-11-10,999\n18,CN,2026-11-02,102\n17,CN,2026-10-30,102\n", encoding="utf-8")
            r = led()
            link = build.link_jso(r, build.read_jso(p))
        self.assertEqual(link["jso_before"], "19|2026-11-12 11|2026-11-02 18|2026-11-02 17|2026-10-30 10|2026-10-20")
        self.assertEqual(link["jso_after"], "12|2026-11-20 13|2026-11-25")

    def test_same_day_same_strait_passage_is_the_same_passage(self):
        ps = [{"id": "1", "nation": "CN", "date": "2026-11-12", "strait": "yonaguni_taiwan", "hulls": {"102"}},
              {"id": "2", "nation": "CN", "date": "2026-11-12", "strait": "tsushima", "hulls": {"102"}}]
        same = led(strait="yonaguni_taiwan", event_id="2026-11-12-yonaguni_taiwan-1", reporter="TW_MND MEDIA")
        self.assertTrue(build.same_as_jso(same, ps))
        self.assertFalse(build.same_as_jso(led(), ps))                                   # another strait
        self.assertFalse(build.same_as_jso(led(strait="yonaguni_taiwan", event_id="2026-11-12-yonaguni_taiwan-1", hulls="999", units="", n_units=""), ps))
        self.assertFalse(build.same_as_jso(led(strait="yonaguni_taiwan", event_id="2026-11-14-yonaguni_taiwan-1", date="2026-11-14", date_precision="day"), ps))

    def test_no_hulls_no_link(self):
        link = build.link_jso(led(hulls="", n_units="", units=""), [{"id": "1", "nation": "CN", "date": "2026-11-10", "hulls": {"102"}, "strait": "x"}])
        self.assertIsNone(link["jso_before"])


class BuildTest(unittest.TestCase):
    def run_build(self, ledger_rows, auto_rows=(), jso=""):
        d = Path(tempfile.mkdtemp())
        with open(d / "ledger.csv", "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=S.LEDGER_COLUMNS)
            w.writeheader()
            w.writerows(ledger_rows)
        (d / "jso.csv").write_text(jso or "sighting_id,nation,date,hulls\n", encoding="utf-8")
        out = d / "out"
        out.mkdir()
        if auto_rows:
            (out / "auto.json").write_text(json.dumps({"events": list(auto_rows), "last_run": {"read": 3}}), encoding="utf-8")
        status = build.build(out, d / "ledger.csv", d / "jso.csv")
        return out, status

    def test_row_the_jso_already_published_is_dropped(self):
        y = row(strait="yonaguni_taiwan", event_id="2026-11-12-yonaguni_taiwan-1", reporter="TW_MND MEDIA", url="https://example.com/y")
        out, status = self.run_build([y, row()], jso="sighting_id,nation,date,hulls,strait\n5,CN,2026-11-12,102,yonaguni_taiwan\n"
                                                    "6,CN,2026-11-12,546,tsushima\n")
        ev = json.loads((out / "events.json").read_text(encoding="utf-8"))
        f = ev["fields"]
        self.assertEqual([r[f.index("event_id")] for r in ev["rows"]], ["2026-11-12-taiwan_strait-1"])
        self.assertEqual([d["id"] for d in status["dropped_as_jso"]], ["2026-11-12-yonaguni_taiwan-1"])
        self.assertEqual(ev["rows"][0][f.index("jso_before")], "5|2026-11-12 6|2026-11-12")
        self.assertIsNone(ev["rows"][0][f.index("jso_after")])

    def test_empty_ledger(self):
        out, status = self.run_build([])
        ev = json.loads((out / "events.json").read_text(encoding="utf-8"))
        self.assertEqual(ev["fields"], S.EVENT_COLUMNS)
        self.assertEqual(ev["rows"], [])
        self.assertEqual(status["events"], 0)
        for name in ("events.csv", "meta.json", "status.json"):
            self.assertTrue((out / name).exists())
        self.assertEqual(json.loads((out / "meta.json").read_text(encoding="utf-8"))["dataset"], "transits")

    def test_rows_are_checked_merged_sorted(self):
        a = {k: v for k, v in auto(date="2026-11-12", url="https://example.com/auto", basis="media", confidence="低",
                                   reporter="MEDIA").items() if k in S.LEDGER_COLUMNS}
        bad = {**a, "url": "https://example.com/bad", "nation": "XX"}
        old = row(event_id="2025-03-01-luzon-1", date="2025-03-01", strait="luzon", channel="bashi", dir="", waters_from="",
                  waters_to="", hulls="", n_units="", units="", url="https://example.com/old")
        dup = row(url="https://example.com/dup")
        out, status = self.run_build([old, row(), dup, row(event_id="2026-11-12-luzon-1", nation="ZZ")], [a, bad],
                                     "sighting_id,nation,date,hulls\n7,CN,2026-11-30,102\n")
        ev = json.loads((out / "events.json").read_text(encoding="utf-8"))
        f = ev["fields"]
        ids = [r[f.index("event_id")] for r in ev["rows"]]
        self.assertEqual(ids, ["2026-11-12-taiwan_strait-1", "2025-03-01-luzon-1"])
        first = dict(zip(f, ev["rows"][0]))
        self.assertEqual((first["origin"], first["jso_after"], first["more_urls"]), ("ledger", "7|2026-11-30", "https://example.com/auto"))
        self.assertEqual(status["dropped_count"], 3)
        self.assertEqual({d["origin"] for d in status["dropped"]}, {"ledger", "auto"})
        self.assertEqual((status["by_strait"], status["merged"], status["latest_date"]), ({"luzon": 1, "taiwan_strait": 1}, 1, "2026-11-12"))
        self.assertEqual(status["auto_last_run"], {"read": 3})
        with open(out / "events.csv", encoding="utf-8", newline="") as fh:
            csv_rows = list(csv.reader(fh))
        self.assertEqual((csv_rows[0], len(csv_rows)), (S.EVENT_COLUMNS, 3))


class CandidateTest(unittest.TestCase):
    def test_needs_strait_nation_and_vessel_words(self):
        yes = ["台湾国防部：共艦3隻が台湾海峡を北上", "Taiwan says Chinese warships sailed through Taiwan Strait",
               "Philippine Navy monitors PLA ships in Bashi Channel", "與那國と台湾の間を中国海軍の駆逐艦が通過", "巴士海峽 共軍 航艦 山東"]
        no = ["US destroyer transits Taiwan Strait", "Taiwan Strait tensions: chip exports rise", "Chinese warships hold drills in South China Sea",
              "China Coast Guard near Senkaku", "Tsushima Strait transit by Russian ships"]
        for t in yes:
            self.assertTrue(collect.is_candidate(t), t)
        for t in no:
            self.assertFalse(collect.is_candidate(t), t)

    def test_summary_counts_and_feed_filter(self):
        feed = {"sources": [{"id": "x", "kind": "通信社", "name": "X"}],
                "records": [{"id": "1", "source": "x", "title": "Strait watch", "summary": "Chinese navy ships passed the Luzon Strait",
                             "url": "https://example.com/1", "publishedAt": 5},
                            {"id": "2", "source": "x", "title": "Taiwan Strait Chinese warship", "url": "http://example.com/2"},
                            {"id": "3", "source": "x", "title": "Unrelated", "url": "https://example.com/3"}]}
        got = collect.feed_candidates(feed)
        self.assertEqual([d["url"] for d in got], ["https://example.com/1"])
        self.assertEqual(got[0]["kind"], "通信社")


class ReadValidateTest(unittest.TestCase):
    def v(self, **kw):
        return read.validate(answer(**kw), ARTICLE, TEXT, PUB, checked="2026-11-30")

    def test_supported_answer_passes(self):
        res = self.v()
        self.assertTrue(res["relevant"], res)
        r = res["row"]
        self.assertEqual((r["date"], r["date_precision"], r["strait"], r["nation"], r["dir"]), ("2026-11-12", "day", "taiwan_strait", "CN", "N"))
        self.assertEqual((r["waters_from"], r["waters_to"]), ("南シナ海", "東シナ海"))
        self.assertEqual(r["hulls"], "102 546")
        self.assertEqual(r["units"], "レンハイ級ミサイル駆逐艦(102) / ジャンカイⅡ級フリゲート(546) / フチ級補給艦")
        self.assertEqual((r["n_units"], r["has_aor"], r["has_cv"]), (3, 1, None))
        self.assertEqual((r["basis"], r["confidence"], r["reporter"]), ("official_via_media", "高", "TW_MND MEDIA"))
        self.assertEqual((r["url"], r["checked"]), (ARTICLE["url"], "2026-11-30"))
        self.assertNotIn("TAIPEI", json.dumps(r, ensure_ascii=False))     # no article text in the row
        _, why = build.check_row({**r, "event_id": ""}, ledger=False)
        self.assertEqual(why, [])

    def test_unsupported_parts_are_dropped(self):
        r = self.v(units=[{"cls": "Type 055", "hull": "108"}, {"cls": "Sovremenny", "hull": "546"}], nShips=7, dir="S",
                   names=["Shandong"])["row"]
        self.assertIsNone(r["hulls"] if r["hulls"] == "" else None)
        self.assertEqual(r["hulls"], "546")                   # 108 is not in the text; 546 stays
        self.assertEqual(r["units"], "レンハイ級ミサイル駆逐艦")  # class named in the text, hull not; Sovremenny is not in the text
        self.assertIsNone(r["n_units"])
        self.assertIsNone(r["dir"])
        self.assertIsNone(r["waters_from"])
        self.assertIsNone(r["names"])

    def test_dropped_answers(self):
        cases = [(dict(strait="luzon"), "strait word"), (dict(nation="RU"), "nation"), (dict(dateText="Nov. 3"), "date"),
                 (dict(dateText=None), "date"), (dict(relevant=False), "not a passage"), (dict(strait=None), "no strait"),
                 (dict(dateText="Nov. 12", nation="CNRU"), "nation")]
        for kw, word in cases:
            res = self.v(**kw)
            self.assertFalse(res["relevant"], kw)
            self.assertIn(word, res["reason"])

    def test_old_date_and_jso_only(self):
        self.assertFalse(read.validate(answer(dateText="Nov. 12"), ARTICLE, TEXT, "2027-02-01")["relevant"])
        jso_text = ("Japan's Joint Staff Office said a Chinese PLA Navy destroyer sailed between Yonaguni and Taiwan on Nov. 12. "
                    "The ministry did not name the ship.")
        a = dict(strait="yonaguni_taiwan", attributedTo=["JP_JSO"], attributionQuote="Joint Staff Office said", units=[], nShips=None, dir=None)
        self.assertFalse(read.validate(answer(**a), ARTICLE, jso_text, PUB)["relevant"])           # in the jso data
        res = read.validate(answer(**{**a, "strait": "taiwan_strait"}), ARTICLE, jso_text.replace("between Yonaguni and Taiwan", "through the Taiwan Strait"), PUB)
        self.assertTrue(res["relevant"])                                                           # other straits stay
        self.assertEqual(res["row"]["reporter"], "JP_JSO MEDIA")

    def test_the_sentence_with_the_strait_must_name_a_chinese_or_russian_vessel(self):
        us = ("The USS Higgins destroyer sailed through the Taiwan Strait on Nov. 12, the US Navy said. "
              "China's government criticised it. Eastern Theater Command said it tracked the ship.")
        doc = {**ARTICLE, "title": "US destroyer in Taiwan Strait"}
        res = read.validate(answer(attributedTo=["CN_ETC"], attributionQuote="Eastern Theater Command said", units=[], nShips=None, dir=None), doc, us, PUB)
        self.assertFalse(res["relevant"])
        self.assertIn("sentence", res["reason"])
        both = "Chinese warships sailed through the Taiwan Strait on Nov. 12 as the USS Higgins did."
        self.assertTrue(read.validate(answer(attributedTo=[], attributionQuote=None, units=[], nShips=None, dir=None), doc, both, PUB)["relevant"])

    def test_organisation_must_speak_in_the_same_sentence(self):
        text = ("Taiwan's Ministry of National Defense is in Taipei. Chinese PLA Navy ships sailed through the Taiwan Strait on Nov. 12, "
                "officials said.")
        r = read.validate(answer(units=[], nShips=None, dir=None, attributionQuote="officials said"), ARTICLE, text, PUB)["row"]
        self.assertEqual((r["basis"], r["reporter"]), ("media", "MEDIA"))

    def test_note_is_a_fixed_sentence_only(self):
        self.assertIsNone(self.v(noteJa="中国海軍の艦艇3隻が台湾海峡を北上")["row"]["note"])
        self.assertNotIn("noteJa", read.SCHEMA["properties"])

    def test_attribution_needs_quote_and_org_words(self):
        r = self.v(attributionQuote="the Philippine Navy said")["row"]
        self.assertEqual((r["basis"], r["confidence"], r["reporter"]), ("media", "低", "MEDIA"))
        r = self.v(attributedTo=["PH_NAVY"])["row"]
        self.assertEqual(r["basis"], "media")
        r = self.v(tracker=True)["row"]            # tracker words (AIS) are in the text, but an organisation is quoted: official wins
        self.assertEqual(r["basis"], "official_via_media")
        r = self.v(attributedTo=[], attributionQuote=None, tracker=True)["row"]
        self.assertEqual((r["basis"], r["reporter"], r["confidence"]), ("osint", "MEDIA OSINT", "低"))

    def test_government_page_is_official(self):
        doc = {**ARTICLE, "kind": "政府発表"}
        r = read.validate(answer(), doc, TEXT, PUB)["row"]
        self.assertEqual((r["basis"], r["reporter"]), ("official", "TW_MND"))

    def test_relative_dates(self):
        t = "Taiwan's Ministry of National Defense said Chinese PLA Navy ships sailed through the Taiwan Strait yesterday."
        r = read.validate(answer(dateText="yesterday", units=[], nShips=None, dir=None), ARTICLE, t, PUB)["row"]
        self.assertEqual(r["date"], "2026-11-12")
        t2 = "今(12)日 國防部 表示 共艦 台灣海峽 共軍 PLA Chinese ships"
        res = read.validate(answer(dateText="今(12)日", units=[], nShips=None, dir=None), ARTICLE, t2, PUB)
        self.assertEqual(res["row"]["date"], "2026-11-12")

    def test_weekday_dates(self):
        def go(date_text, pub, quote=True, **kw):
            t = f"Taiwan's Ministry of National Defense said Chinese PLA Navy ships sailed through the Taiwan Strait on {date_text}."
            return read.validate(answer(dateText=date_text, units=[], nShips=None, dir=None, **kw), ARTICLE, t, pub)
        # 2026-11-12 is a Thursday
        r = go("Wednesday", "2026-11-12")["row"]
        self.assertEqual(r["date"], "2026-11-11")
        self.assertIn("日付を求めた", r["note"])
        self.assertEqual(go("Thursday", "2026-11-12")["row"]["date"], "2026-11-12")
        self.assertEqual(go("Friday", "2026-11-12")["row"]["date"], "2026-11-06")     # six days back at most
        self.assertEqual(go("Monday", "2026-11-12")["row"]["date"], "2026-11-09")
        self.assertEqual(go("today", "2026-11-12")["row"]["date"], "2026-11-12")
        self.assertIn("日付を求めた", go("yesterday", "2026-11-12")["row"]["note"])
        self.assertFalse(go("Wednesday", None)["relevant"])
        self.assertIn("date", go("noon", "2026-11-12")["reason"])
        self.assertEqual(read.weekday_of("水曜日"), 2)
        self.assertEqual(read.weekday_of("星期日"), 6)
        self.assertEqual(read.weekday_of("周一"), 0)
        self.assertEqual(read.weekday_of("週三"), 2)
        self.assertEqual(read.weekday_of("月曜"), 0)
        self.assertIsNone(read.weekday_of("noon"))

    def test_local_publication_day_and_relative_dates(self):
        # 2026-11-12 23:30 UTC is 2026-11-13 07:30 in Taipei
        ms = 1794526200000
        self.assertEqual(read.local_day(ms), "2026-11-13")
        self.assertEqual(read.local_day(ms, 0), "2026-11-12")
        self.assertEqual(read.local_day(ms, 540), "2026-11-13")

        def pd(words, pub):
            r = read.passage_date(words, words, pub)
            return r[0] if r else None
        self.assertEqual(pd("today", "2026-11-13"), "2026-11-13")
        self.assertEqual(pd("Wednesday", "2026-11-13"), "2026-11-11")             # Friday's article
        self.assertEqual(pd("the day before yesterday", "2026-11-13"), "2026-11-11")
        self.assertEqual(pd("前天", "2026-11-13"), "2026-11-11")
        self.assertEqual(pd("一昨日", "2026-11-13"), "2026-11-11")
        self.assertEqual(pd("yesterday", "2026-11-13"), "2026-11-12")
        self.assertEqual(pd("last Wednesday", "2026-11-13"), "2026-11-11")        # English: the latest Wednesday before Friday 11-13
        self.assertEqual(pd("last Friday", "2026-11-13"), "2026-11-06")           # the same weekday as the publication day: a week back
        self.assertEqual(pd("last Thursday", "2026-11-13"), "2026-11-12")
        self.assertEqual(pd("上週三", "2026-11-13"), "2026-11-04")
        self.assertEqual(pd("last Friday", "2026-11-13"), "2026-11-06")
        self.assertEqual(pd("先週水曜日", "2026-11-16"), "2026-11-11")             # Monday's article: the week just ended
        self.assertIsNone(pd("當日", "2026-11-13"))
        self.assertIsNone(pd("当日", "2026-11-13"))
        self.assertEqual(pd("今(1)日", "2026-12-01"), "2026-12-01")              # first of the local month
        self.assertEqual(pd("今(30)日", "2026-12-01"), "2026-11-30")
        self.assertIsNone(pd("今(1)日", None))

    def test_hull_numbers_need_a_hull_context(self):
        self.assertTrue(read.hull_supported("the carrier (17) sailed", "17"))
        self.assertTrue(read.hull_supported("舷號17", "17"))
        self.assertTrue(read.hull_supported("17號艦", "17"))
        self.assertTrue(read.hull_supported("hull number 17", "17"))
        self.assertTrue(read.hull_supported("No. 17", "17"))
        self.assertTrue(read.hull_supported("coast guard vessel 3301", "3301"))
        self.assertFalse(read.hull_supported("17 aircraft were seen", "17"))
        self.assertFalse(read.hull_supported("今(17)日 ships", "17"))
        self.assertFalse(read.hull_supported("a total of 17", "17"))

    def test_fujian_the_carrier_not_the_province(self):
        t = "Chinese PLA Navy ships from Fujian province sailed through the Taiwan Strait on Nov. 12, Taiwan's defense ministry said."
        r = read.validate(answer(names=["Fujian"], units=[{"cls": "Fujian", "hull": None}], nShips=None, dir=None), ARTICLE, t, PUB)["row"]
        self.assertIsNone(r["names"])
        self.assertIsNone(r["units"])
        t2 = t.replace("from Fujian province", "including the Fujian aircraft carrier")
        r = read.validate(answer(names=["Fujian"], units=[{"cls": "Fujian", "hull": None}], nShips=None, dir=None), ARTICLE, t2, PUB)["row"]
        self.assertEqual((r["names"], r["units"], r["has_cv"]), ("Fujian", "フージェン級空母", 1))

    def test_counts(self):
        self.assertTrue(read.count_supported("three ships", 3))
        self.assertTrue(read.count_supported("共艦3艘", 3))
        self.assertFalse(read.count_supported("on Nov. 3 ships", 3))
        self.assertFalse(read.count_supported("ships", 0))

    def test_coast_guard_and_research_units(self):
        text = "Philippine Coast Guard said China Coast Guard vessel 3301 sailed through the Luzon Strait near Batanes on Nov. 12."
        doc = {**ARTICLE, "title": "CCG ship in Luzon Strait"}
        r = read.validate(answer(strait="luzon", channel="bashi", force="coast_guard", dateText="Nov. 12", dir=None, nShips=1,
                                 units=[{"cls": None, "hull": "3301"}], attributedTo=["PH_PCG"],
                                 attributionQuote="Philippine Coast Guard said", has_aor=None), doc, text, PUB)["row"]
        self.assertEqual((r["units"], r["hulls"], r["channel"], r["force"]), ("中国海警船(3301)", "3301", None, "coast_guard"))
        self.assertEqual(r["reporter"], "PH_PCG MEDIA")


class CollectRunTest(unittest.TestCase):
    def test_reads_once_and_remembers(self):
        feed = {"sources": [], "records": [{"id": "1", "source": "x", "title": "Chinese warships sail through Taiwan Strait",
                                            "url": ARTICLE["url"], "publishedAt": 1794528000000, "fingerprint": "f"}]}
        calls = []

        def fake_ask(server, doc, text, published):
            calls.append(doc["url"])
            return answer()
        body = (TEXT + " ") * 2
        with tempfile.TemporaryDirectory() as d, mock.patch.object(collect.sources, "get_json", return_value=feed), \
                mock.patch.object(collect.exrun, "body_text", return_value=(body, "html", "ok")), \
                mock.patch.object(collect.read, "ask", fake_ask):
            self.assertEqual(collect.main(["--out", d]), 0)
            self.assertEqual(collect.main(["--out", d]), 0)
            data = json.loads((Path(d) / "auto.json").read_text(encoding="utf-8"))
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(data["events"]), 1)
        self.assertEqual(data["events"][0]["strait"], "taiwan_strait")
        self.assertEqual(data["last_run"]["new"], 0)
        self.assertNotIn("TAIPEI", json.dumps(data, ensure_ascii=False))

    def test_article_read_again_and_not_adopted_loses_its_row(self):
        feed = {"sources": [], "records": [{"id": "1", "source": "x", "title": "Chinese warships sail through Taiwan Strait",
                                            "url": ARTICLE["url"], "publishedAt": 1794528000000, "fingerprint": "f"}]}
        body = (TEXT + " ") * 2
        with tempfile.TemporaryDirectory() as d, mock.patch.object(collect.sources, "get_json", return_value=feed), \
                mock.patch.object(collect.exrun, "body_text", return_value=(body, "html", "ok")):
            with mock.patch.object(collect.read, "ask", return_value=answer()):
                collect.main(["--out", d])
            path = Path(d) / "auto.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(len(data["events"]), 1)
            data["items"] = {}                      # forgotten: the article is read again
            path.write_text(json.dumps(data), encoding="utf-8")
            with mock.patch.object(collect.read, "ask", return_value={"relevant": False}):
                collect.main(["--out", d])
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["events"], [])

    def test_blocked_article_is_skipped_not_read(self):
        feed = {"sources": [], "records": [{"id": "1", "source": "x", "title": "Chinese warships sail through Taiwan Strait",
                                            "url": ARTICLE["url"], "publishedAt": 1794528000000}]}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(collect.sources, "get_json", return_value=feed), \
                mock.patch.object(collect.exrun, "body_text", return_value=("", "robots", "blocked")), \
                mock.patch.object(collect.read, "ask", side_effect=AssertionError("must not read")):
            self.assertEqual(collect.main(["--out", d]), 0)
            data = json.loads((Path(d) / "auto.json").read_text(encoding="utf-8"))
        self.assertEqual((data["last_run"]["skipped"], data["last_run"]["read"], data["events"]), (1, 0, []))
        self.assertTrue(collect.due({"items": data["items"]}, {"id": "feed:1", "fingerprint": "", "url": ARTICLE["url"]}, 10 ** 15))
        self.assertFalse(collect.due({"items": data["items"]}, {"id": "feed:1", "fingerprint": "", "url": ARTICLE["url"]},
                                     data["last_run"]["at"] + 1000))


if __name__ == "__main__":
    unittest.main()


class VesselSentenceTest(unittest.TestCase):
    def test_us_ship_with_chinese_military_comment(self):
        from transits import read
        sents = ["The USS Ralph Johnson sailed through the Taiwan Strait on Wednesday, the Chinese military said"]
        self.assertFalse(read.vessel_sentence(sents, "taiwan_strait", "CN"))

    def test_chinese_military_vessel(self):
        from transits import read
        sents = ["Two Chinese military vessels sailed through the Taiwan Strait"]
        self.assertTrue(read.vessel_sentence(sents, "taiwan_strait", "CN"))
