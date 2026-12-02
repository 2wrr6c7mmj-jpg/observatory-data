import unittest
from datetime import date

from exercises import board as B

TODAY = date(2026, 11, 24)


def notice(key, issuer, cc, cat, start, end, pts):
    return {"key": key, "id": key.split(":")[1], "issuer": {"name": issuer, "country": cc}, "category": cat,
            "valid": {"start_utc": start, "end_utc": end, "status": "active"},
            "area": {"shapes": [{"kind": "polygon", "points": pts}]}, "original": {"text": key}, "source": {}}


DL = [[38.9, 121.3], [38.8, 121.5], [38.7, 121.3]]


# 収集した海事局名（簡体字）と、画面に出す日本の字。
MSA_JA = {"大连海事局": "大連海事局", "清澜海事局": "清瀾海事局", "葫芦岛海事局": "葫蘆島海事局", "宁波海事局": "寧波海事局",
          "连云港海事局": "連雲港海事局", "舟山海事局": "舟山海事局", "珠海海事局": "珠海海事局", "三亚海事局": "三亜海事局",
          "盐城海事局": "塩城海事局", "湛江海事局": "湛江海事局", "青岛海事局": "青島海事局", "洋浦海事局": "洋浦海事局",
          "北海海事局": "北海海事局", "烟台海事局": "煙台海事局", "汕头海事局": "汕頭海事局", "唐山海事局": "唐山海事局",
          "东疆海事局": "東疆海事局", "茂名海事局": "茂名海事局", "秦皇岛海事局": "秦皇島海事局", "营口海事局": "営口海事局",
          "温州海事局": "温州海事局", "汕尾海事局": "汕尾海事局", "日照海事局": "日照海事局", "岳阳海事局": "岳陽海事局",
          "台州海事局": "台州海事局", "上海海事局": "上海海事局", "黄石海事局": "黄石海事局", "三沙海事局": "三沙海事局",
          "潍坊海事局": "濰坊海事局", "漳州海事局": "漳州海事局", "江门海事局": "江門海事局", "曹妃甸海事局": "曹妃甸海事局",
          "揭阳海事局": "掲陽海事局", "广东海事局": "広東海事局", "黑河海事局": "黒河海事局", "重庆海事局": "重慶海事局",
          "杭州海事局": "杭州海事局", "阳江海事局": "陽江海事局", "防城港海事局": "防城港海事局", "钦州海事局": "欽州海事局",
          "福建海事局": "福建海事局", "福州海事局": "福州海事局", "盘锦海事局": "盤錦海事局", "潮州海事局": "潮州海事局",
          "浙江海事局": "浙江海事局", "新港海事局": "新港海事局", "惠州海事局": "惠州海事局", "广州海事局": "広州海事局",
          "威海海事局": "威海海事局", "大港海事局": "大港海事局", "北疆海事局": "北疆海事局", "黑龙江海事局": "黒龍江海事局",
          "中国海事局": "中国海事局", "交通运输部海事局": "交通運輸部海事局", "中华人民共和国海事局": "中華人民共和国海事局"}


class Board(unittest.TestCase):
    def test_msa_names_in_japanese_characters(self):
        for zh, ja in MSA_JA.items():
            self.assertEqual(B.ja_msa(zh), ja)
        self.assertIsNone(B.ja_msa(None))

    def test_msa_name_in_name_and_issuer_of_board(self):
        n = notice("maritime:LYG1", "连云港海事局", "CN", "exercise", "2026-11-23T00:00:00Z", "2026-11-26T00:00:00Z", [[34.7, 119.5], [34.6, 119.7], [34.8, 119.7]])
        g = B.build({"events": []}, {"items": [n]}, {}, TODAY)["items"][0]
        self.assertEqual(g["name"], "演習（連雲港海事局）")
        self.assertEqual(g["notices"][0]["issuer"], "連雲港海事局")

    def test_own_notices_grouped_others_not_listed(self):
        ns = [notice("maritime:LN1", "大连海事局", "CN", "military", "2026-11-23T00:00:00Z", "2026-11-26T00:00:00Z", DL),
              notice("maritime:LN2", "大连海事局", "CN", "firing", "2026-11-25T00:00:00Z", "2026-11-27T00:00:00Z", DL),
              notice("maritime:TW1", "漁業署", "TW", "firing", "2026-11-24T00:00:00Z", "2026-11-25T00:00:00Z", [[23, 120], [23.1, 120.1], [23, 120.2]]),
              notice("maritime:LN9", "大连海事局", "CN", "firing", "2027-02-01T00:00:00Z", "2027-02-02T00:00:00Z", DL)]
        b = B.build({"events": []}, {"items": ns}, {}, TODAY)
        self.assertEqual([x["kind"] for x in b["items"]], ["notice"])
        g = b["items"][0]
        self.assertEqual(g["name"], "射撃（大連海事局）")
        self.assertEqual([n["id"] for n in g["notices"]], ["LN1", "LN2"])
        self.assertEqual((g["start"], g["end"]), ("2026-11-23", "2026-11-27"))

    def test_a_notice_with_separate_windows_carries_them(self):
        """HN240/2026 (2026-11-30): two windows, 12/24 and 12/26; the screen shows them apart, not 12/24-12/26."""
        n = notice("maritime:HN240/2026", "洋浦海事局", "CN", "firing", "2026-12-24T02:00:00Z", "2026-12-26T05:00:00Z", DL)
        n["valid"]["periods"] = [{"start_utc": "2026-12-24T02:00:00Z", "end_utc": "2026-12-24T10:00:00Z"},
                                 {"start_utc": "2026-12-26T00:00:00Z", "end_utc": "2026-12-26T05:00:00Z"}]
        one = notice("maritime:LN3", "大连海事局", "CN", "firing", "2026-12-05T00:00:00Z", "2026-12-06T00:00:00Z", DL)
        one["valid"]["periods"] = [{"start_utc": "2026-12-05T00:00:00Z", "end_utc": "2026-12-06T00:00:00Z"}]
        # a daily notice whose list military.json cut at 30 windows: the list does not reach the notice's end
        daily = notice("maritime:LYG149/2026", "盐城海事局", "CN", "firing", "2026-10-14T16:00:00Z", "2026-12-01T16:00:00Z", [[34.0, 120.4], [34.2, 120.5], [34.1, 120.6]])
        daily["valid"]["periods"] = [{"start_utc": "2026-10-14T16:00:00Z", "end_utc": "2026-10-15T16:00:00Z"},
                                     {"start_utc": "2026-10-15T16:00:00Z", "end_utc": "2026-10-16T16:00:00Z"}]
        b = B.build({"events": []}, {"items": [n, one, daily]}, {}, date(2026, 11, 30))
        out = {x["notices"][0]["id"]: x["notices"][0] for x in b["items"]}
        self.assertEqual(out["HN240/2026"]["periods"], [["2026-12-24T02:00:00Z", "2026-12-24T10:00:00Z"], ["2026-12-26T00:00:00Z", "2026-12-26T05:00:00Z"]])
        self.assertNotIn("periods", out["LN3"], "one window: start and end already say it")
        self.assertNotIn("periods", out["LYG149/2026"], "a cut list is not the whole notice")

    def test_notices_carry_their_url_and_the_fir_of_aviation_notams(self):
        av = notice("aviation:A1/26", None, "CN", "military", "2026-11-23T00:00:00Z", "2026-11-26T00:00:00Z", DL)
        av["issuer"] = {"code": "ZYSH", "name": None, "country": "CN"}
        av["source"] = {"url": "https://notams.aim.faa.gov/notamSearch/nsapp.html#/"}
        mar = notice("maritime:LN1", "大连海事局", "CN", "firing", "2026-11-23T00:00:00Z", "2026-11-26T00:00:00Z", DL)
        mar["source"] = {"url": "https://www.msa.gov.cn/html/cnmsa/hxaq/article/2026/1.html"}
        b = B.build({"events": []}, {"items": [av, mar]}, {}, TODAY)
        got = sorted((n["id"], n["url"], n["location"]) for g in b["items"] for n in g["notices"])
        self.assertEqual(got, [("A1/26", "https://notams.aim.faa.gov/notamSearch/nsapp.html#/", "ZYSH"),
                               ("LN1", "https://www.msa.gov.cn/html/cnmsa/hxaq/article/2026/1.html", None)])

    def test_events_in_window_with_nearby_notices_and_no_accidents_or_far_areas(self):
        ev = lambda i, **k: {"id": i, "name": i, "countries": ["中国"], "region": "yellow-sea", "lat": 38.5, "lon": 121.0,
                             "start": "2026-11-25", "end": "2026-11-27", **k}
        cur = {"events": [ev("a"), ev("b", start="2027-04-21", end="2027-04-21"), ev("c", start=None, end=None),
                          ev("d", region="hawaii"), ev("e", content="戦車砲弾が破裂し隊員4人が死傷")]}
        ns = [notice("maritime:LN1", "大连海事局", "CN", "firing", "2026-11-26T00:00:00Z", "2026-11-26T08:00:00Z", DL)]
        b = B.build(cur, {"items": ns}, {}, TODAY)
        evs = [x for x in b["items"] if x["kind"] == "event"]
        self.assertEqual([x["event_id"] for x in evs], ["a"])
        self.assertEqual([n["id"] for n in evs[0]["notices"]], ["LN1"])

    def test_an_exercise_under_way_with_no_end_stays_listed(self):
        ev = lambda i, **k: {"id": i, "name": i, "countries": ["中国"], "region": "taiwan-east", "lat": 23.5, "lon": 123.4,
                             "start": "2026-11-14", "end": None, **k}
        b = B.build({"events": [ev("now", phase="now"), ev("old", phase="done")]}, {"items": []}, {}, TODAY)
        evs = [x for x in b["items"] if x["kind"] == "event"]
        self.assertEqual([x["event_id"] for x in evs], ["now"])
        self.assertTrue(evs[0]["ongoing"])
        self.assertIsNone(evs[0]["end"])

    def test_forecasts_listed_with_their_basis(self):
        fc = {"calls": [{"series": "keen-sword", "year": 2026, "name": "キーン・ソード（日米）", "countries": "日本・米国", "area": "日本周辺",
                         "window_start": "2026-11-30", "window_end": "2026-12-20", "basis": "隔年の機会6回のうち5回", "probability": 0.83}]}
        b = B.build({"events": []}, {"items": []}, fc, TODAY)
        self.assertEqual(b["items"][0]["kind"], "forecast")
        self.assertEqual(b["items"][0]["countries"], ["日本", "米国"])
        self.assertEqual(b["counts"], {"event": 0, "notice": 0, "forecast": 1})
        self.assertEqual(b["items"][0]["evidence"], [])
        ev = [{"year": 2024, "start": "2024-10-23", "url": "https://www.mod.go.jp/2024.html"}]
        b = B.build({"events": []}, {"items": []}, {"calls": [dict(fc["calls"][0], evidence=ev)]}, TODAY)
        self.assertEqual(b["items"][0]["evidence"], ev)


if __name__ == "__main__":
    unittest.main()
