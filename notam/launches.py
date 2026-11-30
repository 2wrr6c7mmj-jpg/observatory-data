"""Keep a history of launch-related NOTAMs / navigational warnings and infer
launch sites and azimuths from the hazard areas.

  python -m notam.launches EXTRACT.json

EXTRACT.json comes from notam/extract.mjs. NOTAM Watch publishes only the
notices that are currently valid, so this file keeps every launch notice seen
(docs/data/launches/notices.json) and rebuilds the events from that history.

Inference (events.json):
  1. Notices whose validity windows overlap and that start within 12 hours of
     each other, and whose areas lie within 4,000 km, form one event.
  2. For each known launch site, the bearings from the site to the area
     centres are computed. Areas downrange of one launch lie close to a
     single ray from the site, so the site with the smallest bearing spread
     (at most 8 degrees, at least two areas) is taken, and the mean bearing is
     the launch azimuth. With one area only, the nearest site is reported as
     a weak candidate.
  3. The orbit inclination implied by the azimuth: cos i = cos(latitude) x sin(azimuth).

These are estimates from the published hazard areas, not confirmation that a
launch took place: launches slip or are cancelled after notices are issued.
"""
from __future__ import annotations

import json
import math
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from notam import launch_zones as Z

OUT = Path(__file__).resolve().parent.parent / "docs" / "data" / "launches"
MILITARY = OUT.parent / "notam" / "military.json"
FAA_SEARCH = "https://notams.aim.faa.gov/notamSearch/nsapp.html#/"  # as notam/extract.mjs
EARTH_KM = 6371.0
SITES = {  # name: (lat, lon, country)
    "酒泉": (40.96, 100.29, "CN"), "太原": (38.85, 111.61, "CN"), "西昌": (28.25, 102.03, "CN"),
    "文昌": (19.61, 110.95, "CN"), "海陽（海上発射）": (35.0, 122.0, "CN"),
    "西海（東倉里）": (39.66, 124.71, "KP"), "平壌周辺": (39.03, 125.75, "KP"),
    "済州沖（海上発射）": (33.22, 126.37, "KR"),
    "種子島": (30.40, 130.97, "JP"), "内之浦": (31.25, 131.08, "JP"), "羅老": (34.43, 127.53, "KR"),
    "ボストーチヌイ": (51.88, 128.33, "RU"),
}
MAX_SPREAD_DEG = 8.0
# A notice issued by one of these countries (its FIR, or its maritime authority: launch_zones.issuer_of) is for that
# country's own launch: a group holding one is given only a site of the same country (2026-11-30: two Lanzhou FIR
# closures, A6229/26 and A6107/26, lined up with 西海（東倉里）; Chinese MSA warnings off Zhejiang were put on 済州沖).
# Japan and the Philippines (and Taiwan) publish the downrange areas of other countries' launches, so their notices
# do not decide the country.
OWN_LAUNCH_ONLY = {"CN", "KP", "RU"}  # KR left out: its FIR also gives the drop areas of the North's launches
EAST_ASIA = (-10.0, 60.0, 90.0, 160.0)  # lat min, lat max, lon min, lon max


def parse_time(s: str | None) -> datetime | None:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc) if s else None


def centre(shapes: list[dict]) -> tuple[float, float] | None:
    pts = [p for s in shapes for p in (s["points"][:1] if s.get("kind") == "circle" else s["points"])]
    if not pts:
        return None
    # Average on the unit sphere so that areas across the antimeridian stay correct.
    x = sum(math.cos(math.radians(a)) * math.cos(math.radians(b)) for a, b in pts)
    y = sum(math.cos(math.radians(a)) * math.sin(math.radians(b)) for a, b in pts)
    z = sum(math.sin(math.radians(a)) for a, _ in pts)
    return (round(math.degrees(math.atan2(z, math.hypot(x, y))), 3), round(math.degrees(math.atan2(y, x)), 3))


def distance_km(a, b) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * EARTH_KM * math.asin(math.sqrt(h))


def bearing(a, b) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    y = math.sin(lo2 - lo1) * math.cos(la2)
    x = math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(lo2 - lo1)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def circular_mean_and_spread(angles: list[float]) -> tuple[float, float]:
    s = sum(math.sin(math.radians(a)) for a in angles)
    c = sum(math.cos(math.radians(a)) for a in angles)
    mean = (math.degrees(math.atan2(s, c)) + 360) % 360
    spread = max(abs((a - mean + 180) % 360 - 180) for a in angles) * 2
    return mean, spread


def inclination(site_lat: float, azimuth: float) -> float:
    v = math.cos(math.radians(site_lat)) * math.sin(math.radians(azimuth))
    return round(math.degrees(math.acos(max(-1.0, min(1.0, v)))), 1)


def site_countries(notices: list[dict]) -> set[str] | None:
    """The countries whose sites a group of notices may be given: None (any), or the one launching country whose own
    notices are in the group (an empty set when notices of two such countries are mixed)."""
    own = {n.get("country") for n in notices} & OWN_LAUNCH_ONLY
    if not own:
        return None
    return own if len(own) == 1 else set()


def _sites(countries: set[str] | None) -> dict:
    return SITES if countries is None else {k: v for k, v in SITES.items() if v[2] in countries}


def infer_site(centres: list[tuple[float, float]], countries: set[str] | None = None) -> dict:
    sites = _sites(countries)
    if not centres or not sites:
        return {"method": "none"}
    if len(centres) == 1:
        name, d = min(((n, distance_km(s[:2], centres[0])) for n, s in sites.items()), key=lambda x: x[1])
        if d > 1500:
            return {"method": "none"}
        return {"method": "nearest-only", "site": name, "country": SITES[name][2], "distance_km": round(d)}
    best = None
    for name, (lat, lon, country) in sites.items():
        ds = [distance_km((lat, lon), c) for c in centres]
        if min(ds) < 30 or max(ds) > 4500:
            continue
        mean, spread = circular_mean_and_spread([bearing((lat, lon), c) for c in centres])
        if spread <= MAX_SPREAD_DEG and (best is None or spread < best[1]):
            best = (name, spread, mean, country, lat)
    if best is None:
        return {"method": "unaligned"}
    name, spread, mean, country, lat = best
    return {"method": "aligned", "site": name, "country": country, "azimuth_deg": round(mean, 1),
            "bearing_spread_deg": round(spread, 1), "inclination_deg": inclination(lat, mean)}


def stated_site_inference(pos: list[float], centres: list[tuple[float, float]]) -> dict:
    """The site the notice states, named after a known site within 50 km, with the azimuth to the areas."""
    name = next((n for n, s in SITES.items() if distance_km(s[:2], pos) <= 50), None)
    out = {"method": "stated", "site_latlon": pos, **({"site": name, "country": SITES[name][2]} if name else {})}
    far = [c for c in centres if distance_km(pos, c) >= 30]
    if far:
        mean, spread = circular_mean_and_spread([bearing(pos, c) for c in far])
        if spread <= 2 * MAX_SPREAD_DEG:
            out.update(azimuth_deg=round(mean, 1), inclination_deg=inclination(pos[0], mean))
    return out


TOUCH_KM = 80.0


def touching_site(notices: list[dict], countries: set[str] | None = None) -> str | None:
    """The known site that one of the areas reaches: a corridor drawn from the pad (China's closure A6094/26 runs from
    酒泉 to the Yellow Sea). A vertex within TOUCH_KM of the site, or the site inside a polygon."""
    for name, (lat, lon, _) in _sites(countries).items():
        for n in notices:
            for s in n.get("shapes", []):
                pts = s.get("points") or []
                if s.get("kind") == "polygon" and len(pts) >= 3 and (
                        any(distance_km((lat, lon), p) <= TOUCH_KM for p in pts) or _inside((lat, lon), pts)):
                    return name
    return None


def _inside(p, poly) -> bool:
    x, y, inside = p[1], p[0], False
    for i in range(len(poly)):
        (y1, x1), (y2, x2) = poly[i], poly[i - 1]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def in_east_asia(c) -> bool:
    return EAST_ASIA[0] <= c[0] <= EAST_ASIA[1] and EAST_ASIA[2] <= c[1] <= EAST_ASIA[3]


def events(notices: list[dict]) -> list[dict]:
    """Group notices into launches. Interception airspace (prepared against a launch, around the defender) is
    never grouped with the hazard areas of a launch, so it cannot pull the site inference off."""
    # A notice whose text is not about a launch (ground firing with a "missile", a detour route) is left out.
    ev = _events([n for n in notices if n.get("kind", "rocket") not in (None, "intercept")])
    for n in notices:
        if n.get("kind") == "intercept":
            ev.extend({**{k: v for k, v in e.items() if k in ("window_start_utc", "window_end_utc", "areas", "notices")},
                       "method": "none", "intercept": True} for e in _events([n]))
    return sorted(ev, key=lambda e: e["window_start_utc"])


def _events(notices: list[dict]) -> list[dict]:
    items = []
    for n in notices:
        c = centre(n["shapes"])
        start, end = parse_time(n["start_utc"]), parse_time(n["end_utc"])
        if c and start and in_east_asia(c):
            items.append((start, end or start + timedelta(hours=6), c, n))
    items.sort(key=lambda x: x[0])
    groups: list[list] = []
    for it in items:
        for g in groups:
            g_start = min(x[0] for x in g)
            if abs((it[0] - g_start).total_seconds()) <= 12 * 3600 and any(it[0] <= x[1] and x[0] <= it[1] for x in g) \
                    and all(distance_km(it[2], x[2]) <= 4000 for x in g):
                g.append(it)
                break
        else:
            groups.append([it])
    out = []
    for g in groups:
        # Several notices may describe the same area (aviation + maritime); count each place once.
        centres = []
        for _, _, c, _ in g:
            if all(distance_km(c, k) > 20 for k in centres):
                centres.append(c)
        stated = next((x[3]["stated_site"] for x in g if x[3].get("stated_site")), None)
        allowed = site_countries([x[3] for x in g])
        touch = None if stated else touching_site([x[3] for x in g], allowed)
        if touch:
            inf = {**stated_site_inference(list(SITES[touch][:2]), centres), "method": "touching", "site": touch, "country": SITES[touch][2]}
        else:
            inf = stated_site_inference(stated, centres) if stated else infer_site(centres, allowed)
        out.append({
            "window_start_utc": min(x[0] for x in g).strftime("%Y-%m-%dT%H:%MZ"),
            "window_end_utc": max(x[1] for x in g).strftime("%Y-%m-%dT%H:%MZ"),
            "areas": [list(c) for c in centres],
            "notices": [x[3]["key"] for x in g],
            **inf,
        })
    return out


def parse_ll2_time(s: str | None) -> datetime | None:
    if not s:
        return None
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)


def match_launches(ev: list[dict], ll2: list[dict], slack_hours: float = 6) -> list[dict]:
    """Pair NOTAM-based events with launches recorded in Launch Library 2.

    A recorded launch matches an event when its time (NET) falls inside the
    event's window (+-slack) and its pad lies within 300 km of the inferred
    site, or, for events without an aligned site, within 2,500 km of the first
    hazard area. Returns the East Asian recorded launches, each with the
    matched event index (or None: no hazard notice was seen for it).
    """
    out = []
    for r in ll2:
        t = parse_ll2_time(r.get("net_utc"))
        if t is None or r.get("lat") is None or not in_east_asia((r["lat"], r["lon"])):
            continue
        pad = (r["lat"], r["lon"])
        hit = None
        for i, e in enumerate(ev):
            start = datetime.strptime(e["window_start_utc"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)
            end = datetime.strptime(e["window_end_utc"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)
            if not (start - timedelta(hours=slack_hours) <= t <= end + timedelta(hours=slack_hours)):
                continue
            if e.get("intercept"):
                continue
            if e.get("method") in ("stated", "touching"):
                near = distance_km(pad, tuple(e["site_latlon"])) <= 300
            elif e.get("method") == "aligned":
                near = distance_km(pad, SITES[e["site"]][:2]) <= 300
            elif len(e["areas"]) >= 2:
                # no known site lines up: the pad itself must line up with the areas
                near = all(distance_km(pad, tuple(a)) <= 4500 for a in e["areas"]) and \
                    circular_mean_and_spread([bearing(pad, tuple(a)) for a in e["areas"]])[1] <= MAX_SPREAD_DEG
            else:
                near = bool(e["areas"]) and distance_km(pad, tuple(e["areas"][0])) <= 1500
            if near:
                hit = i
                break
        out.append({**{k: r.get(k) for k in ("ll2_id", "name", "status", "net_utc", "rocket", "provider", "orbit",
                                             "mission_type", "pad", "location", "country", "lat", "lon", "url", "slug")},
                    "event_index": hit})
        if hit is not None:
            ev[hit].setdefault("recorded_launches", []).append(
                {k: r.get(k) for k in ("ll2_id", "name", "status", "net_utc", "rocket", "orbit", "pad")})
    return sorted(out, key=lambda x: x["net_utc"] or "")


def merge(history: dict, extract: dict) -> dict:
    seen = history.setdefault("notices", {})
    now = extract["retrieved_utc"]
    for n in extract["notices"]:
        prev = seen.get(n["key"])
        seen[n["key"]] = {**n, "first_seen_utc": prev["first_seen_utc"] if prev else now, "last_seen_utc": now}
    history["last_snapshot"] = extract.get("snapshot")
    history["last_retrieved_utc"] = now
    return history


def _http(url) -> str | None:
    return url if isinstance(url, str) and url.startswith(("https://", "http://")) else None


def backfill_links(history: dict, military: dict | None) -> dict:
    """Give the stored notices kept before the extract carried them their publisher's URL and location.

    The URL and the location (aviation: the FIR of field A) come from docs/data/notam/military.json, which reads the
    same NOTAM Watch snapshot, so the keys match. An aviation notice without one gets FAA NOTAM Search, the place every
    aviation item is read at, and its authority (the item's location) as the location. Values already stored stay."""
    found = {}
    for it in (military or {}).get("items") or []:
        if isinstance(it, dict) and it.get("key"):
            found[it["key"]] = (_http((it.get("source") or {}).get("url")), (it.get("issuer") or {}).get("code"))
    for k, n in (history.get("notices") or {}).items():
        url, loc = found.get(k, (None, None))
        if n.get("source") == "aviation":
            url, loc = url or FAA_SEARCH, loc or n.get("authority")
        if not n.get("url") and url:
            n["url"] = url
        if not n.get("location") and loc:
            n["location"] = loc
    return history


def main(path: str) -> int:
    extract = json.loads(Path(path).read_text(encoding="utf-8"))
    OUT.mkdir(parents=True, exist_ok=True)
    hist_path = OUT / "notices.json"
    history = json.loads(hist_path.read_text(encoding="utf-8")) if hist_path.exists() else {}
    history = merge(history, extract)
    history = backfill_links(history, json.loads(MILITARY.read_text(encoding="utf-8")) if MILITARY.exists() else None)
    hist_path.write_text(json.dumps(history, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    gone = Z.cancelled_keys(list(history["notices"].values()))
    notices = {k: Z.normalise(n) for k, n in history["notices"].items() if k not in gone}
    ev = events(list(notices.values()))
    ll2_path = OUT / "ll2.json"
    ll2 = list(json.loads(ll2_path.read_text(encoding="utf-8")).get("launches", {}).values()) if ll2_path.exists() else []
    recorded = match_launches(ev, ll2)
    (OUT / "events.json").write_text(json.dumps({
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sites": {k: list(v) for k, v in SITES.items()}, "events": ev, "recorded_launches": recorded,
    }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    zones = Z.build(ev, notices, SITES, datetime.now(timezone.utc), ll2)
    (OUT / "zones.json").write_text(json.dumps(zones, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"::notice::launch zones {len(zones['events'])} (in force or within {Z.HORIZON_DAYS} days); "
          f"launches {len(zones['launches'])} (within {Z.LAUNCH_HORIZON_DAYS} days)")
    print(f"::notice::launch notices stored {len(history['notices'])}, events {len(ev)} "
          f"({sum(1 for e in ev if e['method'] == 'aligned')} aligned)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
