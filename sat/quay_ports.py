"""quay_ports.json: the per-port est-2 and blind-1 tables in one file, for the map (one request instead of two per port).

The map read quay_est2/<site>.csv and quay_blind/<site>.csv of every port in sat/meta.json: 46 requests, 18 of them for
files that do not exist (blind-1 has a table for a few ports only, Zhanjiang's est-2 is quay_est2.csv). This file holds
the text of each of those CSV files as it is on disk, keyed by site id:

  {"version": "quay-ports-1", "est2": {"BHI": "<quay_est2/BHI.csv>", ...}, "blind": {"QDH": "<quay_blind/QDH.csv>", ...}}

A port without a file is left out (the map reads that as "no table", as it read the 404). The per-port files stay: other
readers use them, and the map falls back to them when this file is missing. It is made from the files on disk after they
are written (sat/run.py after est-2 and the presence evaluation, python -m sat.eval_presence by hand), PU 0, pure Python.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from . import atomic

FILE = "quay_ports.json"
VERSION = "quay-ports-1"
DIRS = {"est2": "quay_est2", "blind": "quay_blind"}
_SITE = re.compile(r"^[A-Z0-9]+$")


def build(out: Path) -> dict:
    """The document from quay_est2/<site>.csv and quay_blind/<site>.csv under ``out`` (sites in sorted order)."""
    doc: dict = {"version": VERSION}
    for key, sub in DIRS.items():
        d = Path(out) / sub
        files = sorted(p for p in d.glob("*.csv") if _SITE.match(p.stem)) if d.is_dir() else []
        doc[key] = {p.stem: p.read_text(encoding="utf-8") for p in files}
    return doc


def write(out: Path) -> dict:
    """Write quay_ports.json; returns {"est2": n sites, "blind": n sites}."""
    doc = build(out)
    atomic.write_text(Path(out) / FILE, json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n")
    return {k: len(doc[k]) for k in DIRS}


def safe_write(out: Path) -> dict | None:
    """write(), reported and never raised: the map falls back to the per-port files when this file is missing or old."""
    try:
        return write(out)
    except Exception as e:  # noqa: BLE001 (a failure here changes no count)
        print(f"::warning title=sat quay_ports::{FILE} の書き出しに失敗（地図は港ごとのファイルを読む。数は変わらない）: {type(e).__name__}: {e}",
              file=sys.stderr, flush=True)
        return None


if __name__ == "__main__":   # python -m sat.quay_ports [out]: make the file again from the tables on disk
    print(write(Path(sys.argv[1] if len(sys.argv) > 1 else "docs/data/sat")))
