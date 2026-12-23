"""The launches of 世界情勢観測's 区域 screen: NOTAMs and navigational warnings about rocket / missile launches that are
in force or coming, each on the launch it belongs to.

Called from notam/launches.py (docs/data/launches/zones.json). Everything here is a pure function of the notice history,
Launch Library 2 records and `now`. Which notice belongs to which launch is decided in notam/attribution.py.

What is added to the history kept by launches.py:
  - the kind of each notice (ロケット打上げ・落下区域・打上げ関連・迎撃の備え・飛行制限区域), from its own text in English,
    Chinese or Japanese, its issuer, and the launching country when the text names it;
  - periods read from the text when NOTAM Watch gave none (NAVAREA XI and China MSA English: "130500Z TO 130900Z NOV" /
    "121400 UTC TO 122100UTC NOV"; China MSA Chinese, Beijing time: "11月12日2200时至13日0500时"), and one slot a day for
    a notice in force at the same hours every day (field D of a NOTAM, "0130-0501 DLY", "… DAILY 14 TO 20 NOV");
  - what was taken down before its end: NAVAREA XI cancellations ("CANCEL 0508/26", "... SUSPENDED"), NOTAMs cancelled
    or replaced by another, notices gone from NOTAM Watch;
  - one entry for a warning published twice (two numbers, Chinese and English);
  - the vehicles flown from the site, for a launch seen only in the notices.
"""
from __future__ import annotations

from analysis.links import external  # only an outside publisher's page reaches the site
from notam import attribution as A
from notam import falls as F
import re
from datetime import datetime, timedelta, timezone

ISO = "%Y-%m-%dT%H:%M:%SZ"

# ---------- kinds ----------
INTERCEPT = re.compile(r"ANTI-?BALLISTIC|DESTRUCTION OF (AN OBJECT|THE ROCKET)", re.I)
DETOUR = re.compile(r"\bQARCH\b|\bALTN\s+RTE\b|\bALTERNATE\s+ROUTE|\bRTE\s+CLSD\b", re.I)
GROUND_FIRING = re.compile(r"\bFRNG\b")
RANGE_NAME = re.compile(r"MANEUVERING AREA|MANEUVER AREA|TRAINING AREA|FIRING RANGE|演習場", re.I)
FALL = re.compile(r"\bSTAGE\s+FALLING|FALLING AREA|FALL AREA OF[\s\S]{0,60}DEBRIS|SPACE DEBRIS|ROCKET DEBRIS|DEBRIS FALL"
                  r"|WRECKAGE (?:FROM|OF) THE ROCKET|ROCKET WRECKAGE|火箭残骸|残骸坠落|残骸落|落下物|宇宙物体の落下", re.I)
ROCKET = re.compile(r"ROCKET LAUNCH|SPACE LAUNCH|LAUNCH VEHICLE|MISSILE LAUNCH|火箭发射|航天发射|发射火箭|ロケット打上げ|ロケット発射", re.I)
# "ROCKET FIRING" is a launch in the English of China's maritime authorities (the Chinese of the same warning: 火箭发射);
# elsewhere it is naval gunnery with rockets, which is not a launch.
MSA_ROCKET = re.compile(r"ROCKET FIRING[\s\S]*MSA CHINA", re.I)
# rockets of schools and clubs (B6230/26 "SMALL ROCKET LAUNCH ... EDUCATIONAL ROCKETRY ONLY", to 5,000 ft)
HOBBY = re.compile(r"EDUCATIONAL ROCKETRY|MODEL ROCKET|AMATEUR ROCKET", re.I)
RELATED = re.compile(r"AEROSPACE\s+(FLIGHT|FLT)\b|\bSPACE\s+ACTIVIT|航天|火箭", re.I)
KINDS = {"rocket": "ロケット打上げ", "fall": "落下区域", "related": "打上げ関連", "intercept": "迎撃の備え", "closure": "飛行制限区域"}


def kind_of(text: str) -> str | None:
    if not text:
        return None
    if GROUND_FIRING.search(text) and RANGE_NAME.search(text):
        return None
    if DETOUR.search(text) or HOBBY.search(text):
        return None
    if INTERCEPT.search(text):
        return "intercept"
    if FALL.search(text):
        return "fall"
    if ROCKET.search(text) or MSA_ROCKET.search(text):
        return "rocket"
    if RELATED.search(text):
        return "related"
    return None


# ---------- issuers ----------
FIR_COUNTRY = {"RP": "PH", "RJ": "JP", "RO": "JP", "RK": "KR", "RC": "TW", "ZK": "KP", "UH": "RU", "VV": "VN", "KZ": "US", "PG": "US"}
MSA_PROVINCE = "琼浙鲁沪云冀辽闽粤桂津苏"
COUNTRY_JA = {"JP": "日本", "PH": "フィリピン", "CN": "中国", "KR": "韓国", "KP": "北朝鮮", "TW": "台湾", "RU": "ロシア",
              "VN": "ベトナム", "US": "米国"}


def issuer_of(n: dict) -> tuple[str | None, str]:
    """(country code, issuer in Japanese) of a stored notice."""
    nid, text = n.get("id", ""), n.get("text", "")
    if n.get("source") == "aviation":
        q = re.search(r"Q\)\s*([A-Z]{4})/", text)
        fir = q.group(1) if q else ""
        cc = "CN" if fir.startswith("Z") and not fir.startswith("ZK") else FIR_COUNTRY.get(fir[:2])
        return cc, f"{COUNTRY_JA.get(cc, cc or '')}（航空当局 {fir}）" if fir else (COUNTRY_JA.get(cc, "") or "航空当局")
    if nid.startswith("NAVAREA XI"):
        return "JP", "日本（海上保安庁）"
    if re.match(rf"[{MSA_PROVINCE}]航警", nid) or re.search(r"MSA\s*CHINA", text):
        return "CN", "中国（海事局）"
    if nid.startswith("HYDROPAC"):
        return "US", "米国（国家地理空間情報局）"
    if nid.startswith("TW-"):
        return "TW", "台湾（漁業署）"
    return None, n.get("authority") or "発出者の記載なし"


# ---------- periods from the text ----------
MON = {m: i for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(), 1)}
EN_PERIOD = re.compile(r"(\d{2})(\d{2})(\d{2})\s*(?:Z|UTC)\s*(?:([A-Z]{3})\.?\s*)?TO\s*(\d{2})(\d{2})(\d{2})\s*(?:Z|UTC)\s*([A-Z]{3})")
CN_PERIOD = re.compile(r"(?:(\d{1,2})月)?(\d{1,2})日(\d{2})(\d{2})时至(?:(?:(\d{1,2})月)?(\d{1,2})日)?(\d{2})(\d{2})时")
# one slot a day: China's maritime English "FROM 0740 UTC TO 0940 UTC DAILY FROM 10 TO 11 DEC", NAVAREA XI "0130Z TO 0501Z
# DAILY 14 TO 20 NOV" and "2217Z TO 0144Z COMMENCING DAILY 14 TO 20 NOV"
_MON = r"(?:" + "|".join(MON) + r")[A-Z]*"   # DEC, DECEMBER
EN_DAILY = re.compile(r"(\d{2})(\d{2})\s*(?:UTC|Z)\s*TO\s*(\d{2})(\d{2})\s*(?:UTC|Z)\s*(?:COMMENCING\s+)?DAILY\s*(?:FROM\s*)?"
                      # "20 TO 22 DEC AND 04 TO 07 JAN 2027", "20 TO 22 AND 24 TO 26 DEC", "20 TO 22 DEC AND 04 JAN"
                      rf"(\d{{1,2}}\s*TO\s*\d{{1,2}}\s*(?:{_MON})?(?:(?:\s*\d{{4}}\b)?\s*(?:,|AND)\s*\d{{1,2}}\b(?:\s*TO\s*\d{{1,2}}\b)?\s*(?:{_MON})?)*)")
EN_DAYS = re.compile(rf"\b(\d{{1,2}})\b(?:\s*TO\s*(\d{{1,2}})\b)?\s*({_MON})?")
D_FIELD = re.compile(r"\bD\)\s*(?:DAILY|DLY)?\s*(\d{2})(\d{2})\s*[-/]\s*(\d{2})(\d{2})\s*(?:DAILY|DLY)?\s*(?=E\))")
E_DAILY = re.compile(r"\b(\d{2})(\d{2})\s*[-/]\s*(\d{2})(\d{2})\s*(?:DLY|DAILY)\b")   # in the text: "NOV 14-20 2026, 0130-0501 DLY"
CANCEL_SELF = re.compile(r"CANCEL THIS MSG\s+(\d{2})(\d{2})(\d{2})Z\s+([A-Z]{3})")
BJT = timedelta(hours=8)


def _near_year(month: int, day: int, h: int, m: int, ref: datetime, shift=timedelta(0)) -> datetime | None:
    """The date with this month/day closest to `ref` (notices are issued days before they apply)."""
    best = None
    for y in (ref.year - 1, ref.year, ref.year + 1):
        try:
            t = datetime(y, month, day, h % 24, m, tzinfo=timezone.utc) - shift + (timedelta(days=1) if h == 24 else timedelta(0))
        except ValueError:
            continue
        if best is None or abs(t - ref) < abs(best - ref):
            best = t
    return best


def text_periods(text: str, ref: datetime) -> list[tuple[datetime, datetime]]:
    out = []
    for m in EN_DAILY.finditer(re.sub(r"\s+", " ", text)):   # one slot a day (the warning may break the line anywhere)
        h1, n1, h2, n2, listed = m.groups()
        mon, days = None, []
        for d1, d2, own in reversed(EN_DAYS.findall(listed)):   # days without a month are of the month named after them
            mon = own[:3] or mon
            days.append((d1, d2 or d1, mon))
        for d1, d2, mon in reversed(days):
            if mon not in MON or not int(d1) <= int(d2) <= 31:
                continue
            for d in range(int(d1), int(d2) + 1):
                a, b = _near_year(MON[mon], d, int(h1), int(n1), ref), _near_year(MON[mon], d, int(h2), int(n2), ref)
                if a and b:
                    out.append((a, b if b > a else b + timedelta(days=1)))
    if out:
        return out
    for m in EN_PERIOD.finditer(text):
        d1, h1, n1, mon1, d2, h2, n2, mon2 = m.groups()
        a = _near_year(MON.get(mon1 or mon2, 0) or 1, int(d1), int(h1), int(n1), ref) if (mon1 or mon2) in MON else None
        b = _near_year(MON[mon2], int(d2), int(h2), int(n2), ref) if mon2 in MON else None
        if a and b and b > a:
            out.append((a, b))
    for m in CN_PERIOD.finditer(text):
        mo1, d1, h1, n1, mo2, d2, h2, n2 = m.groups()
        mo1 = int(mo1) if mo1 else ref.month
        a = _near_year(mo1, int(d1), int(h1), int(n1), ref, BJT)
        b = _near_year(int(mo2) if mo2 else mo1, int(d2) if d2 else int(d1), int(h2), int(n2), ref, BJT)
        if a and b and b < a and not d2:   # "2200时至0500时": the next morning
            b += timedelta(days=1)
        if a and b and b > a:
            out.append((a, b))
    return out


D_TEXT = re.compile(r"\bD\)([\s\S]*?)\bE\)")
D_DATED = re.compile(r"\b(\d{2})(\d{2})\s*[-/]\s*(\d{2})(\d{2})\s*(?:\(NEXT DAY\)\s*)?ON\s+"
                     r"((?:[A-Z]{3}\s+)?\d{1,2}(?!\d)(?:\s*(?:,|AND|-)\s*(?:[A-Z]{3}\s+)?\d{1,2}(?!\d))*)")


def dated_slots(text: str, start: datetime | None, end: datetime | None) -> list[tuple[datetime, datetime]]:
    """The slots of a NOTAM whose field D gives each day its own hours ("D)1300-1518 ON 17, 0220-0438 ON 18": two
    slots; "0300-0700 ON DEC 10-13": four). None when anything in the field is left unread ("ON 17 TO 19", "EXC 18", "H24",
    a pair of times with no day), or the period is too long for the days of the month to be told apart."""
    d = D_TEXT.search(text or "")
    if not d or not start or not end or end - start > timedelta(days=27):
        return []
    found = list(D_DATED.finditer(d.group(1)))
    if not found or not re.fullmatch(r"(?:\s|,|AND\b)*", D_DATED.sub(" ", d.group(1))):
        return []
    days = [start.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=k) for k in range((end - start).days + 2)]
    out = []
    for m in found:
        h1, n1, h2, n2 = (int(x) for x in m.groups()[:4])
        if h1 > 24 or h2 > 24 or n1 > 59 or n2 > 59:
            return []
        on: set[int] = set()
        for a, b in re.findall(r"(\d{1,2})(?:\s*-\s*(?:[A-Z]{3}\s+)?(\d{1,2}))?", m.group(5)):
            a, b = int(a), int(b or a)
            on |= set(range(a, b + 1)) if a <= b else set(range(a, 32)) | set(range(1, b + 1))   # "30-02": into the next month
        for day in days:
            if day.day not in on:
                continue
            a, b = day + timedelta(hours=h1, minutes=n1), day + timedelta(hours=h2, minutes=n2)
            if b <= a:
                b += timedelta(days=1)
            a, b = max(a, start), min(b, end)
            if b > a:
                out.append((a, b))
    return sorted(out)


def daily_slots(text: str, start: datetime | None, end: datetime | None) -> list[tuple[datetime, datetime]]:
    """The slots of a NOTAM in force at the same hours every day ("B) 2612100700 C) 2612131000 D) 0700-1000": four
    slots; or the hours in the text, "0130-0501 DLY"). None for a schedule with more than one pair of times, which
    stays one period."""
    m = D_FIELD.search(text or "") or E_DAILY.search(text or "")
    if not m or not start or not end or end - start > timedelta(days=62):
        return []
    h1, n1, h2, n2 = map(int, m.groups())
    if h1 > 24 or h2 > 24 or n1 > 59 or n2 > 59:
        return []
    out, day = [], start.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=1)
    while day <= end:
        a = day + timedelta(hours=h1, minutes=n1)
        b = day + timedelta(hours=h2, minutes=n2)
        if b <= a:
            b += timedelta(days=1)
        a, b = max(a, start), min(b, end)
        if b > a:
            out.append((a, b))
        day += timedelta(days=1)
    return out if len(out) > 1 else []


def parse_iso(s: str | None) -> datetime | None:
    return datetime.strptime(s, ISO).replace(tzinfo=timezone.utc) if s else None


def fmt(t: datetime | None) -> str | None:
    return t.strftime(ISO) if t else None


STATED_SITE = re.compile(r"LAUNCH (?:SITE|PAD|POSITION)\s*:?\s*(\d{2})(\d{2})(\d{2}(?:\.\d+)?)N\s*(\d{3})(\d{2})(\d{2}(?:\.\d+)?)E")


def stated_site(text: str) -> list[float] | None:
    """The launch site when the notice gives it ("LAUNCH SITE : 330842N1262718E")."""
    m = STATED_SITE.search(text or "")
    if not m:
        return None
    a, b, c, d, e, f = map(float, m.groups())
    return [round(a + b / 60 + c / 3600, 4), round(d + e / 60 + f / 3600, 4)]


ACTOR = [(re.compile(r"\bBY CHINA\b|CHINA(?:'S)? (?:AERO)?SPACE|\bCAAC\b", re.I), "CN"),
         (re.compile(r"NORTH KOREA|\bDPRK\b", re.I), "KP"),
         (re.compile(r"\bSTARSHIP\b|\bSPACEX\b|\bFALCON\b|\bSTARLINK\b|\bSTLK\b", re.I), "US")]


def actor_of(text: str) -> str | None:
    """The launching country when the notice names it ("WILL BE CONDUCTED BY CHINA", "DUE TO CHINA SPACE ACTIVITY")."""
    return next((cc for pat, cc in ACTOR if pat.search(text or "")), None)


def normalise(n: dict) -> dict:
    """A copy of a stored notice with its kind, issuer and, when missing, periods read from the text."""
    text = n.get("text", "")
    ref = parse_iso(n.get("first_seen_utc")) or datetime.now(timezone.utc)
    cc, issuer = issuer_of(n)
    kind = kind_of(text)
    if kind is None and "cn-closure" in (n.get("evidence") or []):
        kind = "closure"   # China's short surface-to-unlimited closure (notam/extract.mjs cnClosure)
    if kind != "intercept" and "pacific-fall" in (n.get("evidence") or []):
        kind = "fall"      # whatever words it uses: a reservation for a launch or a re-entry over the Pacific (notam/extract.mjs pacificNotices)
    out = {**n, "kind": kind, "stated_site": stated_site(text), "country": cc, "issuer": issuer, "period_basis": "notam-watch",
           "actor": actor_of(text),
           # the text speaks of the launch itself, whatever its kind: a warning that gives the launch point and the debris
           # areas in one (鲁航警906/26 "…进行海上火箭发射活动…残骸落区") is a "fall" notice whose small circle is the launch point
           "launch_text": bool(kind and (ROCKET.search(text) or MSA_ROCKET.search(text)))}
    alternate = bool(re.search(r"\bALTERNATE\b|备用|予備", text))
    if not n.get("start_utc"):
        ps = text_periods(text, ref)
        if ps:
            out["start_utc"], out["end_utc"] = fmt(min(p[0] for p in ps)), fmt(max(p[1] for p in ps))
            out["period_basis"] = "text"
            if len(ps) > 1:
                out["periods"] = [{"start_utc": fmt(a), "end_utc": fmt(b)} for a, b in ps]
        else:
            out["period_basis"] = "none"
    if not out.get("periods") and n.get("source") == "aviation":
        period = parse_iso(out.get("start_utc")), parse_iso(out.get("end_utc"))
        ds = daily_slots(text, *period) or dated_slots(text, *period)
        if ds:
            out["periods"] = [{"start_utc": fmt(a), "end_utc": fmt(b)} for a, b in ds]
    out["q_only"] = A.q_only(out)
    out["areas"] = A.areas_of(out)
    if alternate:
        out["alternate"] = True
        c = CANCEL_SELF.search(text)
        if c and c.group(4) in MON:
            t = _near_year(MON[c.group(4)], int(c.group(1)), int(c.group(2)), int(c.group(3)), ref)
            if t and (not out.get("end_utc") or t > parse_iso(out["end_utc"])):
                out["end_utc"] = fmt(t)   # the reserve days run until the notice cancels itself
    return out


CANCEL_LIST = re.compile(r"CANCEL\s+((?:\d{3,4}(?:/\d{2})?\s*(?:,|AND)\s*)*\d{3,4}/(\d{2}))")


def cancelled_keys(notices: list[dict]) -> set[str]:
    """NAVAREA XI notices cancelled by a later one ("CANCEL 0508/26", "CANCEL 504, 507/26", "CANCEL 0541/26, 0542/26 AND
    THIS MSG") or that suspend themselves."""
    out = set()
    for n in notices:
        if not n.get("id", "").startswith("NAVAREA XI"):
            continue
        text = n.get("text", "")
        for m in CANCEL_LIST.finditer(re.sub(r"\s+", " ", text)):
            for num in re.findall(r"\d{3,4}(?=\s*(?:/|,|AND))", m.group(1)):
                out.add(f"maritime:NAVAREA XI {m.group(2)}-{int(num):04d}")
        if re.search(r"\bSUSPENDED\b|\bCANCELLED\b", text):
            out.add(n["key"])
    return out


# ---------- notices that ended early, and the same warning twice ----------
NOTAM_REF = re.compile(r"^\s*([A-Z]\d{4}/\d{2})\s+NOTAM([CR])\s+([A-Z]\d{4}/\d{2})\b")
MISSED = 2   # a notice is gone when this many collections before its end did not have it


def _end_of(n: dict) -> datetime | None:
    """The end of a stored notice: NOTAM Watch's, else the last period read from its text (the English of a Chinese
    maritime warning comes without a period)."""
    if n.get("end_utc"):
        return parse_iso(n["end_utc"])
    ps = text_periods(n.get("text", ""), parse_iso(n.get("first_seen_utc")) or datetime.now(timezone.utc))
    return max(p[1] for p in ps) if ps else None


def _start_of(n: dict) -> datetime | None:
    if n.get("start_utc"):
        return parse_iso(n["start_utc"])
    ps = text_periods(n.get("text", ""), parse_iso(n.get("first_seen_utc")) or datetime.now(timezone.utc))
    return min(p[0] for p in ps) if ps else None


def withdrawn(history: dict) -> tuple[set[str], dict[str, str]]:
    """Notices that ended before the end they were published with. A launch that slips is notified again, and the old
    notice is taken down:
      - cancelled or replaced by another NOTAM of the same state ("P6152/26 NOTAMC P6086/26"), at that NOTAM's time;
      - marked cancelled by NOTAM Watch;
      - gone from NOTAM Watch, which publishes what is in force and what is coming: MISSED collections before the
        notice's end did not have it. The collections are the stored times of the collections ("retrievals", kept from
        2026-12-11) and, before that, the times the stored notices were first and last seen. A day without a
        collection takes no notice down.
    Returns (taken down before it began: left out, {key: the time it ended} for one taken down while in force)."""
    notices = history.get("notices") or {}
    runs = sorted({t for n in notices.values() for t in (n.get("first_seen_utc"), n.get("last_seen_utc")) if t}
                  | set(history.get("retrievals") or [])
                  | ({history["last_retrieved_utc"]} if history.get("last_retrieved_utc") else set()))

    def same_office(k: str, location) -> bool:
        # the same NOTAM number is used by more than one office: the two have to be of the same state (the first two
        # letters of the location: "RJ" Japan; China by its first letter, "Z" but not "ZK")
        mine = str(notices[k].get("location") or notices[k].get("authority") or "")
        other = str(location or "")
        return bool(mine and other) and (mine[:2] == other[:2] or (mine[0] == other[0] == "Z" and "ZK" not in (mine[:2], other[:2])))

    ended: dict[str, str | None] = {}   # key: the time it was taken down (None: not known, the last time it was seen)

    def end(k: str, at: str | None) -> None:
        if k not in ended or (at and (ended[k] is None or at < ended[k])):
            ended[k] = at

    for k, refs in (history.get("replaced") or {}).items():
        for v in refs if isinstance(refs, list) else [refs]:
            if k in notices and same_office(k, (v or {}).get("location")):
                end(k, (v or {}).get("at"))
    for n in notices.values():
        m = NOTAM_REF.match(n.get("text", "")) if n.get("source") == "aviation" else None
        if m and m.group(1) == n.get("id"):
            k = "aviation:" + m.group(3)
            if k in notices and same_office(k, n.get("location") or n.get("authority")):
                end(k, n.get("start_utc"))
        if n.get("cancelled"):
            end(n["key"], None)
    for k, n in notices.items():
        seen, last = n.get("last_seen_utc"), _end_of(n)
        if not seen or last is None:
            continue
        missed = [t for t in runs if seen < t < fmt(last)]
        if len(missed) >= MISSED:
            end(k, missed[0])
    drop, cut = set(), {}
    for k, at in ended.items():
        n = notices[k]
        at = at or n.get("last_seen_utc")
        start, last = _start_of(n), _end_of(n)
        if at is None or start is None or at <= fmt(start):
            drop.add(k)
        elif last is None or at < fmt(last):
            cut[k] = at
    return drop, cut


def cut_short(n: dict, at: str) -> dict:
    """A notice that ended while in force: its end, and its slots, stop at the time it was last seen."""
    out = {**n, "end_utc": at}
    if n.get("periods"):
        ps = [{"start_utc": p["start_utc"], "end_utc": min(p["end_utc"], at)} for p in n["periods"] if p["start_utc"] < at]
        out["periods"] = ps
        if not ps:
            out.pop("periods")
    return out


def dedupe(notices: dict[str, dict]) -> dict[str, dict]:
    """One entry for a warning published twice: under two numbers of the same office ("浙航警1110/2026" and "浙航警1110/26")
    or in Chinese and English ("琼航警273/26" and "HN265/26"). The same issuing country, the same place (3 km) and the
    same period. The Chinese original with a drawn area is kept; the other numbers are listed in "also"."""
    def rank(n):
        return (any(a["ring"] or a["radius_km"] for a in n.get("areas") or []), "航警" in n["id"], n.get("period_basis") == "notam-watch", len(n["id"]))
    out: dict[str, dict] = {}
    groups: list[list[str]] = []
    for k, n in notices.items():
        areas = n.get("areas") or []
        if n.get("source") != "maritime" or not n.get("country") or not areas or not n.get("start_utc"):
            out[k] = n
            continue
        home = next((g for g in groups if all(
            notices[x]["country"] == n["country"] and notices[x]["start_utc"] == n["start_utc"] and notices[x].get("end_utc") == n.get("end_utc")
            and A.distance_km(notices[x]["areas"][0]["centre"], areas[0]["centre"]) <= 3 for x in g)), None)
        (home.append(k) if home else groups.append([k]))
    for g in groups:
        g.sort(key=lambda k: rank(notices[k]), reverse=True)
        first = notices[g[0]]
        also = sorted({notices[k]["id"] for k in g[1:]} - {first["id"]})
        out[g[0]] = {**first, **({"also": also} if also else {})}
    return out


# ---------- vehicles ----------
# Vehicles flown from each site in recent years, with the orbits they usually go to (inclination, degrees).
# Sources: Launch Library 2 records (docs/data/launches/ll2.json) and the operators' announcements.
SITE_VEHICLES = {
    "文昌": [("長征5号", "低軌道・静止遷移・月惑星"), ("長征7号/7A号", "低軌道・静止遷移"), ("長征8号/8A号", "低軌道・太陽同期"),
             ("長征12号", "低軌道（千帆などの通信衛星群）")],
    "海陽（海上発射）": [("捷龍3号", "太陽同期"), ("長征11号（海上）", "低軌道・太陽同期"), ("引力1号", "太陽同期"),
                    ("谷神星1号（海上）", "太陽同期")],
    "酒泉": [("長征2C/2D/4C号", "低軌道・太陽同期"), ("長征2F号（有人）", "宇宙ステーション（約41度）"), ("快舟1A/11号", "太陽同期"),
             ("谷神星1号", "太陽同期"), ("朱雀2E/3号", "太陽同期"), ("力箭1号", "太陽同期"), ("双曲線1号", "太陽同期")],
    "太原": [("長征2C/2D号", "太陽同期"), ("長征4B/4C号", "太陽同期"), ("長征6号/6A号", "太陽同期・低軌道")],
    "西昌": [("長征3B/3C号", "静止遷移・北斗"), ("長征2C/2D号", "低軌道")],
    "西海（東倉里）": [("千里馬1型（衛星打上げ）", "太陽同期・極軌道"), ("弾道ミサイル", "—")],
    "平壌周辺": [("弾道ミサイル", "—")],
    "種子島": [("H3", "太陽同期・静止遷移"), ("H-IIA", "太陽同期・静止遷移")],
    "内之浦": [("イプシロン", "太陽同期・低軌道")],
    "羅老": [("ヌリ", "太陽同期")],
    "済州沖（海上発射）": [("固体燃料の宇宙発射体（国防科学研究所）", "低軌道・太陽同期")],
    "ボストーチヌイ": [("ソユーズ2", "太陽同期・低軌道"), ("アンガラ", "低軌道")],
}


def orbit_hint(inclination: float | None) -> str | None:
    if inclination is None:
        return None
    if inclination > 105:
        return None   # a launch towards the west: not a bearing to orbit
    if inclination >= 95:
        return "太陽同期軌道"
    if inclination >= 80:
        return "極軌道"
    if 38 <= inclination <= 44:
        return "低軌道（宇宙ステーションと同じ約41度）"
    if inclination <= 30:
        return "低傾斜（静止遷移など）"
    return "低軌道"


ROCKET_JA = [(r"^Long March ([\w/]+)(.*)$", r"長征\1号\2"), (r"^Kinetica[- ](\d)", r"力箭\1号"), (r"^Ceres-(\d)(.*)$", r"谷神星\1号\2"),
             (r"^Zhuque-(\d)(.*)$", r"朱雀\1号\2"), (r"^Kuaizhou[- ](\w+)", r"快舟\1"), (r"^Jielong-3", "捷龍3号"),
             (r"^Gravity-(\d)", r"引力\1号"), (r"^Hyperbola-(\d)(.*)$", r"双曲線\1号\2"), (r"^KSLV-2 Nuri", "ヌリ"),
             (r"^Mir$", "固体燃料の宇宙発射体（国防科学研究所）"), (r"^Chollima-1", "千里馬1型")]


def rocket_ja(name: str | None) -> str | None:
    for pat, rep in ROCKET_JA:
        if name and re.match(pat, name):
            return re.sub(pat, rep, name)
    return name


# ---------- zones.json ----------
def build(notices: dict[str, dict], sites: dict, now: datetime, ll2: list[dict] | None = None, att: dict | None = None) -> dict:
    """zones.json: the launches of the 区域 screen at `now`, and the falling areas over the Pacific, which are tied to none."""
    att = att or A.attribute(notices, ll2 or [], sites, now, DONE)
    return {"generated_utc": now.strftime(ISO), "kinds": KINDS, "launch_horizon_days": LAUNCH_HORIZON_DAYS,
            "launches": build_launches(ll2 or [], notices, sites, now, att), "falls": build_falls(notices, now, att)}


# ---------- launches first (owner, 2026-11-23) ----------
# The 区域 screen lists launches, with the notices that match them as supporting detail: East Asian launches of Launch
# Library 2 due within LAUNCH_HORIZON_DAYS, plus launches seen only in the notices (a known site lines up with the areas).
# A launch from an inland site (酒泉・太原・西昌) is listed only when a notice matches it. Interception airspace is not used.
LAUNCH_HORIZON_DAYS = 7
INLAND = {"酒泉", "太原", "西昌"}
DONE = {"Success", "Failure", "Partial Failure"}
LONG_SLOT = timedelta(days=3)     # a notice slot longer than this says "some time in the period", not the launch time
DAY_SLOT = timedelta(hours=24)    # a notice slot no longer than this belongs to one attempt (closing a notice-only launch)
SLACK = timedelta(hours=6)


def _t(s: str | None) -> datetime | None:
    if not s:
        return None
    s = s.replace("Z", "+00:00")
    if len(s) == 16 + 6:          # "2026-11-25T00:08+00:00"
        s = s[:16] + ":00" + s[16:]
    return datetime.fromisoformat(s).astimezone(timezone.utc)


slots_of = A.slots_of


def slot_for(n: dict, net: datetime | None) -> tuple[tuple[datetime, datetime] | None, int]:
    """(the notice's slot that holds the launch time, the number of its other slots: reserve days)."""
    ps = slots_of(n)
    if not ps:
        return None, 0
    if net is not None:
        for p in ps:
            if p[0] - SLACK <= net <= p[1] + SLACK:
                return p, len(ps) - 1
    return (ps[0], len(ps) - 1) if len(ps) == 1 else (None, len(ps))


def _holds(slot, net: datetime | None) -> bool:
    """Whether a slot holds the launch time (with SLACK)."""
    return bool(slot) and net is not None and slot[0] - SLACK <= net <= slot[1] + SLACK


def estimated_window(slots: list[tuple[datetime, datetime]]) -> tuple[datetime, datetime] | None:
    """Where the short slots of all matched notices overlap; None when there is no short slot or they do not overlap."""
    short = [p for p in slots if p and p[1] - p[0] <= LONG_SLOT]
    if not short:
        return None
    a, b = max(p[0] for p in short), min(p[1] for p in short)
    return (a, b) if a < b else None


def _notice_out(k: str, n: dict, net: datetime | None, candidate: bool, fit: dict | None = None) -> dict:
    slot, reserve = slot_for(n, net)
    other_day = bool(fit and fit.get("other_day"))
    if other_day:   # in force on another day at the launch's time of day: its own slot is shown
        slot, reserve = fit["slot"], max(0, len(slots_of(n)) - 1)
    polys = [r for a in n.get("areas") or [] for r in a["parts"]]
    long_ = bool(slot) and slot[1] - slot[0] > LONG_SLOT
    place = (fit or {}).get("place") or {}
    return {"key": k, "id": n["id"], "dataset": n["source"], "kind": n["kind"], "kind_ja": KINDS.get(n["kind"] or "", ""),
            "issuer": n["issuer"], "country": n["country"], "start_utc": n["start_utc"], "end_utc": n["end_utc"],
            "slot_start_utc": fmt(slot[0]) if slot else None, "slot_end_utc": fmt(slot[1]) if slot else None,
            "role": "other_day" if other_day else ("long" if long_ else ("main" if slot else "unknown")), "reserve_slots": reserve,
            **({"candidate": True} if candidate else {}), **({"also": n["also"]} if n.get("also") else {}),
            # how the notice was tied to the launch: on the pad, or downrange (with the angle between the long side of
            # the area and the direction of flight, when the area has a long side)
            **({"place": "pad" if place.get("pad") and not place.get("bearings") else "track"} if fit else {}),
            **({"axis_gap_deg": round(place["axis"], 1)} if place.get("axis") is not None else {}),
            "polygons": polys,
            "circles": [s for s in n.get("shapes", []) if s.get("kind") == "circle"], "text": n.get("text", ""),
            # the publisher's page of the notice (FAA NOTAM Search for aviation) and, for aviation, the FIR of field A
            "url": external(n.get("url")), "location": n.get("location")}


def _track(pad, azimuth: float | None) -> dict:
    return {"azimuth_deg": round(azimuth, 1), "inclination_deg": A.inclination(pad[0], azimuth)} if azimuth is not None else {}


def build_launches(ll2: list[dict], notices: dict[str, dict], sites: dict, now: datetime, att: dict | None = None) -> list[dict]:
    """The launches of the 区域 screen. Which notice belongs to which launch is decided in notam/attribution.py; this
    decides which launches are listed at `now` and writes them out."""
    horizon = now + timedelta(days=LAUNCH_HORIZON_DAYS)
    att = att or A.attribute(notices, ll2, sites, now, DONE)
    out = []
    for row in att["rows"]:
        r, net, pad = row["r"], row["net"], row["pad"]
        if r.get("status") in DONE or net > horizon or net < now - timedelta(days=2):
            continue
        site = row["site"]
        ns, short = [], []
        for k, f in sorted(row["notices"].items(), key=lambda kf: (bool(kf[1].get("other_day")), slots_of(notices[kf[0]])[0][0])):
            n = notices[k]
            slot = None if f.get("other_day") else slot_for(n, net)[0]
            if slot and slot[1] - slot[0] <= LONG_SLOT and _holds(slot, net):
                short.append(slot)
            if (_t(n.get("end_utc")) or now) >= now:
                ns.append(_notice_out(k, n, net, bool(f.get("candidate")), f))
        if site in INLAND and not ns:
            continue
        # a launch already past with no notice still in force is over (its result is not in the record yet)
        if net < now and not any((_t(x["end_utc"]) or net) >= now for x in ns):
            continue
        # the window: the short slots that hold the launch time (a notice for another day does not cut it to nothing)
        held = [(_t(x["slot_start_utc"]), _t(x["slot_end_utc"])) for x in ns if x["slot_start_utc"] and x["role"] != "other_day"]
        win = estimated_window([p for p in held if _holds(p, net)] or held)
        # the short slots that held the launch time have all closed (expired ones included) and the schedule's time is past:
        # the attempt is over, even while a long notice still covers its reserve days (a slip brings new day notices)
        if net < now and short and max(p[1] for p in short) < now:
            continue
        out.append({
            "id": "ll2:" + str(r.get("ll2_id")), "basis": "ll2", "name": r.get("name"), "rocket": r.get("rocket"), "rocket_ja": rocket_ja(r.get("rocket")),
            "provider": r.get("provider"), "status": r.get("status"), "net_utc": fmt(net),
            "window_start_utc": r.get("window_start_utc"), "window_end_utc": r.get("window_end_utc"),
            "orbit": r.get("orbit"), "mission_type": r.get("mission_type"), "url": r.get("url"), "slug": r.get("slug"),
            "site": {"name": site or r.get("location"), "lat": pad[0], "lon": pad[1], "country": row["country"] or r.get("country"),
                     "inland": site in INLAND, "pad": r.get("pad"), "method": "schedule"},
            **_track(pad, row["azimuth"]),
            "estimated_window": {"start_utc": fmt(win[0]), "end_utc": fmt(win[1])} if win else None,
            "notice_state": "matched" if ns else "waiting", "notices": ns,
        })
    # launches seen only in the notices: the group's site when it can be told, no site when it cannot
    for g in att["groups"]:
        a, b = g["window"]
        if b < now or a > horizon:
            continue
        if g["pad"] is None and all(F.is_pacific(notices[k]) for k in g["notices"]):
            continue   # listed with the falling areas (build_falls)
        ns = [_notice_out(k, notices[k], None, False, None) for k in g["notices"] if (_t(notices[k].get("end_utc")) or now) >= now]
        if not ns:
            continue
        # every slot of a day or less has closed: the attempt is over, even while a long notice still covers its reserve days
        # or a warning of a day and more (a 36-hour 粤航警 grouped with a 30-minute closure) is still in force
        short = sorted(p for k in g["notices"] for p in slots_of(notices[k]) if p[1] - p[0] <= DAY_SLOT)
        if short and max(p[1] for p in short) < now:
            continue
        # the attempt ahead: the first slots still open, and the slots that overlap them (earlier days are past attempts)
        # (the launching country's own notices and those that give the launch point set the day, when there are any)
        own = sorted(p for k in g["notices"] for p in slots_of(notices[k]) if p[1] - p[0] <= DAY_SLOT and p[1] >= now
                     and (A.launch_point(notices[k]) or (g["country"] and notices[k].get("country") == g["country"])))
        ahead = [p for p in short if p[1] >= now]
        lead = own[0] if own else (ahead[0] if ahead else None)
        first = [p for p in ahead if p[0] <= lead[1] and lead[0] <= p[1]] if lead else []
        win = estimated_window(first)
        start = (first[0][0] if first else a)
        if start > horizon:
            continue
        for x in ns:   # each notice shows its slot of that attempt; a notice of other days only is marked so
            mine = [p for p in slots_of(notices[x["key"]]) if first and p[1] - p[0] <= DAY_SLOT and p[0] <= first[-1][1] and first[0][0] <= p[1]]
            if mine:
                x.update(slot_start_utc=fmt(mine[0][0]), slot_end_utc=fmt(mine[0][1]), role="main",
                         reserve_slots=max(0, len(slots_of(notices[x["key"]])) - 1))
            elif first and x["role"] != "long" and x["slot_start_utc"]:
                x["role"] = "other_day"
        pad, name = g["pad"], g["site"]
        site = None
        if pad:
            site = {"name": name or "告知に記載の座標", "lat": pad[0], "lon": pad[1], "country": g["country"],
                    "inland": name in INLAND, "pad": None, "method": g["method"]}
        out.append({
            "id": f"notice:{start.strftime('%Y-%m-%dT%H:%MZ')}:{name or ('stated' if pad else 'unknown:' + ns[0]['id'])}",
            "basis": "notices", "name": None,
            "rocket": None, "rocket_ja": None, "provider": None, "status": None, "net_utc": None,
            "window_start_utc": fmt(start), "window_end_utc": fmt(b),
            "orbit": orbit_hint(g["inclination"]), "mission_type": None, "url": None, "slug": None,
            "site": site, **(_track(pad, g["azimuth"]) if pad else {}),
            **({"site_candidates": g["site_candidates"]} if g["site_candidates"] else {}),
            "vehicle_candidates": [{"name": a_, "orbit": b_} for a_, b_ in SITE_VEHICLES.get(name or "", [])],
            "estimated_window": {"start_utc": fmt(win[0]), "end_utc": fmt(win[1])} if win else None,
            "notice_state": "matched", "notices": ns,
        })
    out.sort(key=lambda x: (x["estimated_window"] or {}).get("start_utc") or x["net_utc"] or x["window_start_utc"] or "")
    return out


def build_falls(notices: dict[str, dict], now: datetime, att: dict) -> list[dict]:
    """The falling areas over the Pacific in force or beginning within LAUNCH_HORIZON_DAYS (notam/falls.py), in the shape of
    a launch with no site: what no launch, and no launch point, took."""
    horizon = now + timedelta(days=LAUNCH_HORIZON_DAYS)
    # a group with no launch point stays with the launches unless all of it lies over the Pacific
    taken = {k for row in att["rows"] for k in row["notices"]} | \
        {k for g in att["groups"] if g["pad"] is not None or not all(F.is_pacific(notices[k]) for k in g["notices"]) for k in g["notices"]}
    pool = {k: n for k, n in notices.items() if k not in taken and n.get("kind") in A.LAUNCH_KINDS and F.is_pacific(n) and slots_of(n)
            and max(s[1] for s in slots_of(n)) >= now}
    out = []
    for keys in F.groups(pool):
        slot = F.attempt([pool[k] for k in keys], now)
        if slot is None or slot[0] > horizon:
            continue
        ns = []
        for k in keys:
            x = F.shift_east(_notice_out(k, pool[k], None, False, None))
            mine = [p for p in slots_of(pool[k]) if p[0] <= slot[1] and slot[0] <= p[1]]
            if mine and mine[0][1] - mine[0][0] <= DAY_SLOT:
                x.update(slot_start_utc=fmt(mine[0][0]), slot_end_utc=fmt(mine[0][1]), role="main",
                         reserve_slots=sum(p[1] >= now for p in slots_of(pool[k])) - 1)   # the days still ahead after this one
            elif not mine:
                x["role"] = "other_day"
            ns.append(x)
        ns.sort(key=lambda x: {"main": 0, "other_day": 2}.get(x["role"], 1))
        out.append({
            "id": f"fall:{slot[0].strftime('%Y-%m-%dT%H:%MZ')}:{ns[0]['id']}", "basis": "fall", "name": None, "rocket": None, "rocket_ja": None,
            "provider": None, "status": None, "net_utc": None, "window_start_utc": fmt(slot[0]), "window_end_utc": fmt(slot[1]),
            "orbit": None, "mission_type": None, "url": None, "slug": None, "site": None, "region": F.region_of([pool[k] for k in keys]),
            "estimated_window": {"start_utc": fmt(slot[0]), "end_utc": fmt(slot[1])}, "notice_state": "matched", "notices": ns,
        })
    return sorted(out, key=lambda x: x["window_start_utc"])
