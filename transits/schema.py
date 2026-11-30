"""Shared vocabulary of the transits dataset (see transits/DESIGN.md)."""
from __future__ import annotations

import csv
import re
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEDGER = Path(__file__).with_name("ledger.csv")
CLASSES = ROOT / "jso" / "ref" / "vessel_classes.csv"
JSO_PASSAGES = ROOT / "docs" / "data" / "jso" / "passages.csv"
OUT = ROOT / "docs" / "data" / "transits"

LEDGER_COLUMNS = ["event_id", "date", "date_end", "date_precision", "pub_date", "nation", "force", "strait", "channel",
                  "dir", "waters_from", "waters_to", "units", "names", "n_units", "hulls", "has_cv", "has_aor",
                  "has_agi", "has_sub", "reporter", "basis", "confidence", "url", "title", "more_urls", "note",
                  "checked"]
# columns of the public events (ledger columns + origin + the links to the 統幕's passages)
EVENT_COLUMNS = LEDGER_COLUMNS + ["origin", "jso_before", "jso_after"]

PRECISIONS = ("day", "days", "month")
NATIONS = ("CN", "RU", "CNRU")
FORCES = ("navy", "coast_guard", "research", "militia", "other")
STRAITS = ("taiwan_strait", "luzon", "yonaguni_taiwan")
STRAIT_JP = {"taiwan_strait": "台湾海峡", "luzon": "ルソン海峡", "yonaguni_taiwan": "与那国－台湾"}
CHANNELS = ("bashi", "balintang", "babuyan")
DIRS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
WATERS = ("東シナ海", "南シナ海", "太平洋")
REPORTERS = ("TW_MND", "TW_CGA", "PH_AFP", "PH_NAVY", "PH_PCG", "PH_NMC", "CN_MND", "CN_NAVY", "CN_ETC", "CN_STC",
             "CN_CCG", "JP_JSO", "US_NAVY", "US_INDOPACOM", "MEDIA", "OSINT")
BASES = ("official", "official_via_media", "media", "osint")
OFFICIAL_BASES = ("official", "official_via_media")
CONFIDENCES = ("高", "中", "低")
BASIS_RANK = {b: i for i, b in enumerate(BASES)}      # lower = stronger
CONF_RANK = {"高": 3, "中": 2, "低": 1}
FLAGS = ("has_cv", "has_aor", "has_agi", "has_sub")
NATION_OK = {"CN": ("CN", "CNRU"), "RU": ("RU", "CNRU"), "CNRU": ("CN", "RU", "CNRU")}

_CLASS_CACHE: list | None = None


def classes(path: Path | None = None) -> list[dict]:
    global _CLASS_CACHE
    if path is None and _CLASS_CACHE is not None:
        return _CLASS_CACHE
    with open(path or CLASSES, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    if path is None:
        _CLASS_CACHE = rows
    return rows


def class_names(rows: list[dict] | None = None) -> set[str]:
    return {r["class_jp"] for r in (rows or classes())}


def class_tokens(r: dict) -> list[str]:
    """The words by which a class may be named in a text (NATO name, hull type, aliases, the Japanese name)."""
    out = [r["class_jp"], r["class_nato"]]
    native = (r.get("class_native") or "").strip()
    parts = [p.strip() for p in native.split("/") if p.strip()]
    if parts:
        out.append(parts[0])
        m = re.match(r"((?:Type|Project) )(\d+)([A-Z]*)", parts[0])
        for p in parts[1:]:
            if m and p.isalpha():
                out.append(m.group(1) + m.group(2) + p)
            elif m and re.fullmatch(r"\d+[A-Z]*", p):
                out.append(m.group(1) + p)
            else:
                out.append(p)
    out += [a.strip() for a in re.split(r"[;；|]", r.get("aliases") or "") if a.strip()]
    return [t for t in dict.fromkeys(out) if t and len(t) >= 2]


def token_in(text: str, token: str) -> bool:
    pat = r"(?<![A-Za-z0-9])" + r"\s*".join(re.escape(ch) for ch in token if not ch.isspace()) + r"(?![A-Za-z0-9])"
    return re.search(pat, text, re.I) is not None


def resolve_class(label: str, text: str | None = None, rows: list[dict] | None = None) -> dict | None:
    """The class row a label (as the model or an article wrote it) names. When `text` is given the class must
    also be named in the text (by any of its words)."""
    rows = rows or classes()
    for r in rows:
        if any(token_in(label, t) or label.strip().lower() == t.lower() for t in class_tokens(r)):
            if text is None or any(token_in(text, t) for t in class_tokens(r)):
                return r
    return None


def valid_date(s) -> date | None:
    if not isinstance(s, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return None
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def split_units(units: str) -> list[tuple[str, str | None]]:
    """'レンハイ級ミサイル駆逐艦(102) / 中国海警船(3301)' → [(name, hull)]"""
    out = []
    for tok in (units or "").split(" / "):
        tok = tok.strip()
        if not tok:
            continue
        m = re.fullmatch(r"(.+?)\(([0-9A-Za-z\-]+)\)", tok)
        out.append((m.group(1), m.group(2)) if m else (tok, None))
    return out


def unit_name_ok(name: str, known: set[str]) -> bool:
    return name in known or name == "中国海警船" or re.fullmatch(r"調査船「[^」]+」", name) is not None
