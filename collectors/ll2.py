"""Collect recorded and scheduled launches from Launch Library 2 (The Space Devs).

  python -m collectors.ll2 [--max-age-hours 5.5]

Two requests a run (recent previous launches, upcoming launches), every six
hours (notam-military.yml runs every two; --max-age-hours skips the runs in
between), well inside the anonymous allowance of 15 requests per hour. Launches are kept in
docs/data/launches/ll2.json by Launch Library id; a later record of the same
launch (status changed from scheduled to success, a new time) replaces it.
A refused request (HTTP 429, e.g. a shared runner address) keeps the stored
data and is retried on the next run. So does any other failure of one request
(a timeout or a connection cut while the body is read, a truncated or broken
body): the records of the other request are still merged, and ll2.json is
written atomically (a killed run never leaves half a file).
"""
from __future__ import annotations

import argparse
import http.client
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

API = "https://ll.thespacedevs.com/2.2.0"
OUT = Path(__file__).resolve().parent.parent / "docs" / "data" / "launches"
UA = "observatory-data/1"


def get(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read(20_000_000))


def compact(x: dict) -> dict:
    """The fields used here, from one Launch Library 2 launch record."""
    pad = x.get("pad") or {}
    mission = x.get("mission") or {}
    orbit = mission.get("orbit") or {}
    rocket = ((x.get("rocket") or {}).get("configuration") or {})
    lsp = x.get("launch_service_provider") or {}
    num = lambda v: float(v) if v not in (None, "") else None
    return {
        "ll2_id": x.get("id"), "name": x.get("name"),
        "status": (x.get("status") or {}).get("abbrev"),
        "net_utc": x.get("net"), "window_start_utc": x.get("window_start"), "window_end_utc": x.get("window_end"),
        "provider": lsp.get("name"), "provider_country": lsp.get("country_code"),
        "rocket": rocket.get("full_name") or rocket.get("name"),
        "mission_type": mission.get("type"), "orbit": orbit.get("abbrev"),
        "pad": pad.get("name"), "location": (pad.get("location") or {}).get("name"),
        "country": (pad.get("location") or {}).get("country_code") or pad.get("country_code"),
        "lat": num(pad.get("latitude")), "lon": num(pad.get("longitude")),
        "url": x.get("url"), "slug": x.get("slug"),
    }


def fetch_all(now: datetime) -> tuple[list[dict], list[str]]:
    since = (now - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    urls = [f"{API}/launch/previous/?mode=normal&limit=100&net__gte={since}",
            f"{API}/launch/upcoming/?mode=normal&limit=100"]
    rows, errors = [], []
    for url in urls:
        try:
            data = get(url)
            results = data.get("results") if isinstance(data, dict) else None
            if not isinstance(results, list):
                raise ValueError("no list of results in the response")
            for x in results:
                try:
                    rows.append(compact(x))
                except (AttributeError, TypeError, ValueError) as e:  # one odd record (a field of another shape)
                    errors.append(f"{url.split('?')[0]}: record {x.get('id') if isinstance(x, dict) else '?'} "
                                  f"skipped: {type(e).__name__}: {e}")
        except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException,
                OSError, ValueError) as e:
            # one failed request (also a timeout or an IncompleteRead while reading, or a body
            # that is not the expected JSON) must not lose what the other one returned
            errors.append(f"{url.split('?')[0]}: {type(e).__name__}: {e}")
    return rows, errors


def write_atomic(path: Path, text: str) -> None:
    """Write beside the file and rename, so a killed run never leaves half a file to commit."""
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def merge(store: dict, rows: list[dict], now: str, complete: bool = True) -> dict:
    launches = store.setdefault("launches", {})
    for r in rows:
        if not r.get("ll2_id"):
            continue
        prev = launches.get(r["ll2_id"])
        launches[r["ll2_id"]] = {**r, "first_seen_utc": prev["first_seen_utc"] if prev else now, "last_seen_utc": now}
    store["last_retrieved_utc"] = now
    if complete:   # both lists were read: only then may the next runs skip the request
        store["last_complete_utc"] = now
    return store


def fresh(store: dict, now: datetime, hours: float) -> bool:
    """Whether both lists were read in full less than `hours` ago (no time, an unreadable or a future one counts as old)."""
    try:
        t = datetime.strptime(str(store.get("last_complete_utc")), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return False
    return timedelta(0) <= now - t < timedelta(hours=hours)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Launch Library 2 records")
    ap.add_argument("--max-age-hours", type=float, default=0,
                    help="ask only when the stored records are at least this old (0: always)")
    args = ap.parse_args(argv or [])
    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    path = OUT / "ll2.json"
    store = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if args.max_age_hours and fresh(store, now, args.max_age_hours):
        print(f"::notice::Launch Library 2: records of {store['last_complete_utc']} kept (younger than {args.max_age_hours:g} h)")
        return 0
    rows, errors = fetch_all(now)
    if rows:
        store = merge(store, rows, stamp, complete=not errors)
        OUT.mkdir(parents=True, exist_ok=True)
        write_atomic(path, json.dumps(store, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    for e in errors:
        print("::warning::Launch Library 2: " + e + " (stored data kept; retried next run)")
    print(f"::notice::Launch Library 2: {len(rows)} records, {len(store.get('launches', {}))} stored")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
