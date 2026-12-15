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
"""
from __future__ import annotations

import re

V2_FROM = "2026-12-17"   # created (JST date) from which the first shape is refused
BANDS = ((0.01, 0.05, "ほぼあり得ない"), (0.05, 0.20, "可能性は非常に低い"), (0.20, 0.45, "可能性は低い"),
         (0.45, 0.55, "五分五分"), (0.55, 0.80, "可能性が高い"), (0.80, 0.95, "可能性が非常に高い"),
         (0.95, 0.99, "ほぼ確実"))
ROLES = ("likely", "dangerous", "other")
REQUIRED = ("schema", "id", "created", "data_cutoff", "trigger", "nation", "hulls", "title", "situation", "coas", "basis",
            "indicators", "confidence")
OPTIONAL = ("capability", "supersedes", "news")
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
