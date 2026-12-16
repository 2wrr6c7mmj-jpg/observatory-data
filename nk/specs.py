"""弾種と発射台の諸元の表（nk/specs.json）と参考画像の掲載元（nk/images.json）。

- 値は数値か、出典どうしで割れたときの {"min","max"}（片側は null でよい）。不明は null。
- 各行の sources に、どの欄（field）をどの機関（org）の何（title・url）から取ったかを書く。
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
CNS = ROOT / "nk" / "source" / "cns.json"

IMAGE_HOSTS = ("kcna.kp", "rodong.rep.kp", "kcna.co.jp", "commons.wikimedia.org")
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


def validate(doc: dict, images: list[dict] | None = None, cns_keys: set[str] | None = None) -> list[str]:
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
    for i, im in enumerate(images or []):
        w = f"images[{i}]"
        kind = im.get("target_kind")
        if kind not in ("missile", "launcher"):
            errs.append(f"{w}: target_kind が missile・launcher でない")
        elif im.get("target") not in (mk if kind == "missile" else lk):
            errs.append(f"{w}: target {im.get('target')} が表に無い")
        if im.get("page_url") is None and im.get("image_url") is None:
            errs.append(f"{w}: page_url も image_url も無い")
        for f in ("page_url", "image_url"):
            url = im.get(f)
            if url is None:
                continue
            if not _url_ok(url, IMAGE_HOSTS) or not _host_in(url, IMAGE_HOSTS):
                errs.append(f"{w}.{f}: 掲載元が {'・'.join(IMAGE_HOSTS)} のどれでもない")
        via = im.get("found_via")
        if isinstance(via, str) and via.startswith("http") and not _url_ok(via, HTTP_HOSTS):
            errs.append(f"{w}.found_via: url が https でない")
        if im.get("published") is not None and not DATE_RE.match(str(im["published"])):
            errs.append(f"{w}.published: 日付でない")
    return errs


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
    return {"generated": doc.get("generated"), "missiles": doc["missiles"], "launchers": doc["launchers"],
            "images": images}


def main() -> int:
    errs = validate(load(), load_images(), cns_missile_keys())
    for e in errs[:50]:
        print(f"::error title=nk.specs::{e}")
    if not errs:
        print("nk/specs.json・nk/images.json：形は正しい")
    return 1 if errs else 0


if __name__ == "__main__":
    raise SystemExit(main())
