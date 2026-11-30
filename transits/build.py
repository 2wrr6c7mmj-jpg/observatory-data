"""Build the public 統幕の外の海峡通過 dataset (docs/data/transits/).

    python -m transits.build [--out DIR] [--ledger CSV] [--jso CSV]

Reads the hand-made ledger (transits/ledger.csv) and the automatic rows (OUT/auto.json, written by
transits.collect), checks every ledger column (a row with a bad value is dropped and the reason goes to
status.json), puts rows that report the same passage into one (ledger values win), links each row to the
統幕's own passages by hull number (jso_before / jso_after) and writes events.json (fields/rows, newest first),
events.csv, meta.json and status.json. Needs no network.
"""
from __future__ import annotations

import argparse
import collections
import csv
import datetime as dt
import json
import re
import sys
from pathlib import Path

from . import schema as S

DROPPED_KEPT = 60        # reasons kept in status.json
JSO_WINDOW_DAYS = 90
MERGE_DAYS = 1
INT_COLS = ("n_units",)
FLAG_COLS = S.FLAGS


# ---------------------------------------------------------------- reading and checking rows

def _blank(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


def read_ledger(path: Path) -> list[dict]:
    if not Path(path).exists():
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        missing = [c for c in S.LEDGER_COLUMNS if c not in (r.fieldnames or [])]
        if missing:
            raise SystemExit(f"{path}: missing columns {missing}")
        return [dict(x) for x in r if any(not _blank(v) for v in x.values())]


def check_row(raw: dict, *, ledger: bool, known: set[str] | None = None, unknown: collections.Counter | None = None) -> tuple[dict | None, list[str]]:
    """(normalised row, []) or (None, reasons). Empty values become None; n_units int; has_* 0/1."""
    known = known if known is not None else S.class_names()
    why: list[str] = []
    row = {c: (None if _blank(raw.get(c)) else str(raw[c]).strip()) for c in S.LEDGER_COLUMNS}

    def need(col):
        if row[col] is None:
            why.append(f"{col}: empty")
            return False
        return True

    def enum(col, allowed, required=True):
        if row[col] is None:
            if required:
                why.append(f"{col}: empty")
            return
        if row[col] not in allowed:
            why.append(f"{col}: {row[col]!r} is not one of {'/'.join(allowed)}")

    d = S.valid_date(row["date"]) if need("date") else None
    if row["date"] and d is None:
        why.append(f"date: {row['date']!r} is not a date")
    de = None
    if row["date_end"]:
        de = S.valid_date(row["date_end"])
        if de is None:
            why.append(f"date_end: {row['date_end']!r} is not a date")
        elif d and de < d:
            why.append("date_end: before date")
    enum("date_precision", S.PRECISIONS)
    if row["date_precision"] == "days" and not row["date_end"]:
        why.append("date_precision days needs date_end")
    if row["date_precision"] == "day" and row["date_end"]:
        why.append("date_precision day with date_end")
    if row["date_precision"] == "month" and d and d.day != 1:
        why.append("date_precision month needs the 1st of the month")
    if row["pub_date"] is not None and S.valid_date(row["pub_date"]) is None:
        why.append(f"pub_date: {row['pub_date']!r} is not a date")
    if ledger and row["pub_date"] is None:
        why.append("pub_date: empty")
    enum("nation", S.NATIONS)
    enum("force", S.FORCES)
    enum("strait", S.STRAITS)
    enum("channel", S.CHANNELS, required=False)
    if row["channel"] and row["strait"] != "luzon":
        why.append("channel only with strait luzon")
    enum("dir", S.DIRS, required=False)
    enum("waters_from", S.WATERS, required=False)
    enum("waters_to", S.WATERS, required=False)
    if row["waters_from"] and row["waters_from"] == row["waters_to"]:
        why.append("waters_from equals waters_to")
    # event_id
    if ledger:
        if need("event_id"):
            m = re.fullmatch(r"(\d{4}-\d{2}-\d{2})-([a-z_]+)-(\d+)", row["event_id"])
            if not m:
                why.append(f"event_id: {row['event_id']!r} is not YYYY-MM-DD-<strait>-<n>")
            elif m.group(1) != row["date"] or m.group(2) != row["strait"]:
                why.append("event_id does not match date and strait")
    # numbers
    if row["n_units"] is not None:
        if re.fullmatch(r"\d{1,3}", row["n_units"]):
            row["n_units"] = int(row["n_units"])
        else:
            why.append(f"n_units: {row['n_units']!r} is not a count")
    hulls = []
    if row["hulls"]:
        hulls = row["hulls"].split()
        bad = [h for h in hulls if not re.fullmatch(r"\d{1,5}", h)]
        if bad:
            why.append(f"hulls: {bad} are not hull numbers")
        row["hulls"] = " ".join(dict.fromkeys(hulls))
    if isinstance(row["n_units"], int) and hulls and len(set(hulls)) > row["n_units"]:
        why.append("n_units is smaller than the number of hulls")
    for c in FLAG_COLS:
        if row[c] is not None:
            if row[c] in ("0", "1"):
                row[c] = int(row[c])
            else:
                why.append(f"{c}: {row[c]!r} is not 0 or 1")
    # units
    if row["units"]:
        found = []
        for tok in row["units"].split(" / "):
            m = S._UNIT.fullmatch(tok.strip())
            name, hull = (m.group("name"), m.group("hull")) if m else (tok.strip(), None)
            kind = S.unit_kind(name, known)
            if kind is None:
                why.append(f"units: {tok.strip()!r} is not a class, a ship type, 調査船「…」 (with ×N and (hull) at most)")
            elif kind == "unknown_class":
                found.append(name)
            if hull and hulls and hull not in hulls:
                why.append(f"units: hull {hull} is not in hulls")
        if unknown is not None and not why:
            unknown.update(found)
    # reporters, basis, confidence
    reps = row["reporter"].split() if row["reporter"] else []
    if not reps:
        why.append("reporter: empty")
    bad = [r for r in reps if r not in S.REPORTERS]
    if bad:
        why.append(f"reporter: unknown {bad}")
    row["reporter"] = " ".join(dict.fromkeys(reps)) or None
    enum("basis", S.BASES)
    enum("confidence", S.CONFIDENCES)
    if row["basis"] in S.OFFICIAL_BASES and not [r for r in reps if r not in ("MEDIA", "OSINT")]:
        why.append("basis official needs the code of a public body in reporter")
    if row["confidence"] == "中" and 1 + len((raw.get("more_urls") or "").split()) < 2:
        why.append("confidence 中 needs two or more sources (url + more_urls)")
    if row["basis"] in S.OFFICIAL_BASES and row["confidence"] and row["confidence"] != "高":
        why.append("confidence must be 高 when basis is official / official_via_media")
    if row["basis"] in ("media", "osint") and row["confidence"] == "高":
        why.append("confidence 高 needs an official basis")
    if row["strait"] == "yonaguni_taiwan" and reps and {r for r in reps if r not in ("MEDIA", "OSINT")} == {"JP_JSO"}:
        why.append("yonaguni_taiwan: a passage only the 統幕 published is in the 統幕's data, not here (yonaguni_taiwan)")
    # sources
    if need("url") and not re.fullmatch(r"https://\S+", row["url"] or ""):
        why.append("url: not an https URL")
    more = row["more_urls"].split() if row["more_urls"] else []
    if [u for u in more if not re.fullmatch(r"https://\S+", u)]:
        why.append("more_urls: not https URLs")
    row["more_urls"] = " ".join(dict.fromkeys(u for u in more if u != row["url"])) or None
    if ledger and row["title"] is None:
        why.append("title: empty")
    if row["checked"] is not None and S.valid_date(row["checked"]) is None:
        why.append(f"checked: {row['checked']!r} is not a date")
    return (None, why) if why else (row, [])


def read_auto(out: Path) -> tuple[list[dict], dict]:
    p = Path(out) / "auto.json"
    if not p.exists():
        return [], {}
    data = json.loads(p.read_text(encoding="utf-8"))
    return list(data.get("events") or []), data.get("last_run") or {}


# ---------------------------------------------------------------- merging

def span(row: dict) -> tuple[dt.date, dt.date]:
    d = S.valid_date(row["date"])
    if row.get("date_precision") == "month":
        last = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)
        return d, last
    return d, S.valid_date(row.get("date_end") or row["date"]) or d


def _hulls(row) -> set[str]:
    return set((row.get("hulls") or "").split())


def _classes(row) -> set[str]:
    return {n for n, _ in S.split_units(row.get("units") or "") if n not in S.GENERIC_TYPES}


def same_event(a: dict, b: dict) -> bool:
    """Same strait, dates within a day of each other, a hull number or a class in common, compatible nations."""
    if a["strait"] != b["strait"] or b["nation"] not in S.NATION_OK[a["nation"]]:
        return False
    (a0, a1), (b0, b1) = span(a), span(b)
    gap = dt.timedelta(days=MERGE_DAYS)
    if not (a0 - gap <= b1 and b0 - gap <= a1):
        return False
    return bool(_hulls(a) & _hulls(b)) or bool(_classes(a) & _classes(b))


def _order(codes) -> str | None:
    s = {c for c in codes if c}
    return " ".join(c for c in S.REPORTERS if c in s) or None


def merge_rows(a: dict, b: dict) -> dict:
    """One row from two that report the same passage. Ledger + automatic: every value of the ledger row stays (the
    confidence, basis, reporters and pub_date too); the automatic row only adds its URLs to more_urls and never
    raises the confidence. Two automatic rows: the stronger source wins, empty columns are filled from the other,
    and sources, reporters, basis and confidence are combined."""
    urls_of = lambda r: [r["url"]] + (r["more_urls"] or "").split()
    if a["origin"] != b["origin"]:
        first, second = (a, b) if a["origin"] == "ledger" else (b, a)
        out = dict(first)
        urls = list(dict.fromkeys(urls_of(first) + urls_of(second)))
        out["url"], out["more_urls"] = urls[0], " ".join(urls[1:]) or None
        return out
    first, second = sorted((a, b), key=lambda r: (S.BASIS_RANK[r["basis"]], r["pub_date"] or "9", r["url"]))
    out = dict(first)
    for c in S.LEDGER_COLUMNS:
        if out.get(c) is None and second.get(c) is not None and c not in ("date_end", "date_precision"):
            out[c] = second[c]
    urls = list(dict.fromkeys(urls_of(first) + urls_of(second)))
    out["url"], out["more_urls"] = urls[0], " ".join(urls[1:]) or None
    out["reporter"] = _order((first["reporter"] or "").split() + (second["reporter"] or "").split())
    out["basis"] = min(first["basis"], second["basis"], key=S.BASIS_RANK.get)
    pubs = [p for p in (first["pub_date"], second["pub_date"]) if p]
    out["pub_date"] = min(pubs) if pubs else None
    out["confidence"] = confidence(out["basis"], len(urls), a["confidence"], b["confidence"])
    return out


def confidence(basis: str, n_urls: int, *given) -> str:
    """高 = an official publication; 中 = no official one but two or more separate reports; 低 = one report or only a
    tracker. A merged row never gets lower than the confidence of the rows it came from."""
    rule = "高" if basis in S.OFFICIAL_BASES else ("中" if n_urls >= 2 else "低")
    best = max([rule] + [g for g in given if g in S.CONF_RANK], key=S.CONF_RANK.get)
    return best


def unify(ledger: list[dict], auto: list[dict]) -> tuple[list[dict], int]:
    """(rows, number of merges). Ledger rows first, so that they are the base of every group."""
    rows: list[dict] = []
    merges = 0
    for r in sorted(ledger, key=lambda r: (r["date"], r["event_id"])) + \
            sorted(auto, key=lambda r: (r["pub_date"] or "", r["url"])):
        for i, g in enumerate(rows):
            if same_event(g, r) and not (g["origin"] == "ledger" == r["origin"]):
                rows[i] = merge_rows(g, r)
                merges += 1
                break
        else:
            rows.append(r)
    used = {r["event_id"] for r in rows if r.get("event_id")}
    for r in sorted((r for r in rows if not r.get("event_id")), key=lambda r: (r["date"], r["strait"], r["url"])):
        n = 1
        while f"{r['date']}-{r['strait']}-{n}" in used:
            n += 1
        r["event_id"] = f"{r['date']}-{r['strait']}-{n}"
        used.add(r["event_id"])
    return rows, merges


# ---------------------------------------------------------------- the 統幕's passages

def read_jso(path: Path) -> list[dict]:
    if not Path(path).exists():
        return []
    with open(path, encoding="utf-8", newline="") as f:
        return [{"id": r["sighting_id"], "nation": r["nation"], "date": r["date"], "strait": r.get("strait"),
                 "hulls": set((r.get("hulls") or "").split())}
                for r in csv.DictReader(f) if S.valid_date(r.get("date"))]


def same_as_jso(row: dict, passages: list[dict]) -> bool:
    """The 統幕 published a passage of the same strait on a day of this row, with a hull in common (or the row has
    no hulls): the row is that passage and is not kept (the 統幕's data has it)."""
    start, end = span(row)
    hulls = _hulls(row)
    return any(p["strait"] == row["strait"] and start <= dt.date.fromisoformat(p["date"]) <= end
               and p["nation"] in S.NATION_OK[row["nation"]] and (not hulls or hulls & p["hulls"]) for p in passages)


JSO_MAX_LINKS = 5


def link_jso(row: dict, passages: list[dict]) -> dict:
    """The 統幕's passages with a hull number in common, before and after the event (within 90 days; the event's own
    day counts for jso_before only). Each side is "<sighting_id>|<YYYY-MM-DD>" joined by a space, the nearest date first
    (ties by sighting_id), at most JSO_MAX_LINKS; None when there is none."""
    out = {"jso_before": None, "jso_after": None}
    hulls = _hulls(row)
    if not hulls:
        return out
    start, end = span(row)
    win = dt.timedelta(days=JSO_WINDOW_DAYS)
    before, after = [], []
    for p in passages:
        if p["nation"] not in S.NATION_OK[row["nation"]] or not (p["hulls"] & hulls):
            continue
        d = dt.date.fromisoformat(p["date"])
        if start - win <= d <= start:
            before.append(((start - d).days, int(p["id"]) if str(p["id"]).isdigit() else 0, p))
        if end < d <= end + win:
            after.append(((d - end).days, int(p["id"]) if str(p["id"]).isdigit() else 0, p))
    fmt = lambda lst: " ".join(f"{p['id']}|{p['date']}" for _, _, p in sorted(lst, key=lambda t: t[:2])[:JSO_MAX_LINKS]) or None
    out["jso_before"], out["jso_after"] = fmt(before), fmt(after)
    return out


# ---------------------------------------------------------------- output

def sort_key(r):
    return (r["date"], r["pub_date"] or "", r["event_id"])


def csv_value(v):
    return "" if v is None else v


def write_json(path: Path, value, indent=None):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=indent, separators=None if indent else (",", ":")) + "\n",
                    encoding="utf-8")


def counts(rows: list[dict]) -> dict:
    reporters = collections.Counter(c for r in rows for c in (r["reporter"] or "").split())
    return {
        "events": len(rows),
        "by_strait": dict(sorted(collections.Counter(r["strait"] for r in rows).items())),
        "by_year": dict(sorted(collections.Counter(r["date"][:4] for r in rows).items())),
        "by_reporter": dict(sorted(reporters.items(), key=lambda kv: (-kv[1], kv[0]))),
        "by_confidence": {c: sum(1 for r in rows if r["confidence"] == c) for c in S.CONFIDENCES},
        "by_origin": dict(sorted(collections.Counter(r["origin"] for r in rows).items())),
        "with_jso_before": sum(1 for r in rows if r["jso_before"]),
        "with_jso_after": sum(1 for r in rows if r["jso_after"]),
    }


def build(out: Path, ledger_path: Path, jso_path: Path, now: dt.datetime | None = None) -> dict:
    now = now or dt.datetime.now(dt.timezone.utc)
    known = S.class_names()
    dropped: list[dict] = []
    unknown: collections.Counter = collections.Counter()
    seen_ids: set[str] = set()
    ledger: list[dict] = []
    raw_ledger = read_ledger(ledger_path)
    for i, raw in enumerate(raw_ledger, start=2):
        row, why = check_row(raw, ledger=True, known=known, unknown=unknown)
        if row and row["event_id"] in seen_ids:
            row, why = None, [f"event_id {raw.get('event_id')!r} appears twice"]
        if row is None:
            dropped.append({"origin": "ledger", "line": i, "id": raw.get("event_id") or raw.get("url"), "reasons": why})
            continue
        seen_ids.add(row["event_id"])
        row["origin"] = "ledger"
        ledger.append(row)
    raw_auto, last_run = read_auto(out)
    auto: list[dict] = []
    for raw in raw_auto:
        row, why = check_row(raw, ledger=False, known=known, unknown=unknown)
        if row is None:
            dropped.append({"origin": "auto", "id": raw.get("url"), "reasons": why})
            continue
        row["event_id"] = None
        row["origin"] = "auto"
        auto.append(row)
    rows, merges = unify(ledger, auto)
    passages = read_jso(jso_path)
    same = [r for r in rows if same_as_jso(r, passages)]
    rows = [r for r in rows if r not in same]
    for r in rows:
        r.update(link_jso(r, passages))
    rows.sort(key=sort_key, reverse=True)

    out.mkdir(parents=True, exist_ok=True)
    cols = S.EVENT_COLUMNS
    write_json(out / "events.json", {"fields": cols, "rows": [[r.get(c) for c in cols] for r in rows]})
    with open(out / "events.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in rows:
            w.writerow([csv_value(r.get(c)) for c in cols])
    write_json(out / "meta.json", meta_doc(), indent=1)
    status = {
        "built_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        **counts(rows),
        "latest_date": max((r["date"] for r in rows), default=None),
        "ledger_rows": len(raw_ledger), "ledger_kept": len(ledger), "auto_rows": len(raw_auto), "auto_kept": len(auto),
        "merged": merges, "dropped_as_jso": [{"id": r["event_id"], "date": r["date"], "strait": r["strait"]} for r in same][:DROPPED_KEPT],
        "unknown_classes": dict(sorted(unknown.items(), key=lambda kv: (-kv[1], kv[0]))),
        "dropped_count": len(dropped), "dropped": dropped[:DROPPED_KEPT],
        "jso_passages_with_hulls": len(passages),
        "auto_last_run": last_run or None,
    }
    write_json(out / "status.json", status, indent=1)
    return status


def meta_doc() -> dict:
    return {
        "dataset": "transits",
        "title": "統幕の外の海峡通過：台湾海峡・ルソン海峡・与那国－台湾を通った中国・ロシアの艦船",
        "definition": "1 行＝1 つの船の群れが 1 つの海峡を 1 回通ったこと（統幕の jso/passages と同じ単位）。同じ通過を伝える複数の出典は 1 行にまとめ、url（いちばん強い出典）と more_urls に並べる。"
                      "日付は通過した日（現地の日付、原文どおり）。日が分からないときは公表日を入れず、月だけ分かれば月の 1 日と date_precision=month、数日にわたれば date_end と date_precision=days。",
        "target": {
            "straits": {"taiwan_strait": "台湾海峡", "luzon": "ルソン海峡（バシー・バリンタン・バブヤンの各海峡は channel に bashi／balintang／babuyan）",
                        "yonaguni_taiwan": "与那国－台湾（統幕が公表した分は jso のデータにあるので、ここには統幕以外の公表だけ）"},
            "vessels": "中国（海軍・海警・調査船・海上民兵）とロシア（海軍）。中露共同は CNRU",
            "publications": "公的機関（台湾国防部・海巡署、フィリピン軍・海軍・沿岸警備隊・国家海事評議会、中国国防部・海軍・東部戦区・南部戦区・海警局、統幕、米海軍・インド太平洋軍）が船の種類か艦番号を明らかにして通過を公表したものと、それを伝える報道。公式の公表がなく報道や民間の追跡者だけが伝えたものは確度を下げて入れる",
            "completeness": "上の条件に合う公表は全部入れることを目標にする。期間は 2013 年以降、少なくとも 2016 年以降は漏れなく。目標であって達成ではない（limitations と status.json の件数を見ること）",
        },
        "files": {
            "events.json": "{fields, rows}（jso/passages.json と同じ形）。新しい順。台帳の列 + origin + jso_before / jso_after",
            "events.csv": "同じ中身の CSV",
            "status.json": "作った時刻、件数（海峡・年・公表元・確度ごと）、最新の通過日、落とした行とその理由、自動収集の最後の実行と結果",
            "auto.json": "自動収集の保存先：読んだ記事の記録（読み直さない）と、原文と照合を通った行。記事の本文は入れない（見出しと URL だけ）",
        },
        "fields": {
            "event_id": "YYYY-MM-DD-<strait>-<n>（n は同じ日・同じ海峡の通し番号）",
            "date / date_end / date_precision": "通過の日（最後の日）と精度 day／days／month",
            "pub_date": "いちばん早い公表・報道の日",
            "nation / force": "CN／RU／CNRU、navy／coast_guard／research／militia／other",
            "dir / waters_from / waters_to": "進んだ向きと出発側・行先の海域。向きから地理的に一意に言えるときだけ海域を埋める（台湾海峡の N＝南シナ海→東シナ海、S は逆。ルソン海峡と与那国－台湾は E・W だけ：ルソン海峡の E＝南シナ海→太平洋、与那国－台湾の E＝東シナ海→太平洋）",
            "units": "統幕の書き方：クラス名(艦番号) を ' / ' でつなぐ。クラス名は jso/ref/vessel_classes.csv の class_jp。クラスが分からないときは艦種の一般名（艦艇・駆逐艦・フリゲート・補給艦など）を書き、隻数が分かれば ×N を付ける（例 駆逐艦×2）。表に無い「○○級＋艦種」は通し、status.json の unknown_classes に名前と件数を出す。海警は 中国海警船(3301)、調査船は 調査船「向陽紅10」",
            "names / n_units / hulls": "原文にある艦名、隻数、艦番号（空白区切り）。null は不明、0 は原文に明記されたときだけ",
            "has_cv / has_aor / has_agi / has_sub": "空母・補給艦・情報収集艦・潜水艦を含むなら 1。編成の全体が書いてあり含まないと言えるときだけ 0。それ以外は null（自動の分は 0 を付けない）",
            "reporter": "公表した組織の符号（空白区切り）：" + " ".join(S.REPORTERS),
            "basis": "出典のうち最も強いもの。official＝組織自身の発表の頁／official_via_media＝組織の発表を伝えた報道（本文に帰属の言葉がある）／media＝帰属の引用がない報道／osint＝民間の追跡者",
            "confidence": "高＝official か official_via_media／中＝公式がなく別々の報道 2 件以上／低＝報道 1 件か民間の追跡者だけ。統合した行は元の行より下げない",
            "url / title / more_urls": "いちばん強い出典、その見出し（原文の言語のまま）、ほかの出典",
            "note / checked": "日本語の短い補足（自分の言葉。記事の文を写さない）、出典を開いて確かめた日（台帳）",
            "origin": "ledger＝手で集めて確かめた台帳／auto＝報道一覧から言語モデルで読み取り原文と照合したもの。台帳と同じ通過は台帳の行に統合される",
            "jso_before / jso_after": "同じ艦番号（と両立する国）が出た統幕の通過（jso/passages）。書式は <sighting_id>|<YYYY-MM-DD>、複数なら半角空白で区切る（例 2921|2026-10-27 2924|2026-10-27）。jso_before は通過日以前（同じ日の別の海峡の通過を含む）、jso_after は通過日（日の幅なら最後の日）より後で、どちらも 90 日以内。同じ日・同じ海峡の統幕の通過は同じ通過とみなして、この表の行を載せない（status.json の dropped_as_jso）。それぞれいちばん近い日付のものを先に、同じ日は sighting_id の小さい順、最大 5 件。無ければ空。艦番号の無い行は空。サイトは sighting_id で jso/passages を引いて海峡と向きを出す",
        },
        "merge": "同じ海峡・通過日が ±1 日（日の幅は重なりで見る。月だけの行はその月全体）・艦番号か艦種（クラス名）が重なる・国が両立する、の全部を満たす行を 1 行にまとめる。台帳の値を優先し、自動の分からは URL を more_urls に足すだけで、確度・根拠・公表元・公表日は上げない・変えない。自動どうしでは強い出典の値を優先して空欄を補う。出典・公表元・確度は合算する（自動どうしのとき）。一般名だけの艦種はクラスの重なりに数えない。台帳どうしは統合しない（台帳の中の重複は人が直す）",
        "validation": "台帳と自動の分の全行を検査する：日付、列挙値（海峡・国・種別・向き・海域・公表元・根拠・確度）、チャネルはルソン海峡だけ、艦番号は数字、units は クラス名（vessel_classes.csv）・艦種の一般名・調査船「…」のどれかに ×N と (艦番号) が付いた形だけ（表に無い「○○級＋艦種」は通して unknown_classes に数える）、units の艦番号は hulls に含まれること、隻数が艦番号の数より小さくない、確度と根拠の整合、https の出典。不正な値の行は落とし、理由を status.json の dropped に残す",
        "sources": {
            "stance": {
                "TW_MND": "台湾国防部（当事国の一方、監視する側）。通過を公表する。ただし台湾の立場からの発表で、公表する通過と書き方は台湾の判断による。robots.txt が Googlebot 以外を拒むため、このサイトは読まず報道経由で扱う",
                "TW_CGA": "台湾海巡署（当事国の一方）",
                "PH_AFP": "フィリピン軍（当事国の一方。南シナ海をめぐり中国と争う立場）",
                "PH_NAVY": "フィリピン海軍（同上）", "PH_PCG": "フィリピン沿岸警備隊（同上）", "PH_NMC": "フィリピン国家海事評議会（同上）",
                "CN_MND": "中国国防部（当事国の一方、通過する側）。演習・訓練の公表が中心で、通過そのものを公表するとは限らない",
                "CN_NAVY": "中国海軍（同上）", "CN_ETC": "東部戦区（同上、台湾海峡・東シナ海）", "CN_STC": "南部戦区（同上、南シナ海・バシー海峡）",
                "CN_CCG": "中国海警局（同上、海警船）",
                "JP_JSO": "統幕（日本政府。日本の周りの海峡の公表）。与那国－台湾では jso のデータと重ねない",
                "US_NAVY": "米海軍（第三者の当事国。自軍の行動に伴う観測の公表）", "US_INDOPACOM": "米インド太平洋軍（同上）",
                "MEDIA": "報道。組織の発表を引いているか、独自の取材かで basis を分ける",
                "OSINT": "民間の追跡者（AIS など）。AIS を切る艦は見えず、識別は推定を含む",
            },
            "rating": "暫定評価（アドミラルティ・コード）。公式（official、official_via_media）：信頼性 B・情報の確からしさ 2 を既定とする（当事国の発表で、他の情報と矛盾がなければ。当事国の立場の偏りは stance に書いた）。報道（media）：C・3。民間の追跡者（osint）：D・4。個別の行の評価ではなく、根拠の種類ごとの目安",
        },
        "confidence_rule": "高：公式の公表がある（basis が official か official_via_media）。中：公式がなく、別々の報道が 2 件以上。低：報道 1 件か、民間の追跡者だけ。自動の行は、本文の帰属の言葉（「國防部表示」「the Philippine Navy said」など）が原文にあり、その組織を示す語も原文にあるときだけ official_via_media にする",
        "automatic_collection": {
            "what": "サイトの報道一覧（約 100 源、直近 24 時間）を読み、海峡の語と船の語の両方を含む見出し・要約を候補にして、本文を取得し（robots.txt を確かめ、拒否・確認不可・ボット対策の画面ならその回は飛ばす）、Qwen3-8B（Apache-2.0、llama.cpp）で 1 件ずつ読む",
            "checks": "海峡の語、艦番号、隻数、日付が本文にあるときだけ採る。日付は原文の言葉を規則で読む（モデルの日付は使わない）。曜日だけ・今日・昨日・today・yesterday のときは記事の公開日から求め（曜日は公開日を含む直前 6 日以内のその曜日）、note に「曜日（または今日・昨日）と記事の日付から日付を求めた」と入れる。公開日が分からない記事と、曜日も日付も無い読み（noon だけ等）は載せない。国は原文にその国の語があるときだけ。クラス名は vessel_classes.csv の語が本文にあるときだけ。向きは本文の向きの語があるときだけ。公表元は帰属の言葉と組織の語が本文にあるときだけ。通過日が分からない記事、中国・ロシア以外の艦船の通過、統幕だけが公表した通過は載せない",
            "memory": "読んだ記事は auto.json に覚え、読み直さない（60 日）",
        },
        "limitations": [
            "目標の水準に対して、収集は途中。2013 年以降（少なくとも 2016 年以降）を漏れなく、という目標は達成していない。件数は公表・報道された通過の数であって、実際の通過数ではない",
            "公式の公表がなく報道だけが伝えた通過、民間の追跡者だけが伝えた通過は確度が低い。公表されない通過がある（公表の基準は各機関の判断）",
            "自動の収集は報道一覧の直近 24 時間だけを読むので、一覧に載らなかった報道と、本文を取得できなかった記事（robots.txt の拒否、ボット対策、会員限定）は拾えない",
            "言語モデルの読み取りは誤りうる。原文との照合で通るのは、挙げた語・数・日付が本文にあるものだけで、それが通過そのものを指すとは限らない（演習の説明や過去の回想に出る語を拾うことがある）。自動の分は確度を上げず、台帳に採るときは人が出典を開いて確かめる",
            "台湾国防部のサイトは読まない。報道が引いた国防部の発表を通して入る",
            "艦番号は本文にあるものだけ。艦番号の無い行は統幕との照合（jso_before／jso_after）ができない。照合は艦番号が一致するだけで、別の艦が同じ番号を使った場合（中国とロシアは国の組み合わせで絞る）や数字の読み違いの誤りがありうる",
            "向きと海域の対応（台湾海峡の N＝南シナ海→東シナ海など）は地理による決めで、本文が書いていない出発地・行先を表すものではない。書いていない向きは空欄",
            "統合の判定（同じ海峡・±1 日・艦番号かクラスの重なり）は、同じ日に同じクラスの別の群れが通った場合に誤って 1 行にまとめうる",
        ],
        "attribution": "出典は各行の url と more_urls。記事の本文は載せず、見出しと URL だけ。統幕の通過との照合は jso/passages（統合幕僚監部の報道発表資料）。言語モデル：Qwen3-8B（Apache-2.0）",
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(S.OUT))
    ap.add_argument("--ledger", default=str(S.LEDGER))
    ap.add_argument("--jso", default=str(S.JSO_PASSAGES))
    a = ap.parse_args(argv)
    status = build(Path(a.out), Path(a.ledger), Path(a.jso))
    print(json.dumps({k: status[k] for k in ("built_utc", "events", "by_origin", "merged", "dropped_count")}, ensure_ascii=False))
    for d in status["dropped"][:10]:
        print(f"::warning title=transits dropped::{json.dumps(d, ensure_ascii=False)[:300]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
