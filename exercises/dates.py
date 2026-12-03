"""Dates from the words of the source, by rule (the model's own dates are not used).

The model quotes the words that give the period (dateEvidence). This module reads those
words and returns the period only when they state it: a day, a span of days, or a part of
a month (上旬・中旬・下旬, early/mid/late). Relative words (先日, 日前, this week, Tuesday,
early this month) are not turned into days; neither is a page's own time stamp
("2026-11-07 16:07"). A year missing from the words is taken from the publication day,
and only when the publication day is known.

    parse("令和８年１１月１７日（火）から同月２０日（金）までの間", "2026-11-13")
        → ("2026-11-17", "2026-11-20", "day")
    parse("9月中旬至10月上旬", "2026-10-12") → ("2026-09-11", "2026-10-10", "part")
    parse("日前", "2026-11-14") → None
"""
import calendar
import re
from datetime import date, timedelta

_Z2H = str.maketrans("０１２３４５６７８９／－～：", "0123456789/-~:")
MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
MONTHS.update({m.lower(): i for i, m in enumerate(calendar.month_abbr) if m})
MONTHS["sept"] = 9
# A month name is a whole word: "mar" in "marines", "dec" in "decks" or "decisions" is not a month.
_MON = r"(?<![a-z])(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)(?![a-z])\.?"
_PART = {"上旬": (1, 10), "中旬": (11, 20), "下旬": (21, 31), "上中旬": (1, 20), "中下旬": (11, 31),
         "early": (1, 10), "mid": (11, 20), "late": (21, 31)}
_RELATIVE = re.compile(r"日前|近日|先日|最近|本周|上周|今週|先週|昨日|今日|明日|this (week|month)|last (week|month)|next (week|month)|"
                       r"monday|tuesday|wednesday|thursday|friday|saturday|sunday|yesterday|today|tomorrow|recently|earlier this", re.I)


_LENGTH_AFTER_START = re.compile(r"\s*(?:から|より|起)\s*(?:の\s*)?(?:(\d{1,3})\s*日間|(?:为期|為期)?\s*(\d{1,3})\s*天)")

_LENGTH_BEFORE_END = re.compile(r"\s*(?:まで(?:の)?|に?終了した|に?終わった)\s*(\d{1,3})\s*日間")


_COUNT_AFTER = re.compile(r"\s*(?:locations?|sites?|places|ships?|vessels?|aircraft|jets?|planes?|countries|nations|troops|personnel|people|"
                          r"soldiers|sailors|marines|participants|units?|teams?|areas?|islands?|bases?|days?|weeks?|hours?)\b", re.I)


def _day(y, m, d):
    try:
        last = calendar.monthrange(y, m)[1]
        return date(y, m, min(d, last))
    except (ValueError, TypeError):
        return None


# A month without a year is placed at most this many days after the report: reports name coming exercises weeks ahead,
# while a month further on is nearly always a past one (2026-11-19: an accident of "4月21日" was placed in April 2027).
AHEAD_DAYS = 120


def _year_for(m, published):
    """The year of a month without a year: the closest to the publication, never more than AHEAD_DAYS after it."""
    if not published:
        return None
    p = date.fromisoformat(published)
    best = None
    for y in (p.year - 1, p.year, p.year + 1):
        d = _day(y, m, 15)
        if not d or (d - p).days > AHEAD_DAYS:
            continue
        if best is None or abs((d - p).days) < abs((best - p).days):
            best = d
    return best.year if best else p.year


def not_named_month(t, days, published):
    """A span of two days of the month with no month anywhere in the words ("7日至22日"), and a known publication day."""
    return bool(published) and len(days) == 2 and not re.search(r"\d\s*月", t) and all(x.group(2) for x in days) and \
        int(days[0].group(2)) < int(days[1].group(2)) and re.search(r"至|から|～|~|-|到", t[days[0].end():days[1].start()]) is not None


def _clean(text):
    t = (text or "").translate(_Z2H)
    t = re.sub(r"[（(][月火水木金土日一二三四五六七][)）]", "", t)   # weekdays in brackets
    return re.sub(r"\s+", " ", t).strip()


def parse(evidence, published=None):
    """(start, end, precision) or None. precision: 'day' or 'part' (a part of a month)."""
    t = _clean(evidence)
    if not t:
        return None
    if re.search(r"\d{4}-\d{1,2}-\d{1,2}[ T]\d{1,2}:\d{2}", t):
        return None   # a page's time stamp, not the event's period
    era = re.search(r"令和(\d+)年", t)
    year_in_text = 2018 + int(era.group(1)) if era else None
    m = re.search(r"(20\d{2})\s*(?:年|/|-|\.)", t) or re.search(r"\b(20\d{2})\b", t)
    if not year_in_text and m:
        year_in_text = int(m.group(1))

    def year(mo):
        return year_in_text or _year_for(mo, published)

    # Chinese / Japanese: M月D日 … (至|から|～|-) (M月)?D日, and parts of months
    # "10日間" / "3日前" are a length or a relative day, not a day of the month.
    ja = list(re.finditer(r"(?<!\d)(?:(\d{1,2})月)?(\d{1,2})日(?!間|前|後|以内)|(?<!\d)(\d{1,2})月(上中旬|中下旬|上旬|中旬|下旬)", t))
    if ja:
        points, month, precision = [], None, "day"
        for x in ja:
            if x.group(4):
                month = int(x.group(3))
                lo, hi = _PART[x.group(4)]
                points.append((month, lo, hi))
                precision = "part"
            else:
                if x.group(1):
                    month = int(x.group(1))
                elif re.search(r"同月", t[max(0, x.start() - 3):x.start()]) is None and month is None:
                    month = None
                if month is None and not_named_month(t, ja, published):
                    month = int(published[5:7])   # "7日至22日": a span of days without a month, in the month of the report
                if month is None:
                    return None
                d = int(x.group(2))
                points.append((month, d, d))
        y0 = year(points[0][0])
        if y0 is None:
            return None
        s = _day(y0, points[0][0], points[0][1])
        last = points[-1]
        y1 = y0 + (1 if last[0] < points[0][0] else 0)
        e = _day(y1, last[0], last[2])
        # "11月3日から10日間" / "11月3日起为期10天": a length right after a start day (から・より・起) → its last day.
        # "11月14日までの3日間" / "11月14日に終了した5日間": the day is the last day of the length.
        # A length anywhere else in the text is not used.
        length = _LENGTH_AFTER_START.match(t, ja[0].end())
        to_end = _LENGTH_BEFORE_END.match(t, ja[0].end())
        if len(points) == 1 and precision == "day" and s and (length or to_end):
            n = int(length.group(1) or length.group(2)) if length else int(to_end.group(1))
            if 1 <= n <= 366:
                if length:
                    e = s + timedelta(days=n - 1)
                else:
                    s = s - timedelta(days=n - 1)
        if not s or not e or e < s:
            return None
        return s.isoformat(), e.isoformat(), precision
    if _RELATIVE.search(t) and not re.search(_MON + r"\s+\d", t, re.I):
        return None
    # English: (early|mid|late) Month; Month D(–D| to Month D)
    part = re.search(r"\b(early|mid|late)[- ]" + _MON, t, re.I)
    if part:
        name = part.group(2).lower().rstrip(".")
        mo = MONTHS.get(name) or MONTHS.get(name[:3])
        y0 = year(mo)
        if y0 is None:
            return None
        lo, hi = _PART[part.group(1).lower()]
        return _day(y0, mo, lo).isoformat(), _day(y0, mo, hi).isoformat(), "part"
    # "19 to 29 October", "19–29 Oct 2026"
    span = re.search(r"\b(\d{1,2})\s*(?:to|through|-|–|~)\s*(\d{1,2})\s+" + _MON, t, re.I)
    if span:
        name = span.group(3).lower().rstrip(".")
        mo = MONTHS.get(name) or MONTHS.get(name[:3])
        y0 = year(mo)
        s, e = (_day(y0, mo, int(span.group(1))), _day(y0, mo, int(span.group(2)))) if y0 else (None, None)
        return (s.isoformat(), e.isoformat(), "day") if s and e and e >= s else None
    en = list(re.finditer(_MON + r"\s+(\d{1,2})\b|\b(\d{1,2})\s+" + _MON, t, re.I))
    if en:
        points = []
        for x in en:
            name = (x.group(1) or x.group(4)).lower().rstrip(".")
            mo = MONTHS.get(name) or MONTHS.get(name[:3])
            d = int(x.group(2) or x.group(3))
            points.append((mo, d))
        # "Oct. 24–30": a second day after a dash belongs to the same month
        # "November 17 to 27", "Nov. 9 through 22": the same with words
        tail_from = en[-1].end() - 2
        tail = re.search(r"\d{1,2}\s*(?:[-–~]|\bto\b|\bthrough\b|\buntil\b)\s*(\d{1,2})\b(?!\s*[:/])(?!\s*" + _MON + ")",
                         t[tail_from:], re.I)
        # the second number is a later day, not a count ("Nov. 5 to 12 locations")
        if len(points) == 1 and tail and int(tail.group(1)) >= points[0][1] and not _COUNT_AFTER.match(t, tail_from + tail.end()):
            points.append((points[0][0], int(tail.group(1))))
        y0 = year(points[0][0])
        if y0 is None:
            return None
        s = _day(y0, *points[0])
        y1 = y0 + (1 if points[-1][0] < points[0][0] else 0)
        e = _day(y1, *points[-1])
        if not s or not e or e < s:
            return None
        return s.isoformat(), e.isoformat(), "day"
    iso = list(re.finditer(r"(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})", t))
    if iso and re.fullmatch(r"20\d{2}[-/.]\d{1,2}[-/.]\d{1,2}", t) and (not published or t.replace("/", "-") == published):
        return None   # a bare date in the page's own format: the page's date, not the event's
    if iso:
        s = _day(*map(int, iso[0].groups()))
        e = _day(*map(int, iso[-1].groups()))
        if s and e and e >= s:
            return s.isoformat(), e.isoformat(), "day"
    return None
