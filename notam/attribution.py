"""Which launch each hazard area belongs to (世界情勢観測's 区域 screen).

A notice (NOTAM or navigational warning) is given to one launch source, from three things it carries:

  time      the slots it is in force (a daily "D) 0700-1000" is one slot a day), against the launch's time;
  place     where its areas lie from the pad: on the pad itself, or downrange on one great circle from it. A debris area
            is long in the direction of flight, so the long side of an area has to point back at the pad;
  issuer    a notice of a launching country (China, North Korea, Russia) is for its own launch, and a text that names
            the actor ("CONDUCTED BY CHINA") is for that country's launch.

Order of the decision:
  1. the launches of the schedule (Launch Library 2): each notice goes to the one launch it fits best;
  2. a notice on the track of a launch still ahead, in force on another day at the same time of day, is that launch's
     notice for another day (reserve days, or the notice of the day it slipped from);
  3. what is left is grouped by time, and each group is given a site: the launch point a notice states or closes, a
     known site an area reaches, the known site the areas line up with, or the one known site the long side of a single
     area points back at. A group with none of these has no site: its source is not known.

Everything here is a pure function of the notices, the launch records and `now`.
"""
from __future__ import annotations

import math
import re
from datetime import datetime, timedelta, timezone

EARTH_KM = 6371.0
SLACK = timedelta(hours=6)        # the schedule's time may lag the notices by this much
SLACK_WINDOW = timedelta(hours=2) # ... and by no more than this when the schedule gives a launch window
SAME_START = timedelta(minutes=10)  # closures of one launch begin within minutes of each other
LEAD = timedelta(minutes=15)      # a downrange closure may begin this long after the launch
DAY = timedelta(hours=24)         # a slot longer than this says "some time in the period"
TIME_OF_DAY = timedelta(hours=1)  # a launch that slips by days keeps its time of day
OTHER_DAYS = 7                    # how many days away a notice for another day may be
PAD_KM = 80.0                     # an area this close to the pad is the pad's own closure
PAD_CIRCLE_KM = 30.0              # a circle (or point) no larger than this can be a launch point
MAX_KM = 5000.0                   # areas farther than this from a pad are not its stages
ALONG_DEG = 8.0                   # areas of one launch lie within this of one bearing from the pad
AXIS_OK = 15.0                    # the long side of an area points back at the pad within this
AXIS_NO = 25.0                    # ... and beyond this the area is not downrange of the pad
AXIS_ONLY = 8.0                   # a single area names a site only when its long side points this closely at it
AXIS_BEST, AXIS_CLEAR = 3.0, 3.0  # ... and of two such sites, the one this close, with the other this much farther off
# The bearings each site launches on (degrees from north, generous): east to south-south-west for orbit (range safety
# keeps the first stages over the site's own land or the open sea); 酒泉 and 太原 also fire west, towards the ranges of
# Xinjiang. A downrange area off these bearings is not that site's.
AZIMUTHS = {
    "酒泉": [(80, 205), (240, 300)], "太原": [(85, 205), (240, 300)], "西昌": [(90, 205)], "文昌": [(85, 205)],
    "海陽（海上発射）": [(90, 210)], "西海（東倉里）": [(150, 215)], "済州沖（海上発射）": [(120, 210)],
    "種子島": [(80, 205)], "内之浦": [(80, 205)], "羅老": [(150, 200)], "ボストーチヌイ": [(300, 360), (0, 75)],
}
ORBITAL = (80.0, 210.0)           # launch bearings to orbit from East Asian sites (for a guess from one area)
GROUP_KM = 800.0                  # areas with no site are one group when this close
# A notice issued by one of these countries (its FIR, or its maritime authority) is for that country's own launch.
# Japan, the Philippines and Taiwan publish the downrange areas of other countries' launches; South Korea's FIR also
# gives the drop areas of the North's launches, so it is left out.
OWN_LAUNCH_ONLY = {"CN", "KP", "RU"}
LAUNCH_KINDS = {"rocket", "fall", "related", "closure"}
LL2_COUNTRY = {"CHN": "CN", "PRK": "KP", "KOR": "KR", "JPN": "JP", "RUS": "RU", "TWN": "TW", "PHL": "PH"}


# ---------- great circles ----------
def distance_km(a, b) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * EARTH_KM * math.asin(math.sqrt(min(1.0, h)))


def bearing(a, b) -> float:
    """The bearing at `a` of the great circle to `b`."""
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    y = math.sin(lo2 - lo1) * math.cos(la2)
    x = math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(lo2 - lo1)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def heading_at(a, b) -> float:
    """The heading on arrival at `b` of the great circle from `a` (the direction of flight over `b`)."""
    return (bearing(b, a) + 180) % 360


def turn(a: float, b: float) -> float:
    """The smaller angle between two bearings (0-180)."""
    return abs((a - b + 180) % 360 - 180)


def axis_gap(heading: float, axis: float) -> float:
    """The angle between a heading and an undirected axis (0-90)."""
    d = turn(heading, axis)
    return min(d, 180 - d)


def mean_bearing(angles: list[float]) -> float:
    return (math.degrees(math.atan2(sum(math.sin(math.radians(a)) for a in angles),
                                    sum(math.cos(math.radians(a)) for a in angles))) + 360) % 360


def inclination(lat: float, azimuth: float) -> float:
    v = math.cos(math.radians(lat)) * math.sin(math.radians(azimuth))
    return round(math.degrees(math.acos(max(-1.0, min(1.0, v)))), 1)


def _centre(pts) -> tuple[float, float]:
    x = sum(math.cos(math.radians(a)) * math.cos(math.radians(b)) for a, b in pts)
    y = sum(math.cos(math.radians(a)) * math.sin(math.radians(b)) for a, b in pts)
    z = sum(math.sin(math.radians(a)) for a, _ in pts)
    return (math.degrees(math.atan2(z, math.hypot(x, y))), math.degrees(math.atan2(y, x)))


def _inside(p, ring) -> bool:
    """Whether a point is inside a ring. Longitudes are taken from the ring's first corner, so that a ring across the
    date line (NOTAM Watch gives -180..180: NAVAREA XI 26-0504 runs from 144E to 160W) is not read as the rest of the world."""
    lon0 = ring[0][1]
    near = lambda lon: lon0 + ((lon - lon0 + 180) % 360 - 180)
    ring = [(q[0], near(q[1])) for q in ring]
    x, y, inside = near(p[1]), p[0], False
    for i in range(len(ring)):
        (y1, x1), (y2, x2) = ring[i], ring[i - 1]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


# ---------- areas ----------
BOUNDED = re.compile(r"BOUNDED BY|LINES JOINING|连线|連線|諸点|诸点", re.I)
Q_CENTRE = re.compile(r"Q\)[^\n]*?/(\d{2})(\d{2})([NS])(\d{3})(\d{2})([EW])\d{3}")


def _same(p, q) -> bool:
    return abs(p[0] - q[0]) < 1e-4 and abs(p[1] - q[1]) < 1e-4


def rings_of(shapes: list[dict], text: str = "") -> list[list[list[float]]]:
    """The closed areas of a notice. NOTAM Watch gives most as polygons; two areas written one after the other
    ("AREA1: a-b-c-d-a AREA2: e-f-g-h-e", P6145/26) arrive as one line that closes twice, and the corners of an area a
    warning gives in English ("BOUNDED BY THE LINES JOINING ...", HN265/26) arrive as single points."""
    rings, loose = [], []
    for s in shapes or []:
        pts = [list(p) for p in s.get("points") or []]
        if s.get("kind") == "polygon" and len(pts) >= 3:
            rings.append(pts[:-1] if _same(pts[0], pts[-1]) and len(pts) > 3 else pts)
        elif s.get("kind") == "line":
            ring: list = []
            for p in pts:
                if len(ring) >= 3 and _same(p, ring[0]):
                    rings.append(ring)
                    ring = []
                else:
                    ring.append(p)
        elif s.get("kind") == "point" and len(pts) == 1:
            loose.append(pts[0])
    if not rings and len(loose) >= 3 and BOUNDED.search(text or ""):
        rings.append(loose)
    return rings


def _extent(pts, centre) -> tuple[float | None, float, float]:
    """(the bearing of the long side, length km, width km) of a set of corners; no bearing for a compact area."""
    lat0, lon0 = centre
    xy = [(((p[1] - lon0 + 180) % 360 - 180) * math.cos(math.radians(lat0)) * 111.32, (p[0] - lat0) * 110.57) for p in pts]
    n = len(xy)
    sxx = sum(x * x for x, _ in xy) / n
    syy = sum(y * y for _, y in xy) / n
    sxy = sum(x * y for x, y in xy) / n
    theta = 0.5 * math.atan2(2 * sxy, sxx - syy)            # angle of the long side from east, counter-clockwise
    ux, uy = math.cos(theta), math.sin(theta)
    along = [x * ux + y * uy for x, y in xy]
    across = [-x * uy + y * ux for x, y in xy]
    length, width = max(along) - min(along), max(across) - min(across)
    # a long side is read only from an area at least 40 km long and 20 km wide: a sliver is the part of an area that
    # falls in one FIR (D3775/26, 55 x 9 km along the boundary), and its long side is the boundary's, not the flight's
    if length < 40 or width < 20 or length / width < 1.5:
        return None, length, width
    return (90 - math.degrees(theta)) % 180, length, width


def areas_of(n: dict) -> list[dict]:
    """The places a notice closes: {centre, ring | None, radius_km | None, axis | None, length_km}. Rings whose centres
    are within 80 km are one place (NAVAREA XI's "A." inside "B.", two strips end to end)."""
    text = n.get("text", "")
    out: list[dict] = []
    for ring in rings_of(n.get("shapes") or [], text):
        c = _centre(ring)
        near = next((a for a in out if a["ring"] is not None and distance_km(a["centre"], c) <= 80), None)
        if near:
            near["ring"] = near["ring"] + ring
            near["parts"].append(ring)
            near["centre"] = _centre(near["ring"])
        else:
            out.append({"centre": c, "ring": list(ring), "parts": [ring], "radius_km": None})
    for a in out:
        a["axis"], a["length_km"], _ = _extent(a["ring"], a["centre"])
    for s in n.get("shapes") or []:
        pts = s.get("points") or []
        if s.get("kind") == "circle" and pts:
            c = (pts[0][0], pts[0][1])
            if not any(a["ring"] and any(_inside(c, part) for part in a["parts"]) for a in out):
                out.append({"centre": c, "ring": None, "parts": [], "radius_km": float(s.get("radius") or 0) / 1000,
                            "axis": None, "length_km": float(s.get("radius") or 0) / 500})
    if not out and not n.get("q_only"):
        pts = [s["points"][0] for s in n.get("shapes") or [] if s.get("kind") == "point" and len(s.get("points") or []) == 1]
        if len(pts) == 1:   # "WITHIN 5.4 SEA MILES RADIUS OF ..." read as a point
            out.append({"centre": (pts[0][0], pts[0][1]), "ring": None, "parts": [], "radius_km": 0.0, "axis": None, "length_km": 0.0})
    return out


def q_only(n: dict) -> bool:
    """An aviation notice whose only place is the centre of its Q line: it names no area ("MISSILE LAUNCHED FROM NORTH
    KOREA ... WI INCHEON FIR")."""
    shapes = n.get("shapes") or []
    m = Q_CENTRE.search(n.get("text", ""))
    if not shapes or not m or any(s.get("kind") != "point" for s in shapes):
        return False
    lat = (int(m.group(1)) + int(m.group(2)) / 60) * (1 if m.group(3) == "N" else -1)
    lon = (int(m.group(4)) + int(m.group(5)) / 60) * (1 if m.group(6) == "E" else -1)
    return all(abs(p[0] - lat) < 0.02 and abs(p[1] - lon) < 0.02 for s in shapes for p in s.get("points") or [])


# ---------- time ----------
def _t(s: str | None) -> datetime | None:
    if not s:
        return None
    s = s.replace("Z", "+00:00")
    if len(s) == 16 + 6:
        s = s[:16] + ":00" + s[16:]
    return datetime.fromisoformat(s).astimezone(timezone.utc)


def slots_of(n: dict) -> list[tuple[datetime, datetime]]:
    ps = [(_t(p.get("start_utc")), _t(p.get("end_utc"))) for p in n.get("periods") or []]
    ps = [p for p in ps if p[0] and p[1] and p[1] > p[0]]
    if not ps and _t(n.get("start_utc")):
        a = _t(n["start_utc"])
        ps = [(a, _t(n.get("end_utc")) or a + timedelta(hours=6))]
    return sorted(ps)


def _gap(slot, win) -> timedelta:
    """The time between two intervals (zero when they overlap)."""
    return max(timedelta(0), slot[0] - win[1], win[0] - slot[1])


def time_fit(slots, net: datetime, win) -> tuple[int, timedelta, tuple] | None:
    """(rank, gap, slot): 3 a slot of a day or less that holds the launch time (a closure covers the launch it is for),
    2 a longer notice that covers it, 1 a slot near it: within SLACK, or SLACK_WINDOW when the schedule gives a window."""
    best = None
    near = SLACK_WINDOW if win[1] > win[0] else SLACK
    for s in slots:
        if s[1] - s[0] > DAY:
            if not (s[0] - SLACK <= net <= s[1] + SLACK):
                continue
            cand = (2, timedelta(0), s)
        else:
            g = _gap(s, (net, net))
            if s[0] - LEAD <= net <= s[1]:
                cand = (3, g, s)
            elif g <= near:
                cand = (1, g, s)
            else:
                continue
        if best is None or (cand[0], -cand[1]) > (best[0], -best[1]):
            best = cand
    return best


def other_day_slot(slots, net: datetime):
    """The slot of another day that holds the launch's time of day (a launch that slips keeps its hour)."""
    for s in slots:
        if s[1] - s[0] > DAY:
            continue
        for k in range(-OTHER_DAYS, OTHER_DAYS + 1):
            t = net + timedelta(days=k)
            if k and s[0] - TIME_OF_DAY <= t <= s[1] + TIME_OF_DAY:
                return s
    return None


def _span(slots) -> timedelta:
    return slots[-1][1] - slots[0][0] if slots else timedelta(0)


def overlap(a, b, slack=timedelta(hours=1)) -> bool:
    return any(x[0] - slack <= y[1] and y[0] - slack <= x[1] for x in a for y in b)


# ---------- place ----------
def on_pad(area: dict, pad) -> bool:
    d = distance_km(pad, area["centre"])
    if area["ring"] is None:
        return d <= (area["radius_km"] or 0) + PAD_CIRCLE_KM
    return any(distance_km(pad, p) <= PAD_KM for p in area["ring"]) or any(_inside(pad, part) for part in area["parts"])


def place_fit(areas: list[dict], pad, strict: bool = True, sectors=None) -> dict | None:
    """How the areas of one notice lie from a pad: {"pad": on the pad, "bearings": of the downrange areas,
    "axis": the worst angle between a long side and the flight direction}. None when an area cannot be this pad's:
    too far, off the bearings the site launches on (sectors), two areas of the notice on different bearings, or a long
    side that points elsewhere. That last one rules the pad out for a navigational warning (strict), which gives the
    whole area; a NOTAM may give only the part inside its FIR, so there it is just no sign either way."""
    if not areas:
        return None
    out = {"pad": False, "bearings": [], "axis": None}
    for a in areas:
        if on_pad(a, pad):
            out["pad"] = True
            continue
        d = distance_km(pad, a["centre"])
        b = bearing(pad, a["centre"])
        if d > MAX_KM or (sectors and d >= 100 and not any(lo <= b <= hi for lo, hi in sectors)):
            return None
        if a["axis"] is not None:
            g = axis_gap(heading_at(pad, a["centre"]), a["axis"])
            if g > AXIS_NO and strict:
                return None
            if g <= AXIS_OK or strict:
                out["axis"] = g if out["axis"] is None else max(out["axis"], g)
        out["bearings"].append(b)
    if len(out["bearings"]) > 1 and max(turn(b, mean_bearing(out["bearings"])) for b in out["bearings"]) > ALONG_DEG:
        return None
    return out


def notice_fit(n: dict, pad, site: str | None = None) -> dict | None:
    """place_fit for a notice. A notice that gives the launch point itself (launch_point) is only for a pad at that
    point: 琼航警221/26 closes the sea around 文昌's pad, so it is not a downrange area of a launch from 西昌."""
    lp = launch_point(n)
    if lp and distance_km(lp, pad) > PAD_KM:
        return None
    return place_fit(n["areas"], pad, n.get("source") == "maritime", AZIMUTHS.get(site or ""))


def allowed(n: dict, country: str | None) -> bool:
    """Whether a notice can be about a launch of this country."""
    for cc in (n.get("country") if n.get("country") in OWN_LAUNCH_ONLY else None, n.get("actor")):
        if cc and country and cc != country:
            return False
    return True


# ---------- the launches of the schedule ----------
def _rows(ll2: list[dict], sites: dict) -> list[dict]:
    rows = []
    for r in ll2:
        net, lat, lon = _t(r.get("net_utc")), r.get("lat"), r.get("lon")
        if net is None or lat is None or lon is None or not (-10 <= lat <= 60 and 90 <= lon <= 160):
            continue
        ws, we = _t(r.get("window_start_utc")), _t(r.get("window_end_utc"))
        win = (ws, we) if ws and we and ws <= net <= we and we - ws <= DAY else (net, net)
        near = min(((name, distance_km((lat, lon), v[:2])) for name, v in sites.items()), key=lambda x: x[1], default=(None, 1e9))
        country = sites[near[0]][2] if near[1] <= 300 else LL2_COUNTRY.get(str(r.get("country") or ""), None)
        rows.append({"r": r, "net": net, "win": win, "pad": (lat, lon), "country": country})
    return rows


def _score(f: dict) -> tuple:
    p = f["place"]
    if f.get("seed"):
        return (9, 9, 0.0, 0.0)
    place_rank = 2 if p["pad"] else (1 if p["axis"] is not None and p["axis"] <= AXIS_OK else 0)
    return (f["rank"], place_rank, -f["gap"].total_seconds(), -(p["axis"] or 0.0))


def _consistent(fits: list[tuple[str, dict]]) -> tuple[list[str], float | None]:
    """The notices of one launch whose downrange areas share one bearing from the pad, best fits first, and that bearing."""
    kept, bearings = [], []
    for k, f in sorted(fits, key=lambda x: _score(x[1]), reverse=True):
        bs = f["place"]["bearings"]
        if bearings and bs and any(turn(b, mean_bearing(bearings)) > ALONG_DEG for b in bs):
            continue
        if bs and max((turn(b, mean_bearing(bs)) for b in bs), default=0) > ALONG_DEG:
            continue
        kept.append(k)
        bearings += bs
    return kept, (mean_bearing(bearings) if bearings else None)


EAST_ASIA = (-10.0, 60.0, 73.0, 160.0)  # lat min, lat max, lon min (China's western border: the ranges of Xinjiang), lon max


def usable(n: dict) -> bool:
    """A launch notice with a time and a place in East Asia (a debris corridor east of the date line is another ocean's)."""
    areas = n.get("areas") or []
    return n.get("kind") in LAUNCH_KINDS and bool(slots_of(n)) and \
        any(EAST_ASIA[0] <= a["centre"][0] <= EAST_ASIA[1] and EAST_ASIA[2] <= a["centre"][1] <= EAST_ASIA[3] for a in areas)


def _used_from(seen: list, centre) -> dict:
    """The sites an area has been used from before (areas within 15 km are the same area)."""
    out: dict = {}
    for c, sites in seen:
        if distance_km(c, centre) <= 15:
            for name, times in sites.items():
                out[name] = out.get(name, 0) + times
    return out


def _assign(live: dict, rows: list[dict], sites: dict, seen: list) -> None:
    """Give each notice to the launch of the schedule it fits best (rows get "notices" and "azimuth")."""
    fits: dict[str, list[tuple[int, dict]]] = {}
    for k, n in live.items():
        slots = slots_of(n)
        for j, row in enumerate(rows):
            if not allowed(n, row["country"]):
                continue
            p = notice_fit(n, row["pad"], row["site"])
            t = time_fit(slots, row["net"], row["win"]) if p else None
            if not t:
                continue
            # the area has only been used from other sites: on its own it does not make this launch's track
            far = [a for a in n["areas"] if not on_pad(a, row["pad"])]
            before = [_used_from(seen, a["centre"]) for a in far]
            other = bool(far) and all(b and row["site"] not in b for b in before)
            fits.setdefault(k, []).append((j, {"rank": t[0], "gap": t[1], "slot": t[2], "place": p, "other_site": other}))
    for row in rows:
        row["notices"], row["azimuth"] = {}, None
    # first the notices that hold the launch time in a slot of their own (rank 3), and the longer ones that lie on the
    # pad or point back at it (rank 2 with a sign): they make each launch's track
    def strong_fit(f: dict) -> bool:
        return f["rank"] == 3 or (f["rank"] == 2 and (f["place"]["pad"] or (f["place"]["axis"] is not None and f["place"]["axis"] <= AXIS_OK)))
    strong = {k: sorted([x for x in v if strong_fit(x[1])], key=lambda x: _score(x[1]), reverse=True) for k, v in fits.items()}
    pending = {k: 0 for k, v in strong.items() if v}
    for _ in range(4):                                  # a notice refused by one launch's track tries its next best
        by_row: dict[int, list[tuple[str, dict]]] = {}
        for k, i in pending.items():
            if i < len(strong[k]):
                j, f = strong[k][i]
                by_row.setdefault(j, []).append((k, f))
        moved = False
        for j, row in enumerate(rows):
            kf = by_row.get(j, [])
            kept, az = _consistent(kf)
            if kept and all(f["other_site"] for k, f in kf if k in kept):
                kept, az = [], None
            row["azimuth"], row["notices"] = az, {k: f for k, f in kf if k in kept}
            for k, _f in kf:
                if k not in kept:
                    pending[k] += 1
                    moved = True
        if not moved:
            break
    taken = {k for row in rows for k in row["notices"]}
    # then the rest: a slot near the launch time (rank 1), or a long notice with no sign of its own (rank 2). To the
    # launch whose track they lie on; a notice of one day that lies on a pad, or points back at it, goes to the nearest
    # in time. Nearness in time alone ties nothing.
    for k, v in fits.items():
        if k in taken:
            continue
        best = None
        for j, f in v:
            if strong_fit(f) or f["other_site"]:
                continue
            row, bs = rows[j], f["place"]["bearings"]
            if row["azimuth"] is not None and bs:
                if any(turn(b, row["azimuth"]) > ALONG_DEG for b in bs):
                    continue
                on_track = 1
            else:   # no track to lie on: the place has to speak for itself (on the pad, or its long side points back at it)
                p = f["place"]
                if not (p["pad"] and not bs) and not (p["axis"] is not None and p["axis"] <= AXIS_OK):
                    continue
                on_track = 0
            if not on_track and (f["rank"] == 2 or _span(slots_of(live[k])) > DAY):
                continue   # a notice of many days is near some launch by chance: it needs the track
            key = (on_track, f["rank"], -f["gap"].total_seconds())
            if best is None or key > best[0]:
                best = (key, j, f)
        if best:
            _, j, f = best
            f["candidate"] = sum(1 for _j, g in v if g["rank"] == 1 and not g["other_site"]) > 1 and best[0][0] == 0
            rows[j]["notices"][k] = f


def _confirmed(rows: list[dict], live: dict) -> list:
    """Where areas were used from: [(centre, {site: times})], from launches of the schedule whose notices hold the launch
    time and include the pad's own closure or two separate downrange places (one notice alone can be chance)."""
    out: list = []
    for row in rows:
        own = {k: f for k, f in row["notices"].items() if f["rank"] == 3}
        places: list = []
        for k in own:
            for a in live[k]["areas"]:
                if not on_pad(a, row["pad"]) and all(distance_km(a["centre"], q) > 20 for q in places):
                    places.append(a["centre"])
        if not row["site"] or not (any(f["place"]["pad"] for f in own.values()) or len(places) >= 2):
            continue
        for c in places:
            out.append((c, {row["site"]: 1}))
    return out


def attribute(notices: dict[str, dict], ll2: list[dict], sites: dict, now: datetime, done=frozenset()) -> dict:
    """{"rows": the launches of the schedule, each with "notices": {key: fit} and "azimuth";
        "groups": what no launch took, grouped and given a site where one can be told}."""
    live = {k: n for k, n in notices.items() if usable(n)}
    rows = _rows(ll2, sites)
    for row in rows:
        row["site"] = site_name(row["pad"], sites, row["r"])
    _assign(live, rows, sites, [])
    seen = _confirmed(rows, live)        # what the confirmed launches say about each area, then decide again with it
    _assign(live, rows, sites, seen)
    taken = {k: j for j, row in enumerate(rows) for k in row["notices"]}
    # a notice for another day of a launch still ahead
    for k, n in live.items():
        if k in taken:
            continue
        best = None
        for j, row in enumerate(rows):
            if row["r"].get("status") in done or row["net"] < now or not allowed(n, row["country"]):
                continue
            p = notice_fit(n, row["pad"], row["site"])
            s = other_day_slot(slots_of(n), row["net"]) if p else None
            if not s:
                continue
            far = [a for a in n["areas"] if not on_pad(a, row["pad"])]
            if far and all(b and row["site"] not in b for b in (_used_from(seen, a["centre"]) for a in far)):
                continue
            if row["azimuth"] is not None and p["bearings"]:
                ok = all(turn(b, row["azimuth"]) <= ALONG_DEG for b in p["bearings"])
            else:   # nothing to compare the bearing with: the place has to speak for itself
                ok = (p["pad"] and not p["bearings"]) or (p["axis"] is not None and p["axis"] <= AXIS_ONLY)
            if ok and (best is None or abs(s[0] - row["net"]) < abs(best[2][0] - rows[best[0]]["net"])):
                best = (j, p, s)
        if best:
            j, p, s = best
            rows[j]["notices"][k] = {"rank": 0, "gap": abs(s[0] - rows[j]["net"]), "slot": s, "place": p, "candidate": False, "other_day": True}
            taken[k] = j
    # the pads the schedule has used, by site name (one per place)
    pads: list = []
    for row in rows:
        if row["site"] and row["country"] and all(distance_km(row["pad"], (q[1], q[2])) > 20 for q in pads):
            pads.append((row["site"], row["pad"][0], row["pad"][1], row["country"]))
    return {"rows": rows, "groups": _groups({k: n for k, n in live.items() if k not in taken}, sites, seen, pads)}


# ---------- what no launch of the schedule took ----------
SEA_PAD = re.compile(r"\bSea\b|launch location", re.I)
SEA_NAMES = [("Yellow Sea", "黄海（海上発射）"), ("South China Sea", "南シナ海（海上発射）"), ("East China Sea", "東シナ海（海上発射）")]


def site_name(pad, sites: dict, record: dict | None = None) -> str | None:
    """The known site of a pad: within 300 km; a launch at sea far from the known sea site is named after its sea."""
    name, d = min(((n, distance_km(pad, v[:2])) for n, v in sites.items()), key=lambda x: x[1], default=(None, 1e9))
    padname = str((record or {}).get("pad") or "")
    if record and SEA_PAD.search(padname) and (d > 300 or "海上" not in (name or "")):
        return next((ja for en, ja in SEA_NAMES if en.lower() in padname.lower()), "海上発射")
    return name if d <= 300 else None


def launch_point(n: dict) -> tuple[float, float] | None:
    """The launch point a notice gives: a stated site, the small circle of a notice that speaks of the launch itself
    ("在以…为中心，5.4海里为半径的圆形区域内进行火箭发射"; with its debris areas in the same warning, 鲁航警906/26), or the
    small circle of a Chinese closure (a launch at sea: A6142/26, A6471/26)."""
    if n.get("stated_site"):
        return tuple(n["stated_site"])
    if n.get("kind") not in ("rocket", "closure") and not n.get("launch_text"):
        return None
    small = [a for a in n["areas"] if a["ring"] is None and (a["radius_km"] or 0) <= PAD_CIRCLE_KM]
    if n.get("kind") == "closure" and not (small and (n.get("shapes") or [{}])[0].get("kind") == "circle"):
        return None
    return small[0]["centre"] if small else None


def _site_countries(ns: list[dict]) -> set[str] | None:
    own = {cc for n in ns for cc in (n.get("country") if n.get("country") in OWN_LAUNCH_ONLY else None, n.get("actor")) if cc}
    return own or None


def _take(pool: dict[str, dict], pad, country: str | None, seed: list[str], site: str | None = None) -> tuple[list[str], float | None, dict]:
    """The notices of a pool that lie on one track from a pad, that bearing, and each one's fit. With seed notices (the
    ones that gave the pad) another notice needs a sign of its own: it lies on the pad, its long side points back at the
    pad, or it begins with a seed. Without seeds every notice that can lie downrange is taken, and the caller asks that
    the places line up."""
    starts = [slots_of(pool[k])[0][0] for k in seed]
    cand = []
    for k, n in pool.items():
        if not allowed(n, country):
            continue
        p = notice_fit(n, pad, site)
        if not p:
            continue
        if k in seed or p["pad"]:
            ok = True
        elif p["axis"] is not None:
            ok = p["axis"] <= (AXIS_ONLY if seed else AXIS_OK)
        else:
            ok = not seed or any(abs(slots_of(n)[0][0] - t) <= SAME_START for t in starts)
        if ok:
            cand.append((k, {"rank": 2, "gap": timedelta(0), "place": p, "seed": k in seed}))
    kept, az = _consistent(cand)
    return kept, az, {k: f["place"] for k, f in cand if k in kept}


def _groups(left: dict[str, dict], sites: dict, seen: list, pads: list) -> list[dict]:
    """Groups of the notices no launch of the schedule took. Notices of a day or less are grouped when their slots
    overlap; a notice of several days (one period, or a slot a day) joins the group whose site and track it fits, or
    stands alone: it overlaps everything in its period, so it never ties two groups together."""
    short = {k: n for k, n in left.items() if _span(slots_of(n)) <= DAY}
    long_ = {k: n for k, n in left.items() if k not in short}
    clusters: list[list[str]] = []
    for k in sorted(short, key=lambda k: slots_of(short[k])[0][0]):
        hit = [c for c in clusters if any(overlap(slots_of(short[k]), slots_of(short[x])) for x in c)]
        if hit:
            hit[0].append(k)
            for c in hit[1:]:
                hit[0].extend(c)
                clusters.remove(c)
        else:
            clusters.append([k])
    out: list[dict] = []
    for c in clusters:
        out.extend(_split({k: short[k] for k in c}, sites, seen, pads))
    alone: list[str] = []
    for k, n in sorted(long_.items(), key=lambda kv: slots_of(kv[1])[0][0]):
        home = None
        for g in out:
            if g["pad"] is None or not overlap(slots_of(n), [g["window"]]) or not allowed(n, g["country"]):
                continue
            p = notice_fit(n, g["pad"], g["site"])
            if p and (p["pad"] or (g["azimuth"] is not None and all(turn(b, g["azimuth"]) <= ALONG_DEG for b in p["bearings"]))
                      or (g["azimuth"] is None and p["axis"] is not None and p["axis"] <= AXIS_ONLY)):
                home = g
                break
        if home:
            home["notices"].append(k)
        else:
            alone.append(k)
    # the notices of several days no group took: those of the same period are one pool (Korea's and Japan's notices of
    # the same days for the same launch, D3775/26 and P6086/26)
    pools: list[list[str]] = []
    hour = timedelta(hours=1)
    for k in alone:
        s = slots_of(long_[k])
        hit = next((p for p in pools if abs(slots_of(long_[p[0]])[0][0] - s[0][0]) <= hour and abs(slots_of(long_[p[0]])[-1][1] - s[-1][1]) <= hour), None)
        (hit.append(k) if hit else pools.append([k]))
    for p in pools:
        out.extend(_split({k: long_[k] for k in p}, sites, seen, pads))
    out.sort(key=lambda g: g["window"][0])
    # one launch, one group: a launch put off by a day is notified again for the new day (済州沖 11/10, 11/11, 11/13).
    # Groups from the same launch point within OTHER_DAYS of each other, at the same time of day, are its attempts.
    merged: list[dict] = []
    for g in out:
        home = None
        for m in merged:
            if g["pad"] is None or m["pad"] is None or distance_km(g["pad"], m["pad"]) > PAD_KM:
                continue
            days = (g["window"][0] - m["last_start"]) / DAY
            if 0 < days <= OTHER_DAYS and abs((days + 0.5) % 1 - 0.5) * 24 <= 2:
                home = m
                break
        if home:
            home["notices"] += [k for k in g["notices"] if k not in home["notices"]]
            home["last_start"] = g["window"][0]
            home["method"] = home["method"] if home["method"] in ("stated", "touching") else g["method"]
            home["site"] = home["site"] or g["site"]
        else:
            merged.append({**g, "last_start": g["window"][0]})
    for g in merged:
        slots = [s for k in g["notices"] for s in slots_of(left[k])]
        g["window"] = (min(s[0] for s in slots), max(s[1] for s in slots))
        if g["pad"]:
            bs = [b for k in g["notices"] for b in ((notice_fit(left[k], g["pad"], g["site"]) or {}).get("bearings") or [])]
            g["azimuth"] = mean_bearing(bs) if bs else None
            g["inclination"] = inclination(g["pad"][0], g["azimuth"]) if bs else None
    return sorted(merged, key=lambda g: g["window"][0])


def _group(keys: list[str], pool: dict, pad, name, country, method, azimuth, candidates=None) -> dict:
    slots = [s for k in keys for s in slots_of(pool[k])]
    return {"notices": list(keys), "pad": pad, "site": name, "country": country, "method": method, "azimuth": azimuth,
            "inclination": inclination(pad[0], azimuth) if pad and azimuth is not None else None,
            "site_candidates": candidates or [], "window": (min(s[0] for s in slots), max(s[1] for s in slots))}


def _split(pool: dict[str, dict], sites: dict, seen: list, pads: list) -> list[dict]:
    """One time group, split by source."""
    pool = dict(pool)
    out: list[dict] = []
    # (a) a launch point a notice states or closes; the point that explains the most notices first
    while True:
        best = None
        for k in pool:
            pad = launch_point(pool[k])
            if not pad:
                continue
            name, d = min(((n, distance_km(pad, v[:2])) for n, v in sites.items()), key=lambda x: x[1])
            name = name if d <= (300 if "海上" in name else 60) else None
            country = sites[name][2] if name else (pool[k].get("country") if pool[k].get("country") in OWN_LAUNCH_ONLY else pool[k].get("actor"))
            kept, az, _p = _take(pool, pad, country, [k], name)
            if k in kept and (best is None or len(kept) > len(best[0])):
                best = (kept, az, pad, name, country)
        if not best:
            break
        kept, az, pad, name, country = best
        out.append(_group(kept, pool, pad, name, country, "stated", az))
        for x in kept:
            pool.pop(x)
    # (b) a known site an area reaches (a corridor drawn from the pad). Not the listed point of a site at sea: it stands
    # for a stretch of water (a corridor from 酒泉 to the Yellow Sea, A6095/26, runs over 海陽's point)
    for name, (lat, lon, cc) in sites.items():
        if "海上" in name:
            continue
        seed = [k for k, n in pool.items() if allowed(n, cc) and any(a["ring"] is not None and on_pad(a, (lat, lon)) for a in n["areas"])]
        if seed:
            kept, az, _p = _take(pool, (lat, lon), cc, seed, name)
            if any(k in kept for k in seed):
                out.append(_group(kept, pool, (lat, lon), name, cc, "touching", az))
                for x in kept:
                    pool.pop(x)
    # (c) the known site two or more places line up with. Two places line up with one of a dozen sites by chance often
    # enough, so two need a second sign: a long side that points back at the site, or closures of the site's own
    # country that begin together. Three places or more are sign enough.
    while len(pool) >= 1:
        allowed_cc = _site_countries(list(pool.values()))
        best = None
        for name, (lat, lon, cc) in sites.items():
            if allowed_cc is not None and cc not in allowed_cc:
                continue
            kept, az, fit = _take(pool, (lat, lon), cc, [], name)
            places = []
            for k in kept:
                for a in pool[k]["areas"]:
                    if not on_pad(a, (lat, lon)) and distance_km((lat, lon), a["centre"]) >= 30 and \
                            all(distance_km(a["centre"], q) > 20 for q in places):
                        places.append(a["centre"])
            if len(places) < 2:
                continue
            bs = [bearing((lat, lon), q) for q in places]
            spread = max(turn(b, mean_bearing(bs)) for b in bs) * 2
            starts = [slots_of(pool[k])[0][0] for k in kept]
            sign = len(places) >= 3 or any(fit[k]["axis"] is not None and fit[k]["axis"] <= AXIS_OK for k in kept) or \
                (all(pool[k].get("country") == cc for k in kept) and cc in OWN_LAUNCH_ONLY and max(starts) - min(starts) <= SAME_START)
            if sign and spread <= ALONG_DEG and (best is None or (len(places), -spread) > (best[0], -best[1])):
                best = (len(places), spread, name, kept, az)
        if not best:
            break
        _, _, name, kept, az = best
        lat, lon, cc = sites[name]
        out.append(_group(kept, pool, (lat, lon), name, cc, "aligned", az))
        for x in kept:
            pool.pop(x)
    # (d) one place: the site its long side points back at. Measured from the known sites and from the pads the schedule
    # has used (a launch at sea is not at the listed point of its sea site). A site is named when the area was used
    # from it alone before; or when it is the only one within AXIS_ONLY, or clearly the closest (within AXIS_BEST, the
    # next AXIS_CLEAR behind). A NOTAM may give only the part of an area inside its FIR, whose long side is not the
    # flight's (A6095/26, cut at 124E, points at 太原 and came from 酒泉): from a NOTAM alone only a pad of the schedule
    # is named, and the sites it points at are given as candidates.
    pointed: dict[str, list[str]] = {}   # the sites the long side points back at, when none of them is named
    for k in list(pool):
        n = pool[k]
        if len(n["areas"]) != 1 or n["areas"][0]["axis"] is None:
            continue
        a = n["areas"][0]
        cand: dict = {}
        for name, lat, lon, cc, used in [(name, v[0], v[1], v[2], False) for name, v in sites.items()] + [(*q, True) for q in pads]:
            d = distance_km((lat, lon), a["centre"])
            b = bearing((lat, lon), a["centre"])
            # east to south-south-west: the directions East Asian sites launch to orbit in
            if allowed(n, cc) and 100 <= d <= MAX_KM and ORBITAL[0] <= b <= ORBITAL[1] and \
                    any(lo <= b <= hi for lo, hi in AZIMUTHS.get(name, [ORBITAL])):
                g = axis_gap(heading_at((lat, lon), a["centre"]), a["axis"])
                if g <= AXIS_ONLY and (name not in cand or g < cand[name][0]):
                    cand[name] = (g, (lat, lon), cc, used)
        order = sorted(cand, key=lambda name: cand[name][0])
        before = _used_from(seen, a["centre"])
        known = [name for name in order if before.get(name)]
        pick = None
        if len(known) == 1:
            pick = known[0]
        elif len(order) == 1 or (len(order) > 1 and cand[order[0]][0] <= AXIS_BEST and cand[order[1]][0] - cand[order[0]][0] >= AXIS_CLEAR):
            pick = order[0] if n.get("source") == "maritime" or cand[order[0]][3] else None
        if pick:
            _g, pad, cc, _used = cand[pick]
            out.append(_group([k], pool, pad, pick, cc, "axis", bearing(pad, a["centre"])))
            pool.pop(k)
        elif order:
            pointed[k] = order
    # (e) no site: one group per neighbourhood
    rest: list[list[str]] = []
    for k in pool:
        c = pool[k]["areas"][0]["centre"]
        home = next((g for g in rest if any(distance_km(c, a["centre"]) <= GROUP_KM for x in g for a in pool[x]["areas"])), None)
        (home.append(k) if home else rest.append([k]))
    for g in rest:
        cands = sorted({name for k in g for name in pointed.get(k, [])})
        cc = next(iter(_site_countries([pool[k] for k in g]) or []), None) if len(_site_countries([pool[k] for k in g]) or []) == 1 else None
        out.append(_group(g, pool, None, None, cc, "none", None, cands))
    return out
