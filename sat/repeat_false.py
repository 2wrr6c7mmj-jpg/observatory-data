"""rf-1 (trial, a parallel series): naval quay sections where the radar judge says "present" again and again and the owner's eye
never saw a ship there.

Over half of the judge's false alarms come back on the same sections (2026-12-23, eval/presence.json: 41 of the 78 false alarms
outside Zhanjiang lie on sections whose four or more answers are all "absent"): a pier's edge or another structure that is
bright in every scene. blind-2 (sat/blind_prior) handles the opposite case, a section where a ship nearly always lies.

A section is a *repeat false alarm* at a scene when, on the days strictly before it,

  * the judge said "present" (p >= 0.5) in at least MIN_FALSE scenes whose owner's answer is "absent", and
  * the owner never answered "present" for the section (the S2 day's answers, the S1 check's and the confirmation queue's).

One "present" answer takes the section out of the rule. A detection on such a section is *held*: recorded for a check, not
counted in the trial number. No answer of the scene's own day or later is used.

Nothing published changes: quay_naval50 (the map's count), quay_blind, quay_est2 and eval/presence.json stay as they are, and no
page reads these files. The rule was chosen on the answers up to 2026-12-01, so ``past`` is not an independent test. ``since``
scores only scenes from FREEZE_UTC on. A scene's row in the log is written once and not rewritten: a later answer cannot change
what the rule said on the day. When ``since`` meets ADOPT, adopting the rule in the map's count is a separate change.

    python -m sat.repeat_false [--out docs/data/sat]

Pure Python (no numpy, no CDSE: PU 0). The daily run calls it through eval_presence.refresh; a failure never stops the counts.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from . import atomic

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "data" / "sat"
VERSION = "rf-1"
MIN_FALSE = 2
THRESHOLD = 0.5
FREEZE_UTC = "2026-12-23T00:00:00Z"     # the rule was fixed before any scene from here on was judged
NEAR_DAYS = 2                          # an answer scores a held detection when its day is the scene's or at most this many days later (see since)
ADOPT = {"held_answered_min": 10, "sites_min": 3, "absent_share_min": 0.8}
EXCLUDED_SITES = ("ZJG",)              # Zhanjiang: its own calibration, its published output is not touched
JSON_FILE = "repeat_false.json"
LOG_FILE = "repeat_false_log.csv"
LOG_COLUMNS = ("site_id", "acquired_utc", "rf_version", "warship_50", "warship_50_rf", "held_n", "held_sections", "recorded_utc")


# ---------------------------------------------------------------- the owner's answers and the false alarms of a section
def answers(out: Path, site_id: str) -> dict[str, dict[str, int]]:
    """{section_id: {day: y}} of all the owner's answers (S2 day, S1 check, confirmation queue). Two answers of one day that
    differ count as present: "present" is what takes a section out of the rule."""
    from . import eval_presence as ep   # late: eval_presence imports this module
    res: dict[str, dict[str, int]] = {}

    def add(sec, day, y):
        d = res.setdefault(sec, {})
        d[day] = max(d.get(day, 0), y)
    for a in ep.labels(out, site_id):
        add(a["section_id"], a["date"][:10], a["y"])
    for a in ep.labels_s1(out, site_id):
        add(a["section_id"], a["s1"][:10], a["y"])
    for r in ep.read_csv(out / "labels" / f"{site_id}-confirm-answers.csv"):
        if r.get("site_id") == site_id and r.get("verified") == "1" and r.get("verified_by") == "owner" and r.get("date"):
            add(r["section_id"], r["date"][:10], 1 if r.get("verified_occupied") == "1" else 0)
    return res


def false_alarms(row_sets: list[list[dict]]) -> dict[str, dict[str, str]]:
    """{section_id: {s1 scene: day}} of the evaluation cells (eval_presence rows) where the judge said present and the owner
    absent. A scene answered twice (S2 day and S1 check) is one alarm, and none when either answer is present. ``day`` is the
    later of the label's day and the scene's day: the alarm is known from then on."""
    cells: dict[tuple[str, str], list] = {}
    for rows in row_sets:
        for r in rows:
            day = max(r["s1"][:10], (r.get("date") or r["s1"])[:10])
            c = cells.setdefault((r["section_id"], r["s1"]), [False, 0, day])
            c[0] = c[0] or r["p"] >= THRESHOLD
            c[1] = max(c[1], int(r["y"]))
            c[2] = max(c[2], day)
    res: dict[str, dict[str, str]] = {}
    for (sec, s1), (fired, y, day) in sorted(cells.items()):
        if fired and not y:
            res.setdefault(sec, {})[s1] = day
    return res


def is_repeat(section_id: str, before: str, alarms: dict, ans: dict) -> bool:
    """The rule at a scene of the day ``before`` (YYYY-MM-DD...): only what lies strictly before that day is used."""
    cut = before[:10]
    if sum(1 for d in alarms.get(section_id, {}).values() if d < cut) < MIN_FALSE:
        return False
    return not any(y for d, y in ans.get(section_id, {}).items() if d < cut)


# ---------------------------------------------------------------- the past cells
def _score(cells: list[tuple[int, int]]) -> dict:
    tp = sum(1 for y, q in cells if y and q)
    fp = sum(1 for y, q in cells if not y and q)
    fn = sum(1 for y, q in cells if y and not q)
    n = len(cells)
    return {"n": n, "tp": tp, "fp": fp, "fn": fn, "tn": n - tp - fp - fn, "accuracy": round((n - fp - fn) / n, 3) if n else None,
            "recall": round(tp / (tp + fn), 3) if tp + fn else None, "precision": round(tp / (tp + fp), 3) if tp + fp else None}


def past(rows_by_site: dict[str, list[dict]], alarms: dict, ans: dict) -> dict:
    """The map's judge (the count, raised by the resident sections: p_blind1) and the same with the rule, on one truth's cells."""
    base, ruled, arrivals = {}, {}, [0, 0, 0]
    for sid, rows in rows_by_site.items():
        prev: dict[str, int] = {}
        for r in sorted(rows, key=lambda r: r["s1"]):
            sec, y = r["section_id"], int(r["y"])
            q = int((r["p_blind1"] if r.get("p_blind1") is not None else r["p"]) >= THRESHOLD)
            cut = min(r["s1"][:10], (r.get("date") or r["s1"])[:10])
            q2 = 0 if q and r["p"] >= THRESHOLD and is_repeat(sec, cut, alarms[sid], ans[sid]) else q
            base.setdefault(sid, []).append((y, q))
            ruled.setdefault(sid, []).append((y, q2))
            if y and prev.get(sec) == 0:
                arrivals = [arrivals[0] + 1, arrivals[1] + q, arrivals[2] + q2]
            prev[sec] = y
    return {"current": _score([c for v in base.values() for c in v]), "rf": _score([c for v in ruled.values() for c in v]),
            "arrivals": {"n": arrivals[0], "current_seen": arrivals[1], "rf_seen": arrivals[2]},
            "by_site": {s: {"current": _score(base[s]), "rf": _score(ruled[s])} for s in sorted(base)}}


# ---------------------------------------------------------------- the stored scenes: the count without the held detections
def scene_counts(out: Path, site: dict, alarms: dict, ans: dict, now: datetime) -> list[dict]:
    """One row per stored est-2 scene: the map's count (quay_naval50, the same functions) and the count without the stretches
    whose every eligible section is held. A stretch shared with a section that is not held stays counted."""
    from . import berths, eval_presence as ep
    sid = site["id"]
    secs = {k: v for k, v in ep.site_sections(out, site).items() if v["eligible"]}
    est = ep.est2_scenes(out, sid)
    if not secs or not est:
        return []
    b = berths.Berths(site, ep.load_lines(site), naval=True)
    feats = ep.quay_features(out, sid)
    lat0 = float((site.get("quay") or {}).get("est2_lat0") or site.get("center_lat") or 21.2)
    res = []
    for acq in sorted(est):
        fs = {f.get("n"): f for f in ep.scene_features(feats, est[acq]) if berths.feature_ok(b, f, f["coords"])}
        kept = [st for st in est[acq].get("stretches") or [] if st.get("n") in fs]
        counted = ep.naval50_counted(kept, fs, ep.NAVAL50_MIN_LEN.get(sid, ep.MIN_LENGTH_M))
        on: dict = {}
        for sec_id, s in secs.items():
            st = ep.stretch_of_section(s, list(fs.values()), kept, lat0)
            if ep.judge_est2(st, ep.MIN_LENGTH_M) >= THRESHOLD:
                on.setdefault(st["n"], []).append(sec_id)
        held = {n: v for n, v in on.items() if all(is_repeat(x, acq, alarms, ans) for x in v)}
        total = ep.naval50_sum(counted, 0.0)[1]
        less = ep.naval50_sum([st for st in counted if st["n"] not in held], 0.0)[1]
        names = sorted(x for v in held.values() for x in v)
        res.append({"site_id": sid, "acquired_utc": acq, "rf_version": VERSION, "warship_50": int(total + 0.5),
                    "warship_50_rf": int(less + 0.5), "held_n": len(names), "held_sections": "+".join(names),
                    "recorded_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ")})
    return res


def merge_log(old: list[dict], new: list[dict]) -> list[dict]:
    """The log with the new scenes added. A scene already there keeps its row (what the rule said on the day it was recorded)."""
    by = {(r["site_id"], r["acquired_utc"]): r for r in new}
    by.update({(r["site_id"], r["acquired_utc"]): r for r in old})
    return [by[k] for k in sorted(by)]


def since(log: list[dict], ans_by_site: dict) -> dict:
    """The held detections of the scenes from FREEZE_UTC on, scored by the owner's first answer from the scene's day to NEAR_DAYS
    later. An answer of an earlier day never scores: the rule holds only sections without an earlier "present", so it would be
    "absent" by construction and flatter the rule."""
    held = absent = present = 0
    by: dict[str, list[int]] = {}
    scenes = 0
    for r in log:
        if r["acquired_utc"] < FREEZE_UTC:
            continue
        scenes += 1
        day = date.fromisoformat(r["acquired_utc"][:10])
        for sec in [x for x in (r.get("held_sections") or "").split("+") if x]:
            held += 1
            near = [(n, y) for n, y in (((date.fromisoformat(d) - day).days, y) for d, y in ans_by_site.get(r["site_id"], {}).get(sec, {}).items())
                    if 0 <= n <= NEAR_DAYS]
            if not near:
                continue
            y = min(near)[1]
            present += y
            absent += 1 - y
            by.setdefault(r["site_id"], []).append(y)
    n = absent + present
    share = round(absent / n, 3) if n else None
    met = n >= ADOPT["held_answered_min"] and len(by) >= ADOPT["sites_min"] and absent / n >= ADOPT["absent_share_min"]
    return {"from_utc": FREEZE_UTC, "scenes": scenes, "held": held, "answered": n, "absent": absent, "present": present, "absent_share": share,
            "by_site": {k: {"answered": len(v), "absent": len(v) - sum(v)} for k, v in sorted(by.items())}, "adopt": ADOPT, "adopt_met": met}


# ---------------------------------------------------------------- the files
def build(out: Path, sites: list[dict], res: dict, now: datetime | None = None) -> tuple[dict, list[dict]]:
    """(repeat_false.json, the rows of the log) from the evaluation just made (eval_presence.evaluate) and the stored files."""
    from . import eval_presence as ep
    now = now or datetime.now(timezone.utc)
    truths = {res["truth"]: res["sites"], res["other_truth"]["truth"]: res["other_truth"]["sites"]}
    rows = {t: {sid: v["rows"] for sid, v in ss.items() if v["rows"] and sid not in EXCLUDED_SITES} for t, ss in truths.items()}
    use = [s for s in sites if any(s["id"] in r for r in rows.values())]
    alarms = {s["id"]: false_alarms([r[s["id"]] for r in rows.values() if s["id"] in r]) for s in use}
    ans = {s["id"]: answers(out, s["id"]) for s in use}
    new = [r for s in use for r in scene_counts(out, s, alarms[s["id"]], ans[s["id"]], now)]
    log = merge_log(ep.read_csv(out / LOG_FILE), new)
    today = "9999-12-31"
    listed = {sid: {sec: {"false_alarms": len(alarms[sid][sec]), "answers": len(ans[sid].get(sec, {}))}
                    for sec in sorted(alarms[sid]) if is_repeat(sec, today, alarms[sid], ans[sid])} for sid in sorted(alarms)}
    doc = {"version": VERSION, "generated_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "status": "試行（並行系列）。地図の札・評価票の数は変えない",
           "rule": (f"撮影の日より前に、判定が在（p ≥ {THRESHOLD:g}）で所有者の答えが不在の撮影が {MIN_FALSE} 回以上あり、所有者の在の答えが 1 件も無い区間＝誤検出の常習。"
                    "その区間の在は数えず、要確認として held_sections に残す。撮影の日以後の答えは使わない。"
                    "誤検出の回数は評価票の升（S2 の日と S1 の撮影の答え）から数え、確認回しの答えは「在なら外す」ことにだけ使う"),
           "files": {LOG_FILE: ("撮影ごとの記録（足すだけで、書いた行は直さない）：warship_50＝地図の札の数（quay_naval50）、warship_50_rf＝常習の区間の片を除いた数、"
                                "held_sections＝除いた区間（+ 区切り）。常習でない区間にもかかる片は除かない")},
           "sections": {k: v for k, v in listed.items() if v},
           "past": {"note": ("過去の答えでの成績（rf は撮影の日より前の答えだけを使う）。current＝今の判定（計数と常在の岸壁、p_blind1）、rf＝規則を当てた判定。"
                             "arrivals＝前の答えが不在で今回が在の升（入港）と、そのうち在と判定した数。規則は同じ答えを見て選んだので標本外ではない。s1 と s2 の升は同じ撮影・区間を含み、独立の裏付けではない。"
                             "区間ごとに除く（記録は、片にかかる区間が全部常習の時だけ除く）。湛江を含まない"),
                    **{t: past(r, alarms, ans) for t, r in sorted(rows.items())}},
           "since": {"note": (f"規則を固定した日（{FREEZE_UTC[:10]}）以後の撮影だけの成績。除いた在を、撮影の当日から {NEAR_DAYS} 日後までの所有者の答えと比べる（前の日の答えは、規則の作りで必ず不在になるので使わない）。absent＝除いて正しかった数、"
                              "present＝艦がいた数。adopt＝札の数に入れるか決める線（先に固定）：答えの付いた件数・港の数・不在の割合"),
                     **since(log, ans)},
           "credit": "Contains modified Copernicus Sentinel data 2024, 2025, 2026", "attribution": "岸壁の線・区間：(c) OpenStreetMap contributors（ODbL 1.0）"}
    return doc, log


def write(out: Path, sites: list[dict], res: dict, now: datetime | None = None) -> dict:
    if not any(v["rows"] for t in (res, res["other_truth"]) for sid, v in t["sites"].items() if sid not in EXCLUDED_SITES):
        return {"sections": {}}     # no site of the rule in this run (Zhanjiang alone): nothing is written
    doc, log = build(out, sites, res, now)
    atomic.write_csv(out / LOG_FILE, log, list(LOG_COLUMNS))
    atomic.write_text(out / JSON_FILE, json.dumps(doc, ensure_ascii=False, indent=1) + "\n")
    return doc


def safe_write(out: Path, sites: list[dict], res: dict, now: datetime | None = None) -> dict:
    """write() that never raises: the trial series alone fails, the files stay as they were and a warning is printed."""
    try:
        return write(out, sites, res, now)
    except Exception as e:  # noqa: BLE001
        err = f"{type(e).__name__}: {str(e)[:200]}"
        print(f"::warning title=sat repeat_false::誤検出の常習の記録（{VERSION}、試行）に失敗（前のファイルのまま。札の数は変わらない）: {err}", flush=True)
        return {"error": err}


def meta_ref() -> dict:
    """sat/meta.json quay.repeat_false_trial (sat/run.build_meta)."""
    return {"version": VERSION, "status": "試行（並行系列）。公開の数・画面は変えない", "files": [JSON_FILE, LOG_FILE], "code": "sat/repeat_false.py",
            "definition": f"定義・過去の答えでの成績・{FREEZE_UTC[:10]} 以後の撮影だけの成績は {JSON_FILE}。湛江は対象外",
            "limits": ["規則は 2026-12-01 までの答えを見て選んだ。past の成績は標本外ではなく、since だけが標本外",
                       "ふだん空の岸壁に艦が初めて入ったとき、その在を除く。除いた区間は held_sections に残る（例：古鎮口 582517902:L:01 の 2026-11-19 の撮影。11-21 の答えは在）",
                       "所有者の答えが無い港には常習の区間が無い。評価票の答え（S2・S1）が増えないと、常習の区間も増えない",
                       "warship_50_rf には、除いた片と同じまとまりで数えた短い片（naval50-4）が残る"]}


def main(argv=None) -> int:
    from . import eval_presence as ep
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args(argv)
    sites = ep.load_sites()
    doc = write(a.out, sites, ep.evaluate(a.out, sites))
    print(json.dumps({k: doc[k] for k in ("sections", "past", "since")}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
