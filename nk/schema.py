"""発射記録の形を確かめる。

記録は 2 種類。発 1 つ＝1 行（launch）と、同じ日・同じ発表の束＝回 1 件（event）。
欄の意味は docs/data/nk/meta.json に書く。

    validate_launch(row) -> list[str]
    validate_event(ev)   -> list[str]

どちらも誤りの文の一覧を返す。空なら合格。渡された dict は書き換えない。
欄は LAUNCH_FIELDS・EVENT_FIELDS・NESTED_FIELDS にあるものがすべて必須で、
それ以外の欄は誤りにする（綴りの間違いを拾う）。欄を足すときはこの表を直す。
標準ライブラリだけで動く。
"""
from __future__ import annotations

import datetime
import math
import re
from urllib.parse import urlsplit

# 値の出どころ
BASIS = ("published", "figure", "computed", "provisional", "cns", "jcs")
# 弾種の同定の出どころ
ID_BASIS = ("official", "dprk", "hq", "cns")

# 弾種の区分と、その出どころ（official＝防衛省の弾種の表、cns＝CNS の同定した弾種の区分、jcs＝韓国軍の発表）
CLASSES = ("SRBM", "MRBM", "IRBM", "ICBM", "SLBM", "HGV", "SLV")
CLASS_BASIS = ("official", "cns", "jcs")

KINDS = ("ballistic", "slv")
EEZ = ("内", "外", "不明", None)
OUTCOMES = ("success", "failure", None)

LAUNCH_FIELDS = (
    "id", "event", "seq", "date", "time_jst", "time_text",
    "kind", "kind_certain", "kind_text", "missile", "site",
    "bearing_deg", "direction_text", "apogee_km", "range_km", "impact",
    "irregular", "outcome", "sources",
)
EVENT_FIELDS = (
    "id", "date", "shots", "min_shots", "mod_shots", "shots_text", "cns_shots", "launches", "editions",
)
# 入れ子の欄。sources・editions は並びの 1 件ごとの欄
NESTED_FIELDS = {
    "time_jst": ("v", "basis"),
    "missile": ("key", "id_basis", "class", "class_basis", "text"),
    "site": ("key", "lat", "lon", "basis", "text"),
    "bearing_deg": ("v", "basis"),
    "apogee_km": ("v", "basis", "qual"),
    "range_km": ("v", "basis", "qual"),
    "impact": ("lat", "lon", "basis", "area_text", "eez"),
    "sources": ("org", "url", "edition"),
    "editions": ("url", "edition", "published_jst"),
}

_TIME = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_EVENT_ID = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2})-[a-z]+")
_DATETIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}")


def _is_num(x) -> bool:
    return (isinstance(x, (int, float)) and not isinstance(x, bool)
            and math.isfinite(x))


def _is_int(x) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


def _is_text(x) -> bool:
    return isinstance(x, str) and x.strip() != ""


def _to_date(x):
    """YYYY-MM-DD の実在する日なら date、そうでなければ None。"""
    if not isinstance(x, str) or not _DATE.fullmatch(x):
        return None
    try:
        return datetime.date.fromisoformat(x)
    except ValueError:
        return None


def _event_date(x):
    """回の id（YYYY-MM-DD-a）の日付。形が違うか実在しない日なら None。"""
    if not isinstance(x, str):
        return None
    m = _EVENT_ID.fullmatch(x)
    return _to_date(m.group(1)) if m else None


def _is_datetime(x) -> bool:
    if not isinstance(x, str) or not _DATETIME.fullmatch(x):
        return False
    try:
        datetime.datetime.strptime(x, "%Y-%m-%dT%H:%M")
    except ValueError:
        return False
    return True


def _is_url(x) -> bool:
    if not isinstance(x, str) or x != x.strip():
        return False
    try:
        parts = urlsplit(x)
    except ValueError:
        return False
    return parts.scheme in ("http", "https") and parts.netloc != ""


def _keys(obj: dict, fields, errs: list, where: str = "") -> None:
    """欄の欠けと、表に無い欄を見る。"""
    for key in fields:
        if key not in obj:
            errs.append(f"{where}{key}：欄が無い")
    for key in obj:
        if key not in fields:
            errs.append(f"{where}{key}：表に無い欄")


def _opt_text(obj: dict, key: str, errs: list, where: str = "") -> None:
    if key in obj and obj[key] is not None and not isinstance(obj[key], str):
        errs.append(f"{where}{key}：文字列か null")


def _basis(name: str, basis, has_value: bool, errs: list, what: str = "値") -> None:
    """出どころの語、値があるのに出どころが無い、値が無いのに出どころがある、を見る。"""
    if basis is not None and not (isinstance(basis, str) and basis in BASIS):
        errs.append(f"{name}.basis：{'・'.join(BASIS)} のどれかか null（{basis!r}）")
    elif has_value and basis is None:
        errs.append(f"{name}：{what}があるのに basis が無い")
    elif not has_value and basis is not None:
        errs.append(f"{name}：{what}が null なのに basis がある")


def _valued(row: dict, key: str, errs: list, check) -> None:
    """{"v": 値, "basis": 出どころ} の形の欄。高度・距離は qual（原文の言い回し）も持つ。"""
    if key not in row:
        return
    cell = row[key]
    if not isinstance(cell, dict):
        errs.append(f"{key}：{'・'.join(NESTED_FIELDS[key])} を持つ形で書く")
        return
    _keys(cell, NESTED_FIELDS[key], errs, f"{key}.")
    v = cell.get("v")
    if v is not None:
        msg = check(v)
        if msg:
            errs.append(f"{key}.v：{msg}（{v!r}）")
    _basis(key, cell.get("basis"), v is not None, errs)
    _opt_text(cell, "qual", errs, f"{key}.")


def _check_time(v):
    if not isinstance(v, str) or not _TIME.fullmatch(v):
        return "HH:MM の形（日本時間、半角）"
    return None


def _check_km(v):
    if not _is_num(v):
        return "有限の数"
    if v < 0:
        return "0 以上"
    return None


def _check_bearing(v):
    if not _is_num(v):
        return "有限の数"
    if not 0 <= v < 360:
        return "0 以上 360 未満"
    return None


def _position(row: dict, key: str, errs: list) -> None:
    """lat・lon・basis を持つ欄（site・impact）。"""
    if key not in row:
        return
    cell = row[key]
    if not isinstance(cell, dict):
        errs.append(f"{key}：{'・'.join(NESTED_FIELDS[key])} を持つ形で書く")
        return
    _keys(cell, NESTED_FIELDS[key], errs, f"{key}.")
    lat, lon = cell.get("lat"), cell.get("lon")
    if (lat is None) != (lon is None):
        errs.append(f"{key}：lat と lon は両方書くか、両方 null")
    if lat is not None and not (_is_num(lat) and -90 <= lat <= 90):
        errs.append(f"{key}.lat：-90〜90 の数（{lat!r}）")
    if lon is not None and not (_is_num(lon) and -180 <= lon <= 180):
        errs.append(f"{key}.lon：-180〜180 の数（{lon!r}）")
    has_pos = lat is not None or lon is not None
    basis = cell.get("basis")
    if key == "site" and not has_pos and cell.get("key") is not None:
        # 地点の鍵だけがある site は、basis があっても無くてもよい
        if basis is not None and not (isinstance(basis, str) and basis in BASIS):
            errs.append(f"{key}.basis：{'・'.join(BASIS)} のどれかか null（{basis!r}）")
        return
    _basis(key, basis, has_pos, errs, what="緯度経度")


def _sources(items, name: str, errs: list) -> None:
    """出典の並び（sources・editions）。"""
    if not isinstance(items, list) or not items:
        errs.append(f"{name}：1 件以上の出典を書く")
        return
    for i, src in enumerate(items):
        where = f"{name}[{i}]."
        if not isinstance(src, dict):
            errs.append(f"{name}[{i}]：{'・'.join(NESTED_FIELDS[name])} を持つ形で書く")
            continue
        _keys(src, NESTED_FIELDS[name], errs, where)
        if "url" in src and not _is_url(src["url"]):
            errs.append(f"{where}url：http か https の URL（{src['url']!r}）")
        if "org" in src and not _is_text(src["org"]):
            errs.append(f"{where}org：発表した機関の名前")
        _opt_text(src, "edition", errs, where)
        if ("published_jst" in src and src["published_jst"] is not None
                and not _is_datetime(src["published_jst"])):
            errs.append(f"{where}published_jst：YYYY-MM-DDTHH:MM の実在する日時"
                        f"（日本時間）か null（{src['published_jst']!r}）")


def validate_launch(row: dict) -> list[str]:
    """発 1 つの行を確かめる。誤りの文の一覧を返す（空なら合格）。"""
    if not isinstance(row, dict):
        return ["行は dict で書く"]
    errs: list[str] = []
    _keys(row, LAUNCH_FIELDS, errs)

    event, seq = row.get("event"), row.get("seq")
    event_day = _event_date(event)
    if "event" in row and event_day is None:
        errs.append(f"event：YYYY-MM-DD-a の形で、日付は実在する日（{event!r}）")
    if "seq" in row and not (_is_int(seq) and seq >= 1):
        errs.append(f"seq：1 以上の整数（{seq!r}）")
    if "id" in row and row["id"] != f"{event}-{seq}":
        errs.append(f"id：event と seq をつないだ形（{row['id']!r}）")
    if "date" in row:
        day = _to_date(row["date"])
        if day is None:
            errs.append(f"date：YYYY-MM-DD の実在する日（{row['date']!r}）")
        elif event_day is not None and (day - event_day).days not in (0, 1):
            errs.append(f"date：event の日付と同じ日かその翌日（{row['date']!r}）")

    _valued(row, "time_jst", errs, _check_time)
    _valued(row, "bearing_deg", errs, _check_bearing)
    _valued(row, "apogee_km", errs, _check_km)
    _valued(row, "range_km", errs, _check_km)
    for key in ("time_text", "kind_text", "direction_text"):
        _opt_text(row, key, errs)

    if "kind" in row and not (isinstance(row["kind"], str) and row["kind"] in KINDS):
        errs.append(f"kind：{'・'.join(KINDS)} のどちらか（{row['kind']!r}）")
    if "kind_certain" in row and not isinstance(row["kind_certain"], bool):
        errs.append(f"kind_certain：true か false（{row['kind_certain']!r}）")

    if "missile" in row:
        m = row["missile"]
        if not isinstance(m, dict):
            errs.append(f"missile：{'・'.join(NESTED_FIELDS['missile'])} を持つ形で書く")
        else:
            _keys(m, NESTED_FIELDS["missile"], errs, "missile.")
            key, idb = m.get("key"), m.get("id_basis")
            if key is not None and not _is_text(key):
                errs.append(f"missile.key：文字列か null（{key!r}）")
            if idb is not None and not (isinstance(idb, str) and idb in ID_BASIS):
                errs.append(
                    f"missile.id_basis：{'・'.join(ID_BASIS)} のどれかか null（{idb!r}）")
            elif key is not None and idb is None:
                errs.append("missile：key があるのに id_basis が無い")
            elif key is None and idb is not None:
                errs.append("missile：key が null なのに id_basis がある")
            for f, words in (("class", CLASSES), ("class_basis", CLASS_BASIS)):
                v = m.get(f)
                if v is not None and not (isinstance(v, str) and v in words):
                    errs.append(f"missile.{f}：{'・'.join(words)} のどれかか null（{v!r}）")
            if (m.get("class") is None) != (m.get("class_basis") is None):
                errs.append("missile：class と class_basis は両方書くか、両方 null")
            _opt_text(m, "text", errs, "missile.")

    _position(row, "site", errs)
    if isinstance(row.get("site"), dict):
        _opt_text(row["site"], "key", errs, "site.")
        _opt_text(row["site"], "text", errs, "site.")
    _position(row, "impact", errs)
    if isinstance(row.get("impact"), dict):
        imp = row["impact"]
        _opt_text(imp, "area_text", errs, "impact.")
        if "eez" in imp:
            eez = imp["eez"]
            if not (eez is None or (isinstance(eez, str) and eez in EEZ)):
                errs.append(f"impact.eez：内・外・不明 のどれかか null（{eez!r}）")

    if "irregular" in row and not (row["irregular"] is None
                                   or isinstance(row["irregular"], bool)):
        errs.append(f"irregular：true・false・null のどれか（{row['irregular']!r}）")
    if "outcome" in row:
        out = row["outcome"]
        if not (out is None or (isinstance(out, str) and out in OUTCOMES)):
            errs.append(f"outcome：success・failure・null のどれか（{out!r}）")

    if "sources" in row:
        _sources(row["sources"], "sources", errs)
    return errs


def validate_event(ev: dict) -> list[str]:
    """回 1 件（同じ日・同じ発表の束）を確かめる。誤りの文の一覧を返す（空なら合格）。"""
    if not isinstance(ev, dict):
        return ["回は dict で書く"]
    errs: list[str] = []
    _keys(ev, EVENT_FIELDS, errs)

    eid = ev.get("id")
    id_day = _event_date(eid)
    if "id" in ev and id_day is None:
        errs.append(f"id：YYYY-MM-DD-a の形で、日付は実在する日（{eid!r}）")
    if "date" in ev:
        day = _to_date(ev["date"])
        if day is None:
            errs.append(f"date：YYYY-MM-DD の実在する日（{ev['date']!r}）")
        elif id_day is not None and day != id_day:
            errs.append(f"date：id の日付と同じ日（{ev['date']!r}）")

    shots, min_shots = ev.get("shots"), ev.get("min_shots")
    shots_ok = _is_int(shots) and shots >= 1
    if "shots" in ev and shots is not None and not shots_ok:
        errs.append(f"shots：1 以上の整数か null（{shots!r}）")
    min_ok = _is_int(min_shots) and min_shots >= 1
    if "min_shots" in ev and min_shots is not None and not min_ok:
        errs.append(f"min_shots：1 以上の整数か null（{min_shots!r}）")
    _opt_text(ev, "shots_text", errs)
    cns_shots = ev.get("cns_shots")
    if cns_shots is not None and not (_is_int(cns_shots) and cns_shots >= 1):
        errs.append(f"cns_shots：1 以上の整数か null（{cns_shots!r}）")
    mod_shots = ev.get("mod_shots")
    if mod_shots is not None and not (_is_int(mod_shots) and mod_shots >= 1):
        errs.append(f"mod_shots：1 以上の整数か null（{mod_shots!r}）")
    if "shots" in ev and shots is None:
        # 発数が数字でない発表（「複数発」など）
        if "min_shots" in ev and min_shots is None:
            errs.append("min_shots：shots が null のときは少なくとも何発かを書く")
        # 「複数発」のように 2 発以上と分かる書き方なら原文の言い回しを書く。発数の記載が無い発表
        # （初報だけ・「弾道ミサイルの可能性があるもの」だけ）は min_shots 1・shots_text null。ほかの記録で足した発の数だけ
        # min_shots が増えた回は、発の行がそろっているので言い回しが無くてよい。
        counted = isinstance(ev.get("launches"), list) and min_shots == len(ev["launches"])
        if "shots_text" in ev and min_ok and min_shots >= 2 and not counted and not _is_text(ev["shots_text"]):
            errs.append("shots_text：shots が null で 2 発以上のときは原文の言い回しを書く")
    if shots_ok and min_ok and min_shots > shots:
        errs.append(f"min_shots：shots（{shots}）を超えている（{min_shots}）")

    if "launches" in ev:
        ids = ev["launches"]
        if not isinstance(ids, list) or not all(isinstance(x, str) for x in ids):
            errs.append("launches：発の id の並び")
        else:
            if len(set(ids)) != len(ids):
                errs.append("launches：同じ id が 2 度ある")
            if isinstance(eid, str):
                pat = re.compile(re.escape(eid) + r"-([1-9][0-9]*)")
                for x in ids:
                    m = pat.fullmatch(x)
                    if not m:
                        errs.append(f"launches：この回の発の id ではない（{x!r}）")
                    elif shots_ok and int(m.group(1)) > shots:
                        errs.append(f"launches：連番が shots（{shots}）を超えている（{x!r}）")
            if shots_ok and len(ids) > shots:
                errs.append(f"launches：{len(ids)} 件あり、shots（{shots}）を超えている")
            if min_ok and min_shots < len(ids):
                errs.append(
                    f"min_shots：launches の件数（{len(ids)}）より小さい（{min_shots}）")

    if "editions" in ev:
        _sources(ev["editions"], "editions", errs)
    return errs
