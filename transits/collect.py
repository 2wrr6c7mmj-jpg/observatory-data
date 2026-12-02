"""Collect new passages through the Taiwan Strait, the Luzon Strait and between Yonaguni and Taiwan.

    python -m transits.collect --model NAME --minutes 12 --out DIR          # on main: reads and writes DIR/auto.json
    python -m transits.collect --probe --out DIR --limit 8                  # probe: temporary directory, notices

Reads the site's news list (exercises.sources.read_feed: the static copy, else the site), keeps the records whose headline or summary has a strait word
and a vessel word, fetches each article (robots.txt checked by collectors/polite.py; a refusal, an unverifiable
robots.txt or a bot-challenge page skips the article for this run), has the model (Qwen3-8B, the server of the
exercises run) read it, and keeps what passes the checks of transits/read.py. Every article read is remembered in
auto.json and is not read again. No article text is stored: a headline and the URL only.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from exercises import run as exrun
from exercises import sources

from . import read
from . import schema as S

RULES = 1               # when the checks change, what was read is read again (the stored rows stay)
KEEP_ITEMS_DAYS = 60
DAY = 86400000
RETRY_FAILED_MS = 3600 * 1000     # a fetch that failed is tried again after an hour; a refusal after a day

STRAIT_RE = re.compile(
    r"台灣海峽|台湾海峡|Taiwan Straits?|Formosa Strait|巴士海峽|巴士海峡|バシー|Bashi|Luzon Strait|呂宋海峽|吕宋海峡|ルソン海峡|"
    r"Balintang|Babuyan|Batanes|バタン諸島|バブヤン|バリンタン|與那國|与那国|Yonaguni", re.I)
VESSEL_RE = re.compile(
    r"共艦|共舰|共軍|共军|航艦|航母|山東|山东|遼寧|辽宁|福建|海警|解放軍|解放军|人民解放|PLA|"
    r"Chinese (?:navy|naval|warship|carrier|coast ?guard|vessel|ship|fleet|destroyer|frigate|research)|China Coast Guard|CCG|"
    r"Russian (?:navy|naval|warship|ship|vessel|destroyer|frigate|corvette|fleet)|Liaoning|Shandong|Fujian|PLAN\b|"
    r"中国海軍|中国艦|中国軍|中国海警|ロシア海軍|ロシア艦|露海軍|軍艦|艦艇|空母|駆逐艦|フリゲート|調査船|"
    r"warship|destroyer|frigate|carrier|coast ?guard|research (?:ship|vessel)|研究船|调查船|調査船", re.I)
NATION_RE = re.compile(r"中国|中國|中共|共軍|共军|共艦|共舰|解放軍|解放军|PLA|Chin(?:a|ese)|CCG|ロシア|露|Russia|Russian|俄|海警|山東|山东|遼寧|辽宁|福建|Liaoning|Shandong|Fujian", re.I)
SHIP_RE = re.compile(r"艦|舰|船|艇|航母|空母|carrier|warship|ship|vessel|navy|naval|fleet|destroyer|frigate|coast ?guard|海警|submarine|潜水", re.I)


def is_candidate(title: str, summary: str = "", title_ja: str = "") -> bool:
    """A headline or summary with a strait word, a Chinese / Russian word and a vessel word."""
    text = f"{title} {summary} {title_ja or ''}"
    return bool(STRAIT_RE.search(text) and NATION_RE.search(text) and SHIP_RE.search(text) and VESSEL_RE.search(text))


def feed_candidates(feed: dict) -> list[dict]:
    kinds = {s.get("id"): (s.get("kind") or "報道", s.get("name") or s.get("id")) for s in feed.get("sources", [])}
    out, seen = [], set()
    for r in sorted(feed.get("records", []), key=lambda r: r.get("publishedAt") or 0, reverse=True):
        url = r.get("url")
        if not url or url in seen or not str(url).startswith("https://") or not is_candidate(
                r.get("title") or "", r.get("summary") or "", r.get("titleJa") or ""):
            continue
        seen.add(url)
        kind, sname = kinds.get(r.get("source"), ("報道", r.get("source")))
        out.append({"id": "feed:" + str(r.get("id")), "fingerprint": r.get("fingerprint") or "", "url": url,
                    "title": r.get("title") or "", "titleJa": r.get("titleJa"), "summary": r.get("summary") or "",
                    "source": r.get("source"), "sourceName": sname, "kind": kind, "publishedAt": r.get("publishedAt")})
    return out


def url_doc(url: str) -> dict:
    """A document made from an article's address (probe runs only): the headline is the page's own."""
    title, day = url, None
    try:
        r = exrun.polite.get(url, sources.UA, timeout=30)
        page = r.body.decode("utf-8", "replace")
        m = re.search(r"<meta[^>]+property=[\"']og:title[\"'][^>]+content=[\"']([^\"']+)", page, re.I) or \
            re.search(r"<title[^>]*>(.*?)</title>", page, re.S | re.I)
        title = re.sub(r"\s+", " ", m.group(1)).strip() if m else url
    except Exception:  # noqa: BLE001 - the body fetch reports the reason
        pass
    host = re.sub(r"^https?://([^/]+).*$", r"\1", url)
    return {"id": "url:" + url, "fingerprint": "", "url": url, "title": title, "titleJa": None, "summary": "",
            "source": host, "sourceName": host, "kind": "報道", "publishedAt": None}


def load(path: Path) -> dict:
    data = exrun.load(path, {})
    return {"rules": data.get("rules"), "items": data.get("items") or {}, "events": data.get("events") or [],
            "last_run": data.get("last_run")}


def due(stored: dict, doc: dict, now: int) -> bool:
    hit = stored["items"].get(exrun.doc_key(doc))
    if hit is None:
        return not any(i.get("url") == doc["url"] and i.get("ok") for i in stored["items"].values())
    if hit.get("ok"):
        return False
    wait = DAY if hit.get("skipped") == "blocked" else RETRY_FAILED_MS
    return now - hit.get("at", 0) > wait


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", default="http://127.0.0.1:8080")
    ap.add_argument("--model", default="")
    ap.add_argument("--minutes", type=float, default=12)
    ap.add_argument("--out", default=str(S.OUT))
    ap.add_argument("--probe", action="store_true", help="print every answer as a notice")
    ap.add_argument("--limit", type=int, default=0, help="read at most N articles")
    ap.add_argument("--urls", nargs="*", default=[], help="probe only: read these articles instead of the news list")
    a = ap.parse_args(argv)
    started = time.time()
    now = int(started * 1000)
    today = datetime.now(timezone.utc).date().isoformat()
    out = Path(a.out)
    stored = load(out / "auto.json")
    if stored["rules"] != RULES:
        stored["items"] = {}       # the checks changed: read again (the stored rows stay until their article is read again)
    events = {e["url"]: e for e in stored["events"] if e.get("url")}

    log = {"feed": None}
    try:
        feed = sources.read_feed()
        docs = feed_candidates(feed)
        log["feed"] = {"records": len(feed.get("records", [])), "candidates": len(docs)}
    except Exception as e:  # noqa: BLE001
        docs = []
        log["feed"] = {"error": str(e)[:200]}
    if a.probe and a.urls:
        docs = [url_doc(u) for u in a.urls]
        log["feed"] = {"urls": len(docs)}
        todo = docs
    else:
        todo = [d for d in docs if due(stored, d, now)]
    read_n = relevant = skipped = failed = 0
    reasons: dict[str, int] = {}
    samples, body_log = [], {}
    for doc in todo:
        if time.time() - started > a.minutes * 60 or (a.limit and read_n >= a.limit):
            break
        key = exrun.doc_key(doc)
        text, how, state = exrun.body_text(doc, body_log)
        if state != "ok" or len(text) < 200:
            # robots.txt refusal, unverifiable robots.txt, bot challenge, error or no body: skipped, never read from the headline
            skipped += 1
            kind = "blocked" if state == "blocked" else "failed"
            stored["items"][key] = {"at": now, "ok": False, "skipped": kind, "url": doc["url"], "why": how[:100]}
            samples.append((doc, f"skipped ({kind}: {how[:80]})", None, None))
            continue
        published = read.local_day(doc["publishedAt"], doc.get("tzMinutes")) if doc.get("publishedAt") else None
        t0 = time.time()
        try:
            raw = read.ask(a.server, doc, exrun.fit(text), published)
            res = read.validate(raw, doc, exrun.fit(text), published, checked=today)
        except Exception as e:  # noqa: BLE001 - one bad answer must not stop the run
            print(f"read failed: {doc['url']}: {e}", file=sys.stderr)
            failed += 1
            stored["items"][key] = {"at": now, "ok": False, "skipped": "read", "url": doc["url"], "why": str(e)[:100]}
            samples.append((doc, f"read failed: {str(e)[:80]}", None, None))
            continue
        read_n += 1
        item = {"at": now, "ok": True, "url": doc["url"], "title": doc["title"][:200], "relevant": bool(res["relevant"])}
        if res["relevant"]:
            relevant += 1
            events[doc["url"]] = res["row"]
        else:
            events.pop(doc["url"], None)      # read again and no longer adopted: the earlier row goes
            item["reason"] = res["reason"]
            reasons[res["reason"]] = reasons.get(res["reason"], 0) + 1
        stored["items"][key] = item
        samples.append((doc, res, round(time.time() - t0, 1), {k: raw.get(k) for k in ('strait', 'nation', 'dateText', 'dir', 'nShips', 'attributionQuote')}))

    cutoff = now - KEEP_ITEMS_DAYS * DAY
    items = {k: v for k, v in stored["items"].items() if v.get("at", 0) >= cutoff}
    last_run = {"at": now, "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "model": a.model,
                "feed": log["feed"], "new": len(todo), "read": read_n, "relevant": relevant, "skipped": skipped,
                "failed": failed, "not_relevant_reasons": reasons, "bodies": body_log,
                "minutes": round((time.time() - started) / 60, 1), "left": max(0, len(todo) - read_n - skipped - failed)}
    out.mkdir(parents=True, exist_ok=True)
    (out / "auto.json").write_text(json.dumps({"rules": RULES, "last_run": last_run, "items": items,
                                               "events": sorted(events.values(), key=lambda e: (e.get("date") or "", e["url"]))},
                                              ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"::notice title=transits collect::{json.dumps({k: last_run[k] for k in ('feed', 'new', 'read', 'relevant', 'skipped', 'failed', 'not_relevant_reasons', 'left')}, ensure_ascii=False)}")
    if a.probe:
        lines = []
        for doc, res, secs, rawv in samples:
            if isinstance(res, dict):
                res = {"relevant": True, **{k: v for k, v in res["row"].items() if v is not None}} if res["relevant"] else res
            lines.append(f"{doc['sourceName']} | {doc['title'][:80]} | {secs}s | {json.dumps(res, ensure_ascii=False)[:600]} | model: {json.dumps(rawv, ensure_ascii=False)[:300]}")
        print("::notice title=transits samples::" + "%0A".join(l.replace("\n", " ") for l in lines)[:9000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
