"""nk.update（定期の取り込み：防衛省の発表と、nk-missile-tests の整理）の試験。

ネットに出ない。取得は差し替え（robots.txt の応答も差し替えの中で返す）。入力は tests/fixtures/nk/ の写しか、
手で作ったもの。取り込みが書き換える公開データ（docs/data/nk/）と写し（nk/source/ の releases.jsonl・cns.json）は読まない。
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
        self.assertEqual(net.calls[:2], [ROBOTS, U.INDEX])             # 一覧は 1 回、発表は新しい分だけ
        self.assertEqual(sorted(net.calls[2:]), D10)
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
        self.assertEqual((got["added"], got["left"]), ([D10[0], D10[2]], 1))   # 一番新しい 1 本と、古い方から
        self.assertEqual(net.fetched(), [U.INDEX, D10[2], D10[0]])
        got = self.fetch(self.net(), limit=2)
        self.assertEqual((got["added"], got["left"]), ([D10[1]], 0))
        self.assertEqual(sorted(r["url"] for r in self.rows())[-3:], D10)

    def many(self, n):
        """一覧の見本：2026-11-01 から 1 日 1 本の速報が n 本。返すのは（一覧, URL の並び）。"""
        items = [(f"11{d:02d}", f"../../press/news/2026/11/{d:02d}a.html", "速報", f"令和8年11月{d}日（日）07:00")
                 for d in range(n, 0, -1)]
        return year_page(2026, 8, items), [NEWS + f"2026/11/{d:02d}a.html" for d in range(1, n + 1)]

    def test_releases_that_never_come_do_not_hold_back_the_new_one(self):
        """取れない古い発表が上限の数だけたまっても、新しい発表は取れる。"""
        self.path.write_text("", encoding="utf-8")
        index, urls = self.many(14)
        body = release_pages()[D10[0]]
        for status in (404, 503):
            self.path.write_text("", encoding="utf-8")
            got = self.fetch(self.net({**{u: (status, b"") for u in urls[:-1]}, urls[-1]: body}, index=index))
            self.assertEqual(got["added"], [urls[-1]], status)

    def test_403_and_503_in_a_row_end_this_run(self):
        self.path.write_text("", encoding="utf-8")
        index, urls = self.many(10)
        for status in (403, 503):
            net = self.net({u: (status, b"") for u in urls}, index=index)
            got = self.fetch(net)
            self.assertEqual((len(net.fetched()), len(got["skipped"]), got["left"]), (4, 3, 7), status)   # 一覧と 3 本
        body = release_pages()[D10[0]]                                  # 間に取れた物があれば続ける
        pages = {u: (503, b"") if i % 2 else body for i, u in enumerate(urls)}
        got = self.fetch(self.net(pages, index=index))
        self.assertEqual((len(got["added"]), len(got["skipped"]), got["left"]), (5, 5, 0))

    def test_index_without_the_title_raises(self):
        """200 でも、題「北朝鮮のミサイル等関連情報」の無いページ（メンテナンスの案内）は一覧と読まない。"""
        self.path.write_text("", encoding="utf-8")
        for page in ("<html><head><title>メンテナンス</title></head><body><h1>ただいまメンテナンス中です</h1></body></html>",
                     "<html><body><h1>お知らせ</h1><a href='/x'>北朝鮮のミサイル等関連情報</a></body></html>"):
            with self.assertRaises(U.IndexUnreadable):
                self.fetch(self.net(index=page.encode()), today=datetime.date(2027, 1, 20))

    def test_titles_of_the_real_lists_are_accepted(self):
        """今の一覧の題は「…ミサイル等関連情報」、年別の一覧の題は「…ミサイル等発射事案｜令和7（2025）年」。"""
        old = (FIX / "lists" / "j_surround_northKorea_2025.html").read_bytes()
        rows = listed_2026() + C.list_releases(old.decode("utf-8"), LISTS + "2025.html")
        self.seed(missing=(), listed=rows)
        got = self.fetch(self.net({LISTS + "2025.html": old}), today=datetime.date(2026, 1, 3))
        self.assertEqual((got["added"], [p["status"] for p in got["pages"]]), ([], [200, 200]))

    def test_url_is_compared_without_fragment_and_query(self):
        self.seed()
        page = INDEX_HTML.replace(b"2026/12/10d.html", b"2026/12/10d.html?ref=top#main").replace(b"2026/12/09e.html", b"2026/12/09e.html#a")
        net = self.net(index=page)
        got = self.fetch(net)
        self.assertEqual((got["added"], got["unread"]), (D10, []))
        self.assertIn(D10[2], net.calls)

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
            got = self.fetch(self.net({D10[2]: err}), limit=1)
            self.assertEqual(got["added"], [])
            self.assertEqual([s["url"] for s in got["skipped"]], [D10[2]])
            self.assertIn("取れなかった", got["skipped"][0]["why"])

    def test_429_ends_this_run(self):
        """429（取りすぎ）が返ったら、その回は残りを取りに行かない。取れた分は足す。"""
        self.seed()
        net = self.net({D10[1]: (429, b"<html><body>Too Many Requests</body></html>")})
        got = self.fetch(net)
        self.assertEqual(got["added"], [D10[2]])
        self.assertEqual(got["skipped"], [{"url": D10[1], "why": "HTTP 429"}])
        self.assertEqual(got["left"], 1)
        self.assertNotIn(D10[0], net.calls)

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

    def test_unread_links_are_handed_to_the_last_step(self):
        """形の読めないリンクの数を GITHUB_OUTPUT に残す（公開の後の段が失敗にする）。"""
        from unittest import mock
        self.seed()
        page = INDEX_HTML.replace(b'<section class="tab-content y2026_1210">',
                                  b'<a href="../../press/news/2026/12/21a.html">x</a><section class="tab-content y2026_1210">', 1)
        out = Path(self.tmp.name) / "output"
        with mock.patch.dict("os.environ", {"GITHUB_OUTPUT": str(out)}), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(U.run_mod(self.path, DEC22, getter=self.net(index=page), sleep=self.sleeps.append), 0)
            self.assertEqual(U.run_mod(self.path, DEC22, getter=self.net(), sleep=self.sleeps.append), 0)
        self.assertEqual(out.read_text(encoding="utf-8").splitlines(), ["unread=1", "unread=0"])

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
        page = ('<html><body><h1>北朝鮮のミサイル等関連情報</h1><h2>発射事案 ｜ 令和９年</h2><section class="tab-content y2027_0105"><ul>'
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
        index = ('<html><body><h1>北朝鮮のミサイル等関連情報</h1><h2>発射事案 ｜ 令和８年</h2><section class="tab-content y2026_1210"><ul>'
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
        # 続報が入るまでは、同じ回の CNS の発で行を作る
        self.assertEqual([(e["id"], e["shots"]) for e in out["events"]], [("2026-12-10-a", 2)])
        self.assertEqual({r["time_jst"]["basis"] for r in out["launches"]}, {"cns"})
        self.assertEqual(self.fetch(self.net(index=index))["added"], [D10[2]])
        out = built()
        self.assertEqual([(e["id"], e["shots"]) for e in out["events"]], [("2026-12-10-a", 2)])
        self.assertEqual([r["time_jst"]["v"] for r in out["launches"]], ["16:04", "16:16"])
        self.assertEqual({r["time_jst"]["basis"] for r in out["launches"]}, {"published"})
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


# ------------------------------------------------------------------ nk-missile-tests の整理（cns.json）
A = "a" * 40
B40 = "b" * 40
WHEN_A = "2026-12-10T19:30:11+09:00"
WHEN_B = "2026-12-20T08:00:00+09:00"
ROW_KEYS = ["date", "time_jst", "series", "missile", "missile_name", "missile_type", "maneuver", "facility",
            "landing", "apogee_km", "range_km", "bearing_deg", "outcome"]


def src_row(day=1, **k):
    """元の整理（data/test.ja.json）の 1 行の見本。"""
    row = {"date": f"2026-12-{day:02d}", "time": "16:04 (JST)", "series": 1, "missile": "kn-25",
           "facility": "chunghwa", "landing": "sea-of-japan", "apogee": "70", "distance": 560, "bearing": 72,
           "outcome": "unknown", "description": "説明の文ＸＹＺは写さない"}
    row.update(k)
    return row


def write_src(d: Path, rows, missiles=None) -> Path:
    d.mkdir(parents=True, exist_ok=True)
    (d / "test.ja.json").write_text(json.dumps({"timeBins": [{"year": 2026, "data": rows}]}, ensure_ascii=False),
                                    encoding="utf-8")
    table = {"kn-25": {"name": "KN-25", "type": "SRBM", "description": "弾種の説明ＸＹＺ"}} if missiles is None else missiles
    (d / "missile.ja.json").write_text(json.dumps(table, ensure_ascii=False), encoding="utf-8")
    return d


class CnsCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = Path(self.tmp.name) / "data"
        self.out = Path(self.tmp.name) / "source" / "cns.json"

    def ten(self, n=10):
        return [src_row(day) for day in range(1, n + 1)]

    def doc(self):
        return json.loads(self.out.read_text(encoding="utf-8"))


class TestRefreshCns(CnsCase):
    def test_first_copy_is_written(self):
        write_src(self.data, self.ten())
        self.assertTrue(U.refresh_cns(self.data, self.out, A, WHEN_A))
        doc = self.doc()
        self.assertEqual(len(doc["rows"]), 10)
        self.assertEqual((doc["source"]["commit"], doc["source"]["committed"]), (A, WHEN_A))
        self.assertEqual(doc["rows"][0], {"date": "2026-12-01", "time_jst": "16:04", "series": 1, "missile": "kn-25",
                                          "missile_name": "KN-25", "missile_type": "SRBM", "maneuver": None,
                                          "facility": "chunghwa", "landing": "sea-of-japan", "apogee_km": 70,
                                          "range_km": 560, "bearing_deg": 72, "outcome": None})

    def test_same_rows_same_commit_writes_nothing(self):
        write_src(self.data, self.ten())
        self.assertTrue(U.refresh_cns(self.data, self.out, A, WHEN_A))
        text = self.out.read_text(encoding="utf-8")
        self.out.write_text(text + " ", encoding="utf-8")              # 書き直せば消える印
        self.assertFalse(U.refresh_cns(self.data, self.out, A, WHEN_A))
        self.assertEqual(self.out.read_text(encoding="utf-8"), text + " ")

    def test_changed_rows_are_written(self):
        rows = self.ten()
        write_src(self.data, rows)
        U.refresh_cns(self.data, self.out, A, WHEN_A)
        rows[3]["distance"] = 570                                      # 暫定の値が後で直る
        rows[3]["missile"] = "hwasong-11a"
        write_src(self.data, rows, {"kn-25": {"name": "KN-25", "type": "SRBM"},
                                    "hwasong-11a": {"name": "火星11A", "type": "SRBM", "maneuver": "pullup"}})
        self.assertTrue(U.refresh_cns(self.data, self.out, B40, WHEN_B))
        doc = self.doc()
        self.assertEqual((doc["rows"][3]["range_km"], doc["rows"][3]["missile"], doc["rows"][3]["maneuver"]),
                         (570, "hwasong-11a", "pullup"))
        self.assertEqual((doc["source"]["commit"], doc["source"]["committed"]), (B40, WHEN_B))

    def test_changed_rows_with_the_same_commit_are_written(self):
        """元のコミットが同じでも、行が違えば書く（写し方を直した時）。"""
        rows = self.ten()
        write_src(self.data, rows)
        U.refresh_cns(self.data, self.out, A, WHEN_A)
        rows[0]["bearing"] = 80
        write_src(self.data, rows)
        self.assertTrue(U.refresh_cns(self.data, self.out, A, WHEN_A))
        self.assertEqual(self.doc()["rows"][0]["bearing_deg"], 80)

    def test_commit_only_change_is_written(self):
        write_src(self.data, self.ten())
        U.refresh_cns(self.data, self.out, A, WHEN_A)
        rows = self.doc()["rows"]
        self.assertTrue(U.refresh_cns(self.data, self.out, B40, WHEN_B))
        doc = self.doc()
        self.assertEqual(doc["rows"], rows)
        self.assertEqual((doc["source"]["commit"], doc["source"]["committed"]), (B40, WHEN_B))

    def broken(self, why):
        """今の写し（10 行）を置いた後で取り直し、SourceBroken になって写しが変わらないことを見る。"""
        text = self.out.read_text(encoding="utf-8")
        with self.assertRaises(U.SourceBroken, msg=why):
            U.refresh_cns(self.data, self.out, B40, WHEN_B)
        self.assertEqual(self.out.read_text(encoding="utf-8"), text, why)

    def test_missing_file_keeps_the_copy(self):
        write_src(self.data, self.ten())
        U.refresh_cns(self.data, self.out, A, WHEN_A)
        (self.data / "test.ja.json").unlink()
        self.broken("test.ja.json が無い")
        write_src(self.data, self.ten())
        (self.data / "missile.ja.json").unlink()
        self.broken("missile.ja.json が無い")
        shutil.rmtree(self.data)
        self.broken("data が無い")

    def test_broken_json_keeps_the_copy(self):
        write_src(self.data, self.ten())
        U.refresh_cns(self.data, self.out, A, WHEN_A)
        for why, text in (("JSON でない", "{broken"), ("空", ""), ("形が違う", "[]"), ("timeBins が無い", "{}"),
                          ("行に date が無い", json.dumps({"timeBins": [{"data": [{"time": "16:04 (JST)"}] * 10}]})),
                          ("git の衝突の印", "<<<<<<< HEAD\n{}")):
            (self.data / "test.ja.json").write_text(text, encoding="utf-8")
            self.broken(why)
        write_src(self.data, self.ten())
        (self.data / "missile.ja.json").write_text("[1, 2", encoding="utf-8")
        self.broken("missile.ja.json が JSON でない")

    def test_big_drop_keeps_the_copy(self):
        write_src(self.data, self.ten())
        U.refresh_cns(self.data, self.out, A, WHEN_A)
        write_src(self.data, self.ten(7))
        self.broken("10 行 → 7 行")
        write_src(self.data, [])
        self.broken("10 行 → 0 行")
        write_src(self.data, self.ten(8))                              # 8 割ちょうどは書く
        self.assertTrue(U.refresh_cns(self.data, self.out, B40, WHEN_B))
        self.assertEqual(len(self.doc()["rows"]), 8)

    def test_renamed_or_emptied_fields_keep_the_copy(self):
        """元の欄の名前や書き方が変わって値が消える時は、写しを変えずに失敗にする。"""
        rows = [dict(r, outcome="success") for r in self.ten()]
        write_src(self.data, rows)
        U.refresh_cns(self.data, self.out, A, WHEN_A)

        def renamed(a, b):
            return [{(b if k == a else k): v for k, v in r.items()} for r in rows]
        for why, new, table in (("facility の名前", renamed("facility", "site"), None),
                                ("missile の名前", renamed("missile", "type"), None),
                                ("bearing の名前", renamed("bearing", "azimuth"), None),
                                ("(JST) が無い", [dict(r, time="16:04") for r in rows], None),
                                ("弾種の表が空", rows, {}),
                                ("距離が文字になった", [dict(r, distance="560 km") for r in rows], None),
                                ("1 行だけ欄が無い", rows[:9] + [{k: v for k, v in rows[9].items() if k != "landing"}], None)):
            write_src(self.data, new, table)
            self.broken(why)
        few = [dict(r, facility="unknown") if i < 2 else r for i, r in enumerate(rows)]   # 8 割ちょうどは書く
        few = [{k: v for k, v in r.items() if k != "series"} for r in few]               # 連番は無くてもよい
        write_src(self.data, few)
        self.assertTrue(U.refresh_cns(self.data, self.out, B40, WHEN_B))

    def test_empty_source_is_never_written(self):
        write_src(self.data, [])
        with self.assertRaises(U.SourceBroken):
            U.refresh_cns(self.data, self.out, A, WHEN_A)
        self.assertFalse(self.out.exists())

    def test_values_the_record_cannot_hold_keep_the_copy(self):
        """組み立ての形の検査を通らない値（実在しない日・時刻、負の距離、数でない方位）は、写しに入れない。"""
        write_src(self.data, self.ten())
        U.refresh_cns(self.data, self.out, A, WHEN_A)
        for why, change in (("日付の形", {"date": "2026/12/01"}), ("実在しない日", {"date": "2026-02-30"}),
                            ("実在しない月", {"date": "2026-13"}), ("時刻", {"time": "25:61 (JST)"}),
                            ("負の距離", {"distance": -5}), ("数でない高度", {"apogee": "nan"}),
                            ("無限の方位", {"bearing": "inf"}), ("連番", {"series": 0}),
                            ("弾種の鍵が文字列でない", {"missile": 7}), ("地点の鍵が文字列でない", {"facility": ["x"]})):
            rows = self.ten()
            rows[4].update(change)
            write_src(self.data, rows)
            self.broken(why)
        rows = self.ten()                                              # 月までの日付・不明の値は今もある形
        rows[4].update({"date": "1984-09", "time": "unknown", "apogee": "unknown", "distance": "unknown",
                        "missile": "unknown", "facility": "unknown", "landing": "unknown"})
        write_src(self.data, rows)
        self.assertTrue(U.refresh_cns(self.data, self.out, B40, WHEN_B))
        self.assertEqual(self.doc()["rows"][0]["date"], "1984-09")

    def test_descriptions_are_not_copied(self):
        write_src(self.data, self.ten())
        U.refresh_cns(self.data, self.out, A, WHEN_A)
        text = self.out.read_text(encoding="utf-8")
        self.assertNotIn("ＸＹＺ", text)
        self.assertNotIn("description", text)
        self.assertEqual({k for r in self.doc()["rows"] for k in r}, set(ROW_KEYS))

    def test_file_is_written_as_cns_import_writes_it(self):
        from nk import cns_import
        write_src(self.data, self.ten(3))
        U.refresh_cns(self.data, self.out, A, WHEN_A)
        doc = cns_import.convert(self.data, A, WHEN_A)
        self.assertEqual(self.out.read_text(encoding="utf-8"), json.dumps(doc, ensure_ascii=False, indent=0) + "\n")
        self.assertEqual([p.name for p in self.out.parent.iterdir()], ["cns.json"])   # 書きかけを残さない

    def test_commit_must_be_a_full_hash(self):
        write_src(self.data, self.ten())
        for commit, when in (("b2ecaca", WHEN_A), ("z" * 40, WHEN_A), (A.upper(), WHEN_A), (A, "12-10"), (A, "")):
            with self.assertRaises(ValueError, msg=(commit, when)):
                U.refresh_cns(self.data, self.out, commit, when)
        self.assertFalse(self.out.exists())

    def test_without_commit_the_fields_are_not_written(self):
        write_src(self.data, self.ten())
        self.assertTrue(U.refresh_cns(self.data, self.out, None, None))
        self.assertEqual(list(self.doc()["source"]), TestConvert.SOURCE_KEYS)
        self.assertFalse(U.refresh_cns(self.data, self.out, None, None))
        self.assertTrue(U.refresh_cns(self.data, self.out, A, WHEN_A))   # コミットが付けば書き直す


class TestConvert(CnsCase):
    SOURCE_KEYS = ["name", "maker", "url", "via", "via_url"]

    def test_convert_without_commit_is_unchanged(self):
        from nk import cns_import
        write_src(self.data, self.ten(2))
        doc = cns_import.convert(self.data)
        self.assertEqual(list(doc), ["source", "rows"])
        self.assertEqual(list(doc["source"]), self.SOURCE_KEYS)       # commit・committed の欄を書かない
        self.assertEqual([list(r) for r in doc["rows"]], [ROW_KEYS] * 2)

    def test_convert_with_commit(self):
        from nk import cns_import
        write_src(self.data, self.ten(2))
        doc = cns_import.convert(self.data, A, WHEN_A)
        self.assertEqual(list(doc["source"]), self.SOURCE_KEYS + ["commit", "committed"])
        self.assertEqual((doc["source"]["commit"], doc["source"]["committed"]), (A, WHEN_A))
        self.assertEqual(doc["rows"], cns_import.convert(self.data)["rows"])
        self.assertEqual(list(cns_import.SOURCE), self.SOURCE_KEYS)   # 元の表は書き換えない

    def test_command_of_cns_import_still_writes_the_copy(self):
        """手元のコマンド python -m nk.cns_import <data の場所>（コミット無し）は今まで通り。"""
        from unittest import mock
        from nk import cns_import
        write_src(self.data, self.ten(2))
        with mock.patch.object(cns_import, "OUT", self.out), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cns_import.main([str(self.data)]), 0)
            self.assertEqual(cns_import.main([]), 2)
        self.assertEqual(self.out.read_text(encoding="utf-8"), cns_import.dump(cns_import.convert(self.data)))


class TestRunCns(CnsCase):
    """コマンド python -m nk.update cns・cns-commit の出力と終了コード。"""

    def run_cns(self, *args):
        said = io.StringIO()
        with contextlib.redirect_stdout(said), contextlib.redirect_stderr(io.StringIO()):
            code = U.main([*args])
        return code, said.getvalue()

    def test_cns_then_cns_commit(self):
        write_src(self.data, self.ten())
        self.assertEqual(self.run_cns("cns-commit", "--out", str(self.out)), (0, "\n"))     # 写しが無ければ空行
        code, said = self.run_cns("cns", str(self.data), "--commit", A, "--committed", WHEN_A, "--out", str(self.out))
        self.assertEqual(code, 0)
        self.assertEqual(said.splitlines(), [f"::notice title=nk-update cns::整理を作り直した（10 行、元のコミット {A[:7]}・{WHEN_A}）"])
        self.assertEqual(self.run_cns("cns-commit", "--out", str(self.out)), (0, A + "\n"))
        code, said = self.run_cns("cns", str(self.data), "--commit", A, "--committed", WHEN_A, "--out", str(self.out))
        self.assertEqual((code, said.splitlines()), (0, [f"::notice title=nk-update cns::整理は変わっていない（10 行、元のコミット {A[:7]}・{WHEN_A}）"]))

    def test_copy_without_commit_gives_an_empty_line(self):
        self.out.parent.mkdir(parents=True)
        self.out.write_text(json.dumps({"source": {"name": "x"}, "rows": []}), encoding="utf-8")
        self.assertEqual(self.run_cns("cns-commit", "--out", str(self.out)), (0, "\n"))

    def test_copy_that_cannot_be_read_gives_an_empty_line_and_the_refresh_says_why(self):
        """今の写しが読めない時：cns-commit は空行（取り直しに進ませる）。取り直しが理由を注釈に出して失敗にする。"""
        write_src(self.data, self.ten())
        self.out.parent.mkdir(parents=True)
        self.out.write_text("{broken", encoding="utf-8")
        self.assertEqual(self.run_cns("cns-commit", "--out", str(self.out)), (0, "\n"))
        code, said = self.run_cns("cns", str(self.data), "--commit", A, "--committed", WHEN_A, "--out", str(self.out))
        self.assertEqual(code, 1)
        line, = said.splitlines()
        self.assertTrue(line.startswith("::error title=nk-update cns::"), line)
        self.assertEqual(self.out.read_text(encoding="utf-8"), "{broken")

    def test_broken_source_is_an_error_annotation_and_exit_1(self):
        write_src(self.data, self.ten())
        self.run_cns("cns", str(self.data), "--commit", A, "--committed", WHEN_A, "--out", str(self.out))
        text = self.out.read_text(encoding="utf-8")
        (self.data / "test.ja.json").write_text("{broken", encoding="utf-8")
        code, said = self.run_cns("cns", str(self.data), "--commit", B40, "--committed", WHEN_B, "--out", str(self.out))
        self.assertEqual(code, 1)
        line, = said.splitlines()
        self.assertTrue(line.startswith("::error title=nk-update cns::"), line)
        self.assertIn("今の写しは変えていない", line)
        self.assertEqual(self.out.read_text(encoding="utf-8"), text)
        self.assertEqual(self.run_cns("cns-commit", "--out", str(self.out)), (0, A + "\n"))


class TestSignsCommand(unittest.TestCase):
    """コマンド python -m nk.update signs：status.json の signs_errors を見て、signs2.json を作れなかった理由を知らせる。"""

    def run_signs(self, text):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "status.json"
            path.write_text(text, encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = U.main(["signs", "--status", str(path)])
        return code, out.getvalue().splitlines()

    def test_notice_error_and_unreadable(self):
        for ok in ({"signs_errors": []}, {}):
            self.assertEqual(self.run_signs(json.dumps(ok)), (0, ["::notice title=nk-update signs::出来事との突き合わせは作り直した"]))
        code, lines = self.run_signs(json.dumps({"signs_errors": ["missing.json を読めない"]}))
        self.assertEqual((code, len(lines)), (1, 1))
        self.assertTrue(lines[0].startswith("::error title=nk-update signs::") and "missing.json を読めない" in lines[0], lines)
        self.assertEqual(self.run_signs("{")[0], 1)


class TestRunUnknown(unittest.TestCase):
    """コマンド python -m nk.update unknown：組み立ての後の status.json の unknown_keys を見て、表に無い鍵を知らせる。"""

    def run_unknown(self, status):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "status.json"
            if status is not None:
                path.write_text(status if isinstance(status, str) else json.dumps(status, ensure_ascii=False),
                                encoding="utf-8")
            said = io.StringIO()
            with contextlib.redirect_stdout(said), contextlib.redirect_stderr(io.StringIO()):
                code = U.main(["unknown", "--status", str(path)])
            return code, said.getvalue().splitlines()

    def test_no_unknown_keys_is_a_notice(self):
        for status in ({"events": 174, "unknown_keys": {"missiles": {}, "sites": {}}}, {"events": 174}):
            self.assertEqual(self.run_unknown(status), (0, ["::notice title=nk-update unknown key::表に無い鍵は無い"]))

    def test_each_key_is_an_error_and_exit_1(self):
        code, lines = self.run_unknown({"unknown_keys": {"missiles": {"zz-new": 2}, "sites": {"zz-site": 1}}})
        self.assertEqual(code, 1)
        self.assertEqual(lines, [
            "::error title=nk-update unknown key::弾種の鍵 zz-new が表に無い：2 発が弾種不明で載っている（nk/specs.json に足す）",
            "::error title=nk-update unknown key::地点の鍵 zz-site が表に無い：1 発が発射地なしで載っている"
            "（nk/sites.json・nksite/geo/sites.json に足す）"])

    def test_many_keys_are_cut_with_a_count(self):
        code, lines = self.run_unknown({"unknown_keys": {"missiles": {f"zz-{i:02d}": 1 for i in range(11)}, "sites": {}}})
        self.assertEqual(code, 1)
        self.assertEqual(len(lines), 9)                                # 注釈は 1 段に 10 本までしか出ない
        self.assertIn("zz-07", lines[7])
        self.assertTrue(lines[8].startswith("::error title=nk-update unknown key::ほかに 3 個"), lines[8])

    def test_status_that_cannot_be_read_is_an_error(self):
        for status in (None, "{broken"):
            code, lines = self.run_unknown(status)
            self.assertEqual(code, 1)
            self.assertTrue(len(lines) == 1 and lines[0].startswith("::error title=nk-update unknown key::"), lines)


class TestNotice(unittest.TestCase):
    """写しの置き場（nk/source/）に、出典と利用条件の文書がある。"""

    SRC = Path(__file__).resolve().parents[1] / "nk" / "source"

    def test_notice_names_the_sources_and_the_license(self):
        text = (self.SRC / "NOTICE.md").read_text(encoding="utf-8")
        for word in ("CNS North Korea Missile Test Database", "James Martin Center for Nonproliferation Studies",
                     "https://www.nti.org/analysis/articles/cns-north-korea-missile-test-database/",
                     "https://github.com/nagix/nk-missile-tests", "Apache License 2.0", "LICENSE.nk-missile-tests.txt",
                     "写した欄", "変えた所", "説明の文"):
            self.assertIn(word, text)
        self.assertNotIn("@", text)                                    # 連絡先を書かない

    def test_license_text_is_kept(self):
        text = (self.SRC / "LICENSE.nk-missile-tests.txt").read_text(encoding="utf-8")
        self.assertIn("Apache License", text.splitlines()[0])
        self.assertIn("Version 2.0, January 2004", text)
        self.assertIn("END OF TERMS AND CONDITIONS", text)
        self.assertGreater(len(text), 10000)                           # 全文


if __name__ == "__main__":
    unittest.main()
