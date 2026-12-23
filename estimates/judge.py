"""Estimates of PLAN / Russian Navy movements and their automatic scoring.

A person (Claude) writes one estimate per file, estimates/items/<id>.json, after a new 統幕 transit release
("this ship will come back through X by Y", "the warship count at port Z will rise"). Every run rebuilds all
results from the public data (idempotent) and writes docs/data/estimates/ for the site:

  estimates.json   every estimate with its result, evidence and the automatic history of its ships
  summary.json     hit rate (hit / (hit + miss); void is not counted), by nation and check type
  tracks.json      ship groups with a passage in the last TRACK_DAYS days, with the same history (estimates/history.py)
  meta.json        definitions and scoring rules
  weekly.json      the newest weekly assessment of all groups (estimates/weekly, estimates/v2.py)
  status.json      run time, counts, items skipped as invalid

Check types (item["check"]):
  transit     {type, hulls, match: any|all, straits?, toward, from, to}  (from on or after the day it was written)
              hit: a passage in [from, to] matches; miss: none by to + GRACE_DAYS, or a match came before from
              (外れ（時期）). Only releases published on or after the day the estimate was written count, and the
              absence of a passage is scored only once the newest stored release reaches to + GRACE_DAYS.
              A course of action of the second shape (estimates/v2.py) is scored by the releases alone: no matching
              release by to + GRACE_DAYS is a miss.
  no_transit  same fields; hit: no match in [from, to] by to + GRACE_DAYS; miss: a match in [from, to].
  sat_count   {type, sites, op: >=|<=|change>=|change<=, value, baseline_days?, from, to}
              per port the median warship count (est-2) of every scene in [from, to], scored once each port has a
              scene on or after to; summed over the ports (absolute: void when a port has none). change: against
              the median of the baseline_days (default 30) before the estimate; void when the new count lies in the
              baseline's own spread (p10..p90).

A result that is hit, miss or void is kept in ledger.json and not recomputed (審査 #237-7).

The second shape (an item with schema: 2, estimates/v2.py) holds 2 to 4 courses of action, each with a probability p and,
where one can be written, a check of the types above. Each is judged on its own and kept in the ledger as <id>#<key>;
summary.json gives their scores under v2 ((p - o)^2, o = 1 for hit and 0 for miss) and the keys of the first shape count
the first shape's items only. The first shape is refused for estimates written on or after v2.V2_FROM.

  python -m estimates.judge run [--today YYYY-MM-DD]   rebuild docs/data/estimates (invalid items skipped with a warning)
  python -m estimates.judge check [--base REF]         validate estimates/items (exit 1 on an error; CI): with --base,
                                                       items on REF must be unchanged and created must not be after
                                                       the commit that added the file
"""
from __future__ import annotations

import argparse
import collections
import csv
import datetime as dt
import hashlib
import json
import re
import statistics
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
GRACE_DAYS = 10         # 統幕 publishes a passage late: about 5% of releases since 2020 by 4+ days, 6-9 days at New Year
SAT_STALL_DAYS = 30     # a port's scenes stopped: void this long after the due date
BASELINE_DAYS = 30      # sat_count change: the scenes of these days before the estimate
MIN_BASELINE = 3        # scenes a port needs in that baseline
STATUSES = ("open", "hit", "miss", "void", "superseded")
NATIONS = ("CN", "RU", "CNRU")
CONFIDENCE = ("高", "中", "低")
BASINS = ("東シナ海", "太平洋", "日本海", "オホーツク海")
OPS = (">=", "<=", "change>=", "change<=")
ID_RX = re.compile(r"^\d{4}-\d{2}-\d{2}-[a-z0-9][a-z0-9-]*$")
RELEASE_RX = re.compile(r"^\d{4}/p\d{8}[\w-]*$")
REQUIRED = ("id", "created", "trigger", "nation", "hulls", "title", "estimate", "basis", "confidence", "check")
OPTIONAL = ("supersedes", "activity_summary", "news")
SETTLED = ("hit", "miss", "void")
D = dt.date.fromisoformat


def _by_order(p: dict) -> tuple:
    """Day, then the order the releases tell the passages in (jso.build.by_order)."""
    from jso import build
    return build.by_order(p)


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
def created_day(item) -> dt.date | None:
    try:
        return dt.datetime.fromisoformat(item.get("created") or "").astimezone(JST).date()
    except (TypeError, ValueError):
        return None


def _date(v) -> dt.date | None:
    try:
        return D(v) if isinstance(v, str) else None
    except ValueError:
        return None


def validate(item, straits: set[str], sites: set[str], name: str | None = None) -> list[str]:
    """Problems of one item (empty when it is valid). name is the file stem, which must equal the id. An item with a
    schema field is the second shape (estimates/v2.py); the first shape is refused from v2.V2_FROM on."""
    from estimates import v2
    if not isinstance(item, dict):
        return ["not a JSON object"]
    if "schema" in item:
        return v2.validate(item, straits, sites, name)
    err = [f"missing {k}" for k in REQUIRED if k not in item or item[k] in (None, "", [])]
    err += [f"unknown field {k}" for k in item if k not in REQUIRED + OPTIONAL]
    err += common_errors(item, name, ("title", "estimate", "activity_summary"))
    cd = created_day(item)
    if cd and cd.isoformat() >= v2.V2_FROM:
        err.append(f"written on or after {v2.V2_FROM}: use schema 2 (estimates/v2.py)")
    if isinstance(item.get("check"), dict):
        err += [f"check: {e}" for e in validate_check(item["check"], straits, sites)]
        f = _date(item["check"].get("from"))
        if f and cd and f < cd:
            err.append(f"check: from {f} is before the created date {cd} (an estimate looks forward)")
    elif "check" in item:
        err.append("check: an object")
    return err


def common_errors(item: dict, name: str | None, text_keys: tuple[str, ...]) -> list[str]:
    """The checks both shapes share: id, created, trigger, nation, hulls, the text fields, basis, news, confidence and
    supersedes."""
    err = []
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
    for k in text_keys:
        if k in item and not isinstance(item[k], str):
            err.append(f"{k}: text")
    b = item.get("basis")
    if b is not None and (not isinstance(b, list) or not all(
            isinstance(x, dict) and isinstance(x.get("text"), str) and str(x.get("url", "")).startswith(("http://", "https://"))
            for x in b)):
        err.append("basis: a list of {text, url} (url of the original source)")
    for k in ("basis", "news"):
        for x in item.get(k) or []:
            if isinstance(x, dict) and "kind" in x:
                if x["kind"] not in REPORT_KINDS:
                    err.append(f"{k}: kind is return or sighting")
                elif not _date(x.get("date")):
                    err.append(f"{k}: a {x['kind']} report needs its date (YYYY-MM-DD)")
                elif x["kind"] == "sighting" and not x.get("place"):
                    err.append(f"{k}: a sighting report needs its place")
    n = item.get("news")
    if n is not None and (not isinstance(n, list) or not all(
            isinstance(x, dict) and isinstance(x.get("title"), str) and str(x.get("url", "")).startswith(("http://", "https://"))
            and _date(x.get("date")) for x in n)):
        err.append("news: a list of {title, source, date (YYYY-MM-DD), url}")
    if "confidence" in item and item["confidence"] not in CONFIDENCE:
        err.append(f"confidence: one of {CONFIDENCE}")
    s = item.get("supersedes")
    ids = s if isinstance(s, list) else [s]
    if s is not None and not (ids and all(isinstance(x, str) and ID_RX.match(x) and x != i for x in ids)
                              and len(set(ids)) == len(ids)):
        err.append("supersedes: the id of an earlier estimate, or a list of them (each once)")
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
        if c.get("toward") not in BASINS:
            err.append(f"toward: one of {BASINS} (required)")
    elif typ == "sat_count":
        allowed = {"type", "sites", "op", "value", "baseline_days", "from", "to"}
        ss = c.get("sites")
        if not isinstance(ss, list) or not ss:
            err.append("sites: a non-empty list of port keys")
        else:
            err += [f"unknown site {x!r}" for x in ss if x not in sites]
        if c.get("op") not in OPS:
            err.append(f"op: one of {OPS}")
        if not isinstance(c.get("value"), (int, float)) or isinstance(c.get("value"), bool):
            err.append("value: a number")
        b = c.get("baseline_days", BASELINE_DAYS)
        if not isinstance(b, int) or isinstance(b, bool) or not 7 <= b <= 90:
            err.append("baseline_days: whole days, 7 to 90 (the period before the estimate the change is counted from)")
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


UNIT_RX = re.compile(r"([^/]+?)\(([0-9A-Za-z]+)\)")


def class_navies(passages: list[dict]) -> dict[str, set[str]]:
    """{class name: navies} from the single-navy rows (a joint CN-RU row names both navies' ships)."""
    out = collections.defaultdict(set)
    for p in passages:
        if p["nation"] in ("CN", "RU"):
            for cls, _ in UNIT_RX.findall(p.get("units") or ""):
                out[cls.strip()].add(p["nation"])
    return out


def row_hulls(p: dict, nation: str, classes: dict[str, set[str]] | None = None) -> set[str]:
    """Hull numbers of the row that belong to the navy (審査 #237-10). In a joint CN-RU row a hull number counts only
    when its class is known as that navy's (CN and RU numbers overlap, e.g. 548)."""
    hs = set((p.get("hulls") or "").split())
    if not navy_ok(nation, p["nation"]):
        return set()
    if p["nation"] != "CNRU" or nation == "CNRU" or classes is None:
        return hs
    return {h for cls, h in UNIT_RX.findall(p.get("units") or "") if h in hs and nation in classes.get(cls.strip(), set())}


def transit_matches(c: dict, nation: str, passages: list[dict], classes=None) -> list[dict]:
    want = set(c["hulls"])
    classes = classes if classes is not None else class_navies(passages)
    out = []
    for p in passages:
        hs = row_hulls(p, nation, classes)
        if not hs:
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
    return sorted(out, key=_by_order)


def passage_evidence(p: dict) -> dict:
    return {"kind": "passage", "date": p["date"], "strait": p["strait"], "strait_jp": p.get("strait_jp"),
            "waters_from": p.get("waters_from"), "waters_to": p.get("waters_to"), "hulls": p.get("hulls"),
            "units": p.get("units"), "release_id": p["release_id"], "url": p["url"]}


def home_rank(nation: str, basin: str | None):
    from jso import build
    return build.RANK.get(nation, {}).get(sea(basin))


def judge_transit(item: dict, data: dict, today: dt.date, registered: dt.date | None = None) -> dict:
    """See the module docstring. registered: the day the estimate was first seen on main (the scores start there)."""
    from estimates import history
    c = item["check"]
    f, t = D(c["from"]), D(c["to"])
    start = registered or created_day(item)
    due = t + dt.timedelta(days=GRACE_DAYS)
    if f <= start:
        return res("void", f"期間の始まり {f} が、見積もりが登録された日 {start} の後でない（後から書いた見積もりは判定しない）",
                   [], due.isoformat())
    trig = set(item.get("trigger") or [])
    hulls, nation = set(c["hulls"]), item["nation"]
    fresh = lambda p: p["release_id"] not in trig and (p.get("pub_date") or p["date"]) > start.isoformat()
    rows = [p for p in transit_matches(c, nation, data["passages"], data.get("classes")) if fresh(p)]
    early = [p for p in rows if D(p["date"]) < f]
    inside = [p for p in rows if f <= D(p["date"]) <= t]
    late = [p for p in rows if D(p["date"]) > t]
    if item.get("by_release") and early:
        # second shape: a passage after the estimate but before its period happened outside what the course of action
        # says, so neither it nor its opposite is scored (the period starts a day or more after the registration)
        return res("void", "期間の前に条件に合う通過（期間の外。点数に入れない）", [passage_evidence(early[0])], due.isoformat())
    if c["type"] == "no_transit":
        last = data.get("jso_last_release")
        if inside:
            return res("miss", "期間内に条件に合う通過", [passage_evidence(p) for p in inside[:3]], due.isoformat())
        if today > due and last and last >= due.isoformat():
            return res("hit", f"期間内に条件に合う通過なし（期限＋公表の猶予 {GRACE_DAYS} 日まで、最新の公表 {last}）", [],
                       due.isoformat())
        return res("open", f"判定待ち（期限＋猶予 {due}、統幕の最新の公表 {last or 'なし'}）", [], due.isoformat())
    if early:
        return res("miss", "期間より前に条件に合う通過（外れ・時期）", [passage_evidence(early[0])], due.isoformat())
    if inside:
        return res("hit", "期間内に条件に合う通過", [passage_evidence(p) for p in inside[:3]], due.isoformat())
    if late:
        return res("miss", "期限の後に条件に合う通過（期限まで外にいた）", [passage_evidence(late[0])], due.isoformat())
    if item.get("by_release"):
        # a course of action of the second shape says that a release will come: it is scored by the releases alone,
        # the mirror of no_transit, so that a likely course that did not happen counts in the Brier score
        last = data.get("jso_last_release")
        if today > due and last and last >= due.isoformat():
            return res("miss", f"期限＋公表の猶予 {GRACE_DAYS} 日までに条件に合う公表なし（最新の公表 {last}）", [], due.isoformat())
        return res("open", f"判定待ち（期限＋猶予 {due}、統幕の最新の公表 {last or 'なし'}）", [], due.isoformat())
    matched = {p["sighting_id"] for p in rows}
    goal = home_rank(nation, c["toward"])
    classes = data.get("classes") or class_navies(data["passages"])

    def home_way(p):  # went home another way: the ships asked for (match) reached the toward side or nearer home
        hs = row_hulls(p, nation, classes)
        ok = hulls <= hs if (c.get("match") or "any") == "all" else bool(hulls & hs)
        rk = home_rank(p["nation"] if p["nation"] != "CNRU" else nation, p.get("waters_to"))
        return ok and history.leg(p) == -1 and rk is not None and goal is not None and rk <= goal
    other = [p for p in data["passages"] if fresh(p) and p["sighting_id"] not in matched and D(p["date"]) > start
             and home_way(p)]
    if other:
        p = min(other, key=lambda p: p["date"])
        return res("miss", "条件と別の経路で戻った通過が公表された", [passage_evidence(p)], due.isoformat())
    done, cur = history.deployments(hulls, nation, data, today)
    for d in done:
        r = d["ret"]
        when = r.get("before") or r.get("date")
        if r["method"] == "reported" and when >= due.isoformat():
            continue  # a return reported after the due date says nothing of the period
        if r["method"] in ("inferred-by-next-out", "reported") and when > start.isoformat():
            how = (f"{r['after']}〜{r['before']} に戻った（次の出航の公表から）" if r["method"] == "inferred-by-next-out"
                   else f"{r['date']} に戻ったとの報告")
            return res("void", f"帰路の公表なし：{how}", [{"kind": "return", **r}], due.isoformat())
    if cur and cur["status"] == "far-deployment" and cur["last_seen"]["date"] > t.isoformat() and today > due:
        return res("miss", f"期限の後も日本の外で確認（{cur['last_seen']['date']} {cur['last_seen'].get('place') or ''}）",
                   [{"kind": "far", **cur["last_seen"]}], due.isoformat())
    if cur and cur["status"] == "unlocated" and today > due:
        return res("void", f"所在不明：公表なし {cur['days_without_report']} 日（上限 {cur['limit_days']} 日）", [],
                   due.isoformat())
    state = {"out": "展開中", "far-deployment": "遠方展開中", "unlocated": "所在不明"}.get(cur["status"]) if cur else None
    return res("open", f"判定待ち（期限＋猶予 {due}" + (f"、{state}" if state else "") + "）", [], due.isoformat())


def compare(op: str, x: float, value: float) -> bool:
    return x >= value if op.endswith(">=") else x <= value


def spread(values: list[float]) -> tuple[float, float]:
    """p10 and p90 of a baseline's scene counts."""
    if len(values) < 2:
        return values[0], values[0]
    q = statistics.quantiles(values, n=10, method="inclusive")
    return q[0], q[-1]


def judge_sat(item: dict, sat: dict[str, list[dict]], today: dt.date, registered: dt.date | None = None) -> dict:
    c = item["check"]
    start = registered or created_day(item)
    due = (D(c["to"]) + dt.timedelta(days=GRACE_DAYS)).isoformat()
    if D(c["from"]) <= start:
        return res("void", f"期間の始まり {c['from']} が、見積もりが登録された日 {start} の後でない（後から書いた見積もりは判定しない）",
                   [], due)
    f, t = c["from"], c["to"]
    sites = c["sites"]
    behind = [s for s in sites if not sat.get(s) or sat[s][-1]["date"] < t]
    if behind:  # the period is not over in the data (or the collection stopped): wait (審査 #237-4)
        last = {s: (sat[s][-1]["date"] if sat.get(s) else None) for s in behind}
        txt = "、".join(f"{s} 最新 {d or 'なし'}" for s, d in last.items())
        if today > D(due) + dt.timedelta(days=SAT_STALL_DAYS):
            return res("void", f"期限から {SAT_STALL_DAYS} 日を過ぎても期間の終わり以降の撮影が無い港がある（{txt}）。判定不能", [], due)
        return res("open", f"判定待ち（期間の終わり以降の撮影が無い港：{txt}）", [], due)
    window = {s: [r for r in sat[s] if f <= r["date"] <= t] for s in sites}
    now = {s: statistics.median(r["warship_median"] for r in v) for s, v in window.items() if v}
    missing = [s for s in sites if s not in now]
    ev = [dict(kind="sat", site=s, scenes=len(window[s]), first=window[s][0]["acquired_utc"], last=window[s][-1]["acquired_utc"],
               counts=[r["warship_median"] for r in window[s]], median=now[s], mask_version=window[s][0]["mask_version"],
               est2_version=window[s][0]["est2_version"], url=window[s][0]["file"]) for s in sites if s in now]
    if not c["op"].startswith("change"):
        if missing:
            return res("void", f"期間内に撮影の無い港がある（{' '.join(missing)}）。判定不能", ev, due)
        total = sum(now.values())
        ok = compare(c["op"], total, c["value"])
        return res("hit" if ok else "miss", f"期間内の撮影の中央値の合計 {total:g} 隻、条件 {op_text(c['op'], c['value'])}", ev, due,
                   value=total)
    days = c.get("baseline_days", BASELINE_DAYS)
    cd = created_day(item)
    b0 = (cd - dt.timedelta(days=days)).isoformat()
    base = {s: [r["warship_median"] for r in sat.get(s, []) if b0 <= r["date"] < cd.isoformat()] for s in sites}
    used = [s for s in sites if s in now and len(base[s]) >= MIN_BASELINE]
    left = [s for s in sites if s not in used]
    if not used:
        return res("void", f"期間内の撮影と、見積もり前 {days} 日の撮影 {MIN_BASELINE} 枚以上がそろう港が無い。判定不能", ev, due)
    bmed = sum(statistics.median(base[s]) for s in used)
    lo = sum(spread(base[s])[0] for s in used)
    hi = sum(spread(base[s])[1] for s in used)
    x = sum(now[s] for s in used) - bmed
    ev += [dict(kind="sat_baseline", site=s, scenes=len(base[s]), since=b0, until=cd.isoformat(), counts=base[s],
                median=statistics.median(base[s]), p10=spread(base[s])[0], p90=spread(base[s])[1]) for s in used]
    note = f"（使った港 {' '.join(used)}" + (f"、撮影がそろわず外した港 {' '.join(left)}）" if left else "）")
    txt = (f"期間内の中央値 {sum(now[s] for s in used):g} 隻、見積もり前 {days} 日の中央値 {bmed:g} 隻"
           f"（揺れ p10〜p90 {lo:g}〜{hi:g}）、変化 {x:+g}{note}")
    if lo <= sum(now[s] for s in used) <= hi:
        return res("void", f"{txt}：基準の揺れの幅の内で、変化と言えない。判定不能", ev, due, value=x)
    ok = compare(c["op"], x, c["value"])
    return res("hit" if ok else "miss", f"{txt}、条件 {op_text(c['op'], c['value'])}", ev, due, value=x)


def op_text(op: str, value: float) -> str:
    """The condition of a satellite check in words for the reason shown on the site (">= 5" -> "5 隻以上")."""
    if op == ">=":
        return f"{value:g} 隻以上"
    if op == "<=":
        return f"{value:g} 隻以下"
    if op == "change>=":
        return f"{value:g} 隻以上の増え" if value >= 0 else f"減りが {-value:g} 隻以内"
    if op == "change<=":
        return f"{-value:g} 隻以上の減り" if value <= 0 else f"増えが {value:g} 隻以内"
    return f"{op} {value:g}"


def res(status: str, reason: str, evidence: list, due: str, **kw) -> dict:
    return {"status": status, "reason": reason, "evidence": evidence, "due": due, **kw}


def judge(item: dict, data: dict, today: dt.date, registered: dt.date | None = None) -> dict:
    if item["check"]["type"] == "sat_count":
        return judge_sat(item, data["sat"], today, registered)
    return judge_transit(item, data, today, registered)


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
        gone = [x for x in superseded_ids(i) if x not in known]
        if gone:
            bad.append({"file": f"{i['id']}.json", "errors": [f"supersedes {x!r}: no such estimate" for x in gone]})
            good.remove(i)
    return good, bad


REPORT_KINDS = ("return", "sighting")


def superseded_ids(item: dict) -> list[str]:
    """The estimates an item replaces: supersedes is one id or a list of ids (one item for a group of ships can take
    the place of several)."""
    s = item.get("supersedes")
    return [] if not s else list(s) if isinstance(s, list) else [s]


def item_evidence(items: list[dict]) -> list[dict]:
    """Reports written into the estimates: basis or news entries with kind return (the ships came home: an official
    announcement or news) or sighting (seen outside Japan's waters: a port call, another country's ministry, news)."""
    out = []
    for i in items:
        for e in (i.get("basis") or []) + (i.get("news") or []):
            if e.get("kind") in REPORT_KINDS:
                out.append({"item": i["id"], "nation": i["nation"], "hulls": e.get("hulls") or i["hulls"], "kind": e["kind"],
                            "date": e["date"], "place": e.get("place"), "url": e["url"], "text": e.get("text") or e.get("title")})
    return out


def item_hash(item: dict) -> str:
    return hashlib.sha256(json.dumps(item, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]


def score_all(items: list[dict], data: dict, today: dt.date, ledger: dict | None = None, now: str | None = None):
    """(scored items, ledger, failed).

    ledger[id] = {registered_utc, item_sha, result?}. registered_utc is when a run first saw the estimate (on main); the
    scores start there, not at the created time a writer can set (審査 #237 再). A result that is hit, miss or void is
    kept in result and used as it is (審査 #237-7). An item that fails is left out and reported (審査 #237-9)."""
    from estimates import history, v2
    ledger = {k: dict(v) for k, v in (ledger or {}).items()}
    now = now or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    data.setdefault("classes", class_navies(data.get("passages") or []))
    all_ev = item_evidence(items)
    data["evidence"] = all_ev   # the history shows every report
    for i in items:
        entry = ledger.setdefault(i["id"], {"registered_utc": now, "item_sha": item_hash(i)})
        if v2.is_v2(i):   # every course of action with a check has its own entry, registered with its item
            for c in i.get("coas") or []:
                if isinstance(c, dict) and isinstance(c.get("check"), dict):
                    ledger.setdefault(f"{i['id']}#{c.get('key')}", {"registered_utc": entry["registered_utc"],
                                                                    "item_sha": entry.get("item_sha")})
    reg_day = {k: dt.datetime.fromisoformat(v["registered_utc"].replace("Z", "+00:00")).astimezone(JST).date()
               for k, v in ledger.items() if v.get("registered_utc")}
    by = {old: i["id"] for i in items for old in superseded_ids(i)}

    def settle(unit: dict, sha: str, reg: dt.date) -> dict:
        """The result of one check (an item of the first shape, or one course of action): the ledger's when it is
        fixed, else judged now and fixed when it is hit, miss or void."""
        entry = ledger[unit["id"]]
        if entry.get("result"):
            r = dict(entry["result"])
            if entry.get("item_sha") != sha:
                r["item_changed"] = True
            return r
        # reports only from estimates registered before this one's due date (審査 #237 再々-4)
        due = D(unit["check"]["to"]) + dt.timedelta(days=GRACE_DAYS)
        ev = [e for e in all_ev if reg_day.get(e["item"], today) < due]
        r = judge(unit, dict(data, evidence=ev), today, reg)
        mine = [e for e in ev if navy_ok(unit["nation"], e["nation"]) and set(e["hulls"]) & set(unit["hulls"])]
        if mine:
            r["reports_used"] = [{k: e.get(k) for k in ("item", "kind", "date", "place", "url")} for e in mine]
        if r["status"] in SETTLED:
            r["settled_utc"] = now
            entry["result"] = r
        return r

    def replaced(r: dict, i: dict) -> dict:
        return dict(r, status="superseded", superseded_by=by[i["id"]], judged=r["status"]) if i["id"] in by else r

    out, failed = [], []
    for i in sorted(items, key=lambda i: (i["created"], i["id"]), reverse=True):
        try:
            entry = ledger[i["id"]]
            reg = reg_day[i["id"]]
            if v2.is_v2(i):
                sha = item_hash(i)
                got = {k: replaced(settle(u, sha, reg), i) for k, u in v2.coa_items(i)}
                view = dict(i, **v2.legacy(i))
                view["coas"] = [dict(c, result=got.get(c["key"]), word=v2.word(c["p"])["word"],
                                     band=[v2.word(c["p"])["lo"], v2.word(c["p"])["hi"]]) for c in i["coas"]]
                r = got[v2.likely(i)["key"]]
            else:
                view = i
                r = replaced(settle(i, item_hash(i), reg), i)
        except Exception as e:  # noqa: BLE001 - one estimate never stops the rest
            failed.append({"id": i["id"], "step": "judge", "error": f"{type(e).__name__}: {str(e)[:300]}"})
            continue
        try:
            auto = history.for_item(view, data, today)
        except Exception as e:  # noqa: BLE001
            failed.append({"id": i["id"], "step": "history", "error": f"{type(e).__name__}: {str(e)[:300]}"})
            auto = None
        info = (auto or {}).get("last_info_date") or entry["registered_utc"][:10]
        out.append(dict(view, registered_utc=entry["registered_utc"], last_info_date=info,
                        long_deployment=history.long_deployment(info, (auto or {}).get("open_leg"), today),
                        result=r, auto=auto))
    return out, ledger, failed


def summary(scored: list[dict]) -> dict:
    """The hit rate of the first shape's items (the keys are as they were) and, under v2, the scores of the second
    shape's (estimates/v2.py: brier)."""
    from estimates import v2

    def rate(rows):
        n = collections.Counter(r["result"]["status"] for r in rows)
        done = n["hit"] + n["miss"]
        return {**{s: n[s] for s in STATUSES}, "judged": done, "hit_rate": round(n["hit"] / done, 3) if done else None}
    first = [r for r in scored if not v2.is_v2(r)]
    return {"all": rate(first),
            "by_nation": {k: rate([r for r in first if r["nation"] == k]) for k in NATIONS},
            "by_type": {k: rate([r for r in first if r["check"]["type"] == k]) for k in ("transit", "no_transit", "sat_count")},
            "by_confidence": {k: rate([r for r in first if r["confidence"] == k]) for k in CONFIDENCE},
            "rule": "hit_rate = hit / (hit + miss)。void（判定不能）・open（判定待ち）・superseded（置き換え）は分母に入れない",
            "v2": v2.brier(scored)}


def load_data() -> dict:
    from estimates import history
    sites = site_keys()
    try:
        last = json.loads((JSO / "status.json").read_text(encoding="utf-8")).get("last_release")
    except (OSError, ValueError):
        last = None
    return {"passages": read_passages(), "sat": read_sat(sites), "jso_last_release": last, **history.load_sources()}


LEDGER_FIXES = ROOT / "estimates" / "ledger_fixes.json"


def load_ledger_fixes(path: Path = LEDGER_FIXES) -> list[dict]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))["fixes"]
    except (OSError, ValueError, KeyError):
        return []


def apply_ledger_fixes(ledger: dict, fixes: list[dict], passages: list[dict]) -> dict:
    """Replace, in a settled result's evidence, a passage later found wrong by the published passage of the same release
    and day (a hand fix the owner approved, estimates/ledger_fixes.json). Only the evidence changes: status, reason,
    registration and item_sha stay. Nothing happens when the replacement is not in the data; applied again, no change."""
    for f in fixes:
        r = (ledger.get(f["id"]) or {}).get("result")
        if not r:
            continue
        to = next((p for p in passages if p.get("release_id") == f["release_id"] and p.get("date") == f["date"]
                   and p.get("strait") == f["to_strait"]), None)
        hit = [e for e in r.get("evidence", []) if e.get("kind") == "passage" and e.get("release_id") == f["release_id"]
               and e.get("date") == f["date"] and e.get("strait") == f["from_strait"]]
        if not to or not hit:
            continue
        out, seen = [], set()
        for e in r["evidence"]:
            if e in hit:
                e = dict(e, **{k: to.get(k) for k in ("strait", "strait_jp", "waters_from", "waters_to")})
            key = (e.get("kind"), e.get("release_id"), e.get("date"), e.get("strait"), e.get("hulls"))
            if e.get("kind") == "passage" and key in seen:
                continue
            seen.add(key)
            out.append(e)
        r["evidence"] = out
        r.setdefault("corrections", []).append({"from_strait": f["from_strait"], "to_strait": f["to_strait"],
                                                "release_id": f["release_id"], "date": f["date"],
                                                "reason": f["reason"], "approved": f["approved"]})
    return ledger


def run(today: dt.date | None = None, out: Path = OUT, now: str | None = None) -> int:
    """now: the registration time for estimates first seen in this run (default: the clock)."""
    today = today or dt.datetime.now(JST).date()
    items, bad = load_items()
    for b in bad:
        print(f"::warning title=estimates::{b['file']} skipped: {'; '.join(b['errors'])[:600]}")
    data = load_data()
    from estimates import history
    lp = out / "ledger.json"
    if lp.exists():
        try:
            ledger = json.loads(lp.read_text(encoding="utf-8"))["entries"]
        except (OSError, ValueError, KeyError, TypeError) as e:  # never rebuild the fixed results from nothing
            print(f"::error title=estimates::ledger.json not readable ({type(e).__name__}); nothing written")
            return 1
    else:
        ledger = {}
    ledger = apply_ledger_fixes(ledger, load_ledger_fixes(), data["passages"])
    scored, ledger, failed = score_all(items, data, today, ledger, now)
    for f in failed:
        print(f"::warning title=estimates::{f['id']} ({f['step']}) failed: {f['error']}")
    try:
        tracks = history.tracks(data, today, scored)
    except Exception as e:  # noqa: BLE001
        failed.append({"id": None, "step": "tracks", "error": f"{type(e).__name__}: {str(e)[:300]}"})
        print(f"::warning title=estimates::tracks failed: {failed[-1]['error']}")
        tracks = {"groups": [], "error": failed[-1]["error"]}
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out.mkdir(parents=True, exist_ok=True)
    write(out / "estimates.json", {"generated_utc": now, "today_jst": today.isoformat(), "items": scored})
    write(out / "summary.json", {"generated_utc": now, "today_jst": today.isoformat(), **summary(scored)})
    write(out / "tracks.json", {"generated_utc": now, "today_jst": today.isoformat(), **tracks})
    write(lp, {"note": "見積もりごとに、registered_utc（毎日の実行が初めて読んだ時刻。判定はこの日から）、item_sha（その時の"
                       "見積もりの内容の要約）、result（判定が付いた hit・miss・void の結果と根拠。以後の実行はこれを使い、作り直さない）。"
                       "第 2 版（schema 2）の見積もりは、判定条件のある行動ごとに <id>#<行動の key> の項目を持つ",
               "entries": ledger}, indent=1)
    from estimates import v2
    week, week_bad = v2.load_weekly()
    for b in week_bad:
        print(f"::warning title=estimates::weekly/{b['file']} skipped: {'; '.join(b['errors'])[:600]}")
    write(out / "weekly.json", {"generated_utc": now, "item": week})
    status = {"generated_utc": now, "today_jst": today.isoformat(), "items": len(items),
              "v2_items": sum(1 for i in items if v2.is_v2(i)),
              "by_status": dict(collections.Counter(r["result"]["status"] for r in scored)),
              "invalid": bad, "failed": failed, "tracks": len(tracks["groups"]),
              "settled": sum(1 for v in ledger.values() if v.get("result")),
              "data": {"passages_last_date": max((p["date"] for p in data["passages"]), default=None),
                       "jso_last_release": data.get("jso_last_release"),
                       "sat_last_scene": max((r["acquired_utc"] for v in data["sat"].values() for r in v), default=None)}}
    write(out / "status.json", status, indent=1)
    print(json.dumps({k: status[k] for k in ("items", "by_status", "tracks")}, ensure_ascii=False))
    return 0


def write(path: Path, obj, indent=None) -> None:
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=indent, separators=None if indent else (",", ":")) + "\n",
                    encoding="utf-8")


def canonical(text: str):
    try:
        return json.dumps(json.loads(text), sort_keys=True, ensure_ascii=False)
    except ValueError:
        return text


def frozen_errors(base: dict[str, str], now: dict[str, str]) -> list[str]:
    """Items on the base (main) must stay as they are: a new estimate replaces one with supersedes (審査 #237-7)."""
    err = []
    for name, text in sorted(base.items()):
        if name not in now:
            err.append(f"{name}: main にある見積もりは消せない（置き換えは supersedes）")
        elif canonical(now[name]) != canonical(text):
            err.append(f"{name}: main にある見積もりは変えられない（置き換えは supersedes）")
    return err


def ledger_errors(base_text: str | None, now_text: str) -> list[str]:
    """The ledger of a change is main's as it is: only the daily run on main adds registrations and results, and
    nothing on main is removed or rewritten (審査 #237 再々-1). base_text None: main has no ledger yet."""
    try:
        base = json.loads(base_text).get("entries", {}) if base_text else {}
        now = json.loads(now_text).get("entries", {})
    except (ValueError, AttributeError):
        return ["ledger.json: not readable"]
    err = []
    for k, v in sorted(base.items()):
        if k not in now:
            err.append(f"ledger.json: {k} は main にあり、消せない")
        elif now[k] != v:
            err.append(f"ledger.json: {k} の登録・判定は main のものから変えられない")
    err += [f"ledger.json: {k} は main に無い（登録は main の毎日の実行だけが足す）" for k in sorted(set(now) - set(base))]
    return err


def soon_warnings(item: dict, today: dt.date) -> list[str]:
    """The daily run registers an estimate after the merge, and from must be after that day: warn when it is close."""
    f = _date((item.get("check") or {}).get("from"))
    if f and f < today + dt.timedelta(days=2):
        return [f"{item.get('id')}: from {f} is less than 2 days ahead; it is void if the run registers it on or after that day"]
    return []


def created_errors(item: dict, committed: str | None, now: dt.datetime | None = None) -> list[str]:
    """created must not be after the commit that added the file, nor in the future (審査 #237-1)."""
    try:
        c = dt.datetime.fromisoformat(item["created"])
    except (KeyError, TypeError, ValueError):
        return []
    err = []
    if c > (now or dt.datetime.now(dt.timezone.utc)) + dt.timedelta(minutes=10):
        err.append(f"created {item['created']} is in the future")
    if committed and c > dt.datetime.fromisoformat(committed.replace("Z", "+00:00")):
        err.append(f"created {item['created']} is after the commit that added the file ({committed})")
    return err


def _git(*args) -> str | None:
    import subprocess
    try:
        r = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=True)
        return r.stdout
    except (OSError, subprocess.CalledProcessError):
        return None


def ledger_fix_errors(base_text: str | None, now_fixes: list[dict], ledger: dict) -> list[str]:
    """Rows of ledger_fixes.json on main are not removed or changed; a new row names a settled result whose evidence has
    the passage it replaces, with a reason and the owner's approval. A new row is also shown as a warning, so the
    approval is read by a person before the merge (審査 #262)."""
    try:
        base = json.loads(base_text)["fixes"] if base_text else []
    except (ValueError, KeyError, TypeError):
        return ["ledger_fixes.json on the base: not readable"]
    err = [f"ledger_fixes.json: the row for {b.get('id')} on main was removed or changed" for b in base if b not in now_fixes]
    for f in now_fixes:
        if f in base:
            continue
        r = (ledger.get(f.get("id")) or {}).get("result")
        if not r:
            err.append(f"ledger_fixes.json: {f.get('id')} has no settled result")
        elif not (f.get("reason") and f.get("approved")):
            err.append(f"ledger_fixes.json: {f.get('id')} needs reason and approved")
        elif not any(e.get("release_id") == f.get("release_id") and e.get("date") == f.get("date")
                     and e.get("strait") == f.get("from_strait") for e in r.get("evidence", [])):
            err.append(f"ledger_fixes.json: {f.get('id')} has no {f.get('from_strait')} passage of {f.get('release_id')} in its evidence")
        else:
            print(f"::warning title=estimates::ledger_fixes.json adds a fix for {f.get('id')} ({f.get('approved')}): check the owner's approval before merging")
    return err


def check(base: str | None, commit: str | None = None) -> list[str]:
    items, bad = load_items()
    from estimates import v2
    err = [f"{b['file']}: {'; '.join(b['errors'])}" for b in bad]
    err += [f"weekly/{b['file']}: {'; '.join(b['errors'])}" for b in v2.load_weekly()[1]]
    rel = ITEMS.relative_to(ROOT).as_posix()
    on_base: dict[str, str] = {}
    if base:
        if _git("rev-parse", "--verify", "--quiet", f"{base}^{{commit}}") is None:
            return err + [f"--base {base}: no such commit (fetch it first)"]
        listing = _git("ls-tree", "--name-only", f"{base}:{rel}")
        if listing is None:  # the folder is not on the base yet (before the first estimate)
            print(f"::warning title=estimates::{base} has no {rel}; nothing merged to compare")
        lrel = (OUT / "ledger.json").relative_to(ROOT).as_posix()
        base_ledger = _git("show", f"{base}:{lrel}")
        try:
            now_ledger = (OUT / "ledger.json").read_text(encoding="utf-8")
        except OSError:
            now_ledger = '{"entries": {}}'
        err += ledger_errors(base_ledger, now_ledger)
        frel = LEDGER_FIXES.relative_to(ROOT).as_posix()
        try:
            err += ledger_fix_errors(_git("show", f"{base}:{frel}"), load_ledger_fixes(), json.loads(now_ledger).get("entries", {}))
        except ValueError:
            err.append("ledger.json: not readable")
        for name in (listing or "").split():
            if name.endswith(".json"):
                on_base[name] = _git("show", f"{base}:{rel}/{name}") or ""
        now = {p.name: p.read_text(encoding="utf-8") for p in ITEMS.glob("*.json")}
        err += frozen_errors(on_base, now)
    shallow = (_git("rev-parse", "--is-shallow-repository") or "").strip() == "true"
    for i in items:
        name = f"{i['id']}.json"
        if name in on_base:
            continue
        if shallow:  # CI checks out one commit: the commit under test (a PR's head) bounds the time the file was added
            committed = (_git("log", "-1", "--format=%cI", commit or "HEAD") or "").strip() or None
        else:
            committed = (_git("log", "--diff-filter=A", "--format=%cI", "-1", "--", f"{rel}/{name}") or "").strip() or None
        err += [f"{name}: {e}" for e in created_errors(i, committed)]
        for u in ([u for _, u in v2.coa_items(i)] if v2.is_v2(i) else [i]):
            for w in soon_warnings(u, dt.datetime.now(JST).date()):
                print(f"::warning title=estimates::{w}")
    return err


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--today", type=D, default=None, help="JST date to judge at (default: now)")
    k = sub.add_parser("check")
    k.add_argument("--base", default=None, help="git ref whose estimates must stay unchanged (origin/main in CI)")
    k.add_argument("--commit", default=None, help="in a shallow checkout, the commit whose time bounds created (a PR's head)")
    a = ap.parse_args(argv)
    if a.cmd == "check":
        err = check(a.base, a.commit)
        for e in err:
            print(f"::error title=estimates::{e}")
        print(f"estimates/items: {len(list(ITEMS.glob('*.json')))} files, {len(err)} error(s)")
        return 1 if err else 0
    return run(a.today)


if __name__ == "__main__":
    sys.exit(main())
