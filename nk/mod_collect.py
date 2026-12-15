"""防衛省・内閣官房の発表「北朝鮮のミサイル等関連情報」を集め、回ごとにまとめる。

    list_release_urls(index_html, base) -> [url]
    merge_editions(parsed) -> [回の辞書]（各回の "rows" に発の行）
    append_release(path, url, body, fetched_utc) -> bool

- 回は日本時間の 1 日に 1 つ（id は YYYY-MM-DD-a）。同じ日の別の時間帯の発射（初報・続報・N発目が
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
from urllib.parse import urljoin, urlsplit

from nk.mod_parse import TITLE

ORG = "防衛省・内閣官房"
_PAGE = re.compile(r"/j/press/news/(\d{4})/(\d{2})/(\d{2})([a-z]+)\.html$")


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


def list_release_urls(index_html: str, base: str) -> list[str]:
    """一覧のページから、題に「北朝鮮のミサイル等関連情報」を含む発表の URL を、出た順に重複なく返す。"""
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


def edition_order(url: str) -> tuple:
    """同じ日のページの順（名前の末尾の英字）。読めなければ最後に回す。"""
    m = _PAGE.search(urlsplit(url).path)
    if not m:
        return ("9999", "99", "99", "zzzz", url)
    return (m.group(1), m.group(2), m.group(3), m.group(4).rjust(4, " "), url)


def merge_editions(parsed: list[dict]) -> list[dict]:
    """parse_release の結果（各要素に "url" を足したもの）を、回ごとにまとめる。

    返す回の辞書は nk.schema.validate_event の欄に "rows"（発の行の一覧、validate_launch の欄）を足したもの。
    同じ URL が 2 度あれば 1 度だけ使う。
    """
    seen: set[str] = set()
    by_day: dict[str, list[dict]] = {}
    for r in sorted(parsed, key=lambda r: edition_order(r["url"])):
        if r["url"] in seen or not r.get("date"):
            continue
        seen.add(r["url"])
        by_day.setdefault(r["date"], []).append(r)

    events = []
    for day in sorted(by_day):
        eds = by_day[day]
        eid = f"{day}-a"
        timed: dict[str, tuple[dict, list[dict]]] = {}
        untimed: list[tuple[dict, dict]] = []
        for ed in eds:
            if not ed["launches"]:
                continue
            untimed_here = []
            for row in ed["launches"]:
                t = row["time_jst"]["v"]
                src = {"org": ORG, "url": ed["url"], "edition": ed["edition"]}
                if t:
                    prev = timed.get(t)
                    timed[t] = (row, (prev[1] if prev else []) + [src])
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

        detail = [ed for ed in eds if ed["launches"] or ed["shots"] is not None]
        n = len(rows)
        if detail and all(ed["shots"] is not None for ed in detail) and n:
            shots = n
        else:
            shots = None
        min_shots = max([n, 1] + [ed["min_shots"] or 0 for ed in eds])
        if shots is not None:
            min_shots = shots
        texts = []
        for ed in eds:
            if ed["shots_text"] and ed["shots_text"] not in texts:
                texts.append(ed["shots_text"])
        events.append({
            "id": eid, "date": day, "shots": shots, "min_shots": min_shots,
            "shots_text": "・".join(texts) or None,
            "launches": [r["id"] for r in rows],
            "editions": [{"url": ed["url"], "edition": ed["edition"], "published_jst": None} for ed in eds],
            "rows": rows,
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
