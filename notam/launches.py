"""Keep a history of launch-related NOTAMs / navigational warnings and tell which launch each belongs to.

  python -m notam.launches EXTRACT.json

EXTRACT.json comes from notam/extract.mjs. NOTAM Watch publishes only the notices that are in force or coming, so this
file keeps every launch notice seen (docs/data/launches/notices.json) and rebuilds the rest from that history:

  events.json   every group of notices, with its launch source: the launch of the schedule (Launch Library 2) the
                notices belong to, or the site told from the notices themselves, or none. The rules are in
                notam/attribution.py.
  zones.json    the launches of the 区域 screen (notam/launch_zones.py).

These are readings of the published hazard areas, not confirmation that a launch took place: launches slip or are
cancelled after notices are issued.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from notam import attribution as A
from notam import launch_zones as Z

OUT = Path(__file__).resolve().parent.parent / "docs" / "data" / "launches"
MILITARY = OUT.parent / "notam" / "military.json"
FAA_SEARCH = "https://notams.aim.faa.gov/notamSearch/nsapp.html#/"  # as notam/extract.mjs
SITES = {  # name: (lat, lon, country)
    "酒泉": (40.96, 100.29, "CN"), "太原": (38.85, 111.61, "CN"), "西昌": (28.25, 102.03, "CN"),
    "文昌": (19.61, 110.95, "CN"), "海陽（海上発射）": (35.0, 122.0, "CN"),
    "西海（東倉里）": (39.66, 124.71, "KP"), "平壌周辺": (39.03, 125.75, "KP"),
    "済州沖（海上発射）": (33.22, 126.37, "KR"),
    "種子島": (30.40, 130.97, "JP"), "内之浦": (31.25, 131.08, "JP"), "羅老": (34.43, 127.53, "KR"),
    "ボストーチヌイ": (51.88, 128.33, "RU"),
}
inclination = A.inclination


def _places(keys: list[str], notices: dict[str, dict]) -> list[list[float]]:
    """The separate places of a group of notices (the same place in a NOTAM and a warning counts once)."""
    out: list = []
    for k in keys:
        for a in notices[k].get("areas") or []:
            if all(A.distance_km(a["centre"], q) > 20 for q in out):
                out.append(a["centre"])
    return [[round(c[0], 3), round(c[1], 3)] for c in out]


def _stamp(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%MZ")


def events(notices: dict[str, dict], ll2: list[dict] | None = None, now: datetime | None = None, att: dict | None = None) -> tuple[list[dict], list[dict]]:
    """(events, recorded launches) of events.json from the attribution (notam/attribution.py).

    An event is one launch source with its notices: method "schedule" (a launch of Launch Library 2; site is its pad),
    "stated" (a notice gives or closes the launch point), "touching" (an area reaches a known site), "aligned" (the
    places line up with a known site), "axis" (the long side of one area points back at one known site) or "none".
    Interception airspace (prepared against a launch, around the defender) is one event per notice, never a source.
    The recorded launches are the East Asian launches of the schedule, each with its event (event_index) or None."""
    now = now or datetime.now(timezone.utc)
    att = att or A.attribute(notices, ll2 or [], SITES, now, Z.DONE)
    out, of_row = [], {}
    for j, row in enumerate(att["rows"]):
        if not row["notices"]:
            continue
        keys = sorted(row["notices"], key=lambda k: A.slots_of(notices[k])[0][0])
        slots = [f["slot"] for f in row["notices"].values()]
        r = row["r"]
        of_row[j] = len(out)
        out.append({
            "window_start_utc": _stamp(min(s[0] for s in slots)), "window_end_utc": _stamp(max(s[1] for s in slots)),
            "areas": _places(keys, notices), "notices": keys, "method": "schedule", "site": row["site"], "country": row["country"],
            "site_latlon": [row["pad"][0], row["pad"][1]],
            **({"azimuth_deg": round(row["azimuth"], 1), "inclination_deg": A.inclination(row["pad"][0], row["azimuth"])}
               if row["azimuth"] is not None else {}),
            **({"other_day": [k for k in keys if row["notices"][k].get("other_day")]} if any(f.get("other_day") for f in row["notices"].values()) else {}),
            "recorded_launches": [{k: r.get(k) for k in ("ll2_id", "name", "status", "net_utc", "rocket", "orbit", "pad")}],
        })
    for g in att["groups"]:
        out.append({
            "window_start_utc": _stamp(g["window"][0]), "window_end_utc": _stamp(g["window"][1]),
            "areas": _places(g["notices"], notices), "notices": list(g["notices"]), "method": g["method"], "site": g["site"],
            "country": g["country"], **({"site_latlon": [g["pad"][0], g["pad"][1]]} if g["pad"] else {}),
            **({"azimuth_deg": round(g["azimuth"], 1), "inclination_deg": g["inclination"]} if g["azimuth"] is not None else {}),
            **({"site_candidates": g["site_candidates"]} if g["site_candidates"] else {}),
        })
    for k, n in notices.items():
        slots = A.slots_of(n)
        if n.get("kind") == "intercept" and slots:
            out.append({"window_start_utc": _stamp(slots[0][0]), "window_end_utc": _stamp(slots[-1][1]),
                        "areas": _places([k], notices), "notices": [k], "method": "none", "site": None, "intercept": True})
    order = sorted(range(len(out)), key=lambda i: out[i]["window_start_utc"])
    place = {old: new for new, old in enumerate(order)}
    recorded = []
    for j, row in enumerate(att["rows"]):
        r = row["r"]
        recorded.append({**{k: r.get(k) for k in ("ll2_id", "name", "status", "net_utc", "rocket", "provider", "orbit",
                                                   "mission_type", "pad", "location", "country", "lat", "lon", "url", "slug")},
                         "event_index": place[of_row[j]] if j in of_row else None})
    return [out[i] for i in order], sorted(recorded, key=lambda x: x["net_utc"] or "")


def merge(history: dict, extract: dict) -> dict:
    seen = history.setdefault("notices", {})
    now, before = extract["retrieved_utc"], history.get("last_retrieved_utc")
    for n in extract["notices"]:
        prev = seen.get(n["key"])
        seen[n["key"]] = {**n, "first_seen_utc": prev["first_seen_utc"] if prev else now, "last_seen_utc": now}
    # a Pacific location that could not be read this time: what the collection before saw there counts as seen (a notice
    # already gone stays gone)
    missing = set(extract.get("pacific_missing") or [])
    for k, n in seen.items():
        if k.count(":") == 2 and k.split(":")[1] in missing and before and n["last_seen_utc"] == before:
            n["last_seen_utc"] = now
    # NOTAMs that another NOTAM cancelled or replaced (notam/extract.mjs replacedNotams), kept for the notices stored here
    ended = history.setdefault("replaced", {})
    ended.update({k: v for k, v in (extract.get("replaced") or {}).items() if k in seen})   # the newest list for a key
    # when the collections ran (the newest 600: half a year at four a day). A notice gone from two of them before its end
    # was taken down (notam/launch_zones.py withdrawn); the times the notices were seen do not give every collection.
    history["retrievals"] = sorted(set(history.get("retrievals") or []) | {now})[-600:]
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


def live_notices(history: dict) -> dict[str, dict]:
    """The stored notices as they are used: without the cancelled ones and those taken down before they began, cut at
    the time they were taken down while in force, with kind, issuer, periods and areas, each warning once."""
    gone = Z.cancelled_keys(list(history["notices"].values()))
    drop, cut = Z.withdrawn(history)
    return Z.dedupe({k: Z.normalise(Z.cut_short(n, cut[k]) if k in cut else n)
                     for k, n in history["notices"].items() if k not in gone and k not in drop})


def main(path: str) -> int:
    extract = json.loads(Path(path).read_text(encoding="utf-8"))
    OUT.mkdir(parents=True, exist_ok=True)
    hist_path = OUT / "notices.json"
    history = json.loads(hist_path.read_text(encoding="utf-8")) if hist_path.exists() else {}
    history = merge(history, extract)
    history = backfill_links(history, json.loads(MILITARY.read_text(encoding="utf-8")) if MILITARY.exists() else None)
    hist_path.write_text(json.dumps(history, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    notices = live_notices(history)
    ll2_path = OUT / "ll2.json"
    ll2 = list(json.loads(ll2_path.read_text(encoding="utf-8")).get("launches", {}).values()) if ll2_path.exists() else []
    now = datetime.now(timezone.utc)
    att = A.attribute(notices, ll2, SITES, now, Z.DONE)
    ev, recorded = events(notices, ll2, now, att)
    (OUT / "events.json").write_text(json.dumps({
        "generated_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sites": {k: list(v) for k, v in SITES.items()}, "events": ev, "recorded_launches": recorded,
    }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    zones = Z.build(notices, SITES, now, ll2, att)
    (OUT / "zones.json").write_text(json.dumps(zones, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    by = {m: sum(1 for e in ev if e["method"] == m and not e.get("intercept")) for m in ("schedule", "stated", "touching", "aligned", "axis", "none")}
    print(f"::notice::launches {len(zones['launches'])} (within {Z.LAUNCH_HORIZON_DAYS} days), "
          f"{sum(1 for x in zones['launches'] if not x['site'])} with no site told")
    print(f"::notice::launch notices stored {len(history['notices'])}, in use {len(notices)}, events {len(ev)} "
          f"({' '.join(f'{k}={v}' for k, v in by.items())})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
