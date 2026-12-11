"""Probe only: can GFW's SAR detections tell fishing from non-fishing for our "no AIS" candidates?

For the matched passes of the last DAYS days (docs/data/ocean/gfw/matches/), ask GFW's SAR presence once per
filter, each combined with matched='false':
    neural_vessel_type='Likely Fishing' / 'Likely non-fishing' / 'Other/Unknown'
and mark every no_ais candidate by the nearest cell within RADIUS_KM. A first request checks which filter
syntax the API takes. Counts go to annotations (::notice); nothing is committed. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ocean.gfw_match import (DATASET, RADIUS_KM, URL, USER_AGENT, cells, date_range, hours_of, km, parse_utc,
                             region)

TYPES = {"fishing": "Likely Fishing", "non_fishing": "Likely non-fishing", "unknown": "Other/Unknown"}


def ask(token: str, bbox, days: str, flt: str) -> tuple[int, dict | str]:
    q = {"spatial-resolution": "HIGH", "temporal-resolution": "HOURLY", "group-by": "FLAG", "datasets[0]": DATASET,
         "date-range": days, "format": "JSON", "filters[0]": flt}
    req = urllib.request.Request(URL + "?" + urllib.parse.urlencode(q), data=json.dumps({"geojson": region(bbox)}).encode(),
                                 method="POST", headers={"Authorization": "Bearer " + token, "Content-Type": "application/json",
                                                         "User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=150) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            body = e.read().decode("utf-8", "replace")[:200]
        except Exception:  # noqa: BLE001
            body = ""
        return e.code, body
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        return 0, type(e).__name__


def nearest(lat, lon, by_type) -> str:
    best, mark = RADIUS_KM, "none"
    for name, cs in by_type.items():
        for a, b in cs:
            d = km(lat, lon, a, b)
            if d <= best:
                best, mark = d, name
    return mark


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gfw", default="docs/data/ocean/gfw")
    ap.add_argument("--config", default=str(Path(__file__).resolve().parent / "monitor.json"))
    ap.add_argument("--days", type=int, default=45)
    a = ap.parse_args(argv)
    token = os.environ.get("GFW_API_TOKEN", "").strip()
    if not token:
        print("::error title=gfw-type::GFW_API_TOKEN が無い")
        return 1
    areas = {x["id"]: x for x in json.loads(Path(a.config).read_text(encoding="utf-8"))["areas"]}
    since = datetime.now(timezone.utc) - timedelta(days=a.days)
    passes = []
    for f in sorted((Path(a.gfw) / "matches").glob("*.json")):
        for p in json.loads(f.read_text(encoding="utf-8")).get("passes", []):
            if parse_utc(p["acquired_utc"]) >= since and p["area"] in areas and any(c[3] == "no_ais" for c in p["candidates"]):
                passes.append(p)
    print(f"::notice title=gfw-type::no_ais を含む照合済みの撮影 {len(passes)}（直近 {a.days} 日）")
    if not passes:
        return 0

    # 1. which syntax does the API take for two conditions?
    p0 = passes[-1]
    bbox0, days0 = areas[p0["area"]]["bbox"], date_range(parse_utc(p0["acquired_utc"]))
    syntax = None
    for tmpl in ("matched='false' AND neural_vessel_type='{t}'", "matched='false' and neural_vessel_type='{t}'",
                 "matched='false',neural_vessel_type='{t}'"):
        st, body = ask(token, bbox0, days0, tmpl.format(t="Likely non-fishing"))
        print(f"::notice title=gfw-type syntax::{st} {tmpl} {'' if isinstance(body, dict) else str(body)[:160]}")
        time.sleep(1)
        if st == 200 and isinstance(body, dict):
            syntax = tmpl
            break
    if not syntax:
        print("::error title=gfw-type::二つの条件の書き方が通らない")
        return 1
    st, body = ask(token, bbox0, days0, "neural_vessel_type='Likely Fishing'")
    print(f"::notice title=gfw-type single::{st} neural_vessel_type のみ")
    time.sleep(1)

    # 2. mark the no_ais candidates by GFW's fishing / non-fishing / unknown
    tot = {"A": {}, "B": {}}
    latest: dict[str, str] = {}
    lines: list[str] = []
    for p in passes:
        acq = parse_utc(p["acquired_utc"])
        bbox, days, hours = areas[p["area"]]["bbox"], date_range(acq), hours_of(acq)
        by_type, failed = {}, False
        for name, t in TYPES.items():
            for _ in range(3):
                st, body = ask(token, bbox, days, syntax.format(t=t))
                time.sleep(2)
                if st == 200:
                    break
            if st != 200 or not isinstance(body, dict):
                print(f"::warning title=gfw-type::{p['area']} {p['acquired_utc']} {name}: {st} {str(body)[:120]}")
                failed = True
                break
            by_type[name] = cells(body, hours)
        if failed:
            continue
        line = {"A": {}, "B": {}}
        for lon, lat, cls, mark in p["candidates"]:
            if mark != "no_ais":
                continue
            m = nearest(lat, lon, by_type)
            line[cls][m] = line[cls].get(m, 0) + 1
            tot[cls][m] = tot[cls].get(m, 0) + 1
        latest[p["area"]] = f"{p['acquired_utc']} A {json.dumps(line['A'])} B {json.dumps(line['B'])}"
        lines.append(f"{p['area']} {p['acquired_utc']} A {json.dumps(line['A'])} B {json.dumps(line['B'])} cells "
                     + " ".join(f"{k}={len(v)}" for k, v in by_type.items()))
    out = ["TOTAL A " + json.dumps(tot["A"]) + " B " + json.dumps(tot["B"]), "LATEST PER AREA:"]
    out += [f"{k} {v}" for k, v in sorted(latest.items())] + ["ALL:"] + lines
    print("::notice title=gfw-type result::" + "%0A".join(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
