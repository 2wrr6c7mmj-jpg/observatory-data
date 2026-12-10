"""Answers (one per source document) → events (one per real-world activity).

Two answers are the same event when
  - both carry a name and the names match after normalisation, and their dates
    overlap (3 days' slack); when one of them is undated, it must have been reported
    from NAMED_BEFORE_DAYS before the other's start to NAMED_AFTER_DAYS after its end,
    and when both are undated, within NAMED_UNDATED_DAYS of each other (next year's
    Balikatan, reported without a date, is not this year's); or
  - neither has a name, they share the kind, area and at least one country,
    and their dates overlap (or, undated, they were reported within 5 days).
An unnamed answer also joins a named event of the same area and countries
whose dates overlap it. Unnamed reports of neighbouring areas (regions.GROUPS:
around Taiwan / east of Taiwan / the western Pacific …) with a shared country and
overlapping dates, or undated and reported within 10 days, are one event.
"""
import hashlib
import re
from datetime import date, datetime, timedelta, timezone

from . import regions
from .extract import OFFICIAL_COUNTRY

DAY = 86400000
OFFICIAL_KINDS = {"公式", "政府発表"}
# Outlets of one family count once (independence of sources).
FAMILY = {"xinhua": "中国国営", "xinhua-world": "中国国営", "globaltimes": "中国国営", "cgtn": "中国国営", "ecns": "中国国営",
          "chinadaily": "中国国営", "chinamil": "中国国営", "tass": "ロシア国営", "rt": "ロシア国営", "sputnik": "ロシア国営",
          "scmp-china": "SCMP", "scmp-military": "SCMP", "guardian-china": "Guardian", "guardian-russia": "Guardian",
          "bbc": "BBC", "bbc-china": "BBC", "bbc-africa": "BBC"}
STALE_DAYS = 3   # an activity with a start but no end is over 3 days after its last report or its start, whichever is later (owner, 2026-12-10; was 14 after the last report)
STALE_UNDATED = 7   # one with no date at all, 7 days after its last report


GENERIC = re.compile(r"^(日[米豪比印英仏加独伊新韓]+|米[比豪韓]+|中露|露中)?(共同|合同|多国間|二国間|海上|統合|実動|指揮所)*(訓練|演習)(について)?$|"
                     r"^(joint|bilateral|multilateral|military|naval|combined|live[- ]fire)?\s*(exercises?|drills?|training)$", re.I)


def norm_name(name: str) -> str:
    s = (name or "").lower()
    s = re.sub(r"^(exercise|operation|op\.?)\s+", "", s)
    s = re.sub(r"[「」『』\"'（）()・\s\-_/]+", "", s)
    return s


def _span(e):
    if not e.get("start"):
        return None
    a = date.fromisoformat(e["start"])
    b = date.fromisoformat(e.get("end") or e["start"])
    return a, b


def _overlap(a, b, slack=3):
    sa, sb = _span(a), _span(b)
    if sa is None or sb is None:
        return None
    d = timedelta(days=slack)
    return sa[0] <= sb[1] + d and sb[0] <= sa[1] + d


def _reported_close(a, b, days=5):
    return abs((a.get("lastReported") or 0) - (b.get("firstReported") or 0)) <= days * DAY or \
        abs((b.get("lastReported") or 0) - (a.get("firstReported") or 0)) <= days * DAY


NAMED_BEFORE_DAYS = 60   # a plan is reported up to two months before its start
NAMED_AFTER_DAYS = 30    # and looked back on up to a month after its end
NAMED_UNDATED_DAYS = 45  # two undated reports of one name


def _ms(d: date, end=False) -> int:
    return int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp() * 1000) + (DAY - 1 if end else 0)


def _report_gap(a, b) -> int:
    """Days between the report periods of a and b (0 when they overlap)."""
    a0, a1 = a.get("firstReported") or 0, a.get("lastReported") or 0
    b0, b1 = b.get("firstReported") or 0, b.get("lastReported") or 0
    return max(0, b0 - a1, a0 - b1) / DAY


def close_in_time(a, b) -> bool:
    """Dates that overlap; or, for an undated one, reports near the other's period (see the module's note)."""
    ov = _overlap(a, b)
    if ov is not None:
        return ov
    dated, undated = (a, b) if _span(a) else (b, a) if _span(b) else (None, None)
    if dated is None:
        return _report_gap(a, b) <= NAMED_UNDATED_DAYS
    s, e = _span(dated)
    lo = _ms(s - timedelta(days=NAMED_BEFORE_DAYS))
    hi = _ms(e + timedelta(days=NAMED_AFTER_DAYS), end=True)
    return (undated.get("firstReported") or 0) <= hi and (undated.get("lastReported") or 0) >= lo


def same_event(a, b) -> bool:
    ov = _overlap(a, b)
    if a.get("name") and b.get("name"):
        return norm_name(a["name"]) == norm_name(b["name"]) and close_in_time(a, b)
    if not regions.near(a["region"], b["region"]) or not set(a["countries"]) & set(b["countries"]):
        return False
    if a.get("name") or b.get("name"):
        return ov is True and a["region"] == b["region"]
    return ov is True or (ov is None and _reported_close(a, b, 10))


def event_from(doc: dict, ans: dict) -> dict:
    at = doc.get("publishedAt") or doc.get("analyzedAt") or 0
    src = {"url": doc["url"], "title": doc.get("title") or "", "titleJa": doc.get("titleJa"),
           "source": doc.get("source"), "sourceName": doc.get("sourceName"), "kind": doc.get("kind") or "報道",
           "publishedAt": doc.get("publishedAt")}
    ans = dict(ans)
    if ans.get("name") and GENERIC.match(ans["name"].strip()):
        ans["name"] = None
    keep = {k: ans.get(k) for k in ("kind", "name", "titleJa", "countries", "region", "place", "forces", "ships",
                                     "aircraft", "personnel", "content", "start", "end", "status", "dateText", "datePrecision")}
    return {**keep, "sources": [src], "firstReported": at, "lastReported": at,
            "_official": src["kind"] in OFFICIAL_KINDS, "_pub": bool(doc.get("publishedAt"))}


def _merge(a: dict, b: dict) -> dict:
    """Official answers win for each field; then the latest report."""
    def rank(e):
        return (1 if e["_official"] else 0, e["lastReported"])
    first, second = (a, b) if rank(a) >= rank(b) else (b, a)
    out = dict(first)
    for k in ("name", "place", "forces", "ships", "aircraft", "personnel", "content"):
        if out.get(k) in (None, ""):
            out[k] = second.get(k)
    if not out.get("start") and second.get("start"):
        for k in ("start", "end", "dateText", "datePrecision"):
            out[k] = second.get(k)
    out["_pub"] = first.get("_pub", True) or second.get("_pub", True)
    if first.get("start") and second.get("start") and not first["_official"]:
        out["start"] = min(first["start"], second["start"])
        ends = [x for x in (first.get("end"), second.get("end")) if x]
        out["end"] = max(ends) if ends else None
    out["countries"] = list(dict.fromkeys(first["countries"] + second["countries"]))
    srcs = {s["url"]: s for s in second["sources"] + first["sources"]}
    out["sources"] = sorted(srcs.values(), key=lambda s: s.get("publishedAt") or 0, reverse=True)
    out["firstReported"] = min(a["firstReported"], b["firstReported"])
    out["lastReported"] = max(a["lastReported"], b["lastReported"])
    out["_official"] = a["_official"] or b["_official"]
    latest = a if a["lastReported"] >= b["lastReported"] else b
    out["status"] = latest["status"] if latest["status"] != "unknown" else out["status"]
    return out


def merge_all(items: list) -> list:
    events = []
    # Named first, so that unnamed reports join them.
    for e in sorted(items, key=lambda e: (0 if e.get("name") else 1, e["firstReported"])):
        for i, x in enumerate(events):
            if same_event(x, e):
                events[i] = _merge(x, e)
                break
        else:
            events.append(e)
    return events


def phase(e: dict, today: date) -> str:
    """now 実施中 / next 予定 / done 終了 / unknown（出さない）.

    - A period with an end: over after the end day.
    - A start only: under way from the start; over when the reports say it ended, or STALE_DAYS after the last report or the
      start, whichever is later (a start announced ahead is still shown on its first days).
    - No date: never under way. A plan reported in the last STALE_UNDATED days is next; otherwise over. Without a
      publication date there is nothing to measure from: unknown.
    """
    last_report = datetime.fromtimestamp((e.get("lastReported") or 0) / 1000, timezone.utc).date()
    if e.get("start"):
        s = date.fromisoformat(e["start"])
        if s > today:
            return "next"
        if e.get("end"):
            return "done" if date.fromisoformat(e["end"]) < today else "now"
        stale = (today - max(last_report, s)).days > STALE_DAYS
        return "done" if e.get("status") == "completed" or stale else "now"
    # No date: never "under way" (today cannot be inside a period nobody gave). A plan reported in the last STALE_UNDATED
    # days is "next"; the rest is over (with a publication date) or unknown (without one).
    if not e.get("_pub", True):
        return "unknown"
    if e.get("status") == "planned" and (today - last_report).days <= STALE_UNDATED:
        return "next"
    return "done"


def confidence(e: dict):
    """(高・中・低, the reason in words).

    高: an official release (the government or forces of a participating country, or of a country that watched it)
        that gives the period. An official release without a date is 中.
    中: two or more independent outlets (one family of state media counts once).
    低: one outlet, or one family only.
    """
    official = []
    for s in e["sources"]:
        if s.get("kind") in OFFICIAL_KINDS:
            who = OFFICIAL_COUNTRY.get(s.get("source"))
            role = "実施国" if who and who in e["countries"] else "観測した国" if who else "公式"
            label = f"{s.get('sourceName') or s.get('source')}（{role}の発表）"
            if label not in official:
                official.append(label)
    families = []
    for s in e["sources"]:
        f = FAMILY.get(s.get("source"), s.get("sourceName") or s.get("source"))
        if f not in families:
            families.append(f)
    dated = bool(e.get("start"))
    if official and dated:
        return "高", "公式：" + "、".join(official)
    if official:
        return "中", "公式（期間の記載なし）：" + "、".join(official)
    if len(families) >= 2:
        return "中", f"独立した {len(families)} 系列：" + "、".join(families[:4])
    only = families[0] if families else "不明"
    return "低", f"1 系列のみ：{only}"


def finish(e: dict, today: date) -> dict:
    out = {k: v for k, v in e.items() if not k.startswith("_")}
    anchor = e.get("start") or str(e["firstReported"] // DAY)
    key = "|".join([norm_name(e["name"]), anchor[:7]]) if e.get("name") else "|".join(
        [e["kind"], e["region"], ",".join(sorted(e["countries"])), anchor])
    out["id"] = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
    out["regionName"] = regions.name(e["region"])
    r = regions.BY_ID.get(e["region"]) or regions.BY_ID["other"]
    out["lat"], out["lon"] = r[2], r[3]
    out["phase"] = phase(e, today)
    out["confidence"], out["confidenceBasis"] = confidence(e)
    return out
