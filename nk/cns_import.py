"""CNS North Korea Missile Test Database の記録を、nk-missile-tests の整理から nk/source/cns.json に写す。

    python -m nk.cns_import <nk-missile-tests の data の場所>

出典：CNS North Korea Missile Test Database（James Martin Center for Nonproliferation Studies が
Nuclear Threat Initiative のために作成）。日本時間の時刻・方位・日本語の名前の整理は nk-missile-tests
（Apache License 2.0）による。所有者の決定（2026-12-16）：防衛省の発表で足りない所だけを、出典を明記して補う。
写すのは数値と名前だけで、説明の文は写さない。
"""
from __future__ import annotations

import json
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


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return int(f) if f.is_integer() else f


def convert(data_dir: Path) -> dict:
    def load(name):
        return json.loads((data_dir / name).read_text(encoding="utf-8"))

    tests = [r for b in load("test.ja.json")["timeBins"] for r in b["data"]]
    missiles = load("missile.ja.json")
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
    return {"source": SOURCE, "rows": rows}


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    out = convert(Path(argv[0]))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    print(f"{len(out['rows'])} 行 → {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
