"""発射の前後にあった出来事（米韓の演習・記念日・党の会議など）を、発射日と突き合わせて数える。

材料は nk/source/signs/（発射の記録は見ずに作った、日付つきの出来事の表）：
- anniversaries.json：毎年固定の日（月日・名前・系列・何年から）。年ごとの行はここで作る
- exercises.json・politics.json：始まりと終わりの日がそろった出来事（出典の URL つき）
- imagery.json：試験場の衛星画像の報告（公開日・区分・数えるか）。counted の行だけを、公開日（日本時間）1 日の出来事にする
- missing.json：日付がそろわず数えに入れていない出来事と、取りやめ・未開催

    load(dir)                       -> 材料（形が悪ければ BadSource）
    count(source, days, classes, before) -> docs/data/nk/signs2.json の中身

決まり（第 2 版。2026-12-23 に、実際の発射日に当てる前に決めた。結果を見て動かさない。動かす時は版を分け、前の結果を残す。
第 1 版の最後の結果は docs/data/nk/signs.json にあり、もう作り直さない）：
- 数えるのは発射日（回の日付。同じ日の回は 1 日）。期間は PERIODS の始まりの日〜記録の最後の発射日（asof）。
  系列に from があれば、1 つ目の期間はその日から（材料がその日より前に無い系列。発射の側も同じ期間だけ）。
- 窓は、始まりの before 日前〜終わりの after 日後。before が −1 なら始まりの翌日から（画像の報告は、公開の日の
  記事と発射の前後が決まらないので、翌日〜14 日後）。同じ系列の窓が重なる日は 1 日。期間の外へ出る分は切り、
  窓が期間に 1 日も掛からない出来事は数えない。
- 伴った（with）＝窓に入った発射日の数。当たった（hit）＝窓に発射日があった出来事の数。
- 束（clusters）：期間の中の発射日を、隣まで GAP 日以内でつないだ物。形を変えずに束ごとに −MOVE〜+MOVE 日の各日へ
  同じ確率で動かし（期間の外へ出る動かし方は除く）、窓に入る日数の分布を畳み込みで正確に出す。乱数は使わない。
- ふだん（moved_mean）＝その分布の平均。倍率（ratio）＝伴った ÷ ふだん。
- p_more＝今の数より多い確率＋同じ確率の半分。p_less＝今の数より少ない確率＋同じ確率の半分。
- 判定：p_more が MORE の線以下なら more-strong・more-weak、p_less が LESS の線以下なら less-strong・less-weak。
  どちらでもなければ、2 倍の増えを POWER_MIN 以上見つけられる時 no-double（2 倍の増えは見えない）、3 倍なら no-triple、
  どちらも届かなければ unknown（件数が足りず判断できない）。
- 見つける力（power）：窓に掛かる束が 2 倍（x2）・3 倍（x3）の時に「多い」、全部消えた時（x0）に「少ない」と出る割合
  （線はどれも「弱い」の方）。発射日は、年ごとの率で束の始まりを置いて作る（draw）。POWER_SETS 組。乱数の種は系列と期間で決まる。
  2 倍・3 倍は、同じ作り方の別の組から、窓に掛かる束を 1 組分・2 組分足す。
- 見つける力は重いので、発射日・出来事の日付・決まりから作った印（stamp）が前の signs2.json と同じなら、前の値を使う。
  計算の仕方を変えた時は VERSION を上げる（印が変わる）。
- 出来事が MIN_EVENTS 未満の期間は、倍率も判定も出さない（few）。
- mode が accompany の系列は、伴った数だけを出す（発射を受けて組まれた訓練が混ざる）。
標準ライブラリだけで動く。
"""
from __future__ import annotations

import datetime
import hashlib
import json
import math
import random
from itertools import accumulate
from pathlib import Path
from urllib.parse import urlsplit

# 出来事 1 つの長さの上限（日）。日付の打ち間違いを拾う（一番長い物は 2 か月のフォール・イーグル）
MAX_DAYS = 100
PERIODS = ("2016-01-01", "2022-01-01")
VERSION = 2
GAP, MOVE, MIN_EVENTS = 7, 30, 5
MORE, LESS = (0.005, 0.05), (0.005, 0.025)      # 強い・弱い の線
POWER_SETS, POWER_MIN = 4000, 0.5
POWER_LONG = 0.08                    # 作り物の束のうち、2 日以上の束の形を引く割合（設計 2 章「束」）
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
def windows(spans: list[tuple[int, int]], window: tuple[int, int], lo: int, hi: int) -> list[range]:
    """出来事（始まり・終わりの通し番号）ごとの窓。期間 lo〜hi（両端を含む）の外は切り、残らない窓は出さない。"""
    out = []
    for a, b in spans:
        r = range(max(lo, a - window[0]), min(hi, b + window[1]) + 1)
        if r:
            out.append(r)
    return out


def with_count(wins: list[range], days: set[int]) -> tuple[int, int]:
    """窓に入った発射日の数と、窓の日の数。重なる日は 1 日。"""
    cover = set()
    for r in wins:
        cover.update(r)
    return len(cover & days), len(cover)


def clusters(days) -> list[list[int]]:
    """発射日を、隣まで GAP 日以内でつないだ束。"""
    out = []
    for d in sorted(days):
        if out and d - out[-1][-1] <= GAP:
            out[-1].append(d)
        else:
            out.append([d])
    return out


class Field:
    """1 つの系列・期間の窓。日は、期間の始まりを 0 とする番号。"""

    def __init__(self, wins: list[range], lo: int, hi: int):
        self.n = hi - lo + 1
        self.cover = [0] * self.n
        for r in wins:
            for d in r:
                self.cover[d - lo] = 1
        self.upto = [0, *accumulate(self.cover)]        # upto[i]＝0〜i−1 日目の窓の日の数
        self.known: dict[tuple, list[float]] = {}
        self.wide = int.from_bytes(bytes(self.cover), "little")        # 1 日を 1 バイトに置いた cover
        self.shapes: dict[tuple, bytes] = {}

    def by_start(self, c: list[int]) -> bytes:
        """束の形ごとに、先頭の日（0〜）を 1 日ずつ変えた時に窓へ入る日数の並び。同じ形なら使い回す。"""
        shape = tuple(d - c[0] for d in c)
        if shape not in self.shapes:
            self.shapes[shape] = sum(self.wide >> 8 * x for x in shape).to_bytes(self.n + 1, "little")
        return self.shapes[shape]

    def spread(self, c: list[int]) -> list[float]:
        """束 1 つを動かした時に、窓へ 0・1・2… 日入る確率。"""
        key = tuple(c)
        if key not in self.known:
            a, b = max(0, c[0] - MOVE), min(self.n - 1 - (c[-1] - c[0]), c[0] + MOVE)
            if len(c) == 1:
                ways = [0, self.upto[b + 1] - self.upto[a]]
                ways[0] = b - a + 1 - ways[1]
            else:
                part = self.by_start(c)[a:b + 1]
                ways = [part.count(i) for i in range(max(part) + 1)]
            while len(ways) > 1 and not ways[-1]:
                ways.pop()
            self.known[key] = [w / (b - a + 1) for w in ways]
        return self.known[key]

    def compare(self, cs: list[list[int]]) -> tuple[int, float, float, float]:
        """今の数、動かした時の平均、今の数より多い確率、少ない確率（どちらも、同じ確率の半分を足す）。"""
        now, mean, dist = sum(self.cover[d] for c in cs for d in c), 0.0, [1.0]
        for c in cs:
            f = self.spread(c)
            if len(f) == 1:
                continue
            mean += sum(i * x for i, x in enumerate(f))
            # 今の数までの確率だけを持つ（それより多い方は、1 から引く）
            size = min(len(dist) + len(f) - 1, now + 1)
            if len(f) == 2:
                stay, go = f
                dist = [x * stay + y * go for x, y in zip([*dist, 0.0], [0.0, *dist])][:size]
            else:
                new = [0.0] * size
                for i, x in enumerate(f):
                    for j, y in enumerate(dist[:max(0, size - i)]):
                        new[i + j] += x * y
                dist = new
        same = dist[now] / 2 if now < len(dist) else 0.0
        less = sum(dist[:now]) + same
        return now, mean, max(0.0, 1 - less), less

    def touched(self, c: list[int]) -> bool:
        return any(self.cover[d] for d in c)


def draw(rng: random.Random, years: list[tuple[int, int, float]], shapes: list[tuple[int, ...]], n: int) -> set[int]:
    """作り物の発射日。years は（始まり, 終わり, 1 日に束が始まる率）。束は 1 日だけの物と、POWER_LONG の割合で shapes の形。"""
    out = set()
    for a, b, rate in years:
        if rate <= 0:
            continue
        gap, d = math.log(1 - min(rate, 0.99)), a - 1
        while True:
            d += 1 + int(math.log(1 - rng.random()) / gap)       # 次の束までの日数
            if d > b:
                break
            shape = shapes[int(rng.random() * len(shapes))] if shapes and rng.random() < POWER_LONG else (0,)
            out.update(d + x for x in shape if d + x < n)
    return out


def power(field: Field, cs: list[list[int]], start: int, seed: str) -> dict[str, float]:
    """窓に掛かる束が 2 倍・3 倍の時に「多い」、全部消えた時に「少ない」と出る割合。start は期間の始まりの通し番号。"""
    rng, days = random.Random(seed), [d for c in cs for d in c]
    shapes = [tuple(d - c[0] for d in c) for c in cs if len(c) > 1]
    size = 1 + (POWER_LONG * (sum(map(len, shapes)) / len(shapes) - 1) if shapes else 0)       # 束 1 つの平均の日数
    years, a = [], 0
    while a < field.n:
        b = min(field.n, datetime.date(datetime.date.fromordinal(start + a).year + 1, 1, 1).toordinal() - start) - 1
        years.append((a, b, sum(a <= d <= b for d in days) / (b - a + 1) / size))
        a = b + 1

    def made():
        return clusters(draw(rng, years, shapes, field.n))

    def more(days):
        return field.compare(clusters(days))[2] <= MORE[1]
    found = {"x2": 0, "x3": 0, "x0": 0}
    for _ in range(POWER_SETS):
        base, two, three = made(), made(), made()
        days = {d for c in base for d in c} | {d for c in two if field.touched(c) for d in c}
        found["x2"] += more(days)
        found["x3"] += more(days | {d for c in three if field.touched(c) for d in c})
        found["x0"] += field.compare([c for c in base if not field.touched(c)])[3] <= LESS[1]
    return {k: round(v / POWER_SETS, 5) for k, v in found.items()}


def judge(p_more: float, p_less: float, can: dict[str, float]) -> str:
    """判定。can は見つける力（power）。"""
    for name, p, (strong, weak) in (("more", p_more, MORE), ("less", p_less, LESS)):
        if p <= weak:
            return f"{name}-strong" if p <= strong else f"{name}-weak"
    return "no-double" if can["x2"] >= POWER_MIN else "no-triple" if can["x3"] >= POWER_MIN else "unknown"


def period(spans: list[tuple[int, int]], window: tuple[int, int], mode: str, days: set[int], start: str, asof: str, seed: str = "",
           known: dict | None = None) -> dict:
    """期間 1 つの数と判定。known は、印が同じ時に使う前の見つける力。"""
    lo, hi = _day(start), _day(asof)
    inside = {d for d in days if lo <= d <= hi}
    wins = windows(spans, window, lo, hi)
    k, n = with_count(wins, inside)
    cs = clusters(d - lo for d in inside)
    out = {"from": start, "launch_days": len(inside), "with": k, "events": len(wins), "hit": None, "window_days": n, "clusters": len(cs),
           "moved_mean": None, "ratio": None, "p_more": None, "p_less": None, "power": None, "verdict": None}
    if mode != "full":
        return out
    out["hit"] = sum(any(d in inside for d in r) for r in wins)
    if len(wins) < MIN_EVENTS:
        out["verdict"] = "few"
        return out
    field = Field(wins, lo, hi)
    _, mean, p_more, p_less = field.compare(cs)
    out["power"] = known or power(field, cs, lo, f"{seed} {start}")
    out.update(moved_mean=round(mean, 4), ratio=round(k / mean, 4) if mean else None, p_more=round(p_more, 5), p_less=round(p_less, 5),
               verdict=judge(p_more, p_less, out["power"]))
    return out


def stamp(rows: list[dict], days: set[int]) -> str:
    """見つける力を決める物（発射日・出来事の日付・決まり）の印。"""
    rule = [VERSION, GAP, MOVE, MIN_EVENTS, MORE, LESS, POWER_SETS, POWER_LONG, PERIODS, [[s["key"], s["window"], s["mode"], s.get("from")] for s in SERIES]]
    what = [rule, sorted(days), sorted([r["series"], r["start"], r["end"]] for r in rows)]
    return hashlib.sha256(json.dumps(what, separators=(",", ":")).encode()).hexdigest()[:16]


def known_power(before, mark: str) -> dict[tuple[str, str], dict]:
    """前の signs2.json の見つける力（{(系列, 期間の始まり): 値}）。印が違う・形が違う時は空か、その期間だけ無い。"""
    out = {}
    try:
        if before["stamp"] == mark:
            for s in before["series"]:
                for p in s["periods"]:
                    w = p.get("power")
                    if isinstance(w, dict) and set(w) == {"x2", "x3", "x0"} and all(type(v) in (int, float) and 0 <= v <= 1 for v in w.values()):
                        out[s["key"], p["from"]] = w
    except (KeyError, TypeError, AttributeError):
        return {}
    return out


def imagery_note(doc: dict) -> dict:
    """画像の報告の出どころと、数えた・数えていない本数、最後の報告の日、記事の一覧を見た日。"""
    used = [r["published_jst"] for r in doc["rows"] if r["counted"]]
    return {"source_name": doc["source_name"], "source_url": doc["source_url"], "counted": len(used), "excluded": len(doc["rows"]) - len(used),
            "last": max(used), "checked": doc["checked"]}


def count(source: dict, launch_days: list[str], classes: dict[str, set[str]], before: dict | None = None) -> dict:
    """signs2.json の中身。launch_days は回の日付（重なってよい）、classes は {区分: その区分の発があった回の日付}、
    before は前の signs2.json（印が同じなら見つける力を引き継ぐ）。
    asof は記録の最後の発射日（組み立てた日を書かないので、発射が増えなければ中身は動かない）。"""
    asof = max(launch_days)
    days = {_day(d) for d in launch_days}
    # 窓は出来事の前から始まるので、毎年の日は期間の終わりの次の年まで作る（年末の発射と、年の初めの記念日）
    rows = rows_until(source, int(asof[:4]) + 1)
    lo, hi = _day(PERIODS[0]), _day(asof)
    mark = stamp(rows, days)
    known = known_power(before, mark)
    ahead = {s["key"]: s["window"][0] for s in SERIES}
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
                       "periods": [period(spans, s["window"], s["mode"], days, p, asof, s["key"], known.get((s["key"], p))) for p in starts],
                       "classes": by})
    return {
        "version": VERSION, "asof": asof, "from": list(PERIODS), "stamp": mark,
        "rule": {"gap": GAP, "move": MOVE, "min_events": MIN_EVENTS, "more": list(MORE), "less": list(LESS),
                 "power_sets": POWER_SETS, "power_min": POWER_MIN},
        "series": series,
        # 窓の始まりが asof までの出来事（始まりが asof の後でも、窓が掛かれば数えている）。窓が翌日からの系列は、当日の報告も札に要る
        "events": [r for r in rows if _day(r["end"]) >= lo - LIST_BEFORE and _day(r["start"]) - max(0, ahead[r["series"]]) <= hi],
        "missing": [{k: r.get(k) for k in ("series", "name", "year", "start_known", "end_known", "reason", "source_url")}
                    for r in source["missing"] if r["status"] in MISSING_DATES],
        "imagery": imagery_note(source["imagery"]),
    }
