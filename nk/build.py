"""北朝鮮の発射記録の公開データを作り直す。

    python -m nk.build

読むもの：
- nk/source/releases.jsonl：防衛省・内閣官房「北朝鮮のミサイル等関連情報」の発表（取ったままの本文、
  一覧の発射の日・発表時刻）
- nk/source/cns.json：CNS North Korea Missile Test Database の記録（nk.cns_import が写したもの）
- nk/source/mod_types.json：防衛省の表「北朝鮮による核実験・弾道ミサイル等発射事案」の弾種の書き写し（2019 年〜）
- nk/source/jcs.json：韓国軍だけが発表した発射の、手で足す表（nk.jcs）
- nk/sites.json：発射地点の表
- nk/specs.json・nk/images.json：弾種と発射台の諸元、参考画像の掲載元（nk.specs）

書くもの（docs/data/nk/）：
- launches.json：発 1 つに 1 行（nk.schema.validate_launch の形）
- events.json：回 1 件に 1 行（nk.schema.validate_event の形）。cns_shots は CNS の記録で同じ回に入る発の数
- crosscheck.json：防衛省の発表と CNS の記録の突き合わせ（回ごと）
- stats.json：癖の集計（母数つき）
- status.json：件数と範囲、表に無い鍵（unknown_keys）
- specs.json：諸元の表（公開用）
- signs2.json：発射の前後にあった出来事との突き合わせ（nk.signs の第 2 版）。材料（nk/source/signs/）の形が悪い時は書かず、
  理由を status.json の signs_errors に残す（ほかのファイルは作り直す）。signs.json は第 1 版の最後の結果で、もう書かない
- places.json：近い地点（5 km 以内）を 1 つにまとめた発射地。数える時に使う

決まり（所有者の決定、2026-12-16）：
- 防衛省の発表がある回は、その値を採る。発表に無い欄（発射地点の座標・方位・弾種）だけを、同じ発射の
  CNS の値で補い、出どころを cns にする。
- 弾種は防衛省の表が先、無ければ CNS。区分（class）は防衛省の表 → 決まった弾種の区分。防衛省の区分と CNS の弾種の
  区分が食い違う発は、弾種を null にして区分だけを防衛省の値にする。
- 防衛省の発表から発が 1 つも読めない回と、発表の発数より行が少ない回は、同じ回の残りの CNS の発で行を足す
  （発数は防衛省の値が先。防衛省の表の発数が発表と違う回は、表の値）。
- 防衛省の発表が手元に無い回（2019 年以前など）は CNS の記録から作り、出典を CNS と明記する。
- 防衛省の発数が下限しか分からない回（「少なくとも」「複数」・記載なし。防衛省の表が数を言い切った回は除く）は、防衛省の
  どの発とも時刻が APART_MINUTES 分以上離れた CNS の発を、別の斉射として残す。防衛省の数は mod_shots に残る。
- 防衛省にも CNS にも無く、韓国軍だけが発表した回は nk.jcs の表から足す（source は jcs）。
- 防衛省と CNS の値が食い違えば、どちらが正しいかは決めず、両方を crosscheck.json に並べる。

表に無い鍵（2026-12-22）：CNS の記録に、弾種の表（nk/specs.json）・地点の表（nk/sites.json）に無い鍵が来ても
止まらない。その発は弾種不明（missile.key が null）・発射地なし（site の key・座標が null）で載り、鍵と発の数を
status.json の unknown_keys（{"missiles": {鍵: 発の数}, "sites": {鍵: 発の数}}、鍵の名前順）に書く。表に足せば次の
組み立てで埋まる。定期の取り込み（nk-update.yml）は、公開の後にこの欄を見て失敗で知らせる。
"""
from __future__ import annotations

import collections
import datetime
import json
import math
import re
import statistics
from pathlib import Path

from nk.mod_collect import ORG as MOD_ORG, merge_editions
from nk.mod_parse import _STOP, half, parse_release
from nk import jcs as JCS
from nk import signs as SG
from nk import specs as SP
from nk.schema import validate_event, validate_launch

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "nk" / "source"
OUT = ROOT / "docs" / "data" / "nk"
R_EARTH = 6371.0
CNS_ORG = "CNS North Korea Missile Test Database"
CNS_URL = "https://www.nti.org/analysis/articles/cns-north-korea-missile-test-database/"
LANDING_JA = {"sea-of-japan": "日本海", "yellow-sea": "黄海", "pacific-ocean": "太平洋", "north-korea": "北朝鮮の領内"}
MATCH_MINUTES = 30
APART_MINUTES = 30                   # これ以上離れた発は、別の斉射
PLACE_KM = 5.0
WEEKDAYS = "月火水木金土日"


# ------------------------------------------------------------------ 計算
def impact_point(site: list[float], bearing: float, range_km: float) -> list[float]:
    """発射地点 [経度, 緯度] から方位・距離だけ大圏を進んだ点 [経度, 緯度]。"""
    lon, lat = (math.radians(v) for v in site)
    t, g = math.radians(bearing), range_km / R_EARTH
    lat2 = math.asin(math.sin(lat) * math.cos(g) + math.cos(lat) * math.sin(g) * math.cos(t))
    lon2 = lon + math.atan2(math.sin(t) * math.sin(g) * math.cos(lat), math.cos(g) - math.sin(lat) * math.sin(lat2))
    return [round(math.degrees(lon2), 4), round(math.degrees(lat2), 4)]


def _minutes(t: str | None) -> int | None:
    if not t:
        return None
    h, m = t.split(":")
    return int(h) * 60 + int(m)


def _shift(day: str, n: int) -> str:
    return (datetime.date.fromisoformat(day) + datetime.timedelta(days=n)).isoformat()


# ------------------------------------------------------------------ 読む
def load_releases(path: Path = SRC / "releases.jsonl") -> list[dict]:
    parsed = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        if rec.get("format") == "pdf":
            html = "<html><body>" + "".join(f"<p>{ln}</p>" for ln in pdf_paragraphs(rec.get("text", ""))) + "</body></html>"
        else:
            html = rec.get("html", "")
        r = parse_release(html, rec["url"])
        r["url"] = rec["url"]
        if rec.get("event_date"):
            r["event_date"] = rec["event_date"]
        r["published_jst"] = rec.get("published_jst")
        parsed.append(r)
    return parsed


def load_cns(path: Path = SRC / "cns.json") -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))["rows"]


def load_types(path: Path = SRC / "mod_types.json") -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))["rows"] if path.exists() else []


def load_shots(path: Path = SRC / "mod_types.json") -> dict[str, int]:
    """防衛省の表の発数のうち、発表の本文と違うもの（発射の日 → 発数）。"""
    if not path.exists():
        return {}
    return {r["date"]: r["shots"] for r in json.loads(path.read_text(encoding="utf-8")).get("shots") or []}


_PARA = re.compile(r"^(?:[0-9０-９]+[．.]|[①-⑳]|（お知らせ）|(?:令和|平成)\S+年)")


def pdf_paragraphs(text: str) -> list[str]:
    """PDF から取り出した本文の行を、段落につなぐ（紙の幅で折られた文は、折り目で数や語が切れている）。
    空の行と、番号（１．・①）で始まる行で段落を分ける。"""
    out, open_ = [], False
    for ln in text.replace("\x0c", "\n").splitlines():
        ln = " ".join(ln.split())
        if not ln:
            open_ = False
        elif open_ and not _PARA.match(ln):
            out[-1] += ln
        else:
            out.append(ln)
            open_ = bool(re.match(r"^(?:[0-9０-９]+[．.]|[①-⑳])", ln))
    return out


def load_sites(path: Path = ROOT / "nk" / "sites.json") -> dict:
    doc = json.loads(path.read_text(encoding="utf-8"))
    return {s["key"]: s for s in doc["sites"]}


# ------------------------------------------------------------------ 突き合わせ
def pair_days(mod_days: list[str], cns_days: list[str]) -> dict[str, str]:
    """防衛省の回の日 → CNS の日。同じ日を先に、残りは前後 1 日で 1 対 1 に組む。"""
    pairs, used = {}, set()
    cset = set(cns_days)
    for d in mod_days:
        if d in cset:
            pairs[d] = d
            used.add(d)
    for d in mod_days:
        if d in pairs:
            continue
        for c in (_shift(d, -1), _shift(d, 1)):
            if c in cset and c not in used:
                pairs[d] = c
                used.add(c)
                break
    return pairs


def apart(r: dict, c: dict) -> bool:
    """防衛省の発 r と CNS の発 c の時刻が、別の斉射と言えるほど離れているか。どちらかの時刻が分からなければ False。"""
    g = JCS.gap(JCS.span(r["time_jst"]["v"], r["time_text"]), JCS.span(c["time_jst"]))
    return g is not None and g >= APART_MINUTES


_SAID_TIME = re.compile(r"(\d{1,2})時(?:(\d{1,2})分|台)")


def said_times(text: str) -> list[tuple[int, int]]:
    """発表の本文が発射の時刻として挙げた時刻（「8時台」は 1 時間の幅）。対応の段落（総理には… など）より前の、発射を述べた行だけを見る。"""
    out = []
    for ln in half(text or "").splitlines():
        if _STOP.match(ln.strip()):
            break
        if "発射" in ln:
            out += [(int(h) * 60 + int(m or 0), int(h) * 60 + int(m or 59)) for h, m in _SAID_TIME.findall(ln)]
    return out


def telling(e: dict, c: dict, said: dict[str, dict]) -> list[dict]:
    """CNS の発 c と同じ時刻の発射を述べている、この回の防衛省の発表（editions の並び）。said は {URL: 読んだ発表}。"""
    t = JCS.span(c["time_jst"])
    return [x for x in e["editions"] if any(JCS.gap(s, t) < APART_MINUTES for s in said_times((said.get(x["url"]) or {}).get("text")))]


def at_least(e: dict) -> bool:
    """防衛省の発数が下限しか分からない回か。"""
    return e["shots"] is None or (e["shots_text"] or "").split("・")[-1].startswith("少なくとも")


def match_rows(rows: list[dict], cns: list[dict]) -> list[tuple[dict, dict | None]]:
    """同じ回の防衛省の発と CNS の発を組む。時刻が 30 分以内なら近い順に、時刻の無い発は残りを順に。
    「16時台」のように時間帯だけ分かる発は、はっきり時刻の違う CNS の発とは組まない。"""
    left = list(cns)
    out = []
    timed = [r for r in rows if r["time_jst"]["v"]]
    for r in timed:
        t = _minutes(r["time_jst"]["v"])
        best, bd = None, MATCH_MINUTES + 1
        for c in left:
            ct = _minutes(c["time_jst"])
            if ct is not None and abs(ct - t) < bd:
                best, bd = c, abs(ct - t)
        if best is not None:
            left.remove(best)
        out.append((r, best))
    for r in rows:
        if not r["time_jst"]["v"]:
            near = [c for c in left if not apart(r, c)]
            c = next((c for c in near if c["time_jst"] is None), near[0] if near else None)
            if c is not None:
                left.remove(c)
            out.append((r, c))
    out.sort(key=lambda p: p[0]["seq"])
    return out


def new_unknown() -> dict:
    """表に無い鍵を数える入れ物：{"missiles": {鍵: 発の数}, "sites": {鍵: 発の数}}。"""
    return {"missiles": collections.Counter(), "sites": collections.Counter()}


def known_missile(c: dict, known: set | None, unknown: dict | None) -> str | None:
    """CNS の行の弾種の鍵。弾種の表（nk/specs.json、known）に無い鍵は採らずに数え、None を返す。
    known が None なら、どの鍵も通す。"""
    key = c.get("missile") or None
    if key and known is not None and key not in known:
        if unknown is not None:
            unknown["missiles"][key] += 1
        return None
    return key


def known_site(c: dict, sites: dict, unknown: dict | None) -> dict | None:
    """CNS の行の発射地点。地点の表（nk/sites.json）に無い鍵は数え、None を返す（その発の発射地は空になる）。"""
    key = c.get("facility") or None
    site = sites.get(key or "")
    if key and site is None and unknown is not None:
        unknown["sites"][key] += 1
    return site


def fill_from_cns(row: dict, c: dict, sites: dict, known: set | None = None, unknown: dict | None = None) -> None:
    """防衛省の発に無い欄（弾種・発射地点・方位・最高高度・飛距離・成否）だけを CNS で補う（出どころ cns）。
    表に無い弾種・地点の鍵は補わず、unknown に数える。"""
    if c.get("missile") and row["missile"]["key"] is None:
        key = known_missile(c, known, unknown)
        if key:
            row["missile"].update({"key": key, "id_basis": "cns"})
    site = known_site(c, sites, unknown) if row["site"]["lat"] is None else None
    if site:
        row["site"].update({"key": site["key"], "lat": site["lat"], "lon": site["lon"], "basis": "cns"})
    if c.get("bearing_deg") is not None and row["bearing_deg"]["v"] is None:
        row["bearing_deg"] = {"v": c["bearing_deg"] % 360, "basis": "cns"}
    for f in ("apogee_km", "range_km"):
        if row[f]["v"] is None and c.get(f) is not None:
            row[f] = {"v": c[f], "basis": "cns", "qual": None}
    if row["outcome"] is None and c.get("outcome"):
        row["outcome"] = c["outcome"]


def add_impact(row: dict) -> None:
    s, b, rng = row["site"], row["bearing_deg"]["v"], row["range_km"]["v"]
    if row["impact"]["lat"] is None and s["lat"] is not None and b is not None and rng:
        lon, lat = impact_point([s["lon"], s["lat"]], b, rng)
        # 推定の値（provisional）から計算した落下点は、それ自体も推定
        guess = "provisional" in (row["bearing_deg"]["basis"], row["range_km"]["basis"])
        row["impact"].update({"lat": lat, "lon": lon, "basis": "provisional" if guess else "computed"})


# ------------------------------------------------------------------ 推定（所有者の了解、2026-12-16）
DIRECTION_DEG = {"北": 0, "北北東": 22.5, "北東": 45, "東北東": 67.5, "東": 90, "東南東": 112.5, "南東": 135,
                 "南南東": 157.5, "南": 180, "南南西": 202.5, "南西": 225, "西南西": 247.5, "西": 270,
                 "西北西": 292.5, "北西": 315, "北北西": 337.5}
MIN_SAMPLES = 3


def estimate_rules(launches: list[dict], specs: dict | None = None) -> dict:
    """推定の物差しを作る：弾種ごとの飛距離の中央値と、通常の軌道の「飛距離÷最高高度」の中央値（推定でない値から）、
    諸元の射程（実績の飛距離があればそれ、無ければ範囲の小さい側。specs は nk/specs.json）。"""
    by_missile = collections.defaultdict(list)
    ratios = []
    for r in launches:
        rng, apo = r["range_km"], r["apogee_km"]
        if rng["v"] and rng["basis"] != "provisional" and r["outcome"] != "failure" and r["missile"]["key"]:
            by_missile[r["missile"]["key"]].append(rng["v"])
        if (rng["v"] and apo["v"] and "provisional" not in (rng["basis"], apo["basis"])
                and not r["irregular"]):
            ratios.append(rng["v"] / apo["v"])
    by_spec = {}
    for m in (specs or {}).get("missiles", []):
        got = SP.estimate_range(m)
        if got:
            by_spec[m["key"]] = got
    return {"range_by_missile": {k: (statistics.median(v), len(v)) for k, v in by_missile.items()
                                 if len(v) >= MIN_SAMPLES},
            "range_by_spec": by_spec,
            "range_per_apogee": (round(statistics.median(ratios), 1), len(ratios)) if ratios else None}


def estimate(row: dict, rules: dict) -> str | None:
    """欠けた値を推定で埋める（出どころ provisional、qual に方法と母数）。失敗した発と衛星打上げは推定しない。
    飛距離の順：弾種の実績の中央値 → 諸元の射程（落下の海域の記載がある発だけ）→ 最高高度×比。
    飛距離を埋めた規則の名を返す。"""
    if row["outcome"] == "failure" or row["kind"] == "slv":
        return None
    if row["bearing_deg"]["v"] is None and row["site"]["lat"] is not None:
        d = (row["direction_text"] or "").replace("方向", "")
        if d in DIRECTION_DEG:
            row["bearing_deg"] = {"v": DIRECTION_DEG[d], "basis": "provisional"}
    rng, apo = row["range_km"], row["apogee_km"]
    ratio = rules["range_per_apogee"]
    used = None
    if rng["v"] is None:
        key = row["missile"]["key"] or ""
        med = rules["range_by_missile"].get(key)
        spec = rules.get("range_by_spec", {}).get(key)
        if med:
            row["range_km"] = {"v": round(med[0]), "basis": "provisional", "qual": f"弾種の実績の中央値（n={med[1]}）"}
            used = "missile_median"
        elif spec and row["impact"].get("area_text"):
            # 諸元は能力の値なので、落ちた海域の記載がある（どこかまで飛んだと分かる）発にだけ使う
            row["range_km"] = {"v": round(spec[0]), "basis": "provisional", "qual": f"諸元の射程（{spec[1]}、nk/specs.json）"}
            used = "spec_flown" if spec[1] == "実績" else "spec_low"
        elif apo["v"] and not row["irregular"] and ratio:
            row["range_km"] = {"v": round(apo["v"] * ratio[0]), "basis": "provisional",
                               "qual": f"最高高度×{ratio[0]}（通常の軌道の中央値、n={ratio[1]}）"}
            used = "apogee_ratio"
    if apo["v"] is None and row["range_km"]["v"] and ratio:
        if row["irregular"]:
            row["apogee_km"] = {"v": min(50, round(row["range_km"]["v"] / ratio[0])), "basis": "provisional",
                                "qual": "変則軌道の仮の高さ（50 km まで）"}
        else:
            row["apogee_km"] = {"v": round(row["range_km"]["v"] / ratio[0]), "basis": "provisional",
                                "qual": f"飛距離÷{ratio[0]}（通常の軌道の中央値、n={ratio[1]}）"}
    return used


def cns_row(c: dict, eid: str, seq: int, sites: dict, known: set | None = None, unknown: dict | None = None) -> dict:
    """CNS の記録から発の行を作る。表に無い弾種・地点の鍵は採らず（弾種不明・発射地なし）、unknown に数える。"""
    site = known_site(c, sites, unknown)
    missile = known_missile(c, known, unknown)
    row = {
        "id": f"{eid}-{seq}", "event": eid, "seq": seq, "date": c["date"],
        "time_jst": {"v": c["time_jst"], "basis": "cns" if c["time_jst"] else None},
        "time_text": None,
        "kind": "slv" if c.get("missile_type") == "SLV" else "ballistic",
        "kind_certain": True, "kind_text": c.get("missile_name"),
        "missile": {"key": missile, "id_basis": "cns" if missile else None, "class": None, "class_basis": None,
                    "text": None},
        "site": {"key": site["key"] if site else None, "lat": site["lat"] if site else None,
                 "lon": site["lon"] if site else None, "basis": "cns" if site else None,
                 "text": site["name_ja"] if site else None},
        "bearing_deg": {"v": c["bearing_deg"] % 360 if c.get("bearing_deg") is not None else None,
                        "basis": "cns" if c.get("bearing_deg") is not None else None},
        "direction_text": None,
        "apogee_km": {"v": c.get("apogee_km"), "basis": "cns" if c.get("apogee_km") is not None else None, "qual": None},
        "range_km": {"v": c.get("range_km"), "basis": "cns" if c.get("range_km") is not None else None, "qual": None},
        "impact": {"lat": None, "lon": None, "basis": None,
                   "area_text": LANDING_JA.get(c.get("landing") or ""), "eez": None},
        "irregular": True if c.get("maneuver") else None,
        "outcome": c.get("outcome"),
        "sources": [{"org": CNS_ORG, "url": CNS_URL, "edition": None}],
    }
    add_impact(row)
    return row


def table_shots(e: dict, rows: list[dict], shots: int) -> list[dict]:
    """防衛省の表の発数（後の分析で確定した数）を回の発数にする。発表の言い方は shots_text に残る。
    行の方が多ければ、値（時刻・最高高度・飛距離）の少ない行から落とす。"""
    e["shots"] = e["min_shots"] = e["mod_shots"] = shots
    def known(r):
        return sum(r[f]["v"] is not None for f in ("time_jst", "apogee_km", "range_km"))
    keep = sorted(sorted(rows, key=lambda r: (-known(r), r["seq"]))[:shots], key=lambda r: r["seq"])
    return keep


def add_cns_rows(e: dict, rows: list[dict], left: list[dict], sites: dict, known: set | None, unknown: dict,
                 fixed: bool = False, said: dict[str, dict] | None = None) -> list[dict]:
    """防衛省の発表から読めた行（rows）が足りない回に、同じ回の残りの CNS の発（left）で行を足す（出典は両方）。
    - 行が 1 つも無い回：発数は防衛省の値が先で、数の値があればそれを超えて作らない。発数の記載が無ければ行の数。
    - 行がある回：発数が数で分かっている時だけ、その数まで足す。「少なくとも N 発」で残りの方が多い時は足さない。
    - 発数が下限しか分からない回（fixed でない）は、どの発とも時刻のはっきり違う残りの発を、数にかかわらず足す。
      その時刻の発射を述べた防衛省の発表があれば、それも出典に入れ、種別の言い方を合わせる。無ければ出典は CNS だけ。
    種別の言い方（kind_certain・kind_text）は発表に合わせる。行は時刻の順に番号を付け直す。"""
    if rows and e["shots"] is None:
        room = 0
    else:
        room = None if e["shots"] is None else max(0, e["shots"] - len(rows))
        if rows and at_least(e) and len(left) > room:
            room = 0                   # どの発がその数に入るかを発表が決めていない
    left = sorted(left, key=lambda c: (c["time_jst"] or "", c["series"]))
    left, rest = left[:room], left[room:] if room is not None else []
    # 時刻も時間帯も分からない発があれば、残りがその発かもしれないので足さない
    timed = all(JCS.span(r["time_jst"]["v"], r["time_text"]) for r in rows)
    other = [c for c in rest if c["time_jst"] and all(apart(r, c) for r in rows)] if rows and timed and not fixed and at_least(e) else []
    mod = [{"org": MOD_ORG, "url": x["url"], "edition": x["edition"]} for x in e["editions"]]
    empty = not rows
    for c in left:
        r = cns_row(dict(c, date=e["date"]), e["id"], len(rows) + 1, sites, known, unknown)
        r["sources"] = mod + r["sources"]
        if e["said_kind"] and r["kind"] == "ballistic":
            r.update(e["said_kind"])
        rows = rows + [r]
    for c in other:
        r = cns_row(dict(c, date=e["date"]), e["id"], len(rows) + 1, sites, known, unknown)
        told = telling(e, c, said or {})
        r["sources"] = [{"org": MOD_ORG, "url": x["url"], "edition": x["edition"]} for x in told] + r["sources"]
        words = next((said[x["url"]]["said_kind"] for x in reversed(told) if said[x["url"]].get("said_kind")), None)
        if words and r["kind"] == "ballistic":
            r.update(words)
        rows = rows + [r]
    if e["shots"] is not None and len(rows) > e["shots"]:
        e["shots"] = None
    e["min_shots"] = max(e["min_shots"], len(rows))
    rows = sorted(rows, key=lambda r: (r["time_jst"]["v"] is None, r["date"], r["time_jst"]["v"] or "", r["seq"]))
    for i, r in enumerate(rows, start=1):
        r.update({"seq": i, "id": f"{e['id']}-{i}"})
    e["launches"] = [r["id"] for r in rows]
    if empty and rows and e["shots"] is None:
        e["min_shots"] = max(len(rows), e["min_shots"])
        if e["shots_text"] is None:
            e["shots"] = e["min_shots"]
    return rows


# ------------------------------------------------------------------ 弾種と区分
def apply_types(launches: list[dict], types: list[dict], specs: dict | None) -> tuple[list[dict], dict]:
    """防衛省の弾種の表（types）を発に当て、弾種と区分を決める。時刻のある行はその日・その時刻の発、無い行はその日の
    発（防衛省の発表のある日は、発表に載った発）。返すのは（どの発にも当たらなかった行, {発の id: 防衛省の値で退けた CNS の弾種の鍵}）。"""
    cls = {m["key"]: m.get("class") for m in (specs or {}).get("missiles") or []}
    by_day = collections.defaultdict(list)
    for r in launches:
        by_day[r["date"]].append(r)
    unmatched, dropped = [], {}
    for t in types:
        day = by_day.get(t["date"], [])
        # 時刻の無い行は、防衛省の発表のある日なら、発表に載った発だけに当てる（CNS だけにある斉射には当てない）
        said = [r for r in day if any(s["org"] == MOD_ORG for s in r["sources"])]
        hit = (said or day) if t["time"] is None else [r for r in day if r["time_jst"]["v"] == t["time"]]
        if not hit:
            unmatched.append({k: t[k] for k in ("date", "time", "text")})
        for r in hit:
            m = r["missile"]
            was = m["key"]
            m["text"] = t["text"]
            if t["class"]:
                m.update({"class": t["class"], "class_basis": "official"})
            if t["key"]:
                m.update({"key": t["key"], "id_basis": "official"})
            elif was and t["class"] and cls.get(was) and cls[was] != t["class"]:
                m.update({"key": None, "id_basis": None})
            if was and m["key"] != was:
                dropped[r["id"]] = was
    for r in launches:
        m = r["missile"]
        if m["class"] is None and cls.get(m["key"]):
            m.update({"class": cls[m["key"]], "class_basis": "cns"})
    return unmatched, dropped


# ------------------------------------------------------------------ 発射地のまとまり
def distance_km(a: dict, b: dict) -> float:
    la, lb = math.radians(a["lat"]), math.radians(b["lat"])
    h = (math.sin((lb - la) / 2) ** 2
         + math.cos(la) * math.cos(lb) * math.sin(math.radians(b["lon"] - a["lon"]) / 2) ** 2)
    return 2 * R_EARTH * math.asin(math.sqrt(h))


def places(launches: list[dict], sites: dict) -> list[dict]:
    """発射に使われた地点どうしで、5 km 以内でつながる物を 1 つにまとめる。発の無い地点は 1 つで 1 まとまり。
    鍵・名前・座標は、発の数が一番多い地点の物（同数なら鍵の順）。"""
    shots = collections.Counter(r["site"]["key"] for r in launches if r["site"]["key"])
    left = sorted(sites)
    out = []
    while left:
        group = [left.pop(0)]
        for k in group:                       # つながる地点を足しながら回す
            near = [x for x in left if shots[k] and shots[x] and distance_km(sites[k], sites[x]) <= PLACE_KM]
            group += near
            left = [x for x in left if x not in near]
        top = sites[min(group, key=lambda k: (-shots[k], k))]
        out.append({"key": top["key"], "name": top["name_ja"], "lat": top["lat"], "lon": top["lon"], "sites": sorted(group)})
    return sorted(out, key=lambda p: p["key"])


# ------------------------------------------------------------------ 作る
def build(parsed: list[dict], cns: list[dict], sites: dict, specs: dict | None = None,
          types: list[dict] | None = None, shots: dict[str, int] | None = None, jcs: list[dict] | None = None) -> dict:
    mod_events = merge_editions(parsed)
    cns_by_day = collections.defaultdict(list)
    month_only = []
    for c in cns:
        if len(c["date"]) != 10:
            # 1980〜90 年代の一部は日付が月までしか無い。回にできないので、件数と月だけを status に出す
            month_only.append(c["date"])
            continue
        cns_by_day[c["date"]].append(c)
    mod_days = [e["date"] for e in mod_events]
    pairs = pair_days(mod_days, sorted(cns_by_day))
    first_mod_day = min(mod_days) if mod_days else "9999"
    # 弾種の表（specs）を渡された時だけ、表に無い弾種の鍵を落とす。表に無い鍵は止めずに数えて返す
    known = None if specs is None else {m["key"] for m in specs.get("missiles") or []}
    unknown = new_unknown()

    events, launches, cross = [], [], []
    for e in mod_events:
        rows = e.pop("rows")
        if e["date"] in (shots or {}):
            rows = table_shots(e, rows, shots[e["date"]])
        cday = pairs.get(e["date"])
        cs = cns_by_day.get(cday, []) if cday else []
        said = {k: e[k] for k in ("id", "date", "shots", "min_shots", "editions")}
        pairs_here = match_rows(rows, cs)
        for r, c in pairs_here:
            if c:
                fill_from_cns(r, c, sites, known, unknown)
            add_impact(r)
        used = [id(c) for _, c in pairs_here if c]
        own = {id(r) for r in rows}
        rows = add_cns_rows(e, rows, [c for c in cs if id(c) not in used], sites, known, unknown,
                            fixed=e["date"] in (shots or {}), said={r["url"]: r for r in parsed})
        cross.append(_compare(said, [r for r in rows if id(r) in own], cday, cs))   # 防衛省の値だけを CNS と比べる
        e.pop("said_kind")
        e["cns_shots"] = len(cs) or None
        e["source"] = "mod"
        events.append(e)
        launches.extend(rows)

    paired_cns_days = set(pairs.values())
    for day in sorted(cns_by_day):
        if day in paired_cns_days:
            continue
        cs = sorted(cns_by_day[day], key=lambda c: (c["time_jst"] or "", c["series"]))
        eid = f"{day}-a"
        rows = [cns_row(c, eid, i, sites, known, unknown) for i, c in enumerate(cs, start=1)]
        events.append({"id": eid, "date": day, "shots": len(rows), "min_shots": len(rows), "mod_shots": None, "shots_text": None,
                       "cns_shots": len(rows), "launches": [r["id"] for r in rows],
                       "editions": [{"url": CNS_URL, "edition": None, "published_jst": None}], "source": "cns"})
        launches.extend(rows)
        if day >= first_mod_day:
            cross.append({"date": day, "status": "CNS のみ", "mod": None,
                          "cns": {"date": day, "shots": len(cs)}, "diffs": []})

    unmatched, dropped = apply_types(launches, types or [], specs)
    for r in launches:
        if r["id"] in dropped:
            x = next((x for x in cross if x["mod"] and x["mod"]["event"] == r["event"]), None)
            if x:
                x["diffs"].append({"field": "missile", "seq": r["seq"], "mod": r["missile"]["key"] or r["missile"]["class"],
                                   "cns": dropped[r["id"]]})
                if x["status"] == "一致":
                    x["status"] = "値の差"

    more, more_rows, unused = JCS.events(jcs or [], events, launches, sites)
    same_day = [{"date": e["date"], "event": e["id"], "others": [x["id"] for x in events if x["date"] == e["date"]]}
                for e in more if any(x["date"] == e["date"] for x in events)]
    events += more
    launches += more_rows

    rules = estimate_rules(launches, specs)
    by_rule = collections.Counter()
    for r in launches:
        used = estimate(r, rules)
        if used:
            by_rule[used] += 1
        add_impact(r)

    events.sort(key=lambda e: e["id"])
    launches.sort(key=lambda r: (r["event"], r["seq"]))
    cross.sort(key=lambda x: x["date"])
    return {"events": events, "launches": launches, "crosscheck": cross, "month_only": month_only,
            "mod_types_unmatched": unmatched, "jcs_unused": unused, "jcs_same_day": same_day, "places": places(launches, sites),
            "unknown_keys": {k: dict(sorted(unknown[k].items())) for k in ("missiles", "sites")},
            "range_by_rule": {k: by_rule.get(k, 0) for k in ("missile_median", "spec_flown", "spec_low", "apogee_ratio")},
            "rules": {"range_by_missile": {k: {"median_km": v[0], "n": v[1]} for k, v in rules["range_by_missile"].items()},
                      "range_by_spec": {k: {"km": v[0], "from": v[1]} for k, v in sorted(rules["range_by_spec"].items())},
                      "range_per_apogee": ({"ratio": rules["range_per_apogee"][0], "n": rules["range_per_apogee"][1]}
                                           if rules["range_per_apogee"] else None)}}


def _compare(e: dict, rows: list[dict], cday: str | None, cs: list[dict]) -> dict:
    out = {"date": e["date"], "mod": {"event": e["id"], "shots": e["shots"], "min_shots": e["min_shots"],
                                       "editions": [x["url"] for x in e["editions"]]},
           "cns": {"date": cday, "shots": len(cs)} if cday else None, "diffs": []}
    if not cday:
        out["status"] = "防衛省のみ"
        return out
    if e["shots"] is not None and e["shots"] != len(cs):
        out["diffs"].append({"field": "shots", "mod": e["shots"], "cns": len(cs)})
    elif e["shots"] is None and len(cs) < e["min_shots"]:
        out["diffs"].append({"field": "shots", "mod": f">={e['min_shots']}", "cns": len(cs)})
    for r, c in match_rows([json.loads(json.dumps(r)) for r in rows], cs):
        if not c:
            continue
        for field, mv, cv, tol in (
                ("time_jst", _minutes(r["time_jst"]["v"]), _minutes(c["time_jst"]), 0),
                ("apogee_km", r["apogee_km"]["v"], c.get("apogee_km"), None),
                ("range_km", r["range_km"]["v"], c.get("range_km"), None)):
            if mv is None or cv is None:
                continue
            lim = tol if tol is not None else max(10, 0.1 * mv)
            if abs(mv - cv) > lim:
                show = (r["time_jst"]["v"], c["time_jst"]) if field == "time_jst" else (mv, cv)
                out["diffs"].append({"field": field, "seq": r["seq"], "mod": show[0], "cns": show[1]})
    kinds = {d["field"] for d in out["diffs"]}
    if cday != e["date"]:
        out["status"] = "日付の差"
    elif "shots" in kinds:
        out["status"] = "発数の差"
    elif kinds:
        out["status"] = "値の差"
    else:
        out["status"] = "一致"
    return out


# ------------------------------------------------------------------ 集計
def stats(events: list[dict], launches: list[dict]) -> dict:
    by_year = collections.defaultdict(lambda: {"events": 0, "shots": 0, "mod": 0, "cns": 0, "jcs": 0})
    for e in events:
        y = by_year[e["date"][:4]]
        y["events"] += 1
        y["shots"] += e["shots"] if e["shots"] is not None else e["min_shots"]
        y[e["source"]] += 1
    hours = [0] * 24
    for r in launches:
        if r["time_jst"]["v"]:
            hours[int(r["time_jst"]["v"][:2])] += 1
    weekdays = [0] * 7
    for e in events:
        weekdays[datetime.date.fromisoformat(e["date"]).weekday()] += 1
    per_event = collections.Counter(e["shots"] if e["shots"] is not None else f">={e['min_shots']}" for e in events)
    days = sorted({e["date"] for e in events})
    gaps = [(datetime.date.fromisoformat(b) - datetime.date.fromisoformat(a)).days for a, b in zip(days, days[1:])]
    sites = collections.Counter(r["site"]["key"] for r in launches if r["site"]["key"])
    return {
        "by_year": dict(sorted(by_year.items())),
        "hour_jst": {"counts": hours, "n": sum(hours), "missing": len(launches) - sum(hours)},
        "weekday": {"labels": list(WEEKDAYS), "counts": weekdays, "n": len(events)},
        "shots_per_event": {"counts": {str(k): v for k, v in sorted(per_event.items(), key=lambda kv: str(kv[0]))},
                            "n": len(events)},
        "days_between_events": {"median": statistics.median(gaps) if gaps else None,
                                "quartiles": statistics.quantiles(gaps, n=4) if len(gaps) >= 4 else None,
                                "n": len(gaps)},
        "sites": {"counts": dict(sites.most_common()), "n": sum(sites.values()),
                  "missing": len(launches) - sum(sites.values())},
    }


def unknown_text(unknown_keys: dict) -> str:
    """表に無い鍵を 1 行で言う（「弾種 zz-new（2 発）・地点 zz-site（1 発）」）。無ければ空の文字列。"""
    parts = []
    for group, name in (("missiles", "弾種"), ("sites", "地点")):
        for key, n in (unknown_keys.get(group) or {}).items():
            parts.append(f"{name} {key}（{n} 発）")
    return "・".join(parts)


def signs(src: Path, events: list[dict], launches: list[dict], before: Path | None = None) -> tuple[dict | None, list[str]]:
    """signs2.json の中身と、作れなかった理由。材料が悪くても例外を出さない（発射の記録の公開を止めない）。
    before は前の signs2.json（見つける力を引き継ぐ。無い・読めない時は計算する）。"""
    try:
        source = SG.load(src / "signs")
        day = {e["id"]: e["date"] for e in events}
        classes = collections.defaultdict(set)
        for r in launches:
            classes[r["missile"]["class"] or "_none"].add(day[r["event"]])
        try:
            old = json.loads(before.read_text(encoding="utf-8")) if before else None
        except (OSError, ValueError):
            old = None
        return SG.count(source, list(day.values()), classes, old), []
    except SG.BadSource as e:
        return None, e.errors
    except Exception as e:  # noqa: BLE001 - 出来事の数えの失敗で、発射の記録の公開を止めない
        return None, [f"{type(e).__name__}: {e}"]


def main(src: Path | None = None, out: Path | None = None) -> int:
    """公開データを作り直す。src（写しの置き場）と out（出力先）は試験用で、省けば nk/source と docs/data/nk。
    cns.json に弾種の表・地点の表に無い鍵があっても止まらない（その発は弾種不明・発射地なしで載り、
    鍵と発の数を status.json の unknown_keys に書く）。"""
    src, out = src or SRC, out or OUT
    spec_doc, images = SP.load(), SP.load_images()
    errs = [f"nk/specs.json: {x}" for x in SP.validate(spec_doc, images)]
    sites = load_sites()
    # 手の表の書き誤りでは止めない。誤りのある行だけを飛ばし、理由を status.json に残す
    jcs, jcs_errs = JCS.load(src / "jcs.json", sites)
    data = build(load_releases(src / "releases.jsonl"), load_cns(src / "cns.json"), sites, spec_doc,
                 load_types(src / "mod_types.json"), load_shots(src / "mod_types.json"), jcs)
    for e in data["events"]:
        errs += [f"{e['id']}: {x}" for x in validate_event({k: v for k, v in e.items() if k != "source"})]
    for r in data["launches"]:
        errs += [f"{r['id']}: {x}" for x in validate_launch(r)]
    if errs:
        for x in errs[:20]:
            print(f"::error title=nk.build::{x}")
        return 1
    out.mkdir(parents=True, exist_ok=True)

    def write(name, obj):
        (out / name).write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")

    write("events.json", data["events"])
    write("launches.json", data["launches"])
    write("crosscheck.json", data["crosscheck"])
    write("stats.json", stats(data["events"], data["launches"]))
    write("specs.json", SP.public(spec_doc, images))
    write("places.json", {"places": data["places"]})
    sign_doc, sign_errs = signs(src, data["events"], data["launches"], out / "signs2.json")
    if sign_doc:
        write("signs2.json", sign_doc)
    st = collections.Counter(x["status"] for x in data["crosscheck"])
    write("status.json", {
        "events": len(data["events"]), "launches": len(data["launches"]),
        "first": data["events"][0]["date"] if data["events"] else None,
        "last": data["events"][-1]["date"] if data["events"] else None,
        "events_by_source": dict(collections.Counter(e["source"] for e in data["events"])),
        "crosscheck": dict(st),
        "cns_month_only": {"count": len(data["month_only"]), "months": sorted(set(data["month_only"]))},
        "estimates": {
            "range_km": sum(1 for r in data["launches"] if r["range_km"]["basis"] == "provisional"),
            "range_km_by_rule": data["range_by_rule"],
            "apogee_km": sum(1 for r in data["launches"] if r["apogee_km"]["basis"] == "provisional"),
            "bearing_deg": sum(1 for r in data["launches"] if r["bearing_deg"]["basis"] == "provisional"),
            "impact": dict(collections.Counter(r["impact"]["basis"] or "なし" for r in data["launches"])),
            "rules": data["rules"],
        },
        "unknown_keys": data["unknown_keys"],
        "mod_types_unmatched": data["mod_types_unmatched"],
        "jcs_unused": data["jcs_unused"],
        "jcs_same_day": data["jcs_same_day"],
        "jcs_errors": jcs_errs,
        "signs_errors": sign_errs,
    })
    print(f"回 {len(data['events'])}・発 {len(data['launches'])}・突き合わせ {dict(st)}")
    said = unknown_text(data["unknown_keys"])
    if said:
        print(f"表に無い鍵：{said}")
    if jcs_errs:
        print(f"韓国軍の表の行を飛ばした：{jcs_errs[0]}")
    if sign_errs:
        print(f"signs2.json は前のまま：{sign_errs[0]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
