"""韓国軍だけが発表した弾道ミサイルの発射（nk/source/jcs.json）。防衛省の発表にも CNS の記録にも無い回を、手で足す表。

    load(path)                       -> （使える行, 誤りの文）。誤りのある行だけを飛ばす
    events(rows, have, launches, sites) -> （足す回, 足す発, 使わなかった行）

決まり：
- 防衛省の発表か CNS の記録に同じ発射が載ったら、そちらを使い、手の行は使わない（status.json の jcs_unused に出る。消してよい）。
- 同じ発射かどうかは、日付をまたいで数えた時刻の差（SAME_MINUTES 分まで）で見る。海域か発射地が食い違えば別の発射。
  時刻の無い回は、同じ日なら、発表の時刻が発射の直後かで見る（発表の時刻も無ければ同じ発射とする）。
  CNS だけの回は日付が 1 日ずれることがあるので、前後 1 日の同じ時刻・同じ海域も同じ発射とする。
- 同じ日の別の発射は、別の回（id の末尾が b・c…）として残し、status.json の jcs_same_day に出す（二重でないかを人が見る）。
- 誤りのある行は飛ばして公開を続け、status.json の jcs_errors に出す（nk-update が公開の後に失敗で知らせる）。
- 発射地の鍵（site）は、発表の地名が地点の表の名前と同じ時だけ書く（「元山一帯」を空港にしない）。
- 発数が「数発」なら shots は null で、発の行は 1 つだけ作る。弾種の名前は推定なので書かない。
標準ライブラリだけで動く。
"""
from __future__ import annotations

import datetime
import json
import math
import re
from pathlib import Path

from nk.schema import CLASSES, _TIME, _is_int, _is_num, _is_text, _is_url, _to_date

SRC = Path(__file__).resolve().parent / "source" / "jcs.json"
SAME_MINUTES, SLIP_KM = 30, 100
TOLD_AFTER = 180                     # 発表の時刻が発射からこの分数までなら、その発射の発表とみる
FIELDS = ("date", "time_jst", "time_text", "site", "site_text", "area_text", "shots", "min_shots", "shots_text", "kind_text", "kind_certain",
          "class", "apogee_km", "range_km", "announced_by", "checked", "sources")


def check_row(r, sites: dict | None = None) -> list[str]:
    """行 1 つの誤りの文。空なら合格。"""
    if not isinstance(r, dict):
        return ["行は dict で書く"]
    if set(r) != set(FIELDS):
        return [f"欄が違う（{'・'.join(sorted(map(str, set(r) ^ set(FIELDS))))}）"]
    errs = [f"{k} は実在する日" for k in ("date", "checked") if _to_date(r[k]) is None]
    if not isinstance(r["time_jst"], str) or not _TIME.fullmatch(r["time_jst"]):
        errs.append("time_jst は HH:MM（後から載った記録と突き合わせるのに要る）")
    errs += [f"{k} を書く" for k in ("time_text", "site_text", "shots_text", "kind_text", "announced_by") if not _is_text(r[k])]
    if r["area_text"] not in ("黄海", "日本海", "太平洋", None):
        errs.append("area_text は 黄海・日本海・太平洋 のどれかか null")
    if r["site"] is not None and (not isinstance(r["site"], str) or sites is not None and r["site"] not in sites):
        errs.append(f"site が地点の表に無い（{r['site']!r}）")
    if not _is_int(r["min_shots"]) or r["min_shots"] < 1 or r["shots"] is not None and (not _is_int(r["shots"]) or r["shots"] != r["min_shots"]):
        errs.append("min_shots は 1 以上の整数。shots は同じ数か null")
    if r["class"] is not None and r["class"] not in CLASSES or not isinstance(r["kind_certain"], bool):
        errs.append(f"class は {'・'.join(CLASSES)} のどれかか null、kind_certain は true か false")
    errs += [f"{k} は 0 以上の数か null" for k in ("apogee_km", "range_km") if r[k] is not None and not (_is_num(r[k]) and r[k] >= 0)]
    src = r["sources"]
    if not isinstance(src, list) or not all(isinstance(s, dict) and _is_text(s.get("name")) and _is_url(s.get("url")) for s in src) or len({s["url"] for s in src}) < 2:
        errs.append("sources は name と url の組を 2 つ以上")
    return errs


def check(rows, sites: dict | None = None) -> tuple[list[dict], list[str]]:
    """（使える行, 誤りの文）。誤りのある行だけを落とす。"""
    if not isinstance(rows, list):
        return [], ["jcs.json：rows は行の並び"]
    good, errs, seen = [], [], set()
    for i, r in enumerate(rows):
        bad = check_row(r, sites)
        if not bad and (r["date"], r["time_jst"]) in seen:
            bad = ["同じ日時が 2 度ある"]
        if bad:
            errs += [f"jcs.json の {i + 1} 行目（{r.get('date') if isinstance(r, dict) else '—'}）：{x}" for x in bad]
        else:
            seen.add((r["date"], r["time_jst"]))
            good.append(r)
    return good, errs


def load(path: Path = SRC, sites: dict | None = None) -> tuple[list[dict], list[str]]:
    """（使える行, 誤りの文）。読めなくても例外を出さない（ほかの記録の公開を止めない）。"""
    if not path.exists():
        return [], []
    try:
        rows = json.loads(path.read_text(encoding="utf-8")).get("rows")
    except (OSError, ValueError, AttributeError) as e:
        return [], [f"jcs.json を読めない（{type(e).__name__}）"]
    return check(rows, sites)


# ------------------------------------------------------------------ 時刻の差
def span(time: str | None, text: str | None = None) -> tuple[int, int] | None:
    """時刻の幅（分）。時刻が無くても「16時台」なら 16:00〜16:59。どちらも無ければ None。"""
    if time:
        h, m = time.split(":")
        return int(h) * 60 + int(m), int(h) * 60 + int(m)
    m = re.fullmatch(r"(\d{1,2})時台", text or "")
    return (int(m[1]) * 60, int(m[1]) * 60 + 59) if m else None


def gap(a: tuple[int, int] | None, b: tuple[int, int] | None, days: int = 0) -> int | None:
    """2 つの時刻の幅の間の分数（重なれば 0）。b は a の days 日後。"""
    if a is None or b is None:
        return None
    lo, hi = b[0] + days * 1440, b[1] + days * 1440
    return max(0, lo - a[1], a[0] - hi)


# ------------------------------------------------------------------ 同じ発射か
def _sea(text: str | None) -> str | None:
    """海域の向き。西（黄海）か東（日本海・東岸・太平洋）。"""
    t = text or ""
    return "西" if re.search("黄海|西岸|西側", t) else "東" if re.search("日本海|東岸|東側|太平洋|半島東", t) else None


def _far(site: dict | None, r: dict) -> bool:
    s = r["site"]
    if not site or s["lat"] is None:
        return False
    dy, dx = site["lat"] - s["lat"], (site["lon"] - s["lon"]) * math.cos(math.radians(site["lat"]))
    return math.hypot(dy, dx) * 111.2 > SLIP_KM


def _days(a: str, b: str) -> int:
    return (datetime.date.fromisoformat(b) - datetime.date.fromisoformat(a)).days


def same_event(j: dict, have: list[dict], launches: list[dict], sites: dict) -> str | None:
    """手の行 j と同じ発射が載っている回の id。無ければ None。"""
    by, t, site = {}, span(j["time_jst"]), sites.get(j["site"] or "")
    for r in launches:
        by.setdefault(r["event"], []).append(r)

    def told(e):
        """発表の時刻が、発射の直後か。時刻の載った発表が無ければ None。"""
        ds = [x["published_jst"] for x in e["editions"] if x["published_jst"]]
        return any(0 <= _days(j["date"], d[:10]) * 1440 + span(d[11:])[0] - t[0] <= TOLD_AFTER for d in ds) if ds else None

    slip = None
    for e in have:
        if abs(_days(j["date"], e["date"])) > 1:
            continue
        rows = by.get(e["id"], [])
        if not rows and e["date"] == j["date"] and told(e) is not False:
            return e["id"]
        for r in rows:
            other = _sea(r["impact"]["area_text"])
            if other and _sea(j["area_text"]) and other != _sea(j["area_text"]) or _far(site, r):
                continue
            n, rt = _days(j["date"], r["date"]), span(r["time_jst"]["v"], r["time_text"])
            g = gap(t, rt, n)
            if g is None and n == 0 and told(e) is not False or g is not None and g <= SAME_MINUTES:
                return e["id"]
            if g is not None and n and e["source"] == "cns" and gap(t, rt) <= SAME_MINUTES:
                slip = slip or e["id"]
    return slip


def events(rows: list[dict], have: list[dict], launches: list[dict], sites: dict) -> tuple[list[dict], list[dict], list[dict]]:
    out, shots, unused = [], [], []
    ids = {e["id"] for e in have}
    for j in sorted(rows, key=lambda r: (r["date"], r["time_jst"])):
        same = same_event(j, have, launches, sites)
        if same:
            unused.append({"date": j["date"], "time_jst": j["time_jst"], "event": same})
            continue
        eid = next(f"{j['date']}-{c}" for c in "abcdefghijklmnopqrstuvwxyz" if f"{j['date']}-{c}" not in ids)
        ids.add(eid)
        made = [_row(j, eid, i, sites.get(j["site"] or "")) for i in range(1, (j["shots"] or 1) + 1)]
        out.append({"id": eid, "date": j["date"], "shots": j["shots"], "min_shots": j["min_shots"], "mod_shots": None, "shots_text": j["shots_text"],
                    "cns_shots": None, "launches": [r["id"] for r in made],
                    "editions": [{"url": s["url"], "edition": None, "published_jst": None} for s in j["sources"]], "source": "jcs"})
        shots += made
    return out, shots, unused


def _row(j: dict, eid: str, seq: int, site: dict | None) -> dict:
    def km(v):
        return {"v": v, "basis": "jcs" if v is not None else None, "qual": None}
    first = j["time_jst"] if seq == 1 else None          # 発ごとの時刻は発表されない。1 発目だけに付ける
    return {
        "id": f"{eid}-{seq}", "event": eid, "seq": seq, "date": j["date"],
        "time_jst": {"v": first, "basis": "jcs" if first else None}, "time_text": j["time_text"],
        "kind": "ballistic", "kind_certain": j["kind_certain"], "kind_text": j["kind_text"],
        "missile": {"key": None, "id_basis": None, "class": j["class"], "class_basis": "jcs" if j["class"] else None, "text": None},
        # 発表は「〜一帯」までなので、地点の表の位置は推定
        "site": {"key": site["key"] if site else None, "lat": site["lat"] if site else None, "lon": site["lon"] if site else None,
                 "basis": "provisional" if site else None, "text": j["site_text"]},
        "bearing_deg": {"v": None, "basis": None}, "direction_text": None,
        "apogee_km": km(j["apogee_km"]), "range_km": km(j["range_km"]),
        "impact": {"lat": None, "lon": None, "basis": None, "area_text": j["area_text"], "eez": None},
        "irregular": None, "outcome": None,
        "sources": [{"org": f"{j['announced_by']}の発表（{s['name']}）", "url": s["url"], "edition": None} for s in j["sources"]],
    }
