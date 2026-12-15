"""発射記録の形を確かめる。

記録は 2 種類。発 1 つ＝1 行（launch）と、同じ日・同じ発表の束＝回 1 件（event）。
欄の意味は docs/data/nk/meta.json に書く。

    validate_launch(row) -> list[str]
    validate_event(ev)   -> list[str]

どちらも誤りの文の一覧を返す。空なら合格。渡された dict は書き換えない。
標準ライブラリだけで動く。
"""
from __future__ import annotations

import datetime
import re

# 値の出どころ
BASIS = ("published", "figure", "computed", "provisional")
# 弾種の同定の出どころ
ID_BASIS = ("official", "dprk", "hq")

KINDS = ("ballistic", "slv")
EEZ = ("内", "外", "不明", None)

LAUNCH_FIELDS = (
    "id", "event", "seq", "date", "time_jst", "time_text",
    "kind", "kind_certain", "kind_text", "missile", "site",
    "bearing_deg", "direction_text", "apogee_km", "range_km", "impact",
    "irregular", "outcome", "sources",
)
EVENT_FIELDS = (
    "id", "date", "shots", "min_shots", "shots_text", "launches", "editions",
)

_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_EVENT_ID = re.compile(r"^\d{4}-\d{2}-\d{2}-[a-z]+$")


def _is_num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _is_int(x) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


def _is_text(x) -> bool:
    return isinstance(x, str) and x.strip() != ""


def _is_date(x) -> bool:
    if not isinstance(x, str) or not _DATE.match(x):
        return False
    try:
        datetime.date.fromisoformat(x)
    except ValueError:
        return False
    return True


def _is_url(x) -> bool:
    return isinstance(x, str) and x.startswith(("https://", "http://"))


def _missing(obj: dict, fields, errs: list) -> None:
    for key in fields:
        if key not in obj:
            errs.append(f"{key}：欄が無い")


def _opt_text(obj: dict, key: str, errs: list, where: str = "") -> None:
    if key in obj and obj[key] is not None and not isinstance(obj[key], str):
        errs.append(f"{where}{key}：文字列か null")


def _basis(name: str, basis, has_value: bool, errs: list) -> None:
    """出どころの語と、値があるのに出どころが無い場合を見る。"""
    if basis is not None and basis not in BASIS:
        errs.append(f"{name}.basis：{'・'.join(BASIS)} のどれかか null（{basis!r}）")
    elif has_value and basis is None:
        errs.append(f"{name}：値があるのに basis が無い")


def _valued(row: dict, key: str, errs: list, check) -> None:
    """{"v": 値, "basis": 出どころ, "qual": 原文の言い回し} の形の欄。"""
    if key not in row:
        return
    cell = row[key]
    if not isinstance(cell, dict):
        errs.append(f"{key}：v と basis を持つ形で書く")
        return
    if "v" not in cell:
        errs.append(f"{key}.v：欄が無い")
        return
    v = cell["v"]
    if v is not None:
        msg = check(v)
        if msg:
            errs.append(f"{key}.v：{msg}（{v!r}）")
    _basis(key, cell.get("basis"), v is not None, errs)
    _opt_text(cell, "qual", errs, f"{key}.")


def _check_time(v):
    if not isinstance(v, str) or not _TIME.match(v):
        return "HH:MM の形（日本時間）"
    return None


def _check_km(v):
    if not _is_num(v):
        return "数"
    if v < 0:
        return "0 以上"
    return None


def _check_bearing(v):
    if not _is_num(v):
        return "数"
    if not 0 <= v < 360:
        return "0 以上 360 未満"
    return None


def _position(row: dict, key: str, errs: list) -> None:
    """lat・lon・basis を持つ欄（site・impact）。"""
    if key not in row:
        return
    cell = row[key]
    if not isinstance(cell, dict):
        errs.append(f"{key}：lat・lon・basis を持つ形で書く")
        return
    lat, lon = cell.get("lat"), cell.get("lon")
    for name in ("lat", "lon"):
        if name not in cell:
            errs.append(f"{key}.{name}：欄が無い")
    if (lat is None) != (lon is None):
        errs.append(f"{key}：lat と lon は両方書くか、両方 null")
    if lat is not None and not (_is_num(lat) and -90 <= lat <= 90):
        errs.append(f"{key}.lat：-90〜90 の数（{lat!r}）")
    if lon is not None and not (_is_num(lon) and -180 <= lon <= 180):
        errs.append(f"{key}.lon：-180〜180 の数（{lon!r}）")
    _basis(key, cell.get("basis"), lat is not None or lon is not None, errs)


def _sources(items, name: str, errs: list, need_org: bool) -> None:
    if not isinstance(items, list) or not items:
        errs.append(f"{name}：1 件以上の出典を書く")
        return
    for i, src in enumerate(items):
        if not isinstance(src, dict):
            errs.append(f"{name}[{i}]：url を持つ形で書く")
            continue
        if not _is_url(src.get("url")):
            errs.append(f"{name}[{i}].url：http(s) の URL（{src.get('url')!r}）")
        if need_org and not _is_text(src.get("org")):
            errs.append(f"{name}[{i}].org：発表した機関の名前")
        _opt_text(src, "edition", errs, f"{name}[{i}].")
        _opt_text(src, "published_jst", errs, f"{name}[{i}].")


def validate_launch(row: dict) -> list[str]:
    """発 1 つの行を確かめる。誤りの文の一覧を返す（空なら合格）。"""
    if not isinstance(row, dict):
        return ["行は dict で書く"]
    errs: list[str] = []
    _missing(row, LAUNCH_FIELDS, errs)

    event, seq = row.get("event"), row.get("seq")
    if "event" in row and not (isinstance(event, str) and _EVENT_ID.match(event)):
        errs.append(f"event：YYYY-MM-DD-a の形（{event!r}）")
    if "seq" in row and not (_is_int(seq) and seq >= 1):
        errs.append(f"seq：1 以上の整数（{seq!r}）")
    if "id" in row and row["id"] != f"{event}-{seq}":
        errs.append(f"id：event と seq をつないだ形（{row['id']!r}）")
    if "date" in row and not _is_date(row["date"]):
        errs.append(f"date：YYYY-MM-DD の実在する日（{row['date']!r}）")

    _valued(row, "time_jst", errs, _check_time)
    _valued(row, "bearing_deg", errs, _check_bearing)
    _valued(row, "apogee_km", errs, _check_km)
    _valued(row, "range_km", errs, _check_km)
    for key in ("time_text", "kind_text", "direction_text"):
        _opt_text(row, key, errs)

    if "kind" in row and row["kind"] not in KINDS:
        errs.append(f"kind：{'・'.join(KINDS)} のどちらか（{row['kind']!r}）")
    if "kind_certain" in row and not isinstance(row["kind_certain"], bool):
        errs.append(f"kind_certain：true か false（{row['kind_certain']!r}）")

    if "missile" in row:
        m = row["missile"]
        if not isinstance(m, dict):
            errs.append("missile：key と id_basis を持つ形で書く")
        else:
            key, idb = m.get("key"), m.get("id_basis")
            if key is not None and not _is_text(key):
                errs.append(f"missile.key：文字列か null（{key!r}）")
            if idb is not None and idb not in ID_BASIS:
                errs.append(
                    f"missile.id_basis：{'・'.join(ID_BASIS)} のどれかか null（{idb!r}）")
            elif key is not None and idb is None:
                errs.append("missile：key があるのに id_basis が無い")

    _position(row, "site", errs)
    if isinstance(row.get("site"), dict):
        _opt_text(row["site"], "key", errs, "site.")
        _opt_text(row["site"], "text", errs, "site.")
    _position(row, "impact", errs)
    if isinstance(row.get("impact"), dict):
        imp = row["impact"]
        _opt_text(imp, "area_text", errs, "impact.")
        if "eez" not in imp:
            errs.append("impact.eez：欄が無い")
        elif not any(imp["eez"] is e or (isinstance(imp["eez"], str) and imp["eez"] == e)
                     for e in EEZ):
            errs.append(f"impact.eez：内・外・不明 のどれかか null（{imp['eez']!r}）")

    if "sources" in row:
        _sources(row["sources"], "sources", errs, need_org=True)
    return errs


def validate_event(ev: dict) -> list[str]:
    """回 1 件（同じ日・同じ発表の束）を確かめる。誤りの文の一覧を返す（空なら合格）。"""
    if not isinstance(ev, dict):
        return ["回は dict で書く"]
    errs: list[str] = []
    _missing(ev, EVENT_FIELDS, errs)

    eid = ev.get("id")
    if "id" in ev and not (isinstance(eid, str) and _EVENT_ID.match(eid)):
        errs.append(f"id：YYYY-MM-DD-a の形（{eid!r}）")
    if "date" in ev and not _is_date(ev["date"]):
        errs.append(f"date：YYYY-MM-DD の実在する日（{ev['date']!r}）")

    shots, min_shots = ev.get("shots"), ev.get("min_shots")
    shots_ok = _is_int(shots) and shots >= 1
    if "shots" in ev and shots is not None and not shots_ok:
        errs.append(f"shots：1 以上の整数か null（{shots!r}）")
    min_ok = _is_int(min_shots) and min_shots >= 1
    if "min_shots" in ev and min_shots is not None and not min_ok:
        errs.append(f"min_shots：1 以上の整数か null（{min_shots!r}）")
    _opt_text(ev, "shots_text", errs)
    if "shots" in ev and shots is None:
        # 発数が数字でない発表（「複数発」など）
        if "min_shots" in ev and min_shots is None:
            errs.append("min_shots：shots が null のときは少なくとも何発かを書く")
        if "shots_text" in ev and not _is_text(ev["shots_text"]):
            errs.append("shots_text：shots が null のときは原文の言い回しを書く")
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
                for x in ids:
                    if not re.fullmatch(re.escape(eid) + r"-[1-9]\d*", x):
                        errs.append(f"launches：この回の発の id ではない（{x!r}）")
            if shots_ok and len(ids) > shots:
                errs.append(f"launches：{len(ids)} 件あり、shots（{shots}）を超えている")

    if "editions" in ev:
        _sources(ev["editions"], "editions", errs, need_org=False)
    return errs
