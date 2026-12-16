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
- ボット対策のページの判定は collectors.polite.is_challenge。ただし mod.go.jp は、ふつうの本文
  （HTTP 200、cf-mitigated 無し）にも Cloudflare の計測スクリプト
  （/cdn-cgi/challenge-platform/scripts/jsd/main.js）を差し込んで返し、polite の目印
  「/cdn-cgi/challenge-platform/」に当たる（2026-12-15 の probe で確かめた）。当たった目印が
  この差し込みだけの時に限り、本文として受け取る（jsd_only）。ほかの目印・403/429/503・
  cf-mitigated が 1 つでもあれば、polite と同じく止まる。
  この例外は所有者の了解による（2026-12-16）。止める目的は「本文の代わりにボット確認の画面が
  出たとき」で、本文がそのまま返っている時は当たらない。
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
# 防衛省の古い発表は国立国会図書館の保存（WARP）に移っているが、取りに行かない（所有者の決定、2026-12-16）。
# その年は CNS の記録から出典を明記して補う。
ALLOWED_HOSTS = ("www.mod.go.jp", "kcna.kp", "www.kcna.kp", "rodong.rep.kp", "www.rodong.rep.kp")
# probe/nk-images 枝だけ：北朝鮮の国営媒体は http で配っている
HTTP_OK = ("kcna.kp", "www.kcna.kp", "rodong.rep.kp", "www.rodong.rep.kp")
SLEEP_SECONDS = 5
MAX_URLS = 100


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
    sp = urlsplit(url)
    path = (sp.netloc + "/" + sp.path.strip("/") + ("_" + sp.query if sp.query else "")).strip("/")
    name = re.sub(r"[^A-Za-z0-9._-]", "_", path.replace("/", "_")) or "index"
    return name


JSD_MARK = "/cdn-cgi/challenge-platform/"
JSD_PATH = "/cdn-cgi/challenge-platform/scripts/jsd/"


def jsd_only(resp: polite.Response) -> bool:
    """polite が挑戦ページと見た応答が、実は本文に計測スクリプトが差し込まれただけか。

    HTTP 200・cf-mitigated 無しで、polite の目印のうち当たったのが
    「/cdn-cgi/challenge-platform/」だけ、しかもその出現がすべて scripts/jsd/ への参照の時だけ True。
    """
    if resp.status != 200 or resp.headers.get("cf-mitigated"):
        return False
    low = resp.body[:30000].decode("utf-8", errors="replace").lower()
    hits = [m for m in polite.CHALLENGE_MARKERS if m in low]
    if hits != [JSD_MARK]:
        return False
    return low.count(JSD_MARK) == low.count(JSD_PATH)


def fetch(url: str, getter=None) -> polite.Response:
    """robots.txt を確かめてから 1 回読む。ボット対策のページなら polite.Challenge。"""
    getter = getter or polite.raw_get
    polite.require_allowed(url, UA, getter)
    resp = getter(url, UA, 30, None, 20_000_000)
    if polite.is_challenge(resp) and not jsd_only(resp):
        polite.check_challenge(resp)
    return resp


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
        if parts.netloc not in ALLOWED_HOSTS or not (parts.scheme == "https" or (parts.scheme == "http" and parts.netloc in HTTP_OK)):
            _note("error", "nk-probe", f"{url}: 対象のホストではない")
            code = 1
            continue
        if fetched:
            sleep(SLEEP_SECONDS)
        fetched += 1
        try:
            resp = fetch(url, getter)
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
