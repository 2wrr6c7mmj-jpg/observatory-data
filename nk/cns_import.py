"""CNS North Korea Missile Test Database の記録を、nk-missile-tests の整理から nk/source/cns.json に写す。

    python -m nk.cns_import <nk-missile-tests の data の場所>

定期の取り込み（.github/workflows/nk-update.yml）は、元の先頭のコミットが変わった時だけ
`python -m nk.update cns <data の場所> --commit <コミット> --committed <日時>` で作り直す（壊れた元・行の大きな減りでは
今の写しを残す。nk.update.refresh_cns）。出典と利用条件は nk/source/NOTICE.md。

出典：CNS North Korea Missile Test Database（James Martin Center for Nonproliferation Studies が
Nuclear Threat Initiative のために作成）。日本時間の時刻・方位・日本語の名前の整理は nk-missile-tests
（Apache License 2.0）による。所有者の決定（2026-12-16）：防衛省の発表で足りない所だけを、出典を明記して補う。
写すのは数値と名前だけで、説明の文は写さない。
"""
from __future__ import annotations

import datetime
import json
import math
import re
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent / "source" / "cns.json"
SOURCE = {
    "name": "CNS North Korea Missile Test Database",
    "maker": "James Martin Center for Nonproliferation Studies（Nuclear Threat Initiative のために作成）",
    "url": "https://www.nti.org/analysis/articles/cns-north-korea-missile-test-database/",
    "via": "nk-missile-tests（Apache License 2.0）の整理（日本時間の時刻・方位・日本語の名前）",
    "via_url": "https://github.com/nagix/nk-missile-tests",
}


# 元の行に必ずある欄（連番 series は無い行がある）。1 つでも無ければ、元の形が変わったと見る
SOURCE_FIELDS = ("date", "time", "missile", "facility", "landing", "apogee", "distance", "bearing", "outcome")


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return int(f) if f.is_integer() else f


def convert(data_dir: Path, commit: str | None = None, committed: str | None = None) -> dict:
    """元の整理（data_dir の test.ja.json・missile.ja.json）を写しの形にする。commit（元のコミット、40 桁）と
    committed（そのコミットの日時、ISO 8601）を渡すと source に足す。どちらも None なら欄を書かない。"""
    def load(name):
        return json.loads((data_dir / name).read_text(encoding="utf-8"))

    tests = [r for b in load("test.ja.json")["timeBins"] for r in b["data"]]
    missiles = load("missile.ja.json")
    for i, r in enumerate(tests, start=1):
        lost = [k for k in SOURCE_FIELDS if k not in r]
        if lost:
            raise ValueError(f"元の {i} 行目に欄 {'・'.join(lost)} が無い")
    rows = []
    for r in tests:
        m = re.match(r"(\d{1,2}):(\d{2})\s*\(JST\)", str(r.get("time", "")))
        mk = r.get("missile") or "unknown"
        mi = missiles.get(mk, {})
        rows.append({
            "date": r["date"],
            "time_jst": f"{int(m.group(1)):02d}:{m.group(2)}" if m else None,
            "series": r.get("series", 1),
            "missile": None if mk == "unknown" else mk,
            "missile_name": None if mk == "unknown" else mi.get("name"),
            "missile_type": None if mk == "unknown" else mi.get("type"),
            "maneuver": mi.get("maneuver"),
            "facility": None if r.get("facility") == "unknown" else r.get("facility"),
            "landing": None if r.get("landing") in ("unknown", None) else r.get("landing"),
            "apogee_km": _num(r.get("apogee")),
            "range_km": _num(r.get("distance")),
            "bearing_deg": _num(r.get("bearing")),
            "outcome": {"success": "success", "failure": "failure"}.get(r.get("outcome")),
        })
    rows.sort(key=lambda x: (x["date"], x["time_jst"] or "", x["series"]))
    source = dict(SOURCE)
    if commit is not None:
        source["commit"] = commit
    if committed is not None:
        source["committed"] = committed
    return {"source": source, "rows": rows}


def dump(doc: dict) -> str:
    """cns.json に書く文字列（1 行に 1 欄。作り直しても、中身が同じなら同じ文字列になる）。"""
    return json.dumps(doc, ensure_ascii=False, indent=0) + "\n"


_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_MONTH = re.compile(r"\d{4}-(?:0[1-9]|1[0-2])")
_HHMM = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d")


def _real_day(s: str) -> bool:
    try:
        datetime.date.fromisoformat(s)
    except ValueError:
        return False
    return True


def _number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def row_problems(rows: list[dict]) -> list[str]:
    """写しの行のうち、発射記録が持てない値（組み立ての形の検査 nk.schema を通らない値）を挙げる。無ければ空。
    日付は YYYY-MM-DD の実在する日か YYYY-MM（月までしか無い古い記録）、時刻は HH:MM か null、連番は 1 以上の整数、
    鍵と名前は文字列か null、最高高度・飛距離は 0 以上の数か null、方位は数か null。"""
    out = []
    for i, r in enumerate(rows, start=1):
        bad = []
        d = r.get("date")
        if not (isinstance(d, str) and (_MONTH.fullmatch(d) or (_DAY.fullmatch(d) and _real_day(d)))):
            bad.append(f"date {d!r}")
        t = r.get("time_jst")
        if t is not None and not (isinstance(t, str) and _HHMM.fullmatch(t)):
            bad.append(f"time_jst {t!r}")
        n = r.get("series")
        if not (isinstance(n, int) and not isinstance(n, bool) and n >= 1):
            bad.append(f"series {n!r}")
        for k in ("missile", "missile_name", "missile_type", "maneuver", "facility", "landing"):
            if r.get(k) is not None and not isinstance(r[k], str):
                bad.append(f"{k} {r[k]!r}")
        for k in ("apogee_km", "range_km"):
            if r.get(k) is not None and not (_number(r[k]) and r[k] >= 0):
                bad.append(f"{k} {r[k]!r}")
        if r.get("bearing_deg") is not None and not _number(r["bearing_deg"]):
            bad.append(f"bearing_deg {r['bearing_deg']!r}")
        if bad:
            out.append(f"{i} 行目（{d!r}）: " + "・".join(bad))
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    out = convert(Path(argv[0]))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(dump(out), encoding="utf-8")
    print(f"{len(out['rows'])} 行 → {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
