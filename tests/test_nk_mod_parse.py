"""防衛省・内閣官房「北朝鮮のミサイル等関連情報」の本文を読む部品（nk.mod_parse）の試験。

実物の写し（tests/fixtures/nk/releases/、probe/nk-releases で取ったまま）に対する試験と、
試験の中で作った文（全角数字・番号の無い箇条・「頃」の無い時刻など）に対する試験。
"""
import json
import unittest
from pathlib import Path

from nk import schema
from nk.mod_parse import parse_release

FIX = Path(__file__).resolve().parent / "fixtures" / "nk" / "releases"
INDEX = json.loads((FIX / "index.json").read_text(encoding="utf-8"))
BASE = "https://www.mod.go.jp/j/press/news/"


def release(key: str) -> dict:
    """key は "2026/12/10d" の形。写しを読んで parse_release に渡す。"""
    name = "j_press_news_" + key.replace("/", "_") + ".html"
    html = (FIX / name).read_bytes().decode("utf-8")
    return parse_release(html, INDEX[name]["url"])


def text_release(body: str, day: str = "令和８年１２月１０日") -> dict:
    """タグの無い文（PDF から起こした形）を渡す。"""
    return parse_release(f"{day}\n防衛省\n内閣官房\n{body}\n",
                         BASE + "2026/12/10z.html")


def nums(r: dict) -> list:
    return [(x["time_jst"]["v"], x["apogee_km"]["v"], x["range_km"]["v"])
            for x in r["launches"]]


def as_stored(row: dict) -> dict:
    """後の段が付ける欄（id・event・sources）を仮に足す。"""
    out = dict(row)
    event = f"{row['date']}-a"
    out.update({"event": event, "id": f"{event}-{row['seq']}",
                "sources": [{"org": "防衛省・内閣官房", "url": BASE + "x.html",
                             "edition": "続報"}]})
    return out


class RealCopies(unittest.TestCase):
    def test_fixture_is_as_fetched(self):
        import hashlib
        self.assertGreaterEqual(len(INDEX), 18)
        for name, meta in INDEX.items():
            body = (FIX / name).read_bytes()
            self.assertEqual(hashlib.sha256(body).hexdigest(), meta["sha256"], name)

    def test_2026_12_10(self):
        r = release("2026/12/10d")
        self.assertEqual(r["date"], "2026-12-10")
        self.assertEqual(r["title"], "北朝鮮のミサイル等関連情報")
        self.assertEqual(r["edition"], "続報")
        self.assertEqual((r["shots"], r["min_shots"], r["shots_text"]),
                         (2, 2, "少なくとも2発"))
        self.assertEqual(r["time_text"], "16時台")
        self.assertEqual(nums(r), [("16:04", 70, 560), ("16:16", 70, 590)])
        a, b = r["launches"]
        self.assertEqual((a["seq"], b["seq"]), (1, 2))
        self.assertEqual(a["date"], "2026-12-10")
        self.assertEqual(a["time_text"], "16時4分頃")
        self.assertEqual(a["time_jst"]["basis"], "published")
        self.assertIn("超", a["range_km"]["qual"])
        self.assertIn("程度", a["apogee_km"]["qual"])
        self.assertEqual(a["apogee_km"]["basis"], "published")
        for x in (a, b):
            self.assertEqual(x["site"], {"key": None, "lat": None, "lon": None,
                                         "basis": None, "text": "北朝鮮西岸付近"})
            self.assertEqual(x["direction_text"], "東方向")
            self.assertEqual(x["bearing_deg"], {"v": None, "basis": None})
            self.assertEqual(x["impact"]["area_text"], "日本海")
            self.assertEqual((x["kind"], x["kind_certain"], x["kind_text"]),
                             ("ballistic", True, "弾道ミサイル"))
            self.assertEqual(x["missile"], {"key": None, "id_basis": None, "class": None, "class_basis": None, "text": None})
            self.assertIsNone(x["outcome"])
            self.assertIs(x["irregular"], True)   # 「なお、変則軌道で飛翔した可能性を含め」
            self.assertFalse({"id", "event", "sources"} & set(x))
        self.assertTrue(r["figure_url"].endswith("/j/press/news/2026/12/img/10d.jpg"))
        self.assertTrue(r["figure_url"].startswith("https://www.mod.go.jp/"))
        self.assertIn("１６時４分頃発射され", r["text"])
        self.assertNotIn("<", r["text"])
        self.assertNotIn("challenge-platform", r["text"])

    def test_2026_12_09_irregular_only_second(self):
        r = release("2026/12/09e")
        self.assertEqual(nums(r), [("16:27", 60, 530), ("16:43", 50, 870)])
        a, b = r["launches"]
        self.assertIn("程度", a["range_km"]["qual"])
        self.assertIn("超", b["range_km"]["qual"])
        self.assertIsNone(a["irregular"])
        self.assertIs(b["irregular"], True)
        self.assertEqual(a["site"]["text"], "北朝鮮内陸部")

    def test_2026_10_12(self):
        r = release("2026/10/12e")
        self.assertEqual(nums(r), [("09:19", 20, 220), ("09:36", 70, 910)])
        self.assertEqual(r["launches"][0]["direction_text"], "北東及び東方向")
        self.assertEqual(r["launches"][0]["impact"]["area_text"], "北朝鮮東岸付近や日本海")
        self.assertIsNone(r["launches"][0]["irregular"])
        self.assertIs(r["launches"][1]["irregular"], True)
        self.assertEqual(r["time_text"], "9時台")

    def test_2026_04_19_uncounted(self):
        r = release("2026/04/19b")
        self.assertIsNone(r["shots"])
        self.assertIn("複数", r["shots_text"])
        self.assertEqual(r["min_shots"], 2)
        self.assertEqual(r["launches"], [])
        self.assertEqual(r["time_text"], "6時台")
        self.assertIsNone(r["figure_url"])

    def test_2026_10_29_possible_ballistic(self):
        r = release("2026/10/29d")
        self.assertEqual(len(r["launches"]), 1)
        x = r["launches"][0]
        self.assertEqual(x["kind"], "ballistic")
        self.assertIs(x["kind_certain"], False)
        self.assertIn("可能性があるもの", x["kind_text"])
        self.assertEqual(x["time_jst"]["v"], "12:36")
        self.assertEqual(x["apogee_km"], {"v": None, "basis": None, "qual": None})
        self.assertEqual(x["range_km"], {"v": None, "basis": None, "qual": None})
        self.assertEqual(x["impact"]["area_text"], "朝鮮半島東岸付近")
        self.assertIsNone(x["site"]["text"])
        self.assertIsNone(x["direction_text"])
        self.assertIsNone(r["shots"])
        self.assertEqual(r["min_shots"], 1)
        self.assertIsNone(r["shots_text"])
        self.assertIsNone(r["figure_url"])

    def test_2026_03_14_plural(self):
        r = release("2026/03/14c")
        self.assertIsNone(r["shots"])
        self.assertIn("複数発", r["shots_text"])
        self.assertEqual(r["min_shots"], 2)
        self.assertEqual(len(r["launches"]), 1)   # 行を作り足さない
        x = r["launches"][0]
        self.assertEqual(x["direction_text"], "北東方向")
        self.assertEqual((x["time_jst"]["v"], x["apogee_km"]["v"], x["range_km"]["v"]),
                         ("13:24", 80, 340))
        self.assertEqual(x["impact"]["area_text"], "朝鮮半島東岸付近")
        self.assertEqual(x["impact"]["eez"], "外")

    def test_2026_01_27(self):
        r = release("2026/01/27c")
        self.assertEqual((r["shots"], r["shots_text"]), (2, "2発"))
        self.assertEqual(nums(r), [("15:54", 80, 350), ("16:02", 70, 340)])
        self.assertIsNone(r["time_text"])
        for x in r["launches"]:
            self.assertEqual(x["impact"]["area_text"], "北朝鮮東岸付近")
            self.assertEqual(x["impact"]["eez"], "外")
            self.assertIsNone(x["irregular"])

    def test_2026_01_04_both_irregular(self):
        r = release("2026/01/04c")
        self.assertEqual(nums(r), [("07:54", 50, 900), ("08:05", 50, 950)])
        self.assertEqual([x["irregular"] for x in r["launches"]], [True, True])
        self.assertEqual(r["time_text"], "7時台から8時台にかけて")
        self.assertEqual(r["launches"][0]["site"]["text"], "北朝鮮西岸付近")
        self.assertEqual(r["launches"][0]["impact"]["area_text"], "日本海")

    def test_2026_04_08(self):
        r = release("2026/04/08b")
        self.assertEqual(nums(r), [("14:23", 60, 700)])
        self.assertIs(r["launches"][0]["irregular"], True)
        self.assertTrue(r["figure_url"].endswith("/2026/04/img/08b.png"))

    def test_2025_11_07(self):
        r = release("2025/11/07g")
        self.assertEqual(r["date"], "2025-11-07")
        self.assertEqual((r["shots"], r["min_shots"], r["shots_text"]), (1, 1, "1発"))
        self.assertEqual(nums(r), [("12:34", 50, 450)])
        x = r["launches"][0]
        self.assertIn("超", x["range_km"]["qual"])
        self.assertEqual(x["site"]["text"], "北朝鮮西岸")
        self.assertEqual(x["impact"]["area_text"], "朝鮮半島東")
        self.assertEqual(x["impact"]["eez"], "外")

    def test_2024_04_02(self):
        r = release("2024/04/02b")
        self.assertEqual(r["date"], "2024-04-02")
        self.assertEqual(r["edition"], "続報")
        self.assertEqual(nums(r), [("06:52", 100, 650)])
        x = r["launches"][0]
        self.assertIn("以上", x["range_km"]["qual"])
        self.assertEqual(x["impact"]["area_text"], "朝鮮半島東の日本海")
        self.assertTrue(r["figure_url"].endswith("/2024/04/img/02b.JPG"))

    def test_2026_09_20_second_shot(self):
        r = release("2026/09/20i")
        self.assertEqual(r["edition"], "2発目")
        self.assertEqual(r["title"], "北朝鮮のミサイル等関連情報（２発目）")
        self.assertEqual(nums(r), [("17:54", 70, 590)])
        x = r["launches"][0]
        self.assertEqual(x["site"]["text"], "北朝鮮東岸付近")
        self.assertEqual(x["direction_text"], "北東方向")
        first = release("2026/09/20e")
        self.assertEqual(first["edition"], "続報")
        self.assertEqual(nums(first), [("15:00", 60, 440)])

    def test_first_report_and_fall_estimate(self):
        for key in ("2026/09/20b", "2026/09/20f", "2026/12/10b"):
            r = release(key)
            self.assertEqual(r["edition"], "初報", key)
            self.assertEqual(r["launches"], [], key)
            self.assertEqual((r["shots"], r["min_shots"], r["shots_text"]), (None, 1, None))
            self.assertIsNone(r["figure_url"])
        for key in ("2026/09/20c", "2026/12/10c"):
            r = release(key)
            self.assertEqual(r["edition"], "落下推定", key)
            self.assertEqual(r["launches"], [], key)

    def test_every_row_validates(self):
        seen = 0
        for name in INDEX:
            r = parse_release((FIX / name).read_bytes().decode("utf-8"), INDEX[name]["url"])
            self.assertRegex(r["date"], r"^20\d\d-\d\d-\d\d$")
            for row in r["launches"]:
                self.assertEqual(schema.validate_launch(as_stored(row)), [], name)
                seen += 1
        self.assertGreaterEqual(seen, 17)


class MadeUpText(unittest.TestCase):
    LEAD = ("１．北朝鮮は本日１６時台、北朝鮮西岸付近から、少なくとも２発の弾道ミサイルを、"
            "東方向に向けて発射し、日本海に落下したと推定されます。")

    def test_fullwidth_digits_only(self):
        r = text_release(self.LEAD + "\n①１６時４分頃発射され、最高高度約７０ｋｍ程度で、約５６０ｋｍを超えて飛翔。\n"
                         "②１６時１６分頃発射され、最高高度約７０ｋｍ程度で、約５９０ｋｍを超えて飛翔。\n"
                         "２．政府より、付近を航行する航空機や船舶への情報提供を行いました。")
        self.assertEqual(r["date"], "2026-12-10")
        self.assertEqual(nums(r), [("16:04", 70, 560), ("16:16", 70, 590)])
        self.assertEqual(r["shots"], 2)
        self.assertIsInstance(r["launches"][0]["apogee_km"]["v"], int)
        self.assertEqual(r["launches"][0]["time_text"], "16時4分頃")
        self.assertIsNone(r["figure_url"])

    def test_circled_items_on_one_line(self):
        r = text_release(self.LEAD + "これらのうち、以下②については変則軌道で飛翔した可能性があります。"
                         "①１６時４分頃発射され、最高高度約７０ｋｍ程度で、約５６０ｋｍを超えて飛翔。"
                         "②１６時１６分頃発射され、最高高度約７０ｋｍ程度で、約５９０ｋｍを超えて飛翔。")
        self.assertEqual(nums(r), [("16:04", 70, 560), ("16:16", 70, 590)])
        self.assertEqual([x["irregular"] for x in r["launches"]], [None, True])

    def test_unnumbered_items(self):
        r = text_release(self.LEAD + "\n・１６時４分頃発射され、最高高度約７０ｋｍ程度で、約５６０ｋｍを超えて飛翔。\n"
                         "・１６時１６分頃発射され、最高高度約７０ｋｍ程度で、約５９０ｋｍを超えて飛翔。\n"
                         "政府より、付近を航行する航空機や船舶への情報提供を行いました。")
        self.assertEqual(nums(r), [("16:04", 70, 560), ("16:16", 70, 590)])
        self.assertEqual([x["seq"] for x in r["launches"]], [1, 2])

    def test_unnumbered_items_in_html(self):
        html = ("<html><body><h1>北朝鮮のミサイル等関連情報</h1><section><p>令和８年１２月１０日<br>防衛省</p>"
                "<ol><li>" + self.LEAD[2:] + "<ul><li>１６時４分頃発射され、最高高度約７０ｋｍ程度で、約５６０ｋｍを超えて飛翔。</li>"
                "<li>１６時１６分頃発射され、最高高度約７０ｋｍ程度で、約５９０ｋｍを超えて飛翔。</li></ul></li>"
                "<li>政府より、情報提供を行いました。</li></ol></section></body></html>")
        r = parse_release(html, BASE + "2026/12/10z.html")
        self.assertEqual(nums(r), [("16:04", 70, 560), ("16:16", 70, 590)])

    def test_time_without_koro(self):
        r = text_release("北朝鮮は本日７時５分、北朝鮮西岸付近から、１発の弾道ミサイルを、東方向に向けて発射しました。"
                         "発射された弾道ミサイルは、最高高度約５０ｋｍで、約４００ｋｍ飛翔し、落下したのは"
                         "日本海の我が国の排他的経済水域（ＥＥＺ）外であると推定しています。")
        x = r["launches"][0]
        self.assertEqual(x["time_jst"], {"v": "07:05", "basis": "published"})
        self.assertEqual(x["time_text"], "7時5分")
        self.assertEqual(x["apogee_km"], {"v": 50, "basis": "published", "qual": "約…"})
        self.assertEqual(x["range_km"], {"v": 400, "basis": "published", "qual": "約…"})
        self.assertEqual(x["impact"]["eez"], "外")

    def test_hour_band_only(self):
        r = text_release("北朝鮮は本日６時台、北朝鮮東岸付近から、１発の弾道ミサイルを、東方向に向けて発射しました。"
                         "発射された弾道ミサイルは、最高高度約５０ｋｍ程度で、約４００ｋｍ程度飛翔しました。")
        x = r["launches"][0]
        self.assertEqual(x["time_jst"], {"v": None, "basis": None})
        self.assertEqual(x["time_text"], "6時台")
        self.assertEqual(r["time_text"], "6時台")
        self.assertEqual(schema.validate_launch(as_stored(x)), [])

    def test_midnight_and_afternoon(self):
        r = text_release("北朝鮮は本日０時０分頃、１発の弾道ミサイルを発射しました。")
        self.assertEqual(r["launches"][0]["time_jst"]["v"], "00:00")
        r = text_release("北朝鮮は本日午後３時５分頃、１発の弾道ミサイルを発射しました。")
        self.assertEqual(r["launches"][0]["time_jst"]["v"], "15:05")
        self.assertEqual(r["launches"][0]["time_text"], "午後3時5分頃")

    def test_impossible_time_is_not_a_time(self):
        r = text_release("北朝鮮は本日２５時７０分頃、１発の弾道ミサイルを発射しました。")
        for x in r["launches"]:
            self.assertIsNone(x["time_jst"]["v"])

    def test_yesterday(self):
        r = text_release("北朝鮮は昨日２３時５０分頃、１発の弾道ミサイルを発射しました。")
        self.assertEqual(r["date"], "2026-12-10")
        self.assertEqual(r["launches"][0]["date"], "2026-12-09")

    def test_thousands_and_kilometre_words(self):
        r = text_release("北朝鮮は本日９時０分頃、１発のＩＣＢＭ級弾道ミサイルを、東方向に向けて発射しました。"
                         "最高高度約６，０００キロメートルを超えて、約１，０００ｋｍ程度飛翔し、"
                         "落下したのは北海道渡島大島の西方約２００ｋｍの日本海であり、"
                         "我が国の排他的経済水域（ＥＥＺ）内であると推定しています。")
        x = r["launches"][0]
        self.assertEqual((x["apogee_km"]["v"], x["range_km"]["v"]), (6000, 1000))
        self.assertIn("超", x["apogee_km"]["qual"])
        self.assertEqual(x["impact"]["eez"], "内")
        self.assertEqual(x["kind_text"], "ICBM級弾道ミサイル")
        self.assertIs(x["kind_certain"], True)

    def test_zero_only_when_written(self):
        r = text_release("北朝鮮は本日９時０分頃、１発の弾道ミサイルを発射しました。")
        x = r["launches"][0]
        self.assertIsNone(x["apogee_km"]["v"])
        self.assertIsNone(x["range_km"]["v"])
        self.assertIsNone(x["impact"]["eez"])
        self.assertIsNone(x["impact"]["area_text"])

    def test_counts(self):
        cases = [
            ("少なくとも３発の弾道ミサイルを", (3, 3, "少なくとも3発")),
            ("３発の弾道ミサイルを", (3, 3, "3発")),
            ("複数発の弾道ミサイルを", (None, 2, "複数発")),
            ("複数の弾道ミサイルを", (None, 2, "複数")),
            ("数発の弾道ミサイルを", (None, 2, "数発")),
            ("弾道ミサイルを", (None, 1, None)),
        ]
        for phrase, want in cases:
            r = text_release(f"北朝鮮は本日６時台、北朝鮮東岸付近から、{phrase}発射しました。")
            self.assertEqual((r["shots"], r["min_shots"], r["shots_text"]), want, phrase)
            self.assertEqual(r["launches"], [], phrase)

    def test_nth_shot_is_not_a_count(self):
        r = text_release("北朝鮮は本日６時台、弾道ミサイルを発射しました。２発目については分析中です。")
        self.assertIsNone(r["shots"])

    def test_more_rows_than_the_count_raises_min_shots(self):
        r = text_release("北朝鮮は本日、複数発の弾道ミサイルを発射しました。\n"
                         "①７時１分頃発射し、最高高度約５０ｋｍ程度で、約３００ｋｍ程度飛翔。\n"
                         "②７時２分頃発射し、最高高度約５０ｋｍ程度で、約３００ｋｍ程度飛翔。\n"
                         "③７時３分頃発射し、最高高度約５０ｋｍ程度で、約３００ｋｍ程度飛翔。")
        self.assertEqual(len(r["launches"]), 3)
        self.assertEqual((r["shots"], r["min_shots"]), (None, 3))

    def test_satellite(self):
        r = text_release("北朝鮮は、本日２２時４３分頃、北朝鮮北西部沿岸地域の東倉里地区から、"
                         "衛星打ち上げを目的とする弾道ミサイル技術を使用した発射を強行しました。")
        x = r["launches"][0]
        self.assertEqual(x["kind"], "slv")
        self.assertIn("衛星", x["kind_text"])
        self.assertEqual(x["time_jst"]["v"], "22:43")
        self.assertEqual(x["site"]["text"], "北朝鮮北西部沿岸地域の東倉里地区")
        self.assertEqual(schema.validate_launch(as_stored(x)), [])

    def test_eez_not_arrived_is_left_null(self):
        r = text_release(self.LEAD + "現時点で我が国領域や排他的経済水域（ＥＥＺ）への飛来は確認されておりません。\n"
                         "①１６時４分頃発射され、最高高度約７０ｋｍ程度で、約５６０ｋｍを超えて飛翔。")
        self.assertIsNone(r["launches"][0]["impact"]["eez"])

    def test_date_fallback_from_url(self):
        r = parse_release("北朝鮮は本日９時０分頃、１発の弾道ミサイルを発射しました。",
                          BASE + "2025/05/08c.html")
        self.assertEqual(r["date"], "2025-05-08")
        r = parse_release("令和元年５月９日\n北朝鮮は本日９時０分頃、１発の弾道ミサイルを発射しました。",
                          BASE + "2019/05/09a.html")
        self.assertEqual(r["date"], "2019-05-09")

    def test_edition_from_title(self):
        page = ("<html><head><meta property=\"og:title\" content=\"【北朝鮮のミサイル等関連情報（速報）】\"></head>"
                "<body><h1>北朝鮮のミサイル等関連情報</h1><section><p>令和８年１２月１０日<br>防衛省</p>"
                "<p>北朝鮮から弾道ミサイルの可能性があるものが発射されました。</p></section></body></html>")
        self.assertEqual(parse_release(page, BASE + "2026/12/10b.html")["edition"], "初報")
        page = page.replace("（速報）", "（続報）（３発目）")
        self.assertEqual(parse_release(page, BASE + "2026/12/10b.html")["edition"], "3発目")

    def test_input_is_not_changed_and_no_extra_keys(self):
        r = text_release(self.LEAD)
        self.assertEqual(set(r), {"date", "title", "edition", "shots", "min_shots", "shots_text",
                                  "time_text", "launches", "figure_url", "text", "launch_day", "day_from", "undated",
                                  "said_kind"})


if __name__ == "__main__":
    unittest.main()
