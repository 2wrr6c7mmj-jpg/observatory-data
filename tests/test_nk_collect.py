"""nk.mod_collect（発表を集めて回ごとにまとめる）と、nk.probe_fetch の計測スクリプトの扱いの試験。"""
import json
import tempfile
import unittest
from pathlib import Path

from collectors import polite
from nk import mod_collect as C
from nk import probe_fetch
from nk.mod_parse import parse_release
from nk.schema import validate_event, validate_launch

FIX = Path(__file__).resolve().parent / "fixtures" / "nk" / "releases"
BASE = "https://www.mod.go.jp/j/press/news/"


def parsed(*names):
    index = json.loads((FIX / "index.json").read_text(encoding="utf-8"))
    by_file = {v["file"] if "file" in v else k: k for k, v in index.items()}
    out = []
    for name in names:
        url = next(v["url"] for k, v in index.items() if k == name)
        r = parse_release((FIX / name).read_text(encoding="utf-8", errors="replace"), url)
        r["url"] = url
        out.append(r)
    return out


def f(day, letter):
    return f"j_press_news_{day[:4]}_{day[5:7]}_{day[8:]}{letter}.html"


class TestListUrls(unittest.TestCase):
    HTML = """<ul>
      <li><a href="/j/press/news/2026/12/10d.html">北朝鮮のミサイル等関連情報</a></li>
      <li><a href="2026/12/10b.html">【速報】北朝鮮のミサイル等関連情報</a></li>
      <li><a href="/j/press/news/2026/12/10d.html">北朝鮮のミサイル等関連情報</a></li>
      <li><a href="/j/press/news/2026/12/11a.html">防衛大臣臨時記者会見</a></li>
      <li><a href="/j/press/news/2026/12/img/10d.jpg">北朝鮮のミサイル等関連情報</a></li>
      <li><a href="https://www.mod.go.jp/j/press/news/2026/09/20i.html">北朝鮮のミサイル等関連情報（２発目）</a></li>
    </ul>"""

    def test_only_releases_in_order_without_duplicates(self):
        self.assertEqual(C.list_release_urls(self.HTML, BASE), [
            BASE + "2026/12/10d.html", BASE + "2026/12/10b.html", BASE + "2026/09/20i.html"])

    def test_empty(self):
        self.assertEqual(C.list_release_urls("<p>なし</p>", BASE), [])


class TestEditionOrder(unittest.TestCase):
    """ページの英字が発表の順に付かない日は、発表の時刻の順に版をまとめる（2026-04-08 は b が続報、c が初報）。"""

    def merged(self, *eds):
        from nk.mod_parse import parse_release
        out = []
        for name, published, label, text in eds:
            r = parse_release(f"<html><body><h1>北朝鮮のミサイル等関連情報（{label}）</h1><p>令和８年４月８日</p><p>{text}</p></body></html>",
                              BASE + f"2026/04/08{name}.html")
            r.update(url=BASE + f"2026/04/08{name}.html", published_jst=published, edition=label, event_date="2026-04-08")
            out.append(r)
        return C.merge_editions(out)[0]

    LATER = "北朝鮮は、本日、少なくとも１発の弾道ミサイルを発射しました。"
    FIRST = "北朝鮮から弾道ミサイルの可能性があるものが発射されました。"

    def test_by_published_time_when_every_edition_has_it(self):
        e = self.merged(("b", "2026-04-08T16:00", "続報", self.LATER), ("c", "2026-04-08T14:23", "初報", self.FIRST))
        self.assertEqual((e["shots"], e["min_shots"], e["shots_text"]), (1, 1, "少なくとも1発"))
        self.assertEqual([x["edition"] for x in e["editions"]], ["初報", "続報"])

    def test_by_page_name_when_a_time_is_missing(self):
        e = self.merged(("b", None, "続報", self.LATER), ("c", "2026-04-08T14:23", "初報", self.FIRST))
        self.assertEqual([x["edition"] for x in e["editions"]], ["続報", "初報"])


class TestMerge(unittest.TestCase):
    def check_valid(self, events):
        for ev in events:
            rows = ev.pop("rows")
            self.assertEqual(validate_event({k: v for k, v in ev.items() if k != "said_kind"}), [], ev["id"])
            for r in rows:
                self.assertEqual(validate_launch(r), [], r["id"])
            ev["rows"] = rows

    def test_dec10_initial_impact_and_detail(self):
        ev, = C.merge_editions(parsed(f("2026-12-10", "b"), f("2026-12-10", "c"), f("2026-12-10", "d")))
        self.assertEqual(ev["id"], "2026-12-10-a")
        self.assertEqual(ev["shots"], 2)
        self.assertEqual([e["edition"] for e in ev["editions"]], ["初報", "落下推定", "続報"])
        self.assertEqual([(r["time_jst"]["v"], r["apogee_km"]["v"], r["range_km"]["v"]) for r in ev["rows"]],
                         [("16:04", 70, 560), ("16:16", 70, 590)])
        self.assertEqual(ev["launches"], ["2026-12-10-a-1", "2026-12-10-a-2"])
        self.check_valid([ev])

    def test_sep20_second_launch_joins_same_event(self):
        names = [f("2026-09-20", x) for x in "bcefi"]
        ev, = C.merge_editions(parsed(*names))
        self.assertEqual([r["time_jst"]["v"] for r in ev["rows"]], ["15:00", "17:54"])
        self.assertEqual([r["seq"] for r in ev["rows"]], [1, 2])
        self.assertEqual(ev["rows"][1]["sources"][0]["edition"], "2発目")
        self.assertEqual(ev["shots"], 2)
        self.check_valid([ev])

    def test_order_of_input_does_not_matter(self):
        names = [f("2026-09-20", x) for x in "bcefi"]
        a = C.merge_editions(parsed(*names))
        b = C.merge_editions(parsed(*reversed(names)))
        self.assertEqual(a, b)

    def test_same_url_twice(self):
        p = parsed(f("2026-12-10", "d"))
        self.assertEqual(C.merge_editions(p + p), C.merge_editions(p))

    def test_later_edition_wins_and_lists_both_sources(self):
        early, = parsed(f("2026-12-10", "d"))
        late = json.loads(json.dumps(early))
        late["url"] = BASE + "2026/12/10e.html"
        late["launches"][0]["apogee_km"] = {"v": 75, "basis": "published", "qual": "約…程度"}
        ev, = C.merge_editions([late, early])
        self.assertEqual(ev["rows"][0]["apogee_km"]["v"], 75)
        self.assertEqual([s["url"] for s in ev["rows"][0]["sources"]],
                         [BASE + "2026/12/10d.html", BASE + "2026/12/10e.html"])

    def test_initial_only_has_no_rows(self):
        ev, = C.merge_editions(parsed(f("2026-12-10", "b")))
        self.assertEqual(ev["rows"], [])
        self.assertIsNone(ev["shots"])
        self.assertEqual(ev["min_shots"], 1)
        self.check_valid([ev])

    def test_plural_without_number(self):
        ev, = C.merge_editions(parsed(f("2026-04-19", "b")))
        self.assertIsNone(ev["shots"])
        self.assertGreaterEqual(ev["min_shots"], 2)
        self.check_valid([ev])
        ev, = C.merge_editions(parsed(f("2026-03-14", "c")))
        self.assertIsNone(ev["shots"])
        self.assertEqual(ev["min_shots"], 2)
        self.assertEqual(len(ev["rows"]), 1)
        self.check_valid([ev])

    def test_all_fixtures_valid_and_one_event_per_day(self):
        names = sorted(p.name for p in FIX.glob("*.html"))
        events = C.merge_editions(parsed(*names))
        self.assertEqual(len(events), len({e["date"] for e in events}))
        self.check_valid(events)


class TestAppend(unittest.TestCase):
    def test_append_once(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "releases.jsonl"
            self.assertTrue(C.append_release(p, BASE + "x.html", "本文".encode(), "2026-12-16T00:00Z"))
            self.assertFalse(C.append_release(p, BASE + "x.html", "本文".encode(), "2026-12-16T01:00Z"))
            self.assertTrue(C.append_release(p, BASE + "x.html", "本文２".encode(), "2026-12-16T02:00Z"))
            self.assertEqual(len(p.read_text(encoding="utf-8").splitlines()), 2)


def resp(body, status=200, headers=None):
    h = {"content-type": "text/html"}
    h.update(headers or {})
    return polite.Response(url=BASE, status=status, headers=h, body=body.encode())


class TestJsdOnly(unittest.TestCase):
    JSD = '<script src="/cdn-cgi/challenge-platform/scripts/jsd/main.js"></script>'

    def test_body_with_measurement_script_is_accepted(self):
        r = resp("<html><body>本文" + self.JSD + "</body></html>")
        self.assertTrue(polite.is_challenge(r))
        self.assertTrue(probe_fetch.jsd_only(r))

    def test_real_challenge_is_not_accepted(self):
        cases = [
            resp("<html><title>Just a moment...</title>" + self.JSD),
            resp("<html>" + self.JSD + '<script src="/cdn-cgi/challenge-platform/h/b/orchestrate/x"></script>'),
            resp("<html>" + self.JSD, headers={"cf-mitigated": "challenge"}),
            resp("<html>" + self.JSD, status=403),
            resp("<html>cf_chl_opt" + self.JSD),
        ]
        for r in cases:
            self.assertFalse(probe_fetch.jsd_only(r))

    def test_fetch_stops_on_real_challenge(self):
        def getter(url, ua, timeout, headers, limit):
            if url.endswith("robots.txt"):
                return polite.Response(url=url, status=404, headers={}, body=b"")
            return resp("<html><title>Just a moment...</title></html>")
        with self.assertRaises(polite.Challenge):
            probe_fetch.fetch(BASE + "2026/12/10d.html", getter)


LISTS = FIX.parent / "lists"


def year_list(name):
    y = name.rsplit("_", 1)[1]
    return C.list_releases((LISTS / name).read_text(encoding="utf-8"),
                           "https://www.mod.go.jp/j/surround/northKorea/" + y)


class TestYearLists(unittest.TestCase):
    def test_2023_event_day_comes_from_heading(self):
        rs = year_list("j_surround_northKorea_2023.html")
        by = {r["url"].rsplit("/", 1)[1]: r for r in rs}
        self.assertEqual(by["18a.html"]["event_date"], "2023-12-17")
        self.assertEqual(by["18a.html"]["published_jst"], "2023-12-18T00:15")
        self.assertEqual(by["18c.html"]["label"], "ミサイル飛翔中の落下予測情報")
        self.assertFalse(any("/kisha/" in r["url"] for r in rs))

    def test_2019_is_archive_and_2021_has_pdf(self):
        rs = year_list("j_surround_northKorea_2019.html")
        self.assertTrue(rs and all(r["archive"] for r in rs))
        self.assertTrue(all(r["url"].startswith("https://warp.da.ndl.go.jp/") for r in rs))
        rs = year_list("j_surround_northKorea_2021.html")
        self.assertIn("pdf", {r["format"] for r in rs})

    def test_2022_bare_notice_is_kept_and_meeting_is_not(self):
        rs = year_list("j_surround_northKorea_2022.html")
        self.assertIn("お知らせ", {r["label"] for r in rs})
        self.assertFalse(any("電話会談" in r["label"] for r in rs))

    def test_2026_index_uses_tab_sections_and_skips_commented_sample(self):
        rs = year_list("j_surround_northKorea_index.html")
        days = {r["event_date"] for r in rs}
        self.assertIn("2026-12-10", days)
        self.assertTrue(all(d.startswith("2026-") for d in days))
        self.assertFalse(any("/2026/11/16" in r["url"] for r in rs))

    def test_notice_with_two_brackets_is_listed(self):
        """「お知らせ（続報）（２発目）｜…」のように括弧が 2 つ続く見出しも拾う（2026-09-20 の 2 発目の続報）。"""
        rs = year_list("j_surround_northKorea_index.html")
        by = {r["url"].split("/press/news/", 1)[1]: r for r in rs}
        r = by["2026/09/20i.html"]
        self.assertEqual((r["event_date"], r["published_jst"], r["label"]),
                         ("2026-09-20", "2026-09-20T19:25", "続報（2発目）"))
        self.assertEqual(by["2026/09/20f.html"]["label"], "速報")
        self.assertEqual(len(rs), len({r["url"] for r in rs}))

    def test_every_release_link_in_the_lists_is_listed(self):
        """年別の一覧にある発表のページへのリンクは、見出しの形で 1 本残らず拾えている。"""
        for f in sorted(LISTS.glob("*.html")):
            y = f.name.rsplit("_", 1)[1]
            base = "https://www.mod.go.jp/j/surround/northKorea/" + y
            html = f.read_text(encoding="utf-8")
            links = C.release_links(html, base)
            listed = {r["url"] for r in C.list_releases(html, base)}
            self.assertEqual([u for u in links if u not in listed], [], f.name)
        self.assertEqual(len(C.release_links((LISTS / "j_surround_northKorea_index.html").read_text(encoding="utf-8"),
                                             "https://www.mod.go.jp/j/surround/northKorea/index.html")), 51)

    def test_release_links_only_release_pages_of_the_ministry(self):
        html = """<a href="../../press/news/2026/12/10d.html">a</a> <a href="/j/press/news/2026/12/10d.html">again</a>
          <a href="../../press/news/2021/09/15a.pdf">pdf</a> <a href="../../press/kisha/2026/0920b_r.html">会見</a>
          <a href="../pdf/dprk_bm_b.pdf">資料</a> <a href="2025.html">令和７年</a> <a href="/j/press/news/2026/index.html">年</a>
          <a href="https://warp.da.ndl.go.jp/info:ndljp/pid/1/www.mod.go.jp/j/press/news/2019/11/28e.html">保存</a>
          <!-- <a href="../../press/news/2026/11/16a.html">見本</a> -->"""
        self.assertEqual(C.release_links(html, "https://www.mod.go.jp/j/surround/northKorea/index.html"),
                         ["https://www.mod.go.jp/j/press/news/2026/12/10d.html",
                          "https://www.mod.go.jp/j/press/news/2021/09/15a.pdf"])

    def test_published_not_before_event_day(self):
        for f in LISTS.glob("*.html"):
            for r in year_list(f.name):
                self.assertGreaterEqual(r["published_jst"][:10], r["event_date"], r["url"])

    def test_event_date_from_list_groups_editions(self):
        early, = parsed(f("2026-12-10", "d"))
        early["event_date"], early["published_jst"] = "2026-12-09", "2026-12-10T00:30"
        ev, = C.merge_editions([early])
        self.assertEqual(ev["id"], "2026-12-09-a")
        self.assertEqual(ev["editions"][0]["published_jst"], "2026-12-10T00:30")
        late, = parsed(f("2026-12-10", "d"))
        late["event_date"] = "2026-12-07"
        ev, = C.merge_editions([late])
        self.assertEqual({r["date"] for r in ev["rows"]}, {"2026-12-07"})


class TestSeveralLaunchesInOneDay(unittest.TestCase):
    def test_two_paragraphs_in_one_release(self):
        r, = parsed(f("2022-05-25", "c"))
        self.assertEqual([(x["time_jst"]["v"], x["apogee_km"]["v"], x["range_km"]["v"]) for x in r["launches"]],
                         [("05:59", 550, 300), ("06:42", 50, 750)])
        self.assertIsNone(r["launches"][0]["irregular"])
        self.assertTrue(r["launches"][1]["irregular"])
        self.assertIsNone(r["shots"])
        self.assertEqual(r["min_shots"], 2)
        self.assertIn("以外に", r["shots_text"])

    def test_morning_and_afternoon_series_add_up(self):
        ev, = C.merge_editions(parsed(*[f("2022-11-02", x) for x in "bcde"]))
        self.assertEqual(ev["shots"], 3)
        self.assertEqual(len(ev["editions"]), 4)

    def test_edition_without_published_time_keeps_page_order(self):
        names = [f("2026-09-20", x) for x in "bcefi"]
        ps = parsed(*names)
        for p in ps:
            p["event_date"] = "2026-09-20"
            p["published_jst"] = None if p["url"].endswith("20i.html") else "2026-09-20T15:00"
        ev, = C.merge_editions(ps)
        self.assertEqual(ev["shots"], 2)
        self.assertEqual(ev["editions"][-1]["edition"], "2発目")


if __name__ == "__main__":
    unittest.main()
