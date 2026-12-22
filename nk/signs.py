"""発射の前後にあった出来事（米韓の演習・記念日・党の会議など）を、発射日と突き合わせて数える。

材料は nk/source/signs/（発射の記録は見ずに作った、日付つきの出来事の表）：
- anniversaries.json：毎年固定の日（月日・名前・系列・何年から）。年ごとの行はここで作る
- exercises.json・politics.json：始まりと終わりの日がそろった出来事（出典の URL つき）
- imagery.json：試験場の衛星画像の報告（公開日・区分・数えるか）。counted の行だけを、公開日（日本時間）1 日の出来事にする
- missing.json：日付がそろわず数えに入れていない出来事と、取りやめ・未開催

    load(dir)                       -> 材料（形が悪ければ BadSource）
    count(source, days, classes)    -> docs/data/nk/signs.json の中身

決まり（2026-12-22 に決めた。結果を見て動かさない。動かす時は版を分け、前の結果を残す）：
- 数えるのは発射日（回の日付。同じ日の回は 1 日）。期間は PERIODS の始まりの日〜記録の最後の発射日（asof）。
  系列に from があれば、1 つ目の期間はその日から（材料がその日より前に無い系列。発射の側も同じ期間だけ）。
- 窓は、始まりの before 日前〜終わりの after 日後。before が −1 なら始まりの翌日から（画像の報告は、公開の日の
  記事と発射の前後が決まらないので、翌日〜14 日後）。同じ系列の窓が重なる日は 1 日。期間の外へ出る分は切り、
  窓が期間に 1 日も掛からない出来事は数えない。
- 伴った（with）＝窓に入った発射日の数。当たった（hit）＝窓に発射日があった出来事の数。
  倍率（ratio）＝窓の中の日に発射があった割合 ÷ 窓の外の日の割合。
- 偶然との比べ：出来事の日付を −SHIFT〜+SHIFT 日（0 を除く）ずらして「伴った」を数え直し、今の数以上になる通り（shift_ge）と
  以下になる通り（shift_le）を数える。ずらした通りの「伴った」の平均（shift_mean、小数 1 桁）も出す。LIMIT 通り以下なら「ふだんより多い」（more）・「ふだんより少ない」（less）、
  どちらでもなければ「差は見えない」（none）。
- 見つけられる割合（power）：窓の中の発射が POWER_FACTOR 倍だった時に、上の決まりで more と出る割合（0〜1、小数 2 桁）。
  発射日を期間の各日に、窓の外は p・窓の中は POWER_FACTOR × p（上限 1）で置いた組を POWER_SETS 組作り、組ごとに上の決まりを
  当てる。p は発射日の数 ÷ 期間の日数。
  発射が期間の中に均等に散るとした時の値になる。乱数の種は系列と期間で決まり、同じ入力なら同じ値になる。
  none で power が POWER_MIN 未満なら「件数が足りず判断できない」（weak）に替える。more・less・few は替えない。
- 出来事が MIN_EVENTS 未満の期間は、倍率も判定も出さない（few）。
- mode が accompany の系列は、伴った数だけを出す（発射を受けて組まれた訓練が混ざる）。
標準ライブラリだけで動く。
"""
from __future__ import annotations

import datetime
import json
import random
from pathlib import Path
from urllib.parse import urlsplit

# 出来事 1 つの長さの上限（日）。日付の打ち間違いを拾う（一番長い物は 2 か月のフォール・イーグル）
MAX_DAYS = 100
PERIODS = ("2016-01-01", "2022-01-01")
SHIFT, LIMIT, MIN_EVENTS = 182, 18, 5
POWER_FACTOR, POWER_SETS, POWER_MIN = 2, 1000, 0.5
# 出来事の一覧は、地図の札（発射の前 14 日〜当日）が要る所から出す
LIST_BEFORE = 14
IMAGERY_FROM = "2018-04-23"          # 画像の報告の最初の記事の日
IMAGERY = {"change": ("imagery-change", "変化あり"), "quiet": ("imagery-quiet", "動きなし")}
SERIES = (
    {"key": "exercise-command", "name": "米韓の大きな指揮所演習", "window": (3, 3), "mode": "full"},
    {"key": "anniversary-core", "name": "主な記念日", "window": (3, 0), "mode": "full"},
    {"key": "anniversary-other", "name": "そのほかの記念日・節目", "window": (3, 0), "mode": "full"},
    {"key": "politics-party", "name": "党の大会・総会", "window": (3, 0), "mode": "full"},
    {"key": "politics-assembly", "name": "最高人民会議", "window": (3, 0), "mode": "full"},
    {"key": "politics-parade", "name": "閲兵式", "window": (3, 0), "mode": "full"},
    {"key": "exercise-trilateral", "name": "日米韓の訓練", "window": (3, 3), "mode": "accompany"},
    {"key": "imagery-change", "name": "試験場の画像の報告（変化あり）", "window": (-1, 14), "mode": "full", "from": IMAGERY_FROM},
    {"key": "imagery-quiet", "name": "試験場の画像の報告（動きなし）", "window": (-1, 14), "mode": "full", "from": IMAGERY_FROM},
)
KEYS = {s["key"] for s in SERIES}
IMAGERY_KEYS = {k for k, _ in IMAGERY.values()}
HAND_KEYS = KEYS - IMAGERY_KEYS         # anniversaries・exercises・politics・missing に書く系列
# date-incomplete・not-confirmed＝あったが日付がそろわない。ほかは、行われていない・まだ終わっていない
MISSING_DATES = ("date-incomplete", "not-confirmed")
MISSING_STATUS = MISSING_DATES + ("cancelled", "postponed", "scheduled", "ongoing", "not-found")


class BadSource(ValueError):
    """材料の形が悪い。errors に全部の理由。"""

    def __init__(self, errors: list[str]):
        super().__init__("、".join(errors[:5]) + (f"、ほか {len(errors) - 5} 件" if len(errors) > 5 else ""))
        self.errors = errors


def _day(x) -> int | None:
    """YYYY-MM-DD の実在する日なら通し番号。"""
    try:
        return datetime.date.fromisoformat(x).toordinal() if isinstance(x, str) and len(x) == 10 else None
    except ValueError:
        return None


def _iso(n: int) -> str:
    return datetime.date.fromordinal(n).isoformat()


def _is_url(x) -> bool:
    try:
        p = urlsplit(x) if isinstance(x, str) else None
    except ValueError:
        return False
    return bool(p and p.scheme in ("http", "https") and p.netloc)


def _is_text(x) -> bool:
    return isinstance(x, str) and x.strip() != ""


# ------------------------------------------------------------------ 材料
def check(source: dict) -> list[str]:
    """材料の誤りの文。空なら合格。"""
    errs = []
    ann = source["anniversaries"]
    if not _is_url(ann.get("source_url")):
        errs.append("anniversaries：source_url は http(s) の URL")
    seen = set()
    for i, d in enumerate(ann["days"]):
        at = f"anniversaries[{i}]"
        if d.get("series") not in HAND_KEYS:
            errs.append(f"{at}：系列が表に無い（{d.get('series')!r}）")
        if not _is_text(d.get("name")):
            errs.append(f"{at}：name が無い")
        # 2 月 29 日は毎年は無いので、平年の日付だけ
        if not isinstance(d.get("day"), str) or _day(f"2001-{d['day']}") is None:
            errs.append(f"{at}：day は毎年ある MM-DD（{d.get('day')!r}）")
        if not isinstance(d.get("from"), int) or isinstance(d.get("from"), bool) or not 1948 <= d["from"] <= 2100:
            errs.append(f"{at}：from は年（{d.get('from')!r}）")
        k = (d.get("series"), d.get("day"))
        if k in seen:
            errs.append(f"{at}：同じ系列で同じ日が 2 度ある（{k}）")
        seen.add(k)
    seen = set()
    for i, r in enumerate(source["rows"]):
        at = f"{r.get('series')} {r.get('start')}（{i}）"
        a, b = _day(r.get("start")), _day(r.get("end"))
        if r.get("series") not in HAND_KEYS:
            errs.append(f"{at}：系列が表に無い")
        if a is None or b is None:
            errs.append(f"{at}：start・end は実在する日（{r.get('start')!r}〜{r.get('end')!r}）")
        elif a > b:
            errs.append(f"{at}：start が end より後（{r['end']}）")
        elif b - a + 1 > MAX_DAYS:
            errs.append(f"{at}：期間が {b - a + 1} 日ある（{MAX_DAYS} 日まで。end は {r['end']}）")
        if not _is_text(r.get("name")):
            errs.append(f"{at}：name が無い")
        if not _is_url(r.get("source_url")):
            errs.append(f"{at}：source_url は http(s) の URL（{r.get('source_url')!r}）")
        k = (r.get("series"), r.get("start"), r.get("end"))
        if k in seen:
            errs.append(f"{at}：同じ系列で同じ期間が 2 度ある")
        seen.add(k)
    for i, r in enumerate(source["missing"]):
        at = f"missing[{i}]"
        if r.get("series") not in HAND_KEYS:
            errs.append(f"{at}：系列が表に無い（{r.get('series')!r}）")
        if r.get("status") not in MISSING_STATUS:
            errs.append(f"{at}：status は {'・'.join(MISSING_STATUS)} のどれか（{r.get('status')!r}）")
        if not _is_text(r.get("name")) or not _is_text(r.get("reason")):
            errs.append(f"{at}：name と reason を書く")
        if not _is_url(r.get("source_url")):
            errs.append(f"{at}：source_url は http(s) の URL（{r.get('source_url')!r}）")
        for f in ("start_known", "end_known"):
            if r.get(f) is not None and _day(r[f]) is None:
                errs.append(f"{at}：{f} は実在する日か null（{r[f]!r}）")
    errs += check_imagery(source["imagery"])
    have = {d.get("series") for d in ann["days"]} | {r.get("series") for r in source["rows"] + imagery_rows(source["imagery"])}
    errs += [f"{k}：出来事が 1 つも無い" for k in sorted(KEYS - have)]
    return errs


def check_imagery(doc: dict) -> list[str]:
    """画像の報告の表の誤りの文。同じ日に 2 本の記事があるので、重なりは URL で見る。"""
    errs, seen = [], set()
    if not _is_url(doc.get("source_url")) or not _is_text(doc.get("source_name")):
        errs.append("imagery：source_name と http(s) の source_url を書く")
    if _day(doc.get("checked")) is None:
        errs.append(f"imagery：checked は実在する日（{doc.get('checked')!r}）")
    for i, r in enumerate(doc["rows"]):
        at = f"imagery {r.get('published_jst')}（{i}）"
        utc, jst, shot = _day(r.get("published")), _day(r.get("published_jst")), _day(r.get("imaged"))
        if utc is None or jst is None:
            errs.append(f"{at}：published・published_jst は実在する日")
        elif jst - utc not in (0, 1):
            errs.append(f"{at}：published_jst は published の当日か翌日（{r['published']}）")
        if r.get("imaged") is not None and (shot is None or jst is not None and shot > jst):
            errs.append(f"{at}：imaged は公開日までの実在する日か null（{r['imaged']!r}）")
        if not all(_is_text(r.get(k)) for k in ("title", "place", "basis")):
            errs.append(f"{at}：title・place・basis を書く")
        if not _is_url(r.get("source_url")):
            errs.append(f"{at}：source_url は http(s) の URL（{r.get('source_url')!r}）")
        if r.get("source_url") in seen:
            errs.append(f"{at}：同じ記事が 2 度ある")
        seen.add(r.get("source_url"))
        if r.get("kind") not in (*IMAGERY, "other"):
            errs.append(f"{at}：kind は change・quiet・other のどれか（{r.get('kind')!r}）")
        if not isinstance(r.get("counted"), bool):
            errs.append(f"{at}：counted は true か false")
        elif r["counted"] and (r.get("kind") == "other" or r.get("reason") is not None):
            errs.append(f"{at}：数える行は change か quiet で、reason は null")
        elif not r["counted"] and not _is_text(r.get("reason")):
            errs.append(f"{at}：数えない行は reason を書く")
    return errs


def imagery_rows(doc: dict) -> list[dict]:
    """数える画像の報告を、公開日（日本時間）1 日の出来事の行にする。"""
    return [{"series": IMAGERY[r["kind"]][0], "start": r["published_jst"], "end": r["published_jst"],
             "name": f"{r['place']}の画像の報告：{IMAGERY[r['kind']][1]}", "source_url": r["source_url"]}
            for r in doc["rows"] if r.get("counted") is True and r.get("kind") in IMAGERY]


def load(path: Path) -> dict:
    """材料を読んで形を確かめる。読めない・形が悪い時は BadSource。"""
    def read(name, key):
        try:
            doc = json.loads((path / name).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise BadSource([f"{name} を読めない（{type(e).__name__}）"]) from e
        if not isinstance(doc, dict) or not isinstance(doc.get(key), list) or not all(isinstance(x, dict) for x in doc[key]):
            raise BadSource([f"{name}：{key} は行の並び"])
        return doc
    source = {"anniversaries": read("anniversaries.json", "days"),
              "rows": read("exercises.json", "rows")["rows"] + read("politics.json", "rows")["rows"],
              "imagery": read("imagery.json", "rows"), "missing": read("missing.json", "rows")["rows"]}
    errs = check(source)
    if errs:
        raise BadSource(errs)
    return source


def rows_until(source: dict, last_year: int) -> list[dict]:
    """全部の出来事の行。毎年の日は、始まりの年から last_year まで 1 年 1 行にする。"""
    ann = source["anniversaries"]
    out = [{"series": d["series"], "start": f"{y}-{d['day']}", "end": f"{y}-{d['day']}", "name": d["name"],
            "source_url": ann["source_url"]} for d in ann["days"] for y in range(d["from"], last_year + 1)]
    out += [{k: r[k] for k in ("series", "start", "end", "name", "source_url")} for r in source["rows"] + imagery_rows(source["imagery"])]
    return sorted(out, key=lambda r: (r["start"], r["end"], r["series"], r["name"]))


# ------------------------------------------------------------------ 数える
def windows(spans: list[tuple[int, int]], window: tuple[int, int], lo: int, hi: int, shift: int = 0) -> list[range]:
    """出来事（始まり・終わりの通し番号）ごとの窓。期間 lo〜hi（両端を含む）の外は切り、残らない窓は出さない。"""
    out = []
    for a, b in spans:
        r = range(max(lo, a + shift - window[0]), min(hi, b + shift + window[1]) + 1)
        if r:
            out.append(r)
    return out


def with_count(wins: list[range], days: set[int]) -> tuple[int, int]:
    """窓に入った発射日の数と、窓の日の数。重なる日は 1 日。"""
    cover = set()
    for r in wins:
        cover.update(r)
    return len(cover & days), len(cover)


def verdict(ge: int, le: int) -> str:
    """ずらした通りのうち、今の数以上（ge）と以下（le）の通りの数から判定を決める。"""
    return "more" if ge <= LIMIT else "less" if le <= LIMIT else "none"


def settle(found: str, share: float) -> str:
    """判定に、見つけられる割合（power）を当てる。替えるのは none だけ。"""
    return "weak" if found == "none" and share < POWER_MIN else found


def sprinkle(rng: random.Random, n: int, a: int, b: int) -> int:
    """n 桁の整数。どの桁も、ほかの桁と関わりなく a ÷ b の割合で 1（割合の 2 進の 24 桁までを、and と or で重ねる）。"""
    if a >= b:
        return (1 << n) - 1
    share, out = (a << 24) // b, 0
    for i in range(24):
        bits = rng.getrandbits(n)
        out = out | bits if share >> i & 1 else out & bits
    return out


def power(spans: list[tuple[int, int]], window: tuple[int, int], lo: int, hi: int, launches: int, seed: str) -> float:
    """窓の中の発射が POWER_FACTOR 倍だった時に more と出る割合。日の並びは、期間の始まりを 0 桁目とする整数で持つ。"""
    def mask(shift):
        m = 0
        for r in windows(spans, window, lo, hi, shift):
            m |= ((1 << len(r)) - 1) << (r.start - lo)
        return m
    n, now, moved = hi - lo + 1, mask(0), [mask(s) for s in range(-SHIFT, SHIFT + 1) if s]
    rng, found = random.Random(seed), 0
    for _ in range(POWER_SETS):
        days = (sprinkle(rng, n, launches, n) & ~now) | (sprinkle(rng, n, POWER_FACTOR * launches, n) & now)
        k, ge = (days & now).bit_count(), 0
        for m in moved:
            ge += (days & m).bit_count() >= k
            if ge > LIMIT:              # もう more にはならない
                break
        else:
            found += 1
    return round(found / POWER_SETS, 2)


def period(spans: list[tuple[int, int]], window: tuple[int, int], mode: str, days: set[int], start: str, asof: str, seed: str = "") -> dict:
    lo, hi = _day(start), _day(asof)
    inside = {d for d in days if lo <= d <= hi}
    wins = windows(spans, window, lo, hi)
    k, n = with_count(wins, inside)
    out = {"from": start, "launch_days": len(inside), "with": k, "events": len(wins), "hit": None, "window_days": n,
           "ratio": None, "shift_mean": None, "shift_ge": None, "shift_le": None, "power": None, "verdict": None}
    if mode != "full":
        return out
    out["hit"] = sum(any(d in inside for d in r) for r in wins)
    if len(wins) < MIN_EVENTS:
        out["verdict"] = "few"
        return out
    rest, away = hi - lo + 1 - n, len(inside) - k
    if n and rest and away:
        out["ratio"] = round((k / n) / (away / rest), 2)
    moved = [with_count(windows(spans, window, lo, hi, s), inside)[0] for s in range(-SHIFT, SHIFT + 1) if s]
    out["shift_mean"] = round(sum(moved) / len(moved), 1)
    out["shift_ge"], out["shift_le"] = sum(m >= k for m in moved), sum(m <= k for m in moved)
    out["power"] = power(spans, window, lo, hi, len(inside), f"{seed} {start}")
    out["verdict"] = settle(verdict(out["shift_ge"], out["shift_le"]), out["power"])
    return out


def imagery_note(doc: dict) -> dict:
    """画像の報告の出どころと、数えた・数えていない本数、最後の報告の日、記事の一覧を見た日。"""
    used = [r["published_jst"] for r in doc["rows"] if r["counted"]]
    return {"source_name": doc["source_name"], "source_url": doc["source_url"], "counted": len(used), "excluded": len(doc["rows"]) - len(used),
            "last": max(used), "checked": doc["checked"]}


def count(source: dict, launch_days: list[str], classes: dict[str, set[str]]) -> dict:
    """signs.json の中身。launch_days は回の日付（重なってよい）、classes は {区分: その区分の発があった回の日付}。
    asof は記録の最後の発射日（組み立てた日を書かないので、発射が増えなければ中身は動かない）。"""
    asof = max(launch_days)
    days = {_day(d) for d in launch_days}
    # 日付をずらして数えるので、毎年の日は期間の終わりの次の年まで作る
    rows = rows_until(source, int(asof[:4]) + 1)
    lo, hi = _day(PERIODS[0]), _day(asof)
    series = []
    for s in SERIES:
        spans = [(_day(r["start"]), _day(r["end"])) for r in rows if r["series"] == s["key"]]
        starts = (s.get("from", PERIODS[0]), *PERIODS[1:])
        first = _day(starts[0])
        wins = windows(spans, s["window"], first, hi)
        by = {}
        for c in sorted(classes):
            ds = {x for x in (_day(d) for d in classes[c]) if first <= x <= hi}
            if ds:
                by[c] = {"with": with_count(wins, ds)[0], "launch_days": len(ds)}
        series.append({"key": s["key"], "name": s["name"], "window": list(s["window"]), "mode": s["mode"],
                       "periods": [period(spans, s["window"], s["mode"], days, p, asof, s["key"]) for p in starts], "classes": by})
    return {
        "asof": asof, "from": list(PERIODS), "rule": {"shifts": 2 * SHIFT, "limit": LIMIT, "min_events": MIN_EVENTS,
                                                         "power_factor": POWER_FACTOR, "power_sets": POWER_SETS, "power_min": POWER_MIN},
        "series": series,
        "events": [r for r in rows if _day(r["end"]) >= lo - LIST_BEFORE and _day(r["start"]) <= hi],
        "missing": [{k: r.get(k) for k in ("series", "name", "year", "start_known", "end_known", "reason", "source_url")}
                    for r in source["missing"] if r["status"] in MISSING_DATES],
        "imagery": imagery_note(source["imagery"]),
    }
