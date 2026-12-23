"""The falling areas over the Pacific (zones.json `falls`): warnings of space debris, launches and re-entries whose areas lie
off the part of the map the launches of 世界情勢観測's 区域 screen are looked for in. They are not tied to a launch: the same words
are used for a stage of a launch and for a spacecraft coming back. Each entry is one area, with every notice that gives it
(the Japan Coast Guard's NAVAREA XI, the NGA's HYDROPAC, the NOTAMs of the flight information regions it crosses).

Pure functions of the notices and `now`.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta

from notam import attribution as A

WEST, EAST, SOUTH, NORTH = 100.0, 220.0, -60.0, 66.0   # longitudes 0-360: from the seas north of Australia to beyond Hawaii (140W;
                                                       # east of it lie the areas of the launches from California)
PACIFIC_LON = 145.0      # an area with no launch source whose middle is east of this is listed here, not with the launches
NEAR_KM = 40.0           # two authorities give the same corner in whole minutes, and a FIR cuts the area at its boundary
SAME_SHARE = 0.8         # ... so the smaller of two notices of one area has this share of its corners in or on the larger
DAY_SLOT = timedelta(hours=24)
SEAS = [("ARAFURA SEA", "アラフラ海"), ("TIMOR SEA", "ティモール海"), ("CORAL SEA", "珊瑚海"), ("TASMAN SEA", "タスマン海"),
        ("SOLOMON SEA", "ソロモン海"), ("BISMARCK SEA", "ビスマルク海"), ("BERING SEA", "ベーリング海"),
        ("PHILIPPINE SEA", "フィリピン海"), ("SOUTH PACIFIC", "南太平洋"), ("NORTH PACIFIC", "北太平洋")]


def _east(lon: float) -> float:
    return lon % 360


def is_pacific(n: dict) -> bool:
    """Whether every area of a notice lies over the Pacific or the seas north of Australia, off the launches' part of the map."""
    areas = n.get("areas") or []
    def there(c) -> bool:
        lon = _east(c[1])
        return SOUTH <= c[0] <= NORTH and WEST <= lon <= EAST and (lon >= PACIFIC_LON or c[0] < A.EAST_ASIA[0])
    return bool(areas) and all(there(a["centre"]) for a in areas)


def _parts(n: dict) -> list[list]:
    return [part for a in n["areas"] for part in a["parts"]]


def _within(p, n: dict) -> bool:
    if any(A._inside(p, part) or any(A.distance_km(p, q) <= NEAR_KM for q in part) for part in _parts(n)):
        return True
    return any(a["ring"] is None and A.distance_km(p, a["centre"]) <= (a["radius_km"] or 0) + NEAR_KM for a in n["areas"])


def _points(n: dict) -> list:
    return [p for part in _parts(n) for p in part] or [a["centre"] for a in n["areas"]]


def _size(n: dict) -> float:
    return max(a["length_km"] or 0 for a in n["areas"])


def same_area(a: dict, b: dict) -> bool:
    small, large = sorted((a, b), key=_size)
    pts = _points(small)
    return sum(_within(p, large) for p in pts) >= SAME_SHARE * len(pts)


def region_of(ns: list[dict]) -> str:
    """The sea the notices name, else the ocean of the area's middle."""
    text = " ".join(re.sub(r"\s+", " ", n.get("text", "")) for n in ns)
    for en, ja in SEAS:
        if en in text:
            return ja
    lat, lon = ns[0]["areas"][0]["centre"]
    return "北太平洋" if lat >= 0 else ("南太平洋" if _east(lon) >= PACIFIC_LON else "オーストラリア北方")


def groups(notices: dict[str, dict]) -> list[list[str]]:
    """The notices of one area at one time, the largest area of each first."""
    out: list[list[str]] = []
    for k in sorted(notices, key=lambda k: (-_size(notices[k]), k)):
        n = notices[k]
        home = next((g for g in out if any(A.overlap(A.slots_of(n), A.slots_of(notices[x])) and same_area(n, notices[x]) for x in g)), None)
        (home.append(k) if home else out.append([k]))
    return out


def attempt(notices: list[dict], now: datetime) -> tuple[datetime, datetime] | None:
    """The time ahead or in force: the first slot of a day or less still open, else the longer period that covers it."""
    slots = sorted(s for n in notices for s in A.slots_of(n) if s[1] >= now)
    short = [s for s in slots if s[1] - s[0] <= DAY_SLOT]
    return (short or slots or [None])[0]


def _over_the_date_line(rings: list[list]) -> list[list]:
    """Two rings that a publisher's area was cut into at the date line, made one again: each has one side on it (longitude
    180) between the same two latitudes."""
    def side(r):
        at = [i for i in range(len(r)) if r[i][1] == 180 and r[(i + 1) % len(r)][1] == 180]
        return at[0] if len(at) == 1 and sum(p[1] == 180 for p in r) == 2 else None
    rings = [r[:-1] if len(r) > 3 and r[0] == r[-1] else r for r in rings]
    out: list[list] = []
    for r in rings:
        i = side(r)
        for k, q in enumerate(out):
            j = side(q)
            if i is None or j is None:
                continue
            a, b, c, d = r[i], r[(i + 1) % len(r)], q[j], q[(j + 1) % len(q)]
            same = abs(a[0] - d[0]) < 0.02 and abs(b[0] - c[0]) < 0.02
            flipped = abs(a[0] - c[0]) < 0.02 and abs(b[0] - d[0]) < 0.02
            if not same and not flipped:
                continue
            mine = r[(i + 2) % len(r):] + r[:(i + 2) % len(r)]      # from the point after the side round to its end
            rest = [p for p in mine if p[1] != 180]
            other = [p for p in q[(j + 2) % len(q):] + q[:(j + 2) % len(q)] if p[1] != 180]
            out[k] = other + (rest if same else rest[::-1])
            break
        else:
            out.append(r)
    return out


def shift_east(n: dict) -> dict:
    """The polygons and circles of a written notice with longitudes 0-360: the Pacific in one piece."""
    move = lambda pts: [[p[0], round(_east(p[1]), 4)] for p in pts]
    return {**n, "polygons": _over_the_date_line([move(r) for r in n["polygons"]]), "circles": [{**c, "points": move(c["points"])} for c in n["circles"]]}
