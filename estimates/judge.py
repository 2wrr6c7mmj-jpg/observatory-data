"""Estimates of PLAN / Russian Navy movements and their automatic scoring.

A person (Claude) writes one estimate per file, estimates/items/<id>.json, after a new 統幕 transit release
("this ship will come back through X by Y", "the warship count at port Z will rise"). Every run rebuilds all
results from the public data (idempotent) and writes docs/data/estimates/ for the site:

  estimates.json   every estimate with its result, evidence and the automatic history of its ships
  summary.json     hit rate (hit / (hit + miss); void is not counted), by nation and check type
  tracks.json      ship groups with a passage in the last TRACK_DAYS days, with the same history (estimates/history.py)
  meta.json        definitions and scoring rules
  status.json      run time, counts, items skipped as invalid

Check types (item["check"]):
  transit     {type, hulls, match: any|all, straits?, toward?, from, to}
              hit: a passage in [from, to] matches; miss: none by to + GRACE_DAYS, or a match came before from
              (after the estimate was written: 外れ（時期）).
  no_transit  same fields; hit: no match in [from, to] by to + GRACE_DAYS; miss: a match in [from, to].
  sat_count   {type, sites, op: >=|<=|change>=|change<=, value, baseline_date?, from, to}
              the warship count (est-2 median) of the first new scene in [from, to], summed over the sites at the
              first time every site has one (each site's latest scene up to then); void when no site has a scene.

  python -m estimates.judge run [--today YYYY-MM-DD]   rebuild docs/data/estimates (invalid items skipped with a warning)
  python -m estimates.judge check                      validate estimates/items (exit 1 on an error; CI)
"""
from __future__ import annotations

import argparse
import collections
import csv
import datetime as dt
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ITEMS = ROOT / "estimates" / "items"
OUT = ROOT / "docs" / "data" / "estimates"
JSO = ROOT / "docs" / "data" / "jso"
SAT = ROOT / "docs" / "data" / "sat"
SITES = ROOT / "sat" / "sites.json"
PUBLIC = "https://2wrr6c7mmj-jpg.github.io/observatory-data/data/"
JST = dt.timezone(dt.timedelta(hours=9))
GRACE_DAYS = 3          # 統幕 publishes a passage up to a few days later
STATUSES = ("open", "hit", "miss", "void", "superseded")
NATIONS = ("CN", "RU", "CNRU")
CONFIDENCE = ("高", "中", "低")
BASINS = ("東シナ海", "太平洋", "日本海", "オホーツク海")
OPS = (">=", "<=", "change>=", "change<=")
ID_RX = re.compile(r"^\d{4}-\d{2}-\d{2}-[a-z0-9][a-z0-9-]*$")
RELEASE_RX = re.compile(r"^\d{4}/p\d{8}[\w-]*$")
REQUIRED = ("id", "created", "trigger", "nation", "hulls", "title", "estimate", "basis", "confidence", "check")
OPTIONAL = ("supersedes", "activity_summary", "news")
D = dt.date.fromisoformat


def sea(name: str | None) -> str:
    return (name or "").split("(")[0].strip()


def strait_keys() -> set[str]:
    from jso import build
    return set(build.NAMES)


def site_keys() -> dict[str, str]:
    """{site id: current mask version (e.g. ZJG-land-v2)} from sat/sites.json."""
    s = json.loads(SITES.read_text(encoding="utf-8"))
    return {x["id"]: f"{x['id']}-land-v{x['mask_version']}" for x in s["sites"]}


# ------------------------------------------------------------------ validation
def _date(v) -> dt.date | None:
    try:
        return D(v) if isinstance(v, str) else None
    except ValueError:
        return None


def validate(item, straits: set[str], sites: set[str], name: str | None = None) -> list[str]:
    """Problems of one item (empty when it is valid). name is the file stem, which must equal the id."""
    if not isinstance(item, dict):
        return ["not a JSON object"]
    err = [f"missing {k}" for k in REQUIRED if k not in item or item[k] in (None, "", [])]
    err += [f"unknown field {k}" for k in item if k not in REQUIRED + OPTIONAL]
    i = item.get("id")
    if isinstance(i, str) and not ID_RX.match(i):
        err.append(f"id {i!r}: YYYY-MM-DD-<lowercase words>")
    if name is not None and i != name:
        err.append(f"id {i!r} is not the file name {name!r}")
    try:
        c = dt.datetime.fromisoformat(item.get("created") or "")
        if c.utcoffset() != dt.timedelta(hours=9):
            err.append("created: give the JST offset (+09:00)")
    except (TypeError, ValueError):
        if "created" in item:
            err.append("created: ISO date-time, e.g. 2026-12-09T10:00:00+09:00")
    t = item.get("trigger")
    if t is not None and (not isinstance(t, list) or not all(isinstance(x, str) and RELEASE_RX.match(x) for x in t)):
        err.append("trigger: a list of release ids, e.g. [\"2026/p20261204_01\"]")
    if item.get("nation") not in NATIONS and "nation" in item:
        err.append(f"nation: one of {NATIONS}")
    for k in ("hulls",):
        v = item.get(k)
        if v is not None and (not isinstance(v, list) or not all(isinstance(x, str) and x for x in v)):
            err.append(f"{k}: a list of hull numbers as strings")
    for k in ("title", "estimate", "activity_summary"):
        if k in item and not isinstance(item[k], str):
            err.append(f"{k}: text")
    b = item.get("basis")
    if b is not None and (not isinstance(b, list) or not all(
            isinstance(x, dict) and isinstance(x.get("text"), str) and str(x.get("url", "")).startswith(("http://", "https://"))
            for x in b)):
        err.append("basis: a list of {text, url} (url of the original source)")
    n = item.get("news")
    if n is not None and (not isinstance(n, list) or not all(
            isinstance(x, dict) and isinstance(x.get("title"), str) and str(x.get("url", "")).startswith(("http://", "https://"))
            and _date(x.get("date")) for x in n)):
        err.append("news: a list of {title, source, date (YYYY-MM-DD), url}")
    if "confidence" in item and item["confidence"] not in CONFIDENCE:
        err.append(f"confidence: one of {CONFIDENCE}")
    s = item.get("supersedes")
    if s is not None and not (isinstance(s, str) and ID_RX.match(s) and s != i):
        err.append("supersedes: the id of an earlier estimate")
    if isinstance(item.get("check"), dict):
        err += [f"check: {e}" for e in validate_check(item["check"], straits, sites)]
    elif "check" in item:
        err.append("check: an object")
    return err


def validate_check(c: dict, straits: set[str], sites: set[str]) -> list[str]:
    err = []
    typ = c.get("type")
    f, t = _date(c.get("from")), _date(c.get("to"))
    if not f or not t:
        err.append("from and to: dates YYYY-MM-DD")
    elif f > t:
        err.append(f"from {f} is after to {t}")
    if typ in ("transit", "no_transit"):
        allowed = {"type", "hulls", "match", "straits", "toward", "from", "to"}
        h = c.get("hulls")
        if not isinstance(h, list) or not h or not all(isinstance(x, str) and x for x in h):
            err.append("hulls: a non-empty list of hull numbers as strings")
        if c.get("match", "any") not in ("any", "all"):
            err.append("match: any or all")
        st = c.get("straits")
        if st is not None:
            if not isinstance(st, list) or not st:
                err.append("straits: a non-empty list (leave it out for every strait)")
            else:
                err += [f"unknown strait {x!r}" for x in st if x not in straits]
        if c.get("toward") is not None and c["toward"] not in BASINS:
            err.append(f"toward: one of {BASINS}")
    elif typ == "sat_count":
        allowed = {"type", "sites", "op", "value", "baseline_date", "from", "to"}
        ss = c.get("sites")
        if not isinstance(ss, list) or not ss:
            err.append("sites: a non-empty list of port keys")
        else:
            err += [f"unknown site {x!r}" for x in ss if x not in sites]
        if c.get("op") not in OPS:
            err.append(f"op: one of {OPS}")
        if not isinstance(c.get("value"), (int, float)) or isinstance(c.get("value"), bool):
            err.append("value: a number")
        if str(c.get("op", "")).startswith("change"):
            b = _date(c.get("baseline_date"))
            if not b:
                err.append("baseline_date: the scene date the change is counted from")
            elif f and b >= f:
                err.append("baseline_date must be before from")
    else:
        return err + ["type: transit, no_transit or sat_count"]
    err += [f"unknown field {k}" for k in c if k not in allowed]
    return err


# ------------------------------------------------------------------ data
def read_passages(path: Path = JSO / "passages.json") -> list[dict]:
    d = json.loads(path.read_text(encoding="utf-8"))
    return [dict(zip(d["fields"], r)) for r in d["rows"]]


def read_sat(sites: dict[str, str]) -> dict[str, list[dict]]:
    """{site: [{acquired_utc, date, warship_median, p10, p90, mask_version, file}]} for the current mask version, by time."""
    out = {}
    for s, mask in sites.items():
        rel = "quay_est2.csv" if s == "ZJG" else f"quay_est2/{s}.csv"
        p = SAT / rel
        if not p.exists():
            continue
        rows = []
        with open(p, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r.get("site_id") != s or r.get("mask_version") != mask or r.get("warship_median") in (None, ""):
                    continue
                rows.append(dict(acquired_utc=r["acquired_utc"], date=scene_date(r["acquired_utc"]),
                                 warship_median=float(r["warship_median"]), p10=_num(r.get("warship_p10")),
                                 p90=_num(r.get("warship_p90")), mask_version=mask, est2_version=r.get("est2_version"),
                                 file=PUBLIC + "sat/" + rel))
        out[s] = sorted(rows, key=lambda r: r["acquired_utc"])
    return out


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def scene_date(utc: str) -> str:
    """Scene time (UTC) as the JST date, the day the scores and the check periods use."""
    t = dt.datetime.fromisoformat(utc.replace("Z", "+00:00"))
    return t.astimezone(JST).date().isoformat()


# ------------------------------------------------------------------ scoring
def navy_ok(item_nation: str, row_nation: str) -> bool:
    return item_nation == row_nation or "CNRU" in (item_nation, row_nation)


def transit_matches(c: dict, nation: str, passages: list[dict]) -> list[dict]:
    want = set(c["hulls"])
    out = []
    for p in passages:
        hs = set((p.get("hulls") or "").split())
        if not navy_ok(nation, p["nation"]) or not hs:
            continue
        if (c.get("match") or "any") == "all":
            if not want <= hs:
                continue
        elif not want & hs:
            continue
        if c.get("straits") and p["strait"] not in c["straits"]:
            continue
        if c.get("toward") and sea(p.get("waters_to")) != c["toward"]:
            continue
        out.append(p)
    return sorted(out, key=lambda p: (p["date"], p["sighting_id"]))


def passage_evidence(p: dict) -> dict:
    return {"kind": "passage", "date": p["date"], "strait": p["strait"], "strait_jp": p.get("strait_jp"),
            "waters_from": p.get("waters_from"), "waters_to": p.get("waters_to"), "hulls": p.get("hulls"),
            "units": p.get("units"), "release_id": p["release_id"], "url": p["url"]}


def judge_transit(item: dict, passages: list[dict], today: dt.date) -> dict:
    c = item["check"]
    f, t = D(c["from"]), D(c["to"])
    created = dt.datetime.fromisoformat(item["created"]).astimezone(JST).date()
    trig = set(item.get("trigger") or [])
    rows = [p for p in transit_matches(c, item["nation"], passages) if p["release_id"] not in trig]
    early = [p for p in rows if created <= D(p["date"]) < f]
    inside = [p for p in rows if f <= D(p["date"]) <= t]
    due = (t + dt.timedelta(days=GRACE_DAYS)).isoformat()
    if c["type"] == "transit":
        if early:
            return res("miss", "期間より前に条件に合う通過（外れ・時期）", [passage_evidence(early[0])], due)
        if inside:
            return res("hit", "期間内に条件に合う通過", [passage_evidence(p) for p in inside[:3]], due)
        if today > t + dt.timedelta(days=GRACE_DAYS):
            return res("miss", f"期間内に条件に合う通過なし（期限＋公表の猶予 {GRACE_DAYS} 日まで）", [], due)
        return res("open", "判定待ち", [], due)
    if inside:
        return res("miss", "期間内に条件に合う通過", [passage_evidence(p) for p in inside[:3]], due)
    if today > t + dt.timedelta(days=GRACE_DAYS):
        return res("hit", f"期間内に条件に合う通過なし（期限＋公表の猶予 {GRACE_DAYS} 日まで）", [], due)
    return res("open", "判定待ち", [], due)


def compare(op: str, x: float, value: float) -> bool:
    return x >= value if op.endswith(">=") else x <= value


def judge_sat(item: dict, sat: dict[str, list[dict]], today: dt.date) -> dict:
    c = item["check"]
    f, t = c["from"], c["to"]
    due = (D(t) + dt.timedelta(days=GRACE_DAYS)).isoformat()
    window = {s: [r for r in sat.get(s, []) if f <= r["date"] <= t] for s in c["sites"]}
    base = {}
    if c["op"].startswith("change"):
        for s in c["sites"]:
            b = [r for r in sat.get(s, []) if r["date"] == c["baseline_date"]]
            if not b:
                return res("void", f"基準の撮影日 {c['baseline_date']} に {s} の撮影がない", [], due)
            base[s] = b[0]
    have = [s for s in c["sites"] if window[s]]
    missing = [s for s in c["sites"] if not window[s]]
    over = D(today.isoformat()) > D(due)
    if not have:
        return res("void" if over else "open", "期間内に撮影がない（判定不能）" if over else "判定待ち（期間内の撮影なし）", [], due)
    if missing and not over:
        return res("open", f"判定待ち（撮影のない港：{' '.join(missing)}）", [], due)
    if not missing:
        at = max(window[s][0]["acquired_utc"] for s in c["sites"])  # the first time every site has a new scene
        pick = {s: [r for r in window[s] if r["acquired_utc"] <= at][-1] for s in c["sites"]}
        note = "全港の撮影がそろった最初の時点の数"
    else:
        pick = {s: window[s][-1] for s in have}
        note = f"期間内の各港の最新の撮影（撮影のない港：{' '.join(missing)}）"
    total = sum(r["warship_median"] for r in pick.values())
    ev = [dict(kind="sat", site=s, acquired_utc=r["acquired_utc"], date=r["date"], warships=r["warship_median"],
               p10=r["p10"], p90=r["p90"], mask_version=r["mask_version"], est2_version=r["est2_version"], url=r["file"])
          for s, r in pick.items()]
    if base:
        b = sum(base[s]["warship_median"] for s in pick)
        x = total - b
        ev += [dict(kind="sat_baseline", site=s, acquired_utc=r["acquired_utc"], date=r["date"],
                    warships=r["warship_median"], url=r["file"]) for s, r in base.items() if s in pick]
        txt = f"{note}：{total:g} 隻（基準 {b:g} 隻、変化 {x:+g}）"
    else:
        x = total
        txt = f"{note}：{total:g} 隻"
    ok = compare(c["op"], x, c["value"])
    return res("hit" if ok else "miss", f"{txt}、条件 {c['op']} {c['value']:g}", ev, due, value=x)


def res(status: str, reason: str, evidence: list, due: str, **kw) -> dict:
    return {"status": status, "reason": reason, "evidence": evidence, "due": due, **kw}


def judge(item: dict, data: dict, today: dt.date) -> dict:
    if item["check"]["type"] == "sat_count":
        return judge_sat(item, data["sat"], today)
    return judge_transit(item, data["passages"], today)


# ------------------------------------------------------------------ run
def load_items(folder: Path | None = None, straits: set[str] | None = None, sites: set[str] | None = None):
    """(valid items, [{file, errors}])."""
    folder = folder or ITEMS
    straits = straits if straits is not None else strait_keys()
    sites = sites if sites is not None else set(site_keys())
    good, bad = [], []
    for p in sorted(folder.glob("*.json")) if folder.exists() else []:
        try:
            item = json.loads(p.read_text(encoding="utf-8"))
        except ValueError as e:
            bad.append({"file": p.name, "errors": [f"JSON: {e}"]})
            continue
        e = validate(item, straits, sites, p.stem)
        (bad.append({"file": p.name, "errors": e}) if e else good.append(item))
    ids = collections.Counter(i["id"] for i in good)
    for i in [i for i in good if ids[i["id"]] > 1]:
        bad.append({"file": f"{i['id']}.json", "errors": ["duplicate id"]})
    good = [i for i in good if ids[i["id"]] == 1]
    known = {i["id"] for i in good}
    for i in list(good):
        if i.get("supersedes") and i["supersedes"] not in known:
            bad.append({"file": f"{i['id']}.json", "errors": [f"supersedes {i['supersedes']!r}: no such estimate"]})
            good.remove(i)
    return good, bad


def score_all(items: list[dict], data: dict, today: dt.date) -> list[dict]:
    from estimates import history
    by = {i["supersedes"]: i["id"] for i in items if i.get("supersedes")}
    out = []
    for i in sorted(items, key=lambda i: (i["created"], i["id"]), reverse=True):
        r = judge(i, data, today)
        if i["id"] in by:
            r = dict(r, status="superseded", superseded_by=by[i["id"]], judged=r["status"])
        out.append(dict(i, result=r, auto=history.for_item(i, data, today)))
    return out


def summary(scored: list[dict]) -> dict:
    def rate(rows):
        n = collections.Counter(r["result"]["status"] for r in rows)
        done = n["hit"] + n["miss"]
        return {**{s: n[s] for s in STATUSES}, "judged": done, "hit_rate": round(n["hit"] / done, 3) if done else None}
    return {"all": rate(scored),
            "by_nation": {k: rate([r for r in scored if r["nation"] == k]) for k in NATIONS},
            "by_type": {k: rate([r for r in scored if r["check"]["type"] == k]) for k in ("transit", "no_transit", "sat_count")},
            "by_confidence": {k: rate([r for r in scored if r["confidence"] == k]) for k in CONFIDENCE},
            "rule": "hit_rate = hit / (hit + miss)。void（判定不能）・open（判定待ち）・superseded（置き換え）は分母に入れない"}


def load_data() -> dict:
    from estimates import history
    sites = site_keys()
    return {"passages": read_passages(), "sat": read_sat(sites), **history.load_sources()}


def run(today: dt.date | None = None, out: Path = OUT) -> int:
    today = today or dt.datetime.now(JST).date()
    items, bad = load_items()
    for b in bad:
        print(f"::warning title=estimates::{b['file']} skipped: {'; '.join(b['errors'])[:600]}")
    data = load_data()
    from estimates import history
    scored = score_all(items, data, today)
    tracks = history.tracks(data, today, scored)
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out.mkdir(parents=True, exist_ok=True)
    write(out / "estimates.json", {"generated_utc": now, "today_jst": today.isoformat(), "items": scored})
    write(out / "summary.json", {"generated_utc": now, "today_jst": today.isoformat(), **summary(scored)})
    write(out / "tracks.json", {"generated_utc": now, "today_jst": today.isoformat(), **tracks})
    status = {"generated_utc": now, "today_jst": today.isoformat(), "items": len(items),
              "by_status": dict(collections.Counter(r["result"]["status"] for r in scored)),
              "invalid": bad, "tracks": len(tracks["groups"]),
              "data": {"passages_last_date": max((p["date"] for p in data["passages"]), default=None),
                       "sat_last_scene": max((r["acquired_utc"] for v in data["sat"].values() for r in v), default=None)}}
    write(out / "status.json", status, indent=1)
    print(json.dumps({k: status[k] for k in ("items", "by_status", "tracks")}, ensure_ascii=False))
    return 0


def write(path: Path, obj, indent=None) -> None:
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=indent, separators=None if indent else (",", ":")) + "\n",
                    encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--today", type=D, default=None, help="JST date to judge at (default: now)")
    sub.add_parser("check")
    a = ap.parse_args(argv)
    if a.cmd == "check":
        items, bad = load_items()
        for b in bad:
            print(f"::error title=estimates::{b['file']}: {'; '.join(b['errors'])}")
        print(f"estimates/items: {len(items)} valid, {len(bad)} invalid")
        return 1 if bad else 0
    return run(a.today)


if __name__ == "__main__":
    sys.exit(main())
