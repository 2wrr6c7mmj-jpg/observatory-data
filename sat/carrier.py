"""carrier-1: is a carrier-size ship at the carrier pier? (Guzhenkou, Yulin; the owner's request of 2026-12-23)

A carrier is about 70 m wide, so it reaches far out from the quay, where no other ship lying at the pier does. For each face of
the pier, the Sentinel-1 VV is read along three lines parallel to the quay (OFFSETS_M off the section line of sat/s2_labels,
which itself runs 15 m off the waterline), averaged across the three, and the longest run above VV_DB is measured:

    run >= PRESENT_M  "present"    a ship of carrier size
    run <= ABSENT_M   "absent"     none
    between           "unclear"

Checked on 15 faces whose state was read, dates hidden, on a cloud-free Sentinel-2 image within two days: present 140-250 m,
absent 0-30 m. PRESENT_M and ABSENT_M were put in that gap afterwards. The south face of the Yulin pier has not been checked
(the images ended at its edge until 2026-12-11): it is listed as "unverified" and not measured.

The VV comes from the published colour image of the scene (sat/color.py: R = VV over VV_RANGE), so the scenes already published
are read again on every run, nothing is requested (PU 0), and docs/data/sat/carrier.json is rewritten whole except for scenes
whose image has been deleted: their rows are kept. No count (quay_naval50, est-2, eval) reads this file.

    python -m sat.carrier            # rewrite docs/data/sat/carrier.json from the stored images
"""
from __future__ import annotations

import json
import math
from pathlib import Path

VERSION = "carrier-1"
FILE = "carrier.json"
OUT = Path(__file__).resolve().parent.parent / "docs" / "data" / "sat"
STEP_M = 10.0
MARGIN_M = 100.0               # measured this far beyond both ends of the face
OFFSETS_M = (25.0, 35.0, 45.0)  # off the section line = about 40-60 m off the quay
VV_DB = -8.0
PRESENT_M = 140.0
ABSENT_M = 60.0
BLACK = 16                     # a pixel with no channel above this was not imaged (color.py paints it black; water keeps its blue)
MISSING_MAX = 0.2              # more of the face than this not imaged: no answer
# the ends of each face on the section line (the middle points of the end sections, OSM), and the way out to the water
FACES = {
    "QGZ": ({"id": "west", "name": "西側", "ways": "527583619:R:05-07", "line": [[120.005823, 35.716479], [120.006364, 35.719242]], "out": [-1, 0]},
            {"id": "east", "name": "東側", "ways": "527583619:R:00-02", "line": [[120.007874, 35.716293], [120.008397, 35.718967]], "out": [1, 0]}),
    "SYL": ({"id": "north", "name": "北側", "ways": "14129398:L:78-80", "line": [[109.559791, 18.185819], [109.562533, 18.187043]], "out": [0, 1]},
            {"id": "south", "name": "南側", "ways": "14129398:L:81-", "unverified": True}),
}
NOTE = ("空母の桟橋の面ごとに、空母級の船がいるかを Sentinel-1 の VV から判定する。岸壁から約 40〜60 m 沖の 3 本の線の VV の平均が "
        f"{VV_DB:g} dB を超えて続く長さ（run_m）が {PRESENT_M:g} m 以上なら present、{ABSENT_M:g} m 以下なら absent、その間は unclear。"
        "日付を伏せた光学画像の目視（AI、前後 2 日以内）のある 15 面で、present は 140〜250 m、absent は 0〜30 m。"
        "面が画像の外か、2 割を超えて写っていない撮影は outside。艦名は読まない。隻数の札には足さない。楡林の南側は確かめが済んでいない（unverified）")


def samples(face: dict, bbox, width: int, height: int):
    """[[(col, row), ...] per offset]: the pixels along the face, every STEP_M."""
    (lon0, lat0), (lon1, lat1) = face["line"]
    my = 111320.0
    mx = my * math.cos(math.radians(lat0))
    dx, dy = (lon1 - lon0) * mx, (lat1 - lat0) * my
    length = math.hypot(dx, dy)
    tx, ty = dx / length, dy / length
    nx, ny = -ty, tx
    if nx * face["out"][0] + ny * face["out"][1] < 0:
        nx, ny = -nx, -ny
    west, south, east, north = bbox
    n = int((length + 2 * MARGIN_M) // STEP_M) + 1
    res = []
    for off in OFFSETS_M:
        line = []
        for i in range(n):
            s = i * STEP_M - MARGIN_M
            lon = lon0 + (s * tx + off * nx) / mx
            lat = lat0 + (s * ty + off * ny) / my
            line.append((int(round((lon - west) / (east - west) * width)), int(round((north - lat) / (north - south) * height))))
        res.append(line)
    return res


def run_m(values) -> float:
    """The longest run above VV_DB (None breaks it)."""
    best = cur = 0
    for v in values:
        cur = cur + 1 if v is not None and v > VV_DB else 0
        best = max(best, cur)
    return best * STEP_M


def measure(vv, bbox, face: dict) -> float | None:
    """``vv``: rows of dB (any 2-D indexable of the chip). None when the face is not wholly inside the chip or not imaged."""
    height, width = len(vv), len(vv[0])
    lines = samples(face, bbox, width, height)
    if any(not (0 <= c < width and 0 <= r < height) for line in lines for c, r in line):
        return None
    vals = []
    for pts in zip(*lines):
        v = [float(vv[r][c]) for c, r in pts]
        v = [x for x in v if x == x]
        vals.append(sum(v) / len(v) if v else None)
    if sum(v is None for v in vals) > MISSING_MAX * len(vals):
        return None
    return run_m(vals)


def state(length: float | None) -> str:
    if length is None:
        return "outside"
    return "present" if length >= PRESENT_M else "absent" if length <= ABSENT_M else "unclear"


def read_vv(path: Path, chip_px):
    """The VV (dB) of a published colour image, legend cut off (numpy and pillow: the daily run has them)."""
    import numpy as np
    from PIL import Image

    from . import color
    lo, hi = color.VV_RANGE
    with Image.open(path) as im:
        a = np.asarray(im.convert("RGB").crop((0, 0, chip_px[0], chip_px[1])), dtype=float)
    return np.where(a.max(axis=2) > BLACK, a[..., 0] / 255.0 * (hi - lo) + lo, np.nan)


def scenes(out: Path, site: str) -> dict:
    """{acquired_utc: {face id: {"state", "run_m"}}} of the scenes whose chip file and colour image are stored."""
    res = {}
    for p in sorted((out / "chips" / site).glob("*.json")):
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
            acq, bbox, px, img = doc["acquired_utc"], doc["bbox"], doc["chip_px"], out / doc["image"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if not img.exists():
            continue
        vv = read_vv(img, px)
        res[acq] = {}
        for f in FACES[site]:
            if f.get("unverified"):
                continue
            m = measure(vv, bbox, f)
            res[acq][f["id"]] = {"state": state(m), "run_m": m}
    return res


def build(out: Path) -> dict:
    old = {}
    try:
        prev = json.loads((out / FILE).read_text(encoding="utf-8"))
        if prev.get("version") == VERSION:
            old = prev.get("sites") or {}
    except (OSError, ValueError):
        pass
    sites = {}
    for sid, faces in FACES.items():
        rows = {**((old.get(sid) or {}).get("scenes") or {}), **scenes(out, sid)}
        sites[sid] = {"faces": [{"id": f["id"], "name": f["name"], "ways": f["ways"], "unverified": bool(f.get("unverified"))} for f in faces],
                      "scenes": dict(sorted(rows.items()))}
    return {"version": VERSION, "note": NOTE, "credit": "Contains modified Copernicus Sentinel data 2026; © OpenStreetMap contributors",
            "sites": sites}


def write(out: Path = OUT) -> dict:
    """Nothing is written while no scene of these ports is stored (a run of other ports only)."""
    from . import atomic
    doc = build(out)
    if not any(s["scenes"] for s in doc["sites"].values()):
        return doc
    atomic.write_text(out / FILE, json.dumps(doc, ensure_ascii=False, indent=1) + "\n")
    return doc


if __name__ == "__main__":
    d = write()
    for sid, s in d["sites"].items():
        for acq, r in s["scenes"].items():
            print(sid, acq, {k: (v["state"], v["run_m"]) for k, v in r.items()})
