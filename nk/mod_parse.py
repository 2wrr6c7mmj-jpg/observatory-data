"""防衛省・内閣官房の発表「北朝鮮のミサイル等関連情報」の本文を読む。

    parse_release(html, url) -> dict

返す形：
    {"date": "YYYY-MM-DD", "title": str, "edition": "初報"|"落下推定"|"続報"|"N発目",
     "shots": int|None, "min_shots": int|None, "shots_text": str|None,
     "time_text": str|None, "launches": [発の辞書], "figure_url": str|None, "text": str,
     "launch_day": "YYYY-MM-DD"|None, "day_from": "text"|"today"|None, "undated": [seq, …],
     "said_kind": {"kind_certain": bool, "kind_text": str}|None（本文が種別を述べていれば、その言い方）}

- 発の辞書は docs/data/nk/meta.json の launch_fields のうち、id・event・sources を除いたもの
  （この 3 つは集める部品 nk.mod_collect が付ける）。本文から分からない欄は null。
- 値の出どころ（basis）は published だけ。null は不明。0 は原文に 0 と書かれた時だけ。
- 発の date は本文が書く発射の日（「１７日８時４９分」「１月１７日に発射した」「昨日２２時４３分」）。「本日」は公表の日。
  日が書かれていない発も公表の日を入れ、番号を undated に並べる（集める部品が回の日に直す）。launch_day は最初に
  述べる発射の日で、day_from は「text」＝日付か「昨日」、「today」＝「本日」、null＝書かれていない。
  前の発射に触れる言葉（「昨日に引き続き、」「１２月９日１６時２７分頃の発射に続き、」）は除いてから読む。
- edition：発表のページの題の「速報」は 初報、「ミサイル落下推定情報」「落下推定」は 落下推定、
  「（N発目）」は N発目、それ以外で本文に詳細があるものは 続報。
- 発数：「N発」「少なくともN発」は shots＝N・min_shots＝N（言い回しは shots_text に残す）。
  「複数発」「複数」「数発」は shots＝null・min_shots＝2。発数の記載が無ければ shots＝null・
  min_shots＝1・shots_text＝null。行（launches）は本文で数えられた発だけで、作り足さない。
- 行を作る条件：発ごとの箇条（①②、番号の無い箇条）があればその 1 つずつ。箇条が無ければ、
  分までの時刻・最高高度・飛翔距離のどれかが書かれている時に 1 行。どれも無ければ行は無い。
- time_text（返す辞書の側）は回の時刻の言い回し（「16時台」「7時台から8時台にかけて」）。
- 数字と英字は半角にして読む。text は原文の字のまま（タグを除き、箇条の番号を①②で補う）。
標準ライブラリだけで動く。
"""
from __future__ import annotations

import datetime
import html as html_lib
import re
from html.parser import HTMLParser
from urllib.parse import urljoin

TITLE = "北朝鮮のミサイル等関連情報"
CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"

_FW = {ord("０") + i: ord("0") + i for i in range(10)}
_FW.update({ord("Ａ") + i: ord("A") + i for i in range(26)})
_FW.update({ord("ａ") + i: ord("a") + i for i in range(26)})
_FW.update({ord("，"): ord(","), ord("㎞"): "km", ord("（"): ord("("), ord("）"): ord(")"),
            ord("　"): ord(" "), ord("："): ord(":")})


def half(s: str) -> str:
    """全角の数字・英字・括弧を半角にする（丸数字はそのまま）。"""
    return s.translate(_FW)


# ------------------------------------------------------------------ HTML → 行
_BLOCK = {"p", "br", "li", "ol", "ul", "hr", "figure", "div", "section", "h1", "h2", "h3",
          "h4", "tr", "table", "dd", "dt"}
_SKIP = {"script", "style", "noscript", "header", "footer", "nav", "head", "title"}


class _Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skip = 0
        self.share = 0        # sns-share-box の中の div の深さ
        self.lists: list[list] = []   # [tag, 件数]
        self.imgs: list[str] = []
        self.h1: str | None = None
        self.in_h1 = False
        self.meta: dict[str, str] = {}
        self.body_started = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "meta":
            key = a.get("property") or a.get("name")
            if key and a.get("content") is not None:
                self.meta.setdefault(key, a["content"])
            return
        if tag in _SKIP:
            self.skip += 1
            return
        if self.skip:
            return
        if tag == "div":
            if self.share:
                self.share += 1
            elif "sns-share-box" in (a.get("class") or ""):
                self.share = 1
        if self.share:
            return
        if tag == "h1":
            self.in_h1, self.h1 = True, ""
            return
        if tag in ("ol", "ul"):
            self.lists.append([tag, 0])
        if tag in _BLOCK:
            self.out.append("\n")
        if tag == "li" and self.lists:
            self.lists[-1][1] += 1
            depth = len(self.lists)
            if depth >= 2:
                n = self.lists[-1][1]
                if self.lists[-1][0] == "ol" and n <= len(CIRCLED):
                    self.out.append(CIRCLED[n - 1])
                else:
                    self.out.append("・")
        if tag == "img" and a.get("src"):
            self.imgs.append(a["src"])

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag in _SKIP:
            self.skip -= 1

    def handle_endtag(self, tag):
        if tag in _SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip:
            return
        if tag == "div" and self.share:
            self.share -= 1
            return
        if self.share:
            return
        if tag == "h1":
            self.in_h1 = False
            self.out = []       # 題より前（パンくず）は本文に入れない
            self.imgs = []
            return
        if tag in ("ol", "ul") and self.lists:
            self.lists.pop()
        if tag in _BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if self.skip or self.share:
            return
        if self.in_h1:
            self.h1 += data
            return
        self.out.append(data)


def _lines(raw: str) -> tuple[list[str], _Page]:
    page = _Page()
    if "<" in raw and ">" in raw:
        page.feed(raw.lstrip("﻿"))
        page.close()
        text = "".join(page.out)
    else:
        text = raw.lstrip("﻿")
    lines = []
    for ln in text.splitlines():
        ln = re.sub(r"[ \t\r\f\v　]+", " ", ln).strip()
        if ln:
            lines.append(ln)
    return lines, page


# ------------------------------------------------------------------ 言い回し
_ERA = {"令和": 2018, "平成": 1988}
_DATE = re.compile(r"(令和|平成)\s*(元|\d{1,2})年\s*(\d{1,2})月\s*(\d{1,2})日|(\d{4})年\s*(\d{1,2})月\s*(\d{1,2})日")
_URL_DATE = re.compile(r"/(\d{4})/(\d{2})/(\d{2})[A-Za-z0-9_-]*\.html?$")
_TIME = re.compile(r"(午前|午後)?(\d{1,2})時(?:(\d{1,2})分)?(頃|ごろ)?")
_BAND = re.compile(r"(?:午前|午後)?\d{1,2}時台(?:から(?:午前|午後)?\d{1,2}時台にかけて)?")
_KM = r"(?:km|キロメートル|キロ)"
_APOGEE = re.compile(r"最高高度(約)?(\d[\d,]*)" + _KM + r"(程度|以上|を超え|超)?")
_RANGE = re.compile(r"(約)?(\d[\d,]*)" + _KM + r"(を超えて|程度|以上|超)?(?:の距離を|を変則軌道で|を)?、?飛[翔行]")
_COUNT = re.compile(r"(少なくとも)?(\d+)発(?!射|目)|(複数発|数発(?!射)|複数(?=の))")
_SITE = re.compile(r"(北朝鮮[^、。はが\d時]{1,24}?|平壌[^、。はが\d時]{0,12}?)から")
_DIRECTION = re.compile(r"((?:[北南東西]{1,3}(?:及び|、|・|と))*[北南東西]{1,3}方向)(?:に向けて|へ)")
_AREA_A = re.compile(r"落下したのは(.+?)(?:であり|の我が国|であると|と推定)")
_AREA_B = re.compile(r"(?:発射し、|は、?)(?!すで)([^、。は]{2,30}?)に落下したと推定")
_EEZ = re.compile(r"(?:EEZ\)?|排他的経済水域)(内|外)")
_POSSIBLE = "弾道ミサイルの可能性があるもの"
_KIND_SURE = re.compile(r"((?:[A-Za-z]+級(?:の)?)?弾道ミサイル)(?!の可能性があるもの|技術|等)")
_SLV = re.compile(r"衛星打ち?上げを目的とする弾道ミサイル技術を使用した発射|[^、。]{0,12}衛星[^、。]{0,12}")
_ITEM_MARK = re.compile(r"^(?:[" + CIRCLED + r"]|[・･\-‐－●○◆■]|\(\d{1,2}\)|\d{1,2}\))\s*")
_NEXT_SHOT = re.compile(r"\((\d{1,2})発目\)")


def _date(lines: list[str], url: str) -> str | None:
    for ln in lines[:8]:
        m = _DATE.search(half(ln))
        if not m:
            continue
        if m.group(1):
            y = _ERA[m.group(1)] + (1 if m.group(2) == "元" else int(m.group(2)))
            mo, d = int(m.group(3)), int(m.group(4))
        else:
            y, mo, d = int(m.group(5)), int(m.group(6)), int(m.group(7))
        try:
            return datetime.date(y, mo, d).isoformat()
        except ValueError:
            continue
    m = _URL_DATE.search(url or "")
    if m:
        try:
            return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
        except ValueError:
            return None
    return None


def _time(s: str) -> tuple[str | None, str | None]:
    """(HH:MM か None, 原文の言い回し)。分まで書かれた時刻だけを値にする。"""
    for m in _TIME.finditer(s):
        if s[m.end():m.end() + 1] == "台":
            continue
        if m.group(3) is None and not m.group(4):
            continue            # 「N時」だけ（分も「頃」も無い）は時刻として読まない
        h, mi = int(m.group(2)), int(m.group(3) or 0)
        if m.group(1) == "午後" and h < 12:
            h += 12
        if m.group(1) == "午前" and h == 12:
            h = 0
        if h > 23 or mi > 59:
            continue
        return f"{h:02d}:{mi:02d}", m.group(0)
    return None, None


# 発射の日：時刻の前に書かれた日付、発射した日の日付、昨日・本日
_DAY_TIME = re.compile(r"(?:(昨日|昨夜|昨晩|本日)|(?:(\d{1,2})月)?(\d{1,2})日)(?:\(.\))?[、の]?\s*"
                       r"(?:未明|早朝|午前|午後)?\d{1,2}時")
_EARLIER = re.compile(r"(?:^|(?<=[。、]))[^。、]*(?:昨日|昨夜|昨晩|先日|\d日)[^。、]{0,40}?"
                      r"(?:に引き続き|に続いて|に続き|に続く|に加えて|に加え)、?")
_DAY_LAUNCHED = re.compile(r"(\d{1,2})月(\d{1,2})日(?:\(.\))?に発射")
_DAY_WORD = re.compile(r"昨日|昨夜|昨晩|本日")


def _past_day(date: str, month: str | None, day: str) -> str | None:
    """月日（月は無くてもよい）を、公表の日かそれより前で最も近い実在の日にする。"""
    d = datetime.date.fromisoformat(date)
    y, m = d.year, int(month) if month else d.month
    for _ in range(12):
        try:
            got = datetime.date(y, m, int(day))
            if got <= d:
                return got.isoformat()
        except ValueError:
            pass
        if month:
            y -= 1
        else:
            y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return None


def _launch_day(s: str, date: str | None) -> tuple[str | None, str | None]:
    """本文の 1 段（か 1 つの箇条）が書く発射の日と、その出どころ（text・today）。書かれていなければ (None, None)。"""
    if not date:
        return None, None
    m = _DAY_TIME.search(s)            # 時刻のすぐ前の語
    if m and m.group(3):
        got = _past_day(date, m.group(2), m.group(3))
        if got:
            return got, "text"
    w = m.group(1) if m and m.group(1) else None
    if w is None:
        found = _DAY_WORD.search(s)
        w = found.group(0) if found else None
    if w:
        if w == "本日":
            return date, "today"
        return (datetime.date.fromisoformat(date) - datetime.timedelta(days=1)).isoformat(), "text"
    m = _DAY_LAUNCHED.search(s)
    got = _past_day(date, m.group(1), m.group(2)) if m else None
    return (got, "text") if got else (None, None)


def _km(m, apogee: bool) -> dict:
    if not m:
        return {"v": None, "basis": None, "qual": None}
    tail = m.group(3) or ""
    qual = ("約" if m.group(1) else "") + "…" + tail
    if tail == "を超え":
        qual += "て"
    return {"v": int(m.group(2).replace(",", "")), "basis": "published",
            "qual": qual if qual != "…" else None}


def _edition(page: _Page, lines: list[str], has_detail: bool) -> str:
    heads = half(" ".join(x for x in (page.h1, page.meta.get("og:title")) if x))
    m = _NEXT_SHOT.search(heads)
    if m:
        return f"{int(m.group(1))}発目"
    if "速報" in heads:
        return "初報"
    if "落下推定" in heads or "落下予測" in heads:
        return "落下推定"
    if "続報" in heads or has_detail:
        return "続報"
    body = "".join(lines)
    if "続報が入り次第" in body:
        return "初報"
    if "すでに落下したと推定" in body or "既に落下したと推定" in body:
        return "落下推定"
    return "続報"


def _split_inline(block: str) -> list[str]:
    """1 行に続けて書かれた丸数字の箇条を分ける（「以下②については」は分けない）。"""
    parts = re.split(r"(?=[" + CIRCLED + r"]\s*(?:(?:午前|午後)?\d{1,2}時|最高高度|約\d))", block)
    return [p.strip() for p in parts if p.strip()]


def _is_item(s: str) -> bool:
    body = _ITEM_MARK.sub("", s)
    if "北朝鮮は" in body or len(body) > 160:
        return False
    return bool(("発射" in body or "飛翔" in body)
                and (_time(body)[0] or _APOGEE.search(body) or _RANGE.search(body)))


def _one_paragraph(lines: list[str], start: int, date: str | None) -> dict:
    """1 つの発射の段（とその後の箇条）を読む。"""
    # 発射を述べる段（最初に「発射」が出る行）と、それに続く発ごとの箇条
    lead, items, marks = "", [], []
    segs = _split_inline(half(lines[start]))
    lead = segs[0]
    rest = segs[1:]
    for ln in lines[start + 1:]:
        ln = half(ln)
        if _is_item(ln):
            rest.extend(_split_inline(ln))
        else:
            break
    for seg in rest:
        if _is_item(seg):
            mk = _ITEM_MARK.match(seg)
            marks.append(mk.group(0).strip() if mk else "")
            items.append(_ITEM_MARK.sub("", seg))
        elif not items:
            lead += seg
    lead = _EARLIER.sub("", lead)      # 前の発射に触れる言葉を除き、この発表が述べる発射だけを読む

    # 回の側
    shots = min_n = None
    shots_text = None
    m = _COUNT.search(lead)
    if m:
        if m.group(2):
            shots = min_n = int(m.group(2))
            shots_text = (m.group(1) or "") + f"{shots}発"
            if shots < 1:
                shots = min_n = None
        else:
            shots_text, min_n = m.group(3), 2
    band = _BAND.search(lead)
    event_time_text = band.group(0) if band else None

    # 発に共通の欄
    possible = _POSSIBLE in lead
    sure = _KIND_SURE.search(lead)
    slv = _SLV.search(lead) if "衛星" in lead else None
    if slv:
        kind, certain, kind_text = "slv", True, slv.group(0)
    elif sure:
        kind, certain, kind_text = "ballistic", True, sure.group(1)
    elif possible:
        kind, certain, kind_text = "ballistic", False, _POSSIBLE
    elif "何らかのミサイル" in lead:
        kind, certain, kind_text = "ballistic", False, "何らかのミサイル"
    else:
        kind, certain, kind_text = "ballistic", False, None
    site = _SITE.search(lead)
    direction = _DIRECTION.search(lead)
    area = _AREA_A.search(lead) or _AREA_B.search(lead)
    area_text = area.group(1).strip("、 ") if area else None
    if area_text and area_text.startswith("我が国の排他的経済水域"):
        area_text = None               # 水域の内外は eez の欄。海域の名ではない
    eez = _EEZ.search(lead)

    day, day_from = _launch_day(lead, date)
    if day is None and items:
        day, day_from = _launch_day(items[0], date)

    # 変則軌道：「以下②については」と番号で指されていればその発だけ、そうでなければ全部
    irregular_all, irregular_marks = None, set()
    for sent in re.split(r"(?<=。)", lead):
        if "変則軌道" not in sent:
            continue
        refs = set(re.findall(r"[" + CIRCLED + r"]", sent))
        if refs and items:
            irregular_marks |= refs
        else:
            irregular_all = True

    dated: list[bool] = []

    def row(seq: int, src: str, mark: str = "") -> dict:
        t, t_text = _time(src)
        if t is None and not items:
            t_text = event_time_text
        irregular = irregular_all
        if "変則軌道" in src or (mark and mark in irregular_marks):
            irregular = True
        own = _launch_day(src, date)[0] if items else None
        dated.append(bool(own or day))
        return {
            "seq": seq, "date": own or day or date,
            "time_jst": {"v": t, "basis": "published" if t else None},
            "time_text": t_text,
            "kind": kind, "kind_certain": certain, "kind_text": kind_text,
            "missile": {"key": None, "id_basis": None, "class": None, "class_basis": None, "text": None},
            "site": {"key": None, "lat": None, "lon": None, "basis": None,
                     "text": site.group(1) if site else None},
            "bearing_deg": {"v": None, "basis": None},
            "direction_text": direction.group(1) if direction else None,
            "apogee_km": _km(_APOGEE.search(src), True),
            "range_km": _km(_RANGE.search(src), False),
            "impact": {"lat": None, "lon": None, "basis": None,
                       "area_text": area_text,
                       "eez": eez.group(1) if eez else None},
            "irregular": irregular, "outcome": None,
        }

    launches = []
    if items:
        launches = [row(i + 1, it, marks[i]) for i, it in enumerate(items)]
    elif lead and (_time(lead)[0] or _APOGEE.search(lead) or _RANGE.search(lead)):
        launches = [row(1, lead)]
    min_n = max(min_n or 1, len(launches))
    return {"shots": shots, "min_shots": min_n, "shots_text": shots_text, "time_text": event_time_text,
            "launches": launches, "counted": bool(m), "day": day, "day_from": day_from, "dated": dated,
            "said_kind": {"kind_certain": certain, "kind_text": kind_text} if kind_text else None}


_STOP = re.compile(r"^(防衛省から|政府より|総理には|これを受け|これまでの|防衛省・自衛隊としては)")
_OTHER_POSSIBLE = re.compile(r"以上の[^。]*?(\d+)発以外に[^。]*?発射した可能性")


def _launch_paragraphs(lines: list[str]) -> list[int]:
    """発射を述べる段の行の番号。最初に「発射」が出る行と、その後の「また、北朝鮮は…発射」の行。"""
    out = []
    for i, ln in enumerate(lines):
        h = half(ln)
        if _STOP.match(h) and out:
            break
        if "発射" not in h:
            continue
        if not out or re.match(r"^(また、?|さらに、?)?北朝鮮は", h):
            out.append(i)
    return out


def parse_release(html: str, url: str) -> dict:
    lines, page = _lines(html)
    date = _date(lines, url)
    title = (page.h1 or "").strip() or None
    if title is None:
        og = (page.meta.get("og:title") or "").strip("【】 ")
        title = re.sub(r"^お知らせ[:：]", "", og) or TITLE

    starts = _launch_paragraphs(lines)
    parts = [_one_paragraph(lines, st, date) for st in starts]
    launches, n_all, min_all, texts, band_text = [], 0, 0, [], None
    numeric = bool(parts)
    undated = []
    for part in parts:
        for r, dated in zip(part["launches"], part["dated"]):
            r["seq"] = len(launches) + 1
            launches.append(r)
            if not dated:
                undated.append(r["seq"])
        if part["shots"] is None:
            numeric = False
        n_all += part["shots"] or 0
        min_all += part["min_shots"] or 0
        if part["shots_text"]:
            texts.append(part["shots_text"])
        band_text = band_text or part["time_text"]
    shots = n_all if numeric and n_all else None
    min_n = max(min_all, len(launches), 1) if starts else None
    if shots is not None:
        min_n = shots
    body = half("\n".join(lines))
    other = _OTHER_POSSIBLE.search(body)
    if other:
        shots = None
        min_n = max(min_n or 0, int(other.group(1)))
        texts.append(other.group(0))
    m_any = any(p["counted"] for p in parts)

    figure = urljoin(url, page.imgs[0]) if page.imgs else None
    has_detail = bool(launches) or m_any or len(lines) > 12
    return {
        "date": date, "title": title, "edition": _edition(page, lines, has_detail),
        "shots": shots, "min_shots": min_n, "shots_text": "・".join(texts) or None,
        "time_text": band_text,
        "launches": launches, "figure_url": figure, "text": "\n".join(lines),
        "launch_day": next((p["day"] for p in parts if p["day"]), None),
        "day_from": next((p["day_from"] for p in parts if p["day"]), None), "undated": undated,
        "said_kind": next((p["said_kind"] for p in parts if p["said_kind"]), None),
    }
