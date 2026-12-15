"""Build the public 統幕 (Japan Joint Staff Office) transit datasets.

Reads jso/source/jso.sqlite (parsed press releases, see jso/HANDOFF.md) with the
releases collected since (jso/source/updates.jsonl, added by jso/update.py) and
writes docs/data/jso/ for GitHub Pages:

  passages.csv / .json   one row per release x strait x day x direction (ship passages; every
                         paragraph's ships, see merge_rows)
  round_trips.csv        outbound + return pairs; method = stated | hull-match
  context.csv            exercises and political events used for matching
  summary.json           yearly / monthly counts for the Observatory site
  meta.json, status.json

Changes from the original build_datasets.py:
  - Context events are matched only within +-WINDOW days (the original took
    the nearest event at any distance, e.g. 5,039 days away).
  - Return passages are also inferred from matching hull numbers, flagged
    method=hull-match and kept apart from pairs the releases state. Only a
    passage heading home is a return (see hull_pairs, RANK).
  - Each passage carries the Taiwan MND daily counts for the same date, when
    that dataset covers it (around-Taiwan format only).

  python -m jso.build
"""
from __future__ import annotations

import collections
import csv
import datetime as dt
import json
import re
import sqlite3
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "jso" / "source" / "jso.sqlite"
OUT = ROOT / "docs" / "data" / "jso"
MND = ROOT / "docs" / "data" / "taiwan-mnd" / "daily.csv"
WINDOW = 14        # days before/after a passage for context matching
PAIR_MAX_DAYS = 90  # longest stay considered for a hull-number match
DUP_DAYS = 2        # passages this close are treated as one (see dedupe())
HOME = {"CN": {"東シナ海"}, "RU": {"日本海"}, "CNRU": {"東シナ海", "日本海"}}  # each navy's home side
NAMES = {'miyako': '宮古海峡', 'osumi': '大隅海峡', 'tsushima': '対馬海峡', 'tsugaru': '津軽海峡', 'soya': '宗谷海峡',
         'yonaguni_taiwan': '与那国－台湾', 'yonaguni_iriomote': '与那国－西表', 'amami_yokoate': '奄美－横当', 'tokara': 'トカラ',
         'okinawa_kume': '沖縄－久米', 'ishigaki_iriomote': '石垣－西表', 'miyako_ishigaki': '宮古－石垣',
         'izu_mikura_hachijo': '伊豆諸島', 'ogasawara': '小笠原', 'nemuro': '根室海峡', 'etorofu': '択捉・国後',
         'okinawa_iheya': '沖縄－伊平屋', 'kikai': '喜界', 'yakushima_tanegashima': '屋久－種子'}
D = dt.date.fromisoformat


def sea(name: str) -> str:
    """Basin name without the east/west qualifier, e.g. 太平洋(東) -> 太平洋."""
    return (name or "").split("(")[0].strip()


def context_matchers():
    pla = lambda a, cat, reg: a == 'CN' and cat == 'exercise' and reg in ('taiwan_strait', 'multi')
    allied = lambda a, cat, reg: a in ('JP', 'US', 'USJP', 'MULTI', 'AU', 'PH', 'KR', 'UK', 'FR', 'DE', 'IN') and cat == 'exercise'
    pol = lambda a, cat, reg: cat in ('election', 'inauguration', 'summit', 'visit', 'statement', 'policy', 'sanction',
                                      'legislation', 'incident')
    return {"pla_ex": pla, "allied_ex": allied, "pol": pol}


def nearest(day: dt.date, events, match, window=WINDOW):
    """Closest matching event within +-window days.

    offset = event day - passage day: negative = the event came before the
    passage, 0 = the passage fell inside the event, positive = event after.
    """
    best = None
    for ds, de, actor, cat, name, reg in events:
        if not match(actor, cat, reg):
            continue
        off = 0 if ds <= day <= de else ((ds - day).days if day < ds else -(day - de).days)
        if abs(off) <= window and (best is None or abs(off) < abs(best[0])):
            best = (off, name)
    return best or (None, None)


def passage_key(p: dict) -> tuple:
    """One passage row per release x strait x day x direction (destination basin, else the compass heading)."""
    return (p["release_id"], p["strait"], p["date"], sea(p["waters_to"]) or p["dir"] or "")


HULL_RX = re.compile(r"\(([0-9A-Za-z]+)\)")
POSITION_RX = re.compile(r"[^、。]{1,15}の[東西南北]{1,3}約[\d.]+km")
_strait_rx = None


def states_passage(strait: str, sentence: str | None) -> bool:
    """The sentence names the strait as the way the ships went, not only as the place they were seen
    ("対馬の東北東約40kmの海域において" is a position; "対馬海峡を南下し" is a passage)."""
    global _strait_rx
    if _strait_rx is None:
        from jso import update
        _strait_rx = {x["strait_key"]: x["_rx"] for x in update.jsoparse().STRAITS}
    rx = _strait_rx.get(strait)
    return bool(rx and rx.search(POSITION_RX.sub("", sentence or "")))


def text_order(p: dict) -> tuple:
    """Order of the passages as the releases tell them: day, then release (published first), then the sighting's place
    in the release (seq). A sentence split into its passages (jso/source/fixes.json) gets new rows with larger ids for
    its first passages, so the sighting id does not give the order (審査 #265)."""
    return (p["date"], p.get("pub_date") or "", p["release_id"], p.get("seq") or 0)


def by_order(p: dict) -> tuple:
    """Sort key of published passage rows (passages.json): day, then the row's order (text_order); rows without one
    (older files) by sighting id."""
    return (p["date"], p["order"] if p.get("order") is not None else p["sighting_id"])


def unit_set(p: dict) -> set[str]:
    return set((p["units"] or "").split(" / ")) - {""}


def group_rows(rows: list[dict]) -> tuple[list[dict], dict[int, int]]:
    """Sightings -> passage rows (merge_rows), and {sighting -> the row's sighting_id} for the ones merged or dropped.

    Sightings of one release, strait and day are split by direction (passage_key). A sighting without a direction
    (e.g. "…を航行したことを確認したのは初めてである") joins the first directed group. When there are groups of two
    directions, a sighting whose ships all appear in the other direction's group and that does not state the passage
    (states_passage: the first position report of ships that later turned back) is dropped (審査 #236-2).
    """
    days: dict[tuple, list[dict]] = {}
    for r in rows:
        days.setdefault((r["release_id"], r["strait"], r["date"]), []).append(r)
    out, alias = [], {}
    for g in days.values():
        subs: dict[str, list[dict]] = {}
        for r in g:
            k = passage_key(r)[3]
            if k:
                subs.setdefault(k, []).append(r)
        if not subs:
            subs[""] = []
        first = next(iter(subs))
        subs[first] += [r for r in g if not passage_key(r)[3]]
        drop = {}
        if len(subs) > 1:
            for k, members in subs.items():
                others = {k2: set().union(*(unit_set(x) for x in m)) for k2, m in subs.items() if k2 != k}
                for r in members:
                    if unit_set(r) and not states_passage(r["strait"], r.get("sentence")):
                        home = next((k2 for k2, us in others.items() if unit_set(r) <= us), None)
                        if home is not None:
                            drop[r["sighting_id"]] = home
        rows_by_key = {}
        for k, members in subs.items():
            kept = [r for r in members if r["sighting_id"] not in drop]
            if kept:
                rows_by_key[k] = merge_rows(sorted(kept, key=text_order))
                out.append(rows_by_key[k])
                alias.update({x["sighting_id"]: rows_by_key[k]["sighting_id"] for x in kept
                              if x["sighting_id"] != rows_by_key[k]["sighting_id"]})
        for sid, k in drop.items():
            if k in rows_by_key:
                alias[sid] = rows_by_key[k]["sighting_id"]
    for r in out:
        r.pop("sentence", None)  # seq stays for dedupe() (order inside a release); compute() drops it
    return out, alias


def merge_rows(group: list[dict]) -> dict:
    """Sightings of one passage (passage_key) as one row.

    A release can report the ships of one passage in several paragraphs (e.g. 2026/p20261202_01: 102 first,
    then "また、同日、…" 117 and 546). Every distinct ship group is kept. A stated strait beats an inferred one:
    when some sightings state the strait, only those are merged (the inferred one is usually the first sighting
    of the same ships). The first chosen sighting gives the row its id, time and position.
    """
    chosen = [g for g in group if not g["inferred"]] or group
    out = dict(chosen[0])
    groups, seen = [], set()
    for g in chosen:
        if g["units"] and g["units"] not in seen:
            seen.add(g["units"])
            groups.append(g)
    # "これら計3隻" in a stated passage that lists fewer ships: the ships of the first sightings it counts are added
    # (2023/p20231030_02: 795 was named only in the first, inferred sighting)
    listed = lambda g: sum(int(m.group(1)) if (m := re.search(r"×(\d+)$", u)) else 1 for u in (g["units"] or "").split(" / ") if u)
    need = max((g["n_units"] or 0) for g in chosen) - sum(listed(g) for g in groups)
    fill = []
    if need > 0 and len(chosen) < len(group):
        have = set().union(*(unit_set(g) for g in groups)) if groups else set()
        for g in group:
            if g in chosen or not g["units"] or unit_set(g) & have or listed(g) > need:
                continue
            fill.append(g)
            have |= unit_set(g)
            need -= listed(g)
    if len(groups) + len(fill) > 1:
        both = groups + fill
        out["units"] = " / ".join(g["units"] for g in both)
        out["hulls"] = " ".join(sorted({h for g in both for h in (g["hulls"] or "").split()})) or None
        for k in ("has_cv", "has_aor", "has_agi", "has_sub", "n_combat"):
            out[k] = sum(g[k] or 0 for g in both)
        out["n_units"] = sum(g["n_units"] or 0 for g in groups) if len(groups) > 1 else out["n_units"]
    acts = [g["activity"] for g in chosen if g["activity"]]
    out["activity"] = "、".join(dict.fromkeys(acts)) or None
    ends = [g["date_end"] for g in chosen if g["date_end"]]
    out["date_end"] = max(ends) if ends else None
    out["linked_release"] = next((g["linked_release"] for g in group if g["linked_release"]), None)
    return out


def load_passages(c: sqlite3.Cursor) -> tuple[list[dict], dict[int, int]]:
    """Passage rows (see passage_key, merge_rows) and {merged sighting -> the row's sighting_id}."""
    rows = c.execute("""
      select s.sighting_id, r.release_id, r.nation, r.pub_date, s.observed_date, s.observed_date_end, s.strait, s.strait_dir,
             s.waters_from, s.waters_to, s.strait_inferred, s.activity, s.unit_count, r.title, r.url,
             (select group_concat(class_jp || coalesce('(' || hull_no || ')', '') || case when count > 1 then '×' || count else '' end, ' / ')
                from sighting_units u where u.sighting_id = s.sighting_id),
             (select group_concat(hull_no, ' ') from sighting_units u where u.sighting_id = s.sighting_id and hull_no is not null),
             (select count(*) from sighting_units u join vessel_classes v on v.class_key = u.class_key where u.sighting_id = s.sighting_id and v.type_cat = 'CV'),
             (select count(*) from sighting_units u join vessel_classes v on v.class_key = u.class_key where u.sighting_id = s.sighting_id and v.type_cat in ('AOR','AKS')),
             (select count(*) from sighting_units u join vessel_classes v on v.class_key = u.class_key where u.sighting_id = s.sighting_id and v.type_cat in ('AGI','AGS','AGM')),
             (select count(*) from sighting_units u where u.sighting_id = s.sighting_id and u.kind = 'sub'),
             (select count(*) from sighting_units u join vessel_classes v on v.class_key = u.class_key where u.sighting_id = s.sighting_id
                and v.type_cat in ('DDG','DD','CG','CGN','FFG','FF','FFL','PGG')),
             s.same_as_release, s.sentence, s.seq
        from sightings s join releases r using (release_id)
       where r.domain = 'ship' and s.strait is not null and s.observed_date is not null
       order by s.observed_date, s.sighting_id""").fetchall()
    found = []
    for (sid, rid, nat, pub, d, de, st, sd, wf, wt, inf, act, n, title, url, units, hulls, cv, aor, agi, sub, comb, same,
         sentence, seq) in rows:
        p = dict(sighting_id=sid, release_id=rid, nation=nat, pub_date=pub, date=d, date_end=de or None,
                 strait=st, strait_jp=NAMES.get(st, st), dir=sd or None, waters_from=wf or None, waters_to=wt or None,
                 inferred=int(inf or 0), activity=act or None, n_units=n, units=units or None,
                 hulls=" ".join(sorted(set((hulls or "").split()))) or None,
                 has_cv=cv, has_aor=aor, has_agi=agi, has_sub=sub, n_combat=comb, linked_release=same or None,
                 title=title, url=url, sentence=sentence, seq=seq)
        found.append(p)
    return group_rows(found)


def hulls_match(a: str | None, b: str | None) -> bool:
    """At least half of the smaller hull set is shared (the hull_pairs rule)."""
    ha, hb = set((a or "").split()), set((b or "").split())
    shared = ha & hb
    return bool(shared) and len(shared) * 2 >= min(len(ha), len(hb))


def same_way(a: dict, b: dict) -> bool:
    """Same direction: the same destination basin when both name one, else the same compass heading."""
    if a["waters_to"] and b["waters_to"]:
        return sea(a["waters_to"]) == sea(b["waters_to"])
    return a["dir"] == b["dir"]


def same_navy(a: str, b: str) -> bool:
    """CN and RU never match (hull numbers overlap, e.g. 548); a joint CNRU release matches either."""
    return a == b or "CNRU" in (a, b)


def dedupe(passages: list[dict]) -> tuple[list[dict], dict[int, int], dict[str, int]]:
    """Drop passages counted twice (2部 検品 A1, A2).

    A1  An inferred strait is usually the first sighting, not the passage: drop it
        when the same release states a passage within +-DUP_DAYS days.
    A2  A later release repeating an earlier passage: same hulls, strait and
        direction (same_way) within +-DUP_DAYS days -> keep the earliest release's row; not when the ships
        went through the other way in between (back_between).
        A joint CN-RU release repeating a CN or RU release counts (same_navy).
    Returns the kept rows, {dropped sighting -> kept sighting} for A2 (the same
    passage, so round trips stated on the repeat still apply) and counts.
    """
    stated_days = collections.defaultdict(list)
    for p in passages:
        if not p["inferred"]:
            stated_days[p["release_id"]].append(D(p["date"]))
    kept = [p for p in passages if not (p["inferred"] and any(
        abs((D(p["date"]) - d).days) <= DUP_DAYS for d in stated_days[p["release_id"]]))]
    a1 = len(passages) - len(kept)
    kept.sort(key=lambda p: (p["pub_date"] or "", p["release_id"], p["date"]))
    out, alias = [], {}

    def back_between(q: dict, p: dict) -> bool:
        """The ships went through the strait the other way after q and before p's day: p is a new passage, not a repeat
        (2024-01: 011 南西進 and back 北東進 on 1/22 (2024/p20240123_03), 南西進 again on 1/24 (2024/p20240125_02))."""
        if p["date"] <= q["date"]:
            return False
        after_q = lambda r: r["date"] > q["date"] or (r["release_id"] == q["release_id"] and r["date"] == q["date"]
                                                      and r.get("seq", 0) > q.get("seq", 0))
        return any(r["strait"] == p["strait"] and not same_way(r, p) and r["date"] < p["date"] and after_q(r) and r["hulls"]
                   and same_navy(r["nation"], p["nation"]) and hulls_match(r["hulls"], p["hulls"]) for r in kept)
    for p in kept:
        twin = next((q for q in out if p["hulls"] and q["release_id"] != p["release_id"] and same_navy(q["nation"], p["nation"])
                     and q["strait"] == p["strait"] and same_way(q, p)
                     and abs((D(q["date"]) - D(p["date"])).days) <= DUP_DAYS and hulls_match(q["hulls"], p["hulls"])
                     and not back_between(q, p)), None)
        if twin:
            alias[p["sighting_id"]] = twin["sighting_id"]
        else:
            out.append(p)
    out.sort(key=text_order)
    return out, alias, {"inferred_near_stated": a1, "repeated_in_later_release": len(alias)}


def direction(nation: str, out_waters_to: str | None, out_waters_from: str | None = None) -> str:
    """進出→帰投 when the outbound leg leaves home waters; 帰投→再進出 when it heads home (2部 検品 A3).

    不明 when the outbound leg names no destination, or leaves and enters the
    same basin (e.g. 東シナ海→東シナ海): the heading cannot be told (1部 審査).
    """
    if not sea(out_waters_to) or (out_waters_from and sea(out_waters_from) == sea(out_waters_to)):
        return "不明"
    return "帰投→再進出" if sea(out_waters_to) in HOME.get(nation, set()) else "進出→帰投"


def pair_direction(nation: str, out_from: str | None, out_to: str | None, in_from: str | None, in_to: str | None) -> str:
    """direction() of a stated pair, with two cases a "同一である" link names that are not a stay:
    継続 when the linked passage heads further from home after an outbound one (対馬南下 → 与那国南下), and
    帰投途中 when both head home (与那国 太平洋→東シナ海 → 対馬 東シナ海→日本海). A homeward passage followed by
    an outbound one is 帰投→再進出."""
    lo = leg(dict(nation=nation, waters_from=out_from, waters_to=out_to))
    li = leg(dict(nation=nation, waters_from=in_from, waters_to=in_to))
    if lo == -1:
        return "帰投→再進出" if li == 1 else "帰投途中"
    if li == 1:
        return "継続"
    return direction(nation, out_to, out_from)


def pair_note(p: dict, rows: dict[int, set]) -> str | None:
    """艦番号不一致: the rows of both sides (after merging the paragraphs, resolve_pairs) name hull numbers and none is
    shared — the "同一である" link was resolved to another group's sighting (e.g. 1713 547 -> 1722 103). Kept, but no stay.
    rows: {sighting_id of a passage row: its hull numbers}."""
    ro, ri = rows.get(p["out_sighting"]), rows.get(p["in_sighting"])
    return "艦番号不一致" if ro and ri and not (ro & ri) else None


def is_stay(p: dict) -> bool:
    """A pair measures a stay only when it left home waters first and the return is a strait passage.

    Stated returns without a strait (e.g. carrier flight operations the next day)
    stay in round_trips.csv but are not stays (1部 審査).
    """
    return p["direction"] == "進出→帰投" and bool(p["in_strait"]) and not p.get("pair_note")


def stated_pairs(c: sqlite3.Cursor) -> list[dict]:
    out = []
    for (o_sid, i_sid, od, ost, idt, ist, days, nat, units, aor, cv, orel, irel, url, oto, ofrom, ifrom, ito, oh,
         ih, odom, idom) in c.execute("""
        select o.sighting_id, i.sighting_id, o.observed_date, o.strait, i.observed_date, i.strait, p.days_away, r.nation,
               (select group_concat(class_jp || coalesce('(' || hull_no || ')', ''), ' / ') from sighting_units u where u.sighting_id = o.sighting_id),
               (select count(*) from sighting_units u join vessel_classes v on v.class_key = u.class_key where u.sighting_id = o.sighting_id and v.type_cat in ('AOR','AKS')),
               (select count(*) from sighting_units u join vessel_classes v on v.class_key = u.class_key where u.sighting_id = o.sighting_id and v.type_cat = 'CV'),
               o.release_id, i.release_id, r.url, o.waters_to, o.waters_from, i.waters_from, i.waters_to,
               (select group_concat(hull_no, ' ') from sighting_units u where u.sighting_id = o.sighting_id and hull_no is not null),
               (select group_concat(hull_no, ' ') from sighting_units u where u.sighting_id = i.sighting_id and hull_no is not null),
               (select domain from releases x where x.release_id = o.release_id), r.domain
          from transit_pairs p join sightings o on o.sighting_id = p.out_sighting_id
          join sightings i on i.sighting_id = p.in_sighting_id join releases r on r.release_id = i.release_id
         where p.days_away between 0 and 200 order by 3"""):
        out.append(dict(method="stated", out_sighting=o_sid, in_sighting=i_sid, out_date=od, out_strait=ost,
                        out_strait_jp=NAMES.get(ost, ost), in_date=idt, in_strait=ist, in_strait_jp=NAMES.get(ist, ist),
                        days_away=days, direction=pair_direction(nat, ofrom, oto, ifrom, ito), nation=nat, units=units,
                        with_aor=int(bool(aor)),
                        has_cv=int(bool(cv)), out_release=orel, in_release=irel, in_url=url,
                        shared_hulls=" ".join(sorted(set((oh or "").split()) & set((ih or "").split()))) or None,
                        _out_hulls=set((oh or "").split()) or None, _in_hulls=set((ih or "").split()) or None,
                        _air="ship" not in (odom, idom) or odom != idom))
        out[-1]["pair_note"] = None  # set on the merged rows in compute()
    return out


# Basins by distance from each navy's home side (HOME): a passage to a lower rank heads home.
RANK = {"CN": {"東シナ海": 0, "日本海": 1, "太平洋": 1, "オホーツク海": 2},
        "RU": {"日本海": 0, "オホーツク海": 1, "東シナ海": 1, "太平洋": 2},
        "CNRU": {"東シナ海": 0, "日本海": 0, "太平洋": 1, "オホーツク海": 1}}


def leg(p: dict) -> int:
    """+1 heads away from home, -1 heads home, 0 neither (same rank, or a basin without a rank)."""
    r = RANK.get(p["nation"], {})
    a, b = r.get(sea(p["waters_from"])), r.get(sea(p["waters_to"]))
    if a is None or b is None or a == b:
        return 0
    return 1 if b > a else -1


def hull_pairs(passages: list[dict], stated: list[dict], alias: dict[int, int] | None = None) -> list[dict]:
    """Infer return passages from hull numbers.

    Only an outbound passage A (leg +1, see RANK) gets a return, and only a passage heading home is one: the
    first later passage B of the same nation's ships (at least half of the smaller hull set) that heads home
    (leg -1) and reaches the basin A left or one nearer home. Passages between them that go further out or
    come part of the way back are the same deployment (対馬南下 → 与那国南下 → 与那国北上 → 対馬北上 gives
    対馬-対馬 and 与那国-与那国). A new departure from A's side or nearer home ends the search without a pair (the
    return was not reported). No pair is inferred where one is already stated for either side (a stated 継続
    link, see pair_direction(), is not a pair). alias maps rows dropped or merged (dedupe(), load_passages())
    to the kept row, so a pair stated on them also blocks it.
    """
    alias = alias or {}
    used: dict[int, set | None] = {}  # row -> the ships its stated pairs cover (None: every ship on the row)
    row_hulls = {p["sighting_id"]: set((p["hulls"] or "").split()) for p in passages}
    pair_rows: set[tuple] = set()  # (out row, in row) of the stated pairs: never inferred again
    for p in stated:
        if p.get("direction") in ("継続", "帰投途中") or p.get("_air"):
            continue  # not a round trip / a link to an aircraft sighting
        ko, ki = alias.get(p["out_sighting"], p["out_sighting"]), alias.get(p["in_sighting"], p["in_sighting"])
        if "shared_hulls" not in p:
            cover = None
        else:
            # the ships common to the rows the two sightings were merged into (審査 #236 再)
            ro, ri = row_hulls.get(ko), row_hulls.get(ki)
            cover = (ro & ri) if ro and ri else set()
            if not cover:
                # nothing in common: two sentences naming other ships is a link of other ships (blocks nothing, 2023-06
                # 547 -> 103); a side without hull numbers or without a row blocks the whole row
                cover = set() if p.get("_out_hulls") and p.get("_in_hulls") and ro and ri else None
        pair_rows.add((ko, ki))
        for k in (ko, ki):
            used[k] = None if cover is None or used.get(k, set()) is None else used.get(k, set()) | cover

    def blocked(sid: int, ships: set) -> bool:
        """A stated pair covers at least half of these ships on that row (審査 #236-1)."""
        if sid not in used:
            return False
        cover = used[sid]
        return cover is None or len(ships & cover) * 2 >= len(ships)
    hs = lambda p: set((p["hulls"] or "").split())
    rank = lambda p, k: RANK.get(p["nation"], {}).get(sea(p[k]))
    ordered = sorted((p for p in passages if p["hulls"] and p["waters_from"] and p["waters_to"]), key=by_order)
    out, taken = [], set()
    for i, a in enumerate(ordered):
        if a["sighting_id"] in taken or leg(a) != 1 or blocked(a["sighting_id"], hs(a)):
            continue
        ha, origin = hs(a), rank(a, "waters_from")
        for b in ordered[i + 1:]:
            days = (D(b["date"]) - D(a["date"])).days
            if days > PAIR_MAX_DAYS:
                break
            hb = hs(b)
            shared = ha & hb
            if b["nation"] != a["nation"] or not shared or len(shared) * 2 < min(len(ha), len(hb)):
                continue
            if days < 1 and b["release_id"] != a["release_id"]:
                continue  # same-day sightings of the same group (another strait or report); within one release the
                # later passage of the text can be the return (2021/p20210405_01: 宮古 南下, 同日 北上)
            if leg(b) == 1 and rank(b, "waters_from") <= origin:
                break  # out again from home side: the return was not reported
            if leg(b) != -1 or rank(b, "waters_to") > origin:
                continue  # further out, sideways, or part of the way back
            if (a["sighting_id"], b["sighting_id"]) in pair_rows:
                break
            if not blocked(b["sighting_id"], shared) and b["sighting_id"] not in taken:
                taken |= {a["sighting_id"], b["sighting_id"]}
                out.append(dict(method="hull-match", out_sighting=a["sighting_id"], in_sighting=b["sighting_id"],
                                out_date=a["date"], out_strait=a["strait"], out_strait_jp=a["strait_jp"], in_date=b["date"],
                                in_strait=b["strait"], in_strait_jp=b["strait_jp"], days_away=days,
                                direction=direction(a["nation"], a["waters_to"], a["waters_from"]), nation=a["nation"],
                                units=a["units"], with_aor=int(bool(a["has_aor"])), has_cv=int(bool(a["has_cv"])),
                                out_release=a["release_id"], in_release=b["release_id"], in_url=b["url"],
                                shared_hulls=" ".join(sorted(shared)), pair_note=None))
            break
    return out


def ship_pairs(stated: list[dict]) -> list[dict]:
    """Stated pairs between ship sightings. A "同一である" resolved to an aircraft release (e.g. a ship's return linked
    to a WZ-7 drone sighting of the same day) is no round trip of ships and is left out (審査 #236 再)."""
    return [p for p in stated if not p.get("_air")]


def resolve_pairs(pairs: list[dict], alias: dict[int, int]) -> list[dict]:
    """Pairs whose sightings were merged or dropped (load_passages, dedupe) point at the rows kept for them."""
    return [dict(p, out_sighting=alias.get(p["out_sighting"], p["out_sighting"]),
                 in_sighting=alias.get(p["in_sighting"], p["in_sighting"])) for p in pairs]


def mnd_daily() -> dict[str, dict]:
    if not MND.exists():
        return {}
    with open(MND, encoding="utf-8") as f:
        return {r["report_date"]: r for r in csv.DictReader(f) if r.get("format") == "around-taiwan"}


def main() -> int:
    # the base database plus the releases collected since (jso/source/updates.jsonl, see jso/update.py)
    from jso import update
    with tempfile.TemporaryDirectory() as d:
        con = sqlite3.connect(update.working_db(Path(d) / "jso.sqlite"))
        try:
            return build(con)
        finally:
            con.close()


def compute(c: sqlite3.Cursor) -> tuple[list[dict], dict, list[dict]]:
    """(passage rows with their context and stay, counts and parts for status.json, round trips)."""
    events = [(D(a), D(b or a), actor, cat, name, reg) for a, b, actor, cat, name, reg in
              c.execute("select date_start, date_end, actor, category, name, region from context_events")]
    raw, merged = load_passages(c)
    passages, alias, removed = dedupe(raw)
    for i, p in enumerate(sorted(passages, key=text_order)):
        p["order"] = i  # the published order (by_order); seq is internal
    for p in raw:
        p.pop("seq", None)
    for s_, t in merged.items():  # merged paragraphs point at the row kept for theirs
        alias[s_] = alias.get(t, t)
    stated_all = stated_pairs(c)
    stated = ship_pairs(stated_all)
    inferred = hull_pairs(passages, stated, alias)
    resolved = resolve_pairs(stated, alias)
    rows = {p["sighting_id"]: set((p["hulls"] or "").split()) for p in passages}
    for p in resolved:  # on the merged rows, not on the sentences (審査 #236 4回目)
        p["pair_note"] = pair_note(p, rows)
    pairs = sorted(resolved + inferred, key=lambda p: (p["out_date"], p["method"]))
    stay = {}
    for p in pairs:  # see is_stay()
        if is_stay(p):
            stay[alias.get(p["in_sighting"], p["in_sighting"])] = (p["days_away"], p["method"])
    mnd = mnd_daily()
    for p in passages:
        day = D(p["date"])
        for key, match in context_matchers().items():
            p[key + "_offset"], p[key + "_name"] = nearest(day, events, match)
        p["days_away"], p["pair_method"] = stay.get(p["sighting_id"], (None, None))
        m = mnd.get(p["date"])
        p["mnd_aircraft"] = int(m["aircraft"]) if m and m["aircraft"] else None
        p["mnd_plan_vessels"] = int(m["plan_vessels"]) if m and m["plan_vessels"] else None
    return passages, {"raw": raw, "removed": removed, "stated": stated, "stated_all": stated_all,
                      "inferred": inferred}, pairs


def build(con: sqlite3.Connection) -> int:
    c = con.cursor()
    passages, parts, pairs = compute(c)
    raw, removed, stated, stated_all, inferred = (parts[k] for k in ("raw", "removed", "stated", "stated_all", "inferred"))

    OUT.mkdir(parents=True, exist_ok=True)
    pcols = [k for k in passages[0] if k != "order"] + ["order"]
    write_csv(OUT / "passages.csv", pcols, passages)
    (OUT / "passages.json").write_text(json.dumps({"fields": pcols, "rows": [[p[k] for k in pcols] for p in passages]},
                                                  ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    write_csv(OUT / "round_trips.csv", [k for k in pairs[0] if not k.startswith("_")], pairs)
    ctx = c.execute("select date_start, coalesce(date_end, date_start), actor, category, name, region, notes, source_url "
                    "from context_events order by date_start").fetchall()
    write_csv(OUT / "context.csv", ["date_start", "date_end", "actor", "category", "name", "region", "notes", "source_url"],
              [dict(zip(["date_start", "date_end", "actor", "category", "name", "region", "notes", "source_url"], r)) for r in ctx])

    by_year = collections.defaultdict(lambda: collections.Counter())
    by_month = collections.defaultdict(lambda: collections.Counter())
    for p in passages:
        by_year[p["nation"]][(p["date"][:4], p["strait"])] += 1
        by_month[p["nation"]][int(p["date"][5:7])] += 1
    summary = {
        "by_year_strait": {n: [{"year": y, "strait": s, "count": k} for (y, s), k in sorted(v.items())] for n, v in by_year.items()},
        "by_month": {n: [v.get(m, 0) for m in range(1, 13)] for n, v in by_month.items()},
        "stay_days": {meth: sorted(p["days_away"] for p in pairs if p["method"] == meth and is_stay(p))
                      for meth in ("stated", "hull-match")},
    }
    (OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    releases = c.execute("select count(*), min(pub_date), max(pub_date) from releases").fetchone()
    status = {
        "built_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "releases": releases[0], "first_release": releases[1], "last_release": releases[2],
        "passages": len(passages), "by_nation": dict(collections.Counter(p["nation"] for p in passages)),
        "inferred_strait": sum(p["inferred"] for p in passages),
        "inferred_strait_before_dedupe": sum(p["inferred"] for p in raw),
        "removed_duplicates": removed,
        "round_trips": {"stated": len(stated), "hull-match": len(inferred)},
        "stated_links_to_aircraft_dropped": len(stated_all) - len(stated),
        "round_trips_by_direction": dict(collections.Counter(p["direction"] for p in pairs)),
        "round_trips_return_without_strait": sum(1 for p in pairs if not p["in_strait"]),
        "stay_days": {m: len(v) for m, v in summary["stay_days"].items()},
        "context_window_days": WINDOW,
        "with_mnd_counts": sum(1 for p in passages if p["mnd_aircraft"] is not None),
    }
    (OUT / "status.json").write_text(json.dumps(status, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(status, ensure_ascii=False))
    return 0


def write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    raise SystemExit(main())
