"""Probe only (2nd): per matched pass, GFW's non-fishing detections of the pass hour, matched with AIS or not, split by
the cargo lane density (probe_out/gfw_lanes.json, 12 months of cargo AIS hours per 0.1 degree cell). Only counts per pass
and per density bin are written (probe_out/per_pass_lane.json); no positions. Standard library only."""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

from ocean.gfw_match import URL, USER_AGENT, cells, date_range, hours_of, parse_utc, region

SAR = "public-global-sar-presence:latest"
NF = "Likely non-fishing"
BINS = (0, 30, 100, 300)


def main() -> int:
    token = os.environ["GFW_API_TOKEN"].strip()
    lanes = json.loads(Path("probe_out/gfw_lanes.json").read_text(encoding="utf-8"))["lanes"]["cargo_12m"]
    L = {k: sum(v.values()) / 12 for k, v in lanes.items()}
    areas = {x["id"]: x for x in json.loads(Path("ocean/monitor.json").read_text(encoding="utf-8"))["areas"]}
    rows = json.loads(Path("docs/data/ocean/gfw/series.json").read_text(encoding="utf-8"))["rows"]
    out, fails = [], 0
    for r in rows:
        if r["area"] not in areas:
            continue
        acq = parse_utc(r["acquired_utc"])
        bbox, days, hours = areas[r["area"]]["bbox"], date_range(acq), hours_of(acq)
        rec = {"area": r["area"], "acquired_utc": r["acquired_utc"]}
        for key, flt in (("m", f"matched='true' AND neural_vessel_type='{NF}'"), ("u", f"matched='false' AND neural_vessel_type='{NF}'")):
            body = None
            q = {"spatial-resolution": "HIGH", "temporal-resolution": "HOURLY", "group-by": "FLAG", "datasets[0]": SAR,
                 "date-range": days, "format": "JSON", "filters[0]": flt}
            for i in range(3):
                req = urllib.request.Request(URL + "?" + urllib.parse.urlencode(q), data=json.dumps({"geojson": region(bbox)}).encode(),
                                             method="POST", headers={"Authorization": "Bearer " + token, "Content-Type": "application/json",
                                                                     "User-Agent": USER_AGENT})
                try:
                    with urllib.request.urlopen(req, timeout=90) as resp:
                        body = json.loads(resp.read())
                        break
                except Exception:  # noqa: BLE001
                    time.sleep(5 * (i + 1))
            time.sleep(1)
            if body is None:
                fails += 1
                rec[key] = None
                continue
            cnt = [0] * len(BINS)
            for lat, lon in cells(body, hours):
                v = L.get(f"{round(lat, 1)},{round(lon, 1)}", 0.0)
                cnt[max(i for i, b in enumerate(BINS) if v >= b)] += 1
            rec[key] = cnt
        out.append(rec)
    Path("probe_out/per_pass_lane.json").write_text(json.dumps({"bins_cargo_h_per_month": BINS, "passes": out}, separators=(",", ":")), encoding="utf-8")
    print(f"::notice title=gfw-lanes-2::passes {len(out)} failed requests {fails}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
