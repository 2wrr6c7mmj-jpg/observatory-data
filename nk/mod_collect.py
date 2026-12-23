"""防衛省・内閣官房の発表「北朝鮮のミサイル等関連情報」を集め、回ごとにまとめる。

    list_releases(index_html, base) -> [発表の辞書]（年別の一覧の見出しの日付・版・発表時刻）
    list_release_urls(index_html, base) -> [url]
    release_links(index_html, base) -> [url]（見出しの形によらない、発表のページへのリンク）
    merge_editions(parsed) -> [回の辞書]（各回の "rows" に発の行）
    append_release(path, url, body, fetched_utc) -> bool

- 回は日本時間の 1 日に 1 つ（id は YYYY-MM-DD-a。1 発目の発射の日）。続報だけが翌日に出た発射も、本文が書く発射の
  日（_event_day）で 1 つの回にまとめる。同じ日の別の時間帯の発射（初報・続報・N発目が
  別々に出る）も同じ回の別の発になる。
- 版の順は、同じ日のページの名前の末尾の英字（b < c < d …）。同じ発（同じ分の時刻）を後の版が
  書いていれば、後の版の値を採る。時刻の無い発は、詳細のある最後の版の分だけを採る。
- 発の番号（seq）は時刻の順に付け直す。出典（sources）は、その発を書いた版をすべて並べる。
- 発数：どの詳細の版も発数を数で書いていれば、数えた発の数。1 つでも数で無ければ null とし、
  min_shots は数えた発の数と各版の min_shots の大きい方。
標準ライブラリだけで動く。
"""
from __future__ import annotations

import hashlib
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit

from nk.mod_parse import TITLE

ORG = "防衛省・内閣官房"
_PAGE = re.compile(r"/j/press/news/(\d{4})/(\d{2})/(\d{2})([a-z]+)\.html$")
# 発表のページの置き場（防衛省のサイトの /j/press/news/<年>/<月>/<日><英字>.html・pdf）
RELEASE_HOST = "www.mod.go.jp"
RELEASE_PATH = re.compile(r"^/j/press/news/\d{4}/\d{2}/\d{2}[a-z]+\.(?:html|pdf)$")


class _Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, str]] = []
        self._href: str | None = None
        self._text: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href = dict(attrs).get("href")
            self._text = []

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            self.links.append((self._href, "".join(self._text).strip()))
            self._href = None


_FW = str.maketrans("０１２３４５６７８９", "0123456789")
# 見出し「お知らせ（速報）｜令和8年12月10日（木）16:08」。括弧の無いもの、括弧が続くもの（（続報）（２発目））も同じ形
_NOTICE = re.compile(r"^お知らせ((?:（[^（）]+）)*)\s*[｜|]\s*(令和|平成)(元|\d+)年(\d+)月(\d+)日（.）\s*(\d{1,2}):(\d{2})")
_BRACKET = re.compile(r"（([^（）]+)）")
_ERA = {"令和": 2018, "平成": 1988}


def _era_year(era: str, n: str) -> int:
    return _ERA[era] + (1 if n == "元" else int(n))


def _label(brackets: str) -> str:
    """見出しの括弧の中身。括弧が続くときは、2 つ目からを括弧のまま後ろに付ける（続報（2発目））。無ければ「お知らせ」。"""
    parts = _BRACKET.findall(brackets)
    if not parts:
        return "お知らせ"
    return parts[0] + "".join(f"（{x}）" for x in parts[1:])


class _YearPage(HTMLParser):
    """年別の一覧（/j/surround/northKorea/<年>.html と index.html）。h1・h2 で年、h2 で月、h3 で日。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.year = self.month = self.day = None
        self.rows: list[dict] = []
        self._tag = None
        self._text: list[str] = []
        self._href = None

    def handle_starttag(self, tag, attrs):
        if tag in ("h1", "h2", "h3"):
            self._tag, self._text = tag, []
        elif tag == "section":
            # 2026 年の一覧（index.html）は、日ごとのタブの区切りの class に y<年>_<月><日> を持つ
            t = re.search(r"\by(\d{4})_(\d{2})(\d{2})\b", dict(attrs).get("class") or "")
            if t:
                self.year, self.month, self.day = int(t.group(1)), int(t.group(2)), int(t.group(3))
        elif tag == "a":
            self._href, self._text = dict(attrs).get("href"), []

    def handle_data(self, data):
        if self._tag or self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        text = "".join(self._text).strip().translate(_FW)
        if tag == self._tag:
            self._tag = None
            y = re.search(r"(令和|平成)(元|\d+)", text)
            if tag in ("h1", "h2") and y and "年" in text:
                self.year, self.month, self.day = _era_year(*y.groups()), None, None
            m = re.fullmatch(r"(\d{1,2})月", text)
            if tag in ("h2", "h3") and m:
                self.month, self.day = int(m.group(1)), None
            d = re.fullmatch(r"(\d{1,2})日", text)
            if tag == "h3" and d:
                self.day = int(d.group(1))
        elif tag == "a" and self._href is not None:
            n = _NOTICE.search(text)
            if n and self.year and self.month and self.day:
                self.rows.append({"href": self._href, "label": _label(n.group(1)),
                                  "event_date": f"{self.year:04d}-{self.month:02d}-{self.day:02d}",
                                  "published_jst": f"{_era_year(n.group(2), n.group(3)):04d}-{int(n.group(4)):02d}-"
                                                   f"{int(n.group(5)):02d}T{int(n.group(6)):02d}:{n.group(7)}"})
            self._href = None


def page_url(base: str, href: str) -> str:
    """リンク先のページの URL。# と ? から後ろは落とす（同じページを別の発表と数えない）。"""
    p = urlsplit(urljoin(base, href))
    return urlunsplit((p.scheme, p.netloc, p.path, "", ""))


def list_releases(index_html: str, base: str) -> list[dict]:
    """年別の一覧から発表を拾う。返す要素：{"url", "label"（速報・続報など、原文）, "event_date"（発射の日、
    見出しの日付）, "published_jst"（発表の日時 YYYY-MM-DDTHH:MM）, "format"（html・pdf）, "archive"（国会図書館の
    保存先なら True）}。記者会見などお知らせでないリンクは拾わない。出た順に、URL の重複なく返す。"""
    p = _YearPage()
    p.feed(index_html)
    out, seen = [], set()
    for r in p.rows:
        url = page_url(base, r.pop("href"))
        if url in seen:
            continue
        seen.add(url)
        path = urlsplit(url).path
        r.update({"url": url, "format": "pdf" if path.lower().endswith(".pdf") else "html",
                  "archive": urlsplit(url).netloc == "warp.da.ndl.go.jp"})
        out.append(r)
    return out


def list_release_urls(index_html: str, base: str) -> list[str]:
    """一覧のページから発表の URL を、出た順に重複なく返す。年別の一覧の形（見出しの日付と「お知らせ（…）｜日時」）
    で拾えればそれを、拾えなければ題に「北朝鮮のミサイル等関連情報」を含むリンクを返す。"""
    found = [r["url"] for r in list_releases(index_html, base)]
    if found:
        return found
    p = _Links()
    p.feed(index_html)
    out: list[str] = []
    for href, text in p.links:
        if not href or TITLE not in text:
            continue
        url = urljoin(base, href)
        if _PAGE.search(urlsplit(url).path) and url not in out:
            out.append(url)
    return out


def release_links(index_html: str, base: str) -> list[str]:
    """一覧のページにある発表のページ（防衛省のサイトの /j/press/news/<年>/<月>/<日><英字>.html・pdf）へのリンクを、
    見出しの形によらず、出た順に重複なく返す。list_releases が見出しの形で拾えなかった発表を見つけるのに使う。"""
    p = _Links()
    p.feed(index_html)
    out: list[str] = []
    for href, _ in p.links:
        if not href:
            continue
        url = page_url(base, href)
        parts = urlsplit(url)
        if (parts.scheme == "https" and parts.netloc == RELEASE_HOST and RELEASE_PATH.match(parts.path)
                and url not in out):
            out.append(url)
    return out


def edition_order(url: str) -> tuple:
    """同じ日のページの順（名前の末尾の英字）。読めなければ最後に回す。"""
    m = _PAGE.search(urlsplit(url).path)
    if not m:
        return ("9999", "99", "99", "zzzz", url)
    return (m.group(1), m.group(2), m.group(3), m.group(4).rjust(4, " "), url)


def _next_day(day: str) -> str:
    import datetime
    return (datetime.date.fromisoformat(day) + datetime.timedelta(days=1)).isoformat()


def _event_day(r: dict) -> str | None:
    """発表が属する回の日。本文が日付か「昨日」で発射の日を書いていて、一覧の見出しの日がその 1〜2 日後なら本文の日
    （見出しが公表の日になっている）。ほかは一覧の見出しの日、本文の日、公表の日の順。"""
    import datetime
    listed = r.get("event_date")
    said = r.get("launch_day") if r.get("day_from") == "text" else None
    if said and listed:
        late = (datetime.date.fromisoformat(listed) - datetime.date.fromisoformat(said)).days
        return said if 0 < late <= 2 else listed
    return listed or said or r.get("date")


def merge_editions(parsed: list[dict]) -> list[dict]:
    """parse_release の結果（各要素に "url" を足したもの）を、回ごとにまとめる。

    返す回の辞書は nk.schema.validate_event の欄に "rows"（発の行の一覧、validate_launch の欄）と
    "said_kind"（発表の種別の言い方）を足したもの。
    同じ URL が 2 度あれば 1 度だけ使う。
    """
    seen: set[str] = set()
    by_day: dict[str, list[dict]] = {}
    # まずページの名前の順（日付の道とその日の英字）に並べる。発表の時刻の載らない版のある日は、この順のまま
    for r in sorted(parsed, key=lambda r: edition_order(r["url"])):
        day = _event_day(r)
        if r["url"] in seen or not day:
            continue
        seen.add(r["url"])
        by_day.setdefault(day, []).append(r)

    events = []
    for day in sorted(by_day):
        # ページの英字は発表の順に付かないことがある（2026-04-08 は b が続報、c が初報）。その日の版の時刻が全部あれば、時刻の順
        eds = by_day[day]
        if all(ed.get("published_jst") for ed in eds):
            eds = sorted(eds, key=lambda ed: ed["published_jst"])
        eid = f"{day}-a"
        timed: dict[tuple[str, str, int], tuple[dict, list[dict]]] = {}
        untimed: list[tuple[dict, dict]] = []
        for ed in eds:
            if not ed["launches"]:
                continue
            untimed_here = []
            same: dict[tuple[str, str], int] = {}
            for row in ed["launches"]:
                t = row["time_jst"]["v"]
                # 発の日は本文が書く発射の日。書かれていない発と、この回の日（か翌日）でない発は、回の日にする
                if row["seq"] in ed.get("undated", ()) or row["date"] not in (day, _next_day(day)):
                    row = dict(row, date=day)
                src = {"org": ORG, "url": ed["url"], "edition": ed["edition"]}
                if t:
                    # 1 つの版が同じ分の発を 2 つ書いていれば、別の発（何番目かで後の版と組む）
                    n = same[(row["date"], t)] = same.get((row["date"], t), 0) + 1
                    k = (row["date"], t, n)
                    prev = timed.get(k)
                    timed[k] = (row, (prev[1] if prev else []) + [src])
                else:
                    untimed_here.append((row, src))
            if untimed_here:
                untimed = untimed_here
        ordered = [timed[t] for t in sorted(timed)] + [(row, [src]) for row, src in untimed]

        rows = []
        for i, (row, srcs) in enumerate(ordered, start=1):
            r = json.loads(json.dumps(row))
            r.update({"id": f"{eid}-{i}", "event": eid, "seq": i, "sources": srcs})
            rows.append({k: r[k] for k in _ROW_ORDER})

        # 同じ日の別々の発射は、初報（か N発目）から始まる別の系列の版になる。発数は系列ごとの発数の和
        series: list[list[dict]] = []
        for ed in eds:
            starts_new = ed["edition"] in ("初報",) or ed["edition"].endswith("発目")
            if not series or (starts_new and any(x["launches"] or x["shots"] is not None for x in series[-1])):
                series.append([])
            series[-1].append(ed)
        n = len(rows)
        numeric, total, total_min = True, 0, 0
        for se in series:
            stated = [x["shots"] for x in se if x["shots"] is not None]
            mins = [x["min_shots"] or 0 for x in se]
            per: dict[str, int] = {}
            for x in se:
                here: dict[str, int] = {}
                for i, r in enumerate(x["launches"]):
                    k = r["time_jst"]["v"] or f"_{i}"
                    here[k] = here.get(k, 0) + 1
                for k, v in here.items():
                    per[k] = max(per.get(k, 0), v)
            counted = sum(per.values())
            if stated:
                # 系列の中では後の版の発数を採る（続報で発数が直ることがある）
                total += stated[-1]
            else:
                numeric = False
            total_min += max(mins + [counted, 0])
        shots = max(total, n) if numeric and total else None
        min_shots = shots if shots is not None else max(total_min, n, 1)
        said = [ed["said_kind"] for ed in reversed(eds) if ed.get("said_kind")]
        texts = []
        for ed in eds:
            if ed["shots_text"] and ed["shots_text"] not in texts:
                texts.append(ed["shots_text"])
        events.append({
            "id": eid, "date": day, "shots": shots, "min_shots": min_shots, "mod_shots": shots,
            "shots_text": "・".join(texts) or None,
            "cns_shots": None,      # CNS の記録と組んだ後に nk.build が入れる
            "launches": [r["id"] for r in rows],
            "editions": [{"url": ed["url"], "edition": ed["edition"], "published_jst": ed.get("published_jst")}
                         for ed in eds],
            "rows": rows,
            # 発表の種別の言い方（CNS の発で行を作る時に合わせる）。言い切った版があればそれ、無ければ最後の版
            "said_kind": next((k for k in said if k["kind_certain"]), said[0] if said else None),
        })
    return events


_ROW_ORDER = ("id", "event", "seq", "date", "time_jst", "time_text", "kind", "kind_certain", "kind_text",
              "missile", "site", "bearing_deg", "direction_text", "apogee_km", "range_km", "impact",
              "irregular", "outcome", "sources")


def append_release(path: Path, url: str, body: bytes, fetched_utc: str) -> bool:
    """取った発表の本文を releases.jsonl に 1 行足す。同じ URL・同じ中身がもうあれば足さない。"""
    sha = hashlib.sha256(body).hexdigest()
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            if rec["url"] == url and rec["sha256"] == sha:
                return False
    path.parent.mkdir(parents=True, exist_ok=True)
    rec = {"url": url, "fetched_utc": fetched_utc, "sha256": sha, "html": body.decode("utf-8", errors="replace")}
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return True
