"""Cyber-Watch の取り込み。配布元の表を取り、画面に要る欄だけを cyber/source/ に残す。

    python -m cyber.update kev      CISA の「悪用が確認された弱点」の一覧（毎回）
    python -m cyber.update attack   MITRE ATT&CK と MISP galaxy（ATT&CK の版が変わった時だけ）

道具の説明文・使い方・通信先は残さない（名前と、ウイルスか道具かの別だけ）。
取れない・形が違う・行が今の 8 割未満に減った時は、今の写しを変えずに失敗で終わる。
標準ライブラリだけで動く。
"""
from __future__ import annotations

import collections
import datetime
import http.client
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

from collectors import polite

SOURCE = Path(__file__).resolve().parent / "source"
RAW = "https://raw.githubusercontent.com/"
KEV_URL = RAW + "cisagov/kev-data/HEAD/known_exploited_vulnerabilities.json"
INDEX_URL = RAW + "mitre-attack/attack-stix-data/HEAD/index.json"
ATTACK_URL = RAW + "mitre-attack/attack-stix-data/HEAD/enterprise-attack/enterprise-attack-{}.json"
MISP_URL = RAW + "MISP/misp-galaxy/HEAD/clusters/threat-actor.json"
UA = "observatory-data/1"
KEEP = 0.8
CVE = re.compile(r"CVE-\d{4}-\d{4,}")
DAY = re.compile(r"\d{4}-\d\d-\d\d")


class Broken(Exception):
    """配布元の中身が使えない。今の写しを残す。"""


def fetch(url, limit=200_000_000):
    polite.require_allowed(url, UA)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as r:
        body = r.read(limit + 1)
    if len(body) > limit:
        raise Broken("大きすぎる: " + url)
    try:
        return json.loads(body)
    except ValueError as e:
        raise Broken("JSON として読めない: " + url) from e


def clean(s):
    """配布元の文字列：制御文字を消し、空白をまとめる。"""
    return " ".join(re.sub(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069]", " ", str(s or "")).split())


def load(name, default=None, source=SOURCE):
    p = Path(source) / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def dump(name, value, source=SOURCE):
    """1 件 1 行で書く（差分を読めるように）。"""
    j = lambda v: json.dumps(v, ensure_ascii=False, separators=(",", ":"))

    def block(v):
        if isinstance(v, dict) and v:
            return "{\n" + ",\n".join(j(k) + ":" + j(x) for k, x in v.items()) + "\n}"
        if isinstance(v, list) and v:
            return "[\n" + ",\n".join(j(x) for x in v) + "\n]"
        return j(v)

    if isinstance(value, dict) and any(isinstance(v, (dict, list)) and len(v) > 20 for v in value.values()):
        text = "{\n" + ",\n".join(j(k) + ":" + block(v) for k, v in value.items()) + "\n}"
    else:
        text = block(value)
    p = Path(source) / name
    tmp = p.with_suffix(".tmp")
    tmp.write_text(text + "\n", encoding="utf-8")
    os.replace(tmp, p)


def day_ok(s):
    try:
        return bool(DAY.fullmatch(s)) and bool(datetime.date.fromisoformat(s))
    except (TypeError, ValueError):
        return False


def order(version):
    """版の番号を比べられる形に。読めなければ Broken。"""
    if not re.fullmatch(r"\d+(\.\d+)*", version or ""):
        raise Broken(f"版の形が違う: {version!r}")
    return [int(n) for n in version.split(".")]


def checked(name, source, day=None):
    """源ごとの、最後に読めた日（画面に出す）。"""
    day = day or datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    dump("checked.json", {**load("checked.json", {}, source), name: day}, source)


def keep_size(what, new, old):
    if old and new < old * KEEP:
        raise Broken(f"{what}が {old} から {new} に減った")


# ------------------------------------------------------------------ KEV
def parse_kev(doc, old=None):
    """{version, rows: [[CVE, 会社, 製品, 加わった日, 身代金型での使用], …]}（新しい順）"""
    rows = {}
    try:
        version, items = clean(doc["catalogVersion"]), doc["vulnerabilities"]
        for v in items:
            cve, day = v["cveID"], v["dateAdded"]
            if not CVE.fullmatch(cve) or not day_ok(day):
                raise Broken(f"番号か日付の形が違う: {cve!r} {day!r}")
            rows[cve] = [cve, clean(v["vendorProject"]), clean(v["product"]), day,
                         int(v.get("knownRansomwareCampaignUse") == "Known")]
    except (KeyError, TypeError, AttributeError) as e:
        raise Broken(f"弱点の一覧の形が変わった: {e!r}") from e
    if old and order(version) < order(old["version"]):
        raise Broken(f"弱点の一覧が古い版に戻った（{old['version']} → {version}）")
    keep_size("弱点", len(rows), len(old["rows"]) if old else 0)
    keep_size("身代金型で使われた弱点", sum(r[4] for r in rows.values()), sum(r[4] for r in old["rows"]) if old else 0)
    if not rows:
        raise Broken("弱点の一覧が空")
    return {"version": version, "rows": sorted(rows.values(), key=lambda r: (r[3], r[0]), reverse=True)}


# ------------------------------------------------------------------ ATT&CK
def _live(x):
    return not x.get("revoked") and not x.get("x_mitre_deprecated")


def _mitre_id(x):
    return next((r.get("external_id", "") for r in x.get("external_references", [])
                 if r.get("source_name") == "mitre-attack"), "")


def _cites(text):
    return re.findall(r"\(Citation: ([^)]*)\)", text or "")


def sizes(a):
    """中身だけ欠けた配布に気づくための数。"""
    g = a["groups"].values()
    return {"集団": len(a["groups"]), "道具": len(a["tools"]), "作戦": len(a["campaigns"]),
            "集団と道具のつながり": sum(len(x["tools"]) for x in g), "集団と弱点のつながり": sum(len(x["cves"]) for x in g),
            "報告": sum(x["reports"] for x in g), "別名": sum(len(x["aliases"]) for x in g)}


def parse_attack(doc, version, old=None):
    """集団・道具・作戦のつながりだけを抜き出す。鍵は MITRE の番号。"""
    try:
        objs = [x for x in doc["objects"] if _live(x)]
    except (KeyError, TypeError, AttributeError) as e:
        raise Broken(f"ATT&CK の形が変わった: {e!r}") from e
    refs = {}
    for x in objs:
        for r in x.get("external_references", []):
            if r.get("source_name") and r.get("description"):
                refs[r["source_name"]] = r["description"]
    kind = lambda t: {x["id"]: x for x in objs if x["type"] in t and x.get("name") and _mitre_id(x)}
    groups, soft, camps = kind(("intrusion-set",)), kind(("malware", "tool")), kind(("campaign",))
    rels = [x for x in objs if x["type"] == "relationship"]
    owner = collections.defaultdict(list)
    for r in rels:
        if r["relationship_type"] == "attributed-to" and r["source_ref"] in camps and r["target_ref"] in groups:
            owner[r["source_ref"]].append(r["target_ref"])
    tools, cves, cited = (collections.defaultdict(set) for _ in range(3))
    for g, x in groups.items():
        cves[g] |= set(CVE.findall(x.get("description", "")))
        cited[g] |= set(_cites(x.get("description")))
    for r in rels:
        src, text = r["source_ref"], r.get("description", "")
        for g in ([src] if src in groups else owner.get(src, ())):
            if r["relationship_type"] == "uses" and r["target_ref"] in soft:
                tools[g].add(r["target_ref"])
            cves[g] |= set(CVE.findall(text))
        if src in groups:
            cited[src] |= set(_cites(text))

    def year(name):
        m = re.search(r"\([^()]*?((?:19|20)\d\d)", refs.get(name, ""))
        return int(m[1]) if m else None

    out = {"version": version, "groups": {}, "tools": {}, "campaigns": {}}
    for g, x in sorted(groups.items(), key=lambda t: _mitre_id(t[1])):
        years = collections.Counter(y for y in map(year, cited[g]) if y and y >= 2000)
        name = clean(x["name"])
        out["groups"][_mitre_id(x)] = {
            "name": name, "aliases": [a for a in map(clean, x.get("aliases", [])) if a and a != name],
            "tools": sorted(_mitre_id(soft[s]) for s in tools[g]), "cves": sorted(cves[g]),
            "reports": len(cited[g]), "report_years": sorted(years.items())}
    used = {s for v in tools.values() for s in v}
    for s in sorted(used, key=lambda s: _mitre_id(soft[s])):
        out["tools"][_mitre_id(soft[s])] = [clean(soft[s]["name"]), int(soft[s]["type"] == "malware")]
    for c, x in sorted(camps.items(), key=lambda t: _mitre_id(t[1])):
        if owner[c]:
            out["campaigns"][_mitre_id(x)] = {
                "name": clean(x["name"]), "first": x.get("first_seen", "")[:7], "last": x.get("last_seen", "")[:7],
                "groups": sorted(_mitre_id(groups[g]) for g in owner[c])}
    if not out["groups"] or not out["tools"]:
        raise Broken("集団か道具が 1 件も無い")
    before = sizes(old) if old else {}
    for label, n in sizes(out).items():
        keep_size(label, n, before.get(label, 0))
    return out


def norm(s):
    return re.sub(r"\W", "", s.lower())


def parse_misp(doc, attack):
    """{集団の番号: 国}。別名の一致の 8 割以上が同じ国の時だけ。"""
    try:
        by_name = collections.defaultdict(set)
        for x in doc["values"]:
            meta = x.get("meta") or {}
            if re.fullmatch(r"[A-Z]{2}", meta.get("country") or ""):
                for n in [x["value"], *meta.get("synonyms", [])]:
                    by_name[norm(n)].add(meta["country"])
    except (KeyError, TypeError, AttributeError) as e:
        raise Broken(f"MISP の形が変わった: {e!r}") from e
    out = {}
    for gid, g in attack["groups"].items():
        c = collections.Counter(x for n in [g["name"], g["name"], *g["aliases"]] for x in by_name.get(norm(n), ()))
        if c and c.most_common(1)[0][1] >= .8 * sum(c.values()):
            out[gid] = c.most_common(1)[0][0]
    if not out:
        raise Broken("国の一致が 1 件も無い")
    return out


def note(level, title, text):
    print(f"::{level} title=cyber-update {title}::{text}")


def run_kev(get=fetch, source=SOURCE, day=None):
    old = load("kev.json", source=source)
    new = parse_kev(get(KEV_URL), old)
    have = {r[0] for r in old["rows"]} if old else set()
    added = [r[0] for r in new["rows"] if r[0] not in have]
    if new != old:
        dump("kev.json", new, source)
    checked("kev", source, day)
    note("notice", "kev", f"{new['version']} 版、{len(new['rows'])} 件、新しい {len(added)} 件")
    return new != old


def run_attack(get=fetch, source=SOURCE, day=None):
    old = load("attack.json", source=source)
    try:
        c = next(c for c in get(INDEX_URL)["collections"] if c["name"] == "Enterprise ATT&CK")
        version = max((v["version"] for v in c["versions"]), key=order)
    except (KeyError, StopIteration, TypeError, ValueError, AttributeError) as e:
        raise Broken(f"ATT&CK の版の一覧の形が変わった: {e!r}") from e
    if old and order(version) < order(old["version"]):
        raise Broken(f"ATT&CK が古い版に戻った（{old['version']} → {version}）")
    if old and old["version"] == version:
        checked("attack", source, day)
        note("notice", "attack", f"ATT&CK {version} のまま")
        return False
    new = parse_attack(get(ATTACK_URL.format(version)), version, old)
    country = parse_misp(get(MISP_URL), new)
    keep_size("国の割り当て", len(country), len(load("country.json", {}, source)))
    dump("attack.json", new, source)
    dump("country.json", country, source)
    checked("attack", source, day)
    names = [g["name"] for i, g in new["groups"].items() if not old or i not in old["groups"]]
    note("notice", "attack", f"ATT&CK {version}：集団 {len(new['groups'])}、新しい {len(names)}（{'、'.join(names[:10])}）")
    return True


def main(argv):
    run = {"kev": run_kev, "attack": run_attack}.get(argv[0] if len(argv) == 1 else "")
    if not run:
        print(__doc__)
        return 2
    try:
        run()
    except (Broken, polite.SourceBlocked, OSError, http.client.HTTPException,
            KeyError, TypeError, AttributeError, ValueError) as e:
        note("error", argv[0], f"{type(e).__name__} {clean(e)[:300]}（今の写しのまま）")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
