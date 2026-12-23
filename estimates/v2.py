"""The second shape of an estimate (schema 2): one file per ship group, with its courses of action.

  {schema: 2, id, created, data_cutoff, trigger, nation, hulls, title, situation,
   coas: [{key, role: likely|dangerous|other, label, p, reasoning, check?}],
   basis: [{text, url, rating}], indicators: [{observe, means, coa?}], confidence,
   capability?, supersedes?, news?}

One coa is likely (the most likely course of action: the largest p, with a check) and one is dangerous (the most
dangerous one). p is the probability that the course of action happens in its period; the words come from BANDS (ICD 203's
seven steps), never from the writer. confidence says how strong the basis is, not how likely the action. Every coa with a
check is judged on its own by the checks of estimates/judge.py and kept in the ledger as <id>#<key>; its score is
(p - o)^2 with o = 1 for hit and 0 for miss.

The first shape (no schema field) stays valid for estimates written before V2_FROM.

From FINDING_FROM on an item is written from what was learned (the owner, 2026-12-23):
  finding: {headline, changed, how, means}   what changed against the past, what made it possible, what it means
Its courses of action are things that would show if they happened: no_transit checks and labels that say "no release" are
refused. That a course did not happen still counts, through (p - 0)^2. A group with nothing changed gets no item.

The weekly assessment (estimates/weekly/<YYYY-MM-DD>.json) covers all groups; the newest valid one is weekly.json:
  {id, created, data_cutoff, headline, points: [{nation, text, basis: [{text, url, rating}]}], watch: [{observe, means}]}
"""
from __future__ import annotations

import json
import re
from pathlib import Path

V2_FROM = "2026-12-17"   # created (JST date) from which the first shape is refused
FINDING_FROM = "2026-12-23"   # created (JST date) from which an item needs a finding
FINDING_FIELDS = ("headline", "changed", "how", "means")
ABSENCE_RX = re.compile(r"((?<!少)ない|なし|無し|ません|ず)[。．\s]*$")   # a sentence that ends in nothing happening
WEEKLY = Path(__file__).resolve().parent / "weekly"
WEEKLY_FIELDS = ("id", "created", "data_cutoff", "headline", "points", "watch")
BANDS = ((0.01, 0.05, "ほぼあり得ない"), (0.05, 0.20, "可能性は非常に低い"), (0.20, 0.45, "可能性は低い"),
         (0.45, 0.55, "五分五分"), (0.55, 0.80, "可能性が高い"), (0.80, 0.95, "可能性が非常に高い"),
         (0.95, 0.99, "ほぼ確実"))
ROLES = ("likely", "dangerous", "other")
REQUIRED = ("schema", "id", "created", "data_cutoff", "trigger", "nation", "hulls", "title", "situation", "coas", "basis",
            "indicators", "confidence")
OPTIONAL = ("capability", "supersedes", "news", "finding")
COA_FIELDS = ("key", "role", "label", "p", "reasoning", "check")
INDICATOR_FIELDS = ("observe", "means", "coa")
RATING_RX = re.compile(r"^[A-F][1-6]$")   # source reliability A-F, information credibility 1-6
KEY_RX = re.compile(r"^[a-z]$")
P_MIN, P_MAX = 0.01, 0.99
SCORED = ("hit", "miss")


def is_v2(item) -> bool:
    return isinstance(item, dict) and item.get("schema") == 2


def word(p: float) -> dict:
    """{word, lo, hi} of the band p falls in (a value on a border belongs to the band above)."""
    for lo, hi, w in BANDS:
        if p < hi:
            return {"word": w, "lo": lo, "hi": hi}
    lo, hi, w = BANDS[-1]
    return {"word": w, "lo": lo, "hi": hi}


def _text(v) -> bool:
    return isinstance(v, str) and bool(v.strip())


def validate(item: dict, straits: set[str], sites: set[str], name: str | None = None) -> list[str]:
    from estimates import judge
    err = [f"missing {k}" for k in REQUIRED if k not in item or item[k] in (None, "", [])]
    err += [f"unknown field {k}" for k in item if k not in REQUIRED + OPTIONAL]
    if item.get("schema") != 2:
        err.append("schema: 2")
    err += judge.common_errors(item, name, ("title", "situation", "capability"))
    cd = judge.created_day(item)
    if "data_cutoff" in item:
        dc = judge._date(item["data_cutoff"])
        if not dc:
            err.append("data_cutoff: the date of the newest release read, YYYY-MM-DD")
        elif cd and dc > cd:
            err.append(f"data_cutoff {dc} is after the created date {cd}")
    for x in item["basis"] if isinstance(item.get("basis"), list) else []:
        if isinstance(x, dict) and not (isinstance(x.get("rating"), str) and RATING_RX.match(x["rating"])):
            err.append("basis: every entry needs a rating, source reliability A-F and credibility 1-6 (e.g. A2)")
            break
    if "finding" in item:
        err += finding_errors(item)
    elif cd and cd.isoformat() >= FINDING_FROM:
        err.append(f"written on or after {FINDING_FROM}: needs a finding {FINDING_FIELDS} (what was learned)")
    keys = []
    cs = item.get("coas")
    if cs is not None:
        if not isinstance(cs, list) or not 2 <= len(cs) <= 4 or not all(isinstance(c, dict) for c in cs):
            err.append("coas: 2 to 4 courses of action, each an object")
        else:
            for c in cs:
                k = c.get("key")
                tag = f"coa {k!r}"
                if not (isinstance(k, str) and KEY_RX.match(k)):
                    err.append(f"{tag}: key is one lowercase letter")
                err += [f"{tag}: unknown field {f}" for f in c if f not in COA_FIELDS]
                if c.get("role") not in ROLES:
                    err.append(f"{tag}: role is one of {ROLES}")
                err += [f"{tag}: {f} is text" for f in ("label", "reasoning") if not _text(c.get(f))]
                p = c.get("p")
                if type(p) is not float or not P_MIN <= p <= P_MAX:
                    err.append(f"{tag}: p is a number with a decimal point, {P_MIN} to {P_MAX}")
                if isinstance(c.get("check"), dict):
                    err += [f"{tag}: check: {e}" for e in judge.validate_check(c["check"], straits, sites)]
                    f = judge._date(c["check"].get("from"))
                    if f and cd and f < cd:
                        err.append(f"{tag}: check: from {f} is before the created date {cd} (an estimate looks forward)")
                elif "check" in c:
                    err.append(f"{tag}: check: an object")
            keys = [c.get("key") for c in cs]
            if len(set(map(str, keys))) != len(keys):
                err.append("coas: every key once")
            for role in ("likely", "dangerous"):
                if sum(1 for c in cs if c.get("role") == role) != 1:
                    err.append(f"coas: exactly one {role}")
            likely = [c for c in cs if c.get("role") == "likely"]
            ps = [c["p"] for c in cs if type(c.get("p")) is float]
            if len(likely) == 1:
                if "check" not in likely[0]:
                    err.append("coas: the likely course of action needs a check")
                if type(likely[0].get("p")) is float and ps and likely[0]["p"] < max(ps):
                    err.append("coas: the likely course of action has the largest p")
    ind = item.get("indicators")
    if ind is not None:
        if not isinstance(ind, list) or not 2 <= len(ind) <= 4 or not all(isinstance(x, dict) for x in ind):
            err.append("indicators: 2 to 4 entries of {observe, means, coa?}")
        else:
            for x in ind:
                if not _text(x.get("observe")) or not _text(x.get("means")):
                    err.append("indicators: observe and means are text")
                if "coa" in x and x["coa"] not in keys:
                    err.append(f"indicators: coa {x['coa']!r} is not a key of coas")
                err += [f"indicators: unknown field {f}" for f in x if f not in INDICATOR_FIELDS]
    return err


def finding_errors(item: dict) -> list[str]:
    """The finding is four texts, and neither its headline nor a course of action says that nothing happens."""
    f = item["finding"]
    if not isinstance(f, dict) or set(f) != set(FINDING_FIELDS) or not all(_text(v) for v in f.values()):
        return [f"finding: an object with the texts {FINDING_FIELDS}"]
    err = []
    if ABSENCE_RX.search(f["headline"]):
        err.append("finding: the headline says what was learned, not that something does not happen")
    for c in item.get("coas") if isinstance(item.get("coas"), list) else []:
        if not isinstance(c, dict):
            continue
        if _text(c.get("label")) and ABSENCE_RX.search(c["label"]):
            err.append(f"coa {c.get('key')!r}: label: write what would show, not that nothing happens")
        if isinstance(c.get("check"), dict) and c["check"].get("type") == "no_transit":
            err.append(f"coa {c.get('key')!r}: check: no_transit is not used with a finding (write the passage and its p)")
    return err


def weekly_errors(w, name: str) -> list[str]:
    """Problems of one weekly assessment (empty when it is valid). name is the file stem, the day it was written."""
    from estimates import judge
    if not isinstance(w, dict):
        return ["not a JSON object"]
    err = [f"missing {k}" for k in WEEKLY_FIELDS if w.get(k) in (None, "", [])] + [f"unknown field {k}" for k in w if k not in WEEKLY_FIELDS]
    cd, dc = judge.created_day(w), judge._date(w.get("data_cutoff"))
    if w.get("id") != name or not judge._date(name):
        err.append(f"id {w.get('id')!r} is the file name, YYYY-MM-DD")
    if not str(w.get("created", "")).endswith("+09:00") or not cd:
        err.append("created: ISO date-time in JST, e.g. 2026-12-23T11:00:00+09:00")
    if not dc or (cd and dc > cd):
        err.append("data_cutoff: the date of the newest release read, YYYY-MM-DD, not after created")
    if not _text(w.get("headline")) or ABSENCE_RX.search(w["headline"]):
        err.append("headline: what was learned, not that something does not happen")
    pts, watch = w.get("points"), w.get("watch")
    if not isinstance(pts, list) or not 1 <= len(pts) <= 4:
        err.append("points: 1 to 4 entries")
    else:
        for p in pts:
            b = p.get("basis") if isinstance(p, dict) else None
            if (not isinstance(p, dict) or set(p) != {"nation", "text", "basis"} or p["nation"] not in judge.NATIONS or not _text(p["text"])
                    or not isinstance(b, list) or not b or not all(
                        isinstance(x, dict) and set(x) == {"text", "url", "rating"} and _text(x["text"])
                        and str(x["url"]).startswith("https://") and RATING_RX.match(str(x["rating"])) for x in b)):
                err.append("points: {nation, text, basis: [{text, url, rating}]}")
                break
    if not isinstance(watch, list) or not 1 <= len(watch) <= 4 or not all(
            isinstance(x, dict) and set(x) == {"observe", "means"} and _text(x["observe"]) and _text(x["means"]) for x in watch):
        err.append("watch: 1 to 4 entries of {observe, means}")
    return err


def load_weekly(folder: Path | None = None) -> tuple[dict | None, list[dict]]:
    """(the newest valid weekly assessment, [{file, errors}])."""
    newest, bad = None, []
    folder = folder or WEEKLY
    for p in sorted(folder.glob("*.json")) if folder.exists() else []:
        try:
            w = json.loads(p.read_text(encoding="utf-8"))
        except ValueError as e:
            bad.append({"file": p.name, "errors": [f"JSON: {e}"]})
            continue
        e = weekly_errors(w, p.stem)
        if e:
            bad.append({"file": p.name, "errors": e})
        else:
            newest = w
    return newest, bad


def coa_items(item: dict) -> list[tuple[str, dict]]:
    """(key, an item of the first shape for the checks of judge.py) for every course of action with a check. Its id,
    <id>#<key>, is its key in the ledger."""
    return [(c["key"], {"id": f"{item['id']}#{c['key']}", "created": item["created"], "trigger": item.get("trigger") or [],
                        "nation": item["nation"], "hulls": item["hulls"], "check": c["check"], "by_release": True})
            for c in item["coas"] if isinstance(c.get("check"), dict)]


def likely(item: dict) -> dict:
    return next(c for c in item["coas"] if c["role"] == "likely")


def legacy(item: dict) -> dict:
    """The fields of the first shape a reader of estimates.json expects, from the likely course of action."""
    c = likely(item)
    return {"estimate": f"{c['label'].rstrip('。')}。{c['reasoning']}", "check": c["check"],
            "activity_summary": item["situation"]}


def _mean(xs: list[float]) -> dict:
    return {"n": len(xs), "mean": round(sum(xs) / len(xs), 4) if xs else None}


def brier(scored: list[dict]) -> dict:
    """Scores of the schema 2 items: per judged course of action (hit or miss) (p - o)^2, o = 1 for hit, 0 for miss.
    Open, void and superseded ones and those without a check are left out."""
    from estimates import judge
    rows = [r for r in scored if is_v2(r)]
    state = [r["result"]["status"] for r in rows]
    done = [(r, c, 1 if c["result"]["status"] == "hit" else 0) for r in rows for c in r["coas"]
            if c.get("result") and c["result"]["status"] in SCORED]
    sq = lambda xs: [round((c["p"] - o) ** 2, 6) for _, c, o in xs]
    bands = []
    for lo, hi, w in BANDS:
        inb = [(r, c, o) for r, c, o in done if word(c["p"])["word"] == w]
        n, k = len(inb), sum(o for _, _, o in inb)
        bands.append({"word": w, "lo": lo, "hi": hi, "n": n, "happened": k, "rate": round(k / n, 3) if n else None})
    return {"items": {"open": state.count("open"), "settled": sum(1 for s in state if s in judge.SETTLED),
                      "superseded": state.count("superseded")},
            "coas": sum(len(r["coas"]) for r in rows),
            "brier": _mean(sq(done)),
            "by_role": {k: _mean(sq([x for x in done if x[1]["role"] == k])) for k in ROLES},
            "by_nation": {k: _mean(sq([x for x in done if x[0]["nation"] == k])) for k in judge.NATIONS},
            "bands": bands,
            "rule": "行動ごとの点数は (p − o)²（o は的中 1・外れ 0）。mean は判定の付いた行動の平均で、0 に近いほど良い。"
                    "判定待ち・判定不能・置き換え・判定条件の無い行動は入れない。bands は確率の言葉の帯ごとに、"
                    "判定の付いた行動の数 n と実際に起きた数 happened"}
