"""波浪予報（NOAA GFS-Wave、全球 0.25 度）から東アジアの海を切り出し、docs/data/waves/ に置く。

  python -m waves.collect            最新の予報に差し替える（同じ初期値なら何もしない）

- 取り先は NOAA が公開する予報の置き場（AWS の noaa-gfs-bdp-pds、鍵なし）。索引（.idx）を読み、要る 2 項目の範囲だけを取る。
- 使う項目：HTSGW（有義波高、m）、DIRPW（卓越波の来る向き、度）。初期値から 168 時間先まで 6 時間ごと。
- 波高は 0.5 度・0.1 m 刻み、波向は 1 度・5 度刻みに間引く。形は meta.json の format。
- 途中で 1 つでも欠けるか値がおかしければ、何も書かずに失敗する（前の予報が残る）。
GRIB を開く eccodes と numpy は、取得のときだけ読み込む（試験は標準ライブラリだけで通る）。
"""
from __future__ import annotations

import base64
import http.client
import json
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "docs" / "data" / "waves"
UA = "observatory-data/1"
BASE = "https://noaa-gfs-bdp-pds.s3.amazonaws.com/gfs.%Y%m%d/%H/wave/gridded/gfswave.t%Hz.global.0p25.f{:03d}.grib2"
HOURS = tuple(range(0, 169, 6))
WEST, EAST, SOUTH, NORTH = 99, 167, 4, 58
GRID = 0.25                 # 元の格子
STEP, DIR_STEP = 0.5, 1.0   # 公開する格子（波高・波向）
SCALE = 10                  # 1 m = 10
NONE = 255                  # 陸・海氷・値なし
MAX_M = 25.4


NX, NY = int((EAST - WEST) / STEP) + 1, int((NORTH - SOUTH) / STEP) + 1
DX, DY = int((EAST - WEST) / DIR_STEP) + 1, int((NORTH - SOUTH) / DIR_STEP) + 1


class Bad(Exception):
    """予報が欠けているか、値がおかしい。"""


def get(url: str, span: tuple[int, int | None] | None = None, tries: int = 3) -> bytes:
    head = {"User-Agent": UA}
    if span:
        head["Range"] = f"bytes={span[0]}-{'' if span[1] is None else span[1]}"
    for n in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=head), timeout=90) as r:
                if span and r.status != 206:
                    raise Bad("範囲を指定した取得ができない")
                body = r.read()
                if span and span[1] is not None and len(body) != span[1] - span[0] + 1:
                    raise http.client.IncompleteRead(body)
                return body
        except urllib.error.HTTPError as e:
            if e.code in (403, 404) or n == tries - 1:
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException):
            if n == tries - 1:
                raise
        time.sleep(5 * (n + 1))
    raise Bad("取得できない")


def url_of(run: datetime, hour: int) -> str:
    return run.strftime(BASE).format(hour)


def latest_run(now: datetime, ready=None) -> datetime:
    """168 時間先まで出そろっている、いちばん新しい初期値（00・06・12・18 UTC、36 時間前まで）。"""
    def exists(run: datetime) -> bool:
        try:
            return bool(get(url_of(run, HOURS[-1]) + ".idx"))
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):
                return False
            raise
    ready = ready or exists
    run = now.replace(hour=now.hour // 6 * 6, minute=0, second=0, microsecond=0)
    for _ in range(6):
        if ready(run):
            return run
        run -= timedelta(hours=6)
    raise Bad("36 時間以内の予報が見つからない")


def span_of(idx: str, name: str) -> tuple[int, int | None]:
    """索引から、海面の 1 項目の始まりと終わり（最後の項目なら None）。"""
    rows = [line.split(":") for line in idx.splitlines() if line.count(":") >= 5]
    for i, row in enumerate(rows):
        if row[3] == name and row[4] == "surface":
            return int(row[1]), int(rows[i + 1][1]) - 1 if i + 1 < len(rows) else None
    raise Bad(f"索引に {name} が無い")


def pack(rows: list[list[int]]) -> str:
    """0〜255 の格子を、行ごとに左隣との差（256 を法）にして base64 に。差にすると転送のときに小さく縮む。"""
    out = bytearray()
    for row in rows:
        left = 0
        for v in row:
            out.append((v - left) & 255)
            left = v
    return base64.b64encode(bytes(out)).decode()


def unpack(text: str, width: int) -> list[list[int]]:
    raw, rows = base64.b64decode(text), []
    for i in range(0, len(raw), width):
        left, row = 0, []
        for d in raw[i:i + width]:
            left = (left + d) & 255
            row.append(left)
        rows.append(row)
    return rows


def heights(cells: list[list[float | None]]) -> list[list[int]]:
    """有義波高（m、値なしは None）を整数に。海が 3 割を切るか、高さがあり得なければ止める。"""
    seen = [v for row in cells for v in row if v is not None]
    total = sum(len(row) for row in cells)
    if len(cells) != NY or any(len(row) != NX for row in cells):
        raise Bad("波高の格子の大きさが違う")
    if len(seen) < total * 0.3:
        raise Bad(f"波高の値が少ない（{len(seen)}／{total}）")
    if min(seen) < 0 or not 0.5 < max(seen) < MAX_M:
        raise Bad(f"波高があり得ない値（{min(seen)}〜{max(seen)} m）")
    return [[NONE if v is None else min(254, round(v * SCALE)) for v in row] for row in cells]


def directions(cells: list[list[float | None]]) -> list[list[int]]:
    if len(cells) != DY or any(len(row) != DX for row in cells):
        raise Bad("波向の格子の大きさが違う")
    if sum(v is not None for row in cells for v in row) < DX * DY * 0.3:
        raise Bad("波向の値が少ない")
    if any(v is not None and not 0 <= v <= 360 for row in cells for v in row):
        raise Bad("波向があり得ない値")
    return [[NONE if v is None else round(v / 5) % 72 for v in row] for row in cells]


def build(run: datetime, frames: list[tuple[list, list]]) -> dict:
    if len(frames) != len(HOURS):
        raise Bad("時刻がそろっていない")
    return {"version": 1, "run": run.strftime("%Y-%m-%dT%H:00:00Z"), "step_h": HOURS[1] - HOURS[0],
            "height": {"west": WEST, "north": NORTH, "step": STEP, "nx": NX, "ny": NY, "scale": SCALE,
                       "frames": [pack(heights(h)) for h, _ in frames]},
            "from": {"west": WEST, "north": NORTH, "step": DIR_STEP, "nx": DX, "ny": DY, "scale": 5,
                     "frames": [pack(directions(d)) for _, d in frames]}}


def cut(message: bytes, run: datetime, hour: int, step: float) -> list[list[float | None]]:
    """GRIB の 1 項目から、東アジアを step 度の間隔で切り出す（北から南、西から東）。"""
    import eccodes as ec
    import numpy as np
    g = ec.codes_new_from_message(message)
    try:
        want = {"Ni": 1440, "Nj": 721, "jScansPositively": 0, "iScansNegatively": 0,
                "dataDate": int(run.strftime("%Y%m%d")), "dataTime": run.hour * 100}
        got = {k: ec.codes_get(g, k) for k in want}
        if got != want or ec.codes_get(g, "step") != hour:
            raise Bad(f"格子か時刻が違う（{got}、{ec.codes_get(g, 'step')} 時間）")
        ec.codes_set(g, "missingValue", 9999)
        a = ec.codes_get_values(g).reshape(721, 1440)
    finally:
        ec.codes_release(g)
    k = int(step / GRID)
    part = a[int((90 - NORTH) / GRID):int((90 - SOUTH) / GRID) + 1:k, int(WEST / GRID):int(EAST / GRID) + 1:k]
    if not np.isfinite(part).all():
        raise Bad("数でない値がある")
    return [[None if v >= 9998 else float(v) for v in row] for row in part]


def frame(run: datetime, hour: int) -> tuple[list, list]:
    url = url_of(run, hour)
    idx = get(url + ".idx").decode()
    return (cut(get(url, span_of(idx, "HTSGW")), run, hour, STEP),
            cut(get(url, span_of(idx, "DIRPW")), run, hour, DIR_STEP))


def main() -> int:
    run = latest_run(datetime.now(timezone.utc))
    path = OUT / "forecast.json"
    if path.exists() and json.loads(path.read_text()).get("run") == run.strftime("%Y-%m-%dT%H:00:00Z"):
        print("同じ初期値：", run)
        return 0
    with ThreadPoolExecutor(4) as pool:
        frames = list(pool.map(lambda h: frame(run, h), HOURS))
    text = json.dumps(build(run, frames), separators=(",", ":"))
    OUT.mkdir(parents=True, exist_ok=True)
    path.write_text(text + "\n")
    print(f"初期値 {run:%Y-%m-%d %H}Z、{len(text) / 1000:.0f} KB")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (Bad, urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException) as e:
        print(f"::error title=waves::{type(e).__name__} {e}")
        sys.exit(1)
