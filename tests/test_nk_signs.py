"""出来事との突き合わせ（nk/signs.py）。手で数えた小さな例だけで確かめる（取り込みの前段で回るので、本物の材料は見ない）。"""
import contextlib
import copy
import io
import itertools
import json
import random
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from nk import build as B
from nk import signs as SG

ROOT = Path(__file__).resolve().parents[1]
URL = "https://example.org/a"


def n(day):
    return SG._day(day)


def spans(*xs):
    return [(n(a), n(b)) for a, b in xs]


def shot(day, kind, tail="a", counted=True, reason=None):
    return {"published": day, "published_jst": day, "imaged": None, "title": "t", "source_url": f"{URL}/{day}-{kind}-{tail}", "place": "甲",
            "kind": kind, "basis": "例", "counted": counted, "reason": reason}


def source():
    """どの系列にも 1 件ずつある、形の正しい材料。"""
    row = lambda s, a, b: {"series": s, "start": a, "end": b, "name": s, "source_url": URL, "basis": "例"}   # noqa: E731
    return {
        "anniversaries": {"source_url": URL, "days": [{"series": "anniversary-core", "day": "02-16", "from": 2015, "name": "甲"},
                                                      {"series": "anniversary-other", "day": "12-27", "from": 2023, "name": "乙"}]},
        "rows": [row("exercise-command", "2023-03-13", "2023-03-23"), row("politics-party", "2022-12-26", "2022-12-31"),
                 row("politics-assembly", "2023-01-17", "2023-01-18"), row("politics-parade", "2023-02-08", "2023-02-08"),
                 row("exercise-trilateral", "2023-02-22", "2023-02-22")],
        "imagery": {"source_name": "例", "source_url": URL, "checked": "2023-06-01",
                    "rows": [shot("2023-01-31", "change"), shot("2023-02-13", "quiet"), shot("2023-02-13", "change", "b"),
                             shot("2023-04-20", "other", counted=False, reason="解説")]},
        "missing": [{"series": "exercise-command", "year": 2022, "name": "丙", "status": "date-incomplete", "start_known": "2022-04-18",
                     "end_known": None, "reason": "終わりが無い", "source_url": URL},
                    {"series": "exercise-command", "year": 2018, "name": "丁", "status": "cancelled", "start_known": None,
                     "end_known": None, "reason": "取りやめ", "source_url": URL}],
    }


class TestCount(unittest.TestCase):
    # 期間は 2016-01-01〜2016-01-31 の 31 日。窓は 3 日前〜3 日後
    DAYS = {n(d) for d in ("2016-01-02", "2016-01-10", "2016-01-12", "2016-01-25", "2016-01-31", "2015-12-31")}
    FIVE = (("2015-12-28", "2015-12-30"),    # 窓 12-25〜01-02 → 期間の中は 01-01〜01-02（2 日。01-02 の発射）
            ("2016-01-09", "2016-01-10"),    # 窓 01-06〜01-13（8 日。01-10・01-12）
            ("2016-01-12", "2016-01-12"),    # 窓 01-09〜01-15（前の窓と重なり、足すのは 14・15 の 2 日。01-10・01-12）
            ("2016-01-20", "2016-01-20"),    # 窓 01-17〜01-23（7 日。発射なし）
            ("2016-02-03", "2016-02-05"),    # 窓 01-31〜02-08 → 01-31 の 1 日（01-31 の発射）
            ("2016-02-10", "2016-02-10"))    # 窓は期間に掛からない

    def test_overlap_and_edges(self):
        p = SG.period(spans(*self.FIVE), (3, 3), "full", self.DAYS, "2016-01-01", "2016-01-31")
        # 発射日 5 のうち 4 が窓の中。窓の日は 2+8+2+7+1＝20。束は 01-02、01-10・01-12、01-25・01-31 の 3 つ（01-02 と 01-10 は 8 日空く）
        self.assertEqual((p["launch_days"], p["with"], p["events"], p["hit"], p["window_days"], p["clusters"]), (5, 4, 5, 4, 20, 3))

    def test_clusters(self):
        # 隣まで 7 日以内はつながる。8 日空けば切れる
        self.assertEqual(SG.clusters([20, 1, 8, 16, 24]), [[1, 8], [16, 20, 24]])
        self.assertEqual(SG.clusters([]), [])

    def plain(self, wins, days, lo, hi):
        """束の動かし方を全部並べて数える、別の数え方。戻り値は（今の数, 平均, 多い側の p, 少ない側の p）。"""
        cover = {d for r in wins for d in r}
        bundles = []
        for d in sorted(days):
            if bundles and d - bundles[-1][-1] <= 7:
                bundles[-1].append(d)
            else:
                bundles.append([d])
        moves = [[sum(d + s in cover for d in c) for s in range(-30, 31) if lo <= c[0] + s and c[-1] + s <= hi] for c in bundles]
        now, all_ways = sum(d in cover for d in days), [sum(x) for x in itertools.product(*moves)]
        same = sum(x == now for x in all_ways) / 2
        return (now, sum(all_ways) / len(all_ways), (sum(x > now for x in all_ways) + same) / len(all_ways),
                (sum(x < now for x in all_ways) + same) / len(all_ways))

    def test_matches_the_plain_count(self):
        """畳み込みの確率が、全部の動かし方を並べた数えと合う（期間の端・つながった束・重なる窓を含む）。"""
        lo, hi = n("2016-01-01"), n("2016-06-30")
        wins = SG.windows(spans(("2016-01-05", "2016-01-05"), ("2016-03-01", "2016-03-04"), ("2016-03-06", "2016-03-06"), ("2016-06-28", "2016-07-02")), (3, 3), lo, hi)
        for ds in (("2016-01-02", "2016-03-01", "2016-06-30"), ("2016-01-01", "2016-01-08", "2016-03-03", "2016-03-10", "2016-03-12"),
                   ("2016-02-20", "2016-02-21", "2016-02-22", "2016-06-25"), ("2016-04-10",)):
            days = {n(d) for d in ds}
            got = SG.Field(wins, lo, hi).compare(SG.clusters(d - lo for d in days))
            for x, y in zip(got, self.plain(wins, days, lo, hi)):
                self.assertAlmostEqual(x, y, places=9, msg=ds)

    def test_fast_spread_is_the_plain_spread(self):
        """形ごとに覚える速い数え方が、1 日ずつ動かして数えた物と同じ値になり、同じ乱数から同じ見つける力が出る。"""
        def slow(field, c):
            a, b = max(0, c[0] - SG.MOVE), min(field.n - 1 - (c[-1] - c[0]), c[0] + SG.MOVE)
            ways = [0] * (len(c) + 1)
            for t in range(a - c[0], b - c[0] + 1):
                ways[sum(field.cover[d + t] for d in c)] += 1
            while len(ways) > 1 and not ways[-1]:
                ways.pop()
            return [w / (b - a + 1) for w in ways]
        lo, hi, rng = n("2016-01-01"), n("2017-12-31"), random.Random(4)
        field = SG.Field(SG.windows(spans(*[(f"2016-{m:02d}-10", f"2016-{m:02d}-14") for m in range(1, 13)], ("2016-01-01", "2016-01-02"), ("2017-12-30", "2018-01-03")), (3, 3), lo, hi), lo, hi)
        for _ in range(60):
            cs = SG.clusters({rng.randrange(field.n) for _ in range(120)} | {0, field.n - 1})
            for c in cs:
                self.assertEqual(field.spread(c), slow(field, c))
        with mock.patch.object(SG, "POWER_SETS", 40):
            fast = SG.power(field, cs[:12], lo, "x")
            with mock.patch.object(SG.Field, "spread", slow):
                self.assertEqual(SG.power(field, cs[:12], lo, "x"), fast)

    def test_events_listed_when_their_window_has_begun(self):
        """始まりの 1〜3 日前の発射は窓に入るので、その出来事も一覧に載せる。4 日前なら載せない。画像の報告は当日まで。"""
        self.enterContext(mock.patch.object(SG, "POWER_SETS", 1))
        starts = lambda day, key: [r["start"] for r in SG.count(source(), ["2022-05-01", day], {})["events"] if r["series"] == key]   # noqa: E731
        for day, there in (("2023-02-12", False), ("2023-02-13", True), ("2023-02-15", True), ("2023-02-16", True)):
            self.assertEqual("2023-02-16" in starts(day, "anniversary-core"), there, day)
        self.assertEqual([starts(d, "imagery-quiet") for d in ("2023-02-12", "2023-02-13")], [[], ["2023-02-13"]])

    def test_verdict_lines(self):
        say = lambda more, less, **p: SG.judge(more, less, {"x2": 0.0, "x3": 0.0, "x0": 0.0, **p})   # noqa: E731
        self.assertEqual([say(p, 1 - p) for p in (0.005, 0.00501, 0.05)], ["more-strong", "more-weak", "more-weak"])
        self.assertEqual([say(1 - p, p) for p in (0.005, 0.00501, 0.025)], ["less-strong", "less-weak", "less-weak"])
        # 少ない側の線は 2.5%。どちらでもない時は、多い側の見つける力で分ける
        self.assertEqual([say(0.0501, 0.9499, x2=x2, x3=x3) for x2, x3 in ((0.5, 0.9), (0.499, 0.5), (0.499, 0.499))], ["no-double", "no-triple", "unknown"])
        self.assertEqual(say(0.97, 0.03, x2=0.6, x3=0.9), "no-double")
        # 「多い」「少ない」は、見つける力に関係なくそのまま
        self.assertEqual([say(0.01, 0.99, x2=1.0, x3=1.0), say(0.99, 0.01, x2=1.0, x3=1.0)], ["more-weak", "less-weak"])

    # 2016〜2025 年の毎年 4 回（各 11 日の窓）
    MANY = [(f"{y}-{m}-10", f"{y}-{m}-17") for y in range(2016, 2026) for m in ("02", "05", "08", "11")]
    EVERY20 = set(range(n("2016-01-01"), n("2025-12-31") + 1, 20))

    def test_period_values(self):
        with mock.patch.object(SG, "POWER_SETS", 60):
            p = SG.period(spans(*self.MANY), (3, 0), "full", self.EVERY20, "2016-01-01", "2025-12-31", "x")
        self.assertEqual((p["events"], p["clusters"], p["launch_days"]), (40, 183, 183))
        self.assertAlmostEqual(p["ratio"], p["with"] / p["moved_mean"], places=3)
        self.assertAlmostEqual(p["p_more"] + p["p_less"], 1, places=4)
        # 件数の多い系列は、2 倍・3 倍の増えも、窓が空になる減りも見つかる
        self.assertGreater(p["power"]["x2"], 0.8)
        self.assertGreaterEqual(p["power"]["x3"], p["power"]["x2"])
        self.assertGreater(p["power"]["x0"], 0.9)

    def test_gathered_launches_are_more(self):
        # 毎年 4 回の窓の中にだけ発射がある
        days = {n(a) for a, _ in self.MANY}
        with mock.patch.object(SG, "POWER_SETS", 5):
            p = SG.period(spans(*self.MANY), (3, 0), "full", days, "2016-01-01", "2025-12-31", "x")
            self.assertEqual((p["with"], p["verdict"]), (40, "more-strong"))
            # 窓のすぐ外にだけある
            p = SG.period(spans(*self.MANY), (3, 0), "full", {d - 5 for d in days}, "2016-01-01", "2025-12-31", "x")
            self.assertEqual((p["with"], p["ratio"], p["verdict"]), (0, 0, "less-strong"))

    def test_power_low_with_few_events(self):
        few = spans(*[(f"{y}-06-10", f"{y}-06-10") for y in range(2016, 2021)])
        with mock.patch.object(SG, "POWER_SETS", 200):
            p = SG.period(few, (3, 0), "full", {d for d in self.EVERY20 if d % 3 == 0}, "2016-01-01", "2025-12-31", "x")
        self.assertLess(p["power"]["x3"], 0.5)
        self.assertEqual(p["power"]["x0"], 0)
        self.assertEqual(p["verdict"], "unknown")

    def test_power_is_the_same_every_time(self):
        with mock.patch.object(SG, "POWER_SETS", 30):
            a, b, c = (SG.period(spans(*self.MANY[:12]), (3, 0), "full", self.EVERY20, "2016-01-01", "2025-12-31", s) for s in ("x", "x", "y"))
        self.assertEqual(a, b)
        self.assertNotEqual(a["power"], c["power"])

    def test_made_up_launches_keep_the_rate_and_the_shapes(self):
        """力の土台：年ごとの率と、2 日以上の束の割合。率 0 の年には束が始まらない。"""
        rng, years, got = random.Random(1), [(0, 364, 0.05), (365, 729, 0.0), (730, 1094, 0.1)], [0, 0, 0]
        for _ in range(300):
            for d in SG.draw(rng, years, [(0, 2)], 1095):
                got[d // 365] += 1
        size = 1 + SG.POWER_LONG                       # 1 つの束の平均の日数（2 日の束だけの時）
        self.assertAlmostEqual(got[0] / 300, 365 * 0.05 * size, delta=1)
        self.assertAlmostEqual(got[2] / 300, 365 * 0.1 * size, delta=2)
        self.assertLess(got[1], 5)                      # 前の年の終わりの束の残りだけ

    def test_too_few_events(self):
        p = SG.period(spans(*self.FIVE[:4]), (3, 3), "full", self.DAYS, "2016-01-01", "2016-01-31")
        self.assertEqual((p["events"], p["with"], p["hit"], p["clusters"], p["verdict"]), (4, 3, 3, 3, "few"))
        self.assertEqual([p[k] for k in ("ratio", "moved_mean", "p_more", "p_less", "power")], [None] * 5)

    def test_accompany_gives_only_the_count(self):
        p = SG.period(spans(*self.FIVE), (3, 3), "accompany", self.DAYS, "2016-01-01", "2016-01-31")
        self.assertEqual((p["with"], p["events"]), (4, 5))
        self.assertEqual([p[k] for k in ("hit", "ratio", "moved_mean", "p_more", "p_less", "power", "verdict")], [None] * 7)

    def test_document(self):
        days = ["2022-12-28", "2022-12-28", "2023-02-14", "2023-02-20", "2023-05-01"]          # 同じ日の 2 回は 1 日
        self.enterContext(mock.patch.object(SG, "POWER_SETS", 5))
        d = SG.count(source(), days, {"SRBM": {"2022-12-28", "2023-02-14"}, "_none": {"2023-05-01"}, "SLV": {"2012-04-13"}})
        self.assertEqual((d["asof"], d["from"]), ("2023-05-01", ["2016-01-01", "2022-01-01"]))
        by = {s["key"]: s for s in d["series"]}
        self.assertEqual([s["key"] for s in d["series"]], [s["key"] for s in SG.SERIES])
        core = by["anniversary-core"]["periods"]
        self.assertEqual([(p["launch_days"], p["with"], p["events"], p["verdict"]) for p in core], [(4, 1, 8, core[0]["verdict"]), (4, 1, 2, "few")])
        # 窓は 02-13〜02-16 の 4 日。02-14・02-20 の束は 61 通りのうち、−4〜+2 日と −7〜−4 日で窓に掛かり、どちらも 1 日だけ入る。
        # 12-28 の束（+30 日で 01-27）と 05-01 の束（−30 日で 04-01）は窓に届かない。02-14 が窓に入るのは −1〜+2 日、02-20 は −7〜−4 日
        self.assertEqual((core[0]["moved_mean"], core[0]["p_more"], core[0]["p_less"]), (round(8 / 61, 4), round(4 / 61, 5), round(57 / 61, 5)))
        self.assertEqual(by["politics-party"]["periods"][0]["with"], 1)
        self.assertEqual(by["exercise-trilateral"]["periods"][0]["with"], 1)
        # 期間の中に発射日の無い区分（2012 年の SLV）は出さない
        self.assertEqual(by["anniversary-core"]["classes"], {"SRBM": {"with": 1, "launch_days": 2}, "_none": {"with": 0, "launch_days": 1}})
        # 出来事は asof まで。毎年の日は始まりの年から
        self.assertEqual([r["start"] for r in d["events"] if r["series"] == "anniversary-core"][:1], ["2016-02-16"])
        self.assertFalse([r for r in d["events"] if r["start"] > d["asof"]])
        self.assertEqual([r["name"] for r in d["missing"]], ["丙"])                              # 取りやめは入れない
        # 発射が増えなければ、何度作っても同じ
        self.assertEqual(SG.count(source(), days[::-1], {"SRBM": {"2022-12-28", "2023-02-14"}, "_none": {"2023-05-01"}}), d)

    def test_window_from_the_next_day(self):
        # 窓は翌日〜14 日後：当日と 15 日後の発射は入らず、翌日と 14 日後は入る
        rep = spans(("2016-03-01", "2016-03-01"))
        for day, k in (("2016-03-01", 0), ("2016-03-02", 1), ("2016-03-15", 1), ("2016-03-16", 0)):
            wins = SG.windows(rep, (-1, 14), n("2016-01-01"), n("2016-12-31"))
            self.assertEqual(SG.with_count(wins, {n(day)}), (k, 14), day)
        # 期間の最後の日の報告は、窓が期間に残らないので数えない
        self.assertEqual(SG.windows(rep, (-1, 14), n("2016-01-01"), n("2016-03-01")), [])

    def test_imagery_series(self):
        days = ["2016-05-01", "2018-04-22", "2018-04-23", "2023-02-14", "2023-02-27", "2023-02-28", "2023-05-01"]
        self.enterContext(mock.patch.object(SG, "POWER_SETS", 5))
        d = SG.count(source(), days, {"SRBM": set(days)})
        by = {s["key"]: s for s in d["series"]}
        ch, qu = by["imagery-change"], by["imagery-quiet"]
        # 期間は最初の報告の日から。発射の側も同じ期間だけ（区分ごとの数も）
        self.assertEqual([p["from"] for p in ch["periods"]], ["2018-04-23", "2022-01-01"])
        self.assertEqual([p["launch_days"] for p in ch["periods"]], [5, 4])
        self.assertEqual(ch["classes"]["SRBM"], {"with": 2, "launch_days": 5})
        # 01-31 の窓は 02-01〜02-14、02-13 の窓は 02-14〜02-27。02-14 は重なるので 1 日
        self.assertEqual([(p["with"], p["events"], p["hit"], p["window_days"], p["verdict"]) for p in ch["periods"]], [(2, 2, 2, 27, "few")] * 2)
        self.assertEqual([(p["with"], p["events"]) for p in qu["periods"]], [(2, 1)] * 2)
        # ほかの系列の期間は変えない
        self.assertEqual([p["from"] for p in by["anniversary-core"]["periods"]], ["2016-01-01", "2022-01-01"])
        self.assertEqual(by["anniversary-core"]["periods"][0]["launch_days"], 7)
        self.assertEqual([(r["start"], r["name"]) for r in d["events"] if r["series"] == "imagery-quiet"], [("2023-02-13", "甲の画像の報告：動きなし")])
        self.assertEqual(d["imagery"], {"source_name": "例", "source_url": URL, "counted": 3, "excluded": 1, "last": "2023-02-13", "checked": "2023-06-01"})

    def test_yearly_rows(self):
        rows = [r["start"] for r in SG.rows_until(source(), 2024) if r["series"] == "anniversary-other"]
        self.assertEqual(rows, ["2023-12-27", "2024-12-27"])


class TestKeepsPower(unittest.TestCase):
    """見つける力は、発射日・出来事の日付・決まりが同じなら前の値を使い、変わった時だけ計算する。"""
    DAYS = ["2022-12-28", "2023-02-14", "2023-02-20", "2023-05-01"]

    def count(self, src, days, prev):
        with mock.patch.object(SG, "power", return_value={"x2": 0.1, "x3": 0.2, "x0": 0.3}) as made:
            return SG.count(src, days, {}, prev), made.call_count

    def test_same_input_uses_the_old_values(self):
        first, made = self.count(source(), self.DAYS, None)
        self.assertGreater(made, 0)
        again, more = self.count(source(), self.DAYS[::-1], json.loads(json.dumps(first)))
        self.assertEqual((again, more), (first, 0))
        # 名前や出典の直しでは計算しない
        s = source()
        s["rows"][0]["name"] = "別の名"
        self.assertEqual(self.count(s, self.DAYS, first)[1], 0)

    def test_changed_or_broken_input_recounts(self):
        first, made = self.count(source(), self.DAYS, None)
        moved = source()
        moved["rows"][0]["end"] = "2023-03-24"
        self.assertEqual(self.count(moved, self.DAYS, first)[1], made)
        self.assertEqual(self.count(source(), self.DAYS + ["2023-05-02"], first)[1], made)
        with mock.patch.object(SG, "MORE", (0.005, 0.04)):
            self.assertEqual(self.count(source(), self.DAYS, first)[1], made)
        broken = [json.loads(json.dumps(first)) for _ in range(5)]
        for doc, v in zip(broken, (1.5, -0.1, float("nan"), True, "0.5")):
            for s in doc["series"]:
                for p in s["periods"]:
                    if p["power"]:
                        p["power"]["x2"] = v
        for bad in (*broken, {}, [], "x", {"stamp": first["stamp"]}, {**first, "series": [1]}, {**first, "series": [{"key": "anniversary-core", "periods": [{}]}]}):
            self.assertEqual(self.count(source(), self.DAYS, bad)[1], made, bad)


class TestSource(unittest.TestCase):
    def test_sample_passes(self):
        self.assertEqual(SG.check(source()), [])

    def test_length_at_the_limit(self):
        s = source()
        s["rows"][0].update(end="2023-06-20")          # 2023-03-13 から 100 日
        self.assertEqual(SG.check(s), [])

    def test_bad_shapes(self):
        def bad(change, part):
            s = copy.deepcopy(source())
            change(s)
            errs = SG.check(s)
            self.assertTrue(any(part in e for e in errs), (part, errs))
        bad(lambda s: s["rows"][0].update(start="2023-02-30"), "実在する日")
        bad(lambda s: s["rows"][0].update(end="2023-03-01"), "end より後")
        bad(lambda s: s["rows"][0].update(end="2023-06-21"), "期間が 101 日")
        bad(lambda s: s["rows"][0].update(source_url="ftp://a/b"), "source_url")
        bad(lambda s: s["rows"][0].update(source_url="javascript:alert(1)"), "source_url")
        bad(lambda s: s["rows"][0].update(series="zz"), "系列が表に無い")
        bad(lambda s: s["rows"][0].update(name=" "), "name")
        bad(lambda s: s["rows"].append(dict(s["rows"][0], name="別の名")), "2 度")
        bad(lambda s: s["rows"].pop(0), "exercise-command：出来事が 1 つも無い")
        bad(lambda s: s["anniversaries"]["days"][0].update(day="02-29"), "MM-DD")
        bad(lambda s: s["anniversaries"]["days"][0].update({"from": "2015"}), "from")
        bad(lambda s: s["anniversaries"]["days"].append(dict(s["anniversaries"]["days"][0])), "2 度")
        im = lambda **k: lambda s: s["imagery"]["rows"][0].update(k)   # noqa: E731
        bad(im(published_jst="2023-02-02"), "当日か翌日")
        bad(im(published="2023-13-01"), "実在する日")
        bad(im(imaged="2023-02-01"), "imaged")
        bad(im(kind="maybe"), "kind")
        bad(im(kind="other"), "change か quiet")
        bad(im(counted=False), "reason を書く")
        bad(im(counted=1), "counted")
        bad(im(basis=""), "basis")
        bad(im(source_url="ftp://a/b"), "source_url")
        bad(lambda s: s["imagery"]["rows"].append(dict(s["imagery"]["rows"][0], place="乙")), "同じ記事")
        bad(lambda s: s["imagery"]["rows"].pop(1), "imagery-quiet：出来事が 1 つも無い")
        bad(lambda s: s["imagery"].update(checked=None), "checked")
        bad(lambda s: s["rows"][0].update(series="imagery-change"), "系列が表に無い")
        bad(lambda s: s["missing"][0].update(status="maybe"), "status")
        bad(lambda s: s["missing"][0].update(start_known="4/18"), "start_known")


class TestBuildKeepsGoing(unittest.TestCase):
    """材料が壊れていても発射の記録は公開し、signs2.json は前のまま、理由を status.json に残す。"""

    def build(self, broken):
        with tempfile.TemporaryDirectory() as d:
            src, out = Path(d) / "source", Path(d) / "out"
            src.mkdir()
            out.mkdir()
            for f in ("releases.jsonl", "cns.json", "mod_types.json"):
                shutil.copy(ROOT / "nk" / "source" / f, src / f)
            s = source()
            (src / "signs").mkdir()
            for f, doc in (("anniversaries.json", s["anniversaries"]), ("exercises.json", {"rows": s["rows"][:1] + s["rows"][4:]}),
                           ("politics.json", {"rows": s["rows"][1:4]}), ("missing.json", {"rows": s["missing"]}), ("imagery.json", s["imagery"])):
                (src / "signs" / f).write_text(json.dumps(doc), encoding="utf-8")
            (out / "signs2.json").write_text("前のまま", encoding="utf-8")
            broken(src / "signs")
            with contextlib.redirect_stdout(io.StringIO()), mock.patch.object(SG, "POWER_SETS", 2):
                self.assertEqual(B.main(src=src, out=out), 0)
            self.assertTrue((out / "launches.json").is_file())
            self.assertFalse((out / "signs.json").exists())          # 第 1 版は、もう書かない
            return (out / "signs2.json").read_text(encoding="utf-8"), json.loads((out / "status.json").read_text(encoding="utf-8"))["signs_errors"]

    def test_good(self):
        text, errs = self.build(lambda p: None)
        self.assertEqual(errs, [])
        self.assertEqual(len(json.loads(text)["series"]), len(SG.SERIES))

    def test_broken_missing_and_wrong(self):
        for change in (lambda p: (p / "missing.json").unlink(), lambda p: (p / "imagery.json").unlink(), lambda p: (p / "politics.json").write_text("{", encoding="utf-8"),
                       lambda p: (p / "exercises.json").write_text('{"rows": [1]}', encoding="utf-8"), shutil.rmtree):
            text, errs = self.build(change)
            self.assertEqual((text, len(errs)), ("前のまま", 1), errs)


if __name__ == "__main__":
    unittest.main()
