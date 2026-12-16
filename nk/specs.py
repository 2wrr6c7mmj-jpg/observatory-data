"""弾種と発射台の諸元の表（nk/specs.json）と参考画像（nk/images.json・docs/data/nk/img/）。

- 値は数値か、出典どうしで割れたときの {"min","max"}（片側は null でよい）。不明は null。
- 各行の sources に、どの欄（field）をどの機関（org）の何（title・url）から取ったかを書く。
- images.json は採った画像 1 枚＝1 件。画像は docs/data/nk/img/<対象の鍵>-<番号>.jpg（幅 960px 以下）。
  元のページ・作者・利用条件・取った日を持ち、北朝鮮の国営媒体なら媒体名と掲載日も持つ。
- range_km は出典どうしの幅で、防衛省の実績値と能力値が混ざる。range_flown_km は防衛省（無ければ CNS）が
  実績として書いた飛距離。

    python -m nk.specs        # 形を確かめる
"""
from __future__ import annotations

import json
import re
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPECS = ROOT / "nk" / "specs.json"
IMAGES = ROOT / "nk" / "images.json"
IMG_DIR = ROOT / "docs" / "data" / "nk" / "img"
CNS = ROOT / "nk" / "source" / "cns.json"

# 画像の出どころ：Wikimedia Commons と北朝鮮の国営媒体（朝鮮中央通信・労働新聞）
IMAGE_ORIGINS = {"commons": (("commons.wikimedia.org",), ("upload.wikimedia.org",)),
                 "kcna": (("kcna.kp",), ("kcna.kp",)),
                 "rodong": (("rodong.rep.kp",), ("rodong.rep.kp",))}
DPRK_MEDIA = {"kcna": "朝鮮中央通信", "rodong": "労働新聞"}
# Commons で採る利用条件（LicenseShortName の頭）。BY を含むものは作者が要る
FREE_LICENSES = ("CC0", "Public domain", "PD", "CC BY ", "CC BY-SA ")
IMAGES_PER_TARGET = 3
IMG_WIDTH_MAX = 960
IMG_FILE_RE = re.compile(r"^([a-z0-9][a-z0-9-]*)-([1-9])\.jpg$")
# 北朝鮮の国営媒体は https で配っていないので、出典の URL に限り http を認める
HTTP_HOSTS = ("kcna.kp", "rodong.rep.kp", "kcna.co.jp")
NUMERIC = {"missiles": ("range_km", "range_flown_km", "stages", "length_m", "diameter_m", "launch_mass_t"),
           "launchers": ("axles", "missiles_per_launcher")}
REQUIRED = {"missiles": ("key", "name_ja", "class", "range_km", "range_flown_km", "launchers", "sources"),
            "launchers": ("key", "name_ja", "kind", "carries", "sources")}
KEY_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
DATE_RE = re.compile(r"^\d{4}(-\d{2}){0,2}$")


def load(path: Path = SPECS) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def load_images(path: Path = IMAGES) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))


def cns_missile_keys(path: Path = CNS) -> set[str]:
    return {r["missile"] for r in json.loads(path.read_text(encoding="utf-8"))["rows"] if r.get("missile")}


def _host_in(url: str, hosts: tuple[str, ...]) -> bool:
    h = (urllib.parse.urlparse(url).hostname or "").lower()
    return any(h == x or h.endswith("." + x) for x in hosts)


def _url_ok(url, allow_http: tuple[str, ...] = ()) -> bool:
    if not isinstance(url, str):
        return False
    p = urllib.parse.urlparse(url)
    if not p.hostname:
        return False
    return p.scheme == "https" or (p.scheme == "http" and _host_in(url, allow_http))


def _num_err(v) -> str | None:
    """数値・null・{min,max}（片側 null 可、両方 null は不可、min≤max、0 以上）のどれかか。"""
    if v is None:
        return None
    if isinstance(v, bool):
        return "数値でない"
    if isinstance(v, (int, float)):
        return None if v >= 0 else "負の値"
    if isinstance(v, dict):
        if set(v) != {"min", "max"}:
            return "鍵が min・max でない"
        lo, hi = v["min"], v["max"]
        for x in (lo, hi):
            if x is not None and (isinstance(x, bool) or not isinstance(x, (int, float)) or x < 0):
                return "min・max が 0 以上の数値でない"
        if lo is None and hi is None:
            return "min・max が両方 null（null と書く）"
        if lo is not None and hi is not None and lo >= hi:
            return "min が max 以上（同じなら数値で書く）"
        return None
    return "数値でない"


def validate(doc: dict, images: list[dict] | None = None, cns_keys: set[str] | None = None,
             img_dir: Path | None = None) -> list[str]:
    errs: list[str] = []
    keys = {}
    for group in ("missiles", "launchers"):
        rows = doc.get(group)
        if not isinstance(rows, list) or not rows:
            errs.append(f"{group}: 並びが無い")
            continue
        seen = set()
        for i, r in enumerate(rows):
            k = r.get("key")
            where = f"{group}[{k or i}]"
            if not isinstance(k, str) or not KEY_RE.match(k):
                errs.append(f"{where}: key が小文字・数字・- でない")
            elif k in seen:
                errs.append(f"{where}: key が重複")
            seen.add(k)
            for f in REQUIRED[group]:
                if f not in r:
                    errs.append(f"{where}: {f} が無い")
            for f in NUMERIC[group]:
                e = _num_err(r.get(f))
                if e:
                    errs.append(f"{where}.{f}: {e}")
            for f in ("first_flight", "first_seen"):
                if r.get(f) is not None and not DATE_RE.match(str(r[f])):
                    errs.append(f"{where}.{f}: YYYY・YYYY-MM・YYYY-MM-DD のどれでもない")
            srcs = r.get("sources")
            if not isinstance(srcs, list) or not srcs:
                errs.append(f"{where}: sources が無い")
                continue
            covered = set()
            for j, s in enumerate(srcs):
                sw = f"{where}.sources[{j}]"
                if not isinstance(s.get("org"), str) or not s["org"]:
                    errs.append(f"{sw}: org（機関名）が無い")
                if not isinstance(s.get("title"), str) or not s["title"]:
                    errs.append(f"{sw}: title が無い")
                if not _url_ok(s.get("url"), HTTP_HOSTS):
                    errs.append(f"{sw}: url が https でない")
                fields = s.get("field")
                if not isinstance(fields, list) or not fields:
                    errs.append(f"{sw}: field が欄の並びでない")
                    continue
                for f in fields:
                    if f not in r or f in ("key", "sources"):
                        errs.append(f"{sw}: field {f!r} はこの行の欄でない")
                covered.update(fields)
            for f in ("range_km", "range_flown_km"):
                if r.get(f) is not None and f not in covered:
                    errs.append(f"{where}.{f}: 出典が無い")
        keys[group] = seen
    mk, lk = keys.get("missiles", set()), keys.get("launchers", set())
    for r in doc.get("missiles") or []:
        for x in r.get("launchers") or []:
            if x not in lk:
                errs.append(f"missiles[{r.get('key')}].launchers: {x} が発射台の表に無い")
    for r in doc.get("launchers") or []:
        for x in r.get("carries") or []:
            if x not in mk:
                errs.append(f"launchers[{r.get('key')}].carries: {x} が弾種の表に無い")
    for x in sorted((cns_keys or set()) - mk):
        errs.append(f"cns.json の弾種 {x} が表に無い")
    errs += validate_images(images or [], mk, lk, img_dir)
    return errs


def validate_images(images: list[dict], mk: set[str], lk: set[str], img_dir: Path | None = None) -> list[str]:
    """採った画像の記録の形。img_dir を渡すと、ファイルがあるかも確かめる。"""
    errs: list[str] = []
    per: dict[tuple, int] = {}
    files = set()
    for i, im in enumerate(images):
        w = f"images[{i}]"
        kind = im.get("target_kind")
        if kind not in ("missile", "launcher"):
            errs.append(f"{w}: target_kind が missile・launcher でない")
        elif im.get("target") not in (mk if kind == "missile" else lk):
            errs.append(f"{w}: target {im.get('target')} が表に無い")
        tk = (kind, im.get("target"))
        per[tk] = per.get(tk, 0) + 1
        if per[tk] > IMAGES_PER_TARGET:
            errs.append(f"{w}: {im.get('target')} の画像が {IMAGES_PER_TARGET} 枚を超える")
        f = im.get("file")
        m = IMG_FILE_RE.match(f) if isinstance(f, str) else None
        if not m or m.group(1) != im.get("target"):
            errs.append(f"{w}.file: <対象の鍵>-<番号>.jpg の形でない")
        elif f in files:
            errs.append(f"{w}.file: 重複")
        elif img_dir is not None and not (img_dir / f).is_file():
            errs.append(f"{w}.file: {f} が無い")
        files.add(f)
        origin = im.get("origin")
        if origin not in IMAGE_ORIGINS:
            errs.append(f"{w}.origin: {'・'.join(IMAGE_ORIGINS)} のどれでもない")
            continue
        page_hosts, img_hosts = IMAGE_ORIGINS[origin]
        if im.get("page_url") is None and origin == "commons":
            errs.append(f"{w}.page_url: Commons のファイルのページが無い")
        for fld, hosts in (("page_url", page_hosts), ("image_url", img_hosts)):
            url = im.get(fld)
            if url is None:
                continue
            if not _url_ok(url, HTTP_HOSTS) or not _host_in(url, hosts):
                errs.append(f"{w}.{fld}: 掲載元が {'・'.join(hosts)} でない")
        if im.get("page_url") is None and im.get("image_url") is None:
            errs.append(f"{w}: page_url も image_url も無い")
        if not DATE_RE.match(str(im.get("retrieved") or "")) or len(str(im.get("retrieved"))) != 10:
            errs.append(f"{w}.retrieved: 取った日（YYYY-MM-DD）が無い")
        lic = im.get("license")
        if not isinstance(lic, str) or not lic.strip():
            errs.append(f"{w}.license: 利用条件が空")
            lic = ""
        author = im.get("author")
        if origin == "commons":
            if lic and not lic.startswith(FREE_LICENSES):
                errs.append(f"{w}.license: Commons で採る利用条件（CC0・PD・CC BY・CC BY-SA）でない")
            if "BY" in lic and not (isinstance(author, str) and author.strip()):
                errs.append(f"{w}.author: CC BY 系なのに作者が無い")
            if im.get("license_url") is not None and not _url_ok(im["license_url"]):
                errs.append(f"{w}.license_url: https でない")
        else:
            if im.get("media") != DPRK_MEDIA[origin]:
                errs.append(f"{w}.media: {DPRK_MEDIA[origin]} でない")
            if not DATE_RE.match(str(im.get("published") or "")):
                errs.append(f"{w}.published: 掲載日が無い")
        if not isinstance(im.get("caption"), str) or not im["caption"].strip():
            errs.append(f"{w}.caption: 説明が無い")
    return errs


def attach_images(doc: dict, images: list[dict]) -> dict:
    """公開用：各対象（弾種・発射台）に画像の並び images を入れた写し。file は docs/data/nk/ からの相対。"""
    out = {"missiles": [], "launchers": []}
    for group, kind in (("missiles", "missile"), ("launchers", "launcher")):
        for r in doc[group]:
            ims = [{"file": "img/" + im["file"], "caption": im["caption"], "author": im.get("author"),
                    "license": im["license"], "license_url": im.get("license_url"), "page_url": im.get("page_url"),
                    "image_url": im.get("image_url"), "origin": im["origin"], "media": im.get("media"),
                    "published": im.get("published"), "retrieved": im["retrieved"]}
                   for im in images if im.get("target_kind") == kind and im.get("target") == r["key"]]
            out[group].append(dict(r, images=ims))
    return out


def estimate_range(m: dict | None) -> tuple[float, str] | None:
    """推定に使う諸元の射程：実績の飛距離があればそれ、無ければ範囲の小さい側。小さい側が無ければ使わない。"""
    if not m:
        return None
    if m.get("range_flown_km") is not None:
        return _low(m["range_flown_km"]), "実績"
    v = m.get("range_km")
    lo = _low(v)
    if lo is None:
        return None
    return lo, ("範囲の小さい側" if isinstance(v, dict) else "値")


def _low(v):
    if isinstance(v, dict):
        return v["min"]
    return v


def public(doc: dict, images: list[dict]) -> dict:
    return {"generated": doc.get("generated"), **attach_images(doc, images)}


def main() -> int:
    errs = validate(load(), load_images(), cns_missile_keys(), IMG_DIR)
    for e in errs[:50]:
        print(f"::error title=nk.specs::{e}")
    if not errs:
        print("nk/specs.json・nk/images.json：形は正しい")
    return 1 if errs else 0


if __name__ == "__main__":
    raise SystemExit(main())
