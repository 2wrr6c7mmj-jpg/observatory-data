"""The automatic record of a ship group, rebuilt on every run for each estimate and for tracks.json.

  history     the group's passages (newest first, HISTORY_DAYS days) with the round trip each belongs to, and the
              統幕 sightings that are not strait passages (flight operations, replenishment, positions)
  open_leg    the latest passage when it heads away from home and has no return yet: days out so far
  base_rates  past round trips like the latest outbound one (same navy, strait and destination, same make-up):
              days to the return (n, median, quartiles, range), return straits, the same season, examples,
              and the earlier deployments of the same hull numbers
  context     exercises, drills and political events within +-CONTEXT_DAYS days (jso context.csv, exercises/)
  news        media-reported transits of the same hulls or the same navy within +-NEWS_DAYS days
              (docs/data/transits); the news field of an item keeps what its writer read
  season      passages of the navy through that strait by month over the last 5 full years

Sources: docs/data/jso (passages.json, round_trips.csv, context.csv), jso/source (the sightings, through
jso.update.working_db), docs/data/exercises (events/*.json, board.json), docs/data/transits/events.json.
"""
from __future__ import annotations

import collections
import csv
import datetime as dt
import json
import math
import statistics
import sqlite3
import sys
import tempfile
from pathlib import Path

from estimates.judge import D, JSO, PUBLIC, ROOT, class_navies, navy_ok, row_hulls, sea

HISTORY_DAYS = 180
TRACK_DAYS = 60
CONTEXT_DAYS = 14
NEWS_DAYS = 3
SEASON_YEARS = 5
UNLOCATED_MIN = 120     # days out without any report before a deployment is called 所在不明
UNLOCATED_LONG = 365    # the same with a replenishment ship along or a far-deployment report
LONG_DAYS = 30          # no 統幕 report for this long: the screen's 長期展開 section
MIN_EXAMPLES = 3
EXERCISES = ROOT / "docs" / "data" / "exercises"
TRANSITS = ROOT / "docs" / "data" / "transits" / "events.json"


# ------------------------------------------------------------------ sources
def _by_order(p: dict) -> tuple:
    """Day, then the order the releases tell the passages in (jso.build.by_order)."""
    from jso import build
    return build.by_order(p)


def load_sources() -> dict:
    return {"round_trips": read_csv(JSO / "round_trips.csv"), "context": read_csv(JSO / "context.csv"),
            "exercises": read_exercises(), "news": read_transits(), "sightings": read_sightings()}


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def read_exercises() -> list[dict]:
    """Exercise events (docs/data/exercises/events/<year>.json; board.json adds the coming month)."""
    out, seen = [], set()
    files = sorted((EXERCISES / "events").glob("[0-9]*.json")) if (EXERCISES / "events").exists() else []
    for p in files:
        for e in json.loads(p.read_text(encoding="utf-8")).get("events", []):
            if e.get("start") and e.get("id") not in seen:
                seen.add(e.get("id"))
                out.append(dict(name=e.get("titleJa") or e.get("name"), countries=e.get("countries") or [],
                                start=e["start"], end=e.get("end") or e["start"], region=e.get("regionName") or e.get("region"),
                                url=next((s.get("url") for s in e.get("sources") or [] if s.get("url")), None),
                                confidence=e.get("confidence"), source="exercises"))
    board = EXERCISES / "board.json"
    if board.exists():
        for e in json.loads(board.read_text(encoding="utf-8")).get("items", []):
            if e.get("kind") == "event" and e.get("start") and e.get("id") not in seen:
                seen.add(e.get("id"))
                out.append(dict(name=e.get("name"), countries=e.get("countries") or [], start=e["start"],
                                end=e.get("end") or e["start"], region=e.get("region"),
                                url=next((s.get("url") for s in e.get("sources") or [] if s.get("url")), None),
                                confidence=e.get("confidence"), source="exercises-board"))
    return out


def read_transits() -> list[dict]:
    if not TRANSITS.exists():
        return []
    d = json.loads(TRANSITS.read_text(encoding="utf-8"))
    return [dict(zip(d["fields"], r)) for r in d["rows"]]


def read_sightings() -> list[dict]:
    """統幕 ship sightings that are not strait passages (positions, flight operations, replenishment ...).

    Built from jso/source (base database + updates.jsonl) as jso.build does; an empty list with a warning if that fails,
    so the scoring still runs."""
    try:
        from jso import update
        with tempfile.TemporaryDirectory() as d:
            con = sqlite3.connect(update.working_db(Path(d) / "jso.sqlite"))
            try:
                return sightings_from(con)
            finally:
                con.close()
    except Exception as e:  # noqa: BLE001 - the history is optional, the scores are not
        print(f"::warning title=estimates::sightings not read: {type(e).__name__}: {str(e)[:300]}", file=sys.stderr)
        return []


def sightings_from(con: sqlite3.Connection) -> list[dict]:
    rows = con.execute("""
      select s.sighting_id, r.release_id, r.nation, r.pub_date, s.observed_date, s.observed_time, s.ref_point, s.bearing_jp, s.distance_km,
             s.lat, s.lon, s.heading_jp, s.activity, s.activity_count, s.sentence, r.url,
             (select group_concat(hull_no, ' ') from sighting_units u where u.sighting_id = s.sighting_id and hull_no is not null),
             (select group_concat(class_jp || coalesce('(' || hull_no || ')', ''), ' / ') from sighting_units u where u.sighting_id = s.sighting_id)
        from sightings s join releases r using (release_id)
       where r.domain = 'ship' and s.strait is null and s.observed_date is not null""").fetchall()
    out = []
    for sid, rid, nat, pub, d, tm, ref, brg, km, lat, lon, hd, act, n, sent, url, hulls, units in rows:
        place = f"{ref}の{brg or ''}約{km:g}km" if ref and km else ref
        out.append(dict(sighting_id=sid, release_id=rid, nation=nat, pub_date=pub, date=d, time=tm, place=place, lat=lat, lon=lon,
                        heading=hd, activity=act, activity_count=n, text=sent, url=url, units=units,
                        hulls=" ".join(sorted(set((hulls or "").split()))) or None))
    return out


# ------------------------------------------------------------------ helpers
def hullset(v) -> set[str]:
    return set(v.split()) if isinstance(v, str) else set(v or [])


_classes: dict = {}


def has_hulls(row: dict, hulls: set[str], nation: str, data: dict | None = None) -> bool:
    """The row names one of these hull numbers for this navy (a joint CN-RU row: by the ship's class, 審査 #237-10)."""
    if not navy_ok(nation, row["nation"]):
        return False
    if row["nation"] == "CNRU" and nation != "CNRU":
        classes = (data or {}).get("classes")
        if classes is None:
            classes = class_navies((data or {}).get("passages") or [])
            if data is not None:
                data["classes"] = classes
        return bool(row_hulls(row, nation, classes) & hulls)
    return bool(hullset(row.get("hulls")) & hulls)


def pair_index(round_trips: list[dict]) -> dict[int, list[dict]]:
    idx = collections.defaultdict(list)
    for r in round_trips:
        for k in ("out_sighting", "in_sighting"):
            if r.get(k):
                idx[int(r[k])].append(r)
    return idx


def leg(p: dict) -> int:
    from jso import build
    return build.leg(p)


def pct(v: list[float]) -> dict:
    v = sorted(v)
    if not v:
        return {"n": 0}
    q = statistics.quantiles(v, n=4, method="inclusive") if len(v) > 1 else [v[0]] * 3
    return {"n": len(v), "median": statistics.median(v), "p25": q[0], "p75": q[2], "min": v[0], "max": v[-1]}


# ------------------------------------------------------------------ history
def history(hulls: set[str], nation: str, data: dict, today: dt.date, days: int = HISTORY_DAYS) -> list[dict]:
    since = (today - dt.timedelta(days=days)).isoformat()
    pairs = pair_index(data.get("round_trips") or [])
    out = []
    for p in data["passages"]:
        if p["date"] < since or not has_hulls(p, hulls, nation, data):
            continue
        row = dict(kind="passage", date=p["date"], strait=p["strait"], strait_jp=p.get("strait_jp"),
                   waters_from=p.get("waters_from"), waters_to=p.get("waters_to"), units=p.get("units"),
                   hulls=p.get("hulls"), activity=p.get("activity"), release_id=p["release_id"], url=p["url"], pairs=[])
        for r in pairs.get(int(p["sighting_id"]), []):
            out_side = int(r["out_sighting"]) == int(p["sighting_id"])
            row["pairs"].append(dict(role="out" if out_side else "in", method=r["method"], direction=r["direction"],
                                     days_away=int(r["days_away"]) if r.get("days_away") not in (None, "") else None,
                                     other_date=r["in_date"] if out_side else r["out_date"],
                                     other_strait_jp=r["in_strait_jp"] if out_side else r["out_strait_jp"],
                                     url=r.get("in_url") or None))
        out.append(row)
    for s in data.get("sightings") or []:
        if s["date"] >= since and has_hulls(s, hulls, nation, data):
            out.append(dict(kind="sighting", date=s["date"], time=s.get("time"), place=s.get("place"), lat=s.get("lat"),
                            lon=s.get("lon"), heading=s.get("heading"), activity=s.get("activity"),
                            activity_count=s.get("activity_count"), text=s.get("text"), units=s.get("units"),
                            hulls=s.get("hulls"), release_id=s["release_id"], url=s["url"]))
    done, cur = deployments(hulls, nation, data, today)
    for d in done:
        r = d["ret"]
        if r["method"] == "inferred-by-next-out" and r["before"] >= since:
            out.append(dict(kind="return_inferred", date=r["before"], after=r["after"], before=r["before"],
                            method=r["method"], out_date=d["out_date"], url=r["url"],
                            text=f"{r['after']}〜{r['before']} に帰投（帰路の公表なし。次の出航の公表から）"))
    for e in evidence_for(hulls, nation, data, since):
        out.append(dict(kind="report", date=e["date"], report=e["kind"], place=e.get("place"), text=e.get("text"),
                        url=e["url"], item=e["item"]))
    if cur and cur["status"] == "unlocated":
        out.append(dict(kind="unlocated", date=today.isoformat(), since=cur["last_pub"],
                        days_without_report=cur["days_without_report"], limit_days=cur["limit_days"],
                        text=f"所在不明（公表なし {cur['days_without_report']} 日）"))
    return sorted(out, key=lambda r: (r["date"], r["kind"] == "passage"), reverse=True)


def evidence_for(hulls: set[str], nation: str, data: dict, since: str | None = None) -> list[dict]:
    """Reports written into the estimates (basis / news with kind return or sighting) about these ships."""
    return sorted((e for e in data.get("evidence") or [] if navy_ok(nation, e["nation"]) and set(e["hulls"]) & hulls
                   and (since is None or e["date"] >= since)), key=lambda e: e["date"])


def _rank(p: dict, k: str):
    from jso import build
    return build.RANK.get(p["nation"], {}).get(sea(p[k]))


def deployments(hulls: set[str], nation: str, data: dict, today: dt.date) -> tuple[list[dict], dict | None]:
    """(finished deployments, the current one) of these ships from their passages and the reports in the estimates.

    A deployment starts with a passage away from home (leg +1) and ends with a passage home to the side it left
    (published), with a new departure from the home side (its return was not published: inferred-by-next-out, between
    the last report and that departure), or with a return report in an estimate (reported). A current deployment is
    out, far-deployment (a report of the ships outside Japan's waters) or unlocated (no report for longer than
    unlocated_limit()); unlocated is no return, and a later report changes it.
    """
    mine = sorted((p for p in data["passages"] if has_hulls(p, hulls, nation, data)), key=_by_order)
    done, cur = [], None

    def start(p):
        return {"out_date": p["date"], "out_strait": p["strait"], "out_strait_jp": p.get("strait_jp"),
                "waters_to": p.get("waters_to"), "units": p.get("units"), "url": p["url"], "row": p,
                "origin": _rank(p, "waters_from"), "last_date": p["date"], "last_pub": p.get("pub_date") or p["date"]}
    for p in mine:
        lg = leg(p)
        if cur is None:
            if lg == 1:
                cur = start(p)
            continue
        if lg == 1 and _rank(p, "waters_from") == 0:  # out again from the home side
            done.append(dict(cur, status="returned", ret={"method": "inferred-by-next-out", "after": cur["last_pub"],
                                                          "before": p["date"], "url": p["url"]}))
            cur = start(p)
            continue
        cur["last_date"], cur["last_pub"] = p["date"], p.get("pub_date") or p["date"]
        if lg == -1 and _rank(p, "waters_to") is not None and cur["origin"] is not None and _rank(p, "waters_to") <= cur["origin"]:
            done.append(dict(cur, status="returned", ret={"method": "published", "date": p["date"], "strait": p["strait"],
                                                          "strait_jp": p.get("strait_jp"), "url": p["url"]}))
            cur = None
    if cur is None:
        return done, None
    ev = evidence_for(hulls, nation, data, cur["out_date"])
    back = [e for e in ev if e["kind"] == "return"]
    if back:
        e = back[0]
        done.append(dict(cur, status="returned", ret={"method": "reported", "date": e["date"], "url": e["url"],
                                                      "place": e.get("place"), "item": e["item"]}))
        return done, None
    seen = [e for e in ev if e["kind"] == "sighting"]
    cur["days_out"] = (today - D(cur["out_date"])).days
    cur["limit_days"] = unlocated_limit(cur["row"], hulls, nation, data, bool(seen))
    if seen:
        e = seen[-1]
        cur["status"] = "far-deployment"
        cur["last_seen"] = {"date": e["date"], "place": e.get("place"), "url": e["url"], "item": e["item"]}
        quiet_since = e["date"]
    else:
        cur["status"] = "out"
        quiet_since = cur["last_pub"]
    cur["days_without_report"] = (today - D(quiet_since)).days
    if cur["days_without_report"] > cur["limit_days"]:
        cur["status"] = "unlocated"
    return done, cur


def unlocated_limit(row: dict, hulls: set[str], nation: str, data: dict, far: bool) -> int:
    """Days without a report before 所在不明: 1.5 x the longest like trip, at least UNLOCATED_MIN; UNLOCATED_LONG with
    a replenishment ship along or a far-deployment report (some deployments take most of a year)."""
    if far or row.get("has_aor"):
        return UNLOCATED_LONG
    b = base_rates(row, hulls, nation, data, with_unreported=False)
    d = (b or {}).get("days_to_return") or {}
    if d.get("n", 0) < MIN_EXAMPLES:
        return UNLOCATED_MIN
    return max(UNLOCATED_MIN, math.ceil(d["max"] * 1.5))


def leg_view(d: dict | None, today: dt.date) -> dict | None:
    if not d:
        return None
    out = {k: d.get(k) for k in ("status", "out_date", "out_strait", "out_strait_jp", "waters_to", "units", "url",
                                 "last_date", "last_pub", "days_out", "days_without_report", "limit_days", "last_seen")}
    out["since"] = d["out_date"]
    if d.get("ret"):
        out["return"] = d["ret"]
    return {k: v for k, v in out.items() if v is not None}


def open_leg(hulls: set[str], nation: str, data: dict, today: dt.date) -> dict | None:
    """The current deployment (status out, far-deployment or unlocated), else None (at home)."""
    return leg_view(deployments(hulls, nation, data, today)[1], today)


def last_info_date(hulls: set[str], nation: str, data: dict) -> str | None:
    """The newest 統幕 publication that names these ships."""
    dates = [p.get("pub_date") or p["date"] for p in data["passages"] if has_hulls(p, hulls, nation, data)]
    dates += [s.get("pub_date") or s["date"] for s in data.get("sightings") or [] if has_hulls(s, hulls, nation, data)]
    return max(dates) if dates else None


def long_deployment(info_date: str | None, leg: dict | None, today: dt.date) -> bool:
    """Out now (an open deployment) and either far away / unlocated or without a 統幕 report for LONG_DAYS. A group back
    home is never one, however old its newest release (審査 #237 再々-5)."""
    if not leg:
        return False
    if leg.get("status") in ("far-deployment", "unlocated"):
        return True
    return bool(info_date) and (today - D(info_date)).days >= LONG_DAYS


def reference(hulls: set[str], nation: str, data: dict) -> dict | None:
    """The latest outbound passage of these ships (else their latest passage): what the base rates compare with."""
    mine = sorted((p for p in data["passages"] if has_hulls(p, hulls, nation, data)), key=_by_order)
    out = [p for p in mine if leg(p) == 1]
    return (out or mine or [None])[-1]


# ------------------------------------------------------------------ base rates
def base_rates(ref: dict | None, hulls: set[str], nation: str, data: dict, with_unreported: bool = True) -> dict | None:
    if not ref:
        return None
    by_sid = {int(p["sighting_id"]): p for p in data["passages"]}
    stays = []
    for r in data.get("round_trips") or []:
        if r["direction"] != "進出→帰投" or not r.get("in_strait") or r.get("days_away") in (None, ""):
            continue
        if r["out_date"] >= ref["date"]:
            continue
        o = by_sid.get(int(r["out_sighting"]))
        if not o or leg(o) != 1:
            continue  # the outbound passage must be known and head away from home (審査 #237-5b)
        stays.append(dict(r, days=int(r["days_away"]), out_to=sea(o["waters_to"]), agi=int(bool(o.get("has_agi"))),
                          out_url=o["url"], hulls=hullset(o["hulls"])))
    first = {}
    for s in sorted(stays, key=lambda s: (s["days"], s["method"] != "stated")):
        first.setdefault(s["out_sighting"], s)  # one trip per outbound passage: its first return
    stays = list(first.values())
    far_ev = [e for e in data.get("evidence") or [] if e["kind"] == "sighting"]

    def far(s):  # a report outside Japan's waters during the trip: a far deployment, kept apart
        return any(navy_ok(s["nation"], e["nation"]) and set(e["hulls"]) & s["hulls"] and s["out_date"] <= e["date"] <= s["in_date"]
                   for e in far_ev)
    far_trips = [s for s in stays if far(s)]
    stays = [s for s in stays if not far(s)]
    want = dict(nation=ref["nation"], strait=ref["strait"], to=sea(ref.get("waters_to")),
                aor=int(bool(ref.get("has_aor"))), cv=int(bool(ref.get("has_cv"))), agi=int(bool(ref.get("has_agi"))))
    tests = {"nation": lambda s: s["nation"] == want["nation"], "strait": lambda s: s["out_strait"] == want["strait"],
             "toward": lambda s: s["out_to"] == want["to"],
             "make_up": lambda s: (int(s["with_aor"]), int(s["has_cv"]), s["agi"]) == (want["aor"], want["cv"], want["agi"])}
    levels = [["nation", "strait", "toward", "make_up"], ["nation", "strait", "toward"]]  # never looser: few stay few
    for keys in levels:
        like = [s for s in stays if all(tests[k](s) for k in keys)]
        if len(like) >= MIN_EXAMPLES:
            break
    month = int(ref["date"][5:7])
    near = lambda m: min((m - month) % 12, (month - m) % 12) <= 1
    season = [s for s in like if near(int(s["out_date"][5:7]))]
    back = collections.Counter(s["in_strait_jp"] for s in like)
    ex = lambda s: dict(out_date=s["out_date"], out_strait_jp=s["out_strait_jp"], in_date=s["in_date"],
                        in_strait_jp=s["in_strait_jp"], days=s["days"], units=s["units"], method=s["method"],
                        out_url=s["out_url"], in_url=s["in_url"])
    own = [s for s in stays if s["nation"] == nation and s["hulls"] & hulls]
    unreported = None
    if with_unreported:  # like outbound passages whose return was never published (a later departure or a report closed them)
        back_rows = {int(r["out_sighting"]) for r in data.get("round_trips") or []
                     if r["direction"] == "進出→帰投" and r.get("in_strait")}
        outs = [p for p in data["passages"] if p["date"] < ref["date"] and leg(p) == 1 and p["nation"] == want["nation"]
                and p["strait"] == want["strait"] and sea(p.get("waters_to")) == want["to"]
                and ("make_up" not in keys or (int(bool(p.get("has_aor"))), int(bool(p.get("has_cv"))),
                                               int(bool(p.get("has_agi")))) == (want["aor"], want["cv"], want["agi"]))]
        m = sum(1 for p in outs if int(p["sighting_id"]) not in back_rows)
        unreported = {"outbound": len(outs), "without_published_return": m,
                      "text": f"帰路の公表なし：{len(outs)} 件中 {m} 件"}
    return {
        "reference": {"date": ref["date"], "strait": ref["strait"], "strait_jp": ref.get("strait_jp"),
                      "waters_to": ref.get("waters_to"), "with_aor": want["aor"], "has_cv": want["cv"], "has_agi": want["agi"],
                      "url": ref["url"]},
        "matched_on": keys, "days_to_return": pct([s["days"] for s in like]),
        "return_straits": [{"strait_jp": k, "n": n, "share": round(n / len(like), 3)} for k, n in back.most_common()],
        "same_season": {"months": [(month - 2) % 12 + 1, month, month % 12 + 1], **pct([s["days"] for s in season])},
        "examples": [ex(s) for s in sorted(like, key=lambda s: s["out_date"], reverse=True)[:10]],
        "same_hulls": [dict(ex(s), shared_hulls=" ".join(sorted(s["hulls"] & hulls)))
                       for s in sorted(own, key=lambda s: s["out_date"], reverse=True)[:10]],
        "unreported_returns": unreported,
        "far_deployment": {**pct([s["days"] for s in far_trips]), "examples": [ex(s) for s in far_trips[:10]]},
        "source": PUBLIC + "jso/round_trips.csv",
        "rule": "進出→帰投で復路に海峡がある往復（明記・艦番号の一致による推定）のうち、往路の通過が passages にあって自国側から"
                "離れる向きのもの。同じ海軍・往路の海峡・行先の海域・艦の構成（補給艦・空母・情報収集艦の有無）が同じもの。"
                "3 件に満たなければ構成の条件だけを外す（matched_on）。それでも少なければ少ないまま出す。帰りが海峡の通過で"
                "ない組・帰路の公表がない組は日数の分布に入れず unreported_returns に数える。途中で日本の外での確認（見積もりの"
                "kind:sighting）がある組は far_deployment に分ける",
    }


# ------------------------------------------------------------------ context, news, season
OTHER_NAVY = {"RU": ({"CN"}, {"中国"}), "CN": ({"RU"}, {"ロシア"})}


def context(ref: dict | None, data: dict, nation: str | None = None) -> dict | None:
    """Events near the passage. For a Russian group the events of China alone are left out, and the other way round."""
    if not ref:
        return None
    skip_actor, skip_country = OTHER_NAVY.get(nation or ref["nation"], (set(), set()))
    d = D(ref["date"])
    lo, hi = d - dt.timedelta(days=CONTEXT_DAYS), d + dt.timedelta(days=CONTEXT_DAYS)

    def offset(a: dt.date, b: dt.date) -> int:
        return 0 if a <= d <= b else ((a - d).days if d < a else -(d - b).days)
    events = []
    for e in data.get("context") or []:
        a, b = D(e["date_start"]), D(e.get("date_end") or e["date_start"])
        if e["actor"] in skip_actor:
            continue
        if a <= hi and b >= lo:
            events.append(dict(start=e["date_start"], end=e.get("date_end") or e["date_start"], actor=e["actor"],
                               category=e["category"], name=e["name"], region=e.get("region"), offset=offset(a, b),
                               url=e.get("source_url") or None, source="jso-context"))
    for e in data.get("exercises") or []:
        try:
            a, b = D(e["start"]), D(e.get("end") or e["start"])
        except ValueError:
            continue
        if e.get("countries") and set(e["countries"]) <= skip_country:
            continue
        if a <= hi and b >= lo:
            events.append(dict(start=e["start"], end=e.get("end") or e["start"], actor=" ".join(e.get("countries") or []),
                               category="exercise", name=e["name"], region=e.get("region"), offset=offset(a, b),
                               url=e.get("url"), source=e.get("source", "exercises")))
    events = list({(e["name"], e["start"]): e for e in reversed(events)}.values())  # the same event from two lists: once
    events.sort(key=lambda e: (abs(e["offset"]), e["start"]))
    nearest = {k: {"offset": ref.get(f"{k}_offset"), "name": ref.get(f"{k}_name")}
               for k in ("pla_ex", "allied_ex", "pol") if ref.get(f"{k}_name")}
    return {"date": ref["date"], "window_days": CONTEXT_DAYS, "events": events[:20], "nearest_in_passages": nearest,
            "sources": [PUBLIC + "jso/context.csv", PUBLIC + "exercises/board.json"]}


def news(ref: dict | None, hulls: set[str], nation: str, data: dict, today: dt.date) -> list[dict]:
    """Same hull numbers within the history period, or the same navy within +-NEWS_DAYS of the reference passage."""
    since = (today - dt.timedelta(days=HISTORY_DAYS)).isoformat()
    out = []
    for r in data.get("news") or []:
        if not r.get("url") or not r.get("date"):
            continue
        same_hull = r["date"] >= since and has_hulls(r, hulls, nation, data)
        near = ref and navy_ok(nation, r["nation"]) and abs((D(r["date"]) - D(ref["date"])).days) <= NEWS_DAYS
        if same_hull or near:
            out.append(dict(date=r["date"], title=r.get("title"), reporter=r.get("reporter"), strait=r.get("strait"),
                            units=r.get("units"), url=r["url"], match="hull" if same_hull else "same_time",
                            source=PUBLIC + "transits/events.json"))
    return sorted(out, key=lambda r: r["date"], reverse=True)[:5]


def season(nation: str, straits: list[str] | None, months: list[int], data: dict, today: dt.date) -> dict | None:
    """Passages of the navy through the straits by month, over the last SEASON_YEARS full years; the months asked
    against the monthly mean."""
    if not straits:
        return None
    years = list(range(today.year - SEASON_YEARS, today.year))
    by = [0] * 12
    for p in data["passages"]:
        if p["strait"] in straits and navy_ok(nation, p["nation"]) and int(p["date"][:4]) in years:
            by[int(p["date"][5:7]) - 1] += 1
    total = sum(by)
    expect = total / 12 * len(months)
    got = sum(by[m - 1] for m in months)
    ratio = round(got / expect, 2) if expect else None
    label = None if ratio is None else ("多い" if ratio >= 1.25 else "少ない" if ratio <= 0.8 else "平年並み")
    return {"nation": nation, "straits": sorted(straits), "years": [years[0], years[-1]], "by_month": by, "months": months,
            "period_count": got, "mean_for_months": round(expect, 2), "ratio": ratio, "label": label,
            "rule": f"過去 {SEASON_YEARS} 年（今年を除く）の月別の通過件数の合計。months の件数が月平均×月数の 1.25 倍以上なら多い、"
                    "0.8 倍以下なら少ない。見積もりは判定の期間の月と条件の海峡、艦の群は今の月と最新の往路の海峡",
            "source": PUBLIC + "jso/passages.json"}


def months_between(a: dt.date, b: dt.date) -> list[int]:
    out, y, m = [], a.year, a.month
    while (y, m) <= (b.year, b.month) and len(out) < 12:
        out.append(m)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


# ------------------------------------------------------------------ bundles
def bundle(hulls: set[str], nation: str, data: dict, today: dt.date, straits=None, months=None) -> dict:
    ref = reference(hulls, nation, data)
    cur = open_leg(hulls, nation, data, today)
    info = last_info_date(hulls, nation, data)
    return {"last_info_date": info, "long_deployment": long_deployment(info, cur, today),
            "history": history(hulls, nation, data, today), "open_leg": cur,
            "base_rates": base_rates(ref, hulls, nation, data), "context": context(ref, data, nation),
            "news": news(ref, hulls, nation, data, today),
            "season": season(nation, straits or ([ref["strait"]] if ref else None), months or [today.month], data, today)}


def for_item(item: dict, data: dict, today: dt.date) -> dict:
    c = item["check"]
    straits = c.get("straits") if c["type"] in ("transit", "no_transit") else None
    return bundle(set(item["hulls"]), item["nation"], data, today, straits=straits,
                  months=months_between(D(c["from"]), D(c["to"])))


def groups(data: dict, today: dt.date, days: int = TRACK_DAYS) -> list[tuple[str, set[str]]]:
    """Ship groups with a passage in the last days: hull numbers named in the same release are one group (per navy)."""
    since = (today - dt.timedelta(days=days)).isoformat()
    parent: dict[tuple, tuple] = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    by_release = collections.defaultdict(set)
    active = set()
    for p in data["passages"]:
        if p["date"] >= since and p.get("hulls"):
            nat = "RU" if p["nation"] == "RU" else "CN" if p["nation"] == "CN" else None
            for h in hullset(p["hulls"]):
                if nat:  # a joint CN-RU release does not join groups (the two navies' hull numbers overlap)
                    by_release[p["release_id"]].add((nat, h))
                    active.add((nat, h))
    for s in data.get("sightings") or []:
        if s["date"] >= since and s.get("hulls") and s["nation"] in ("CN", "RU"):
            for h in hullset(s["hulls"]):
                if (s["nation"], h) in active:
                    by_release[s["release_id"]].add((s["nation"], h))
    for members in by_release.values():
        members = [m for m in members if m in active]
        for m in members[1:]:
            parent[find(m)] = find(members[0])
    out = collections.defaultdict(set)
    for m in active:
        out[find(m)].add(m)
    res = []
    for ms in out.values():
        nat = next(iter(ms))[0]
        res.append((nat, {h for _, h in ms}))
    return res


def hull_sort(h: str):
    return (0, int(h)) if h.isdigit() else (1, h)


def tracks(data: dict, today: dt.date, scored: list[dict]) -> dict:
    out = []
    for nat, hs in groups(data, today):
        b = bundle(hs, nat, data, today)
        last = next((r for r in b["history"] if r["kind"] == "passage"), None)
        hl = sorted(hs, key=hull_sort)
        out.append({"id": f"{nat}-{'-'.join(hl)}", "nation": nat, "hulls": hl,
                    "units": last and last["units"], "last_passage": last and last["date"],
                    "estimates": [s["id"] for s in scored if navy_ok(s["nation"], nat) and set(s["hulls"]) & hs],
                    **b})
    out.sort(key=lambda g: (g["last_info_date"] or "", g["id"]), reverse=True)
    return {"window_days": TRACK_DAYS, "history_days": HISTORY_DAYS,
            "rule": f"直近 {TRACK_DAYS} 日に通過のあった艦番号を、同じ資料に一緒に載った艦どうしでまとめた群（国ごと）",
            "groups": out}
