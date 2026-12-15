"""Reading the 統幕 release text into sightings (jso/pipeline/jsoparse.py) and the hand fixes of the base database
(jso/source/fixes.json, jso.update.apply_fixes): a ship named without its class, and two strait passages written in
one sentence."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from jso import update

jp = update.jsoparse()

HEAD = "令和７年１２月１２日統 合 幕 僚 監 部中国海軍艦艇の動向について"


def parse(body, pub="2025-12-12", nation="CN", head=HEAD):
    return jp.parse_release("2025/p20251212_99", pub, head + body, domain_hint="ship", nation_hint=nation)


def hulls(s):
    return [(u["class_jp"], u["hull_no"], u["name"]) for u in s["units"]]


def passages(r):
    return [(s["observed_date"], s["observed_date_end"], s["strait"], s["waters_from"], s["waters_to"])
            for s in r["sightings"] if s["strait"]]


class NamedShip(unittest.TestCase):
    """「遼寧」（艦番号「16」） without its class is one of the ships (2025/p20251212_08: 計5隻, the carrier was left out)."""

    def test_the_class_comes_from_an_earlier_sentence(self):
        r = parse("海上自衛隊は、令和７年１２月９日（火）以降、中国海軍クズネツォフ級空母「遼寧」（艦番号「１６」）を含む"
                  "複数の中国海軍艦艇が、太平洋上の海域において航行していることを確認した。"
                  "その後、１２日（金）に、「遼寧」（艦番号「１６」）、レンハイ級ミサイル駆逐艦（艦番号「１０１」）、"
                  "ルーヤンⅢ級ミサイル駆逐艦２隻（艦番号「１１７」及び「１２４」）、及びフユ級高速戦闘支援艦（艦番号「９０１」）"
                  "の計５隻が、沖縄本島と宮古島との間の海域を北西進し、東シナ海へ向けて航行したことを確認した。")
        last = r["sightings"][-1]
        self.assertEqual(hulls(last), [("クズネツォフ級空母", "16", "遼寧"), ("レンハイ級ミサイル駆逐艦", "101", None),
                                       ("ルーヤンⅢ級ミサイル駆逐艦", "117", None), ("ルーヤンⅢ級ミサイル駆逐艦", "124", None),
                                       ("フユ級高速戦闘支援艦", "901", None)])
        self.assertEqual(sum(u["count"] for u in last["units"]), last["unit_count"])
        self.assertEqual(last["units"][0]["class_key"], "クズネツォフ")

    def test_a_name_after_and_shares_the_class(self):
        r = parse("海上自衛隊は、令和７年６月８日（日）以降、中国海軍クズネツォフ級空母「遼寧」（艦番号「１６」）及び"
                  "「山東」（艦番号「１７」）を含む複数の中国海軍艦艇が、太平洋上の海域において航行していることを確認した。",
                  pub="2025-06-17")
        self.assertEqual(hulls(r["sightings"][0]), [("クズネツォフ級空母", "16", "遼寧"), ("クズネツォフ級空母", "17", "山東")])

    def test_an_unknown_name_is_kept_with_its_hull_number(self):
        r = parse("その後、１２日（金）に、「福建」（艦番号「１８」）及びルーヤンⅢ級ミサイル駆逐艦（艦番号「１１７」）の計２隻が、"
                  "沖縄本島と宮古島との間の海域を北西進し、東シナ海へ向けて航行したことを確認した。")
        self.assertEqual(hulls(r["sightings"][0]), [("艦級不明", "18", "福建"), ("ルーヤンⅢ級ミサイル駆逐艦", "117", None)])


class TwoPassages(unittest.TestCase):
    """One sentence that tells two strait passages gives two sightings, each with its own strait, way and day."""

    def test_two_straits(self):
        # 2026/p20260105_02
        r = parse("令和７年１２月２８日（日）午前６時頃、海上自衛隊は、宮古島（沖縄県）の東約１６０ｋｍの海域において、同海域を"
                  "北西進するロシア海軍ヴィシニャ級情報収集艦（艦番号「５３５」）を確認した。その後、当該艦艇が沖縄本島と宮古島"
                  "との間の海域を北西進し、久米島の接続水域内を航行した後、１２月３０日（火）に対馬海峡を北東進し、日本海へ向けて"
                  "航行したことを確認した。", pub="2026-01-05", nation="RU",
                  head="令和８年１月５日統 合 幕 僚 監 部ロシア海軍艦艇の動向について")
        self.assertEqual(passages(r), [("2025-12-28", "2025-12-30", "miyako", "太平洋", "東シナ海"),
                                       ("2025-12-30", None, "tsushima", "東シナ海", "日本海")])
        self.assertEqual([hulls(s) for s in r["sightings"][1:]], [[("ヴィシニャ級情報収集艦", "535", None)]] * 2)

    def test_out_and_back_through_one_strait(self):
        # 2018/p20180228_01 (a release of this form every month or two in 2018-2021)
        r = parse("２月２７日（火）午前７時頃、海上自衛隊は、対馬の南西約１００ｋｍの海域を北東進する中国海軍ドンディアオ級"
                  "情報収集艦１隻を確認した。その後、当該艦艇は対馬海峡を北上し、一時的に日本海に進出したが、２８日（水）に"
                  "対馬海峡を南下し、東シナ海に向けて航行したことを確認した。", pub="2018-02-28",
                  head="平成３０年２月２８日統 合 幕 僚 監 部中国海軍艦艇の動向について")
        self.assertEqual(passages(r)[-2:], [("2018-02-27", "2018-02-28", "tsushima", "東シナ海", "日本海"),
                                            ("2018-02-28", None, "tsushima", "日本海", "東シナ海")])

    def test_the_same_waters_again(self):
        # 2024/p20240401_02: "同海域を西進" is the strait of the clause before
        r = parse("令和６年３月３０日（土）午前６時頃、海上自衛隊は、久米島（沖縄県）の西約４０ｋｍの海域において、同海域を南東進する"
                  "ロシア海軍ヴィシニャ級情報収集艦１隻（艦番号「５３５」）を確認した。その後、当該艦艇が沖縄本島と宮古島（沖縄県）"
                  "との間の海域を南東進し太平洋に進出した後、４月１日（月）に同海域を西進し、東シナ海へ向けて航行したことを確認した。",
                  pub="2024-04-01", nation="RU", head="令和６年４月１日統 合 幕 僚 監 部ロシア海軍艦艇の動向について")
        self.assertEqual(passages(r)[-2:], [("2024-03-30", "2024-04-01", "miyako", "東シナ海", "太平洋"),
                                            ("2024-04-01", None, "miyako", "太平洋", "東シナ海")])

    def test_each_passage_keeps_its_own_day(self):
        # 2025/p20251006_01
        r = parse("その後、３日（金）から４日（土）にかけて、当該艦艇が対馬海峡を南西進した後、６日（月）に沖縄本島と宮古島との間の"
                  "海域を南進し、太平洋へ向けて航行したことを確認した。", pub="2025-10-06", nation="RU",
                  head="令和７年１０月６日統 合 幕 僚 監 部ロシア海軍艦艇の動向について")
        self.assertEqual(passages(r), [("2025-10-03", "2025-10-04", "tsushima", "日本海", "東シナ海"),
                                       ("2025-10-06", None, "miyako", "東シナ海", "太平洋")])

    def test_a_position_and_a_recap_are_not_split(self):
        r = parse("１２月１日（月）、海上自衛隊は、対馬の東北東約４０ｋｍの海域を南西進する中国海軍ルーヤンⅢ級ミサイル駆逐艦"
                  "（艦番号「１１７」）を確認した。その後、当該艦艇が対馬海峡を南西進し、東シナ海へ向けて航行したことを確認した。"
                  "なお、当該艦艇は、７月２日（火）、対馬海峡を北上、７月１４日（日）、宗谷海峡を東航した後、７月１８日（木）、"
                  "聟島（東京都小笠原村）の北海域を南西進したことを確認している。")
        # the position report "対馬の東北東約40km" is one sighting, not a passage before the stated one; the recap of
        # passages told in earlier releases ("なお、…確認している", 2013/p20130725) stays one sighting
        self.assertEqual([(s["strait"], s["heading_jp"]) for s in r["sightings"]],
                         [("tsushima", "南西進"), ("tsushima", "南西進"), ("tsushima", "北上")])
        self.assertEqual([s["strait_inferred"] for s in r["sightings"]], [1, 0, 0])  # the position is no stated passage


    def test_the_same_waters_after_a_position_are_no_strait(self):
        # 2026/p20260330_02: the ship turned back off 龍飛崎 ("同海域" is that position), one sighting as before
        r = parse("その後、２７日（金）から２８日（土）にかけて、当該艦艇が津軽海峡周辺の接続水域内を東進した後、龍飛崎の南西約"
                  "５０ｋｍの海域において反転し、同海域を西進して日本海へ向けて航行したことを確認した。", pub="2026-03-30",
                  nation="RU", head="令和８年３月３０日統 合 幕 僚 監 部ロシア海軍艦艇の動向について")
        self.assertEqual(len(r["sightings"]), 1)

    def test_a_listed_recap_is_not_split(self):
        # 2026/p20260126_01: "なお、…以下のとおり航行したものと同一である。ア…対馬海峡を南西進…キ…沖縄本島と宮古島との間…"
        r = parse("１月２０日（火）、海上自衛隊は、沖縄本島の東約７０ｋｍの海域において、同海域を西進するロシア海軍ヴィシニャ級"
                  "情報収集艦（艦番号「５３５」）を確認した。なお、当該艦艇は、１月７日（水）から１９日（月）にかけて、以下のとおり"
                  "航行したものと同一である。ア１月７日（水）に対馬海峡を南西進イ１８日（日）から１９日（月）にかけて、沖縄本島と"
                  "宮古島との間の海域を東進した後、沖縄本島の南から東にかけての接続水域内を航行。", pub="2026-01-26", nation="RU",
                  head="令和８年１月２６日統 合 幕 僚 監 部ロシア海軍艦艇の動向について")
        self.assertEqual(len(r["sightings"]), 2)


class Fixes(unittest.TestCase):
    """The hand fixes of the base database: units, and a sighting split into the passages its sentence tells."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "jso.sqlite"
        self.con = sqlite3.connect(self.db)
        self.con.executescript(
            "CREATE TABLE releases(release_id TEXT PRIMARY KEY, pub_date TEXT);"
            "CREATE TABLE sightings(sighting_id INTEGER PRIMARY KEY AUTOINCREMENT, release_id TEXT, seq INTEGER,"
            " observed_date TEXT, observed_date_end TEXT, observed_time TEXT, ref_point TEXT, bearing_jp TEXT,"
            " distance_km REAL, lat REAL, lon REAL, heading_jp TEXT, heading_deg INTEGER, strait TEXT, strait_dir TEXT,"
            " waters_from TEXT, waters_to TEXT, activity TEXT, activity_count INTEGER, same_as_release TEXT,"
            " same_as_text TEXT, unit_count INTEGER, sentence TEXT, strait_inferred INTEGER DEFAULT 0);"
            "CREATE TABLE sighting_units(id INTEGER PRIMARY KEY AUTOINCREMENT, sighting_id INTEGER, nation TEXT, kind TEXT,"
            " class_jp TEXT, class_key TEXT, hull_no TEXT, name TEXT, count INTEGER DEFAULT 1);")
        self.con.execute("INSERT INTO releases VALUES ('r', '2026-01-05'), ('old', '2025-10-06')")
        for seq, d, st, wf, wt, same in ((1, "2025-12-28", None, None, None, None),
                                         (2, "2025-12-30", "miyako", "太平洋", "日本海", "old"),
                                         (3, "2025-12-31", None, None, None, None)):
            sid = self.con.execute("INSERT INTO sightings(release_id, seq, observed_date, strait, waters_from, waters_to,"
                                   " same_as_release, ref_point, sentence) VALUES ('r',?,?,?,?,?,?,?, 's')",
                                   (seq, d, st, wf, wt, same, "対馬" if seq == 2 else None)).lastrowid
            self.con.execute("INSERT INTO sighting_units(sighting_id, nation, kind, class_jp, class_key, hull_no) "
                             "VALUES (?, 'RU', 'ship', 'ヴィシニャ級情報収集艦', 'ヴィシニャ', '535')", (sid,))
        self.con.commit()
        self.fixes = Path(self.tmp.name) / "fixes.json"
        self.orig = update.post_load_statements
        update.post_load_statements = lambda include_view=False: []

    def tearDown(self):
        update.post_load_statements = self.orig
        self.con.close()
        self.tmp.cleanup()

    def write(self, fixes):
        self.fixes.write_text(json.dumps({"fixes": fixes}, ensure_ascii=False), encoding="utf-8")

    def test_split(self):
        self.write([{"release_id": "r", "seq": [2], "reason": "x", "split": [
            {"sighting_id": 1000001, "observed_date": "2025-12-28", "observed_date_end": "2025-12-30", "strait": "miyako",
             "heading_jp": "北西進",
             "heading_deg": 315, "strait_dir": "NW", "waters_from": "太平洋", "waters_to": "東シナ海"},
            {"observed_date": "2025-12-30", "strait": "tsushima", "heading_jp": "北東進", "heading_deg": 45,
             "strait_dir": "NE", "waters_from": "東シナ海", "waters_to": "日本海"}]}])
        self.assertEqual(update.apply_fixes(self.con, self.fixes), 1)
        rows = self.con.execute("SELECT sighting_id, seq, observed_date, observed_date_end, strait, waters_from, waters_to,"
                                " same_as_release, ref_point, sentence FROM sightings ORDER BY seq").fetchall()
        self.assertEqual([r[1:] for r in rows], [
            (1, "2025-12-28", None, None, None, None, None, None, "s"),
            (2, "2025-12-28", "2025-12-30", "miyako", "太平洋", "東シナ海", None, None, "s"),
            (3, "2025-12-30", None, "tsushima", "東シナ海", "日本海", "old", "対馬", "s"),
            (4, "2025-12-31", None, None, None, None, None, None, "s")])
        self.assertEqual(rows[2][0], 2)  # the last passage keeps the row (and its link to the earlier release)
        self.assertEqual(rows[1][0], 1000001)  # the new row has the id fixes.json gives it, whatever the database holds
        units = self.con.execute("SELECT s.seq, u.hull_no FROM sighting_units u JOIN sightings s USING(sighting_id) "
                                 "ORDER BY s.seq").fetchall()
        self.assertEqual(units, [(1, "535"), (2, "535"), (3, "535"), (4, "535")])

    def test_a_split_that_no_longer_fits_stops(self):
        self.write([{"release_id": "r", "seq": [2], "reason": "x", "split": [{"strait": "miyako"}]}])
        with self.assertRaises(ValueError):  # one part is no split
            update.apply_fixes(self.con, self.fixes)
        self.write([{"release_id": "r", "seq": [2], "reason": "x", "split": [{"sighting_id": 1000001, "strait": "miyako"},
                                                                              {"colour": "x"}]}])
        with self.assertRaises(ValueError):  # not a column
            update.apply_fixes(self.con, self.fixes)
        for sid in (None, 5, 1):  # no id, an id below SPLIT_ID_MIN, an id in use
            part = {"strait": "miyako"} if sid is None else {"sighting_id": sid, "strait": "miyako"}
            if sid == 1:
                self.con.execute("UPDATE sightings SET sighting_id=1000001 WHERE seq=1")
                part["sighting_id"] = 1000001
            self.write([{"release_id": "r", "seq": [2], "reason": "x", "split": [part, {"strait": "tsushima"}]}])
            with self.assertRaises(ValueError):
                update.apply_fixes(self.con, self.fixes)


class Repository(unittest.TestCase):
    """The base database with updates.jsonl and fixes.json (jso.update.working_db): every strait passage goes between the
    two waters of its strait, and the rows the review found are read as the text says."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.con = sqlite3.connect(update.working_db(Path(cls.tmp.name) / "jso.sqlite"))
        from jso import build
        cls.passages, _, cls.pairs = build.compute(cls.con.cursor())

    @classmethod
    def tearDownClass(cls):
        cls.con.close()
        cls.tmp.cleanup()

    def rows(self, k):
        return self.con.execute("SELECT observed_date, observed_date_end, strait, waters_from, waters_to FROM sightings "
                                "WHERE release_id=? AND strait IS NOT NULL ORDER BY seq", (k,)).fetchall()

    def test_the_waters_of_each_passage(self):
        sides = {s["strait_key"]: {s["side_a"].split("(")[0], s["side_b"].split("(")[0]} for s in jp.STRAITS}
        known = set()
        bad = []
        for k, seq, st, wf, wt in self.con.execute(
                "SELECT s.release_id, s.seq, s.strait, s.waters_from, s.waters_to FROM sightings s JOIN releases r "
                "USING(release_id) WHERE r.domain='ship' AND s.strait IS NOT NULL AND s.strait_inferred=0"):
            ws = [w for w in (wf, wt) if w]  # 伊豆諸島 goes between 太平洋(西) and 太平洋(東)
            if k not in known and (any(w.split("(")[0] not in sides[st] for w in ws) or (len(ws) == 2 and ws[0] == ws[1])):
                bad.append((k, seq, st, wf, wt))
        self.assertEqual(bad, [])

    def test_turning_back_before_the_strait_is_no_passage(self):
        # "津軽海峡へ向け北東進し、龍飛岬の西約20kmの海域において反転後、南西進して日本海へ" (審査 #265)
        for k in ("2022/p20221003_03", "2022/p20221031_04", "2026/p20260330_02"):
            self.assertEqual(self.rows(k), [], k)
            self.assertEqual([p for p in self.passages if p["release_id"] == k], [], k)

    def test_the_passages_of_a_sentence_in_the_order_written(self):
        from jso import build
        rows = lambda k: [(p["strait"], p["dir"]) for p in sorted(self.passages, key=build.by_order) if p["release_id"] == k]
        self.assertEqual(rows("2021/p20210405_01"), [("miyako", "S"), ("miyako", "N")])  # 南下, 同日 北上
        self.assertEqual(rows("2019/p20190416_01"), [("miyako", "SE"), ("miyako", "NW")])
        self.assertEqual(rows("2022/p20220322_01"), [("tsushima", "S"), ("tsushima", "N")])
        self.assertEqual(rows("2020/p20200619_01")[:2], [("miyako", "N"), ("tsushima", "NE")])  # then 548 on 6/19
        self.assertEqual([p["order"] for p in self.passages], list(range(len(self.passages))))  # written in that order

    def test_a_same_day_return_through_the_strait(self):
        pairs = [(p["method"], p["days_away"]) for p in self.pairs
                 if p["out_release"] == p["in_release"] == "2021/p20210405_01"]
        self.assertEqual(pairs, [("hull-match", 0)])

    def test_no_deployment_from_a_passage_and_its_return_read_backwards(self):
        # with the 北上 before the 南下 of the same day, 530 seemed out from 2019-04-15 to 2021-11-19 (審査 #265)
        import datetime as dt
        from estimates import history
        done, _ = history.deployments({"530"}, "CN", {"passages": self.passages}, dt.date(2026, 12, 16))
        d = next(x for x in done if x["out_date"] == "2019-04-15")
        self.assertEqual((d["ret"]["method"], d["ret"].get("date")), ("published", "2019-04-15"))
        done, _ = history.deployments({"549"}, "CN", {"passages": self.passages}, dt.date(2026, 12, 16))
        d = next(x for x in done if x["out_date"] == "2021-04-04")
        self.assertEqual(d["ret"].get("date"), "2021-04-04")

    def test_the_rows_of_the_review(self):
        self.assertEqual(self.rows("2026/p20260105_02"), [("2025-12-28", "2025-12-30", "miyako", "太平洋", "東シナ海"),
                                                          ("2025-12-30", None, "tsushima", "東シナ海", "日本海")])
        hulls = self.con.execute("SELECT group_concat(u.hull_no, ' ') FROM sighting_units u JOIN sightings s "
                                 "USING(sighting_id) WHERE s.release_id='2025/p20251212_08' AND s.seq=5").fetchone()[0]
        self.assertEqual(sorted(hulls.split()), ["101", "117", "124", "16", "901"])


if __name__ == "__main__":
    unittest.main()
