"""probe の枝で、防衛省の発表のページを 1 回ずつ取って置く。

    python -m nk.probe_fetch [--urls nk/probe_urls.txt] [--out nk/probe_out]

作業環境のシェルは mod.go.jp に届かないので、`probe/nk-*` への push で Actions
（.github/workflows/nk-probe.yml）がこれを回し、結果を同じ枝にコミットする。

- URL は 1 行に 1 つ。空行と # で始まる行は読み飛ばす。
- 取得は collectors.polite 経由（robots.txt を確かめ、ボット対策のページなら止まる）。
- 1 回の実行で URL ごとに 1 回だけ取る。すでに `index.json` に載っている URL は取らない
  （URL を足して push し直しても、取り済みのページをもう一度取らない）。
- 取ったままのバイト列を置く。中身は直さない。
- robots.txt で拒まれた・確かめられなかった・ボット対策のページが返った時は、
  そこで止めて残りも取らない（回り込まない）。終了コードは 1。
標準ライブラリだけで動く。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from collectors import polite

# jso/update.py（同じ mod.go.jp を読む収集器）と同じ名乗り
UA = "observatory-data/1 (+https://github.com/2wrr6c7mmj-jpg/observatory-data)"
ALLOWED_HOSTS = ("www.mod.go.jp",)
SLEEP_SECONDS = 5
MAX_URLS = 40


def read_urls(text: str) -> list[str]:
    """URL の並び（重なりは 1 つにし、順は保つ）。"""
    out: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line not in out:
            out.append(line)
    return out


def file_name(url: str) -> str:
    """置くファイルの名前。パスの / を _ に変える（例：j_press_news_2026_12_10d.html）。"""
    path = urlsplit(url).path.strip("/")
    name = re.sub(r"[^A-Za-z0-9._-]", "_", path.replace("/", "_")) or "index"
    return name


def _note(kind: str, title: str, msg: str) -> None:
    print(f"::{kind} title={title}::{msg}", flush=True)


def run(urls: list[str], out: Path, getter=None, sleep=time.sleep,
        now=lambda: datetime.now(timezone.utc)) -> int:
    out.mkdir(parents=True, exist_ok=True)
    index_path = out / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else {}
    if len(urls) > MAX_URLS:
        _note("error", "nk-probe", f"URL が {len(urls)} 件ある（上限 {MAX_URLS}）")
        return 1
    code, fetched = 0, 0
    for url in urls:
        if url in index:
            continue
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.netloc not in ALLOWED_HOSTS:
            _note("error", "nk-probe", f"{url}: 対象のホストではない")
            code = 1
            continue
        if fetched:
            sleep(SLEEP_SECONDS)
        fetched += 1
        try:
            resp = polite.get(url, UA, getter=getter)
        except polite.SourceBlocked as e:
            _note("error", "nk-probe blocked", f"{url}: {e}（ここで止める）")
            code = 1
            break
        except OSError as e:
            index[url] = {"file": None, "status": None, "error": str(e)[:200],
                          "fetched_utc": now().strftime("%Y-%m-%dT%H:%MZ")}
            _note("error", "nk-probe", f"{url}: 取れなかった（{e}）")
            code = 1
            continue
        entry = {"file": None, "status": resp.status, "bytes": len(resp.body),
                 "sha256": hashlib.sha256(resp.body).hexdigest(),
                 "content_type": resp.headers.get("content-type"),
                 "final_url": resp.url,
                 "fetched_utc": now().strftime("%Y-%m-%dT%H:%MZ")}
        if resp.status == 200:
            entry["file"] = file_name(url)
            (out / entry["file"]).write_bytes(resp.body)
            _note("notice", "nk-probe", f"{url}: HTTP 200, {len(resp.body)} bytes")
        else:
            _note("error", "nk-probe", f"{url}: HTTP {resp.status}")
            code = 1
        index[url] = entry
    index_path.write_text(json.dumps(index, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return code


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--urls", default="nk/probe_urls.txt")
    ap.add_argument("--out", default="nk/probe_out")
    args = ap.parse_args(argv)
    path = Path(args.urls)
    if not path.exists():
        _note("error", "nk-probe", f"{args.urls} が無い")
        return 1
    return run(read_urls(path.read_text(encoding="utf-8")), Path(args.out))


if __name__ == "__main__":
    sys.exit(main())
