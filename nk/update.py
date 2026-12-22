"""北朝鮮の発射記録の写し（nk/source/）を新しくする。定期の取り込み（.github/workflows/nk-update.yml）が回す。

    python -m nk.update mod        防衛省の一覧を読み、まだ無い発表だけを取って nk/source/releases.jsonl に足す

防衛省の発表（mod）
- 読みに行くのは、防衛省「北朝鮮のミサイル等関連情報」の一覧（https://www.mod.go.jp/j/surround/northKorea/index.html。
  1 月 1〜14 日（日本時間）は前年の一覧 <前年>.html も）と、そこに載っている発表のページ
  （https://www.mod.go.jp/j/press/news/<年>/<月>/<日><英字>.html・pdf）だけ。国立国会図書館の保存先（WARP）は
  取らない（所有者の決定、2026-12-16）。
- 取得は nk.probe_fetch.fetch（collectors.polite 経由）。robots.txt を確かめ、同じ名乗りで、要求と要求の間は 5 秒あける。
  robots.txt で拒まれた・確かめられなかった・ボット対策のページが返った時は、その回は 1 行も足さずに止まる（回り込まない）。
- 一覧は 1 回の実行で 1 回だけ読む。発表は、取り済みの URL に無いものだけを、発射の日・版の古い順に、1 回の実行で
  LIMIT 本まで取る。残りは次の回。同じ URL は、中身が変わっていても 2 度足さない（防衛省のページは取るたびに
  計測スクリプトの値が変わり、同じページでも sha256 が変わる）。
- 足す行の鍵は今ある行と同じ：url・fetched_utc・sha256・format・event_date・published_jst・label・html（pdf は text）。
  今ある行は書き換えない・消さない。
- 一覧が読めない（200 以外・通信の失敗）、200 で返ったが発表を 1 本も拾えない（その年の取り済みの発表がある、または
  発表のページへのリンクはある）時は IndexUnreadable。発表 1 本が取れない時は飛ばして続け、次の回に取り直す。
- pdf の発表は、今ある 9 行と同じ取り出し方（pdf_to_text）で本文を取る。pdftotext が無ければ取らずに飛ばす。
標準ライブラリだけで動く（pdf の本文の取り出しだけ、poppler の pdftotext を呼ぶ）。
"""
from __future__ import annotations

import argparse
import collections
import datetime
import hashlib
import http.client
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path
from urllib.parse import urlsplit

from collectors import polite
from nk import mod_collect as C
from nk.mod_parse import parse_release
from nk.probe_fetch import SLEEP_SECONDS, fetch

ROOT = Path(__file__).resolve().parents[1]
RELEASES = ROOT / "nk" / "source" / "releases.jsonl"
LISTS = "https://www.mod.go.jp/j/surround/northKorea/"
INDEX = LISTS + "index.html"
LIMIT = 12                      # 1 回の実行で取る発表の数の上限
JST = datetime.timezone(datetime.timedelta(hours=9))
MARK = "北朝鮮"                 # 発表の本文に必ずある語（2026-12-22 に、取り済みの 218 本すべてにあることを確かめた）
NOTE_MAX = 1500                 # 注釈 1 行の長さの上限
_YEAR_PAGE = re.compile(r"/(\d{4})\.html$")
_NEWS_YEAR = re.compile(r"^/j/press/news/(\d{4})/")


class IndexUnreadable(RuntimeError):
    """一覧のページが読めない、または読めたが発表を拾えない（ページの作りが変わった）。"""


# ------------------------------------------------------------------ 防衛省の発表
def is_release_url(url: str) -> bool:
    """防衛省のサイトの発表のページ（https://www.mod.go.jp/j/press/news/<年>/<月>/<日><英字>.html・pdf）か。"""
    p = urlsplit(url)
    return p.scheme == "https" and p.netloc == C.RELEASE_HOST and bool(C.RELEASE_PATH.match(p.path))


def same_page(asked: str, answered: str) -> bool:
    """応答が、頼んだページのものか（リダイレクトで別のページへ送られていないか）。"""
    a, b = urlsplit(asked), urlsplit(answered)
    return (a.netloc, a.path) == (b.netloc, b.path)


def index_urls(today: datetime.date) -> list[str]:
    """読む一覧。today（日本時間）が 1 月 1〜14 日なら、前年の一覧も後ろに足す
    （年が明けると index.html は新しい年の一覧になり、前年 12 月末の発射の続報は前年の一覧にだけ載る）。"""
    urls = [INDEX]
    if today.month == 1 and today.day <= 14:
        urls.append(f"{LISTS}{today.year - 1}.html")
    return urls


def new_releases(listed: list[dict], have: set[str]) -> list[dict]:
    """一覧に載っている発表（nk.mod_collect.list_releases の結果）のうち、これから取るもの。
    保存先（archive）でなく、防衛省のサイトの発表のページで、取り済みの URL（have）に無いもの。
    発射の日、次に版（ページの名前）の古い順。"""
    out = [r for r in listed if not r.get("archive") and is_release_url(r["url"]) and r["url"] not in have]
    return sorted(out, key=lambda r: (r["event_date"], C.edition_order(r["url"])))


def read_rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def append_rows(path: Path, rows: list[dict]) -> None:
    """行を releases.jsonl の終わりに足す。今ある行には触れない。"""
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    head = ""
    if path.exists() and path.stat().st_size:
        with path.open("rb") as f:
            f.seek(-1, 2)
            head = "" if f.read(1) == b"\n" else "\n"
    with path.open("a", encoding="utf-8", newline="\n") as f:
        f.write(head + "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))


def pdf_to_text(body: bytes) -> str:
    """PDF の本文。今ある pdf の 9 行と同じ取り出し方（poppler の pdftotext -layout -enc UTF-8）。
    2026-12-22 に、取ったままの PDF 9 本から今の 9 行の本文をそのまま作り直せることを確かめた（poppler 24.02.0）。"""
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "release.pdf"
        p.write_bytes(body)
        out = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", str(p), "-"],
                             capture_output=True, check=True, timeout=120).stdout
    return out.decode("utf-8", errors="replace")


def _row_year(row: dict) -> str:
    """取り済みの行の年（発射の日の年。無ければページの置き場の年）。"""
    if row.get("event_date"):
        return row["event_date"][:4]
    m = _NEWS_YEAR.match(urlsplit(row["url"]).path)
    return m.group(1) if m else ""


def fetch_mod(path: Path, today: datetime.date, getter=None, sleep=time.sleep, now=None, limit: int = LIMIT,
              pdf=None) -> dict:
    """防衛省の一覧を読み、まだ無い発表だけを取って path（releases.jsonl）に足す。

    返す辞書：{"listed": 一覧に載っている発表の数, "added": [足した URL], "skipped": [{"url", "why"}]（取れずに
    飛ばした発表。次の回に取り直す）, "left": 上限で取らなかった数, "unread": [一覧にあるが見出しの形が読めず
    拾えなかった発表のリンク（取り済みは除く）], "pages": [{"url", "status", "listed"}]（読んだ一覧）}。
    today は日本時間の今日。getter・sleep・now は試験用の差し替え。pdf は PDF の本文を取り出す関数
    （None なら pdftotext があれば pdf_to_text、False なら PDF を取らない）。
    polite.SourceBlocked（robots.txt・ボット対策のページ）と IndexUnreadable の時は 1 行も足さない。
    """
    now = now or (lambda: datetime.datetime.now(datetime.timezone.utc))
    stored = read_rows(path)
    have = {r["url"] for r in stored}
    per_year = collections.Counter(_row_year(r) for r in stored if is_release_url(r["url"]))
    asked = 0

    def get(url: str) -> polite.Response:
        nonlocal asked
        if asked:
            sleep(SLEEP_SECONDS)
        asked += 1
        return fetch(url, getter)

    listed, seen, pages, unread = [], set(), [], []
    for url in index_urls(today):
        m = _YEAR_PAGE.search(url)
        year = m.group(1) if m else f"{today.year:04d}"
        try:
            resp = get(url)
        except polite.SourceBlocked:
            raise
        except (OSError, http.client.HTTPException) as e:
            raise IndexUnreadable(f"{url}: 読めない（{type(e).__name__}: {e}）") from e
        if url != INDEX and resp.status in (404, 410):
            # 年が明けても index.html が前年の一覧のままの間は、前年の一覧のページはまだ無い
            pages.append({"url": url, "status": resp.status, "listed": 0})
            continue
        if resp.status != 200:
            raise IndexUnreadable(f"{url}: HTTP {resp.status}")
        html = resp.body.decode("utf-8", errors="replace")
        found = C.list_releases(html, url)
        picked = {r["url"] for r in found}
        odd = [u for u in C.release_links(html, url) if u not in picked and u not in have]
        if not found and odd:
            raise IndexUnreadable(f"{url}: 発表のページへのリンクが {len(odd)} 本あるのに、見出しの形で 1 本も拾えない"
                                  f"（{odd[0]} など。ページの作りが変わった）")
        if not found and per_year[year]:
            raise IndexUnreadable(f"{url}: 200 で返ったが発表を 1 本も拾えない（取り済みの {year} 年の発表が "
                                  f"{per_year[year]} 本ある。ページの作りが変わった）")
        pages.append({"url": url, "status": 200, "listed": len(found)})
        for r in found:
            if r["url"] not in seen:
                seen.add(r["url"])
                listed.append(r)
        unread += [u for u in odd if u not in unread]

    if pdf is None:
        extract = pdf_to_text if shutil.which("pdftotext") else None
    else:
        extract = pdf or None
    todo = new_releases(listed, have)
    rows, added, skipped = [], [], []
    tried = 0
    for rel in todo:
        url = rel["url"]
        if tried >= limit:
            break
        if rel["format"] == "pdf" and extract is None:
            skipped.append({"url": url, "why": "pdf（pdftotext が無い）"})
            continue
        tried += 1
        try:
            resp = get(url)
        except polite.SourceBlocked:
            raise
        except (OSError, http.client.HTTPException) as e:
            skipped.append({"url": url, "why": f"取れなかった（{type(e).__name__}）"})
            continue
        if resp.status != 200:
            skipped.append({"url": url, "why": f"HTTP {resp.status}"})
            if resp.status == 429:
                break       # 取りすぎと言われたら、この回は残りを取りに行かない
            continue
        if not same_page(url, resp.url):
            skipped.append({"url": url, "why": f"別のページへ送られた（{resp.url}）"})
            continue
        rec = {"url": url, "fetched_utc": now().astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
               "sha256": hashlib.sha256(resp.body).hexdigest(), "format": rel["format"],
               "event_date": rel["event_date"], "published_jst": rel["published_jst"], "label": rel["label"]}
        if rel["format"] == "pdf":
            try:
                text = extract(resp.body)
            except (OSError, subprocess.SubprocessError, ValueError) as e:
                skipped.append({"url": url, "why": f"pdf（本文を取り出せない：{type(e).__name__}）"})
                continue
            if MARK not in text:
                skipped.append({"url": url, "why": "pdf（発表の本文でない）"})
                continue
            rec["text"] = text
        else:
            html = resp.body.decode("utf-8", errors="replace")
            # 200 で返っても発表でないページ（工事中の案内など）を、その URL の発表として残さない
            if MARK not in parse_release(html, url)["text"]:
                skipped.append({"url": url, "why": "発表の本文でない"})
                continue
            rec["html"] = html
        rows.append(rec)
        added.append(url)
    append_rows(path, rows)
    return {"listed": len(listed), "added": added, "skipped": skipped,
            "left": len(todo) - len(added) - len(skipped), "unread": unread, "pages": pages}


# ------------------------------------------------------------------ コマンド
def note(kind: str, title: str, msg: str) -> None:
    """GitHub Actions の注釈を 1 行で出す（Actions のログ本文は外から読めないので、結果も失敗の理由も注釈に出す）。"""
    text = " ".join(str(msg).split())[:NOTE_MAX].replace("%", "%25")
    print(f"::{kind} title={title}::{text}", flush=True)


def run_mod(path: Path = RELEASES, today: datetime.date | None = None, getter=None, sleep=time.sleep, now=None,
            limit: int = LIMIT) -> int:
    """fetch_mod を回して結果を注釈に出す。終了コードを返す（例外は ::error を出して 1）。"""
    today = today or datetime.datetime.now(JST).date()
    try:
        got = fetch_mod(path, today, getter, sleep, now, limit)
    except polite.SourceBlocked as e:
        note("error", "nk-update blocked", f"{e}（robots.txt かボット対策のページ。回り込まずに止める。1 行も足していない）")
        return 1
    except IndexUnreadable as e:
        note("error", "nk-update index", f"{e}（1 行も足していない）")
        return 1
    except Exception as e:  # noqa: BLE001 - 理由を注釈に出してから失敗にする
        traceback.print_exc()
        note("error", "nk-update", f"防衛省の発表の取り込みが止まった：{type(e).__name__}: {e}")
        return 1
    read = [p for p in got["pages"] if p["status"] == 200]
    absent = [p for p in got["pages"] if p["status"] != 200]
    n_new = len(got["added"]) + len(got["skipped"]) + got["left"]
    msg = (f"一覧 {len(read)} 枚・載っている発表 {got['listed']} 本・新しい発表 {n_new} 本"
           f"（足した {len(got['added'])}・飛ばした {len(got['skipped'])}・残り {got['left']}）")
    for p in absent:
        msg += f"・{p['url'].rsplit('/', 1)[1]} はまだ無い（HTTP {p['status']}）"
    note("notice", "nk-update", msg)
    for s in got["skipped"]:
        note("warning", "nk-update skipped", f"{s['url']}: {s['why']}（次の回に取り直す）")
    if got["unread"]:
        note("warning", "nk-update unread", f"一覧に、見出しの形が読めない発表のリンクが {len(got['unread'])} 本ある"
                                            f"（取っていない。nk/mod_collect.py の見出しの形を直す）: "
                                            + " ".join(got["unread"][:5]))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m nk.update", description="北朝鮮の発射記録の写し（nk/source/）を新しくする")
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("mod", help="防衛省の一覧を読み、まだ無い発表だけを取って releases.jsonl に足す")
    m.add_argument("--limit", type=int, default=LIMIT, help=f"1 回に取る発表の数の上限（既定 {LIMIT}）")
    a = ap.parse_args(argv)
    if a.cmd == "mod":
        return run_mod(limit=a.limit)
    return 2


if __name__ == "__main__":
    sys.exit(main())
