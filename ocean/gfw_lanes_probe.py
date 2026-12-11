"""Probe only: the two discounts of the open-sea "no AIS, non-fishing" count (design 2026-12-11).

(2) How well AIS is received where we look: GFW's Sentinel-1 detections (public-global-sar-presence) on the 0.1 degree
    grid by month, matched with AIS or not, all of them and those GFW types "Likely non-fishing".
(3) Where merchant ships always sail: GFW's AIS presence (public-global-presence) of cargo and tanker on the 0.1 degree
    grid, hours summed over a period.
(2b) Per matched pass of the monitor (docs/data/ocean/gfw/series.json): the non-fishing detections of the pass's hour,
    matched or not, in the area.

Only per-cell sums (no GFW rows, no vessel identifiers) go to probe_out/gfw_lanes.json, committed to this probe branch.
A one-line summary goes to one annotation. Standard library only.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from ocean.gfw_match import URL, USER_AGENT, cells, date_range, hours_of, parse_utc, region, rows_of

SAR = "public-global-sar-presence:latest"
AIS = "public-global-presence:latest"
BOX = [113.5, 20.4, 129.5, 31.5]
NF = "Likely non-fishing"
LOG: list[str] = []


def ask(token, bbox, days, flt, dataset, res="LOW", temporal="MONTHLY", timeout=200):
    q = {"spatial-resolution": res, "temporal-resolution": temporal, "group-by": "FLAG", "datasets[0]": dataset,
         "date-range": days, "format": "JSON"}
    if flt:
        q["filters[0]"] = flt
    req = urllib.request.Request(URL + "?" + urllib.parse.urlencode(q), data=json.dumps({"geojson": region(bbox)}).encode(),
                                 method="POST", headers={"Authorization": "Bearer " + token, "Content-Type": "application/json",
                                                         "User-Agent": USER_AGENT})
    for i in range(4):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return 200, json.loads(r.read())
        except urllib.error.HTTPError as e:
            try:
                body = e.read().decode("utf-8", "replace")[:160]
            except Exception:  # noqa: BLE001
                body = ""
            st = e.code
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
            st, body = 0, type(e).__name__
        if st in (400, 401, 403, 422):
            break
        time.sleep(10 * (i + 1))
    return st, body


def grid(doc, field):
    """{(lat, lon): {date: value}} summed over the flags."""
    out: dict = defaultdict(lambda: defaultdict(float))
    for r in rows_of(doc):
        try:
            out[(round(float(r["lat"]), 2), round(float(r["lon"]), 2))][str(r.get("date"))] += float(r.get(field) or 0)
        except (KeyError, TypeError, ValueError):
            continue
    return out


def run(token, label, bbox, days, flts, dataset, field, temporal="MONTHLY"):
    for f in flts:
        t0 = time.time()
        st, body = ask(token, bbox, days, f, dataset, temporal=temporal)
        time.sleep(2)
        n = len(rows_of(body)) if isinstance(body, dict) else 0
        LOG.append(f"{label} [{f}] {st} rows={n} {time.time() - t0:.0f}s" + ("" if st == 200 else f" {str(body)[:100]}"))
        if st == 200:
            return f, grid(body, field)
    return None, {}


def main() -> int:
    token = os.environ.get("GFW_API_TOKEN", "").strip()
    if not token:
        print("::error title=gfw-lanes::GFW_API_TOKEN が無い")
        return 1
    out: dict = {"note": "Powered by Global Fishing Watch. 0.1 度の格子ごとの合計だけ（GFW の行・船の識別子は含めない）。", "log": LOG}
    # (2) SAR detections by month, 12 months (fallback 3)
    sar = {}
    for key, flts in (("m_all", ["matched='true'"]), ("u_all", ["matched='false'"]),
                      ("m_nf", [f"matched='true' AND neural_vessel_type='{NF}'"]),
                      ("u_nf", [f"matched='false' AND neural_vessel_type='{NF}'"])):
        f, g = run(token, "sar12 " + key, BOX, "2025-12-01,2026-12-07", flts, SAR, "detections")
        if not g:
            f, g = run(token, "sar3 " + key, BOX, "2026-09-01,2026-12-07", flts, SAR, "detections")
        sar[key] = {f"{k[0]},{k[1]}": {d: round(v, 1) for d, v in m.items()} for k, m in g.items()}
    out["sar"] = sar
    # shiptype on matched SAR (what the matched ones are)
    for st_ in ("cargo", "tanker", "fishing"):
        f, g = run(token, "sarship " + st_, BOX, "2026-09-01,2026-12-07",
                   [f"matched='true' AND shiptype='{st_}'", f"matched='true' AND shiptype in ('{st_}')"], SAR, "detections",
                   temporal="ENTIRE")
        out.setdefault("sar_ship", {})[st_] = {f"{k[0]},{k[1]}": round(sum(m.values()), 1) for k, m in g.items()}
    # (3) AIS presence of cargo and tanker
    lanes = {}
    for vt in ("cargo", "tanker"):
        for per, days in (("3m", "2026-09-01,2026-12-01"), ("12m", "2025-12-01,2026-12-01")):
            f, g = run(token, f"ais {vt} {per}", BOX, days, [f"vessel_type = '{vt}'", f"vessel_type in ('{vt}')"], AIS, "hours",
                       temporal="MONTHLY")
            lanes[f"{vt}_{per}"] = {f"{k[0]},{k[1]}": {d: round(v, 1) for d, v in m.items()} for k, m in g.items()}
    out["lanes"] = lanes
    # (2b) per pass: non-fishing matched / unmatched in the pass hour
    areas = {x["id"]: x for x in json.loads(Path("ocean/monitor.json").read_text(encoding="utf-8"))["areas"]}
    rows = json.loads(Path("docs/data/ocean/gfw/series.json").read_text(encoding="utf-8"))["rows"]
    per = []
    t_end = time.time() + 25 * 60
    for r in rows:
        if time.time() > t_end or r["area"] not in areas:
            continue
        acq = parse_utc(r["acquired_utc"])
        bbox, days, hours = areas[r["area"]]["bbox"], date_range(acq), hours_of(acq)
        got = {}
        for key, flt in (("m_nf", f"matched='true' AND neural_vessel_type='{NF}'"), ("u_nf", f"matched='false' AND neural_vessel_type='{NF}'")):
            q = {"spatial-resolution": "HIGH", "temporal-resolution": "HOURLY", "group-by": "FLAG", "datasets[0]": SAR,
                 "date-range": days, "format": "JSON", "filters[0]": flt}
            st, body = 0, None
            for _ in range(3):
                req = urllib.request.Request(URL + "?" + urllib.parse.urlencode(q), data=json.dumps({"geojson": region(bbox)}).encode(),
                                             method="POST", headers={"Authorization": "Bearer " + token, "Content-Type": "application/json",
                                                                     "User-Agent": USER_AGENT})
                try:
                    with urllib.request.urlopen(req, timeout=90) as resp:
                        st, body = 200, json.loads(resp.read())
                        break
                except Exception:  # noqa: BLE001
                    time.sleep(5)
            time.sleep(1)
            got[key] = len(cells(body, hours)) if st == 200 else None
        per.append({"area": r["area"], "acquired_utc": r["acquired_utc"], **got})
    out["per_pass"] = per
    out["made_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    Path("probe_out").mkdir(exist_ok=True)
    Path("probe_out/gfw_lanes.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print("::notice title=gfw-lanes::" + "%0A".join(LOG + [f"per_pass {len(per)}"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
