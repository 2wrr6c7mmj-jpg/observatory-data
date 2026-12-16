"""probe の枝だけで使う：Wikimedia Commons の API で、北朝鮮の弾道ミサイルと発射台の写真の候補と利用条件を集める。

    python -m nk.probe_commons --spec nk/probe_commons.json --out nk/probe_out/commons.json

読み取りだけ。1 要求ごとに 2 秒あけ、429 は retry-after を待つ。標準ライブラリだけ。
"""
from __future__ import annotations
import argparse, hashlib, json, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

UA = "observatory-data/1 (+https://github.com/2wrr6c7mmj-jpg/observatory-data)"
API = "https://commons.wikimedia.org/w/api.php"
_last = [0.0]
DEADLINE = [time.time() + 480]


class OutOfTime(Exception):
    pass


def api(**p):
    p.update(format="json", formatversion="2", maxlag="5")
    url = API + "?" + urllib.parse.urlencode(p)
    for _ in range(8):
        if time.time() > DEADLINE[0]:
            raise OutOfTime()
        w = 2 - (time.time() - _last[0])
        if w > 0:
            time.sleep(w)
        _last[0] = time.time()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60) as r:
                d = json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code in (429, 503):
                ra = int(e.headers.get("retry-after") or 30)
                print(f"HTTP {e.code}, wait {ra}", flush=True)
                time.sleep(min(ra + 5, 120))
                continue
            raise
        if "error" in d:
            if d["error"].get("code") in ("maxlag", "cirrussearch-too-busy-error"):
                time.sleep(20)
                continue
            raise RuntimeError(d["error"])
        return d
    raise RuntimeError("gave up: " + url)


def members(cat):
    out, cont = [], {}
    while True:
        d = api(action="query", list="categorymembers", cmtitle=cat, cmlimit=500, cmtype="subcat|file", **cont)
        out += [x["title"] for x in d.get("query", {}).get("categorymembers", [])]
        if "continue" not in d or len(out) > 1500:
            return out
        cont = {"cmcontinue": d["continue"]["cmcontinue"]}


def search(q):
    d = api(action="query", list="search", srsearch=q, srnamespace=6, srlimit=40)
    return [x["title"] for x in d.get("query", {}).get("search", [])]


def info(titles):
    res = {}
    for i in range(0, len(titles), 50):
        d = api(action="query", prop="imageinfo|categories", titles="|".join(titles[i:i + 50]), cllimit=500,
                iiprop="url|size|mime|extmetadata", iiurlwidth=960,
                iiextmetadatafilter="LicenseShortName|License|UsageTerms|Artist|Credit|ImageDescription|DateTimeOriginal|Copyrighted|Restrictions|AttributionRequired")
        for p in d.get("query", {}).get("pages", []):
            ii = (p.get("imageinfo") or [{}])[0]
            em = {k: v.get("value") for k, v in (ii.get("extmetadata") or {}).items()}
            res[p["title"]] = {"url": ii.get("url"), "thumburl": ii.get("thumburl"), "descriptionurl": ii.get("descriptionurl"),
                               "width": ii.get("width"), "height": ii.get("height"), "mime": ii.get("mime"), "size": ii.get("size"),
                               "categories": [c["title"] for c in p.get("categories", [])], "meta": em}
    return res


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", default="nk/probe_commons.json")
    ap.add_argument("--out", default="nk/probe_out/commons.json")
    a = ap.parse_args(argv)
    spec = json.loads(Path(a.spec).read_text(encoding="utf-8"))
    out = Path(a.out)
    prev = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {"categories": {}, "searches": {}, "files": {}}
    out.parent.mkdir(parents=True, exist_ok=True)

    def save():
        out.write_text(json.dumps(prev, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    cats = prev["categories"]
    try:
        todo = list(spec.get("categories", []))
        depth = {c: 0 for c in todo}
        while todo:
            c = todo.pop(0)
            if c not in cats:
                try:
                    cats[c] = members(c)
                except OutOfTime:
                    raise
                except Exception as e:  # noqa
                    print(f"::warning title=commons::{c}: {e}")
                    cats[c] = []
                print(f"cat {c}: {len(cats[c])}", flush=True)
            if depth[c] < spec.get("depth", 1):
                for s_ in cats[c]:
                    if s_.startswith("Category:") and s_ not in depth:
                        depth[s_] = depth[c] + 1
                        todo.append(s_)
        save()
        for q in spec.get("searches", []):
            if q not in prev["searches"]:
                try:
                    prev["searches"][q] = search(q)
                except OutOfTime:
                    raise
                except Exception as e:  # noqa
                    print(f"::warning title=commons::search {q}: {e}")
                print(f"search {q}: {len(prev['searches'].get(q, []))}", flush=True)
        save()
        files = set(spec.get("files", []))
        for v in list(cats.values()) + list(prev["searches"].values()):
            files.update(t for t in v if t.startswith("File:"))
        need = sorted(t for t in files if t not in prev["files"] and t.rsplit(".", 1)[-1].lower() in ("jpg", "jpeg", "png", "webp", "tif", "tiff", "gif"))
        for i in range(0, len(need), 50):
            prev["files"].update(info(need[i:i + 50]))
            save()
        dl = Path(out.parent / "commons_img")
        dl.mkdir(exist_ok=True)
        got = prev.setdefault("downloaded", {})
        for t in spec.get("download", []):
            if t in got or t not in prev["files"]:
                continue
            if time.time() > DEADLINE[0]:
                raise OutOfTime()
            f = prev["files"][t]
            url = f["thumburl"] if f.get("thumburl") and (f.get("width") or 0) > 960 else f["url"]
            name = hashlib.sha1(t.encode()).hexdigest()[:16] + "." + url.split("?")[0].rsplit(".", 1)[-1].lower()
            for _ in range(5):
                try:
                    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60) as r:
                        (dl / name).write_bytes(r.read())
                    got[t] = name
                    break
                except urllib.error.HTTPError as e:
                    if e.code != 429:
                        print(f"::warning title=commons::{t}: HTTP {e.code}")
                        break
                    time.sleep(int(e.headers.get("retry-after") or 30) + 5)
            time.sleep(1)
            save()
    except OutOfTime:
        print("::warning title=commons::out of time; push again to continue")
    save()
    print(f"::notice title=commons::categories {len(cats)}, searches {len(prev['searches'])}, files {len(prev['files'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
