"""analysis.health の quality の節：演習の不変条件（E1〜E4）と衛星の評価の写し。
見本は tests/fixtures/exercises_quality（固定）。docs/data は読まない。標準ライブラリだけ。"""
import copy
import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from analysis import health as h
from tests.test_health import Base, good_files

FIX = Path(__file__).resolve().parent / "fixtures" / "exercises_quality"
CURRENT = json.loads((FIX / "current.json").read_text(encoding="utf-8"))
BOARD = json.loads((FIX / "board.json").read_text(encoding="utf-8"))
PRESENCE = {"version": "eval-presence-6", "generated_utc": "2026-12-02T00:11:13Z", "truth": "s2", "min_length_m": 50.0,
            "total": {"in_sample": {"min50": {"n": 44, "tp": 41, "recall": 0.976, "precision": 0.976, "accuracy": 0.955,
                                              "brier": 0.045, "auc": 0.738}},
                      "out_of_sample": {"min50": {"n": 693, "recall": 0.466, "precision": 0.552, "accuracy": 0.729,
                                                  "brier": 0.271, "auc": 0.653}}}}


def files(current=CURRENT, board=BOARD, presence=PRESENCE) -> dict:
    f = good_files()
    for rel, body in (("exercises/current.json", current), ("exercises/board.json", board),
                      ("sat/eval/presence.json", presence)):
        if body is not None:
            f[rel] = copy.deepcopy(body)
    return f


def ids(q, k):
    return [x["id"] for x in q["exercises"]["checks"][k]["items"]]


class ExercisesQualityTest(Base):
    def test_fixture(self):
        q = self.make(files()).build()["quality"]
        ex = q["exercises"]
        self.assertEqual(ex["events"], 4)
        self.assertEqual(ex["notices"], 4)
        # 2026-11 の記事の「4月21日」を 2027-04-21 にした事故
        self.assertEqual(ids(q, "E1"), ["646d30e948c5062c"])
        self.assertIn("完了なのに開始 2027-04-21 が最後の報道 2026-11-19", ex["checks"]["E1"]["items"][0]["detail"])
        self.assertEqual(ids(q, "E2"), ["646d30e948c5062c", "e13bd9fdee942f62"])
        # 座標 8 点で区域の無い LYG153 だけ（E4077 は 2 点、P5772 は Q 行を除いても区域あり）
        self.assertEqual(ids(q, "E3"), ["LYG153/2026"])
        self.assertEqual(ex["checks"]["E4"]["count"], 0)
        self.assertEqual(ex["state"], "warn")
        self.assertEqual([r["code"] for r in ex["reasons"]], ["E1_hit", "E2_hit", "E3_hit"])
        self.assertEqual(q["state"], "warn")

    def test_quality_does_not_change_source_state(self):
        out = self.make(files()).build()
        self.assertEqual(out["state"], "ok")
        self.assertEqual(out["quality"]["state"], "warn")

    def test_clean_events_are_ok(self):
        cur = copy.deepcopy(CURRENT)
        cur["events"] = [e for e in cur["events"] if e["id"] not in {"646d30e948c5062c", "e13bd9fdee942f62"}]
        board = copy.deepcopy(BOARD)
        board["items"][0]["notices"] = [n for n in board["items"][0]["notices"] if n["id"] != "LYG153/2026"]
        q = self.make(files(cur, board)).build()["quality"]
        self.assertEqual({k: v["count"] for k, v in q["exercises"]["checks"].items()}, {"E1": 0, "E2": 0, "E3": 0, "E4": 0})
        self.assertEqual(q["state"], "ok")

    def test_far_start_and_out_of_scope(self):
        cur = copy.deepcopy(CURRENT)
        e = next(x for x in cur["events"] if x["id"] == "e83cd1a72e2a8a46")
        e["start"] = "2027-08-01"      # 最初の報道（2026-11/12）から 180 日以上先。予定のまま
        e["status"] = "planned"
        e["region"] = "indian-ocean"
        q = self.make(files(cur)).build()["quality"]
        self.assertIn("e83cd1a72e2a8a46", ids(q, "E1"))
        self.assertRegex(next(x for x in q["exercises"]["checks"]["E1"]["items"] if x["id"] == "e83cd1a72e2a8a46")["detail"],
                         r"日先")
        self.assertEqual(ids(q, "E4"), ["e83cd1a72e2a8a46"])

    def test_announced_exercise_completed_later_is_not_e1(self):
        """予告の記事（開始の 2 週間前）と、完了を報じた後の記事。merge は最新の報道の status を採る。"""
        jst = timezone(timedelta(hours=9))
        ms = lambda d: int(datetime.fromisoformat(d).replace(tzinfo=jst).timestamp() * 1000)
        cur = copy.deepcopy(CURRENT)
        base = next(x for x in cur["events"] if x["id"] == "e83cd1a72e2a8a46")
        cases = [
            # バリカタン2025 の形：完了を報じた最後の記事が開始の日
            dict(base, id="announced-1", start="2025-04-21", end="2025-05-09", status="completed",
                 firstReported=ms("2025-04-07T10:00"), lastReported=ms("2025-04-21T18:00")),
            # バリカタン2024 の形：予告の記事 1 本だけで、終了日を過ぎて完了になった
            dict(base, id="announced-2", start="2024-04-22", end="2024-05-10", status="completed",
                 firstReported=ms("2024-04-16T10:00"), lastReported=ms("2024-04-16T10:00")),
        ]
        cur["events"] = cases
        q = self.make(files(cur)).build()["quality"]
        self.assertEqual(q["exercises"]["checks"]["E1"]["count"], 0)

    def test_unexpected_shapes_do_not_stop_health(self):
        cur = copy.deepcopy(CURRENT)
        cur["events"][0]["region"] = ["kyushu"]          # 配列（集合の要素にできない）
        board = copy.deepcopy(BOARD)
        board["items"][0]["notices"].append("LYG999/2026")  # 辞書でない要素
        out = self.make(files(cur, board)).build()
        self.assertEqual(out["quality"]["state"], "unknown")
        self.assertIn("error", out["quality"])
        self.assertEqual(out["state"], "ok")                 # 既存の監視はそのまま
        self.assertTrue(h.annotations(out)[-1].startswith("::notice title=health summary::"))

    def test_deployment_with_accident_word_is_not_e2(self):
        cur = copy.deepcopy(CURRENT)
        for e in cur["events"]:
            e["kind"] = "deployment"
        q = self.make(files(cur)).build()["quality"]
        self.assertEqual(q["exercises"]["checks"]["E2"]["count"], 0)

    def test_missing_files(self):
        q = self.make(files(current=None, board=None, presence=None)).build()["quality"]
        self.assertEqual(q["exercises"]["state"], "unknown")
        self.assertEqual(q["sat_presence"]["state"], "unknown")
        self.assertEqual(q["state"], "unknown")
        # 板だけ無いときは事象の確かめは続ける
        q = self.make(files(board=None)).build()["quality"]
        self.assertEqual(q["exercises"]["notices"], None)
        self.assertEqual(q["exercises"]["checks"]["E1"]["count"], 1)

    def test_notice_latitudes(self):
        self.assertEqual(h.notice_latitudes("34-55.500N 119-14.900E, 38-46N122-11E 北纬34°55.5′、东经119°"), 3)
        self.assertEqual(h.notice_latitudes("Q)RJJJ/QWELW/IV/BO/W/000/020/2543N12700E031 E)351055N1380723E-3505N13806E"), 2)
        self.assertEqual(h.notice_latitudes("PSN 34°55'30\"N 119°14'E"), 1)

    def test_annotations_before_summary(self):
        lines = h.annotations(self.make(files()).build())
        self.assertTrue(any(ln.startswith("::warning title=health quality exercises::演習の E3") for ln in lines))
        self.assertTrue(lines[-1].startswith("::notice title=health summary::"))


class SatPresenceQualityTest(Base):
    def test_copied_numbers(self):
        sat = self.make(files()).build()["quality"]["sat_presence"]
        self.assertEqual(sat["version"], "eval-presence-6")
        self.assertEqual(sat["in_sample"], {"n": 44, "recall": 0.976, "precision": 0.976, "accuracy": 0.955,
                                            "brier": 0.045, "auc": 0.738})
        self.assertEqual(sat["out_of_sample"]["n"], 693)
        self.assertEqual(sat["state"], "ok")

    def test_broken(self):
        sat = self.make(files(presence={"version": "x"})).build()["quality"]["sat_presence"]
        self.assertEqual(sat["state"], "unknown")


if __name__ == "__main__":
    unittest.main()
