"""nk.update（定期の取り込み：防衛省の発表と、nk-missile-tests の整理）の試験。

ネットに出ない。取得は差し替え（robots.txt の応答も差し替えの中で返す）。入力は tests/fixtures/nk/ の写しか、
手で作ったもの。毎日書き換わる公開データ・写し（nk/source/）は読まない。
"""
import contextlib
import datetime
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from collectors import polite
from nk import build as B
from nk import mod_collect as C
from nk import probe_fetch
from nk import update as U
from nk.schema import validate_event, validate_launch

FIX = Path(__file__).resolve().parent / "fixtures" / "nk"
NEWS = "https://www.mod.go.jp/j/press/news/"
LISTS = "https://www.mod.go.jp/j/surround/northKorea/"
ROBOTS = "https://www.mod.go.jp/robots.txt"
DEC22 = datetime.date(2026, 12, 22)
INDEX_HTML = (FIX / "index" / "j_surround_northKorea_index.html").read_bytes()
# 2026-12-10 の発表（速報・落下推定・続報）。写しが tests/fixtures/nk/releases にある
D10 = [NEWS + "2026/12/10b.html", NEWS + "2026/12/10c.html", NEWS + "2026/12/10d.html"]


def release_pages() -> dict:
    """発表の写し：URL → 取ったままのバイト列。"""
    index = json.loads((FIX / "releases" / "index.json").read_text(encoding="utf-8"))
    return {v["url"]: (FIX / "releases" / name).read_bytes() for name, v in index.items()}


def listed_2026() -> list[dict]:
    return C.list_releases(INDEX_HTML.decode("utf-8"), U.INDEX)


class Net:
    """差し替えの取得。pages は URL → バイト列・(HTTP の番号, バイト列)・例外。無い URL は 404。"""

    def __init__(self, pages: dict, robots=(404, b"")):
        self.pages = dict(pages)
        self.robots = robots
        self.calls: list[str] = []
        self.agents: set[str] = set()

    def __call__(self, url, user_agent, timeout, headers, limit):
        self.calls.append(url)
        self.agents.add(user_agent)
        page = self.robots if url == ROBOTS else self.pages.get(url, (404, b"<html><body>Not Found</body></html>"))
        if isinstance(page, BaseException):
            raise page
        if isinstance(page, polite.Response):
            return page
        status, body = page if isinstance(page, tuple) else (200, page)
        ctype = "text/plain" if url == ROBOTS else "application/pdf" if url.endswith(".pdf") else "text/html; charset=UTF-8"
        return polite.Response(url=url, status=status, headers={"content-type": ctype}, body=body)

    def fetched(self) -> list[str]:
        """robots.txt を除いた、取りに行った URL。"""
        return [u for u in self.calls if u != ROBOTS]


class Case(unittest.TestCase):
    def setUp(self):
        polite._cache.clear()              # robots.txt の読みは 6 時間おぼえられる。試験ごとに読み直させる
        self.addCleanup(polite._cache.clear)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "releases.jsonl"
        self.sleeps: list[float] = []

    def seed(self, missing=D10, listed=None):
        """取り済みの写し：一覧に載っている発表のうち missing を除いたもの（本文は見本の 1 行）。"""
        rows = []
        for r in (listed_2026() if listed is None else listed):
            if r["url"] not in missing:
                rows.append({"url": r["url"], "fetched_utc": "2026-12-15T21:00Z", "sha256": "0" * 64, "format": r["format"],
                             "event_date": r["event_date"], "published_jst": r["published_jst"], "label": r["label"],
                             "html": "<html><body><p>北朝鮮は、弾道ミサイルを発射しました。</p></body></html>"})
        self.path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        return rows

    def rows(self) -> list[dict]:
        return [json.loads(x) for x in self.path.read_text(encoding="utf-8").splitlines() if x.strip()]

    def net(self, extra=None, robots=(404, b""), index=INDEX_HTML) -> Net:
        pages = {U.INDEX: index, **release_pages()}
        pages.update(extra or {})
        return Net(pages, robots)

    def fetch(self, net, today=DEC22, **kw):
        return U.fetch_mod(self.path, today, getter=net, sleep=self.sleeps.append,
                           now=lambda: datetime.datetime(2026, 12, 22, 3, 4, tzinfo=datetime.timezone.utc), **kw)


class TestIndexUrls(unittest.TestCase):
    def test_index_urls_january(self):
        self.assertEqual(U.INDEX, "https://www.mod.go.jp/j/surround/northKorea/index.html")
        self.assertEqual(U.index_urls(datetime.date(2027, 1, 10)), [U.INDEX, LISTS + "2026.html"])
        self.assertEqual(U.index_urls(datetime.date(2027, 1, 1)), [U.INDEX, LISTS + "2026.html"])
        self.assertEqual(U.index_urls(datetime.date(2027, 1, 14)), [U.INDEX, LISTS + "2026.html"])
        self.assertEqual(U.index_urls(datetime.date(2027, 1, 15)), [U.INDEX])
        self.assertEqual(U.index_urls(datetime.date(2026, 12, 31)), [U.INDEX])


class TestNewReleases(unittest.TestCase):
    def test_only_new_urls_oldest_first(self):
        listed = listed_2026()
        missing = [NEWS + "2026/12/10d.html", NEWS + "2026/09/20b.html", NEWS + "2026/12/10b.html",
                   NEWS + "2026/12/09e.html", NEWS + "2026/12/10c.html"]
        have = {r["url"] for r in listed} - set(missing)
        got = U.new_releases(listed, have)
        self.assertEqual([r["url"] for r in got],
                         [NEWS + "2026/09/20b.html", NEWS + "2026/12/09e.html"] + D10)   # 発射の日、次に版の順
        self.assertEqual(got[-1]["label"], "続報")
        self.assertEqual(U.new_releases(listed, {r["url"] for r in listed}), [])

    def test_archive_and_other_places_are_left_out(self):
        html = (FIX / "lists" / "j_surround_northKorea_2019.html").read_text(encoding="utf-8")
        warp = C.list_releases(html, LISTS + "2019.html")
        self.assertTrue(warp and all(r["url"].startswith("https://warp.da.ndl.go.jp/") for r in warp))
        self.assertEqual(U.new_releases(warp, set()), [])          # 国会図書館の保存先は取らない

        def one(url):
            return {"url": url, "label": "速報", "event_date": "2026-12-10", "published_jst": "2026-12-10T16:08",
                    "format": "html", "archive": False}
        others = [one("https://example.com/j/press/news/2026/12/10b.html"),
                  one("http://www.mod.go.jp/j/press/news/2026/12/10b.html"),
                  one("https://www.mod.go.jp/j/press/kisha/2026/1210a.html"),
                  one("https://www.mod.go.jp.example.com/j/press/news/2026/12/10b.html")]
        self.assertEqual(U.new_releases(others + [one(D10[0])], set()), [one(D10[0])])


class TestFetchMod(Case):
    def test_rows_have_the_listing_fields(self):
        before = self.seed()
        net = self.net()
        got = self.fetch(net)
        self.assertEqual(got["added"], D10)
        self.assertEqual((got["listed"], got["skipped"], got["left"]), (51, [], 0))
        rows = self.rows()
        self.assertEqual(rows[:len(before)], before)                   # 今ある行は変えない
        new = rows[len(before):]
        self.assertEqual([r["url"] for r in new], D10)
        pages = release_pages()
        import hashlib
        for r in new:
            self.assertEqual(list(r), ["url", "fetched_utc", "sha256", "format", "event_date", "published_jst",
                                       "label", "html"])
            self.assertEqual((r["fetched_utc"], r["format"], r["event_date"]), ("2026-12-22T03:04Z", "html", "2026-12-10"))
            self.assertEqual(r["sha256"], hashlib.sha256(pages[r["url"]]).hexdigest())
            self.assertEqual(r["html"], pages[r["url"]].decode("utf-8"))
        self.assertEqual([(r["label"], r["published_jst"]) for r in new],
                         [("速報", "2026-12-10T16:08"), ("ミサイル落下推定情報", "2026-12-10T16:35"),
                          ("続報", "2026-12-10T17:48")])
        # 組み立ての部品が読める（一覧の発射の日・発表時刻が付く）
        parsed = [p for p in B.load_releases(self.path) if p["url"] in D10]
        self.assertEqual([(p["event_date"], p["published_jst"], p["edition"]) for p in parsed],
                         [("2026-12-10", "2026-12-10T16:08", "初報"), ("2026-12-10", "2026-12-10T16:35", "落下推定"),
                          ("2026-12-10", "2026-12-10T17:48", "続報")])
        self.assertTrue(self.path.read_text(encoding="utf-8").endswith("\n"))

    def test_same_name_and_only_the_ministry(self):
        self.seed()
        net = self.net()
        self.fetch(net)
        self.assertEqual(net.agents, {probe_fetch.UA})                 # 名乗りは今のまま
        self.assertEqual(net.calls, [ROBOTS, U.INDEX] + D10)           # 一覧は 1 回、発表は新しい分だけ
        self.assertTrue(all(u.startswith("https://www.mod.go.jp/") for u in net.calls))

    def test_twice_adds_nothing(self):
        self.seed()
        self.fetch(self.net())
        text = self.path.read_text(encoding="utf-8")
        net = self.net()
        got = self.fetch(net)
        self.assertEqual((got["added"], got["skipped"], got["left"]), ([], [], 0))
        self.assertEqual(self.path.read_text(encoding="utf-8"), text)
        self.assertEqual(net.fetched(), [U.INDEX])                     # 取り済みの発表は取りに行かない

    def test_same_page_with_other_bytes_is_not_added_again(self):
        """防衛省のページは取るたびに計測スクリプトの値が変わる。同じ URL は中身が違っても 2 度足さない。"""
        self.seed()
        self.fetch(self.net())
        n = len(self.rows())
        changed = {u: body.replace(b"</body>", b"<!-- ray 2 --></body>") for u, body in release_pages().items()}
        got = self.fetch(self.net(changed))
        self.assertEqual(got["added"], [])
        self.assertEqual(len(self.rows()), n)

    def test_limit_leaves_the_rest(self):
        self.seed()
        net = self.net()
        got = self.fetch(net, limit=2)
        self.assertEqual((got["added"], got["left"]), (D10[:2], 1))
        self.assertEqual(net.fetched(), [U.INDEX] + D10[:2])
        got = self.fetch(self.net(), limit=2)
        self.assertEqual((got["added"], got["left"]), (D10[2:], 0))
        self.assertEqual([r["url"] for r in self.rows()][-3:], D10)

    def test_one_release_503_is_skipped(self):
        before = self.seed()
        got = self.fetch(self.net({D10[1]: (503, b"<html><body>Service Unavailable</body></html>")}))
        self.assertEqual(got["added"], [D10[0], D10[2]])               # 1 本が 503 でも残りを足す
        self.assertEqual(got["skipped"], [{"url": D10[1], "why": "HTTP 503"}])
        self.assertEqual(got["left"], 0)
        self.assertEqual(len(self.rows()), len(before) + 2)
        got = self.fetch(self.net())                                   # 次の実行でその 1 本が入る
        self.assertEqual((got["added"], got["skipped"]), ([D10[1]], []))
        self.assertEqual(sorted(r["url"] for r in self.rows())[-3:], D10)
        self.assertEqual(len(self.rows()), len(before) + 3)

    def test_one_release_that_cannot_be_read_is_skipped(self):
        import http.client
        self.seed()
        for err in (OSError("timed out"), http.client.IncompleteRead(b"x")):
            got = self.fetch(self.net({D10[0]: err}), limit=1)
            self.assertEqual(got["added"], [])
            self.assertEqual([s["url"] for s in got["skipped"]], [D10[0]])
            self.assertIn("取れなかった", got["skipped"][0]["why"])

    def test_429_ends_this_run(self):
        """429（取りすぎ）が返ったら、その回は残りを取りに行かない。取れた分は足す。"""
        self.seed()
        net = self.net({D10[1]: (429, b"<html><body>Too Many Requests</body></html>")})
        got = self.fetch(net)
        self.assertEqual(got["added"], [D10[0]])
        self.assertEqual(got["skipped"], [{"url": D10[1], "why": "HTTP 429"}])
        self.assertEqual(got["left"], 1)
        self.assertNotIn(D10[2], net.calls)

    def test_page_that_is_not_a_release_is_skipped(self):
        """200 で返っても発表の本文でないページ（工事中の案内など）は、発表として足さない。"""
        self.seed()
        got = self.fetch(self.net({D10[0]: b"<html><body><h1>\xe3\x81\x8a\xe7\x9f\xa5\xe3\x82\x89\xe3\x81\x9b</h1>"
                                           b"<p>maintenance</p></body></html>"}))
        self.assertEqual(got["added"], D10[1:])
        self.assertEqual(got["skipped"], [{"url": D10[0], "why": "発表の本文でない"}])
        self.assertNotIn(D10[0], [r["url"] for r in self.rows()])

    def test_release_sent_to_another_page_is_skipped(self):
        """発表の URL が別のページへ送られた時（リダイレクト）は、送られた先の中身を発表として足さない。"""
        self.seed()
        top = polite.Response(url="https://www.mod.go.jp/index.html", status=200,
                              headers={"content-type": "text/html; charset=UTF-8"}, body=release_pages()[D10[2]])
        got = self.fetch(self.net({D10[0]: top}))
        self.assertEqual(got["added"], D10[1:])
        self.assertEqual(got["skipped"], [{"url": D10[0], "why": "別のページへ送られた（https://www.mod.go.jp/index.html）"}])
        self.assertNotIn(D10[0], [r["url"] for r in self.rows()])

    def test_waits_between_requests(self):
        self.seed()
        net = self.net()
        self.fetch(net)
        self.assertEqual(len(net.fetched()), 4)                        # 一覧 1・発表 3
        self.assertEqual(self.sleeps, [probe_fetch.SLEEP_SECONDS] * 3)  # 2 回目からは 5 秒あける

    def test_index_503_raises(self):
        before = self.seed()
        for bad in ((503, b"<html><body>Service Unavailable</body></html>"), (404, b"nf"), OSError("timed out")):
            with self.assertRaises(U.IndexUnreadable):
                self.fetch(self.net({U.INDEX: bad}))
        self.assertEqual(self.rows(), before)

    def test_index_without_releases_raises(self):
        """一覧は 200 だが発表を 1 本も拾えない：取り済みの発表がある年の一覧なら、ページの作りが変わった。"""
        before = self.seed()
        empty = "<html><body><h1>北朝鮮のミサイル等関連情報</h1><h2>発射事案 ｜ 令和８年</h2></body></html>".encode()
        net = self.net(index=empty)
        with self.assertRaises(U.IndexUnreadable) as e:
            self.fetch(net)
        self.assertIn("2026", str(e.exception))
        self.assertEqual(self.rows(), before)
        self.assertEqual(net.fetched(), [U.INDEX])
        # 取り済みの発表が無い年（年の初めの、まだ発射の無い一覧）は 0 本でよい
        got = self.fetch(self.net(index=empty.replace("令和８年".encode(), "令和９年".encode())),
                         today=datetime.date(2027, 2, 1))
        self.assertEqual((got["listed"], got["added"]), (0, []))

    def test_index_with_links_in_an_unknown_form_raises(self):
        """発表のページへのリンクはあるのに、見出しの形で 1 本も拾えない：取り済みの発表が無い年でも失敗にする。"""
        self.path.write_text("", encoding="utf-8")
        page = ('<html><body><h2>発射事案 ｜ 令和９年</h2><section class="tab-content y2027_0105"><ul>'
                '<li><a href="../../press/news/2027/01/05a.html">【速報】北朝鮮のミサイル等関連情報（1月5日 07:10）</a></li>'
                '</ul></section></body></html>').encode()
        with self.assertRaises(U.IndexUnreadable) as e:
            self.fetch(self.net(index=page), today=datetime.date(2027, 1, 20))
        self.assertIn("2027/01/05a.html", str(e.exception))
        self.assertEqual(self.rows(), [])

    def test_link_in_an_unknown_form_beside_listed_ones_is_reported(self):
        """拾えた発表のほかに、形が読めない発表のリンクがある：取れる分は取り、読めないリンクを返す。"""
        self.seed()
        odd = NEWS + "2026/12/21a.html"
        page = INDEX_HTML.replace(b'<section class="tab-content y2026_1210">',
                                  b'<section class="tab-content y2026_1221"><ul><li><a href="../../press/news/2026/12/21a.html">'
                                  + "北朝鮮のミサイル等関連情報（速報）".encode() + b'</a></li></ul></section>'
                                  b'<section class="tab-content y2026_1210">', 1)
        self.assertNotEqual(page, INDEX_HTML)
        got = self.fetch(self.net(index=page))
        self.assertEqual(got["added"], D10)
        self.assertEqual(got["unread"], [odd])
        # 取り済みの URL は、形が読めなくても数えない
        rows = self.rows()
        rows.append(dict(rows[0], url=odd))
        self.path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        self.assertEqual(self.fetch(self.net(index=page))["unread"], [])

    def test_blocked_adds_nothing(self):
        before = self.seed()
        challenge = b"<html><head><title>Just a moment...</title></head><body></body></html>"
        cases = {
            "robots.txt が拒む": self.net(robots=(200, b"User-agent: *\nDisallow: /\n")),
            "robots.txt を確かめられない": self.net(robots=(503, b"")),
            "robots.txt が読めない": self.net(robots=OSError("timed out")),
            "一覧がボット対策のページ": self.net(index=challenge),
            "発表がボット対策のページ": self.net({D10[1]: challenge}),
            "発表が 403 のボット対策のページ": self.net({D10[2]: (403, b"<html><body>Access denied</body></html>")}),
        }
        for name, net in cases.items():
            polite._cache.clear()
            with self.assertRaises(polite.SourceBlocked, msg=name):
                self.fetch(net)
            self.assertEqual(self.rows(), before, name)                # 先に取れた発表も足さない
        self.assertEqual(cases["robots.txt が拒む"].calls, [ROBOTS])

    def test_partial_then_build_is_valid(self):
        """続報が欠けた状態（速報と落下推定だけ）で組み立てても形の検査を通り、次の回で続報が入る。"""
        self.path.write_text("", encoding="utf-8")
        listed = [r for r in listed_2026() if r["url"] in D10]
        index = ('<html><body><h2>発射事案 ｜ 令和８年</h2><section class="tab-content y2026_1210"><ul>'
                 + "".join(f'<li><a href="{r["url"]}">お知らせ（{r["label"]}）｜令和8年12月10日（木）{r["published_jst"][-5:]}</a></li>'
                           for r in listed) + "</ul></section></body></html>").encode()
        sites = B.load_sites()
        cns = [{"date": "2026-12-10", "time_jst": t, "series": i, "missile": None, "missile_name": None,
                "missile_type": None, "maneuver": None, "facility": "chunghwa", "landing": "sea-of-japan",
                "apogee_km": 70, "range_km": rng, "bearing_deg": 72, "outcome": None}
               for i, (t, rng) in enumerate((("16:04", 560), ("16:16", 590)), start=1)]

        def built():
            out = B.build(B.load_releases(self.path), cns, sites)
            for e in out["events"]:
                self.assertEqual(validate_event({k: v for k, v in e.items() if k != "source"}), [], e["id"])
            for r in out["launches"]:
                self.assertEqual(validate_launch(r), [], r["id"])
            return out

        got = self.fetch(self.net({D10[2]: (503, b"")}, index=index))
        self.assertEqual((got["added"], [s["url"] for s in got["skipped"]]), (D10[:2], [D10[2]]))
        out = built()
        self.assertEqual([(e["id"], e["shots"], e["launches"]) for e in out["events"]], [("2026-12-10-a", None, [])])
        self.assertEqual(self.fetch(self.net(index=index))["added"], [D10[2]])
        out = built()
        self.assertEqual([(e["id"], e["shots"]) for e in out["events"]], [("2026-12-10-a", 2)])
        self.assertEqual([r["time_jst"]["v"] for r in out["launches"]], ["16:04", "16:16"])
        self.assertEqual([r["site"]["key"] for r in out["launches"]], ["chunghwa", "chunghwa"])


def year_page(year: int, era: int, items: list[tuple]) -> bytes:
    """年別の一覧の見本。items は (発射の月日 "1231", リンク先, 版, 見出しの日時「令和8年12月31日（木）23:50」)。"""
    days: dict[str, list] = {}
    for md, href, label, when in items:
        days.setdefault(md, []).append(f'<li><a href="{href}">お知らせ（{label}）｜{when}</a></li>')
    body = "".join(f'<section class="tab-content y{year}_{md}"><ul>{"".join(v)}</ul></section>' for md, v in days.items())
    return f"<html><body><h1>北朝鮮のミサイル等関連情報</h1><h2>発射事案 ｜ 令和{era}年</h2>{body}</body></html>".encode()


class TestYearEnd(Case):
    """年の変わり目：1 月 1〜14 日（日本時間）は前年の一覧も読む。"""

    FLASH = NEWS + "2026/12/31b.html"      # 12 月 31 日の発射の速報（年内）
    FOLLOW = NEWS + "2027/01/01a.html"     # その続報（年が明けてから）
    JAN3 = datetime.date(2027, 1, 3)

    def setUp(self):
        super().setUp()
        pages = release_pages()
        self.bodies = {self.FLASH: pages[D10[0]], self.FOLLOW: pages[D10[2]]}
        self.old = year_page(2026, 8, [("1231", "../../press/news/2027/01/01a.html", "続報", "令和9年1月1日（金）00:40"),
                                       ("1231", "../../press/news/2026/12/31b.html", "速報", "令和8年12月31日（木）23:50")])
        self.new = year_page(2027, 9, [])

    def have_flash(self):
        row = {"url": self.FLASH, "fetched_utc": "2026-12-31T15:00Z", "sha256": "0" * 64, "format": "html",
               "event_date": "2026-12-31", "published_jst": "2026-12-31T23:50", "label": "速報",
               "html": self.bodies[self.FLASH].decode("utf-8")}
        self.path.write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")

    def test_follow_up_of_a_december_launch_comes_from_the_previous_year_list(self):
        self.have_flash()
        net = Net({U.INDEX: self.new, LISTS + "2026.html": self.old, **self.bodies})
        got = self.fetch(net, today=self.JAN3)
        self.assertEqual(net.fetched(), [U.INDEX, LISTS + "2026.html", self.FOLLOW])
        self.assertEqual((got["added"], got["listed"]), ([self.FOLLOW], 2))
        row = self.rows()[-1]
        self.assertEqual((row["event_date"], row["published_jst"], row["label"]),
                         ("2026-12-31", "2027-01-01T00:40", "続報"))
        out = B.build(B.load_releases(self.path), [], B.load_sites())
        self.assertEqual([e["id"] for e in out["events"]], ["2026-12-31-a"])       # 同じ回の続報になる
        self.assertEqual(len(out["events"][0]["editions"]), 2)

    def test_after_january_14_only_the_index_is_read(self):
        self.have_flash()
        net = Net({U.INDEX: self.new, LISTS + "2026.html": self.old, **self.bodies})
        got = self.fetch(net, today=datetime.date(2027, 1, 15))
        self.assertEqual(net.fetched(), [U.INDEX])
        self.assertEqual(got["added"], [])

    def test_previous_year_list_that_is_not_there_yet(self):
        """年が明けても index.html が前年のままの間は、前年の一覧のページはまだ無い（404）。失敗にしない。"""
        self.have_flash()
        net = Net({U.INDEX: self.old, **self.bodies})                   # 2026.html は 404
        got = self.fetch(net, today=self.JAN3)
        self.assertEqual(got["added"], [self.FOLLOW])
        self.assertEqual([(p["url"], p["status"]) for p in got["pages"]], [(U.INDEX, 200), (LISTS + "2026.html", 404)])

    def test_previous_year_list_that_cannot_be_read_raises(self):
        self.have_flash()
        before = self.rows()
        for bad in ((503, b""), OSError("timed out")):
            polite._cache.clear()
            with self.assertRaises(U.IndexUnreadable):
                self.fetch(Net({U.INDEX: self.new, LISTS + "2026.html": bad, **self.bodies}), today=self.JAN3)
            self.assertEqual(self.rows(), before)

    def test_previous_year_list_without_releases_raises(self):
        self.have_flash()
        with self.assertRaises(U.IndexUnreadable) as e:
            self.fetch(Net({U.INDEX: self.new, LISTS + "2026.html": year_page(2026, 8, []), **self.bodies}),
                       today=self.JAN3)
        self.assertIn("2026", str(e.exception))

    def test_same_release_on_both_lists_is_taken_once(self):
        self.have_flash()
        net = Net({U.INDEX: self.old, LISTS + "2026.html": self.old, **self.bodies})
        got = self.fetch(net, today=self.JAN3)
        self.assertEqual((got["added"], got["listed"]), ([self.FOLLOW], 2))
        self.assertEqual(net.calls.count(self.FOLLOW), 1)


def tiny_pdf(text: str = "NK test") -> bytes:
    """1 ページ・1 行の PDF（標準のフォントだけ）。"""
    stream = f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET".encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = b"%PDF-1.4\n", []
    for i, obj in enumerate(objs, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + obj + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    return out + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)


class TestPdf(Case):
    PDF = NEWS + "2026/12/21b.pdf"

    def index(self):
        return year_page(2026, 8, [("1221", "../../press/news/2026/12/21b.pdf", "続報", "令和8年12月21日（月）10:30")])

    def test_pdf_release_is_stored_as_text(self):
        self.path.write_text("", encoding="utf-8")
        body = b"%PDF-1.5 fake"
        seen = []

        def text_of(data):
            seen.append(data)
            return "（お知らせ）\n\n１．本日、北朝鮮は、弾道ミサイルを発射しました。\n\x0c"

        got = self.fetch(Net({U.INDEX: self.index(), self.PDF: body}), pdf=text_of)
        self.assertEqual((got["added"], got["skipped"]), ([self.PDF], []))
        self.assertEqual(seen, [body])
        row, = self.rows()
        self.assertEqual(list(row), ["url", "fetched_utc", "sha256", "format", "event_date", "published_jst",
                                     "label", "text"])                # 今ある pdf の行と同じ鍵
        self.assertEqual((row["format"], row["event_date"], row["text"][-2:]), ("pdf", "2026-12-21", "\n\x0c"))
        parsed, = B.load_releases(self.path)
        self.assertEqual(parsed["event_date"], "2026-12-21")

    def test_pdf_without_the_tool_is_not_fetched(self):
        self.path.write_text("", encoding="utf-8")
        net = Net({U.INDEX: self.index(), self.PDF: b"%PDF-1.5 fake"})
        got = self.fetch(net, pdf=False)
        self.assertEqual(got["added"], [])
        self.assertEqual([(s["url"], s["why"][:3]) for s in got["skipped"]], [(self.PDF, "pdf")])
        self.assertNotIn(self.PDF, net.calls)
        self.assertEqual(self.rows(), [])

    def test_pdf_that_gives_no_text_is_skipped(self):
        self.path.write_text("", encoding="utf-8")

        def broken(data):
            raise OSError("pdftotext failed")

        for text_of in (broken, lambda data: "\x0c", lambda data: "Annual report 2026\n\x0c"):
            got = self.fetch(Net({U.INDEX: self.index(), self.PDF: b"%PDF-1.5 fake"}), pdf=text_of)
            self.assertEqual(got["added"], [])
            self.assertEqual([(s["url"], s["why"][:3]) for s in got["skipped"]], [(self.PDF, "pdf")])
        self.assertEqual(self.rows(), [])

    @unittest.skipUnless(shutil.which("pdftotext"), "pdftotext（poppler）が要る")
    def test_pdf_to_text_runs_the_tool(self):
        text = U.pdf_to_text(tiny_pdf("NK test"))
        self.assertIn("NK test", text)
        self.assertTrue(text.endswith("\x0c"))                         # 今ある pdf の 9 行と同じく、改ページで終わる


class TestRunMod(Case):
    """コマンド python -m nk.update mod の出力（注釈）と終了コード。"""

    def run_mod(self, net, today=DEC22):
        said = io.StringIO()
        with contextlib.redirect_stdout(said), contextlib.redirect_stderr(io.StringIO()):
            code = U.run_mod(self.path, today, getter=net, sleep=self.sleeps.append)
        return code, said.getvalue().splitlines()

    def test_notice_in_one_line(self):
        self.seed()
        code, lines = self.run_mod(self.net())
        self.assertEqual(code, 0)
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith("::notice title=nk-update::"), lines)
        self.assertIn("一覧 1 枚・載っている発表 51 本・新しい発表 3 本（足した 3・飛ばした 0・残り 0）", lines[0])

    def test_skipped_is_a_warning(self):
        self.seed()
        code, lines = self.run_mod(self.net({D10[1]: (503, b"")}))
        self.assertEqual(code, 0)
        self.assertIn("新しい発表 3 本（足した 2・飛ばした 1・残り 0）", lines[0])
        self.assertEqual([x for x in lines if x.startswith("::warning title=nk-update skipped::")],
                         [f"::warning title=nk-update skipped::{D10[1]}: HTTP 503（次の回に取り直す）"])

    def test_errors_are_annotations_and_exit_1(self):
        before = self.seed()
        cases = [(self.net({U.INDEX: (503, b"")}), "::error title=nk-update index::"),
                 (self.net(robots=(200, b"User-agent: *\nDisallow: /\n")), "::error title=nk-update blocked::")]
        for net, head in cases:
            polite._cache.clear()
            code, lines = self.run_mod(net)
            self.assertEqual(code, 1)
            self.assertEqual(len(lines), 1, lines)
            self.assertTrue(lines[0].startswith(head), lines)
            self.assertNotIn("\n", lines[0])
        self.assertEqual(self.rows(), before)

    def test_note_is_one_line(self):
        """注釈は 1 行で出す（改行があると、2 行目からが注釈にならない）。% は GitHub の決まりで %25 と書く。"""
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            U.note("warning", "nk-update", "1 行目\n  2 行目\r\n100% " + "あ" * 3000)
        line, = said.getvalue().splitlines()
        self.assertTrue(line.startswith("::warning title=nk-update::1 行目 2 行目 100%25 あああ"), line[:80])
        self.assertLessEqual(len(line), 1600)

    def test_unexpected_error_is_an_annotation_too(self):
        self.path.write_text("{broken\n", encoding="utf-8")
        code, lines = self.run_mod(self.net())
        self.assertEqual(code, 1)
        self.assertTrue(lines and lines[0].startswith("::error title=nk-update::"), lines)


if __name__ == "__main__":
    unittest.main()
