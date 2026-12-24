"""cyber/source/ から、画面が読む docs/data/cyber/ を作る。ネットに出ない。

    python -m cyber.build [--date YYYY-MM-DD]

graph.json（図と集団の中身）・changes.json（直近 30 日に加わったもの）・meta.json（出典・数え方・版）。
図の位置は source/layout.json。国ごとの銀河に置き、一度決めた位置は動かさず、新しい点だけを足す。
"""
from __future__ import annotations

import argparse
import collections
import datetime
import itertools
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
           "TR": "トルコ", "JP": "日本", "US": "米国", "UA": "ウクライナ", "NG": "ナイジェリア", "IL": "イスラエル", "KZ": "カザフスタン"}
# 図の銀河：中心 x, y と、環の半径。core は 2 つ以上の銀河の集団が使う道具と弱点
GALAXY = {"core": (0, 0, 0), "CN": (-300, -120, 155), "none": (305, 130, 168), "RU": (20, -285, 92), "IR": (275, -215, 100),
          "KP": (45, 275, 78), "other": (-235, 230, 100), "US": (0, 620, 70)}
STEP = 17


def galaxy(c):
    """国 → 図の銀河の名前。"""
    return c if c in ("CN", "RU", "IR", "KP", "US") else "other" if c else "none"


def _star(g, n):
    """銀河 g の n 番目の星。内側から渦の順に並ぶので、増えても前の星は動かない。"""
    cx, cy, _ = GALAXY[g]
    r, a = STEP * math.sqrt(n + .6), n * math.pi * (3 - math.sqrt(5))
    return round(cx + r * math.cos(a), 1), round(cy + r * math.sin(a), 1)


def _orbit(g, near, taken):
    """銀河 g の環の上で、near の向きに最も近い空いた所。いっぱいなら外の環へ。"""
    cx, cy, size = GALAXY[g]
    want = math.atan2(near[1] - cy, near[0] - cx)
    for lane in range(40):
        r = size + lane * 20
        count = int(2 * math.pi * r / 21)
        free = []
        for t in range(count):
            a = (t + lane % 2 / 2) / count * 2 * math.pi
            p = (round(cx + r * math.cos(a), 1), round(cy + r * math.sin(a), 1))
            if all(math.dist(p, q) > 14 for q in taken):
                free.append((abs(math.remainder(a - want, 2 * math.pi)), p))
        if free:
            return min(free)[1]
    raise ValueError("図の環に空きが無い")


def place(layout, groups, tools, cves, country, day):
    """位置の無い点を足した layout を返す（前からある点は動かさない）。1 点は [x, y, 足した日, 銀河, 順番]。

    groups は {番号: (道具, 弱点)}。集団は国ごとの銀河の星。道具と弱点は、使う集団が 1 つの銀河だけなら
    その環に、2 つ以上にまたがるなら真ん中（core）に置く。国が変わった集団は新しい銀河に置き直す。
    """
    out = dict(layout)
    users = collections.defaultdict(list)
    for g, (ts, cs) in groups.items():
        for k in (*ts, *cs):
            users[k].append(g)
    weight = lambda g: -len(groups[g][0]) - len(groups[g][1])

    def star(key, g):
        used = {v[4] for v in out.values() if v[3] == g and v[4] is not None}
        rest = [v[:2] for k, v in out.items() if k != key]
        n = next(i for i in itertools.count() if i not in used and all(math.dist(_star(g, i), q) > 12 for q in rest))
        born = out[key][2] if key in out else day
        out[key] = [*_star(g, n), born, g, n]

    for g in sorted(groups, key=lambda k: (weight(k), k)):
        home = galaxy(country.get(g, ""))
        if g not in out or out[g][3] != home:
            star(g, home)
    fresh = [k for k in (*tools, *cves) if k not in out and (k in cves or len(users[k]) > 1)]
    for k in sorted(fresh, key=lambda k: (k in cves, -len(users[k]), k)):
        homes = {out[g][3] for g in users[k]}
        if len(homes) > 1:
            star(k, "core")
        else:
            near = [sum(c) / len(users[k]) for c in zip(*(out[g][:2] for g in users[k]))]
            out[k] = [*_orbit(next(iter(homes)), near, [v[:2] for v in out.values()]), day, homes.pop(), None]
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
                                   r["note"], r.get("victim", ""), r.get("detail", "")])
    told = {(d["date"], d["url"]): d for d in src["japan"]["details"]}
    for rows in events.values():
        for e in rows:
            d = told.get((e[0], e[4])) if e[6] else None
            if d:
                e += [""] * (11 - len(e))
                e[4], e[7], e[9], e[10] = d.get("link", e[4]), d.get("by", e[7]), d.get("victim", ""), d.get("detail", "")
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
        if not c and hint in COUNTRY and gid not in extra.get("basis", {}):
            who += f"。{COUNTRY[hint]}と結びつける資料もある"
        japan = 1 if p and p["japan"] else 2 if any(e[6] for e in ev) else 0
        years = collections.Counter(int(e[0][:4]) for e in ev)
        info = {"w": who, "a": p["aims"] if p else "", "t": p["targets"] if p else "", "d": p["record"] if p else "",
                "r": p["spread"] if p else "", "s": p["start"] if p else 0, "R": g["report_years"],
                "I": sorted([y, n] for y, n in years.items()), "n": g["reports"], "c": sorted(camps[gid]), "e": ev,
                "k": int(gid in src["recent"]["searched"])}
        if official[gid]:
            info["o"] = sorted(official[gid])
        if extra.get("basis", {}).get(gid):
            info["b"] = extra["basis"][gid]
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
             "m": [[m, months[m]] for m in sorted(months)[-12:]], "kt": len(kev),
             "u": {k: list(v) for k, v in GALAXY.items()},
             "n": [[u["country"], u["name"], u["kind"], u["role"], u["by"], u["sources"], [groups[i]["name"] for i in u["groups"]],
                    [[c["date"], c["text"], c["by"], c["url"]] for c in u["claims"]]] for u in src["units"]["units"]]}
    since = (datetime.date.fromisoformat(day) - datetime.timedelta(days=WINDOW)).isoformat()
    new = lambda d: bool(d) and since < d <= day
    changes = {"since": since, "until": day,
               "groups": sorted([layout[i][2], groups[i]["name"]] for i in groups if new(layout[i][2])),
               "cves": [r for r in src["kev"]["rows"] if new(r[3])],
               "events": sorted([r["added"], groups[r["group"]]["name"], r["date"], r["country"], r["target"], r["kind"],
                                 r["url"], r["by"]] for r in src["recent"]["events"] if new(r.get("added")))}
    return graph, changes


def load_all(source=SOURCE):
    names = ("attack", "country", "kev", "profiles", "campaigns", "tool_types", "events", "recent", "extra", "units", "japan")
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
    src["units"] = {**src["units"], "units": [{**u, "groups": [g for g in u["groups"] if group(g)]} for u in src["units"]["units"]]}
    src["extra"] = {**ex, "basis": {g: v for g, v in ex.get("basis", {}).items() if group(g)}, "groups": {g: trim(v) for g, v in ex["groups"].items()},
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
        if set(r) - {"victim", "detail"} != {"group", "date", "country", "target", "kind", "url", "japan", "by", "note", "added"}:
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
    for d in src["japan"]["details"]:
        if not d.get("detail") or "victim" not in d or not https(d["url"]) or ("link" in d and (not https(d["link"]) or not d.get("by"))):
            bad.append(f"japan {d['date']} {d['url'][:40]}：説明か出典が無い")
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
    for gid, rows in src["extra"].get("basis", {}).items():
        if gid not in ids or not all(len(r) == 2 and r[0] and https(r[1]) for r in rows):
            bad.append(f"extra basis {gid}：集団か出典が無い")
    for u in src["units"]["units"]:
        links = [s[1] for s in u["sources"]] + [c["url"] for c in u["claims"]]
        if not u["by"] or not u["sources"] or not all(https(x) for x in links) or not all(c["by"] for c in u["claims"]):
            bad.append(f"units {u['name']}：誰の評価かか出典が無い")
        if u["country"] not in COUNTRY or set(u["groups"]) - set(ids):
            bad.append(f"units {u['name']}：国か集団の番号が無い")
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
    country = {g: (src["profiles"].get(g) or {}).get("country", "") for g in links}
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
