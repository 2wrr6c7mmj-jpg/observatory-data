"""Warship-likely ships alongside (est-2, trial, first calibration #7): ships abreast and the warship odds.

Runs after the quay count on what is already stored (quay_counts.csv, quay/YYYY-MM.geojson and the
Sentinel-2 files under labels/); it fetches nothing (no PU). est-1 (sat/quay_est.py) stays as it is;
est-2 is a separate output next to it (quay_est2.csv, quay_est2.json).

For every occupied stretch of quay-v1 in a scene:

1. Columns abreast c in {1, 2, 3} (hidden). Prior by place: sector A pier 0.5/0.35/0.15, sector A
   coastline and sector B 0.85/0.13/0.02.
2. The occupied depth (depth_m) is N(mu[face, orbit][c], 12 m); a depth at the depth limit of the
   profile (120 m, 90 m before feat-1) is censored (P(D >= limit)). The outer double-bounce line
   (db_line_m, toward faces) is a c-wise log-normal raised to a weight; #8 fitted it on the owner's
   labels (geometric means about 10 / 26 / 51 m) but the date-wise cross-validation did not improve
   on weight 0, so the weight stays 0 (recorded only). The face
   (toward / along / away) is the stretch's face_look (feat-1), or else it is worked out from the
   normal of the Sentinel-2 sections (labels/<site>-s2-sections.geojson, the same OSM lines) and the
   look azimuth of the orbit. The toward means depend on the incidence angle (45 deg: orbit 157,
   32 deg: orbit 84 at Zhanjiang; other angles are interpolated).
3. Scenes of an orbit pair (pair_id, within 36 h) multiply the likelihoods of the same face seen from
   the other orbit (ships arriving or leaving in between are ignored).
4. Smear: a stretch on a face away from the radar, with the opposite side of the same pier occupied
   in the same scene, is a real ship with probability 0.3 (else 0 ships).
5. Warship odds of each ship: logit P = logit pi(place, length) + 0.5 * kappa * ln LR_S2. Length:
   (stretch length - 20 m - gaps) / k pieces, spread N(., 20 m) over <60 / 60-100 / >=100 m.
   LR_S2 from the hull colour of the nearest clear Sentinel-2 day (grey 3, colour or contrast 0.2,
   mixed 1), weakened by kappa from the time difference (<=8 h 0.85, <=24 h 0.6, <=48 h 0.4, more 0.25).
   No Sentinel-2 day: 0. SAR features (dVV, dVH) are recorded only. AIS: not used (m_AIS = 0).
6. Per stretch: ships = c x k, each drawn as a warship of 60 m or more with P60 (the headline) and as a
   warship of any length with P (the breakdown, e.g. the Type 022 missile boats of about 43 m):
   Binomial(c x k, .), a distribution of draws, not a threshold on P. A sector and the site are the
   convolution (stretches independent). Median and the model's 80 % interval (p10-p90).

The numbers above are HQ's placeholders (1-D simulation and settings, 2026-10-30). #7 (first round,
sat/quay_est2_calib.py -> sat/quay_est2_calib.json) re-fits on the owner's checked S2 labels: the depth
means and sd, the smear P(real) and the S2 colour LR (grey and white merged as achromatic, capped);
OSM ways mostly not judgeable by eye are noted (hard_to_judge), not down-weighted. pi, kappa, the
column prior stay placeholders; the double-bounce line is fitted (#8) but kept at weight 0. Without the calibration file the
placeholders are used.
The Sentinel-2 labels (#5, automatic, unverified) are not an input for the counts (occupied, c) and
not a truth either; only their hull colour class is used as the colour clue.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from datetime import datetime
from pathlib import Path

import numpy as np

from . import atomic
from .quay_est import cap_pieces


_ZONE_MODEL = None


def zone_limits(site_id: str, way_id, sector) -> dict:
    """``quay_est.Model.zone_limits`` (one Model for the run)."""
    global _ZONE_MODEL
    if _ZONE_MODEL is None:
        from .quay_est import Model
        _ZONE_MODEL = Model()
    return _ZONE_MODEL.zone_limits(site_id, way_id, sector)

EST2_VERSION = "est-2.2"   # est-2.1 (berth lines only, berth-1, 2026-11-01) + the zone limits ship_min_m / raft_max (2026-12-15)
CALIB_FILE = Path(__file__).with_name("quay_est2_calib.json")   # #7 (sat/quay_est2_calib.py); absent: placeholders

C_VALUES = (1, 2, 3)
PRIOR_C = {"A_pier": (0.5, 0.35, 0.15), "A_shore": (0.85, 0.13, 0.02), "B": (0.85, 0.13, 0.02)}
# placeholders of the design (HQ's 1-D simulation, 2026-10-30), the starting point of the calibration
PH_DEPTH_SD_M = 12.0
PH_DEPTH_MU = {"away": (35.0, 55.0, 75.0), "along": (40.0, 60.0, 80.0)}
PH_TOWARD_MU = {45.0: (45.0, 65.0, 95.0), 32.0: (55.0, 75.0, 95.0)}  # by incidence angle (deg)
PH_SMEAR_P_REAL = 0.3
PH_S2_LR = {"grey": 3.0, "colour": 0.2, "contrast": 0.2, "mixed": 1.0}


def load_calibration(path: Path = CALIB_FILE) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


CALIB = load_calibration()
_P = (CALIB or {}).get("params") or {}
DEPTH_SD_M = float(_P.get("depth_sd", PH_DEPTH_SD_M))
DEPTH_MU = {  # mean occupied depth (m) for c = 1, 2, 3
    "away": tuple(_P["depth_mu"]["away"]) if _P else PH_DEPTH_MU["away"],
    "along": tuple(_P["depth_mu"]["along"]) if _P else PH_DEPTH_MU["along"],
}
TOWARD_MU = ({45.0: tuple(_P["depth_mu"]["toward_157"]), 32.0: tuple(_P["depth_mu"]["toward_84"])} if _P
             else dict(PH_TOWARD_MU))
SMEAR_P_REAL = float(_P.get("smear_p_real", PH_SMEAR_P_REAL))
TOWARD_DELTA = (0.0, 0.0, 0.0)   # a port's own shift of the toward means (m, c = 1-3) from its calibration (PR-2); Zhanjiang: none
S2_LR = dict(_P.get("s2_lr_auto") or PH_S2_LR)            # the automatic colour class of #5
S2_LR_OWNER = dict(_P.get("s2_lr_owner") or {})           # a row checked by eye: achromatic / strong / blank
HARD_WAYS = {str(w) for w in _P.get("hard_ways", [])}     # OSM ways mostly not judgeable by eye at 10 m
STATUS = ("較正 1 回目（人の目で確かめた S2 ラベル 81 区間×日、目視は所有者 1 人。列数の較正に使えたのは 45 件で少ない）。"
          "較正していない値（π・κ・列数の事前分布）は仮置きのまま。二回反射の線は #8 で較正したが交差検証で改善せず重み 0" if _P else
          "仮置き・較正前（司令部の 1 次元模擬と仮置き値。正解データでの較正は #7）")
if _P and CALIB.get("labels", {}).get("verified") is not None:
    STATUS = STATUS.replace("81 区間×日", f"{CALIB['labels']['verified']} 区間×日").replace("45 件", f"{CALIB['labels']['column_rows']} 件")

INCIDENCE_BY_ORBIT = {"ZJG": {"157": 45.0, "84": 32.0}}
PH_DB_MU = (22.0, 42.0, 62.0)  # outer double-bounce line off the water's edge (toward faces only), placeholder
PH_DB_SD_M = 10.0
_DB = _P.get("db_line") or {}   # #8 (sat/quay_est2_calib.py): c-wise log-normal, weight chosen by cross-validation
DB_FORM = _DB.get("form", "normal")
DB_MU = tuple(_DB["mean_m"]) if _DB else PH_DB_MU
DB_SD_M = PH_DB_SD_M            # the normal form (placeholder) only
DB_SD_LOG = float(_DB.get("sd_log", 0.5))
DB_WEIGHT = min(1.0, float(_DB.get("weight", 0.0)))   # the likelihood is raised to this power (0: recorded only)
DEPTH_LIMIT_M = 120.0       # feat-1 profile (0-120 m)
DEPTH_LIMIT_OLD_M = 90.0    # before feat-1
FACE_COS = 0.5
SMEAR_MAX_M = 120.0         # opposite side of the pier: display lines this close
PAIR_MATCH_M = 30.0         # the same face in the partner scene: points this close
SECTION_MATCH_M = 20.0
LENGTH_TRIM_M = 20.0
GAP_M = 25.0
LEN_SD_M = 20.0
LEN_BINS = (60.0, 100.0)
PI = {  # warship share by place and length (<60, 60-100, >=100 m)
    "A_pier": (0.4, 0.7, 0.9),
    "A_shore": (0.3, 0.5, 0.7),
    "B": (0.1, 0.2, 0.3),
}
S2_WEIGHT = 0.5
KAPPA_STEPS = ((8.0, 0.85), (24.0, 0.6), (48.0, 0.4))
KAPPA_FAR = 0.25
S2_MAX_H = 96.0             # the S2 day within this of the S1 time (the S1 window of #5, 4 days)
PLACE_NAMES = {"A_pier": "区画 A の桟橋", "A_shore": "区画 A の海岸線", "B": "区画 B"}
FACE_NAMES = {"toward": "レーダー向き", "along": "沿う", "away": "反対向き"}
CLUE_NAMES = {
    "depth": "占有の奥行き（S1）",
    "depth_censored": "奥行きが上限に達した（以上として扱う）",
    "db_line": "外側の二回反射の線（S1、レーダー向きの面。#8 で較正したが交差検証で改善せず重み 0・記録だけ）",
    "pair": "軌道の組のもう一方の撮影",
    "face_feature": "面の向き（feat-1 の記録）",
    "face_sections": "面の向き（S2 区間の法線から計算）",
    "smear": "反対側の占有によるにじみの割り引き",
    "s2_colour": "S2 の船体の色",
    "s2_colour_owner": "S2 の船体の色（所有者が目視で確かめた）",
    "hard": "人の目でも判断しにくい区間（注記だけ）",
    "place": "区画と岸壁の種類",
    "length": "占有の長さ",
    "zone_ship_min": "大型艦だけが着く岸壁：1 隻の最短の長さで隻数の上限（sat/quay_zones.json の ship_min_m）",
    "zone_raft_max": "大型艦だけが着く岸壁：横に並ぶ隻数の上限（sat/quay_zones.json の raft_max）",
}
CSV_FIELDS = [
    "site_id", "acquired_utc", "relative_orbit", "mask_version", "est2_version", "in_sample", "pair_id",
    "segments", "warship_median", "warship_p10", "warship_p90", "warship_mean",
    "a_median", "a_p10", "a_p90", "b_median", "b_p10", "b_p90",
    "warship_all_median", "warship_all_p10", "warship_all_p90",
    "a_all_median", "a_all_p10", "a_all_p90", "b_all_median", "b_all_p10", "b_all_p90",
    "ships_median", "ships_p10", "ships_p90", "c_mean",
    "used_depth", "used_db_line", "used_pair", "used_s2_colour", "smear_discounted", "face_from_sections", "no_face",
    "hard_stretches", "hard_warship_mean",
    "est1_warship_mode", "est1_warship_p10", "est1_warship_p90",
]
# only for a per_site site (Zhanjiang's quay_est2.csv keeps its columns): where the confidence and the calibration come from
SCENE_PER_SITE_KEYS = ("incidence_source", "incidence_extrapolated")


def weights_info(site_id: str) -> dict:
    """The est-1 weights a site's est-2 numbers rest on (published per site): version, status, confidence."""
    from . import quay_est
    i = quay_est.site_weights_info(site_id)
    return {"site_key": i["site_key"], "own": i["own"], "version": i["version"], "status": i["status"],
            "w_conf": i["w_conf"], "conf_level": i["conf_level"], "fleet": i["fleet"]}


PER_SITE_EXTRA = [
    "calib_source", "calib_n", "calib_label", "weights_version", "weights_status", "weights_conf_level", "weights_conf",
    "incidence_deg", "incidence_source", "incidence_extrapolated",
]
FREEZE_UTC = "2026-10-27"   # the S2 labels before this day only (later scenes are frozen as out-of-sample)


# --- small helpers --------------------------------------------------------------------------------
def _ncdf(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def _npdf(x: float, mu: float, sd: float) -> float:
    return math.exp(-0.5 * ((x - mu) / sd) ** 2) / (sd * math.sqrt(2 * math.pi))


def _quant(p: np.ndarray, q: float) -> int:
    c = np.cumsum(p)
    return int(np.searchsorted(c, q * c[-1] - 1e-12))


def dist_stats(p: np.ndarray) -> dict:
    p = np.asarray(p, float)
    p = p / p.sum()
    x = np.arange(len(p))
    return {"median": _quant(p, 0.5), "p10": _quant(p, 0.1), "p90": _quant(p, 0.9), "mean": round(float((x * p).sum()), 1)}


def _t(s: str) -> datetime:
    return datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S")


def _xy(coords, lat0: float) -> np.ndarray:
    a = np.asarray(coords, float).reshape(-1, 2)
    return np.stack([a[:, 0] * 111320.0 * math.cos(math.radians(lat0)), a[:, 1] * 110540.0], 1)


def _min_dist(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """For every point of a, the distance to the nearest point of b."""
    if not len(a) or not len(b):
        return np.full(len(a), np.inf)
    return np.sqrt(((a[:, None, :] - b[None, :, :]) ** 2).sum(-1)).min(1)


def kappa(dt_h: float | None) -> float:
    """Probability that the ship of the Sentinel-2 day is still there at the Sentinel-1 time."""
    if dt_h is None:
        return 0.0
    for lim, k in KAPPA_STEPS:
        if abs(dt_h) <= lim:
            return k
    return KAPPA_FAR


def place_of(sector, kind, role: str | None = None) -> str:
    """Place of a stretch = (role of its sector, kind of its line). The keys keep their old names so that
    Zhanjiang's files stay the same: A_pier = a pier of a naval sector, A_shore = the coastline of a naval
    sector, B = a sector of any other role. Without ``role`` (Zhanjiang): sector A is naval, the rest other."""
    if role is None:
        role = "naval" if sector == "A" else "other"
    if role == "naval":
        return "A_pier" if kind == "pier" else "A_shore"
    return "B"


CALIB_DIR = Path(__file__).with_name("calib")


def site_calibration_file(site_id: str) -> dict | None:
    """sat/calib/<site>-est2.json, or None (absent / unreadable). Written by sat.quay_est2_calib --site."""
    try:
        return json.loads((CALIB_DIR / f"{site_id}-est2.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def calib_source(site_id: str) -> str:
    """Which est-2 calibration a site uses: "self" (its own, adopted), "ZJG" (Zhanjiang's, borrowed: the site is
    not calibrated, or its own calibration did not beat Zhanjiang's in the date-wise leave-one-out) or
    "placeholder". Read order (design 1.4): sat/calib/<site>-est2.json (only when ``adopted``) -> Zhanjiang
    (sat/quay_est2_calib.json) -> placeholders. A file without the ``adopted`` key (PR-1 stub) is "self_pending"."""
    if site_id == "ZJG":
        return "self" if _P else "placeholder"
    f = site_calibration_file(site_id)
    if f is not None:
        if "adopted" not in f:
            return "self_pending"   # a file without a verdict: still Zhanjiang's values
        if f.get("adopted") and f.get("params"):
            return "self"
    return "ZJG" if _P else "placeholder"


def calib_info(site_id: str) -> dict:
    """What is shown with a site's est-2: calibrated (n answers) or Zhanjiang's values borrowed (not calibrated)."""
    src = calib_source(site_id)
    if site_id == "ZJG":
        n = int(((CALIB or {}).get("labels") or {}).get("verified") or 0)
        return {"calib_source": src, "calib_n": n, "calib_label": f"較正済み（{n} 件）" if src == "self" else "仮置き（未較正）"}
    f = site_calibration_file(site_id)
    n = int(((f or {}).get("labels") or {}).get("verified") or 0)
    if src == "self":
        return {"calib_source": src, "calib_n": n, "calib_label": f"較正済み（{n} 件）"}
    if src == "placeholder":
        return {"calib_source": src, "calib_n": 0, "calib_label": "仮置き（未較正）"}
    tried = f is not None and f.get("adopted") is False
    return {"calib_source": src, "calib_n": n if tried else 0,
            "calib_label": "湛江流用（未較正）" + (f"。この港の答え {n} 件で較正を試したが、湛江流用より良くならなかった" if tried else "")}


class site_calibration:
    """Context manager: the module's parameters are the site's own (calibration adopted) inside, Zhanjiang's after."""
    NAMES = ("DEPTH_SD_M", "DEPTH_MU", "TOWARD_DELTA", "SMEAR_P_REAL", "HARD_WAYS")

    def __init__(self, site_id: str):
        f = site_calibration_file(site_id) if site_id != "ZJG" else None
        self.p = f["params"] if f and f.get("adopted") and f.get("params") else None

    def __enter__(self):
        g = globals()
        self.saved = {k: g[k] for k in self.NAMES}
        if self.p:
            p = self.p
            g["DEPTH_SD_M"] = float(p.get("depth_sd", g["DEPTH_SD_M"]))
            dm = dict(g["DEPTH_MU"])
            for k, v in (p.get("depth_mu") or {}).items():
                if k in dm:
                    dm[k] = tuple(v)
            g["DEPTH_MU"] = dm
            g["TOWARD_DELTA"] = tuple(float(x) for x in p.get("toward_delta") or (0.0, 0.0, 0.0))
            g["SMEAR_P_REAL"] = float(p.get("smear_p_real", g["SMEAR_P_REAL"]))
            if p.get("hard_ways") is not None:
                g["HARD_WAYS"] = {str(w) for w in p["hard_ways"]}
        return self

    def __exit__(self, *exc):
        globals().update(self.saved)
        return False


CALIB_SOURCE_NOTE = {
    "self": "この地点の較正",
    "ZJG": "湛江の較正を流用（この港では未較正）",
    "self_pending": "この地点の較正ファイルはあるが判定（adopted）が無い。湛江の較正を流用（この港では未較正）",
    "placeholder": "仮置き・較正前",
}


def toward_mu(incidence: float | None) -> tuple:
    if incidence is None:
        return tuple((a + b) / 2 for a, b in zip(TOWARD_MU[45.0], TOWARD_MU[32.0]))
    lo, hi = 32.0, 45.0
    w = min(1.0, max(0.0, (incidence - lo) / (hi - lo)))
    return tuple((1 - w) * a + w * b for a, b in zip(TOWARD_MU[lo], TOWARD_MU[hi]))


def incidence_extrapolated(incidence: float | None) -> bool:
    """True when the angle is outside the range the toward means were calibrated on (32-45 deg): toward_mu
    then stops at the nearer end value (the calibration is not extended beyond it)."""
    if incidence is None:
        return False
    lo, hi = min(TOWARD_MU), max(TOWARD_MU)
    return incidence < lo or incidence > hi


def site_incidence_medians(ship_rows: list[dict]) -> dict:
    """Median incidence_deg per (site, relative_orbit) over ship_counts.csv: the value for a scene that has none."""
    vals: dict = {}
    for r in ship_rows:
        v = _float(r.get("incidence_deg"))
        if v is not None:
            vals.setdefault((r["site_id"], str(r.get("relative_orbit"))), []).append(v)
    out = {}
    for k, v in vals.items():
        v = sorted(v)
        n = len(v)
        out[k] = v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2
    return out


def depth_mu(face: str, incidence: float | None) -> tuple | None:
    if face == "toward":
        mu = toward_mu(incidence)
        return tuple(m + d for m, d in zip(mu, TOWARD_DELTA)) if any(TOWARD_DELTA) else mu
    return DEPTH_MU.get(face)


def face_class(cos_phi: float) -> str:
    return "toward" if cos_phi > FACE_COS else "away" if cos_phi < -FACE_COS else "along"


def look_azimuth(orbit_direction, lat):
    from . import quay
    return quay.look_azimuth(orbit_direction, lat)


# --- likelihoods ----------------------------------------------------------------------------------
def depth_like(depth, face: str, incidence, limit: float, mu: tuple | None = None,
               sd: float | None = None) -> tuple[np.ndarray, str]:
    """Likelihood of the occupied depth for c = 1, 2, 3 and the clue used ("" when none).
    ``mu``/``sd`` override the means of the face and the spread (used by the calibration)."""
    mu = mu if mu is not None else depth_mu(face, incidence)
    sd = sd if sd is not None else DEPTH_SD_M
    if depth is None or mu is None:
        return np.ones(3), ""
    d = float(depth)
    if d >= limit - 2.5:  # reached the end of the profile: D >= limit
        return np.array([1 - _ncdf((limit - m) / sd) for m in mu]) + 1e-12, "depth_censored"
    return np.array([_npdf(d, m, sd) for m in mu]) + 1e-300, "depth"


def db_like(db_line, face: str, params: dict | None = None) -> tuple[np.ndarray, str]:
    """The outer double-bounce line (toward faces only), raised to the weight; weight 0 is a flat
    likelihood (recorded only). The clue is returned either way so that its use can be counted.
    ``params`` ({form, mean_m, sd_log, weight}) overrides the loaded values (used by the calibration)."""
    if face != "toward" or db_line in (None, ""):
        return np.ones(3), ""
    form = params.get("form", "normal") if params else DB_FORM
    mu = tuple(params["mean_m"]) if params else DB_MU
    w = min(1.0, float(params.get("weight", 0.0))) if params else DB_WEIGHT
    if w == 0:
        return np.ones(3), "db_line"
    x = float(db_line)
    if form == "lognormal":
        sd = float(params.get("sd_log", DB_SD_LOG)) if params else DB_SD_LOG
        lk = np.array([_npdf(math.log(max(x, 1.0)), math.log(m), sd) for m in mu])
    else:
        lk = np.array([_npdf(x, m, DB_SD_M) for m in mu])
    return (lk + 1e-300) ** w, "db_line"


def warship_p(place: str, length_m: float, ln_lr: float, kap: float, min_bin: int = 0) -> float:
    """P(warship) of one ship: logit pi(place, length) + 0.5 kappa ln LR, mixed over the length bins.
    ``min_bin`` 1: only a warship of 60 m or more (the length bins from 60 m)."""
    pis = PI[place]
    edges = (-math.inf,) + LEN_BINS + (math.inf,)
    out = 0.0
    for b in range(min_bin, 3):
        lo, hi = edges[b], edges[b + 1]
        m = (_ncdf((hi - length_m) / LEN_SD_M) if hi < math.inf else 1.0) - (_ncdf((lo - length_m) / LEN_SD_M) if lo > -math.inf else 0.0)
        z = math.log(pis[b] / (1 - pis[b])) + S2_WEIGHT * kap * ln_lr
        out += m / (1 + math.exp(-z))
    return out


def c_posterior(place: str, likes: list[np.ndarray]) -> np.ndarray:
    p = np.array(PRIOR_C[place], float)
    for lk in likes:
        p = p * lk
    s = p.sum()
    return p / s if s > 0 else np.array(PRIOR_C[place], float)


def _binom(n: int, p: float) -> np.ndarray:
    return np.array([math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(n + 1)])


def stretch_dists(pc: np.ndarray, k: int, p_war: float, p_real: float) -> tuple[np.ndarray, np.ndarray]:
    """(P(ships), P(warships)) of one stretch: c x k ships, each drawn as a warship with p_war."""
    n_max = 3 * k
    ships, war = np.zeros(n_max + 1), np.zeros(n_max + 1)
    for c, w in zip(C_VALUES, pc):
        ships[c * k] += w * p_real
        b = _binom(c * k, p_war)
        war[:len(b)] += w * p_real * b
    ships[0] += 1 - p_real
    war[0] += 1 - p_real
    return ships, war


# --- inputs ---------------------------------------------------------------------------------------
def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def load_sections(out: Path, site_id: str) -> list[dict]:
    p = out / "labels" / f"{site_id}-s2-sections.geojson"
    if not p.exists():
        return []
    return [{**f["properties"], "coords": f["geometry"]["coordinates"]} for f in json.loads(p.read_text(encoding="utf-8"))["features"]]


OWNER_CLASS = {"grey": "owner:achromatic", "bw": "owner:achromatic", "vivid": "owner:strong", "": "owner:blank"}


def colour_lr(cls: str) -> float:
    """LR of a colour class: the automatic class of #5, or ``owner:*`` for a row checked by eye."""
    if cls.startswith("owner:"):
        return float(S2_LR_OWNER.get(cls[6:], 1.0))
    return float(S2_LR.get(cls, 1.0))


def load_colours(out: Path, site_id: str, freeze_utc: str | None = None) -> dict[str, list[tuple[str, str]]]:
    """{section_id: [(S2 time, colour class)]} from the S2 labels: the hull colour only (status ok).
    A row checked by eye (verified 1) uses the owner's colour when the calibration is loaded
    (blank: the owner saw no colour to judge, LR 1); a row the owner could not judge (verified 0)
    keeps the automatic class."""
    out_: dict = {}
    for r in read_csv(out / "labels" / f"{site_id}-s2-labels.csv"):
        if r.get("status") != "ok" or r.get("date", "") >= (freeze_utc or FREEZE_UTC):
            continue
        if S2_LR_OWNER and r.get("verified") == "1":
            if r.get("verified_occupied") != "1":
                continue
            cls = OWNER_CLASS.get(r.get("verified_color") or "", "owner:blank")
        elif r.get("color_class"):
            cls = r["color_class"]
        else:
            continue
        out_.setdefault(r["section_id"], []).append((r["acquired_utc"], cls))
    return out_


def load_features(out: Path) -> list[dict]:
    """Quay features of every site: quay/YYYY-MM.geojson (shared, Zhanjiang) and quay/<site>/YYYY-MM.geojson."""
    feats = []
    month = "[0-9][0-9][0-9][0-9]-[0-9][0-9].geojson"
    for p in sorted((out / "quay").glob(month)) + sorted((out / "quay").glob("*/" + month)):
        for f in json.loads(p.read_text(encoding="utf-8"))["features"]:
            feats.append({**f["properties"], "coords": f["geometry"]["coordinates"]})
    return feats


def _side(f: dict) -> int:
    face = str(f.get("face") or "")
    return -1 if face.endswith("-") else 1


# --- the estimate ---------------------------------------------------------------------------------
class Site:
    """Per-site lookups (sections and their normals, S2 colours)."""

    def __init__(self, site_id: str, sections: list[dict], colours: dict, lat0: float = 21.2,
                 sectors: list[dict] | None = None):
        self.site_id, self.lat0 = site_id, lat0
        # sectors of the site ([{id, role}], the rest last); None: Zhanjiang's A (naval) and B (the rest)
        secs = sectors or [{"id": "A", "role": None}, {"id": "B", "role": None}]
        self.sector_ids = [x["id"] for x in secs]
        self.roles = {x["id"]: x.get("role") for x in secs}
        self.rest_id = self.sector_ids[-1]
        self.shared = True   # the old A / B columns only for a shared-layout site (Zhanjiang)
        self.sections = sections
        for s in sections:
            s["xy"] = _xy(s["coords"], lat0)
        self.colours = colours

    def match_sections(self, seg: dict, xy: np.ndarray) -> list[tuple[dict, int]]:
        """Sections on the same way and side with points near the stretch: [(section, points)]."""
        out = []
        for s in self.sections:
            if s.get("way_id") != seg.get("osm_way") or int(s.get("side", 1)) != _side(seg):
                continue
            n = int((_min_dist(xy, s["xy"]) <= SECTION_MATCH_M).sum())
            if n:
                out.append((s, n))
        return sorted(out, key=lambda x: -x[1])

    def colour(self, secs: list[tuple[dict, int]], t_s1: str):
        """(ln LR, kappa, S2 time, class) of the nearest S2 day with a colour on the stretch's sections."""
        best = None
        for s, _n in secs:
            for t2, cls in self.colours.get(s["section_id"], []):
                dt = (_t(t_s1) - _t(t2)).total_seconds() / 3600.0
                if abs(dt) > S2_MAX_H:
                    continue
                if best is None or abs(dt) < abs(best[0]):
                    best = (dt, t2, cls)
        if best is None:
            return 0.0, 0.0, None, None, None
        dt, t2, cls = best
        return math.log(colour_lr(cls)), kappa(dt), t2, cls, round(dt, 1)


def face_of(seg: dict, site: Site, xy: np.ndarray, look_az) -> tuple[str, str, list]:
    secs = site.match_sections(seg, xy) if site.sections else []
    if seg.get("face_look"):
        return seg["face_look"], "face_feature", secs
    if secs and look_az is not None:
        w = np.array([n for _s, n in secs], float)
        cs = np.array([math.cos(math.radians(float(s["normal_az_deg"]) - (look_az + 180.0))) for s, _n in secs])
        return face_class(float((w * cs).sum() / w.sum())), "face_sections", secs
    return "", "", secs


def estimate_scene(row: dict, segs: list[dict], site: Site, partner: tuple[dict, list[dict]] | None = None,
                   incidence=None) -> dict:
    """est-2 for one scene. ``segs``: the scene's quay features; ``partner``: (row, features) of the
    other scene of the orbit pair. Returns totals, per-stretch details and the clues used."""
    lat0 = site.lat0
    look = row.get("look_az_deg")
    look = float(look) if look not in (None, "") else look_azimuth(row.get("orbit_direction") or "ascending", lat0)
    orbit = str(row.get("relative_orbit"))
    inc = incidence if incidence is not None else INCIDENCE_BY_ORBIT.get(row["site_id"], {}).get(orbit)
    if inc is None:  # other sites: the measured angle of the scene (incidence_deg), else the interpolation's middle
        inc = _float(row.get("incidence_deg"))

    def prep(fs, lk):
        out = []
        for f in fs:
            xy = _xy(f["coords"], lat0)
            face, how, secs = face_of(f, site, xy, lk)
            out.append({"f": f, "xy": xy, "face": face, "how": how, "secs": secs})
        return out

    items = prep(segs, look)
    pitems = []
    p_inc = None
    if partner is not None:
        prow, pfs = partner
        pl = prow.get("look_az_deg")
        pl = float(pl) if pl not in (None, "") else look_azimuth(prow.get("orbit_direction") or "ascending", lat0)
        pitems = prep(pfs, pl)
        p_inc = INCIDENCE_BY_ORBIT.get(prow["site_id"], {}).get(str(prow.get("relative_orbit")))
        if p_inc is None and prow["site_id"] not in INCIDENCE_BY_ORBIT:
            p_inc = _float(prow.get("incidence_deg"))
    sectors: dict = {sid: [np.ones(1), np.ones(1), np.ones(1)] for sid in site.sector_ids}
    tot_s, tot_w, tot_wa = np.ones(1), np.ones(1), np.ones(1)
    hard_n, hard_mean = 0, 0.0
    details = []
    clues_count: dict = {}
    for it in items:
        f, face = it["f"], it["face"]
        place = place_of(f.get("sector"), f.get("line_kind"), site.roles.get(f.get("sector")))
        limit = DEPTH_LIMIT_M if f.get("features_version") else DEPTH_LIMIT_OLD_M
        clues = ["place", "length"]
        if it["how"]:
            clues.append(it["how"])
        likes = []
        lk, cl = depth_like(f.get("depth_m"), face, inc, limit)
        likes.append(lk)
        if cl:
            clues.append(cl)
        lk, cl = db_like(f.get("db_line_m"), face)
        likes.append(lk)
        if cl:
            clues.append(cl)
        # the same face from the other orbit of the pair
        best = None
        for pi in pitems:
            pf = pi["f"]
            if pf.get("osm_way") != f.get("osm_way") or _side(pf) != _side(f):
                continue
            n = int((_min_dist(it["xy"], pi["xy"]) <= PAIR_MATCH_M).sum())
            if n and (best is None or n > best[0]):
                best = (n, pi)
        if best is not None:
            pi = best[1]
            pf = pi["f"]
            plim = DEPTH_LIMIT_M if pf.get("features_version") else DEPTH_LIMIT_OLD_M
            pface = pi["face"] or face
            l1, c1 = depth_like(pf.get("depth_m"), pface, p_inc, plim)
            l2, c2 = db_like(pf.get("db_line_m"), pface)
            if c1:
                likes += [l1, l2]
                clues.append("pair")
        pc = c_posterior(place, likes)
        # smear: a face away from the radar with the other side of the same pier occupied
        p_real = 1.0
        if face == "away" and f.get("line_kind") == "pier":
            for o in items:
                of = o["f"]
                # the opposite face of the pier: a face toward the radar on the same OSM way (a closed
                # pier outline has every face on one side of the way, so the side alone does not tell)
                if of is f or of.get("osm_way") != f.get("osm_way") or o["face"] != "toward":
                    continue
                if float(_min_dist(it["xy"], o["xy"]).min()) <= SMEAR_MAX_M:
                    p_real = SMEAR_P_REAL
                    clues.append("smear")
                    break
        k = max(1, int(f.get("min") or 1))
        # a zone where only big ships berth (sat/quay_zones.json ship_min_m, raft_max; 2026-12-15): the bright
        # parts of one big ship must not split it into several, nor its beam read as ships abreast
        lim = zone_limits(site.site_id, f.get("osm_way"), f.get("sector"))
        if lim.get("ship_min_m"):
            k0 = k
            k = min(k, cap_pieces(float(f.get("length_m") or 0), lim["ship_min_m"], LENGTH_TRIM_M, GAP_M))
            if k < k0:
                clues.append("zone_ship_min")
        if lim.get("raft_max"):
            r = int(lim["raft_max"])
            if r < len(C_VALUES) and float(pc[r:].sum()) > 0:
                pc = np.concatenate([pc[:r] / pc[:r].sum(), np.zeros(len(C_VALUES) - r)])
                clues.append("zone_raft_max")
        length = max(20.0, (float(f.get("length_m") or 0) - LENGTH_TRIM_M - (k - 1) * GAP_M) / k)
        ln_lr, kap, t2, ccls, dt = site.colour(it["secs"], row["acquired_utc"])
        if t2 is not None:
            clues.append("s2_colour_owner" if str(ccls).startswith("owner:") else "s2_colour")
        hard = str(f.get("osm_way")) in HARD_WAYS
        if hard:
            clues.append("hard")
        pw = warship_p(place, length, ln_lr, kap, min_bin=1)     # 60 m or more (the headline)
        pwa = warship_p(place, length, ln_lr, kap)               # any length (the breakdown)
        ps, pwar = stretch_dists(pc, k, pw, p_real)
        _ps, pwall = stretch_dists(pc, k, pwa, p_real)
        tot_s, tot_w, tot_wa = np.convolve(tot_s, ps), np.convolve(tot_w, pwar), np.convolve(tot_wa, pwall)
        sec = f.get("sector") if f.get("sector") in sectors else site.rest_id
        sectors[sec][0] = np.convolve(sectors[sec][0], ps)
        sectors[sec][1] = np.convolve(sectors[sec][1], pwar)
        sectors[sec][2] = np.convolve(sectors[sec][2], pwall)
        for c in set(clues):
            clues_count[c] = clues_count.get(c, 0) + 1
        sw = dist_stats(pwar)
        if hard:
            hard_n += 1
            hard_mean += float((np.arange(len(pwar)) * pwar).sum() / pwar.sum())
        details.append({
            "n": f.get("n"), "sector": f.get("sector"), "line_kind": f.get("line_kind"), "osm_way": f.get("osm_way"),
            "side": _side(f), "place": place, "face": face or None, "face_from": it["how"] or None,
            "length_m": f.get("length_m"), "k": k, "ship_length_m": round(length), "depth_m": f.get("depth_m"),
            "db_line_m": f.get("db_line_m"),
            "p_c": [round(float(x), 3) for x in pc], "c_map": int(np.argmax(pc)) + 1,
            "c_mean": round(float((pc * np.array(C_VALUES)).sum()), 2),
            "p_real": p_real, "p_warship_60": round(pw, 3), "p_warship_all": round(pwa, 3),
            "s2": ({"acquired_utc": t2, "colour": ccls, "dt_h": dt, "kappa": kap} if t2 else None),
            "warship_median": sw["median"], "warship_p10": sw["p10"], "warship_p90": sw["p90"],
            "sar_recorded": {"peak_dvv_db": f.get("peak_dvv_db"), "peak_dvh_db": f.get("peak_dvh_db")},
            "clues": sorted(set(clues)), "hard_to_judge": hard,
            "est1_n_mode": f.get("n_mode"), "est1_warship_mode": f.get("warship_mode"),
        })
    return {
        "warship": dist_stats(tot_w), "warship_all": dist_stats(tot_wa), "ships": dist_stats(tot_s),
        "by_sector": {s: {"warship": dist_stats(v[1]), "warship_all": dist_stats(v[2]), "ships": dist_stats(v[0])}
                      for s, v in sectors.items()},
        "c_mean": round(float(np.mean([d["c_mean"] for d in details])), 2) if details else None,
        "clues": clues_count, "stretches": details,
        "hard": {"stretches": hard_n, "warship_mean": round(hard_mean, 1)},
        "warship_dist": [round(float(x), 4) for x in tot_w / tot_w.sum()],
    }


def _float(x):
    try:
        return float(x) if x not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _mask_tag(r: dict) -> str:
    return r.get("mask_version") or ""


def pairs_of(rows: list[dict]) -> dict:
    """pair_id per (site, time, mask) from the rows, or the same rule as sat/run.py when empty."""
    if any(r.get("pair_id") for r in rows):
        return {(r["site_id"], r["acquired_utc"], _mask_tag(r)): r["pair_id"] for r in rows if r.get("pair_id")}
    from .run import orbit_pairs
    return orbit_pairs(rows)


def site_context(out: Path, sid: str, cfg: dict | None) -> "Site":
    """Site lookups from sites.json: latitude for the metric projection (quay.est2_lat0, else the centre;
    Zhanjiang keeps 21.2), the sectors and their roles. No entry: Zhanjiang's defaults (A / B, 21.2)."""
    if cfg is None:
        return Site(sid, load_sections(out, sid), load_colours(out, sid))
    from .sectors import site_sectors
    q = cfg.get("quay") or {}
    lat0 = q.get("est2_lat0", cfg.get("center_lat"))
    if lat0 is None and cfg.get("bbox"):
        lat0 = (float(cfg["bbox"][1]) + float(cfg["bbox"][3])) / 2
    secs = site_sectors(cfg)
    explicit = any(sc.get("role") for sc in (cfg.get("sectors") or [])) or (cfg.get("sector_rest") or {}).get("role")
    # Zhanjiang (no explicit role): None = the old rule (A naval, the rest other)
    sectors = [{"id": x["id"], "role": x["role"] if explicit else None} for x in secs] or None
    st = Site(sid, load_sections(out, sid), load_colours(out, sid, q.get("label_freeze_utc")),
              float(lat0) if lat0 is not None else 21.2, sectors)
    st.shared = (cfg.get("layout") or "shared") == "shared"
    return st


def build(out: Path, quay_rows: list[dict] | None = None, ship_rows: list[dict] | None = None,
          pairs: dict | None = None, sites: list[dict] | None = None) -> dict:
    """Recompute est-2 for every quay scene from stored files. Sites with the shared layout (Zhanjiang)
    go to quay_est2.csv and quay_est2.json as before; sites with ``layout: per_site`` to
    quay_est2/<site>.csv and quay_est2/<site>.json."""
    cfg = {s["id"]: s for s in (sites or [])}
    rows = quay_rows if quay_rows is not None else read_csv(out / "quay_counts.csv")
    ship_rows = ship_rows if ship_rows is not None else read_csv(out / "ship_counts.csv")
    inc_of = {(r["site_id"], r["acquired_utc"]): r.get("incidence_deg") for r in ship_rows}
    inc_med = site_incidence_medians(ship_rows)
    pairs = pairs if pairs is not None else (pairs_of(rows) if rows else {})
    feats = load_features(out)
    by_scene: dict = {}
    from . import berths   # berth-1: only stretches on a berth line, past scenes included (est-2 is recomputed)
    for f in feats:
        nv = berths.naval_active(f["site_id"], f.get("acquired_utc") or "")   # naval-1: the variant from NAVAL_SINCE
        if not berths.feature_ok(berths.for_site(cfg.get(f["site_id"]) or {"id": f["site_id"]}, naval=nv), f, f["coords"]):
            continue
        by_scene.setdefault((f["site_id"], f["acquired_utc"], f.get("mask_version") or ""), []).append(f)
    sites: dict = {}
    out_rows, scenes = [], []
    rows = sorted(rows, key=lambda r: (r["site_id"], r["acquired_utc"]))
    by_pid: dict = {}
    for r in rows:
        pid = pairs.get((r["site_id"], r["acquired_utc"], _mask_tag(r))) or ""
        if pid:
            by_pid.setdefault(pid, []).append(r)
    for r in rows:
        sid = r["site_id"]
        if sid not in sites:
            sites[sid] = site_context(out, sid, cfg.get(sid))
        key = (sid, r["acquired_utc"], _mask_tag(r))
        segs = by_scene.get(key, [])
        pid = pairs.get(key) or ""
        partner = None
        for pr in by_pid.get(pid, []):
            if pr["acquired_utc"] != r["acquired_utc"]:
                partner = (pr, by_scene.get((sid, pr["acquired_utc"], _mask_tag(pr)), []))
        inc = inc_of.get((sid, r["acquired_utc"]))
        try:
            inc = float(inc) if inc not in (None, "") else None
        except ValueError:
            inc = None
        inc_src = "scene" if inc is not None else ""
        if sid not in INCIDENCE_BY_ORBIT:   # a site without a fixed table (not Zhanjiang): never leave the angle out silently
            if inc is None and (sid, str(r.get("relative_orbit"))) in inc_med:
                inc, inc_src = inc_med[(sid, str(r.get("relative_orbit")))], "site_orbit_median"
            elif inc is None:
                inc_src = "midpoint"   # toward_mu(None): the middle of the 32 and 45 deg means
            if partner is not None and _float(partner[0].get("incidence_deg")) is None:
                pi = _float(inc_of.get((sid, partner[0]["acquired_utc"])))
                pi = pi if pi is not None else inc_med.get((sid, str(partner[0].get("relative_orbit"))))
                partner = ({**partner[0], "incidence_deg": pi}, partner[1])
        with site_calibration(sid):
            e = estimate_scene(r, segs, sites[sid], partner, inc)
        cl = e["clues"]
        st = [d for d in e["stretches"]]
        ab = sites[sid].sector_ids if (sites[sid].shared and len(sites[sid].sector_ids) == 2) else []  # old A / B
        sa = e["by_sector"][ab[0]] if ab else {"warship": {}, "warship_all": {}}
        sb = e["by_sector"][ab[1]] if ab else {"warship": {}, "warship_all": {}}
        out_rows.append({
            "site_id": sid, "acquired_utc": r["acquired_utc"], "relative_orbit": r.get("relative_orbit"),
            "mask_version": r.get("mask_version"), "est2_version": EST2_VERSION, "in_sample": r.get("in_sample", ""),
            "pair_id": pid, "segments": len(segs),
            "warship_median": e["warship"]["median"], "warship_p10": e["warship"]["p10"], "warship_p90": e["warship"]["p90"],
            "warship_mean": e["warship"]["mean"],
            "a_median": sa["warship"].get("median"), "a_p10": sa["warship"].get("p10"),
            "a_p90": sa["warship"].get("p90"),
            "b_median": sb["warship"].get("median"), "b_p10": sb["warship"].get("p10"),
            "b_p90": sb["warship"].get("p90"),
            "warship_all_median": e["warship_all"]["median"], "warship_all_p10": e["warship_all"]["p10"],
            "warship_all_p90": e["warship_all"]["p90"],
            "a_all_median": sa["warship_all"].get("median"), "a_all_p10": sa["warship_all"].get("p10"),
            "a_all_p90": sa["warship_all"].get("p90"),
            "b_all_median": sb["warship_all"].get("median"), "b_all_p10": sb["warship_all"].get("p10"),
            "b_all_p90": sb["warship_all"].get("p90"),
            "ships_median": e["ships"]["median"], "ships_p10": e["ships"]["p10"], "ships_p90": e["ships"]["p90"],
            "c_mean": e["c_mean"] if e["c_mean"] is not None else "",
            "used_depth": cl.get("depth", 0) + cl.get("depth_censored", 0), "used_db_line": cl.get("db_line", 0),
            "used_pair": cl.get("pair", 0), "used_s2_colour": cl.get("s2_colour", 0) + cl.get("s2_colour_owner", 0), "smear_discounted": cl.get("smear", 0),
            "face_from_sections": cl.get("face_sections", 0), "no_face": sum(1 for d in st if not d["face"]),
            "hard_stretches": e["hard"]["stretches"], "hard_warship_mean": e["hard"]["warship_mean"],
            "est1_warship_mode": r.get("est_warship_mode", ""), "est1_warship_p10": r.get("est_warship_p10", ""),
            "est1_warship_p90": r.get("est_warship_p90", ""),
            "incidence_deg": inc, "incidence_source": inc_src, "incidence_extrapolated": incidence_extrapolated(inc),
        })
        scenes.append({"site_id": sid, "acquired_utc": r["acquired_utc"], "relative_orbit": r.get("relative_orbit"),
                       "pair_id": pid or None, "incidence_deg": inc, "incidence_source": inc_src,
                       "incidence_extrapolated": incidence_extrapolated(inc), "in_sample": r.get("in_sample", ""),
                       "warship": e["warship"], "warship_all": e["warship_all"], "ships": e["ships"], "by_sector": e["by_sector"],
                       "warship_dist": e["warship_dist"], "hard": e["hard"],
                       "clues": {CLUE_NAMES.get(k, k): v for k, v in sorted(cl.items())},
                       "est1": {"all_mode": r.get("est_mode"), "warship_mode": r.get("est_warship_mode"),
                                "warship_p10": r.get("est_warship_p10"), "warship_p90": r.get("est_warship_p90"),
                                "a_mode": r.get("est_a_mode"), "b_mode": r.get("est_b_mode")},
                       "stretches": e["stretches"]})
    per_site = {sid for sid, c in cfg.items() if c.get("layout") == "per_site"}
    shared_rows = [x for x in out_rows if x["site_id"] not in per_site]
    shared_scenes = [{k: v for k, v in x.items() if k not in SCENE_PER_SITE_KEYS}
                     for x in scenes if x["site_id"] not in per_site]   # Zhanjiang's file keeps its keys
    if shared_rows or not per_site:
        write_csv(out / "quay_est2.csv", shared_rows, CSV_FIELDS)
        doc = {"version": EST2_VERSION, "status": STATUS, "settings": settings(), "scenes": shared_scenes}
        atomic.write_text(out / "quay_est2.json", json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n")
    for sid in sorted(per_site):
        rows_s = [x for x in out_rows if x["site_id"] == sid]
        if not rows_s:
            continue
        ci = calib_info(sid)
        src = ci["calib_source"]
        wi = weights_info(sid)
        for x in rows_s:
            x.update(calib_source=src, calib_n=ci["calib_n"], calib_label=ci["calib_label"], weights_version=wi["version"], weights_status=wi["status"],
                     weights_conf_level="" if wi["conf_level"] is None else wi["conf_level"], weights_conf=wi["w_conf"])
        write_csv(out / "quay_est2" / f"{sid}.csv", rows_s, CSV_FIELDS + PER_SITE_EXTRA)
        doc = {"version": EST2_VERSION, "site_id": sid, "calib_source": src, "calib_note": CALIB_SOURCE_NOTE[src],
               "calib_n": ci["calib_n"], "calib_label": ci["calib_label"],
               "weights": wi,
               "status": f"{CALIB_SOURCE_NOTE[src]}。{STATUS}", "settings_file": "quay_est2.json（settings）",
               "sectors": [{"id": k, "role": v} for k, v in sites[sid].roles.items()],
               "scenes": [{**x, "calib_source": src, "calib_label": ci["calib_label"], "weights_version": wi["version"], "weights_status": wi["status"]}
                          for x in scenes if x["site_id"] == sid]}
        atomic.write_text(out / "quay_est2" / f"{sid}.json", json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n")
    for x, r in zip(scenes, out_rows):
        x["calib_source"] = calib_source(x["site_id"])  # after writing: Zhanjiang's file keeps its keys
        # after writing too (the files keep their keys): the scene's mask version, so a scene counted with two mask
        # versions is told apart by run.Store.save_sectors (rows without one are v1, as run.row_mask_tag)
        x["mask_version"] = r.get("mask_version") or f"{x['site_id']}-land-v1"
    return {"rows": out_rows, "scenes": scenes}


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    """Atomic (sat/atomic.py): a failure midway leaves the old file."""
    atomic.write_csv(path, rows, fields)


# --- check against the S2 labels (not a calibration) ----------------------------------------------
def label_check(out: Path, site_id: str = "ZJG") -> dict:
    """Columns abreast of est-2 (and est-1's cols_hint) against the automatic S2 labels' c, on the
    S1 re-fetch of #5 (labels/<site>-s2-s1-match.csv): S2 days before FREEZE_UTC, status ok, both
    occupied. A check only: the labels are automatic and unverified, and nothing is tuned on them."""
    rows = [r for r in read_csv(out / "labels" / f"{site_id}-s2-s1-match.csv")
            if r.get("s2_date", "") < FREEZE_UTC and r.get("s2_status") == "ok" and r.get("s1_occupied") == "1"]
    secs = {x["section_id"]: _xy(x["coords"], 21.2) for x in load_sections(out, site_id)}
    toward_occ: dict = {}
    for r in rows:
        if r.get("face_look") == "toward":
            toward_occ.setdefault((r["s1_acquired_utc"], r["section_id"].split(":")[0]), []).append(r["section_id"])
    tab = {f: {} for f in ("all", "toward", "along", "away")}
    tab_e1: dict = {}
    s2_empty: dict = {}
    n_used = 0
    for r in rows:
        face = r.get("face_look") or ""
        place = place_of(r.get("sector"), r.get("kind"))
        inc = INCIDENCE_BY_ORBIT.get(site_id, {}).get(str(r.get("relative_orbit")))
        d = r.get("s1_depth_m")
        l1, _ = depth_like(float(d) if d else None, face, inc, DEPTH_LIMIT_M)
        l2, _ = db_like(r.get("s1_db_line_m") or None, face)
        pc = c_posterior(place, [l1, l2])
        c2 = int(np.argmax(pc)) + 1
        way = r["section_id"].split(":")[0]
        smear = face == "away" and r.get("kind") == "pier" and any(
            r["section_id"] in secs and o in secs and float(_min_dist(secs[r["section_id"]], secs[o]).min()) <= SMEAR_MAX_M
            for o in toward_occ.get((r["s1_acquired_utc"], way), []))
        if r.get("s2_occupied") != "1":
            k = "smear" if smear else "no_smear"
            s2_empty[k] = s2_empty.get(k, 0) + 1
            continue
        s2c = r.get("s2_c") or ""
        if s2c not in ("1", "2", "3"):
            continue
        n_used += 1
        for f in ("all", face):
            if f in tab:
                tab[f].setdefault(s2c, {}).setdefault(str(c2), 0)
                tab[f][s2c][str(c2)] += 1
        h = r.get("s1_cols_hint") or "-"
        tab_e1.setdefault(s2c, {}).setdefault(h, 0)
        tab_e1[s2c][h] += 1

    def agree(t):
        n = sum(sum(v.values()) for v in t.values())
        a = sum(t.get(c, {}).get(c, 0) for c in ("1", "2", "3"))
        return {"n": n, "agree": a, "share": round(a / n, 3) if n else None}

    ones = sum(tab["all"].get("1", {}).values())
    return {"rows": n_used, "always_one": {"n": n_used, "agree": ones, "share": round(ones / n_used, 3) if n_used else None},
            "est2": tab, "est2_agree": {f: agree(t) for f, t in tab.items()},
            "est1_cols_hint": tab_e1, "est1_agree": agree(tab_e1), "s1_occupied_s2_empty": s2_empty,
            "note": "S2 ラベルは自動・未確認。確認のための表で、較正には使っていない"}


# --- description ----------------------------------------------------------------------------------
def _limits_calib(c: dict) -> list[str]:
    lab, ev, fit = c.get("labels", {}), c.get("evaluation", {}), c.get("fit", {})
    bc, ac = ev.get("before", {}).get("columns", {}), ev.get("after_cv", {}).get("columns", {})
    bo, ao = ev.get("before", {}).get("occupied", {}), ev.get("after_cv", {}).get("occupied", {})
    hw = fit.get("hard_ways", {})
    sm, sh = fit.get("smear", {}), c.get("shrinkage", {})
    hw_counts = "・".join(f"{v['cannot_judge']}／{v['answered']}" for v in hw.values())

    def pct(k, n):  # from the counts (the shares in the file are already rounded)
        return f"{100 * k / n:.0f}%" if k is not None and n else "—"

    return [
        (f"較正 1 回目（#7）：所有者 1 人が Sentinel-2 の 10 m 自然色で目で確かめたラベル（判断できた {lab.get('verified')} 区間×日、"
         f"判断できない {lab.get('cannot_judge')}）で、列数の奥行きの平均・σ、にじみの割り引き、S2 の色の LR を見直した。"
         "目視の正しさ自体は確かめておらず、10 m 画素では 1 列か 2 列か・灰か白かを誤り得る"),
        ("較正したのは奥行きの平均・σ・にじみ・色の LR だけ。π（区画・長さごとの軍艦の割合）・κ・列数の事前分布・長さの分け方は仮置きのまま（二回反射の線は #8 で較正したが重み 0）。"
         "軍艦かどうかの正解は無く、π と色の LR は確かめられていない"),
        (f"列数の較正に使えたのは {lab.get('column_rows')} 件（人の列数と S1 の奥行きの組、大半が軌道 157 のレーダー向きの面）と少ない。"
         "反対向き・沿う面の 2・3 列と軌道 84 は 0〜1 件で、全体のずれ"
         f"（{fit.get('depth', {}).get('offset')} m）を足した仮置き値に近いまま。日付ごとの交差検証で、列数の一致率は "
         f"{pct(bc.get('agree'), bc.get('n'))}→{pct(ac.get('agree'), ac.get('n'))}（{bc.get('n')} 件）、占有の一致率は "
         f"{pct(bo.get('agree'), bo.get('n'))}→{pct(ao.get('agree'), ao.get('n'))}（{bo.get('n')} 件。上がった分はにじみの割り引きの "
         f"{sm.get('n')} 行から来ており、それ以外の行の判定は較正の前後で同じ）"),
        (f"にじみの割り引き（本当に船である確率）{SMEAR_P_REAL:g} は、該当する S1 占有 {sm.get('n')} 件のうち人が船を見た {sm.get('seen')} 件に基づき、"
         f"擬似件数 {sh.get('smear_pseudo_n', 5):g} で仮置き {PH_SMEAR_P_REAL:g} 側へ縮めた値。件数が少なく、確かな値ではない"),
        ("人の判定は S2 の時刻（03 時台 UTC）のもので、S1 とは −40.5〜+79.4 時間ずれる。その間の入出港を含んだまま較正しており、"
         "奥行き・にじみ・占有の値はどちら向きにも偏り得る（S2 の後に入港すれば人は「いない」・S1 は「いる」、出港すればその逆）"),
        ("S2 の色は 10 m では灰と白（海警・白い船体）を分けられないとみなし「無彩色」にまとめた。LR は上限（無彩色 1.5、強い色 0.3）を置き、"
         "自動の判定は人との一致の割合で 1 に近づけた。所有者が確かめた行は人の色を使う"),
        (f"OSM の線 {'・'.join(hw)} は人の目でも判断できない区間×日が多い（{hw_counts}）。"
         f"規則：人が答えた行が {sh.get('hard', {}).get('min_answers', 5)} 件以上で、その {100 * sh.get('hard', {}).get('cannot_share', 0.5):.0f}% 以上が「判断できない」の線"
         "（971239820 は 5 件でちょうど下限。件数が増えれば外れることがある）。"
         "est-2 の値は変えず、区間に hard_to_judge、撮影ごとに hard_stretches（区間の数）・hard_warship_mean（その区間の 60 m 以上の軍艦の期待値）として注記する"),
    ]


def _db_limit(c: dict) -> str:
    f = (c.get("fit") or {}).get("db_line")
    e = (c.get("evaluation") or {}).get("db_line")
    if not f or not e:
        return "外側の二回反射の線は重み 0（記録だけ）。#5 の S1 の実測（大半 5〜14 m）が仮置きの平均（22／42／62 m）と合わない"
    t = {x["c"]: x for x in f["table"]}
    w0, ne = e["weight_0"], e["nested"]
    rng = "、".join(f"{c} 列 {t[c]['n']} 件 {t[c]['min_m']:.0f}〜{t[c]['max_m']:.0f} m（中央値 {t[c]['median_m']:.0f}）" for c in (1, 2, 3))
    head = (f"外側の二回反射の線（#8）：レーダー向きの面の {f['n']} 件（{rng}）で列ごとの対数正規（幾何平均 "
            f"{'／'.join(f'{m:g}' for m in c['params']['db_line']['mean_m'])} m、σ(ln) {f['sd_log']}）を当てた。"
            f"1 列は狭くまとまるが、2 列の下の方（最小 {t[2]['min_m']:.0f} m）は 1 列（最大 {t[1]['max_m']:.0f} m）と重なる。奥行きとの相関は全体 {f['corr_depth_all']}、列の中でも {f['corr_depth_within_c']} で、"
            f"同じ船を二重に数える分があるため重みの上限を {f['max_weight']:g} とした。日付ごとの交差検証（重みも内側で選ぶ）で、重み 0 に対し"
            f"列数の一致 {w0['agree']}→{ne['agree']}／{w0['n']} 件、期待値の合計 {w0['sum_c_expected']}→{ne['sum_c_expected']}（人 {w0['sum_c_owner']}）、"
            f"ブライア {w0['brier']}→{ne['brier']}、対数スコア {w0['log_score']}→{ne['log_score']}。")
    if e.get("improved"):
        return head + f"改善したため重み {c['params']['db_line']['weight']:g} を採った。件数が少なく、10-26 の S1 は較正データに入っている（標本内）"
    return head + ("改善しないため重み 0（記録だけ）のまま据え置いた。件数が少なく（同じ日の隣り合う区間が同じ値を持つ組もある）、"
                   "10-26 の S1 は較正データに入っている（標本内）")


LIMITS_PH = [
    "値はすべて仮置き・較正前（司令部の 1 次元模擬と仮置きの値）。正解データ（人の目で確認したラベル）での較正は #7 で行う",
]
LIMITS = (_limits_calib(CALIB) if _P else LIMITS_PH) + [
    "隻数の 80% 区間はモデル内の区間（このモデルと設定値が正しいとしたときの p10〜p90）で、実数がこの区間に入る確率ではない",
    ("「軍艦の可能性が高い船」は、各隻を区画・長さ・S2 の色から求めた確率 P で軍艦として引いた数の分布（P の閾値で数えたものではない）。"
     "見出しの数は 60 m 以上の船に限り、60 m 未満（022 型ミサイル艇など）を含む全長の数は内訳として別の列（*_all_*）に出す。艦種・所属は分からない。民間船・作業船も確率つきで入る"),
    "AIS は使っていない（m_AIS＝0）：湛江の軍港は aisstream の受信網の外で、試行で 0 隻だった。軍艦は AIS を出さないことも多い",
    ("S2 の色は船体の色だけを使い（所有者が確かめた行は人の色、それ以外は自動判定）、時刻差に応じて κ で弱める。前後 96 時間以内に S2 の晴れの日が無い撮影の色は 0（使わない）"
     if _P else "S2 の色は自動判定（#5、未確認）の船体の色だけを使い、時刻差に応じて κ で弱める。前後 96 時間以内に S2 の晴れの日が無い撮影の色は 0（使わない）"),
    "2026-10-27 以降の S2 の日の色・ラベルは入力にも較正にも使わない（標本外として凍結）",
    (_db_limit(CALIB) if _P else "外側の二回反射の線は #7 の較正まで重み 0（記録だけ）。#5 の S1 の実測（大半 5〜14 m）が仮置きの平均（22／42／62 m）と合わないため"),
    ("S2 の自動ラベルの占有・列数（#5）は推定の入力に使っていない。所有者が確かめたラベルは較正（奥行き・にじみ・色）に使い、同じラベルでの評価は日付ごとの交差検証で出した"
     if _P else "S2 ラベルの占有・列数（#5、自動・未確認）は推定の入力にも正解にも使っていない（列数の一致表は確認のためだけ）"),
    "SAR の明るさ（ΔVV・ΔVH）は記録だけで判定に使っていない",
    "軌道の組（36 時間以内）の間の入出港は無いものとしている",
    ("区間どうしは独立と仮定（同じ桟橋の区間の相関を入れていない）ので、合計の 80% 区間は実際より狭く出やすい。"
     "est-1 の「60 m 以内のまとまり」のにじみの割り引きは入れていない（反対向きの面のにじみだけ割り引く）"),
    ("2026-10-26 以前の撮影は quay-v1 の閾値の調整に使った標本内の値。10-26 の S1 は S2 の 10-23 と組んで #7 の較正データ（奥行き・にじみ）にも入っている"
     if _P else "2026-10-26 以前の撮影は quay-v1 の閾値の調整に使った標本内の値"),
    "数えられない区間（常時占有・OSM に無い岸壁）は est-1 と同じく入らない",
]


def settings() -> dict:
    return {
        "version": EST2_VERSION,
        "status": STATUS,
        "inputs": "quay_counts.csv と quay/YYYY-MM.geojson（取得済みの S1）、labels/ の S2 区間の線と船体の色（取得済み）。新たな取得はしない（PU 0）",
        "columns_abreast": {
            "c": "列数 c∈{1,2,3}（横抱き）を隠れ変数とする",
            "prior": {PLACE_NAMES[k]: list(v) for k, v in PRIOR_C.items()},
            "depth_mean_m": {**{FACE_NAMES[k]: list(v) for k, v in DEPTH_MU.items()},
                              "レーダー向き・軌道 157（入射約 45°）": list(TOWARD_MU[45.0]),
                              "レーダー向き・軌道 84（入射約 32°）": list(TOWARD_MU[32.0])},
            "depth_sd_m": DEPTH_SD_M,
            "depth_limit_m": f"{DEPTH_LIMIT_M:g}（feat-1 の前の記録は {DEPTH_LIMIT_OLD_M:g}）。上限に達した奥行きは「以上」として扱う",
            "db_line_form": DB_FORM,
            "db_line_mean_m": list(DB_MU),
            **({"db_line_sd_log": DB_SD_LOG} if DB_FORM == "lognormal" else {"db_line_sd_m": DB_SD_M}),
            "db_line_weight": DB_WEIGHT,
            "placeholder_db_line_mean_m": list(PH_DB_MU), "placeholder_db_line_sd_m": PH_DB_SD_M,
            "placeholder_depth_mean_m": {"反対向き": list(PH_DEPTH_MU["away"]), "沿う": list(PH_DEPTH_MU["along"]),
                                         "レーダー向き・軌道 157（入射約 45°）": list(PH_TOWARD_MU[45.0]),
                                         "レーダー向き・軌道 84（入射約 32°）": list(PH_TOWARD_MU[32.0])},
            "placeholder_depth_sd_m": PH_DEPTH_SD_M,
            "db_line_note": (("#8 で人の列数に合わせて較正（列ごとの対数正規、平均は幾何平均、重みは尤度のべき）。"
                              + ("日付ごとの交差検証で重み 0 より改善しなかったため重み 0・記録だけ。" if DB_WEIGHT == 0 else f"交差検証で改善したため重み {DB_WEIGHT:g}。")
                              + "詳細は calibration.evaluation.db_line と calibration.db_line。区間ごとの値は quay_est2.json の db_line_m、使えた区間の数は used_db_line"
                              "（2026-10 の保存済みの撮影は feat-1 の前で db_line_m が無く、used_db_line は 0）") if _DB else
                             ("重み 0・記録だけ（区間ごとの値は quay_est2.json の db_line_m、使えた区間の数は used_db_line）。"
                              "#5 の S1 の実測は大半が 5〜14 m で、仮置きの平均 22／42／62 m と合わない。平均・σ は将来の較正用の仮置き")),
            "pair": "軌道の組（pair_id）があれば、同じ面のもう一方の撮影の尤度も掛ける",
            "smear": (f"反対向きの面の占有で、同じ桟橋（同じ OSM の線）のレーダー向きの面が {SMEAR_MAX_M:g} m 以内で同じ撮影で占有のとき、"
                      f"本当に船である確率を {SMEAR_P_REAL:g} とする（それ以外は 0 隻）"),
            "face": "feat-1 の face_look。無ければ S2 区間（同じ OSM の線）の法線とレーダーの見る方位から cosφ を出し、|cosφ|＞0.5 で向き・反対向き",
        },
        "warship": {
            "formula": "logit P＝logit π(区画, 長さ)＋0.5·κ·ln LR_S2（欠けた手がかりは 0）",
            "pi": {PLACE_NAMES[k]: dict(zip(("60 m 未満", "60〜100 m", "100 m 以上"), v)) for k, v in PI.items()},
            "length": f"1 隻の長さ＝(区間長−{LENGTH_TRIM_M:g} m−(k−1)×{GAP_M:g} m)／k（k＝quay-v1 の片の数）、N(・, {LEN_SD_M:g} m) で 3 階級に分ける",
            "zone_limits": ("大型艦だけが着く岸壁（sat/quay_zones.json の zone に ship_min_m・raft_max を書いた所。2026-12-15：湛江の新しい大桟橋 P6、"
                            "楡林の区画 A4 の空母の大突堤 CV）では、k を (区間長−20 m＋25 m)／(ship_min_m＋25 m) の切り捨て（最小 1）までにし、"
                            "横並び c を raft_max までに切る（1 隻の大型艦の明るい所の谷で片が分かれる・幅を横並びと読むのを防ぐ）。"
                            "上限は区間ごとに効く。raft_max 1 の所では横抱きの 2 隻目を数えない。est-1（試行）は k の上限だけで、横並びの上限は入れていない"),
            "s2_lr": S2_LR,
            "s2_lr_owner": S2_LR_OWNER or None,
            "s2_lr_placeholder": PH_S2_LR,
            "kappa": {"8 時間以内": 0.85, "24 時間以内": 0.6, "48 時間以内": 0.4, f"それ以上（{S2_MAX_H:g} 時間まで）": KAPPA_FAR},
            "s2_window": f"S1 の撮影の前後 {S2_MAX_H:g} 時間（#5 の突き合わせと同じ 4 日）以内の最も近い S2 の晴れの日。それより離れた日の色は使わない",
            "sar": "記録だけ", "ais": "使わない（m_AIS＝0）",
        },
        "count": ("区間ごとに c×k 隻を置き、各隻を確率 P で軍艦として引いた数の分布（P の閾値で数えたものではない）。"
                  "見出しの数（warship_*、a_*、b_*）は 60 m 以上の軍艦として引いた数（P60＝60〜100 m と 100 m 以上の階級だけの確率）、"
                  "内訳の warship_all_*・a_all_*・b_all_* は 60 m 未満を含む全長の軍艦（湛江には 022 型ミサイル艇（約 43 m）など 60 m 未満の軍艦もいる）。"
                  "区画・地点は畳み込み。中央値とモデル内 80% 区間（p10〜p90）"),
        "limits": LIMITS,
        "accuracy": ("2026-10-27 以降の撮影を標本外として凍結。較正 1 回目の評価（同じラベルでの日付ごとの交差検証）は calibration.evaluation。"
                     "80% 区間の的中率は軍艦の正解が無く、まだ出せない" if _P else
                     "2026-10-27 以降の撮影を標本外として凍結。列数の混同行列・80% 区間の的中率・ブライアスコアは #7（人の目で確認したラベル約 100 区間）"),
        "calibration": ({"version": CALIB.get("version"), "file": "sat/quay_est2_calib.json", "labels": CALIB.get("labels"),
                         "params": CALIB.get("params"), "depth_table": CALIB.get("fit", {}).get("depth", {}).get("table"),
                         "smear": CALIB.get("fit", {}).get("smear"), "colour": CALIB.get("fit", {}).get("colour"),
                         "db_line": CALIB.get("fit", {}).get("db_line"),
                         "hard_ways": CALIB.get("fit", {}).get("hard_ways"), "shrinkage": CALIB.get("shrinkage"),
                         "evaluation": CALIB.get("evaluation"), "auto_vs_owner": CALIB.get("auto_vs_owner")} if _P else None),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="est-2 from the stored quay files (no fetch)")
    ap.add_argument("--out", default="docs/data/sat")
    ap.add_argument("--check", action="store_true", help="print the column check against the S2 labels")
    a = ap.parse_args(argv)
    out = Path(a.out)
    r = build(out)
    from . import quay_ports
    quay_ports.safe_write(out)          # the map's one file of the per-port tables (as the daily run)
    for x in r["rows"]:
        print(x["acquired_utc"], x["relative_orbit"], "A", x["a_median"], f"({x['a_p10']}-{x['a_p90']})",
              "B", x["b_median"], f"({x['b_p10']}-{x['b_p90']})", "total", x["warship_median"],
              f"({x['warship_p10']}-{x['warship_p90']})", file=sys.stderr)
    if a.check:
        print(json.dumps(label_check(out), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
