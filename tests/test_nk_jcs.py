"""韓国軍だけが発表した発射の表（nk/jcs.py、nk/source/jcs.json）。"""
import contextlib
import copy
import io
import json
import tempfile
import unittest
from pathlib import Path

from nk import build as B
from nk import jcs as J
from nk import update
from nk.schema import validate_event, validate_launch
from tests.test_nk_build import NEWS, cns, release

SITES = B.load_sites()
U = "https://example.org/"


def hand(**k):
    return {"date": "2022-11-05", "time_jst": "11:32", "time_text": "11時32分頃", "site": None, "site_text": "平安北道 東林一帯", "area_text": "黄海",
            "shots": 4, "min_shots": 4, "shots_text": "4発", "kind_text": "短距離弾道ミサイル", "kind_certain": True, "class": "SRBM", "apogee_km": 20,
            "range_km": 130, "announced_by": "韓国軍合同参謀本部", "checked": "2026-12-23",
            "sources": [{"name": "甲", "url": U + "a"}, {"name": "乙", "url": U + "b"}], **k}


def yellow(date, time, **k):
    return dict(cns(date, time, **k), landing="yellow-sea")


def mod(text, day="令和４年１１月５日", page="2022/11/05b.html", told=None):
    r = release(NEWS + page, day, text)
    r["published_jst"] = told
    return r


class TestJoin(unittest.TestCase):
    def ids(self, rows, parsed=(), cs=()):
        out = B.build(list(parsed), list(cs), SITES, jcs=rows)
        for e in out["events"]:
            self.assertEqual(validate_event({k: v for k, v in e.items() if k != "source"}), [])
        for r in out["launches"]:
            self.assertEqual(validate_launch(r), [])
        return [(e["id"], e["source"]) for e in out["events"]], [x["event"] for x in out["jcs_unused"]]

    ALONE = ([("2022-11-05-a", "jcs")], [])

    def test_alone(self):
        out = B.build([], [], SITES, jcs=[hand()])
        e, rows = out["events"][0], out["launches"]
        self.assertEqual((e["shots"], e["mod_shots"], e["cns_shots"], len(rows)), (4, None, None, 4))
        self.assertEqual([r["time_jst"]["v"] for r in rows], ["11:32", None, None, None])
        self.assertEqual({(r["missile"]["key"], r["missile"]["class"], r["missile"]["class_basis"]) for r in rows}, {(None, "SRBM", "jcs")})
        self.assertEqual(out["crosscheck"], [])

    def test_several(self):
        """「数発」は発数を空にして文字だけ残し、発の行は 1 つ。地名だけの発射地は推定の位置。"""
        out = B.build([], [], SITES, jcs=[hand(shots=None, min_shots=2, shots_text="数発", site="wonsan")])
        e, rows = out["events"][0], out["launches"]
        self.assertEqual((e["shots"], e["min_shots"], e["shots_text"], len(rows), rows[0]["site"]["basis"]), (None, 2, "数発", 1, "provisional"))

    def test_the_ministry_or_cns_comes_first(self):
        said = "北朝鮮は、本日１１時４０分頃、弾道ミサイルを４発発射しました。落下したのは黄海と推定されます。"
        self.assertEqual(self.ids([hand()], [mod(said)]), ([("2022-11-05-a", "mod")], ["2022-11-05-a"]))
        self.assertEqual(self.ids([hand()], cs=[yellow("2022-11-05", "11:32")]), ([("2022-11-05-a", "cns")], ["2022-11-05-a"]))
        self.assertEqual(self.ids([hand()], cs=[yellow("2022-11-05", None)]), ([("2022-11-05-a", "cns")], ["2022-11-05-a"]))      # 時刻の無い記録
        # CNS の日付が 1 日ずれていても、同じ時刻・同じ海なら同じ発射
        self.assertEqual(self.ids([hand()], cs=[yellow("2022-11-04", "11:30")]), ([("2022-11-04-a", "cns")], ["2022-11-04-a"]))

    def test_first_report_without_rows(self):
        """初報（発の行が無い）は、発表の時刻が発射の直後なら同じ発射、半日後なら別の発射。"""
        flash = "北朝鮮から弾道ミサイルの可能性があるものが発射されました。"
        self.assertEqual(self.ids([hand()], [mod(flash, told="2022-11-05T11:45")])[1], ["2022-11-05-a"])
        self.assertEqual(self.ids([hand()], [mod(flash, told=None)])[1], ["2022-11-05-a"])
        self.assertEqual(self.ids([hand()], [mod(flash, told="2022-11-05T23:45")]), ([("2022-11-05-a", "mod"), ("2022-11-05-b", "jcs")], []))

    def test_another_launch_of_the_day_stays(self):
        both = lambda s: ([("2022-11-05-a", s), ("2022-11-05-b", "jcs")], [])   # noqa: E731
        self.assertEqual(self.ids([hand()], cs=[yellow("2022-11-05", "08:00")]), both("cns"))
        self.assertEqual(self.ids([hand()], [mod("北朝鮮は、本日８時００分頃、弾道ミサイルを１発発射しました。")]), both("mod"))
        self.assertEqual(self.ids([hand()], cs=[cns("2022-11-05", "11:32")]), both("cns"))                       # 同じ時刻でも海が反対
        self.assertEqual(self.ids([hand(site="wonsan", area_text="日本海")], cs=[cns("2022-11-05", "11:32", "sohae")]), both("cns"))   # 発射地が遠い

    def test_next_day(self):
        """防衛省の発表の日付は動かさない。日をまたぐ直前と直後は、時刻の差で見る。"""
        late = mod("北朝鮮は、本日１１時３２分頃、弾道ミサイルを１発発射しました。", "令和４年１１月６日", "2022/11/06b.html")
        self.assertEqual(self.ids([hand()], [late]), ([("2022-11-05-a", "jcs"), ("2022-11-06-a", "mod")], []))
        self.assertEqual(self.ids([hand(time_jst="23:50")], cs=[yellow("2022-11-06", "00:05")])[1], ["2022-11-06-a"])

    def test_several_salvos_of_one_day(self):
        self.assertEqual(self.ids([hand(time_jst="18:00"), hand()], cs=[yellow("2022-11-05", "11:32")]),
                         ([("2022-11-05-a", "cns"), ("2022-11-05-b", "jcs")], ["2022-11-05-a"]))


class TestTable(unittest.TestCase):
    def test_real_table(self):
        rows, errs = J.load(sites=SITES)
        self.assertEqual(errs, [])
        self.assertTrue(rows)

    def test_bad_rows(self):
        self.assertEqual(J.check([hand()], SITES), ([hand()], []))
        for change, part in (({"sources": hand()["sources"][:1]}, "2 つ以上"), ({"sources": hand()["sources"][:1] * 2}, "2 つ以上"), ({"date": "2022-02-30"}, "実在する日"),
                             ({"time_jst": None}, "HH:MM"), ({"shots": 5}, "min_shots"), ({"shots": None, "min_shots": 0}, "min_shots"), ({"class": "CRBM"}, "class"),
                             ({"site": "zz"}, "site"), ({"shots": "4"}, "min_shots"), ({"area_text": "東シナ海"}, "area_text"), ({"checked": None}, "checked"), ({"missile": "kn-23"}, "欄が違う")):
            other = hand(date="2022-12-01")
            rows, errs = J.check([hand(**copy.deepcopy(change)), other], SITES)
            self.assertEqual(rows, [other])                                    # 誤りのある行だけを飛ばす
            self.assertTrue(any(part in e for e in errs), change)
        rows, errs = J.check([hand(), hand(), 1], SITES)
        self.assertEqual((len(rows), len(errs)), (1, 2))

    def test_unreadable_table_does_not_stop(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "jcs.json"
            self.assertEqual(J.load(p), ([], []))
            for text in ("{", "[]", '{"rows": 1}'):
                p.write_text(text, encoding="utf-8")
                rows, errs = J.load(p)
                self.assertEqual((rows, len(errs)), ([], 1), text)

    def test_build_goes_on_and_the_command_tells(self):
        """表の書き誤りがあっても公開データを作り、nk.update signs が失敗で知らせる。"""
        with tempfile.TemporaryDirectory() as d:
            src, out = Path(d) / "source", Path(d) / "out"
            src.mkdir()
            (src / "releases.jsonl").write_text("", encoding="utf-8")
            (src / "cns.json").write_text(json.dumps({"rows": [yellow("2022-11-05", "08:00")]}), encoding="utf-8")
            (src / "jcs.json").write_text(json.dumps({"rows": [hand(), hand(date="2022-13-01")]}), encoding="utf-8")
            said = io.StringIO()
            with contextlib.redirect_stdout(said):
                self.assertEqual(B.main(src=src, out=out), 0)
                st = json.loads((out / "status.json").read_text(encoding="utf-8"))
                (out / "status.json").write_text(json.dumps({**st, "signs_errors": []}), encoding="utf-8")
                self.assertEqual(update.main(["signs", "--status", str(out / "status.json")]), 1)
            self.assertEqual(st["events_by_source"], {"cns": 1, "jcs": 1})
            self.assertEqual(st["jcs_same_day"], [{"date": "2022-11-05", "event": "2022-11-05-b", "others": ["2022-11-05-a"]}])
            self.assertEqual(len(st["jcs_errors"]), 1)
            self.assertIn("::error title=nk-update jcs::", said.getvalue())
            self.assertIn("::warning title=nk-update jcs::", said.getvalue())


if __name__ == "__main__":
    unittest.main()
