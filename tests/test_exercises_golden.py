"""The golden set of the exercises (exercises/quality/, design 「正解と採点」 Q4): the stored answers of the model through
today's rules may not score below baseline.json. Reads only exercises/quality/ (never docs/data, which changes daily)."""
import json
import unittest
from datetime import date

from exercises import board, dates, extract, quality_eval, regions

GOLDEN = quality_eval.load("golden.jsonl")
PAIRS = quality_eval.load("pairs.jsonl")
BASELINE = json.loads((quality_eval.HERE / "baseline.json").read_text(encoding="utf-8"))


class GoldenScores(unittest.TestCase):
    def test_not_below_baseline(self):
        lower = quality_eval.below(quality_eval.scores(), BASELINE)
        for line in lower:
            print(f"::error title=exercises golden::{line}")
        self.assertEqual(lower, [], "D1/D2 below exercises/quality/baseline.json; if a fact changed, "
                                    "python -m exercises.quality_eval --write-baseline")

    def test_baseline_covers_every_item(self):
        self.assertEqual(sorted(BASELINE["d1"]), sorted(quality_eval.ITEMS))
        self.assertIn("precision", BASELINE["d2"])
        self.assertIn("recall", BASELINE["d2"])

    def test_sizes(self):
        self.assertGreaterEqual(len(GOLDEN), 150)
        self.assertGreaterEqual(len(PAIRS), 50)


class GoldenHasNoBodies(unittest.TestCase):
    """observatory-data is public: the set holds headlines, urls, days, ids and labels, never an article's body."""
    ROW = {"key", "url", "title", "source", "publishedAt", "seed", "answer", "answer_rules", "answer_rev", "truth", "notes",
           "source_ai", "basis", "disputed"}
    ANSWER = {"relevant", "kind", "name", "titleJa", "countries", "region", "place", "forces", "ships", "aircraft", "personnel",
              "content", "start", "end", "dateText", "dateEvidence", "datePrecision", "status"}

    def test_fields(self):
        for r in GOLDEN:
            self.assertLessEqual(set(r), self.ROW, r["key"])
            self.assertLessEqual(set(r.get("answer") or {}), self.ANSWER, r["key"])
            self.assertLessEqual(len(r.get("notes") or ""), 300, r["key"])
            self.assertLessEqual(len((r.get("answer") or {}).get("dateText") or ""), 120, r["key"])

    def test_pairs_hold_notices_not_articles(self):
        for p in PAIRS:
            for x in (p["a"], p["b"]):
                self.assertIn(x["type"], ("notice", "event"), p["pair_id"])
                if x["type"] == "event":
                    self.assertNotIn("text", x, p["pair_id"])


class KnownMistakes(unittest.TestCase):
    """The mistakes found with the golden set (2026-12-03) and by the daily check E1-E3 (#222): they may not come back."""

    def rows(self, **truth):
        return [r for r in quality_eval.scored(GOLDEN) if all(r["truth"].get(k) == v for k, v in truth.items())]

    def test_accidents_and_attacks_are_not_exercises(self):
        acc = self.rows(accident=True)
        self.assertGreaterEqual(len(acc), 4)   # BMP-1, Hijudai, Ukraine's two attacks
        for r in acc:
            self.assertIsNone(quality_eval.reprocess(r), r["title"])

    def test_the_eight_known_reports_stay_out(self):
        # 日出生台の事故、日印の合意 3、BMP-1、カリーニングラード襲撃、リビアの艦への攻撃、印パの戦闘 (all relevant=false in truth)
        words = ("戦車砲弾破裂", "2プラス2で合意", "兩國達成防務協議", "Indian ranges for long-range missile", "越南裝甲車沉沒",
                 "加里寧格勒首度遇襲", "俄艦水星號", "Rafale fighter jet count")
        for w in words:
            rows = [r for r in GOLDEN if w in (r.get("title") or "") and r.get("answer")]
            self.assertEqual(len(rows), 1, w)
            self.assertIs(rows[0]["truth"]["relevant"], False, w)
            self.assertIsNone(quality_eval.reprocess(rows[0]), w)

    def test_no_start_far_after_the_report(self):
        # 「4月21日」 in a report of 2026-11 was 2027-04-21 (E1)
        for r in quality_eval.scored(GOLDEN):
            e = quality_eval.reprocess(r)
            if e and e.get("start") and r.get("publishedAt"):
                ahead = (date.fromisoformat(e["start"]) - date.fromisoformat(quality_eval.day_of(r["publishedAt"]))).days
                self.assertLessEqual(ahead, dates.AHEAD_DAYS + 31, r["title"])
        self.assertEqual(dates.parse("4月21日", "2026-11-19")[0], "2026-04-21")

    def test_patrol_and_other_countries_notices(self):
        # the board joined a Chinese air patrol over the East China Sea to twelve US and Korean NOTAMs
        pairs = [p for p in PAIRS if p["layer"] == "event-notice" and p["label"] == "different"]
        self.assertGreaterEqual(len(pairs), 5)
        by_url = {r["url"]: r for r in GOLDEN}
        for p in pairs:
            self.assertFalse(quality_eval.pair_same(p, by_url), p["pair_id"])

    def test_areas_in_golden(self):
        rows = quality_eval.load("areas.jsonl")
        self.assertEqual({r["id"] for r in rows} >= {"LYG153/2026", "LN432/2026", "LN435/2026"}, True)
        for r in rows:
            self.assertEqual(sum(r["expect_polygons"]), len(r["points"]), r["id"])


class Rules(unittest.TestCase):
    def test_spans_in_words(self):
        self.assertEqual(dates.parse("November 17 to 27", "2026-11-18")[:2], ("2026-11-17", "2026-11-27"))
        self.assertEqual(dates.parse("Nov. 9 through 22", "2026-11-21")[:2], ("2026-11-09", "2026-11-22"))
        self.assertEqual(dates.parse("Nov. 16-20, 2026", "2026-11-21")[:2], ("2026-11-16", "2026-11-20"))
        self.assertEqual(dates.parse("Nov 12 to Dec 3", "2026-11-10")[:2], ("2026-11-12", "2026-12-03"))
        self.assertEqual(dates.parse("7日至22日", "2026-11-21")[:2], ("2026-11-07", "2026-11-22"))
        self.assertIsNone(dates.parse("21日", "2026-11-21"))
        # the second number must be a later day, not a count
        self.assertEqual(dates.parse("Nov. 5 to 12 locations", "2026-11-21")[:2], ("2026-11-05", "2026-11-05"))
        self.assertEqual(dates.parse("Nov. 20 to 5", "2026-11-21")[:2], ("2026-11-20", "2026-11-20"))
        self.assertIsNone(dates.parse("7日至22日", None))

    def test_one_day_under_way_is_a_start(self):
        self.assertEqual(extract.period("November 28", "2026-11-28", "ongoing"), ("2026-11-28", None, "day"))
        self.assertEqual(extract.period("令和８年１０月１４日（水）", "2026-10-15", "completed"), ("2026-10-14", "2026-10-14", "day"))
        self.assertEqual(extract.period("November 17 to 27", "2026-11-18", "ongoing"), ("2026-11-17", "2026-11-27", "day"))

    def test_not_an_exercise(self):
        self.assertTrue(extract.not_an_exercise("", {"titleJa": "ベトナム軍 BMP-1訓練事故"}))
        self.assertTrue(extract.not_an_exercise("", {"titleJa": "ウクライナ無人艇、ロシア艦艇攻撃"}))
        self.assertTrue(extract.not_an_exercise("Japan to use Indian ranges under new pact", {"titleJa": "日印ミサイル訓練"}))
        for ja in ("原子力事故対処訓練", "対艦攻撃訓練を実施", "戦闘機の空中戦闘訓練", "爆発物処理の訓練", "墜落機の捜索救難訓練"):
            self.assertFalse(extract.not_an_exercise("", {"titleJa": ja}), ja)
        # drills under an agreement, and a drill's own sinking, engagement and explosions, stay exercises (review of #226)
        for title in ("Philippines, Japan hold first drills under reciprocal access agreement", "日豪円滑化協定に基づく初の共同訓練",
                      "US, Philippines agree to expand Balikatan; drills begin"):
            self.assertFalse(extract.not_an_exercise(title, {"titleJa": "共同訓練"}), title)
        for content in ("退役艦を対艦ミサイルで撃沈した", "SINKEX で標的艦を撃沈", "紅藍両軍が模擬交戦を行った", "上陸作戦訓練で爆発音が響いた"):
            self.assertFalse(extract.not_an_exercise("", {"titleJa": "演習", "content": content}), content)
        # ... but an accident in a drill, a war's attack on a target, and an agreement to hold drills stay out (re-review of #226)
        for content in ("実弾訓練中の爆発で2人死亡", "演習中の戦車が爆発し3人死亡", "訓練中に想定外の事故が発生", "靶場で事故",
                        "対抗演習中に戦闘機が墜落", "ウクライナの無人艇がロシア艦を標的に撃沈", "Three soldiers killed during live-fire drill"):
            self.assertTrue(extract.not_an_exercise("", {"titleJa": "演習", "content": content}), content)
        for title in ("Japan, India agree to hold joint missile drills", "India, Japan agree to conduct missile training in India",
                      "日印、合意 共同訓練を実施へ"):
            self.assertTrue(extract.not_an_exercise(title, {"titleJa": "共同訓練"}), title)
        for content in ("爆発物処理の訓練", "負傷者の搬送訓練"):
            self.assertFalse(extract.not_an_exercise("", {"titleJa": "演習", "content": content}), content)
        self.assertFalse(extract.not_an_exercise_event({"titleJa": "共同訓練", "sources": [
            {"title": "Philippines, Japan hold first drills under reciprocal access agreement"}]}))
        self.assertFalse(extract.validate({"relevant": True, "kind": "exercise", "titleJa": "戦車砲弾爆発事故", "status": "completed",
                                           "region": "kyushu"}, {"title": "t"}, "", "2026-11-19")["relevant"])

    def test_areas(self):
        for place, rid in [("雲壤港", "southeast-asia"), ("文莱", "southeast-asia"), ("北部湾", "south-china-sea"), ("KUNSAN AIR BASE", "korea"),
                           ("ボリナオ", "philippines"), ("車里雅宾スキー切バールク靶場", "russia"), ("大 Cheng Bay", "china"),
                           ("静岡県、愛知県、三重県及び宮崎県内", "japan"), ("宮崎県", "kyushu"), ("エアレクソン空軍基地", "north-pacific")]:
            self.assertEqual(regions.from_place(place), rid, place)
        self.assertIsNone(regions.from_place("Poland says Russian missile targeted coalition exercise"))

    def test_board_takes_participants_notices_only(self):
        e = {"start": "2026-12-02", "end": "2026-12-02", "lat": 30.0, "lon": 125.5, "countries": ["中国"], "phase": "now"}
        us = {"issuer": {"country": "JP"}, "valid": {"start_utc": "2026-11-29T21:00Z", "end_utc": "2026-12-05T15:00Z"},
              "area": {"shapes": [{"kind": "point", "points": [[31.0, 127.0]]}]}, "original": {"text": "MULTIPLE U.S. MIL ACT"}}
        self.assertFalse(board.event_takes(e, us, date(2026, 12, 2)))
        self.assertTrue(board.event_takes({**e, "countries": ["米国"]}, us, date(2026, 12, 2)))
        self.assertTrue(board.event_takes(e, {**us, "issuer": {"country": "CN"}}, date(2026, 12, 2)))
        self.assertFalse(board.event_takes({**e, "countries": []}, {**us, "issuer": {"country": "CN"}}, date(2026, 12, 2)))


if __name__ == "__main__":
    unittest.main()
