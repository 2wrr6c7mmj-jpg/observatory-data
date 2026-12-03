"""One model call per source document, then checks against the source text.

The model's answer is never published as is: names must appear in the text,
dates need words quoted from the text, and counts (ships, aircraft, people)
must appear as numbers in the text. The area is one id from regions.py.
"""
import json
import re
import urllib.request

from . import dates, regions

KINDS = ["exercise", "live_fire", "deployment"]
STATUSES = ["planned", "ongoing", "completed", "unknown"]

SYSTEM = f"""You read one news article or official press release and extract a concrete military exercise, drill, training event, live-fire event or large deployment of armed forces, for a Japanese situational-awareness site. Answer with JSON only.

relevant=true ONLY when the text reports a specific, real-world event of this kind with participants and a place or time: a named or unnamed exercise or drill, joint training between countries, live-fire or missile firing drills, or a large naval/air deployment that the text itself presents as an exercise, drill or show of force.
relevant=false for: port visits alone, strait transits alone, ceremonies, individual or classroom training, procurement, policy, budgets, opinion, and texts that only mention an exercise in passing or as background. If the text reports several events, pick the main one.
When relevant=false, answer only {{"relevant": false}} with every other field null, "" or [] (region "other", status "unknown"): write nothing else.

Fields (Japanese for text fields):
- kind: exercise (exercise, drill, joint training), live_fire (firing or missile drills), deployment (large deployment presented as a drill or show of force).
- name: the exercise's own name exactly as written in the text, often in quotes or with a year; null if none. Not the name of an earlier exercise the text only recalls, and not a description.
- titleJa: a short factual Japanese headline (who, what, where), at most 30 characters.
- countries: participating countries, always in Japanese katakana/kanji as listed here (日本, 米国, 中国, ロシア, 韓国, 北朝鮮, 台湾, フィリピン, 豪州, インド, インドネシア, ベトナム, パキスタン, …), even when the text is Chinese or English. Not countries only mentioned. In Chinese, 中巴 is China–Pakistan, 印尼 is Indonesia (not India), 中越 is China–Vietnam.
- region: exactly one id from this list (the main area of the event; a sea named in the text wins over a nearby island):
{regions.prompt_list()}
- place: the place in Japanese as specific as the text states (e.g. 日向灘, 嘉手納基地); null if not stated.
- forces: the participating units, ships, aircraft and people of THIS text, in Japanese, concise, at most 120 characters; null if the text does not state them. Never fill it from anything but this text.
- ships, aircraft, personnel: totals the text states as numbers; null when the text gives no number. Never estimate.
- content: what is trained or done, in Japanese, one sentence of at most 60 characters, facts from the text only; null if not stated.
- start, end: YYYY-MM-DD only when the text states the event's dates (not the publication date or the page's time stamp). Same date for both for a single day; end=null when unknown.
- dateEvidence: the exact words in the text that state when the event takes place, copied as written (e.g. a date, a span of dates, a part of a month), or null. Never the page's publication time.
- status: planned (announced for the future), ongoing (underway at publication), completed (finished), unknown."""

SCHEMA = {
    "type": "object",
    "required": ["relevant", "kind", "name", "titleJa", "countries", "region", "place", "forces", "ships",
                 "aircraft", "personnel", "content", "start", "end", "dateEvidence", "status"],
    "properties": {
        "relevant": {"type": "boolean"},
        "kind": {"enum": KINDS + [None]},
        "name": {"type": ["string", "null"]},
        "titleJa": {"type": "string"},
        "countries": {"type": "array", "items": {"type": "string"}},
        "region": {"type": "string", "enum": regions.IDS},
        "place": {"type": ["string", "null"]},
        "forces": {"type": ["string", "null"]},
        "ships": {"type": ["integer", "null"]},
        "aircraft": {"type": ["integer", "null"]},
        "personnel": {"type": ["integer", "null"]},
        "content": {"type": ["string", "null"]},
        "start": {"type": ["string", "null"]},
        "end": {"type": ["string", "null"]},
        "dateEvidence": {"type": ["string", "null"]},
        "status": {"type": "string", "enum": STATUSES},
    },
}

_Z2H = str.maketrans("０１２３４５６７８９，", "0123456789,")

# Whose official word a source is (also used by merge.confidence).
OFFICIAL_COUNTRY = {"jso": "日本", "mod": "日本", "mofa": "日本", "navy": "米国", "dvids": "米国", "kremlin": "ロシア",
                    "cn-mod": "中国"}
_TAKES_PART = re.compile(r"参加|共同訓練|共同演習|合同演習|派遣|联合演习|联合训练|joint exercise|participat", re.I)

# A country stays only when the text names it (the model has mixed up 中巴 → Bahrain and 印尼 → India).
# The words must name the country, not an ordinary word or a place named after it: "us" (pronoun), "plan",
# 披露・露出・暴露, the South China Sea, the Philippine Sea, the Sea of Japan, インド太平洋, 中国地方, 内モンゴル,
# AFP (the news agency), and 日米 in 「11日米軍が」 are not countries. Abbreviations in capitals (US, PLA, PLAN, ROK,
# ADF) count only in capitals.
_DAY_BEFORE = r"(?<![0-9〇一二三四五六七八九十百同毎前昨本今翌先期終初休祝平曜土連半隔])"   # 「11日米…」「本日米…」
_ZH_IN = r"(?<![空途集其之习習练練训訓])"   # 「演习中俄方」: 中 as "in", not China
COUNTRY_WORDS = {
    "日本": r"日本(?!海(?!上自|軍|军))|(?<!sea of )japan|自衛隊|jsdf|jmsdf|jgsdf|jasdf|海自|陸自|空自|"
            + _DAY_BEFORE + r"(?:日米|日豪|日比(?!谷|較|率)|日印|日英|日仏|日韓|日方)",
    "米国": r"(?<![南北])(?:米国|米軍|米海|米空|米陸|米海兵|米比(?!較|率)|米韓|米豪)|アメリカ|united states|\bu\.s\b\.?|(?-i:\bUSA?\b)|"
            r"(?-i:\bUSMC\b)|(?<!latin )(?<!south )(?<!central )american|美国|美军|美方|"
            + _DAY_BEFORE + r"日米|indopacom|7th fleet",
    "中国": r"中国(?!地方|四国|・四国|地区|山地|自動車道|電力|新聞)|中[华華](?!民[国國])|(?<!south )(?<!east )china|chinese|"
            r"(?-i:\bPLA(?:N|AF|RF)?\b)|解放军|解放軍|中方|中共|"
            + _ZH_IN + r"(?:中俄|中巴|中越(?!地|沖)|中印|中泰|中柬)|战区|戦区|武警|人民武装警察",
    "ロシア": r"ロシア|russia|俄|россия|российск|露(?:軍|海軍|空軍|陸軍|国(?!境)|側|政府|大統領|国防|外務|太平洋|艦|首相|紙|中|朝)|"
              r"[日中米英仏独印対訪親反]露(?![出天呈見骨店光営わ])",
    "韓国": r"韓国|south korea|(?-i:\bROK\b)|韩国|米韓|대한민국",
    "北朝鮮": r"北朝鮮|north korea|dprk|朝鲜(?!半岛|战争)|朝鮮人民軍",
    "台湾": r"台湾(?!海峡)|台灣(?!海峽)|taiwan(?! strait)|國軍",
    "フィリピン": r"フィリピン(?!海(?!軍|兵))|philippine(?!s? sea)|菲律宾(?!海(?!军))|(?<![南北])米比(?!較|率)|"
                 + _DAY_BEFORE + r"日比(?!谷|較|率)|比海軍|比軍",
    "豪州": r"豪州|オーストラリア|australia|澳大利亚|日豪|米豪|豪海軍|豪軍|(?-i:\bADF\b)",
    "インド": r"インド(?!ネシア|洋|太平洋)|\bindia\b|indian (?:navy|army|air force|armed)|印度(?!尼|洋|太平洋|-太平洋)|"
              + _DAY_BEFORE + r"日印",
    "インドネシア": r"インドネシア|indonesia|印度尼西亚|印尼",
    "ベトナム": r"ベトナム|vietnam|viet nam|越南|" + _ZH_IN + r"中越(?!地|沖)",
    "パキスタン": r"パキスタン|pakistan|巴基斯坦|" + _ZH_IN + r"中巴",
    "バーレーン": r"バーレーン|bahrain|巴林",
    "タイ": r"タイ王国|タイ軍|タイ海軍|日タイ|米タイ(?!ム|プ|ヤ|ル)|thailand|\bthai\b|泰国|" + _ZH_IN + r"中泰",
    "マレーシア": r"マレーシア|malaysia|马来西亚",
    "シンガポール": r"シンガポール|singapore|新加坡",
    "カンボジア": r"カンボジア|cambodia|柬埔寨|" + _ZH_IN + r"中柬",
    "英国": r"英国|イギリス|british|united kingdom|royal navy|" + _DAY_BEFORE + r"日英|英海軍|英軍",
    "フランス": r"フランス|france|french|法国|" + _DAY_BEFORE + r"日仏|仏海軍|仏軍",
    "ドイツ": r"ドイツ|germany|german|德国",
    "カナダ": r"カナダ|canada|canadian|加拿大",
    "ニュージーランド": r"ニュージーランド|new zealand|新西兰",
    "モンゴル": r"(?<!内)モンゴル|(?<!inner )mongolia|蒙古国",
}
_NUM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
              "ten": 10, "eleven": 11, "twelve": 12, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6,
              "七": 7, "八": 8, "九": 9, "十": 10}


def user_message(doc: dict, text: str, published_day: str) -> str:
    return (f"Publication date: {published_day}\nSource: {doc.get('sourceName') or doc.get('source')}\n"
            f"Headline: {doc.get('title')}\nSummary: {doc.get('summary') or ''}\n"
            f"Text:\n{text or '(body unavailable; use the headline and summary only)'}")


def ask(server: str, doc: dict, text: str, published_day: str, timeout: int = 900) -> dict:
    body = {
        "messages": [{"role": "system", "content": SYSTEM},
                     {"role": "user", "content": user_message(doc, text, published_day)}],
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
    out = json.loads(content[start:end + 1])
    t = res.get("timings") or {}
    ask.last_timings = {k: t.get(k) for k in ("prompt_n", "prompt_ms", "predicted_n", "predicted_ms", "cache_n")}
    return out


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", (s or "").translate(_Z2H)).lower()


def _contains(source: str, needle: str) -> bool:
    n = _norm(needle)
    return bool(n) and n in _norm(source)


def _number_in(source: str, n) -> bool:
    """`n` is a number of the source, not the day, month or year of a date in it."""
    if not isinstance(n, int) or isinstance(n, bool) or n <= 0:
        return False
    digits = re.sub(r"(?<=\d)[,\s](?=\d{3}(?!\d))", "", without_dates(source))   # 2,000 / 2 000, not "12, 16"
    return re.search(rf"(?<!\d){n}(?!\d)", digits) is not None


_COUNT_AFTER = (r"\s*(?:人|名|隻|機|両|門|発|troops|personnel|people|sailors|soldiers|marines|airmen|service ?members|"
                r"members|military|ships|vessels|aircraft|jets|planes|名|官兵)")
_DATE_PARTS = re.compile(
    r"(?:令和|平成|昭和)\s*\d{1,2}\s*年度?|\d{1,4}\s*年度?|(?<!\d)\d{1,2}\s*月(?:\s*\d{1,2}\s*[日号])?|(?<!\d)\d{1,2}\s*[日号]|"
    r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|(?<!\d)\d{1,2}:\d{2}|"
    rf"{dates._MON}\s*\d{{1,2}}(?:st|nd|rd|th)?(?:\s*(?:-|–|~|to|through)\s*\d{{1,2}}(?:st|nd|rd|th)?)?(?!\d)|"
    rf"(?<!\d)\d{{1,2}}(?:st|nd|rd|th)?(?:\s*(?:-|–|~|to|through)\s*\d{{1,2}}(?:st|nd|rd|th)?)?\s+(?:of\s+)?{dates._MON}|"
    rf"(?<!\d)(?<!\d,)(?:19|20)\d{{2}}(?!\d|,\d{{3}})(?!{_COUNT_AFTER})|"
    r"(?<![a-z])fy\s*\d{2,4}", re.I)


def without_dates(text: str) -> str:
    """The text with its dates and years (11月12日, 2026年, Nov. 12, 2026, 令和8年) cut out, so that their
    numbers are not taken for counts. A cut leaves "|" so that the numbers on its two sides do not join."""
    return _DATE_PARTS.sub("|", (text or "").translate(_Z2H))


def _iso(v):
    return v if isinstance(v, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", v) else None


def _days_apart(a: str, b: str) -> int:
    from datetime import date
    return abs((date.fromisoformat(a) - date.fromisoformat(b)).days)


_QUOTED = re.compile(r"[“「『\"']([^”」』\"']{2,40}?[-－‐ ]?(?:20\d{2}|\d{2})[A-Za-z]?)[”」』\"']")


def quoted_name(title: str):
    """A name the headline quotes with a year in it: 中俄“海上联合-2026”联合演习 → 海上联合-2026."""
    m = _QUOTED.search(title)
    return m.group(1).strip() if m else None


def canonical_country(name):
    """The table's Japanese name for a country the model wrote in another form (俄罗斯, 越南, Russia → ロシア, ベトナム)."""
    if name in COUNTRY_WORDS:
        return name
    for key, pat in COUNTRY_WORDS.items():
        if re.fullmatch(f"(?:{pat})", name, re.I) or re.fullmatch(r"[^\s]{1,8}", name) and re.search(pat, name, re.I) and len(name) <= 8:
            return key
    return name


def supported_countries(countries, source):
    out = []
    for c in (canonical_country(x) for x in countries):
        pat = COUNTRY_WORDS.get(c)
        ok = re.search(pat, source, re.I) if pat else _contains(source, c)
        if ok and c not in out:
            out.append(c)
    return out


def _numbers(text):
    """The numbers of the text that are not parts of dates."""
    return {int(x) for x in re.findall(r"\d+", re.sub(r"(?<=\d),(?=\d{3})", "", without_dates(text)))}


def numbers_supported(text, source):
    """Every number of 3 or more in `text` is a number of the source (digits or a number word)."""
    have = _numbers(source) | {v for w, v in _NUM_WORDS.items() if re.search(rf"\b{w}\b" if w.isascii() else w, source, re.I)}
    return all(n in have for n in _numbers(text) if n >= 3)


_GENERIC_JA = re.compile(r"^(共同|合同|多国間|二国間|海上|海空|統合|実動|指揮所|反恐|联合|聯合|軍事)*(訓練|演習|演习|训练|演練|演训|演訓)(について)?$")
_ACTORS = re.compile(r"日本軍?|米軍?|アメリカ軍?|中国軍?|ロシア軍?|露|中|日|自衛隊|海自|陸自|空自|[米日中露韓豪比印英仏加独伊新]|軍|・|、|\s")
_NOT_IN_NAMES = {"in", "with", "for", "during", "at", "held", "hold", "holds", "conduct", "conducts", "conducted", "near"}


def plausible_name(name, year=None):
    """A real exercise name, not a description or an earlier exercise."""
    if not name:
        return None
    if re.search(r"\d{4}-\d{2}-\d{2}", name):
        return None
    if re.fullmatch(r"[\x00-\x7f]+", name):
        words = name.split()
        if not re.search(r"[A-Z0-9]", name) or len(words) > 6 or any(w.lower() in _NOT_IN_NAMES for w in words):
            return None
    if _GENERIC_JA.match(_ACTORS.sub("", name)):
        return None
    m = re.search(r"(20\d{2})", name)
    if m and year and int(m.group(1)) != int(year):
        return None
    return name


def period(evidence, published_day, status):
    """(start, end, precision) from the quoted words (exercises/dates.py). One day for an activity the report calls under
    way is the day it began, not a one-day activity: no end ("kicked off on November 28", 「10月27日、开训」; the golden
    set of 2026-12-03 had these as one-day events, and the board ended them on that day)."""
    parsed = dates.parse(evidence, published_day) if evidence else None
    start, end, precision = parsed if parsed else (None, None, None)
    if start and published_day and _days_apart(start, published_day) > 400:
        return None, None, None
    if start and start == end and precision == "day" and status == "ongoing":
        end = None
    return start, end, precision


def validate(value: dict, doc: dict, text: str, published_day: str) -> dict:
    """Keeps only what the source supports. Returns {'relevant': False} when the
    answer is not a concrete event."""
    v = value if isinstance(value, dict) else {}
    if v.get("relevant") is not True or v.get("kind") not in KINDS or not_an_exercise(doc.get("title"), v):
        return {"relevant": False}
    source = " ".join([doc.get("title") or "", doc.get("summary") or "", text or ""])
    name = v.get("name") if isinstance(v.get("name"), str) and _contains(source, v["name"]) else None
    if not name:
        name = quoted_name(doc.get("title") or "")
    # Dates are read from the quoted words by rule (exercises/dates.py); the model's own dates are not used.
    evidence = v.get("dateEvidence") if isinstance(v.get("dateEvidence"), str) and v["dateEvidence"].strip() else None
    if evidence and not _contains(source, evidence[:60]):
        evidence = None
    start, end, precision = period(evidence, published_day, v.get("status"))
    counts = {k: (v.get(k) if _number_in(source, v.get(k)) else None) for k in ("ships", "aircraft", "personnel")}
    name = plausible_name(name, (start or published_day or "")[:4] or None)

    def s(key, n):
        x = v.get(key)
        return x.strip()[:n] if isinstance(x, str) and x.strip() else None

    countries = supported_countries([c.strip()[:20] for c in (v.get("countries") or []) if isinstance(c, str) and c.strip()], source)
    # An official release that announces its own country's part (「…への参加について」) makes that country a participant.
    own = OFFICIAL_COUNTRY.get(doc.get("source"))
    if own and own not in countries and _TAKES_PART.search(doc.get("title") or ""):
        countries.insert(0, own)
    forces = s("forces", 400)
    if forces and not numbers_supported(forces, source):
        forces = None
    content = s("content", 300)
    if content and not numbers_supported(content, source):
        content = None
    place = s("place", 80)
    model_region = v.get("region") if v.get("region") in regions.IDS else "other"
    region = (regions.from_place(place) or regions.from_place(doc.get("title") or "")
              or (model_region if regions.supported(model_region, source) else "other"))
    return {
        "relevant": True, "kind": v["kind"], "name": name,
        "titleJa": s("titleJa", 120) or (doc.get("titleJa") or doc.get("title") or "")[:120],
        "countries": countries[:12],
        "region": region,
        "place": place, "forces": forces, **counts,
        "content": content, "start": start, "end": end,
        "dateText": evidence[:120] if evidence else None, "datePrecision": precision,
        "status": v.get("status") if v.get("status") in STATUSES else "unknown",
    }



# Reports the model took for exercises that are not (2026-12-03, the golden set exercises/quality/): an accident in
# training (the Vietnamese BMP-1 that sank, the tank round at Hijudai), an attack in a war (Ukraine's drones on Russian
# ships, the India–Pakistan fighting of 2025), and an agreement to train in future (Japan's missile firing in India).
# The model's own headline and summary of the event name the accident or the attack; the source's headline names the
# agreement. Words of a drill that rehearses them (事故対処訓練, 対艦攻撃訓練, an exercise against a simulated attack) are not taken.
_DRILL_AFTER = r"(?!.{0,8}(?:訓練|演習|演練|対処|対応|想定|处置|處置|drill|exercise|training))"
# The final form (review of #226, three rounds): words of casualties count unless a drill word follows (事故対処訓練),
# they name whom the drill treats (負傷兵の後送, 死傷者の救護) or the activity pretends (想定・模擬・仮想). Words of combat
# (爆発・撃沈・交戦・空爆・…攻撃) count only with words of a war, without any drill word in the summary, or with deaths or
# injuries right after an explosion: a drill sinks a target (SINKEX), fights 紅藍 and strikes as an exercise.
_CASUALTY = re.compile(r"事故|死傷|死亡|死者|負傷|殉職|殉职|墜落|沈没|沉没|喪命|暴発|\b(?:killed|dead|injured|casualties)\b", re.I)
_ROLE = re.compile(r"(?:死傷|負傷|死)者|負傷兵")
_COMBAT = re.compile(r"爆発|襲撃|撃沈|擊沉|遇襲|交戦|空爆|(?:無人機|無人艇|ミサイル|艦艇|船艦)攻撃|戦闘(?:が発生|が起き|が勃発)")
_WAR = re.compile(r"ウクライナ|戦争|戦火|紛争|戰火|戰爭|\bwar\b|印パ|パキスタン.{0,6}インド|インド.{0,6}パキスタン", re.I)
_DRILL = re.compile(r"訓練|演習|演練|演习|训练|演訓|演训|模擬|SINKEX|標的艦|標的船|退役|廃艦|紅藍|红蓝|drill|exercise", re.I)
_PRETEND_BEFORE = re.compile(r"想定(?!外)|模擬|仮想|疑似")


def _not_event(own: str) -> bool:
    for m in _CASUALTY.finditer(own):
        if re.match(_DRILL_AFTER, own[m.end():]) is None:
            continue
        r = _ROLE.match(own, max(0, m.start() - 1)) or _ROLE.match(own, m.start())
        if r and r.end() > m.start():
            continue
        if _PRETEND_BEFORE.search(own[max(0, m.start() - 4):m.start()]) or re.search(r"想定(?!外)", own[m.end():m.end() + 12]):
            continue
        return True
    if _COMBAT.search(own):
        return bool(_WAR.search(own) or not _DRILL.search(own) or re.search(r"爆発.{0,10}(?:死|負傷|けが)", own))
    return False


# A headline of an agreement (合意・協定・agree・同意 …), unless the drills are held under one (「…協定に基づく初の共同訓練」,
# "hold first drills under reciprocal access agreement") or begin in a clause of their own ("…; drills begin"). Words that
# drills are held count only in a clause where no word of agreement comes before them, not after 同意・将・拟, and not
# before a plan's ending (する・へ・予定・方針・ことで: 「共同訓練を実施することで合意」).
_AGREEMENT = re.compile(r"合意|協議|协议|協定|协定|同意|\bagreements?\b|\bpact\b|\bagrees?\b|\bagreed\b", re.I)
_UNDER_AGREEMENT = re.compile(r"協定に基づ|協定下|协定框架|access agreement|forces agreement|aukus pact", re.I)
_DRILLS_HELD = re.compile(r"\b(?:hold|holds|held|begin|begins|began|kick(?:s|ed)? off|launch(?:es|ed)?|stage[sd]?|conduct(?:s|ed)?|start(?:s|ed)?)\b"
                          r"|訓練を実施|演習を実施|訓練を開始|演習を開始|演習開始|訓練開始|初の(?:共同)?訓練|举行|舉行|开幕|開幕|开训|開訓", re.I)
_HELD_LATER = re.compile(r"する|へ|予定|方針|ことで")


def _drills_held(title: str) -> bool:
    for clause in re.split(r"[;；:：]|\s[-–—|]\s|\s(?:as|while|amid)\s", title):
        for m in _DRILLS_HELD.finditer(clause):
            if _AGREEMENT.search(clause[:m.start()]) or re.search(r"(?:同意|将|將|拟|擬)$", clause[:m.start()]):
                continue
            if _HELD_LATER.match(clause, m.end()):
                continue
            return True
    return False


def _agreement(title: str) -> bool:
    return bool(_AGREEMENT.search(title) and not _UNDER_AGREEMENT.search(title) and not _drills_held(title))


def not_an_exercise(title, ans) -> bool:
    """True when a relevant answer reports an accident, an attack in a war, or an agreement (see above)."""
    own = " ".join(str(ans.get(k) or "") for k in ("titleJa", "content"))
    return _not_event(own) or _agreement(title or "")


def not_an_exercise_reason(e):
    """Why an event (several sources) is not an exercise: 「事故・攻撃の語」 (its own headline and summary), 「合意の見出し」
    (every source's headline an agreement), or None."""
    if _not_event(" ".join(str(e.get(k) or "") for k in ("titleJa", "content"))):
        return "事故・攻撃の語"
    titles = [s.get("title") or "" for s in e.get("sources") or []]
    if titles and all(_agreement(t) for t in titles):
        return "合意の見出し"
    return None


def not_an_exercise_event(e) -> bool:
    return not_an_exercise_reason(e) is not None
