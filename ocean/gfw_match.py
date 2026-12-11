"""Mark the open-sea candidates with what Global Fishing Watch (GFW) says about the same Sentinel-1 pass.

GFW detects vessels in the same Sentinel-1 scenes and matches each detection with AIS. Its 4Wings report gives
the detections on a 0.01 degree grid per hour, split by "matched with AIS" or not (about five days after the
pass). For every pass of the open-sea monitor (docs/data/ocean/monitor/candidates/) old enough to be in GFW,
each of our candidates gets one of:

    ais      a GFW detection matched with AIS lies within RADIUS_KM (a vessel that was transmitting: merchant
             ships, fishing vessels and the like)
    no_ais   a GFW detection not matched with AIS lies within RADIUS_KM (GFW saw a vessel there too, and no
             AIS track fits it)
    none     GFW has no detection there (a false alarm of ours, a fixed object, or a vessel GFW missed)

A no_ais candidate also gets GFW's fishing call (neural_vessel_type) of the detection it was matched with: the
"not matched" cell nearest to it. GFW's call (Paolo et al. 2024, Nature) is a model whose inputs are the length
estimated from the SAR image and rasters of the surroundings of the detection (density and mean length of SAR
vessels, depth, distance from port, AIS non-fishing vessels, sea temperature, current, chlorophyll and the
like), trained on the identities of AIS vessels; the place weighs heavily. The same cell among the
"not matched" detections called "Likely Fishing" or "Likely non-fishing" gives

    fishing      GFW calls it likely fishing
    non_fishing  GFW calls it likely non-fishing (warships, coast guard and merchant ships all fall here)
    mid          neither call on that cell (the model's score in between), or both on it

A failed type request leaves the match without types; those, and passes matched before the type existed, get it
later, a few per run (TYPE_BACKFILL).

Two discounts take candidates out of the headline count of "no AIS, non-fishing" (sixth item of a mark, discount):

    lane  a no_ais candidate called non_fishing or mid in a 0.1 degree cell where AIS cargo vessels (GFW's cargo
          includes tankers) spend LANE_MIN_H hours a month or more on average over twelve months
          (public-global-presence). The grid is taken again once a month (lanes.json keeps the band of each cell).
    rx    every other no_ais candidate of a pass whose AIS reception looks poor: among GFW's non-fishing detections
          on the lanes (L >= LANE_MIN_H) at the pass's time, fewer than RX_MIN_RATE were matched with AIS (with
          RX_MIN_N or more of them). Passes of the same time (different areas of one satellite pass) are measured
          together.

Passes matched before the discounts get them later, a few per run (LANE_BACKFILL).
Only this mark, the candidate's position and class, and counts are written (docs/data/ocean/gfw/). GFW's own
rows are not stored or published, and vessel-level queries are not used. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

VERSION = "gfw-match-3"
URL = "https://gateway.api.globalfishingwatch.org/v3/4wings/report"
DATASET = "public-global-sar-presence:latest"
ATTRIBUTION = "Powered by Global Fishing Watch. https://globalfishingwatch.org"
SOURCE = ("AIS との一致：Global Fishing Watch の Sentinel-1 の船の検出（public-global-sar-presence、CC BY-NC 4.0）。"
          "候補：Contains modified Copernicus Sentinel data")
RADIUS_KM = 0.8        # a 0.01 degree cell is about 1.1 km x 1.0 km; our position against the cell centre
LAG_DAYS = 5           # GFW serves detections up to five days ago
RECHECK_DAYS = 4       # a pass is matched again each day for this long after it first becomes due (late arrivals)
GIVE_UP_DAYS = 21      # a pass GFW still has nothing for is left as it is after this
PAUSE_S = 1.0          # one report at a time per token
TRIES = 3              # GFW now and then answers 404 for a moment (its own datasets lookup); asked again it works
RETRY_S = 5.0
TIMEOUT_S = 90         # a report that times out is not asked again
BUDGET_S = 15 * 60     # no report is started after this (the job has 20 minutes)
TYPE_BACKFILL = 30     # passes without their type that get it per run (3 reports each)
SAME_CELL_DEG = 0.001  # cells of two reports are the same cell (0.01 degree grid)
TYPES = {"fishing": "Likely Fishing", "non_fishing": "Likely non-fishing"}   # "Other/Unknown" never has a cell
FIELDS = ["lon", "lat", "class", "mark", "type", "discount"]
LANE_KEYS = ("A_no_ais_non_fishing_counted", "A_no_ais_non_fishing_lane", "B_no_ais_non_fishing_lane",
             "rx_lane_matched", "rx_lane_unmatched", "rx_rate", "rx_ok", "lane_grid")
SERIES_KEYS = ("area", "acquired_utc", "A_ais", "A_no_ais", "A_none", "B_ais", "B_no_ais", "B_none",
               "A_no_ais_fishing", "A_no_ais_non_fishing", "A_no_ais_mid", "B_no_ais_fishing", "B_no_ais_non_fishing", "B_no_ais_mid",
               "gfw_cells_ais", "gfw_cells_no_ais", "gfw_cells_fishing", "gfw_cells_non_fishing", "checked_utc", "type_checked_utc") + LANE_KEYS
# (3) the cargo lanes: GFW's AIS presence of cargo vessels (tankers included) on the 0.1 degree grid by month
LANE_DATASET = "public-global-presence:latest"
LANE_FILTER = "vessel_type = 'cargo'"
LANE_BOX = [113.5, 20.4, 129.5, 31.5]   # all monitor areas
LANE_MONTHS = 12
LANE_REFRESH_DAY = 5   # from this day of the month the grid ending with the month before is due (GFW's presence lags about 96 h)
LANE_MAX_DROP = 0.3    # a new grid with this share fewer lane cells (band 2 and 3) than the one there is is not taken
LANE_BANDS = (30.0, 100.0, 300.0)   # band 1: 30-100, 2: 100-300, 3: 300 and more (cargo hours a month)
LANE_MIN_H = 100.0     # a cell at or above this is a lane (band 2 and 3)
LANE_TYPES = ("non_fishing", "mid")
LANE_TIMEOUT_S = 240   # one report of about 1.35 million rows takes about 33 s
LANE_BACKFILL = 40     # passes without the discounts that get them per run (2 reports each)
# (2) AIS reception per pass
RX_MIN_N = 10
RX_MIN_RATE = 0.80
USER_AGENT = "observatory-data/1"


class GfwError(Exception):
    """The report did not come back as usable JSON (status and a short reason; never the token)."""

    def __init__(self, msg: str, retry: bool = False):
        super().__init__(msg)
        self.retry = retry


class OutOfTime(GfwError):
    """The run's time is used up: no more reports are started."""


def parse_utc(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def region(bbox) -> dict:
    w, s, e, n = bbox
    return {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {}, "geometry": {
        "type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]}}]}


def hours_of(acquired: datetime) -> set[str]:
    """The hour labels of GFW ("2026-10-31 10:00") a pass can fall under: its own, and the next or the last one near the hour."""
    return {(acquired + timedelta(minutes=m)).strftime("%Y-%m-%d %H:00") for m in (-10, 0, 10)}


def date_range(acquired: datetime) -> str:
    a, b = acquired - timedelta(minutes=10), acquired + timedelta(minutes=10)
    return f"{a:%Y-%m-%d},{b + timedelta(days=1):%Y-%m-%d}"


def rows_of(doc) -> list[dict]:
    """The rows of a report: entries is a list of {dataset: [rows]} (a dataset without data gives null)."""
    out: list[dict] = []
    for e in doc.get("entries", []) if isinstance(doc, dict) else []:
        if not isinstance(e, dict):
            continue
        for v in e.values():
            if isinstance(v, list):
                out += [r for r in v if isinstance(r, dict)]
    return out


def report_filter(matched: bool, vessel_type: str | None = None) -> str:
    f = f"matched='{'true' if matched else 'false'}'"
    return f + f" AND neural_vessel_type='{TYPES[vessel_type]}'" if vessel_type else f


def http_report(token: str, bbox, days: str, matched: bool, vessel_type: str | None = None, timeout: float = TIMEOUT_S) -> dict:
    q = {"spatial-resolution": "HIGH", "temporal-resolution": "HOURLY", "group-by": "FLAG", "datasets[0]": DATASET,
         "date-range": days, "format": "JSON", "filters[0]": report_filter(matched, vessel_type)}
    return http_post(token, q, bbox, timeout)


def http_lanes(token: str, days: str, timeout: float = LANE_TIMEOUT_S) -> dict:
    """The cargo AIS hours on the 0.1 degree grid by month over the whole box (one report)."""
    q = {"spatial-resolution": "LOW", "temporal-resolution": "MONTHLY", "group-by": "FLAG", "datasets[0]": LANE_DATASET,
         "date-range": days, "format": "JSON", "filters[0]": LANE_FILTER}
    return http_post(token, q, LANE_BOX, timeout)


def http_post(token: str, q: dict, bbox, timeout: float) -> dict:
    req = urllib.request.Request(URL + "?" + urllib.parse.urlencode(q), data=json.dumps({"geojson": region(bbox)}).encode(),
                                 method="POST", headers={"Authorization": "Bearer " + token, "Content-Type": "application/json",
                                                         "User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read()).get("messages", [{}])[0].get("detail", "")
        except Exception:  # noqa: BLE001 - the body is only for the message
            detail = ""
        raise GfwError(f"HTTP {e.code} {str(detail)[:160]}".strip(), retry=e.code == 404 or e.code == 429 or e.code >= 500) from None
    except TimeoutError as e:
        raise GfwError(type(e).__name__) from None
    except urllib.error.URLError as e:
        raise GfwError(type(e.reason).__name__, retry=not isinstance(e.reason, TimeoutError)) from None
    except (OSError, ValueError) as e:
        raise GfwError(type(e).__name__, retry=True) from None


def retrying(report, tries: int = TRIES, wait: float = RETRY_S, pause=time.sleep, deadline: float | None = None, clock=time.monotonic):
    """The report asked again after a passing failure (404 now and then, 429, 5xx, network); 401/403 and a timeout
    at once. After the deadline (of clock) no report is started (OutOfTime)."""
    def ask(*args, **kw):
        for i in range(tries):
            if deadline is not None and clock() >= deadline:
                raise OutOfTime("time used up")
            try:
                return report(*args, **kw)
            except GfwError as e:
                if not e.retry or i == tries - 1:
                    raise
                pause(wait * (i + 1))
    return ask


def cells(doc, hours: set[str]) -> list[tuple[float, float]]:
    """(lat, lon) of the cells with a detection in the pass's hour."""
    out = []
    for r in rows_of(doc):
        try:
            if str(r.get("date")) in hours and float(r.get("detections") or 0) > 0:
                out.append((float(r["lat"]), float(r["lon"])))
        except (KeyError, TypeError, ValueError):
            continue
    return out


def km(lat1, lon1, lat2, lon2) -> float:
    return math.hypot((lat2 - lat1) * 110.57, (lon2 - lon1) * 111.32 * math.cos(math.radians((lat1 + lat2) / 2)))


def classify(lat: float, lon: float, with_ais, without_ais, radius_km: float = RADIUS_KM) -> str:
    """ais / no_ais / none for one candidate: the nearer of the two kinds of GFW cell within the radius."""
    da = min((km(lat, lon, a, b) for a, b in with_ais), default=math.inf)
    dn = min((km(lat, lon, a, b) for a, b in without_ais), default=math.inf)
    if min(da, dn) > radius_km:
        return "none"
    return "ais" if da <= dn else "no_ais"


def vessel_type(lat: float, lon: float, without_ais, by_type: dict[str, list], radius_km: float = RADIUS_KM) -> str:
    """fishing / non_fishing / mid for a no_ais candidate: GFW's call on the "not matched" cell nearest to it
    (the detection it was matched with). mid when that cell has neither call, or both."""
    d, cell = min(((km(lat, lon, a, b), (a, b)) for a, b in without_ais), default=(math.inf, None))
    if cell is None or d > radius_km:
        return "mid"
    on = [name for name in TYPES
          if any(abs(a - cell[0]) <= SAME_CELL_DEG and abs(b - cell[1]) <= SAME_CELL_DEG for a, b in by_type.get(name, []))]
    return on[0] if len(on) == 1 else "mid"


def untyped(entry: dict, marks: list) -> None:
    """Marks and entry without the type (to be given later)."""
    for m in marks:
        del m[4:]
        m.append(None)
    for k in ("gfw_cells_fishing", "gfw_cells_non_fishing") + tuple(f"{c}_no_ais_{t}" for c in "AB" for t in ("fishing", "non_fishing", "mid")):
        entry[k] = None
    entry.pop("type_checked_utc", None)


def add_types(entry: dict, marks: list, report, bbox, days: str, hours: set[str], now: datetime, without_ais=None) -> dict:
    """Give every mark its fifth item (the type of a no_ais candidate, else None) and the counts to the entry.
    The reports are asked for only when there is a no_ais candidate: the "not matched" cells (unless given) and the
    two typed ones. Returns the typed cells ({} when not asked). Raises GfwError (marks and entry then untouched)."""
    by_type = {}
    if any(m[3] == "no_ais" for m in marks):
        if without_ais is None:
            without_ais = cells(report(bbox, days, False), hours)
        by_type = {name: cells(report(bbox, days, False, name), hours) for name in TYPES}
    for m in marks:
        del m[4:]
        m.append(vessel_type(m[1], m[0], without_ais or [], by_type) if m[3] == "no_ais" else None)
    entry["gfw_cells_fishing"] = len(by_type["fishing"]) if by_type else None       # not asked: no no_ais candidate
    entry["gfw_cells_non_fishing"] = len(by_type["non_fishing"]) if by_type else None
    for cls in ("A", "B"):
        for t in ("fishing", "non_fishing", "mid"):
            entry[f"{cls}_no_ais_{t}"] = sum(1 for m in marks if m[2] == cls and m[4] == t)
    entry["type_checked_utc"] = iso(now)
    return by_type


def monitor_passes(monitor: Path) -> dict[tuple[str, str], list[tuple[float, float, str]]]:
    """(area, acquired_utc) -> [(lon, lat, class)] from the monitor's published candidates."""
    out: dict[tuple[str, str], list[tuple[float, float, str]]] = {}
    for f in sorted((monitor / "candidates").glob("*.geojson")):
        for ft in json.loads(f.read_text(encoding="utf-8")).get("features", []):
            p, c = ft.get("properties") or {}, (ft.get("geometry") or {}).get("coordinates")
            if not (isinstance(c, list) and len(c) >= 2 and isinstance(p.get("area"), str) and isinstance(p.get("acquired_utc"), str)):
                continue
            out.setdefault((p["area"], p["acquired_utc"]), []).append((float(c[0]), float(c[1]), "A" if p.get("class") == "A" else "B"))
    return out


def due(acquired: datetime, entry: dict | None, now: datetime) -> bool:
    """Whether a pass is to be asked for now: old enough for GFW, and either not matched yet or still in its recheck days."""
    age = (now - acquired).total_seconds() / 86400
    if age < LAG_DAYS:
        return False
    if entry and entry.get("status") == "done":
        return age < LAG_DAYS + RECHECK_DAYS
    return age < GIVE_UP_DAYS


def match_pass(area: str, acquired_utc: str, cands, bbox, report, now: datetime) -> tuple[dict, list, list]:
    acquired = parse_utc(acquired_utc)
    hours, days = hours_of(acquired), date_range(acquired)
    with_ais = cells(report(bbox, days, True), hours)
    without_ais = cells(report(bbox, days, False), hours)
    entry = {"area": area, "acquired_utc": acquired_utc, "checked_utc": iso(now),
             "gfw_cells_ais": len(with_ais), "gfw_cells_no_ais": len(without_ais)}
    if not with_ais and not without_ais:
        # GFW has nothing for this hour and area yet (or never will): nothing is said about the candidates.
        entry["status"] = "waiting" if (now - acquired).total_seconds() / 86400 < GIVE_UP_DAYS - 1 else "no_gfw"
        return entry, [], without_ais
    marks = [[round(lon, 5), round(lat, 5), cls, classify(lat, lon, with_ais, without_ais)] for lon, lat, cls in cands]
    entry["status"] = "done"
    for cls in ("A", "B"):
        for code in ("ais", "no_ais", "none"):
            entry[f"{cls}_{code}"] = sum(1 for m in marks if m[2] == cls and m[3] == code)
    return entry, marks, without_ais


def needs_type(entry: dict) -> bool:
    return entry.get("status") == "done" and not entry.get("type_checked_utc")


def needs_lane(entry: dict) -> bool:
    return entry.get("status") == "done" and bool(entry.get("type_checked_utc")) and not entry.get("lane_grid")


# --- (3) the cargo lanes ---------------------------------------------------------------------------------------------

def lane_period(now: datetime) -> tuple[str, str]:
    """(version, date-range) of the grid due at now: the LANE_MONTHS months ending with the month before (from
    LANE_REFRESH_DAY of the month on; before it, ending with the month before that)."""
    last = now.year * 12 + now.month - 1 - (1 if now.day >= LANE_REFRESH_DAY else 2)   # months since year 0
    first = last - (LANE_MONTHS - 1)

    def ym(k: int) -> tuple[int, int]:
        return k // 12, k % 12 + 1
    (fy, fm), (ly, lm), (ey, em) = ym(first), ym(last), ym(last + 1)
    return f"lanes-{fy:04d}{fm:02d}-{ly:04d}{lm:02d}", f"{fy:04d}-{fm:02d}-01,{ey:04d}-{em:02d}-01"


def cell_key(lat: float, lon: float) -> str:
    """The 0.1 degree cell of a position ("25.6,120.1"): latitude and longitude rounded to 0.1."""
    return f"{round(float(lat), 1):.1f},{round(float(lon), 1):.1f}"


def band(hours_a_month: float) -> int:
    return sum(1 for b in LANE_BANDS if hours_a_month >= b)


def lane_bands(doc) -> dict[str, int]:
    """{cell: band} of the cells with LANE_BANDS[0] cargo hours a month or more (the months' sum over LANE_MONTHS)."""
    total: dict[str, float] = {}
    for r in rows_of(doc):
        try:
            k = cell_key(r["lat"], r["lon"])
            total[k] = total.get(k, 0.0) + float(r.get("hours") or 0)
        except (KeyError, TypeError, ValueError):
            continue
    return {k: band(v / LANE_MONTHS) for k, v in total.items() if band(v / LANE_MONTHS) > 0}


def load_lanes(out: Path) -> tuple[str | None, dict[str, int]]:
    path = out / "lanes.json"
    if not path.exists():
        return None, {}
    doc = json.loads(path.read_text(encoding="utf-8"))
    return doc.get("version"), {k: int(b) for b, ks in (doc.get("cells") or {}).items() for k in ks}


def write_lanes(out: Path, version: str, days: str, grid: dict[str, int], now: datetime) -> None:
    lo, mid, hi = LANE_BANDS
    doc = {"version": version, "made_utc": iso(now), "attribution": ATTRIBUTION,
           "license": "Global Fishing Watch の API のデータは CC BY-NC 4.0（非商用）",
           "source": f"Global Fishing Watch の AIS の船位（{LANE_DATASET}、{LANE_FILTER}。GFW の cargo はタンカーを含む）",
           "date_range": days, "cell_deg": 0.1, "cell": "緯度・経度を 0.1 に丸めた格子（\"緯度,経度\"）",
           "bands": {"1": f"貨物船の AIS が月平均 {lo:g}〜{mid:g} 時間", "2": f"{mid:g}〜{hi:g} 時間", "3": f"{hi:g} 時間以上"},
           "lane_min_band": band(LANE_MIN_H),
           "cells": {str(b): sorted(k for k, v in grid.items() if v == b) for b in sorted(set(grid.values()))}}
    (out / "lanes.json").write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


def lane_cells(grid: dict[str, int]) -> int:
    return sum(1 for b in grid.values() if b >= band(LANE_MIN_H))


def in_lane(grid: dict[str, int], lat: float, lon: float) -> bool:
    return grid.get(cell_key(lat, lon), 0) >= band(LANE_MIN_H)


def refresh_lanes(out: Path, lane_report, now: datetime, summary: dict) -> tuple[str | None, dict[str, int]]:
    """The grid of lanes.json, taken again when its version is not the one due. A failed or empty report, or one with
    LANE_MAX_DROP or more fewer lane cells than the grid there is, keeps that grid."""
    version, grid = load_lanes(out)
    due_version, days = lane_period(now)
    if version == due_version or lane_report is None:
        return version, grid
    try:
        new = lane_bands(lane_report(days))
    except GfwError as e:
        summary["errors"].append(f"航路の格子 {due_version}: {e}")
        summary["lane_grid_failed"] = True
        summary["out_of_time"] = isinstance(e, OutOfTime)
        return version, grid
    if not new:
        summary["errors"].append(f"航路の格子 {due_version}: 空の答え（前の格子を使う）")
        summary["lane_grid_failed"] = True
        return version, grid
    n_old, n_new = lane_cells(grid), lane_cells(new)
    if grid and n_new < n_old * (1 - LANE_MAX_DROP):
        summary["errors"].append(f"航路の格子 {due_version}: 帯 2・3 の格子が {n_old} → {n_new} に減った（前の格子 {version} を使う）")
        summary["lane_grid_failed"] = True
        return version, grid
    write_lanes(out, due_version, days, new, now)
    summary["lane_grid"] = due_version
    return due_version, new


# --- (2) AIS reception per pass --------------------------------------------------------------------------------------

def owned(lat: float, lon: float, area: str, areas: dict[str, dict]) -> bool:
    """Whether a cell of the area's report is the area's own: not in an area listed before it (overlaps are counted once)."""
    for a, x in areas.items():
        if a == area:
            return True
        w, s, e, n = x["bbox"]
        if w <= lon <= e and s <= lat <= n:
            return False
    return True


def rx_counts(area: str, areas: dict[str, dict], grid: dict[str, int], matched_nf, unmatched_nf) -> tuple[int, int]:
    """GFW's non-fishing detections on the lanes in the area, matched with AIS and not."""
    def n(cs):
        return sum(1 for la, lo in cs if in_lane(grid, la, lo) and owned(la, lo, area, areas))
    return n(matched_nf), n(unmatched_nf)


def rx_of(es: list[dict]) -> tuple[float | None, bool | None]:
    """The rate of matched non-fishing detections on the lanes of the passes of one time, and whether reception is ok."""
    got = [e for e in es if e.get("lane_grid") and e.get("rx_lane_matched") is not None and e.get("rx_lane_unmatched") is not None]
    m, u = sum(e["rx_lane_matched"] for e in got), sum(e["rx_lane_unmatched"] for e in got)
    if m + u < RX_MIN_N:
        return None, None
    rate = m / (m + u)
    return round(rate, 3), rate >= RX_MIN_RATE   # compared before rounding (0.7996 is not ok)


# --- the discounts on the marks --------------------------------------------------------------------------------------

def pad(m: list) -> list:
    """A mark with its six FIELDS (older marks: the missing items are null)."""
    del m[6:]
    m.extend([None] * (6 - len(m)))
    return m


def recount(entry: dict, marks: list) -> None:
    entry["A_no_ais_non_fishing_counted"] = sum(1 for m in marks if m[2] == "A" and m[3] == "no_ais" and m[4] == "non_fishing" and m[5] is None)
    for cls in ("A", "B"):
        entry[f"{cls}_no_ais_non_fishing_lane"] = sum(1 for m in marks if m[2] == cls and m[3] == "no_ais" and m[4] == "non_fishing" and m[5] == "lane")


def no_lane(entry: dict, marks: list) -> None:
    """Marks and entry without the discounts (to be given later)."""
    for m in marks:
        pad(m)[5] = None
    for k in LANE_KEYS:
        entry[k] = None


def apply_rx(entry: dict, marks: list) -> None:
    """rx on the no_ais candidates not on a lane when the pass's reception is poor (rx_ok false), else null."""
    for m in marks:
        if pad(m)[5] != "lane":
            m[5] = "rx" if entry.get("rx_ok") is False and m[3] == "no_ais" else None
    recount(entry, marks)


def keep_discounts(entry: dict, marks: list, old: dict | None, old_marks: list | None) -> None:
    """A pass matched again whose discounts were not given this time keeps the ones it had, when its marks and types are
    the same as before (else it waits for them: needs_lane)."""
    if not (old and old.get("lane_grid") and old_marks is not None and len(old_marks) == len(marks)):
        return
    old_marks = [pad(list(m)) for m in old_marks]
    if [pad(m)[:5] for m in marks] != [m[:5] for m in old_marks]:
        return
    for m, o in zip(marks, old_marks):
        m[5] = o[5]
    for k in LANE_KEYS:
        entry[k] = old.get(k)


def add_lanes(entry: dict, marks: list, report, area: str, areas: dict[str, dict], days: str, hours: set[str],
              version: str, grid: dict[str, int], unmatched_nf=None) -> None:
    """lane on the marks, the pass's own reception counts and the grid version to the entry. Asks GFW's matched
    non-fishing detections (and the not matched ones unless given). Raises GfwError (marks and entry then untouched).
    rx_rate and rx_ok are given over the passes of the same time afterwards (apply_rx)."""
    bbox = areas[area]["bbox"]
    matched_nf = cells(report(bbox, days, True, "non_fishing"), hours)
    if unmatched_nf is None:
        unmatched_nf = cells(report(bbox, days, False, "non_fishing"), hours)
    entry["rx_lane_matched"], entry["rx_lane_unmatched"] = rx_counts(area, areas, grid, matched_nf, unmatched_nf)
    for m in marks:
        pad(m)[5] = "lane" if m[3] == "no_ais" and m[4] in LANE_TYPES and in_lane(grid, m[1], m[0]) else None
    entry["lane_grid"] = version
    entry.setdefault("rx_rate", None)
    entry.setdefault("rx_ok", None)
    apply_rx(entry, marks)


def meta() -> dict:
    return {
        "version": VERSION, "attribution": ATTRIBUTION, "source": SOURCE, "dataset": DATASET, "fields": FIELDS,
        "license": "Global Fishing Watch の API のデータは CC BY-NC 4.0（非商用）。公開物に「Powered by Global Fishing Watch.」を表示する",
        "marks": {
            "ais": f"候補から {RADIUS_KM} km 以内に、GFW が AIS と一致させた検出がある（AIS を出していた船）",
            "no_ais": f"候補から {RADIUS_KM} km 以内に、GFW が AIS と一致させられなかった検出がある（GFW も船と見たが、合う AIS の航跡がない）",
            "none": "GFW の検出がない（こちらの誤検出・固定物か、GFW の見逃し）",
        },
        "types": {
            "fishing": "no_ais の候補に最も近い AIS 不一致の格子（候補と一致させた検出）を、GFW が漁船らしい（Likely Fishing）と判定した",
            "non_fishing": "no_ais の候補に最も近い AIS 不一致の格子を、GFW が非漁船らしい（Likely non-fishing）と判定した。軍艦・海警・商船はどれもここに入る",
            "mid": "no_ais の候補に最も近い AIS 不一致の格子に、漁船・非漁船のどちらの判定もない（GFW の漁船らしさの値が中間）。同じ格子に両方の判定があるときも mid",
            "null": "no_ais 以外の候補。no_ais で null は種別をまだ付けていない撮影（次の実行以降に付く）",
        },
        "method": (f"外洋の定期監視（docs/data/ocean/monitor/candidates/）の撮影ごとに、域の範囲・撮影の時刻の GFW の検出（0.01° の格子、"
                   f"AIS 一致と不一致の別）を 4Wings report で取り、候補の位置を格子の中心と比べる。両方が {RADIUS_KM} km 以内なら近い方。"
                   f"GFW に出るのは撮影の約 {LAG_DAYS} 日後。出てから {RECHECK_DAYS} 日は毎日照合し直す。"
                   f"{GIVE_UP_DAYS} 日たっても GFW に検出がない撮影は no_gfw（印なし）。"
                   f"no_ais の候補には、AIS 不一致の検出のうち GFW の漁船判定（neural_vessel_type）が漁船・非漁船のものを別々に取り、"
                   f"候補に最も近い AIS 不一致の格子と同じ格子（{SAME_CELL_DEG}° 以内）の判定を種別にする。"
                   f"種別がまだ無い撮影（gfw-match-1 で照合済み、または種別の問い合わせが失敗した撮影）には、"
                   f"AIS 不一致の検出も取り直して 1 回の実行で {TYPE_BACKFILL} 撮影まで後から付ける。"
                   f"割引（lane・rx）が無い撮影（gfw-match-2 以前に照合済み、または問い合わせが失敗した撮影）には、"
                   f"1 回の実行で {LANE_BACKFILL} 撮影まで後から付ける"),
        "discounts": {
            "null": "数える（見出しの「AIS なしの非漁船」は、A・no_ais・non_fishing で discount が null の候補）",
            "lane": (f"商船の航路の上：no_ais で種別が non_fishing か mid の候補のうち、0.1° の格子で貨物船（GFW の cargo、タンカーを含む）"
                     f"の AIS が直近 {LANE_MONTHS} か月の月平均 {LANE_MIN_H:g} 時間以上の格子にいる候補（lanes.json の帯 2・3）"),
            "rx": (f"その撮影の AIS の受信が弱い：同じ時刻の撮影（域をまとめる）で、航路の上の GFW の非漁船の検出のうち AIS と一致した"
                   f"割合が {RX_MIN_RATE:.2f} 未満（{RX_MIN_N} 件以上のとき）。航路の印の付かない no_ais の候補すべてに付ける。"
                   "rx_ok が false の撮影は札を「—」にする"),
        },
        "lanes": {
            "file": "lanes.json", "dataset": LANE_DATASET, "filter": LANE_FILTER, "months": LANE_MONTHS, "bands": list(LANE_BANDS),
            "lane_min_hours_a_month": LANE_MIN_H, "refresh": (f"毎月 {LANE_REFRESH_DAY} 日以降、格子の版が前月までの {LANE_MONTHS} か月でなければ取り直す。"
                        f"帯 2・3 の格子が前の格子より {LANE_MAX_DROP:.0%} 以上減った答えは採らず、前の格子を使う"),
            "lookup": "候補・検出の緯度・経度を 0.1 に丸めた格子で引く",
        },
        "rx": {
            "min_n": RX_MIN_N, "min_rate": RX_MIN_RATE,
            "measure": ("撮影ごとに、域の範囲・撮影の時刻の GFW の非漁船（Likely non-fishing）の検出を AIS 一致と不一致に分けて取り、"
                        "航路の格子（lanes.json の帯 2・3）にある検出の 0.01° の格子の数を数える（rx_lane_matched・rx_lane_unmatched、その域の分。"
                        "域が重なる所は monitor.json で先に並ぶ域の分）。同じ時刻の撮影の合計から rx_rate を出し、同じ時刻のどの撮影にも同じ値を書く。"
                        f"合計が {RX_MIN_N} 格子未満なら rx_rate・rx_ok は null（判定しない）。rx_ok は丸める前の値で {RX_MIN_RATE:.2f} と比べる"),
        },
        "series_keys": {
            "A_no_ais_non_fishing_counted": "A・no_ais・non_fishing で数える候補（discount が null）。割引がまだ無い撮影は null",
            "A_no_ais_non_fishing_lane": "A・no_ais・non_fishing で lane の候補", "B_no_ais_non_fishing_lane": "B・no_ais・non_fishing で lane の候補",
            "rx_lane_matched": "その域の航路の上の非漁船の検出のうち AIS と一致した 0.01° の格子の数", "rx_lane_unmatched": "同じく一致しなかった 0.01° の格子の数",
            "rx_rate": "同じ時刻の撮影の合計の一致率", "rx_ok": f"rx_rate が {RX_MIN_RATE:.2f} 以上なら true、未満なら false、件数不足は null",
            "lane_grid": "割引に使った航路の格子の版（lanes-最初の年月-最後の年月）",
        },
        "statuses": {"done": "照合した", "waiting": "GFW にまだその撮影の検出がない", "no_gfw": "GFW に検出がないまま期限を過ぎた（印なし）"},
        "limits": [
            "GFW の一致は確率による突き合わせ。AIS を出している船が no_ais になることも、その逆もある。",
            "格子は 0.01°（約 1 km）。船が混んだ所では隣の船の印が付くことがある。",
            "GFW の受信網が弱い海では、AIS を出していても no_ais になりやすい。",
            "no_ais には AIS を切った漁船・商船、AIS の義務がない船も入る。艦種・国籍は分からない。",
            "種別は GFW の学習モデルの判定（Paolo et al. 2024, Nature）。入力は SAR で推定した船の長さと、検出の位置のまわりの環境（SAR の船の密度と平均の長さ、水深、港からの距離、AIS の非漁船の多さ、水温、流れの速さ、クロロフィルなど）で、正解は AIS の船の識別による。",
            "判定は場所の文脈に強く左右される。漁船の多い海にいる軍艦・海警・商船は fishing になりうる。非漁船は軍艦・海警・商船・作業船などをまとめたもの。",
            "GFW の行そのもの、船の識別子（MMSI・船名など）は保存も公開もしない。",
            "lane は航路の上にいる AIS なしの非漁船・中間を数えから外す。航路の上を AIS を切って走る軍艦・海警も外れる。",
            f"航路の格子は貨物船の AIS の {LANE_MONTHS} か月平均で、季節や最近の航路の変化は均される。台湾海峡はほぼ全面が航路に入り、海峡の数はほぼ 0 になる。",
            "格子の版は撮影ごとに lane_grid に残す。照合し直す期間を過ぎた撮影の lane は、その時の版のまま変えない。",
            "rx は撮影の時刻の受信の点検で、AIS を出していても GFW が一致させられなかった船が多い撮影を外す。航路の上に非漁船の検出が少ない撮影（香港の南など）は判定しない。",
        ],
        "files": {"passes.json": "域×撮影ごとの照合の状態と件数", "series.json": "照合の済んだ撮影の件数の時系列",
                  "lanes.json": "商船の航路の格子（貨物船の AIS の月平均の時間の帯。時間の値・GFW の行・船の識別子は含めない）",
                  "matches/YYYY-MM-DD.json": "撮影日（UTC）ごとの候補の印（[経度, 緯度, クラス, 印, 種別, 割引]。5 項目以下の古い印の割引は null）"},
    }


def write_day(path: Path, by: dict) -> None:
    """Put the passes of one day (by: (area, acquired) -> marks) into its file; every mark has the six FIELDS."""
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"passes": []}
    keep = [p for p in doc.get("passes", []) if (p["area"], p["acquired_utc"]) not in by]
    for p in keep:
        p["candidates"] = [pad(list(c)) for c in p["candidates"]]
    new = [{"area": a, "acquired_utc": t, "candidates": [pad(m) for m in ms]} for (a, t), ms in by.items()]
    doc = {"version": VERSION, "attribution": ATTRIBUTION, "fields": FIELDS,
           "passes": sorted(keep + new, key=lambda p: (p["acquired_utc"], p["area"]))}
    path.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


def published_marks(out: Path, area: str, acquired_utc: str) -> list | None:
    path = out / "matches" / f"{acquired_utc[:10]}.json"
    if not path.exists():
        return None
    for p in json.loads(path.read_text(encoding="utf-8")).get("passes", []):
        if p["area"] == area and p["acquired_utc"] == acquired_utc:
            return [list(c) for c in p["candidates"]]
    return None


def run(monitor: Path, out: Path, report, now: datetime, areas: dict[str, dict], max_passes: int = 80, pause=time.sleep,
        max_type_passes: int = TYPE_BACKFILL, lane_report=None, max_lane_passes: int = LANE_BACKFILL) -> dict:
    """report(bbox, days, matched, vessel_type=None) -> the report's JSON; raises GfwError (OutOfTime: stop).
    lane_report(days) -> the cargo presence report (None: the grid of lanes.json is used as it is)."""
    out.mkdir(parents=True, exist_ok=True)
    state_path = out / "passes.json"
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {"passes": []}
    entries = {(e["area"], e["acquired_utc"]): e for e in state.get("passes", [])}
    passes = monitor_passes(monitor)
    summary = {"asked": 0, "done": 0, "waiting": 0, "failed": 0, "typed": 0, "type_asked": 0, "type_failed": 0,
               "laned": 0, "lane_asked": 0, "lane_failed": 0, "lane_grid": None, "lane_grid_failed": False,
               "out_of_time": False, "errors": []}
    changed: dict[str, dict] = {}   # day -> {(area, acquired): marks}
    version, grid = refresh_lanes(out, lane_report, now, summary)
    lane_failed_keys: set = set()
    for (area, acq), cands in sorted(passes.items(), key=lambda kv: kv[0][1]):
        if summary["out_of_time"] or summary["asked"] >= max_passes or area not in areas:
            continue
        if not due(parse_utc(acq), entries.get((area, acq)), now):
            continue
        summary["asked"] += 1
        try:
            entry, marks, without_ais = match_pass(area, acq, cands, areas[area]["bbox"], report, now)
        except OutOfTime:
            summary["asked"] -= 1
            summary["out_of_time"] = True
            break
        except GfwError as e:
            summary["failed"] += 1
            summary["errors"].append(f"{area} {acq}: {e}")
            if len(summary["errors"]) >= 3 and summary["failed"] == summary["asked"]:
                break   # the service is down or the token is refused: stop asking
            continue
        finally:
            pause(PAUSE_S)
        old = entries.get((area, acq))
        if entry["status"] != "done" and old and old.get("status") == "done":
            continue   # a matched pass is never taken back by a later empty answer
        if entry["status"] == "done":
            acquired = parse_utc(acq)
            by_type = None
            try:
                by_type = add_types(entry, marks, report, areas[area]["bbox"], date_range(acquired), hours_of(acquired), now, without_ais)
            except GfwError as e:   # the match is kept; the type is asked for again later (needs_type)
                untyped(entry, marks)
                summary["type_failed"] += 1
                summary["out_of_time"] = isinstance(e, OutOfTime)
                summary["errors"].append(f"{area} {acq} (種別): {e}")
            no_lane(entry, marks)
            if by_type is not None and version and not summary["out_of_time"]:
                e2, m2 = dict(entry), [list(m) for m in marks]
                try:
                    add_lanes(e2, m2, report, area, areas, date_range(acquired), hours_of(acquired), version, grid,
                              by_type.get("non_fishing"))
                    entry, marks = e2, m2
                except GfwError as e:   # the match and the type are kept; the discounts are given later (needs_lane)
                    summary["lane_failed"] += 1
                    summary["out_of_time"] = isinstance(e, OutOfTime)
                    summary["errors"].append(f"{area} {acq} (割引): {e}")
                    lane_failed_keys.add((area, acq))
            if by_type is not None and not entry.get("lane_grid"):
                keep_discounts(entry, marks, old, published_marks(out, area, acq) if old and old.get("lane_grid") else None)
        entry["first_done_utc"] = (old or {}).get("first_done_utc") or (entry["checked_utc"] if entry["status"] == "done" else None)
        entries[(area, acq)] = entry
        summary["done" if entry["status"] == "done" else "waiting"] += 1
        if entry["status"] == "done":
            changed.setdefault(acq[:10], {})[(area, acq)] = marks
    # passes without their type (matched before it existed, or its request failed) get it, a few per run
    stop = summary["out_of_time"] or (summary["asked"] and summary["failed"] == summary["asked"] and summary["failed"] >= 3)
    type_failed_before = summary["type_failed"]
    for key in sorted((k for k, e in entries.items() if needs_type(e)), key=lambda k: k[1]):
        if stop:
            break
        area, acq = key
        if area not in areas or acq[:10] in changed and key in changed[acq[:10]]:
            continue
        marks = published_marks(out, area, acq)
        if marks is None:
            continue
        acquired = parse_utc(acq)
        entry = dict(entries[key])
        asks = any(m[3] == "no_ais" for m in marks)
        if asks and summary["type_asked"] >= max_type_passes:
            continue   # the cap is on the passes that need the two reports; the others cost nothing
        summary["type_asked"] += asks
        try:
            add_types(entry, marks, report, areas[area]["bbox"], date_range(acquired), hours_of(acquired), now)
        except OutOfTime:
            summary["out_of_time"] = True
            break
        except GfwError as e:
            summary["type_failed"] += 1
            summary["errors"].append(f"{area} {acq} (種別): {e}")
            if summary["type_failed"] - type_failed_before >= 3 and summary["typed"] == 0:
                break   # the service is down: stop asking
            continue
        finally:
            if asks:
                pause(PAUSE_S)
        entries[key] = entry
        summary["typed"] += 1
        changed.setdefault(acq[:10], {})[key] = marks
    # passes without the discounts (matched before them, typed late, or their request failed) get them, a few per run
    stop = stop or summary["out_of_time"]
    lane_failed_before = summary["lane_failed"]
    for key in sorted((k for k, e in entries.items() if needs_lane(e)), key=lambda k: k[1]):
        if stop or not version or summary["lane_asked"] >= max_lane_passes:
            break
        area, acq = key
        if area not in areas or key in lane_failed_keys:
            continue
        marks = changed.get(acq[:10], {}).get(key)
        marks = [list(m) for m in marks] if marks is not None else published_marks(out, area, acq)
        if marks is None:
            continue
        acquired = parse_utc(acq)
        entry = dict(entries[key])
        summary["lane_asked"] += 1
        try:
            add_lanes(entry, marks, report, area, areas, date_range(acquired), hours_of(acquired), version, grid)
        except OutOfTime:
            summary["out_of_time"] = True
            break
        except GfwError as e:
            summary["lane_failed"] += 1
            summary["errors"].append(f"{area} {acq} (割引): {e}")
            if summary["lane_failed"] - lane_failed_before >= 3 and summary["laned"] == 0:
                break   # the service is down: stop asking
            continue
        finally:
            pause(PAUSE_S)
        entries[key] = entry
        summary["laned"] += 1
        changed.setdefault(acq[:10], {})[key] = marks
    # the reception of each time over its passes; rx on the marks of the passes with the discounts
    by_time: dict[str, list] = {}
    for k, e in entries.items():
        if e.get("status") == "done":
            by_time.setdefault(k[1], []).append(e)
    for acq, es in by_time.items():
        rate, ok = rx_of(es)
        for e in es:
            if not e.get("lane_grid"):
                continue
            key = (e["area"], acq)
            if (e.get("rx_rate"), e.get("rx_ok")) == (rate, ok) and key not in changed.get(acq[:10], {}):
                continue
            marks = changed.get(acq[:10], {}).get(key)
            if marks is None:
                marks = published_marks(out, e["area"], acq)
                if marks is None:
                    continue
            e["rx_rate"], e["rx_ok"] = rate, ok
            apply_rx(e, marks)
            changed.setdefault(acq[:10], {})[key] = marks
    for day, by in changed.items():
        write_day(out / "matches" / f"{day}.json", by)
    ordered = sorted(entries.values(), key=lambda e: (e["acquired_utc"], e["area"]))
    state_path.write_text(json.dumps({"version": VERSION, "attribution": ATTRIBUTION, "passes": ordered}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    rows = [{k: e.get(k) for k in SERIES_KEYS} for e in ordered if e.get("status") == "done"]
    (out / "series.json").write_text(json.dumps({"version": VERSION, "attribution": ATTRIBUTION, "rows": rows}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (out / "meta.json").write_text(json.dumps(meta(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return summary


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--monitor", default="docs/data/ocean/monitor")
    ap.add_argument("--out", default="docs/data/ocean/gfw")
    ap.add_argument("--config", default=str(Path(__file__).resolve().parent / "monitor.json"))
    ap.add_argument("--now")
    ap.add_argument("--max-passes", type=int, default=80)
    ap.add_argument("--max-type-passes", type=int, default=TYPE_BACKFILL)
    ap.add_argument("--max-lane-passes", type=int, default=LANE_BACKFILL)
    a = ap.parse_args(argv)
    token = os.environ.get("GFW_API_TOKEN", "").strip()
    if not token:
        print("::notice title=ocean-gfw::secret GFW_API_TOKEN が未登録（または空）。照合しない")
        return 0
    areas = {x["id"]: x for x in json.loads(Path(a.config).read_text(encoding="utf-8"))["areas"]}
    now = parse_utc(a.now) if a.now else datetime.now(timezone.utc)
    deadline = time.monotonic() + BUDGET_S
    report = retrying(lambda bbox, days, matched, vessel_type=None: http_report(token, bbox, days, matched, vessel_type),
                      deadline=deadline)
    lane_report = retrying(lambda days: http_lanes(token, days), tries=2, deadline=deadline)
    s = run(Path(a.monitor), Path(a.out), report, now, areas, a.max_passes, max_type_passes=a.max_type_passes,
            lane_report=lane_report, max_lane_passes=a.max_lane_passes)
    print(f"::notice title=ocean-gfw::照合を試みた撮影 {s['asked']}（照合 {s['done']}・GFW 待ち {s['waiting']}・失敗 {s['failed']}）"
          f"・照合済みの撮影に種別を付けた {s['typed']}（種別の失敗 {s['type_failed']}）"
          f"・割引を付けた {s['laned']}（割引の失敗 {s['lane_failed']}）"
          + (f"・航路の格子を {s['lane_grid']} に取り直した" if s["lane_grid"] else ""))
    if s["lane_grid_failed"]:
        print("::warning title=ocean-gfw::航路の格子を取り直せなかった（前の格子を使う）")
    if s["out_of_time"]:
        print(f"::warning title=ocean-gfw::{BUDGET_S // 60} 分を使い切った。残りは次の実行で照合する")
    for e in s["errors"][:5]:
        print(f"::warning title=ocean-gfw::{e}")
    return 1 if s["asked"] and s["failed"] == s["asked"] else 0


if __name__ == "__main__":
    sys.exit(main())
