"""cyber/source/ から、画面が読む docs/data/cyber/ を作る。ネットに出ない。

    python -m cyber.build [--date YYYY-MM-DD]

graph.json（図と集団の中身）・changes.json（直近 30 日に加わったもの）・meta.json（出典・数え方・版）。
図の位置は source/layout.json。一度決めた位置は動かさず、新しい点だけをつながりの近くの空いた所に足す。
"""
from __future__ import annotations

import argparse
import collections
import datetime
import json
import math
import os
import re
from pathlib import Path

from cyber.update import SOURCE, dump, load, note

OUT = Path(__file__).resolve().parent.parent / "docs" / "data" / "cyber"
UNSORTED = "未分類"
PENDING = "準備中"
AIMS = "諜金壊監宣準"
WINDOW = 30
COUNTRY = {"CN": "中国", "RU": "ロシア", "IR": "イラン", "KP": "北朝鮮", "KR": "韓国", "PS": "パレスチナ", "IN": "インド",
           "PK": "パキスタン", "VN": "ベトナム", "LB": "レバノン", "RO": "ルーマニア", "BY": "ベラルーシ", "BR": "ブラジル",
           "TR": "トルコ", "US": "米国", "UA": "ウクライナ", "NG": "ナイジェリア", "IL": "イスラエル", "KZ": "カザフスタン"}
GAPS = (55, 75, 95, 120, 150)


def _spot(near, taken):
    """near の周りで、ほかの点から最も離れた所。40 以上空く輪を内側から探す。"""
    best = None
    for r in GAPS:
        ring = [(round(near[0] + r * math.cos(t * math.pi / 12)), round(near[1] + r * math.sin(t * math.pi / 12)))
                for t in range(24)]
        gap, p = max((min((math.dist(p, q) for q in taken), default=1e9), p) for p in ring)
        if gap >= 40:
            return p
        if best is None or gap > best[0]:
            best = (gap, p)
    return best[1]


def place(layout, groups, tools, cves, country, day):
    """位置の無い点を足した layout を返す（前からある点は動かさない）。groups は {番号: (道具, 弱点)}。"""
    out = dict(layout)
    taken = [v[:2] for v in out.values()]
    users = collections.defaultdict(list)
    for g, (ts, cs) in groups.items():
        for k in (*ts, *cs):
            users[k].append(g)

    def add(key, near):
        x, y = _spot(near, taken)
        out[key] = [x, y, day]
        taken.append([x, y])

    def middle(keys):
        ps = [out[k][:2] for k in keys if k in out]
        return [sum(c) / len(ps) for c in zip(*ps)] if ps else None

    for g in sorted(k for k in groups if k not in out):
        near = middle([k for k in (*groups[g][0], *groups[g][1])]) or \
            middle([k for k in groups if country.get(g) and country.get(k) == country[g]]) or [0, 0]
        add(g, near)
    for k in sorted(k for k in (*tools, *cves) if k not in out):
        if k in cves or len(users[k]) > 1:
            add(k, middle(users[k]) or [0, 0])
    return out


def assemble(src, layout, day):
    """画面のデータ（graph, changes）。src は load_all() の返り値。"""
    at, prof, extra = src["attack"], src["profiles"], src["extra"]
    kev = {r[0]: r for r in src["kev"]["rows"]}
    groups, tools = {}, dict(at["tools"])
    tools.update(extra["tools"])
    for gid, g in {**at["groups"], **extra["groups"]}.items():
        more = extra["links"].get(gid, {})
        groups[gid] = {**g, "aliases": more.get("aliases", []) + g["aliases"],
                       "tools": sorted({*g["tools"], *more.get("tools", [])}),
                       "cves": sorted({*g["cves"], *more.get("cves", [])})}
    n_tool = collections.Counter(t for g in groups.values() for t in g["tools"])
    n_cve = collections.Counter(c for g in groups.values() for c in g["cves"])
    names = sorted({src["tool_types"].get(t, UNSORTED) for t in n_tool})
    ti = {n: i for i, n in enumerate(names)}
    tool_ids = sorted(n_tool, key=lambda t: (-n_tool[t], tools[t][0].lower(), t))
    cve_ids = sorted(n_cve, key=lambda c: (-n_cve[c], c))
    si, ci = ({k: i for i, k in enumerate(v)} for v in (tool_ids, cve_ids))
    camps = collections.defaultdict(list)
    for cid, c in at["campaigns"].items():
        for gid in c["groups"]:
            camps[gid].append([c["first"], c["last"], c["name"], src["campaigns"].get(cid, "")])
    events = collections.defaultdict(list)
    for gid, rows in src["events"].items():
        events[gid] += [list(r) for r in rows]
    for r in src["recent"]["events"]:
        events[r["group"]].append([r["date"], r["country"], r["target"], r["kind"], r["url"], 99, r["japan"], r["by"],
                                   r["note"]])
    official = collections.defaultdict(list)
    for r in src["recent"]["official"]:
        official[r["group"]].append([r["date"], r["text"], r["url"]])
    G = []
    for gid in sorted(groups, key=lambda i: (groups[i]["name"].lower(), i)):
        g, p = groups[gid], prof.get(gid)
        ev = sorted(events[gid], key=lambda e: e[0], reverse=True)
        c = p["country"] if p else ""
        who = p["who"] if p else PENDING
        hint = src["country"].get(gid)
        if not c and hint in COUNTRY:
            who += f"。{COUNTRY[hint]}と結びつける資料もある"
        japan = 1 if p and p["japan"] else 2 if any(e[6] for e in ev) else 0
        years = collections.Counter(int(e[0][:4]) for e in ev)
        info = {"w": who, "a": p["aims"] if p else "", "t": p["targets"] if p else "", "d": p["record"] if p else "",
                "r": p["spread"] if p else "", "s": p["start"] if p else 0, "R": g["report_years"],
                "I": sorted([y, n] for y, n in years.items()), "n": g["reports"], "c": sorted(camps[gid]), "e": ev,
                "k": int(bool(japan) or gid in src["recent"]["searched"])}
        if official[gid]:
            info["o"] = sorted(official[gid])
        if g.get("url"):
            info["u"] = g["url"]
        if not p:
            info["p"] = 1
        G.append([g["name"], gid if gid in at["groups"] else "", c, g["aliases"][:8], sorted(si[t] for t in g["tools"]),
                  sorted(ci[x] for x in g["cves"]), japan, *layout[gid][:2], info])
    S = [[tools[t][0], t if t in at["tools"] else "", tools[t][1], ti[src["tool_types"].get(t, UNSORTED)],
          *(layout[t][:2] if n_tool[t] > 1 else [])] for t in tool_ids]
    CV = [[c, f"{kev[c][1]} {kev[c][2]}" if c in kev else "", kev[c][3] if c in kev else "",
           kev[c][4] if c in kev else 0, *layout[c][:2]] for c in cve_ids]
    months = collections.Counter(r[3][:7] for r in src["kev"]["rows"])
    graph = {"g": G, "s": S, "c": CV, "f": names, "k": src["kev"]["rows"][:40],
             "m": [[m, months[m]] for m in sorted(months)[-12:]], "kt": len(kev), "x": []}
    since = (datetime.date.fromisoformat(day) - datetime.timedelta(days=WINDOW)).isoformat()
    new = lambda d: bool(d) and since < d <= day
    changes = {"since": since, "until": day,
               "groups": sorted([layout[i][2], groups[i]["name"]] for i in groups if new(layout[i][2])),
               "cves": [r for r in src["kev"]["rows"] if new(r[3])],
               "events": sorted([r["added"], groups[r["group"]]["name"], r["date"], r["country"], r["target"], r["kind"],
                                 r["url"], r["by"]] for r in src["recent"]["events"] if new(r.get("added")))}
    return graph, changes


def load_all(source=SOURCE):
    names = ("attack", "country", "kev", "profiles", "campaigns", "tool_types", "events", "recent", "extra")
    return {n: load(n + ".json", source=source) for n in names}


def drop_retired(src):
    """MITRE が取り下げた集団（G）・道具（S）を指す手の行を外し、その番号を返す。取り下げで組み立てを止めないため。"""
    rec, ex = src["recent"], src["extra"]
    groups, tools = ({**src["attack"][k], **ex[k]} for k in ("groups", "tools"))
    lost = set()

    def live(key, known, kind):
        if isinstance(key, str) and re.fullmatch(kind + r"\d{4}", key) and key not in known:
            lost.add(key)
            return False
        return True
    group, tool = (lambda g: live(g, groups, "G")), (lambda t: live(t, tools, "S"))
    trim = lambda g: {**g, "tools": [t for t in g["tools"] if tool(t)]} if "tools" in g else g
    src["recent"] = {**rec, **{k: [r for r in rec[k] if group(r.get("group"))] for k in ("events", "official")}}
    src["events"] = {g: v for g, v in src["events"].items() if group(g)}
    src["extra"] = {**ex, "groups": {g: trim(v) for g, v in ex["groups"].items()},
                    "links": {g: trim(v) for g, v in ex["links"].items() if group(g)}}
    return sorted(lost)


def check(src):
    """手で書く表の誤り。文の一覧を返す。"""
    bad = []
    ids = {**src["attack"]["groups"], **src["extra"]["groups"]}
    https = lambda u: isinstance(u, str) and re.fullmatch(r"https://[^\s\"'<>]+", u)
    for gid, p in src["profiles"].items():
        if set(p) != {"name", "country", "start", "who", "aims", "targets", "record", "spread", "japan"}:
            bad.append(f"profiles {gid}：欄が違う")
        elif set(p["aims"]) - set(AIMS):
            bad.append(f"profiles {gid}：意図の印が違う")
        elif not p["who"]:
            bad.append(f"profiles {gid}：主体が空")
    for i, r in enumerate(src["recent"]["events"]):
        w = f"recent 事件 {i + 1}（{r.get('group')} {r.get('date')}）"
        if set(r) != {"group", "date", "country", "target", "kind", "url", "japan", "by", "note", "added"}:
            bad.append(w + "：欄が違う")
            continue
        if r["group"] not in ids:
            bad.append(w + "：集団の番号が無い")
        if not re.fullmatch(r"20\d\d(-\d\d)?", r["date"]):
            bad.append(w + "：時期の形が違う")
        if not https(r["url"]) or not r["by"]:
            bad.append(w + "：出典が無い")
        if ("日本" in r["country"]) != bool(r["japan"]):
            bad.append(w + "：日本の印と国が合わない")
    for i, r in enumerate(src["recent"]["official"]):
        if r.get("group") not in ids or not https(r.get("url")):
            bad.append(f"recent 公式 {i + 1}：集団か出典が無い")
    bad += [f"events {gid} {e[0]}：出典の形が違う" for gid, rows in src["events"].items() for e in rows if e[4] and not https(e[4])]
    for gid, g in src["extra"]["groups"].items():
        if gid not in src["profiles"] or not https(g.get("url")):
            bad.append(f"extra {gid}：説明か出典が無い")
    for gid, m in src["extra"]["links"].items():
        if gid not in ids:
            bad.append(f"extra links {gid}：集団の番号が無い")
    known = {**src["attack"]["tools"], **src["extra"]["tools"]}
    for gid, g in [*src["extra"]["groups"].items(), *src["extra"]["links"].items()]:
        bad += [f"extra {gid}：道具 {t} が無い" for t in g.get("tools", []) if t not in known]
    return bad


def build(source=SOURCE, out=OUT, day=None):
    day = day or datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    src = load_all(source)
    retired = drop_retired(src)
    bad = check(src)
    if bad:
        raise SystemExit("表の誤り：" + " / ".join(bad[:20]))
    old = load("layout.json", {}, source)
    links = {}
    for gid, g in {**src["attack"]["groups"], **src["extra"]["groups"]}.items():
        more = src["extra"]["links"].get(gid, {})
        links[gid] = (sorted({*g["tools"], *more.get("tools", [])}), sorted({*g["cves"], *more.get("cves", [])}))
    tools = {t for ts, _ in links.values() for t in ts}
    cves = {c for _, cs in links.values() for c in cs}
    country = {g: (src["profiles"].get(g) or {}).get("country") or src["country"].get(g, "") for g in links}
    layout = place(old, links, tools, cves, country, day)
    if layout != old:
        dump("layout.json", layout, source)
    graph, changes = assemble(src, layout, day)
    meta = load("about.json", source=source)
    meta.update(updated=day, checked=load("checked.json", {}, source), attack_version=src["attack"]["version"], kev_version=src["kev"]["version"],
                counts={"groups": len(graph["g"]), "tools": len(graph["s"]), "cves": len(graph["c"]), "kev": graph["kt"]})
    Path(out).mkdir(parents=True, exist_ok=True)
    for name, v in (("graph", graph), ("changes", changes), ("meta", meta)):
        p = Path(out) / (name + ".json")
        p.with_suffix(".tmp").write_text(json.dumps(v, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        os.replace(p.with_suffix(".tmp"), p)
    todo = {"説明": [g["name"] for i, g in src["attack"]["groups"].items() if i not in src["profiles"]],
            "道具の種類": [src["attack"]["tools"][t][0] for t in src["attack"]["tools"] if t not in src["tool_types"]],
            "作戦の一言": [c["name"] for i, c in src["attack"]["campaigns"].items() if i not in src["campaigns"]],
            "ATT&CK の番号（取り下げ）": retired}
    return meta["counts"], {k: v for k, v in todo.items() if v}


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--date")
    counts, todo = build(day=a.parse_args().date)
    note("notice", "build", json.dumps(counts, ensure_ascii=False))
    for k, v in todo.items():
        note("warning", "未記入", f"{k}が無い {len(v)} 件：{'、'.join(v[:15])}")


if __name__ == "__main__":
    main()
