"""The golden set of the exercises (exercises/quality/): the stored answers of the model, processed again by today's
rules, scored against answers checked by hand. The model is not run (a few seconds, no network, no docs/data).

    python -m exercises.quality_eval                    # scores; exit 1 when one is below baseline.json
    python -m exercises.quality_eval --write-baseline   # after a change that raises a score (or a fact that changed)
    python -m exercises.quality_eval --show region      # the rows where one item is wrong

golden.jsonl  one document per line: the stored answer (`answer`, as validate() wrote it into analyses.json) and the
              truth (`truth`); see quality/README.md for the values. No body text: the headline, url, day and labels.
pairs.jsonl   an exercise and a notice, or two notices, labelled same / different activity.

D1  per item (relevant, kind, name, countries, region, start, end, status): the share right. `relevant` over every
    scored document; the other items over the documents that are relevant in truth (an answer that is not relevant,
    or a wrong date, is wrong for that item).
D2  the board's rules (exercises/board.py: a notice joins an exercise / two notices are one group) on the pairs:
    precision and recall of "same".
"""
from __future__ import annotations

import argparse
import json
import sys
import unicodedata
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import board, extract, merge, regions

HERE = Path(__file__).with_name("quality")
ITEMS = ["relevant", "kind", "name", "countries", "region", "start", "end", "status"]
PHASE_STATUS = {"now": "ongoing", "next": "planned", "done": "completed", "unknown": "unknown"}
# The day of the notices of pairs.jsonl (NOTAM Watch's archive of 2026-12-02): "today" for an exercise without an end.
PAIRS_TODAY = date(2026, 12, 2)


def load(name, base=HERE):
    p = Path(base) / name
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def day_of(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc).date().isoformat() if ms else None


def reprocess(row):
    """The stored answer through today's rules (the parts that do not need the body): post-checks, dates, name,
    area, the event as merge builds it, and its state on the day of publication. None when not relevant."""
    ans = row.get("answer") or {}
    pub = day_of(row.get("publishedAt"))
    doc = {"url": row["url"], "title": row.get("title") or "", "source": row.get("source"), "publishedAt": row.get("publishedAt")}
    if not ans.get("relevant") or ans.get("kind") not in extract.KINDS:
        return None
    if extract.not_an_exercise(doc.get("title"), ans):
        return None
    evidence = ans.get("dateText") or ans.get("dateEvidence")
    start, end, precision = extract.period(evidence, pub, ans.get("status"))
    name = ans.get("name")
    if not name:
        name = extract.quoted_name(doc["title"])
    name = extract.plausible_name(name, (start or pub or "")[:4] or None)
    place = ans.get("place")
    region = regions.from_place(place) or regions.from_place(doc["title"]) or ans.get("region") or "other"
    countries = [extract.canonical_country(c) for c in ans.get("countries") or []]
    a = {**ans, "name": name, "region": region, "countries": list(dict.fromkeys(countries)), "start": start, "end": end,
         "dateText": evidence, "datePrecision": precision}
    e = merge.event_from({**doc, "kind": "公式" if doc["source"] in extract.OFFICIAL_COUNTRY else "報道"}, a)
    e["status"] = a.get("status") or "unknown"
    e["phase"] = merge.phase(e, date.fromisoformat(pub)) if pub else "unknown"
    return e


def _nfkc(s):
    return unicodedata.normalize("NFKC", s or "").lower().strip()


def _right(item, truth, pred):
    """Is the reprocessed `pred` (an event, or None) right for `item` of `truth`? None: not scored."""
    t = truth.get(item)
    if t == "*":
        return None
    if pred is None:
        return False
    if item == "kind":
        v = pred.get("kind")
    elif item == "status":
        v = PHASE_STATUS[pred["phase"]]
    else:
        v = pred.get(item)
    if item == "countries":
        return None if t is None else set(v or []) == set(t)
    if item == "region":
        return None if t is None else v in (t if isinstance(t, list) else [t])
    if item == "name":
        if t is None:
            return v is None
        return v is not None and _nfkc(v) in {_nfkc(x) for x in (t if isinstance(t, list) else [t])}
    if item in ("start", "end"):
        if isinstance(t, dict):
            if v is None:
                return bool(t.get("null_ok"))
            if "window" in t:
                return t["window"][0] <= v <= t["window"][1]
            return v in t.get("one_of", [])
        return v == t
    return v in (t if isinstance(t, list) else [t])


def scored(rows):
    return [r for r in rows if not r.get("disputed") and r.get("answer") is not None and isinstance(r.get("truth"), dict)]


def d1(rows):
    """{item: {"right": n, "n": n, "rate": r, "wrong": [keys]}}"""
    out = {k: {"right": 0, "n": 0, "wrong": []} for k in ITEMS}
    for r in scored(rows):
        t, pred = r["truth"], reprocess(r)
        checks = {"relevant": (pred is not None) == bool(t.get("relevant"))}
        if t.get("relevant"):
            for k in ITEMS[1:]:
                checks[k] = _right(k, t, pred)
        for k, ok in checks.items():
            if ok is None:
                continue
            out[k]["n"] += 1
            out[k]["right"] += bool(ok)
            if not ok:
                out[k]["wrong"].append(r["key"])
    for v in out.values():
        v["rate"] = round(v["right"] / v["n"], 4) if v["n"] else None
    return out


def _notice(x):
    """A notice of pairs.jsonl in the form of notam/military.json, as far as the board's rules read it."""
    return {"issuer": {"name": x.get("issuer"), "country": x.get("country")}, "category": x.get("category") or "military",
            "valid": {"start_utc": x.get("start_utc"), "end_utc": x.get("end_utc")},
            "area": {"shapes": [{"kind": "point", "points": [x["centre"]]}] if x.get("centre") else []},
            "original": {"text": x.get("text") or ""}}


def _event(a, golden_by_url):
    """The exercise of a pair as the board sees it: the golden document's answer through today's rules when the pair
    names one, else the pair's own values. None when the rules give no dated event in the area list."""
    g = golden_by_url.get(a.get("golden"))
    if g is not None and g.get("answer") is not None:
        e = reprocess(g)
        if e is None:
            return None
        r = regions.BY_ID.get(e["region"]) or regions.BY_ID["other"]
        return {**e, "lat": r[2], "lon": r[3]}
    return {"start": a.get("start"), "end": a.get("end"), "countries": a.get("countries") or [], "phase": "now",
            "lat": a["centre"][0], "lon": a["centre"][1], "region": a.get("region")}


def pair_same(p, golden_by_url) -> bool:
    a, b = p["a"], p["b"]
    if a.get("type") == "notice":
        return board.same_group(_notice(a), _notice(b))
    e = _event(a, golden_by_url)
    if e is None or e.get("lat") is None:
        return False
    return board.event_takes(e, _notice(b), PAIRS_TODAY)


def d2(pairs, rows):
    by_url = {r["url"]: r for r in rows}
    c = {"tp": 0, "fp": 0, "fn": 0, "tn": 0, "fp_ids": [], "fn_ids": []}
    for p in pairs:
        if p.get("label") not in ("same", "different"):
            continue
        said, truth = pair_same(p, by_url), p["label"] == "same"
        k = ("tp" if truth else "fp") if said else ("fn" if truth else "tn")
        c[k] += 1
        if k in ("fp", "fn"):
            c[k + "_ids"].append(p["pair_id"])
    c["precision"] = round(c["tp"] / (c["tp"] + c["fp"]), 4) if c["tp"] + c["fp"] else 1.0
    c["recall"] = round(c["tp"] / (c["tp"] + c["fn"]), 4) if c["tp"] + c["fn"] else 1.0
    return c


def scores(base=HERE):
    rows = load("golden.jsonl", base)
    return {"d1": d1(rows), "d2": d2(load("pairs.jsonl", base), rows)}


def summary(s):
    return {"d1": {k: {"right": v["right"], "n": v["n"], "rate": v["rate"]} for k, v in s["d1"].items()},
            "d2": {k: s["d2"][k] for k in ("tp", "fp", "fn", "tn", "precision", "recall")}}


def below(s, baseline):
    """The scores lower than the baseline, as lines."""
    out = []
    for k, b in baseline["d1"].items():
        now = s["d1"].get(k, {})
        if b.get("rate") is not None and (now.get("rate") is None or now["rate"] < b["rate"]):
            out.append(f"D1 {k}: {now.get('rate')} < {b['rate']} (wrong: {', '.join(now.get('wrong', [])[:12])})")
    for k in ("precision", "recall"):
        if s["d2"][k] < baseline["d2"][k]:
            out.append(f"D2 {k}: {s['d2'][k]} < {baseline['d2'][k]} (fp: {s['d2']['fp_ids']}, fn: {s['d2']['fn_ids']})")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--write-baseline", action="store_true")
    ap.add_argument("--show", help="an item of D1: print the rows where it is wrong")
    a = ap.parse_args(argv)
    s = scores()
    if a.show:
        rows = {r["key"]: r for r in load("golden.jsonl")}
        for k in s["d1"][a.show]["wrong"]:
            r, e = rows[k], reprocess(rows[k])
            got = None if e is None else (PHASE_STATUS[e["phase"]] if a.show == "status" else e.get(a.show))
            print(json.dumps({"key": k, "title": (r.get("title") or "")[:60], "got": got, "truth": r["truth"].get(a.show),
                              "dateText": (r.get("answer") or {}).get("dateText"), "place": (r.get("answer") or {}).get("place")},
                             ensure_ascii=False))
        return 0
    sm = summary(s)
    if a.write_baseline:
        (HERE / "baseline.json").write_text(json.dumps(sm, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(sm, ensure_ascii=False))
    lower = below(s, json.loads((HERE / "baseline.json").read_text(encoding="utf-8")))
    for line in lower:
        print(f"::error title=exercises golden::{line}")
    return 1 if lower else 0


if __name__ == "__main__":
    sys.exit(main())
