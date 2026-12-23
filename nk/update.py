"""北朝鮮の発射記録の写し（nk/source/）を新しくする。定期の取り込み（.github/workflows/nk-update.yml）が回す。

    python -m nk.update mod        防衛省の一覧を読み、まだ無い発表だけを取って nk/source/releases.jsonl に足す
    python -m nk.update cns <data の場所> --commit <コミット> --committed <日時>
                                   nk-missile-tests の整理から nk/source/cns.json を作り直す
    python -m nk.update cns-commit 今の cns.json の元のコミットを 1 行で出す（無ければ空行）
    python -m nk.update unknown    組み立ての後の status.json を見て、表に無い鍵を知らせる（あれば終了コード 1）
    python -m nk.update signs      同じ status.json を見て、signs2.json を作れなかった理由を知らせる（あれば終了コード 1）

防衛省の発表（mod）
- 読みに行くのは、防衛省「北朝鮮のミサイル等関連情報」の一覧（https://www.mod.go.jp/j/surround/northKorea/index.html。
  1 月 1〜14 日（日本時間）は前年の一覧 <前年>.html も）と、そこに載っている発表のページ
  （https://www.mod.go.jp/j/press/news/<年>/<月>/<日><英字>.html・pdf）だけ。国立国会図書館の保存先（WARP）は
  取らない（所有者の決定、2026-12-16）。
- 取得は nk.probe_fetch.fetch（collectors.polite 経由）。robots.txt を確かめ、同じ名乗りで、要求と要求の間は 5 秒あける。
  robots.txt で拒まれた・確かめられなかった・ボット対策のページが返った時は、その回は 1 行も足さずに止まる（回り込まない）。
- 一覧は 1 回の実行で 1 回だけ読む。発表は、取り済みの URL に無いものだけを、1 回の実行で LIMIT 本まで取る。新しい
  NEWEST_FIRST 本を先に、残りは古い順（取れない古い発表がたまっても、新しい発表に届く）。残りは次の回。403・503 が
  BLOCKED_RUN 本続いたら、その回は残りを取らない。同じ URL は、中身が変わっていても 2 度足さない（防衛省のページは取るたびに
  計測スクリプトの値が変わり、同じページでも sha256 が変わる）。
- 足す行の鍵は今ある行と同じ：url・fetched_utc・sha256・format・event_date・published_jst・label・html（pdf は text）。
  今ある行は書き換えない・消さない。
- 一覧が読めない（200 以外・通信の失敗）、題が「北朝鮮のミサイル等…」でない（メンテナンスの案内など）、200 で返ったが発表を 1 本も拾えない（その年の取り済みの発表がある、または
  発表のページへのリンクはある）時は IndexUnreadable。発表 1 本が取れない時は飛ばして続け、次の回に取り直す。
- pdf の発表は、今ある 9 行と同じ取り出し方（pdf_to_text）で本文を取る。pdftotext が無ければ取らずに飛ばす。

nk-missile-tests の整理（cns）
- 発射地・方位・弾種の元。https://github.com/nagix/nk-missile-tests（Apache License 2.0）を git で取った写しの data を
  渡す。出典と利用条件は nk/source/NOTICE.md。写すのは数値と名前だけで、説明の文は写さない（nk.cns_import）。
- 行か元のコミットが今の写しと違う時だけ書く。元が壊れている（ファイルが無い・JSON でない・形が違う・発射記録が
  持てない値がある）、空、行が今の 8 割未満、値のある行が今の 8 割未満の欄がある（欄の名前や書き方が変わると、値が
  黙って消える）時は SourceBroken で、今の写しを変えない。

表に無い鍵（unknown）
- 整理に、弾種の表（nk/specs.json）・地点の表（nk/sites.json）に無い鍵が来ても、取り込みと公開は止めない
  （その発は弾種不明・発射地なしで載る。nk.build）。公開の後にこのコマンドが鍵ごとに ::error を出し、実行を失敗に
  して人に知らせる。表（nk/specs.json、または nk/sites.json と画面の nksite/geo/sites.json）に足せば、次の回で埋まる。

出来事との突き合わせ（signs）
- 材料（nk/source/signs/）の形が悪い時も、発射の記録は公開する（signs2.json は前のまま。nk.build）。公開の後に
  このコマンドが理由ごとに ::error を出し、実行を失敗にする。
標準ライブラリだけで動く（pdf の本文の取り出しだけ、poppler の pdftotext を呼ぶ）。
"""
from __future__ import annotations

import argparse
import collections
import datetime
import hashlib
import http.client
import json
import os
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
from nk import cns_import
from nk import mod_collect as C
from nk.mod_parse import parse_release
from nk.probe_fetch import SLEEP_SECONDS, fetch

ROOT = Path(__file__).resolve().parents[1]
RELEASES = ROOT / "nk" / "source" / "releases.jsonl"
CNS = ROOT / "nk" / "source" / "cns.json"
STATUS = ROOT / "docs" / "data" / "nk" / "status.json"
# 表に無い鍵の知らせ：(status.json の unknown_keys の欄, 呼び名, その発の載り方, 足す表)
UNKNOWN_TABLES = (("missiles", "弾種", "弾種不明", "nk/specs.json"),
                  ("sites", "地点", "発射地なし", "nk/sites.json・nksite/geo/sites.json"))
UNKNOWN_LINES = 8               # 鍵ごとの注釈の数の上限（GitHub は 1 つの段の注釈を 10 本までしか出さない）
KEEP_RATIO = (4, 5)             # 整理の行が今の 8 割未満に減ったら、取り先が壊れたと見て写しを変えない
LISTS = "https://www.mod.go.jp/j/surround/northKorea/"
INDEX = LISTS + "index.html"
NEWEST_FIRST = 4                # そのうち、先に取る新しい発表の数
BLOCKED_RUN = 3                 # 403・503 がこの数だけ続いたら、その回は残りを取らない
INDEX_TITLE = "北朝鮮のミサイル等"   # 一覧の題（index.html は「…関連情報」、年別は「…発射事案｜令和7（2025）年」）
LIMIT = 12                      # 1 回の実行で取る発表の数の上限
JST = datetime.timezone(datetime.timedelta(hours=9))
MARK = "北朝鮮"                 # 発表の本文に必ずある語（2026-12-22 に、取り済みの 218 本すべてにあることを確かめた）
NOTE_MAX = 1500                 # 注釈 1 行の長さの上限
_YEAR_PAGE = re.compile(r"/(\d{4})\.html$")
_HEADS = re.compile(r"<(title|h1)\b[^>]*>(.*?)</\1>", re.S | re.I)
_NEWS_YEAR = re.compile(r"^/j/press/news/(\d{4})/")


class IndexUnreadable(RuntimeError):
    """一覧のページが読めない、または読めたが発表を拾えない（ページの作りが変わった）。"""


class SourceBroken(RuntimeError):
    """nk-missile-tests の整理が壊れている・空・行が大きく減った。今の写し（cns.json）は変えない。"""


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
        if not any(INDEX_TITLE in re.sub(r"<[^>]+>", "", m.group(2)) for m in _HEADS.finditer(html)):
            raise IndexUnreadable(f"{url}: 200 で返ったが題が「{INDEX_TITLE}…」でない（一覧でないページ）")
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
    rows, skipped = [], []
    tried = blocked = 0
    head = min(NEWEST_FIRST, max(1, limit // 3), len(todo))
    for rel in todo[len(todo) - head:][::-1] + todo[:len(todo) - head]:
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
            blocked = blocked + 1 if resp.status in (403, 503) else 0
            if resp.status == 429 or blocked >= BLOCKED_RUN:
                break       # 取りすぎと言われたら、この回は残りを取りに行かない
            continue
        blocked = 0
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
    order = {r["url"]: i for i, r in enumerate(todo)}
    rows.sort(key=lambda r: order[r["url"]])          # 写しには古い順に足す
    skipped.sort(key=lambda s: order[s["url"]])
    added = [r["url"] for r in rows]
    append_rows(path, rows)
    return {"listed": len(listed), "added": added, "skipped": skipped,
            "left": len(todo) - len(added) - len(skipped), "unread": unread, "pages": pages}


# ------------------------------------------------------------------ nk-missile-tests の整理
# 値のある行の数を今の写しと比べる欄
KEPT_FIELDS = ("time_jst", "missile", "missile_name", "missile_type", "facility", "bearing_deg", "apogee_km",
               "range_km", "outcome")
_COMMIT = re.compile(r"[0-9a-f]{40}")


def refresh_cns(data_dir: Path, out: Path, commit: str | None, committed: str | None) -> bool:
    """整理（data_dir）から写し out（cns.json）を作り直す。行か元のコミットが今の写しと違えば書いて True、
    同じなら書かずに False。commit は元のコミット（40 桁）、committed はその日時（ISO 8601）。
    元が読めない・欄が欠けている・発射記録が持てない値がある・空・行か、値のある行が今の 8 割未満の時は SourceBroken で、out は変えない。"""
    if commit is not None and not (isinstance(commit, str) and _COMMIT.fullmatch(commit)):
        raise ValueError(f"commit は 40 桁の 16 進（{commit!r}）")
    if committed is not None:
        try:
            datetime.datetime.fromisoformat(committed)
        except (TypeError, ValueError):
            raise ValueError(f"committed は ISO 8601 の日時（{committed!r}）") from None
    try:
        new = cns_import.convert(Path(data_dir), commit, committed)
    except Exception as e:  # noqa: BLE001 - ファイルが無い・JSON でない・形が違う、のどれでも今の写しを残す
        raise SourceBroken(f"整理を読めない（{type(e).__name__}: {e}）") from e
    rows = new["rows"]
    if not rows:
        raise SourceBroken("整理に行が 1 つも無い")
    bad = cns_import.row_problems(rows)
    if bad:
        raise SourceBroken(f"発射記録が持てない値が {len(bad)} 行にある（{bad[0]}）")
    old = json.loads(out.read_text(encoding="utf-8")) if out.exists() else None
    if old is not None:
        n = len(old["rows"])
        if len(rows) * KEEP_RATIO[1] < n * KEEP_RATIO[0]:
            raise SourceBroken(f"行が {n} から {len(rows)} に減った（今の 8 割未満）")
        for f in KEPT_FIELDS:
            was, now = (sum(1 for r in x if r.get(f) is not None) for x in (old["rows"], rows))
            if now * KEEP_RATIO[1] < was * KEEP_RATIO[0]:
                raise SourceBroken(f"{f} のある行が {was} から {now} に減った（今の 8 割未満。元の欄の名前か書き方が変わった）")
        if old["rows"] == rows and (old.get("source") or {}).get("commit") == commit:
            return False
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    tmp.write_text(cns_import.dump(new), encoding="utf-8")
    os.replace(tmp, out)
    return True


def cns_commit(out: Path = CNS) -> str:
    """今の写しの元のコミット（source.commit）。写しが無い・欄が無ければ空の文字列。"""
    if not out.exists():
        return ""
    return (json.loads(out.read_text(encoding="utf-8")).get("source") or {}).get("commit") or ""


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
    # 公開の後の段（nk-update.yml の最後）が、読めなかったリンクのある回を失敗にする
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write(f"unread={len(got['unread'])}\n")
    for s in got["skipped"]:
        note("warning", "nk-update skipped", f"{s['url']}: {s['why']}（次の回に取り直す）")
    if got["unread"]:
        note("warning", "nk-update unread", f"一覧に、見出しの形が読めない発表のリンクが {len(got['unread'])} 本ある"
                                            f"（取っていない。nk/mod_collect.py の見出しの形を直す）: "
                                            + " ".join(got["unread"][:5]))
    return 0


def run_cns(data_dir: Path, out: Path = CNS, commit: str | None = None, committed: str | None = None) -> int:
    """refresh_cns を回して結果を注釈に出す。終了コードを返す（SourceBroken などは ::error を出して 1）。"""
    try:
        changed = refresh_cns(data_dir, out, commit, committed)
        n = len(json.loads(out.read_text(encoding="utf-8"))["rows"])
    except SourceBroken as e:
        note("error", "nk-update cns", f"nk-missile-tests の整理が壊れている：{e}（今の写しは変えていない）")
        return 1
    except Exception as e:  # noqa: BLE001 - 理由を注釈に出してから失敗にする
        traceback.print_exc()
        note("error", "nk-update cns", f"整理の作り直しが止まった：{type(e).__name__}: {e}")
        return 1
    origin = f"{commit[:7]}・{committed}" if commit else "なし"
    note("notice", "nk-update cns", f"整理{'を作り直した' if changed else 'は変わっていない'}（{n} 行、元のコミット {origin}）")
    return 0


def run_unknown(status: Path = STATUS) -> int:
    """組み立ての出力 status.json の unknown_keys を見る。表に無い鍵があれば鍵ごとに ::error を出して 1、無ければ 0。"""
    try:
        unknown = json.loads(status.read_text(encoding="utf-8")).get("unknown_keys") or {}
    except Exception as e:  # noqa: BLE001 - 理由を注釈に出してから失敗にする
        note("error", "nk-update unknown key", f"{status.name} を読めない（{type(e).__name__}: {e}）")
        return 1
    lines = [f"{name}の鍵 {key} が表に無い：{n} 発が{effect}で載っている（{where} に足す）"
             for group, name, effect, where in UNKNOWN_TABLES for key, n in (unknown.get(group) or {}).items()]
    if not lines:
        note("notice", "nk-update unknown key", "表に無い鍵は無い")
        return 0
    for line in lines[:UNKNOWN_LINES]:
        note("error", "nk-update unknown key", line)
    if len(lines) > UNKNOWN_LINES:
        note("error", "nk-update unknown key", f"ほかに {len(lines) - UNKNOWN_LINES} 個（docs/data/nk/status.json の unknown_keys）")
    return 1


def run_signs(status: Path = STATUS) -> int:
    """組み立ての出力 status.json の signs_errors と jcs_errors を見る。signs2.json を作れなかった理由か、韓国軍の表
    （nk/source/jcs.json）の飛ばした行があれば ::error を出して 1、無ければ 0。韓国軍の回と同じ日に別の回があれば ::warning。"""
    try:
        doc = json.loads(status.read_text(encoding="utf-8"))
        errs, hand, near = doc.get("signs_errors") or [], doc.get("jcs_errors") or [], doc.get("jcs_same_day") or []
        near = [f"{x['event']} と {'・'.join(x['others'])}" for x in near]
    except Exception as e:  # noqa: BLE001 - 理由を注釈に出してから失敗にする
        note("error", "nk-update signs", f"{status.name} を読めない（{type(e).__name__}: {e}）")
        return 1
    for x in near[:UNKNOWN_LINES]:
        note("warning", "nk-update jcs", f"韓国軍の表の回と同じ日に別の回がある。同じ発射なら nk/source/jcs.json の行を消す：{x}")
    for x in hand[:UNKNOWN_LINES]:
        note("error", "nk-update jcs", f"韓国軍の表の行を飛ばした（nk/source/jcs.json を直す）：{x}")
    if not errs:
        note("notice", "nk-update signs", "出来事との突き合わせは作り直した")
        return 1 if hand else 0
    for x in errs[:UNKNOWN_LINES]:
        note("error", "nk-update signs", f"signs2.json は前のまま（nk/source/signs/ を直す）：{x}")
    if len(errs) > UNKNOWN_LINES:
        note("error", "nk-update signs", f"ほかに {len(errs) - UNKNOWN_LINES} 件（docs/data/nk/status.json の signs_errors）")
    return 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m nk.update", description="北朝鮮の発射記録の写し（nk/source/）を新しくする")
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("mod", help="防衛省の一覧を読み、まだ無い発表だけを取って releases.jsonl に足す")
    m.add_argument("--limit", type=int, default=LIMIT, help=f"1 回に取る発表の数の上限（既定 {LIMIT}）")
    c = sub.add_parser("cns", help="nk-missile-tests の整理（data の場所）から cns.json を作り直す")
    c.add_argument("data_dir", help="nk-missile-tests を git で取った写しの data の場所")
    c.add_argument("--commit", help="元のコミット（40 桁）")
    c.add_argument("--committed", help="そのコミットの日時（ISO 8601）")
    c.add_argument("--out", default=str(CNS), help="書く先（既定 nk/source/cns.json）")
    k = sub.add_parser("cns-commit", help="今の cns.json の元のコミットを 1 行で出す（無ければ空行）")
    k.add_argument("--out", default=str(CNS), help="読む写し（既定 nk/source/cns.json）")
    u = sub.add_parser("unknown", help="組み立ての後の status.json を見て、表に無い鍵を知らせる（あれば終了コード 1）")
    u.add_argument("--status", default=str(STATUS), help="読む status.json（既定 docs/data/nk/status.json）")
    g = sub.add_parser("signs", help="組み立ての後の status.json を見て、signs2.json を作れなかった理由を知らせる（あれば終了コード 1）")
    g.add_argument("--status", default=str(STATUS), help="読む status.json（既定 docs/data/nk/status.json）")
    a = ap.parse_args(argv)
    if a.cmd == "mod":
        return run_mod(limit=a.limit)
    if a.cmd == "cns":
        return run_cns(Path(a.data_dir), Path(a.out), a.commit, a.committed)
    if a.cmd == "cns-commit":
        try:
            print(cns_commit(Path(a.out)))
        except Exception as e:  # noqa: BLE001 - 写しが読めない時は空行にして、取り直し（cns）に理由を出させる
            print(f"{a.out} を読めない（{type(e).__name__}: {e}）", file=sys.stderr)
            print("")
        return 0
    if a.cmd == "unknown":
        return run_unknown(Path(a.status))
    if a.cmd == "signs":
        return run_signs(Path(a.status))
    return 2


if __name__ == "__main__":
    sys.exit(main())
