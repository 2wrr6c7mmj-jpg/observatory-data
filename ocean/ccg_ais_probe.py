"""China Coast Guard AIS reception probe (counts only).

Receives aisstream.io for a fixed time over five boxes around Taiwan and the Senkaku Islands and reports, per box,
how many messages and vessels were received and how many of the vessels look like China Coast Guard, law-enforcement,
military or research ships (by the AIS ship type and by the broadcast name).

Nothing that identifies a vessel (MMSI, name, call sign) is written or printed: MMSI are kept in memory only to count
distinct vessels, as ocean/ais_eval.py does. The result is only the counts, as ::notice annotations.

  python -m ocean.ccg_ais_probe --minutes 45
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import re
import time

URL = "wss://stream.aisstream.io/v0/stream"
# name: (south, west, north, east)
BOXES = {
    "senkaku": (25.4, 123.0, 26.2, 124.0),
    "yonaguni_taiwan": (23.8, 122.0, 25.0, 123.2),
    "taiwan_strait": (22.5, 118.5, 26.0, 121.0),
    "kinmen": (24.3, 118.2, 24.6, 118.6),
    "luzon": (19.5, 119.5, 22.0, 122.5),
}
POS_TYPES = ["PositionReport", "StandardClassBPositionReport", "ExtendedClassBPositionReport"]
STATIC_TYPES = ["ShipStaticData", "StaticDataReport"]
CCG = re.compile(r"CHINA\s*COAST\s*GUARD|ZHONG\s*GUO\s*HAI\s*JING|\bHAI\s*JING|\bCCG\b", re.I)
RESEARCH = re.compile(r"XIANG\s*YANG\s*HONG|DA\s*YANG\s*(HAO|\d)|SHI\s*YAN\s*\d|ZHONG\s*SHAN\s*DA\s*XUE|HAI\s*YANG\s*DI\s*ZHI|"
                      r"JIA\s*GENG|DONG\s*FANG\s*HONG|TAN\s*SUO|KE\s*XUE\s*HAO|XUE\s*LONG|HAI\s*YANG\s*SHI\s*HAO", re.I)
CN_MID = ("412", "413", "414")


def boxes_of(lat: float, lon: float) -> list[str]:
    return [k for k, (s, w, n, e) in BOXES.items() if s <= lat <= n and w <= lon <= e]


class Tally:
    def __init__(self) -> None:
        self.msgs = {k: 0 for k in BOXES}
        self.seen: dict[str, set[str]] = {k: set() for k in BOXES}   # MMSI in memory only
        self.cells: dict[str, set[str]] = {k: set() for k in BOXES}  # 0.5° cells with a position report
        self.kind: dict[str, set[str]] = {}

    def feed(self, m: dict) -> None:
        md = m.get("MetaData") or {}
        mmsi = str(md.get("MMSI") or "")
        lat, lon = md.get("latitude"), md.get("longitude")
        if not mmsi or lat is None or lon is None:
            return
        try:
            lat, lon = float(lat), float(lon)
        except (TypeError, ValueError):
            return
        labels = self.kind.setdefault(mmsi, set())
        name = str(md.get("ShipName") or "").strip()
        if mmsi[:3] in CN_MID:
            labels.add("cn")
        if name and CCG.search(name):
            labels.add("ccg")
        if name and RESEARCH.search(name):
            labels.add("research")
        static = (m.get("Message") or {}).get("ShipStaticData") or {}
        t = static.get("Type")
        if t == 55:
            labels.add("law_enforcement")
        elif t == 35:
            labels.add("military")
        for b in boxes_of(lat, lon):
            self.msgs[b] += 1
            self.seen[b].add(mmsi)
            if m.get("MessageType") in POS_TYPES:
                self.cells[b].add(f"{math.floor(lat * 2) / 2:.1f},{math.floor(lon * 2) / 2:.1f}")

    def summary(self) -> dict:
        out = {}
        for b in BOXES:
            v = self.seen[b]
            n = lambda lab: sum(1 for x in v if lab in self.kind.get(x, ()))  # noqa: E731
            s, w, no, e = BOXES[b]
            all_cells = int(round((no - s) * 2)) * int(round((e - w) * 2))
            out[b] = {"messages": self.msgs[b], "vessels": len(v), "cn_flag": n("cn"), "ccg_name": n("ccg"),
                      "law_enforcement_type": n("law_enforcement"), "military_type": n("military"),
                      "research_name": n("research"), "cells_with_positions": len(self.cells[b]), "cells": all_cells}
        return out


def scrub(text: str, key: str) -> str:
    return text.replace(key, "***") if key else text


async def receive(key: str, t_end: float, tally: Tally, log=print) -> dict:
    import websockets
    sub = {"APIKey": key, "BoundingBoxes": [[[s, w], [n, e]] for (s, w, n, e) in BOXES.values()],
           "FilterMessageTypes": [*POS_TYPES, *STATIC_TYPES]}
    meta = {"connects": 0, "auth": None, "errors": []}
    while time.time() < t_end:
        meta["connects"] += 1
        try:
            async with websockets.connect(URL, open_timeout=20, max_size=2 ** 22) as ws:
                await ws.send(json.dumps(sub))
                while time.time() < t_end:
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=max(1, min(30, t_end - time.time())))
                    except asyncio.TimeoutError:
                        continue
                    if isinstance(raw, bytes):
                        raw = raw.decode("utf-8", "replace")
                    try:
                        m = json.loads(raw)
                    except ValueError:
                        continue
                    if m.get("MessageType") == "SubscriptionConfirmation":
                        meta["auth"] = "ok"
                    elif "error" in m:
                        meta["auth"] = "error"
                        meta["errors"].append(scrub(str(m["error"]), key)[:200])
                    else:
                        tally.feed(m)
        except Exception as e:  # noqa: BLE001
            msg = scrub(f"{type(e).__name__}: {e}", key)[:300]
            meta["errors"].append(msg)
            log(f"::warning title=ccg-ais-probe::接続エラー: {msg}")
            if meta["connects"] >= 6:
                break
            await asyncio.sleep(min(30, 5 * meta["connects"]))
    return meta


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=45)
    a = ap.parse_args(argv)
    key = os.environ.get("AISSTREAM_API_KEY", "")
    if not key:
        print("::notice title=ccg-ais-probe::AISSTREAM_API_KEY が無い。受信しない")
        return 0
    started = time.time()
    tally = Tally()
    meta = asyncio.run(receive(key, started + a.minutes * 60, tally))
    result = {"minutes": round((time.time() - started) / 60, 1), "utc_start": time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime(started)),
              "auth": meta["auth"], "connects": meta["connects"], "errors": len(meta["errors"]), "boxes": tally.summary()}
    print(f"::notice title=ccg-ais-probe summary::{json.dumps({k: v for k, v in result.items() if k != 'boxes'}, ensure_ascii=False)}")
    for b, v in result["boxes"].items():
        print(f"::notice title=ccg-ais-probe {b}::{json.dumps(v, ensure_ascii=False)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
