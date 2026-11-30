"""One model call per article, then checks against the article's own words.

The model's answer is never published as is. The strait word, the channel, the nation, the hull numbers, the
count of ships, the class names, the direction, the names and the attribution ("國防部表示") must have their
words in the text; the passage's date is read from the quoted words by rule (exercises/dates.py), not taken
from the model. An answer that does not pass the strait / nation / date checks is dropped with a reason.
"""
from __future__ import annotations

import json
import re
import urllib.request
from datetime import date, timedelta

from exercises import dates, extract

from . import schema as S

DIRECTION_WORDS = {
    "N": r"北上|向北|北進|北向|北へ|northbound|northward|(?:heading|sailing|moving|steaming|transit\w*)\s+(?:\w+\s+){0,2}north\b|to the north",
    "S": r"南下|向南|南進|南向|南へ|southbound|southward|(?:heading|sailing|moving|steaming|transit\w*)\s+(?:\w+\s+){0,2}south\b|to the south",
    "E": r"東進|东进|向東|向东|東へ|eastbound|eastward|(?:heading|sailing|moving|steaming)\s+(?:\w+\s+){0,2}east\b|into the (?:western )?pacific|太平洋へ|進入太平洋|驶入太平洋",
    "W": r"西進|西行|向西|西へ|westbound|westward|(?:heading|sailing|moving|steaming)\s+(?:\w+\s+){0,2}west\b|into the south china sea|南シナ海へ|進入南海|驶入南海",
}
# direction → (waters_from, waters_to), only where the geography gives one answer
WATERS_BY_DIR = {
    ("taiwan_strait", "N"): ("南シナ海", "東シナ海"), ("taiwan_strait", "S"): ("東シナ海", "南シナ海"),
    ("luzon", "E"): ("南シナ海", "太平洋"), ("luzon", "W"): ("太平洋", "南シナ海"),
    ("yonaguni_taiwan", "E"): ("東シナ海", "太平洋"), ("yonaguni_taiwan", "W"): ("太平洋", "東シナ海"),
}
STRAIT_WORDS = {
    "taiwan_strait": r"台灣海峽|台湾海峡|台海海峡|Taiwan Straits?|Formosa Strait|台湾海峡",
    "luzon": r"巴士海峽|巴士海峡|バシー|Bashi|Luzon Strait|呂宋海峽|吕宋海峡|ルソン海峡|Balintang|Babuyan|Batanes|バタン|バブヤン|バリンタン",
    "yonaguni_taiwan": r"與那國|与那国|Yonaguni",
}
TAIWAN_WORDS = r"台湾|台灣|Taiwan"
CHANNEL_WORDS = {"bashi": r"巴士|バシー|Bashi", "balintang": r"Balintang|バリンタン|巴林塘",
                 "babuyan": r"Babuyan|バブヤン|巴布延"}
CHINA_EXTRA = r"共軍|共军|共艦|共舰|共機|海警|山東艦|山东舰|遼寧艦|辽宁舰|福建艦|福建舰|Liaoning|Shandong carrier|PLA"
FORCE_WORDS = {
    "coast_guard": r"海警|coast ?guard|CCG|沿岸警備|海巡",
    "research": r"調査船|调查船|研究船|科考|科学考察|survey ship|survey vessel|research (?:ship|vessel)|oceanograph|測量|测量",
    "militia": r"海上民兵|民兵|maritime militia|militia",
    "navy": r"海軍|海军|navy|naval|PLAN|warship|destroyer|frigate|carrier|cruiser|corvette|submarine|軍艦|军舰|艦艇|舰艇|驅逐艦|驱逐舰|護衛艦|空母|航艦|航母|航空母艦|艦|舰",
}
FLAG_WORDS = {
    "has_cv": r"航母|航艦|航空母艦|空母|aircraft carrier|\bcarrier\b",
    "has_aor": r"補給艦|补给舰|補給|补给|supply ship|replenish|oiler|\bAOR\b",
    "has_agi": r"情報収集|情报搜集|電子偵察|电子侦察|情報艦|情报舰|intelligence[- ]gathering|intelligence ship|\bAGI\b|surveillance ship|spy ship",
    "has_sub": r"潜水艦|潛艦|潜艇|潛水艇|submarine",
}
CAT_FLAG = {"CV": "has_cv", "AOR": "has_aor", "AKS": "has_aor", "AGI": "has_agi", "SS": "has_sub", "SSN": "has_sub",
            "SSBN": "has_sub", "SSGN": "has_sub"}
# who an attribution names; the words must be in the text
ORG_WORDS = {
    "TW_MND": r"國防部|台湾国防部|台灣國防部|(?:Taiwan|Taipei)['’]?s?\s+(?:defen[cs]e ministry|Ministry of National Defen[cs]e|MND)|Taiwan(?:ese)? (?:defen[cs]e ministry|military)|ROC (?:Ministry of National Defen[cs]e|MND)|國軍|台湾軍",
    "TW_CGA": r"海巡署|海巡|Coast Guard Administration|\bCGA\b|台湾海巡",
    "PH_AFP": r"Armed Forces of the Philippines|\bAFP\b|フィリピン軍|比軍|菲军",
    "PH_NAVY": r"Philippine Navy|フィリピン海軍|比海軍|菲律宾海军",
    "PH_PCG": r"Philippine Coast Guard|\bPCG\b|フィリピン沿岸警備隊|Tarriela",
    "PH_NMC": r"National Maritime Council|国家海事評議会",
    "CN_MND": r"国防部|China['’]?s (?:defen[cs]e ministry|Ministry of National Defen[cs]e)|Chinese (?:defen[cs]e ministry|Ministry of National Defen[cs]e)|中国国防部",
    "CN_NAVY": r"中国海军|中国海軍|PLA Navy|\bPLAN\b|人民解放军海军",
    "CN_ETC": r"东部战区|東部戦区|東部戰區|Eastern Theat(?:er|re) Command",
    "CN_STC": r"南部战区|南部戦区|南部戰區|Southern Theat(?:er|re) Command",
    "CN_CCG": r"中国海警局|中国海警|China Coast Guard|海警局|\bCCG\b",
    "JP_JSO": r"統合幕僚監部|統幕|Joint Staff Office|Japan['’]?s Joint Staff|防衛省",
    "US_NAVY": r"US Navy|U\.S\. Navy|米海軍|7th Fleet|Seventh Fleet|第7艦隊",
    "US_INDOPACOM": r"INDOPACOM|Indo-Pacific Command|インド太平洋軍",
}
ORG_CODES = tuple(ORG_WORDS)
TRACKER_WORDS = r"\bAIS\b|MarineTraffic|VesselFinder|ship[- ]tracking|vessel[- ]tracking|tracking data|OSINT|open[- ]source|船舶追跡|船舶自動識別|Sentinel|satellite imagery|衛星画像"
DERIVED_NOTE = "曜日（または今日・昨日）と記事の日付から日付を求めた"
CN_SHIP = (r"共艦|共舰|共軍|共军|中共|解放軍|解放军|中[国國][海军軍艦舰]|中國海警|中国海警|海警|PLA\s*Navy|\bPLAN\b|PLA[^.。]{0,30}(?:ship|vessel|warship|carrier|destroyer|frigate|navy)|"
           r"Chinese\s+(?:warship|carrier|destroyer|frigate|navy|naval|vessel|ship|coast\s*guard|research|fleet|aircraft\s+carrier|submarine|cruiser)|Chinese\s+military\s+(?:ship|vessel|warship|aircraft\s+carrier)|"
           r"China['’]s\s+(?:navy|aircraft\s+carrier|carrier|warship|coast\s*guard|fleet)|China\s+Coast\s+Guard|\bCCG\b|"
           r"Liaoning|Shandong|遼寧|辽宁|山東艦|山东舰|福建[艦舰]|航艦|航母|空母|中国の(?:空母|軍艦|艦艇|駆逐艦)|中国艦|"
           r"Fujian\s+(?:aircraft\s+)?carrier|carrier\s+Fujian")
RU_SHIP = (r"Russian\s+(?:warship|navy|naval|destroyer|frigate|corvette|ship|vessel|fleet|submarine|cruiser)|ロシア(?:海軍|艦|軍艦)|露(?:海軍|艦)|"
           r"俄(?:罗斯)?(?:海军|軍艦|军舰|舰)|俄軍艦|俄羅斯海軍")
SPEECH = (r"\b(?:said|says|stated|states|announced|announces|reported|reports|disclosed|told|confirmed|added)\b|表示|指出|稱|称|宣布|宣佈|通報|通报|発表|公布|表明|發布|发布|说|說|述べ|明らかに")
_NO_SPLIT = "".join(f"(?<!{m})" for m in ("Nov", "Oct", "Sep", "Sept", "Dec", "Jan", "Feb", "Mar", "Apr", "Aug", "Jun", "Jul", "No", "Mr", "Ms", "Dr", "St"))
_SENT = re.compile(r"[\n。！？!?；;]+|(?<![A-Z])" + _NO_SPLIT + r"\.\s+(?=[A-Z“\"'])")


def sentences(doc: dict, text: str) -> list[str]:
    return [x.strip() for x in _SENT.split("\n".join([doc.get("title") or "", doc.get("summary") or "", text or ""])) if x and x.strip()]


def vessel_sentence(sents: list[str], strait: str, nation: str) -> bool:
    """Some sentence with a word of the strait also names a Chinese / Russian vessel (a text whose only ships in that
    sentence are the US Navy's or an ally's do not count)."""
    pat = {"CN": CN_SHIP, "RU": RU_SHIP, "CNRU": CN_SHIP + "|" + RU_SHIP}[nation]
    return any(has(x, STRAIT_WORDS[strait]) and has(x, pat) for x in sents)


def org_in_speech(sents: list[str], code: str) -> bool:
    """The organisation's words and a word of saying are in one sentence."""
    return any(has(x, ORG_WORDS[code]) and has(x, SPEECH) for x in sents)


OFFICIAL_KINDS = ("政府発表", "公式")

SYSTEM = f"""You read one news article or press release and extract ONE passage of Chinese or Russian military, coast guard, research-ship or maritime-militia vessels through the Taiwan Strait, the Luzon Strait (including the Bashi, Balintang and Babuyan channels) or the waters between Yonaguni and Taiwan, for a Japanese situational-awareness site. Answer with JSON only.

relevant=true ONLY when the text reports that such vessels (ships, not aircraft) actually passed / sailed through one of these straits, with the nation and what kind of vessels. relevant=false for: passages of other countries' ships (US, Japan, UK, Canada, Australia, France ...) even if Chinese ships shadowed them, aircraft only, exercises or blockades without a reported passage, plans, opinion, history, and texts where a strait is only background. When relevant=false answer only {{"relevant": false}} with every other field null, "" or [].

Fields:
- strait: taiwan_strait (Taiwan Strait), luzon (Luzon / Bashi / Balintang / Babuyan), yonaguni_taiwan (between Yonaguni and Taiwan).
- channel: bashi, balintang or babuyan only if the text names it; else null.
- nation: CN, RU, or CNRU (both together).
- force: navy, coast_guard, research, militia, other.
- dateText: the exact words in the text that say WHEN the vessels passed, copied as written (e.g. "11月14日", "Nov. 14", "今(14)日", "yesterday"); null if none. Never the publication time.
- dir: N, S, E or W only if the text says which way they went (northbound = N); else null.
- nShips: the number of vessels the text states for this passage as a number; null if not stated. Never estimate.
- units: one entry per vessel the text identifies: {{"cls": the class or type as written (e.g. "Type 055", "Renhai", "Luyang III", "Shandong"), or null, "hull": the hull/pennant number as written (digits), or null}}. Empty list if none.
- names: ship names exactly as written in the text (e.g. "福建", "Shandong"); [] if none.
- has_cv, has_aor, has_agi, has_sub: true if the text says the group included an aircraft carrier / supply ship / intelligence ship / submarine; otherwise null. Never false.
- attributedTo: which bodies the text says announced the passage, from this list only: {", ".join(ORG_CODES)}. [] if the text names none.
- attributionQuote: the exact words in the text that attribute it to that body (e.g. "國防部表示", "the Philippine Navy said"); null if none.
- tracker: true if the text says it comes from ship tracking, AIS, satellite imagery or OSINT; else false."""

SCHEMA = {
    "type": "object",
    "required": ["relevant", "strait", "channel", "nation", "force", "dateText", "dir", "nShips", "units", "names",
                 "has_cv", "has_aor", "has_agi", "has_sub", "attributedTo", "attributionQuote", "tracker"],
    "properties": {
        "relevant": {"type": "boolean"},
        "strait": {"enum": list(S.STRAITS) + [None]},
        "channel": {"enum": list(S.CHANNELS) + [None]},
        "nation": {"enum": list(S.NATIONS) + ["other", None]},
        "force": {"enum": list(S.FORCES) + [None]},
        "dateText": {"type": ["string", "null"]},
        "dir": {"enum": ["N", "S", "E", "W", None]},
        "nShips": {"type": ["integer", "null"]},
        "units": {"type": "array", "items": {"type": "object", "required": ["cls", "hull"],
                                             "properties": {"cls": {"type": ["string", "null"]}, "hull": {"type": ["string", "null"]}}}},
        "names": {"type": "array", "items": {"type": "string"}},
        "has_cv": {"type": ["boolean", "null"]}, "has_aor": {"type": ["boolean", "null"]},
        "has_agi": {"type": ["boolean", "null"]}, "has_sub": {"type": ["boolean", "null"]},
        "attributedTo": {"type": "array", "items": {"enum": list(ORG_CODES)}},
        "attributionQuote": {"type": ["string", "null"]},
        "tracker": {"type": "boolean"},
    },
}


def user_message(doc: dict, text: str, published_day: str | None) -> str:
    return (f"Publication date: {published_day or 'unknown'}\nSource: {doc.get('sourceName') or doc.get('source')}\n"
            f"Headline: {doc.get('title')}\nSummary: {doc.get('summary') or ''}\nText:\n{text}")


def ask(server: str, doc: dict, text: str, published_day: str | None, timeout: int = 900) -> dict:
    body = {
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user_message(doc, text, published_day)}],
        "chat_template_kwargs": {"enable_thinking": False},
        "temperature": 0, "max_tokens": 700, "cache_prompt": True,
        "response_format": {"type": "json_object", "schema": SCHEMA},
    }
    req = urllib.request.Request(server + "/v1/chat/completions", data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        res = json.loads(r.read().decode("utf-8"))
    content = res["choices"][0]["message"]["content"]
    start, end = content.find("{"), content.rfind("}")
    return json.loads(content[start:end + 1])


# ---------------------------------------------------------------- the checks

def has(source: str, pattern: str) -> bool:
    return re.search(pattern, source, re.I) is not None


_WEEKDAY_EN = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_WEEKDAY_CJK = "月火水木金土日"
_WEEKDAY_ZH = "一二三四五六日"


def weekday_of(t: str):
    """0 (Monday) .. 6 (Sunday) when the words are a weekday only (Wednesday, 水曜日, 週三, 星期三, 周三), else None."""
    m = re.search(r"\b(" + "|".join(_WEEKDAY_EN) + r")\b", t, re.I)
    if m:
        return _WEEKDAY_EN.index(m.group(1).lower())
    m = re.search(r"([月火水木金土日])曜", t)
    if m:
        return _WEEKDAY_CJK.index(m.group(1))
    m = re.search(r"(?:星期|週|周|礼拜|禮拜)([一二三四五六日天])", t)
    if m:
        return 6 if m.group(1) in "日天" else _WEEKDAY_ZH.index(m.group(1))
    return None


LOCAL_OFFSET_HOURS = 8     # Taiwan, the Philippines, China (an article's time zone, when the page gives none)


def local_day(ms, offset_minutes: int | None = None) -> str:
    """The publication day in the article's local time: the time zone the page gave (offset_minutes), else UTC+8."""
    from datetime import datetime, timezone
    off = LOCAL_OFFSET_HOURS * 60 if offset_minutes is None else offset_minutes
    return (datetime.fromtimestamp((ms or 0) / 1000, timezone.utc) + timedelta(minutes=off)).date().isoformat()


# 上週三・先週の水曜: the weekday of the calendar week before the publication day's week (Monday to Sunday).
_LAST_WEEK = re.compile(r"上週|上周|上星期|上礼拜|上禮拜|先週")
# English "last Wednesday": the latest Wednesday before the publication day (1 to 7 days back), as in news writing.
_LAST_EN = re.compile(r"\blast\s+(?:" + "|".join(_WEEKDAY_EN) + r")\b", re.I)
_DAY_BEFORE_YESTERDAY = re.compile(r"一昨日|前天|おととい|day\s*before\s*yesterday", re.I)


def passage_date(evidence, source: str, published: str | None):
    """(date, date_end, precision, derived) from the quoted words, or None. precision: day / days / month.
    `published` is the publication day in local time. derived: the day was worked out from a weekday, today,
    yesterday (the day before yesterday, last week's weekday) and the publication day. 當日・当日 ("that day") is
    not taken."""
    if not isinstance(evidence, str) or not evidence.strip() or not extract._contains(source, evidence[:60]):
        return None
    parsed = dates.parse(evidence, published)
    if parsed:
        s, e, prec = parsed
        if prec == "part":
            return s[:8] + "01", None, "month", False
        return (s, None, "day", False) if s == e else (s, e, "days", False)
    if not published:
        return None
    pub = date.fromisoformat(published)
    t = extract._norm(evidence)
    if _DAY_BEFORE_YESTERDAY.search(t):
        return (pub - timedelta(days=2)).isoformat(), None, "day", True
    if re.search(r"昨日|昨天|昨晚|yesterday", t):
        return (pub - timedelta(days=1)).isoformat(), None, "day", True
    m = re.search(r"[(（](\d{1,2})[)）]日|^[^\d]{0,3}(\d{1,2})日$", t)
    if m:        # 今(14)日: a day of the publication month (or of the month before), local time
        d = int(m.group(1) or m.group(2))
        for back in (0, 1):
            y, mo = pub.year, pub.month - back
            if mo < 1:
                y, mo = y - 1, 12
            try:
                cand = date(y, mo, d)
            except ValueError:
                continue
            if cand <= pub:
                return cand.isoformat(), None, "day", False
        return None
    if re.search(r"今日|今天|本日|today|this morning|今早|今晨", t):
        return published, None, "day", True
    tw = re.sub(r"\s+", " ", evidence.translate(extract._Z2H)).lower()
    wd = weekday_of(tw)
    if wd is not None:
        if _LAST_WEEK.search(tw):    # 上週三: the week before the publication day's week (Monday to Sunday)
            monday = pub - timedelta(days=pub.weekday())
            return (monday - timedelta(days=7 - wd)).isoformat(), None, "day", True
        if _LAST_EN.search(tw):      # "last Wednesday": the latest such weekday before the publication day
            back = (pub.weekday() - wd) % 7 or 7
            return (pub - timedelta(days=back)).isoformat(), None, "day", True
        # the latest such weekday up to and including the publication day (at most 6 days before)
        return (pub - timedelta(days=(pub.weekday() - wd) % 7)).isoformat(), None, "day", True
    return None


def count_supported(source: str, n) -> bool:
    if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= 99:
        return False
    if extract._number_in(source, n):
        return True
    words = [w for w, v in extract._NUM_WORDS.items() if v == n]
    for w in words:
        if w.isascii():
            if re.search(rf"\b{w}\b", source, re.I):
                return True
        elif re.search(rf"{w}\s*(?:艘|隻|艦|舰|艇|架|船)", source):
            return True
    return False


def hull_supported(source: str, h) -> bool:
    """A hull number only where the text writes it as a hull number: (17), 舷號17, 17號, hull number 17, No. 17, #17,
    pennant 17, 艦番号17, or right after a ship word (vessel 3301). "17 aircraft" and a bare 17 are not."""
    if not isinstance(h, str) or not re.fullmatch(r"\d{2,5}", h.strip()):
        return False
    h = h.strip()
    t = source.translate(extract._Z2H)
    n = rf"(?<!\d){h}(?!\d)"
    pats = [rf"[(（]\s*{h}\s*[)）](?!\s*日)", rf"舷[號号牌]?\s*[:：]?\s*{n}", rf"(?<!\d){h}\s*[號号](?!\s*(?:颱|台风|颱風|線|线|线路|房|機))",
            rf"hull\s*(?:number|no\.?|#)?\s*[:：]?\s*{n}", rf"pennant\s*(?:number|no\.?|#)?\s*{n}", rf"\bNo\.?\s*{n}", rf"#\s*{n}",
            rf"艦番号\s*{n}", rf"番号\s*{n}", rf"(?:vessel|ship|cutter|CCG|coast guard|海警船?|警船|艦|舰|艇)\s*(?:No\.?\s*)?{n}"]
    return any(re.search(p, t, re.I) for p in pats)


_FUJIAN_SHIP = re.compile(r"福建[艦舰號号]|[航空]母[艦舰]?\s*[「『]?福建|空母[「『]?福建|航艦福建|航母福建|carrier\s+(?:the\s+)?Fujian|Fujian\s+(?:aircraft\s+)?carrier|"
                          r"Fujian\s+warship|Fujian\s+\(", re.I)


def fujian_ship(source: str) -> bool:
    """福建 / Fujian as the carrier (福建艦, 福建號, 航艦福建, carrier Fujian, Fujian aircraft carrier), not the province."""
    return _FUJIAN_SHIP.search(source) is not None


def name_supported(source: str, n: str) -> bool:
    if re.fullmatch(r"福建|Fujian", n.strip(), re.I):
        return fujian_ship(source)
    return extract._contains(source, n)


def _norm_nation(v, source: str):
    cn = has(source, extract.COUNTRY_WORDS["中国"]) or has(source, CHINA_EXTRA)
    ru = has(source, extract.COUNTRY_WORDS["ロシア"])
    if v == "CN" and cn:
        return "CN"
    if v == "RU" and ru:
        return "RU"
    if v == "CNRU" and cn and ru:
        return "CNRU"
    return None


def validate(value: dict, doc: dict, text: str, published_day: str | None, checked: str | None = None) -> dict:
    """{"relevant": False, "reason": ...} or {"relevant": True, "row": {ledger columns without event_id}}."""
    v = value if isinstance(value, dict) else {}

    def no(reason):
        return {"relevant": False, "reason": reason}

    if v.get("relevant") is not True:
        return no("not a passage")
    source = " ".join([doc.get("title") or "", doc.get("summary") or "", text or ""])
    strait = v.get("strait")
    if strait not in S.STRAITS:
        return no("no strait")
    if not has(source, STRAIT_WORDS[strait]) or (strait == "yonaguni_taiwan" and not has(source, TAIWAN_WORDS)):
        return no("strait word not in text")
    nation = _norm_nation(v.get("nation"), source)
    if not nation:
        return no("nation not in text")
    sents = sentences(doc, text)
    if not vessel_sentence(sents, strait, nation):
        return no("no Chinese / Russian vessel in the sentence with the strait word")
    d = passage_date(v.get("dateText"), source, published_day)
    if not d:
        return no("no passage date in text")
    start, end, precision, derived = d
    if published_day:
        pub = date.fromisoformat(published_day)
        first = date.fromisoformat(start)
        if first > pub + timedelta(days=1) or (pub - first).days > 45:
            return no("passage date far from publication")
    channel = v.get("channel") if strait == "luzon" and v.get("channel") in S.CHANNELS and has(source, CHANNEL_WORDS[v["channel"]]) else None

    rows = S.classes()
    hulls, units, flags_from_cat = [], [], set()
    force = v.get("force") if v.get("force") in S.FORCES and (v.get("force") == "other" or has(source, FORCE_WORDS[v["force"]])) else "other"
    for u in (v.get("units") or [])[:20]:
        if not isinstance(u, dict):
            continue
        hull = u.get("hull").strip() if hull_supported(source, u.get("hull")) else None
        label = u.get("cls") if isinstance(u.get("cls"), str) else None
        cls = S.resolve_class(label, source, rows) if label else None
        if cls and cls["class_nato"] == "Fujian" and not (fujian_ship(source) or has(source, "フージェン|Type 003")):
            cls = None     # 福建 as a province
        if cls and cls["nation"] not in S.NATION_OK[nation]:
            cls = None
        if hull and hull not in hulls:
            hulls.append(hull)
        if cls:
            flags_from_cat.add(CAT_FLAG.get(cls["type_cat"]))
            units.append(f"{cls['class_jp']}({hull})" if hull else cls["class_jp"])
        elif hull and force == "coast_guard" and re.fullmatch(r"\d{4}", hull):
            units.append(f"中国海警船({hull})")
    names = []
    for n in (v.get("names") or [])[:8]:
        if isinstance(n, str) and 1 < len(n.strip()) <= 30 and name_supported(source, n) and n.strip() not in names:
            names.append(n.strip())
    if force == "research" and not units and names:
        units = [f"調査船「{n}」" for n in names[:3]]
    n_units = v.get("nShips") if count_supported(source, v.get("nShips")) else None
    if n_units is not None and len(hulls) > n_units:
        n_units = None
    flags = {}
    for k in S.FLAGS:
        if k in flags_from_cat or (v.get(k) is True and has(source, FLAG_WORDS[k])):
            flags[k] = 1
        else:
            flags[k] = None
    direction = v.get("dir") if v.get("dir") in DIRECTION_WORDS and has(source, DIRECTION_WORDS[v["dir"]]) else None
    waters = WATERS_BY_DIR.get((strait, direction))
    if not waters:
        direction = None
    # who published it
    quote = v.get("attributionQuote") if isinstance(v.get("attributionQuote"), str) else None
    quote_ok = bool(quote) and len(quote.strip()) >= 3 and extract._contains(source, quote)
    orgs = [c for c in (v.get("attributedTo") or []) if c in ORG_WORDS and org_in_speech(sents, c)] if quote_ok else []
    orgs = list(dict.fromkeys(orgs))
    if orgs == ["JP_JSO"] and strait == "yonaguni_taiwan":
        return no("published only by the 統幕 (in the jso data)")
    tracker = v.get("tracker") is True and has(source, TRACKER_WORDS)
    if orgs:
        official_page = doc.get("kind") in OFFICIAL_KINDS
        basis = "official" if official_page else "official_via_media"
        reporter = orgs if official_page else orgs + ["MEDIA"]
        confidence = "高"
    elif tracker:
        basis, reporter, confidence = "osint", ["MEDIA", "OSINT"], "低"
    else:
        basis, reporter, confidence = "media", ["MEDIA"], "低"
    note = DERIVED_NOTE if derived else None     # a fixed sentence only: the model's own words are not published
    row = {
        "date": start, "date_end": end, "date_precision": precision, "pub_date": published_day,
        "nation": nation, "force": force, "strait": strait, "channel": channel,
        "dir": direction, "waters_from": waters[0] if waters else None, "waters_to": waters[1] if waters else None,
        "units": " / ".join(units) or None, "names": "、".join(names) or None, "n_units": n_units,
        "hulls": " ".join(hulls) or None, **flags,
        "reporter": " ".join(c for c in S.REPORTERS if c in reporter), "basis": basis, "confidence": confidence,
        "url": doc.get("url"), "title": (doc.get("title") or "")[:200] or None, "more_urls": None,
        "note": note, "checked": checked,
    }
    return {"relevant": True, "row": row}
