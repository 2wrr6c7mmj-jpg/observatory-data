"""出来事との突き合わせ（nk/signs.py）。手で数えた小さな例だけで確かめる（取り込みの前段で回るので、本物の材料は見ない）。"""
import contextlib
import copy
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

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
        # 発射日 5 のうち 4 が窓の中。窓の日は 2+8+2+7+1＝20、窓の外は 11 日で発射 1。(4/20)÷(1/11)＝2.2
        self.assertEqual((p["launch_days"], p["with"], p["events"], p["hit"], p["window_days"], p["ratio"]), (5, 4, 5, 4, 20, 2.2))

    def test_shifts(self):
        # 発射 1 日・出来事 5 つ（窓は当日だけ）。ずらして発射日に重なるのは 1〜5 日の 5 通り、今は重ならない
        p = SG.period(spans(*[(f"2016-06-{d}", f"2016-06-{d}") for d in (10, 11, 12, 13, 14)]), (0, 0), "full", {n("2016-06-15")},
                      "2016-01-01", "2016-12-31")
        self.assertEqual((p["with"], p["shift_ge"], p["shift_le"], p["ratio"], p["verdict"]), (0, 364, 359, 0.0, "weak"))
        self.assertEqual(p["shift_mean"], 0.0)          # 5 ÷ 364
        # 今重なる時：ほかに重なるのは −3・−2・−1・+1 日の 4 通り
        p = SG.period(spans(*[(f"2016-06-{d}", f"2016-06-{d}") for d in (14, 15, 16, 17, 18)]), (0, 0), "full", {n("2016-06-15")},
                      "2016-01-01", "2016-12-31")
        self.assertEqual((p["with"], p["shift_ge"], p["shift_le"], p["ratio"], p["verdict"]), (1, 4, 364, None, "more"))

    def test_shift_mean(self):
        # 窓 5 日×5 つ（つながって 25 日）と、続く 100 日の発射。−182〜182 日の「伴った」を足して 364 で割る
        days = set(range(n("2016-06-01"), n("2016-06-01") + 100))
        sp = spans(*[(f"2016-07-{d:02d}", f"2016-07-{d + 4:02d}") for d in (1, 6, 11, 16, 21)])
        p = SG.period(sp, (0, 0), "full", days, "2016-01-01", "2016-12-31")
        first = n("2016-07-01")
        want = sum(len(days & set(range(first + s, first + s + 25))) for s in range(-182, 183) if s) / 364
        self.assertEqual((p["with"], p["shift_mean"]), (25, round(want, 1)))

    def test_verdict_at_the_limit(self):
        self.assertEqual([SG.verdict(18, 364), SG.verdict(19, 364), SG.verdict(364, 18), SG.verdict(364, 19)], ["more", "none", "less", "none"])

    # 2016〜2025 年の毎年 4 回（各 11 日の窓）と、発射日 730（5 日に 1 日）。窓の外と同じ割合なので差は無い
    MANY = [(f"{y}-{m}-10", f"{y}-{m}-17") for y in range(2016, 2026) for m in ("02", "05", "08", "11")]
    EVERY5 = set(range(n("2016-01-01"), n("2025-12-31") + 1, 5))

    def test_power_high_with_many_events(self):
        p = SG.period(spans(*self.MANY), (3, 0), "full", self.EVERY5, "2016-01-01", "2025-12-31")
        self.assertGreater(p["power"], 0.9)
        self.assertEqual(p["verdict"], "none")

    def test_power_low_with_few_events(self):
        for k in (5, 6):
            few = spans(*[(f"{2016 + i}-06-10", f"{2016 + i}-06-10") for i in range(k)])
            p = SG.period(few, (3, 0), "full", {d for d in self.EVERY5 if d % 25 == 0}, "2016-01-01", "2025-12-31")
            self.assertLess(p["power"], 0.3)
            self.assertIn(p["verdict"], ("weak", "more", "less"))
        # 3〜4 件の時の割合は、欄には出さないが同じ計算で低い
        for k in (3, 4):
            few = spans(*[(f"{2016 + i}-06-10", f"{2016 + i}-06-10") for i in range(k)])
            self.assertLess(SG.power(few, (3, 0), n("2016-01-01"), n("2025-12-31"), 143, "t"), 0.3)

    def test_power_is_the_same_every_time(self):
        a, b = (SG.period(spans(*self.MANY[:12]), (3, 0), "full", self.EVERY5, "2016-01-01", "2025-12-31", "x") for _ in range(2))
        self.assertEqual(a, b)
        self.assertEqual(round(a["power"], 2), a["power"])

    def test_power_matches_the_plain_count(self):
        """ビット演算の速い数え方が、定義どおりに period の決まりで数えた割合と近い。"""
        import random
        lo, hi, sp = n("2016-01-01"), n("2017-12-31"), spans(*[(f"2016-{m:02d}-10", f"2016-{m:02d}-14") for m in range(1, 13)])
        cover = {d for r in SG.windows(sp, (3, 0), lo, hi) for d in r}
        rng, p, hits = random.Random(1), 70 / (hi - lo + 1), 0
        for _ in range(150):
            days = {d for d in range(lo, hi + 1) if rng.random() < (2 * p if d in cover else p)}
            k = SG.with_count(SG.windows(sp, (3, 0), lo, hi), days)[0]
            ge = sum(SG.with_count(SG.windows(sp, (3, 0), lo, hi, s), days)[0] >= k for s in range(-SG.SHIFT, SG.SHIFT + 1) if s)
            hits += ge <= SG.LIMIT
        self.assertAlmostEqual(SG.power(sp, (3, 0), lo, hi, 70, "t"), hits / 150, delta=0.13)

    def test_bernoulli_rate(self):
        import random
        rng = random.Random(1)
        for a, b in ((0, 7), (7, 7), (1, 3), (1, 25)):
            got = sum(SG.sprinkle(rng, 1000, a, b).bit_count() for _ in range(200)) / 200000
            self.assertAlmostEqual(got, a / b, delta=0.01)

    def test_weak_only_replaces_none(self):
        # 件数の足りない系列でも、多い・少ない はそのまま
        self.assertEqual([SG.settle(v, 0.49) for v in ("more", "less", "none")], ["more", "less", "weak"])
        self.assertEqual([SG.settle(v, 0.5) for v in ("more", "less", "none")], ["more", "less", "none"])

    def test_too_few_events(self):
        p = SG.period(spans(*self.FIVE[:4]), (3, 3), "full", self.DAYS, "2016-01-01", "2016-01-31")
        self.assertEqual((p["events"], p["with"], p["hit"], p["ratio"], p["shift_ge"], p["shift_le"], p["verdict"]),
                         (4, 3, 3, None, None, None, "few"))
        self.assertIsNone(p["power"])
        self.assertIsNone(p["shift_mean"])

    def test_accompany_gives_only_the_count(self):
        p = SG.period(spans(*self.FIVE), (3, 3), "accompany", self.DAYS, "2016-01-01", "2016-01-31")
        self.assertEqual((p["with"], p["events"], p["hit"], p["ratio"], p["shift_ge"], p["shift_le"], p["verdict"]),
                         (4, 5, None, None, None, None, None))
        self.assertIsNone(p["power"])
        self.assertIsNone(p["shift_mean"])

    def test_document(self):
        days = ["2022-12-28", "2022-12-28", "2023-02-14", "2023-02-20", "2023-05-01"]          # 同じ日の 2 回は 1 日
        d = SG.count(source(), days, {"SRBM": {"2022-12-28", "2023-02-14"}, "_none": {"2023-05-01"}, "SLV": {"2012-04-13"}})
        self.assertEqual((d["asof"], d["from"]), ("2023-05-01", ["2016-01-01", "2022-01-01"]))
        by = {s["key"]: s for s in d["series"]}
        self.assertEqual([s["key"] for s in d["series"]], [s["key"] for s in SG.SERIES])
        core = by["anniversary-core"]["periods"]
        self.assertEqual([(p["launch_days"], p["with"], p["events"], p["verdict"]) for p in core], [(4, 1, 8, "more"), (4, 1, 2, "few")])
        # 窓は 4 日なので、4 つの発射日のどれかに重なる通りは 4×4＝16、うち 1 つはずらさない今
        self.assertEqual(core[0]["shift_ge"], 15)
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
    """材料が壊れていても発射の記録は公開し、signs.json は前のまま、理由を status.json に残す。"""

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
            (out / "signs.json").write_text("前のまま", encoding="utf-8")
            broken(src / "signs")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(B.main(src=src, out=out), 0)
            self.assertTrue((out / "launches.json").is_file())
            return (out / "signs.json").read_text(encoding="utf-8"), json.loads((out / "status.json").read_text(encoding="utf-8"))["signs_errors"]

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
