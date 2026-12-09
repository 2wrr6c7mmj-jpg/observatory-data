"""Open-sea monitoring (ocean/monitor.py, ocean-monitor-2). No network: fake OData, Process API and Overpass;
the classes are checked on the October 40 m wide results (probe/ocean-cfar-wide-ops3, 2026-10-31T03:37Z)."""
from __future__ import annotations

import csv
import json
import re
import tempfile
import unittest
import urllib.parse
from argparse import Namespace
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    import numpy as np
except ImportError:  # pragma: no cover
    np = None

if np is not None:
    from ocean import cfar_probe as cp
    from ocean import coverage_probe as covp
    from ocean import monitor as m
    from ocean import wide
    from sat import cdse
    from sat.grid import Grid
    from tests.test_ocean_modes import Fake, Pacer, overpass
else:  # collection runners have no numpy: the module must still import so the classes below can be skipped
    Fake = object

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "tests" / "fixtures" / "ocean_monitor" / "wide-2026-10-31T03-37-19Z.json"
NOW = datetime(2026, 10, 30, 19, 41, tzinfo=timezone.utc)
CREDIT = "Contains modified Copernicus Sentinel data 2026"


def product(sat: str, start: datetime, rel: int, direction: str, ring, absn: int = 5000, cog: bool = True) -> dict:
    s, e = start.strftime("%Y%m%dT%H%M%S"), (start + timedelta(seconds=25)).strftime("%Y%m%dT%H%M%S")
    name = f"S1{sat}_IW_GRDH_1SDV_{s}_{e}_{absn:06d}_0ABCDE_1234" + ("_COG.SAFE" if cog else ".SAFE")
    return {"Id": name, "Name": name, "ContentDate": {"Start": start.strftime("%Y-%m-%dT%H:%M:%S.000000Z")},
            "PublicationDate": (start + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%S.000000Z"),
            "GeoFootprint": {"type": "Polygon", "coordinates": [ring]},
            "Attributes": [{"Name": "orbitDirection", "Value": direction}, {"Name": "relativeOrbitNumber", "Value": rel}]}


def box(w, s, e, n):
    return [[w, s], [e, s], [e, n], [w, n], [w, s]]


def odata(products: list[dict], calls: list | None = None):
    def get(url):
        if calls is not None:
            calls.append(url)
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["$filter"][0]
        t0 = covp.parse_time(re.search(r"ge (\S+)", q).group(1))
        t1 = covp.parse_time(re.search(r"lt (\S+)", q).group(1))
        return {"value": [p for p in products if t0 <= covp.parse_time(p["ContentDate"]["Start"]) < t1]}
    return get


def small_config(tmp: Path, **kw) -> Path:
    cfg = m.load_config()
    cfg["areas"] = [
        {"id": "T", "name": "every pass", "bbox": [124.0, 25.0, 124.4, 25.4], "priority": 1, "mode": "every_pass",
         "enabled": True, "min_revisit_days": 4, "min_eff": 0.3, "pu_month_cap": 500, "orbits": "C171"},
        {"id": "M", "name": "monthly", "bbox": [124.4, 25.0, 124.8, 25.4], "priority": 3, "mode": "monthly",
         "enabled": True, "min_eff": 0.3, "pu_month_cap": 500, "orbits": "C171"},
        {"id": "X", "name": "disabled", "bbox": [124.0, 25.4, 124.4, 25.8], "priority": 2, "mode": "every_pass",
         "enabled": False, "min_eff": 0.3, "pu_month_cap": 0},
    ]
    cfg.update(kw)
    p = tmp / "monitor.json"
    p.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    return p


def run_args(tmp: Path, config: Path, **kw) -> Namespace:
    base = dict(config=config, out=tmp / "monitor", report_dir=tmp / "report", usage=tmp / "usage.csv", sat_usage=[],
                other_usage=[], ports_usage=[], ocean_usage=[], budget_month="2026-10", ocean_cap=3500.0,
                global_cap=6000.0, global_margin=450.0, max_pu=400.0, max_minutes=10, lookback_days=None, dry_run=False)
    base.update(kw)
    return Namespace(**base)


class Client(Fake):
    def __init__(self):
        super().__init__([])


class Breaking(Client):
    """Process call number ``at`` spends its PU, then fails with ``exc`` (connection lost, SIGTERM)."""

    def __init__(self, at, exc):
        super().__init__()
        self.at, self.exc = at, exc

    def process(self, bbox, w, h, t0, t1, with_lia=True, upsampling="NEAREST"):
        if len(self.calls) + 1 == self.at:
            self.requests += 1
            self.processing_units += cdse.estimate_pu(w, h, 3)
            self.calls.append((w, h, upsampling))
            raise self.exc
        return super().process(bbox, w, h, t0, t1, with_lia, upsampling)


def csv_rows(path: Path) -> list[dict]:
    return list(csv.DictReader(path.read_text(encoding="utf-8").splitlines())) if path.exists() else []


@unittest.skipUnless(np is not None, "numpy not installed")
class ConfigTest(unittest.TestCase):
    def test_plan_b_areas_and_caps(self):
        cfg = m.load_config()
        on = {a["id"]: a for a in m.areas_in_order(cfg)}
        self.assertEqual(set(on), {"SENKAKU", "YNG", "MYK", "TWE_S", "SAKI_S", "TSM", "OKI", "BASHI", "HKS", "ZSN",
                                   "TWNE", "TWN", "TSN", "TSS", "TSW"})
        self.assertEqual({k for k, a in on.items() if a["mode"] == "monthly"}, set())
        caps = {k: a["pu_month_cap"] for k, a in on.items()}
        self.assertEqual(caps, {"SENKAKU": 150, "YNG": 600, "MYK": 650, "TWE_S": 600, "SAKI_S": 500, "TSM": 700, "OKI": 700,
                                "BASHI": 550, "HKS": 180, "ZSN": 550, "TWNE": 250, "TWN": 400, "TSN": 400, "TSS": 420,
                                "TSW": 350})
        self.assertEqual({k for k, a in on.items() if a.get("min_revisit_days") == 4},
                         {"YNG", "TWE_S", "TSM", "ZSN", "TWNE", "TWN", "TSN", "TSS", "TSW"})
        self.assertEqual([a["id"] for a in m.areas_in_order(cfg)][:3], ["SENKAKU", "YNG", "MYK"])
        off = {a["id"] for a in cfg["areas"] if not a.get("enabled")}
        self.assertEqual(off, set())
        self.assertEqual((on["BASHI"]["priority"], on["BASHI"]["mode"]), (2, "every_pass"))
        self.assertEqual(on["TWE_S"].get("min_area_share", cfg["min_area_share"]), 0.3)
        self.assertLessEqual(sum(caps.values()), 7000)  # the areas' caps fit in OCEAN_CAP (2026-11-02)
        self.assertEqual(cfg["pixel_m"], 40)

    def test_priority_area_sea_is_not_counted_twice(self):
        cfg = m.load_config()
        cells = m.area_cells(cfg, m.areas_in_order(cfg))
        # MYK (priority 1) and OKI (3) overlap at 127.0-127.2E 25.6-26.2N: that sea is MYK's
        self.assertTrue(cells["MYK"].contains(127.1, 25.9))
        self.assertFalse(cells["OKI"].contains(127.1, 25.9))
        self.assertTrue(cells["OKI"].contains(127.3, 25.9))
        # TWE_S (listed before BASHI) keeps the overlap 121.5-122.0E 21.8-22.0N
        self.assertTrue(cells["TWE_S"].contains(121.7, 21.9))
        self.assertFalse(cells["BASHI"].contains(121.7, 21.9))
        self.assertTrue(cells["BASHI"].contains(121.0, 21.0))
        # Taiwan's west coast (Changhua, Yunlin) is land in the planning cells of TSM
        self.assertLess(cells["TSM"].sea_all[cells["TSM"].cell_of(120.35, 23.45)], 0.5)


@unittest.skipUnless(np is not None, "numpy not installed")
class CatalogueTest(unittest.TestCase):
    def test_odata_products_become_acquisitions(self):
        t = datetime(2026, 10, 27, 9, 52, 8, tzinfo=timezone.utc)
        prods = [product("C", t, 171, "ASCENDING", box(122, 23, 125, 25)),
                 product("C", t, 171, "ASCENDING", box(122, 23, 125, 25), cog=False),     # the same product (not COG)
                 product("C", t + timedelta(seconds=25), 171, "ASCENDING", box(122, 24.8, 125, 26.8)),  # next slice
                 product("D", t + timedelta(hours=11), 105, "DESCENDING", box(121, 21, 122.5, 25))]
        calls = []
        acqs, by_id, n = m.catalogue([121, 21, 126, 27], t - timedelta(days=1), t + timedelta(days=1),
                                     get=odata(prods, calls), log=lambda x: None, sleep=lambda x: None)
        self.assertEqual(len(acqs), 2)
        self.assertEqual(acqs[0]["platform"], "sentinel-1c")
        self.assertEqual(acqs[0]["relative_orbit"], 171)
        self.assertEqual(acqs[0]["orbit_direction"], "ascending")
        self.assertEqual(len(acqs[0]["ids"]), 2)
        self.assertEqual(acqs[1]["orbit_direction"], "descending")
        self.assertEqual(acqs[0]["published_utc"], "2026-10-27T11:52:33Z")
        self.assertTrue(all("catalogue.dataspace.copernicus.eu/odata" in u for u in calls))
        self.assertTrue(all("_IW_GRDH_1SDV_" in urllib.parse.unquote(u) for u in calls))


@unittest.skipUnless(np is not None, "numpy not installed")
class DecideTest(unittest.TestCase):
    def setUp(self):
        self.cfg = m.load_config()
        self.area = {"id": "T", "bbox": [124.0, 25.0, 124.4, 25.4], "mode": "every_pass", "min_revisit_days": 4}
        self.cells = m.AreaCells(self.area)
        self.acq = {"acquired_utc": "2026-10-20T09:52:08Z"}

    def test_low_share_and_revisit(self):
        full = np.ones((self.cells.ny, self.cells.nx))
        part = np.zeros_like(full)
        part[:, :1] = 1.0   # a quarter of the area
        self.assertEqual(m.decide(self.area, self.cfg, self.cells, self.acq, part, [], "2026-10")[0], "low_share")
        self.assertEqual(m.decide(self.area, self.cfg, self.cells, self.acq, full, [], "2026-10")[0], "take")
        hist = [{"acquired_utc": "2026-10-17T21:51:00Z", "status": "ok"}]
        self.assertEqual(m.decide(self.area, self.cfg, self.cells, self.acq, full, hist, "2026-10")[0], "revisit")
        hist = [{"acquired_utc": "2026-10-15T21:51:00Z", "status": "ok"}]
        self.assertEqual(m.decide(self.area, self.cfg, self.cells, self.acq, full, hist, "2026-10")[0], "take")
        hist = [{"acquired_utc": "2026-10-18T21:51:00Z", "status": "skipped_revisit"}]
        self.assertEqual(m.decide(self.area, self.cfg, self.cells, self.acq, full, hist, "2026-10")[0], "take")

    def test_monthly_takes_unseen_cells_only(self):
        area = {**self.area, "mode": "monthly"}
        full = np.ones((self.cells.ny, self.cells.nx))
        seen = [[124.0 + 0.1 * i, 25.0 + 0.1 * j, 1.0] for j in range(4) for i in range(4)]
        hist = [{"acquired_utc": "2026-10-05T09:28:00Z", "status": "ok", "observed_cells": seen}]
        self.assertEqual(m.decide(area, self.cfg, self.cells, self.acq, full, hist, "2026-10")[0], "seen_this_month")
        v, cov0, _ = m.decide(area, self.cfg, self.cells, self.acq, full, hist[:0], "2026-10")
        self.assertEqual(v, "take")
        old = [{**hist[0], "acquired_utc": "2026-09-28T09:28:00Z"}]  # last month's look does not count
        self.assertEqual(m.decide(area, self.cfg, self.cells, self.acq, full, old, "2026-10")[0], "take")
        half = [{**hist[0], "observed_cells": seen[:8]}]
        v, cov0, _ = m.decide(area, self.cfg, self.cells, self.acq, full, half, "2026-10")
        self.assertEqual(v, "take")
        plan = m.plan_rects(self.cells, {**area, "min_eff": 0.3}, full, cov0, 1e9)
        self.assertTrue(plan)
        for p in plan:
            self.assertGreaterEqual(p["bbox"][1], 25.2 - 1e-9)  # only the northern (unseen) half is fetched


@unittest.skipUnless(np is not None, "numpy not installed")
class OctoberClassesTest(unittest.TestCase):
    """The classes and flags on the 710 cfar-v1 candidates of the October wide run (40 m)."""

    def setUp(self):
        self.cfg = m.load_config()
        fx = json.loads(FIXTURE.read_text(encoding="utf-8"))
        self.results = fx["results"]
        self.cands = [dict(zip(fx["fields"], r)) for r in fx["candidates"]]
        areas = m.areas_in_order(self.cfg)
        cells = m.area_cells(self.cfg, areas)
        for c in self.cands:
            r = next((r for r in self.results if r["acquired_utc"] == c["acquired_utc"]
                      and r["bbox"][0] <= c["lon"] <= r["bbox"][2] and r["bbox"][1] <= c["lat"] <= r["bbox"][3]), None)
            c["sea_state"] = m.sea_state(r["vv_median_db"], self.cfg) if r else None
            c["area"] = next((a["id"] for a in areas if cells[a["id"]].contains(c["lon"], c["lat"])), None)
            c["ambiguity_suspect"] = False
        self.by = {}
        for c in self.cands:
            self.by.setdefault((c["acquired_utc"], c["area"]), []).append(c)
        for v in self.by.values():
            m.clusters([c for c in v if not (c["near_coast"] or c["static"])], 500, 5)
            for c in v:
                c.setdefault("cluster", None)

    def count(self, key, cls):
        return sum(1 for c in self.by[key] if m.classify(c)[0] == cls)

    def test_strong_wind_pass_is_not_counted(self):
        # 2026-10-22 descending C105 off eastern Taiwan: VV median -7.75 dB (v1 141, v2 5 in the design)
        key = ("2026-10-22T21:51:23Z", "TWE_S")
        self.assertEqual(self.count(key, "A"), 0)
        self.assertEqual(sum(1 for c in self.by[key] if m.classify(c) == ("ref", "sea_state")), 57)

    def test_headline_needs_v1_high_and_v2_A(self):
        key = ("2026-10-15T09:52:08Z", "YNG")
        self.assertEqual(self.count(key, "A"), 21)
        for c in self.by[key]:
            if m.classify(c)[0] == "A":
                self.assertEqual((c["confidence"], c["v2_confidence"]), ("high", "A"))
                self.assertFalse(c["near_coast"] or c["static"] or c["edge"])
        self.assertEqual(self.count(("2026-10-15T09:52:08Z", "SENKAKU"), "A"), 3)

    def test_coast_and_low_are_reference_only(self):
        n = sum(1 for c in self.cands if c["near_coast"])
        self.assertEqual(sum(1 for c in self.cands if m.classify(c) == ("ref", "near_coast")), n)
        for c in self.cands:
            if c["confidence"] == "low":
                self.assertEqual(m.classify(c)[0], "ref")

    def test_flags_take_a_candidate_out_of_the_headline(self):
        c = next(c for c in self.by[("2026-10-15T09:52:08Z", "YNG")] if m.classify(c)[0] == "A")
        for k, v in (("ambiguity_suspect", True), ("cluster", 1), ("edge", True)):
            self.assertEqual(m.classify({**c, k: v}), ("B", None))
        for k, v in (("static_learned", True), ("sea_state", "low"), ("sea_state", "high")):
            self.assertEqual(m.classify({**c, k: v})[0], "ref")


@unittest.skipUnless(np is not None, "numpy not installed")
class FlagsTest(unittest.TestCase):
    def test_clusters(self):
        base = (122.9, 29.6)
        pts = [{"lon": base[0] + 0.002 * k, "lat": base[1]} for k in range(6)]   # about 200 m apart, linked
        pts += [{"lon": 123.3, "lat": 29.9}, {"lon": 123.3, "lat": 29.9035}]       # a pair 390 m apart
        self.assertEqual(m.clusters(pts, 500, 5), 1)
        self.assertEqual([p["cluster"] for p in pts], [1] * 6 + [None, None])
        self.assertEqual(m.clusters(pts[:4], 500, 5), 0)

    def test_sea_state(self):
        cfg = m.load_config()
        self.assertEqual(m.sea_state(-33.0, cfg), "low")     # 10-19 C54
        self.assertEqual(m.sea_state(-7.95, cfg), "high")    # 10-22 C105
        self.assertEqual(m.sea_state(-16.4, cfg), "ok")
        self.assertIsNone(m.sea_state(float("nan"), cfg))

    def test_cell_stats(self):
        vv = np.full((40, 40), -18.0)
        vv[:20, :] = -30.0                           # northern half dark
        valid = np.ones_like(vv, bool)
        valid[:, 30:] = False
        share, med = m.cell_stats(vv, valid, valid, 2, 2)
        self.assertEqual(med[1, 0], -30.0)             # row 1 = north
        self.assertEqual(med[0, 0], -18.0)
        self.assertAlmostEqual(share[0, 1], 0.5)

    def test_ambiguity_from_a_bright_land_target(self):
        cfg = m.load_config()
        g = Grid(124.0, 25.0, 124.4, 25.4, 1000, 1000)          # about 40 m
        vv = np.full((1000, 1000), -20.0)
        land = np.zeros(vv.shape, bool)
        heading = 348.0                                       # ascending
        c = {"lon": 124.2, "lat": 25.2, "peak_vv_db": -8.0}
        far = {"lon": 124.3, "lat": 25.1, "peak_vv_db": -8.0}
        lia = np.full(vv.shape, 35.0)
        from sat import detect2 as v2
        d = v2.ambiguity_offset_m(35.0)
        ue, un = v2._unit(heading)
        py, px = g.pixel_m
        r0, c0 = (float(x) - 0.5 for x in g.to_pixel(c["lon"], c["lat"]))
        r, k = int(round(r0 - d * un / py)), int(round(c0 + d * ue / px))
        vv[r - 1:r + 2, k - 1:k + 2] = 12.0                    # a port 20 dB brighter at the ambiguity offset
        land[r - 1:r + 2, k - 1:k + 2] = True
        m.ambiguity_check([c, far], vv, lia, land, g, heading, cfg)
        self.assertTrue(c["ambiguity_suspect"])
        self.assertEqual(c["ambiguity_parent"], "land")
        self.assertFalse(far["ambiguity_suspect"])
        weak = {"lon": 124.2, "lat": 25.2, "peak_vv_db": 0.0}  # only 12 dB weaker: a ship of its own
        m.ambiguity_check([weak], vv, lia, land, g, heading, cfg)
        self.assertFalse(weak["ambiguity_suspect"])

    def test_learned_fixed_object(self):
        cfg = m.load_config()
        acq = {"acquired_utc": "2026-11-20T09:52:08Z", "platform": "sentinel-1c", "relative_orbit": 171}
        rect = [[123.0, 24.0, 124.0, 25.0]]
        hist = [{"acquired_utc": t, "platform": "sentinel-1c", "relative_orbit": 171, "status": "ok", "rects": rect}
                for t in ("2026-10-15T09:52:08Z", "2026-10-27T09:52:08Z", "2026-11-08T09:52:08Z")]
        hist.append({"acquired_utc": "2026-11-10T09:44:00Z", "platform": "sentinel-1c", "relative_orbit": 98,
                     "status": "ok", "rects": rect})
        pts = {"2026-10-15T09:52:08Z": [{"lon": 123.5, "lat": 24.5}], "2026-10-27T09:52:08Z": [],
               "2026-11-08T09:52:08Z": [{"lon": 123.5005, "lat": 24.5005}], "2026-11-10T09:44:00Z": [{"lon": 123.6, "lat": 24.6}]}
        learned = {"points": []}
        c = {"lon": 123.5, "lat": 24.5}
        other = {"lon": 123.6, "lat": 24.6}   # seen by another track only: not learned
        self.assertEqual(m.learn_static([c, other], acq, hist, lambda t: pts[t], learned, cfg), 1)
        self.assertTrue(c["static_learned"])
        self.assertNotIn("static_learned", other)
        self.assertEqual(learned["points"][0]["hits"], 3)
        self.assertEqual(learned["points"][0]["relative_orbit"], 171)


@unittest.skipUnless(np is not None, "numpy not installed")
class RunTest(unittest.TestCase):
    def setUp(self):
        self._saved = (wide.PIXEL_M, wide.MIN_LENGTH_M)
        wide.PIXEL_M = 400.0   # 0.1 deg = about 28 px: small images

    def tearDown(self):
        wide.PIXEL_M, wide.MIN_LENGTH_M = self._saved

    def go(self, tmp, prods, client=None, config=None, **kw):
        client = client or Client()
        a = run_args(tmp, config or small_config(tmp), **kw)
        s = m.run(a, client=client, odata_get=odata(prods), overpass=overpass, now=kw.pop("now", NOW), pacer=Pacer(),
                  sleep=lambda x: None, log=lambda x: None, clock=lambda: NOW)
        return s, client

    def test_run_publishes_and_skips_processed_passes(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            t = datetime(2026, 10, 30, 9, 52, 8, tzinfo=timezone.utc)
            prods = [product("C", t, 171, "ASCENDING", box(123.5, 24.5, 125.5, 26.5))]
            s, c = self.go(tmp, prods)
            self.assertGreater(len(c.calls), 0)
            out = tmp / "monitor"
            for f in ("meta.json", "areas.geojson", "passes.json", "series.csv", "series.json", "static_learned.json",
                      "candidates/2026-10-30.geojson", "coverage/2026-10-30.geojson", "osm/T.json", "osm/M.json"):
                self.assertTrue((out / f).exists(), f)
            passes = json.loads((out / "passes.json").read_text(encoding="utf-8"))["passes"]
            self.assertEqual({p["area"] for p in passes}, {"T", "M"})   # X is disabled
            for p in passes:
                self.assertEqual(p["status"], "ok")
                self.assertGreaterEqual(p["observed_share"], 0.9)
                self.assertIsInstance(p["counts"]["A"], int)
                self.assertIsNone(p["counts"]["A_ge120_confirmed"])
                self.assertEqual(p["platform"], "sentinel-1c")
                self.assertEqual(p["hours_to_processed"], 9.8)
            for f in ("meta.json", "passes.json", "series.json", "candidates/2026-10-30.geojson", "static_learned.json"):
                self.assertIn(CREDIT, json.loads((out / f).read_text(encoding="utf-8"))["attribution"], f)
            self.assertIn("OpenStreetMap", json.loads((out / "meta.json").read_text(encoding="utf-8"))["attribution"])
            self.assertIn("ODbL", json.loads((out / "osm/T.json").read_text(encoding="utf-8"))["license"])
            self.assertIn(CREDIT, (out / "series.csv").read_text(encoding="utf-8"))
            self.assertIn("OpenStreetMap", csv_rows(out / "series.csv")[0]["source"])
            cands = json.loads((out / "candidates/2026-10-30.geojson").read_text(encoding="utf-8"))["features"]
            for f in cands:
                self.assertIn(f["properties"]["class"], ("A", "B"))
                self.assertFalse(f["properties"]["chip_checked"])
                self.assertEqual(f["properties"]["ais"], "unmatched")
            usage = list(csv.DictReader((tmp / "usage.csv").read_text(encoding="utf-8").splitlines()))
            self.assertEqual(len(usage), 1)
            self.assertEqual(usage[0]["probe_version"], m.VERSION)
            self.assertAlmostEqual(float(usage[0]["processing_units"]), c.processing_units, places=2)
            # the next day: the same pass is not fetched again, no usage row is added
            s2, c2 = self.go(tmp, prods)
            self.assertEqual(c2.calls, [])
            self.assertEqual(len(list(csv.DictReader((tmp / "usage.csv").read_text(encoding="utf-8").splitlines()))), 1)
            self.assertEqual(len(json.loads((out / "passes.json").read_text(encoding="utf-8"))["passes"]), 2)

    def test_revisit_and_monthly_rules(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            t = datetime(2026, 10, 28, 9, 52, 8, tzinfo=timezone.utc)
            prods = [product("C", t, 171, "ASCENDING", box(123.5, 24.5, 125.5, 26.5)),
                     product("D", t + timedelta(days=1, hours=12), 105, "DESCENDING", box(123.5, 24.5, 125.5, 26.5))]
            s, c = self.go(tmp, prods)
            verdicts = {(t["area"], t["acquired_utc"][:10]): t["verdict"] for t in s["tasks"]}
            self.assertEqual(verdicts[("T", "2026-10-29")], "revisit")          # 1.5 days after the first look
            self.assertEqual(verdicts[("M", "2026-10-29")], "seen_this_month")  # monthly: seen on 10-28
            passes = json.loads((tmp / "monitor" / "passes.json").read_text(encoding="utf-8"))["passes"]
            st = {(p["area"], p["acquired_utc"][:10]): p["status"] for p in passes}
            self.assertEqual(st[("T", "2026-10-29")], "skipped_revisit")
            self.assertNotIn(("M", "2026-10-29"), st)
            series = (tmp / "monitor" / "series.csv").read_text(encoding="utf-8")
            self.assertNotIn("skipped_revisit", series)

    def test_null_when_too_little_was_seen(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            t = datetime(2026, 10, 30, 9, 52, 8, tzinfo=timezone.utc)
            prods = [product("C", t, 171, "ASCENDING", box(123.5, 24.5, 124.25, 26.5))]  # 60% of T
            cfgp = small_config(tmp, count_min_share=0.9)
            self.go(tmp, prods, config=cfgp)
            p = next(p for p in json.loads((tmp / "monitor" / "passes.json").read_text(encoding="utf-8"))["passes"]
                     if p["area"] == "T")
            self.assertLess(p["observed_share"], 0.9)
            self.assertIsNone(p["counts"]["A"])
            self.assertIsNone(p["counts"]["density_A_per_1000km2"])
            row = next(r for r in csv.DictReader((tmp / "monitor" / "series.csv").read_text(encoding="utf-8").splitlines()) if r["area"] == "T")
            self.assertEqual(row["count_A"], "")

    def passes(self, tmp):
        return json.loads((tmp / "monitor" / "passes.json").read_text(encoding="utf-8"))["passes"]

    def test_run_cap_defers_the_pass(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            t = datetime(2026, 10, 30, 9, 52, 8, tzinfo=timezone.utc)
            prods = [product("C", t, 171, "ASCENDING", box(123.5, 24.5, 125.5, 26.5))]
            # the month's ocean cap is nearly used: each pass fits in a run of its own (--max-pu) but not in what is left
            s, c = self.go(tmp, prods, ocean_cap=0.01)
            self.assertEqual(c.calls, [])
            self.assertEqual({x["verdict"] for x in s["tasks"]}, {"deferred"})
            self.assertFalse((tmp / "usage.csv").exists())
            self.assertEqual({p["status"] for p in self.passes(tmp)}, {"deferred"})   # kept in passes.json
            self.assertEqual(len(csv_rows(tmp / "monitor" / "series.csv")), 0)         # not in the series
            # tried again (all of it) by the next run; the deferred record is replaced
            s2, c2 = self.go(tmp, prods, ocean_cap=0.01)
            self.assertEqual(len(self.passes(tmp)), 2)
            s3, c3 = self.go(tmp, prods)
            self.assertGreater(len(c3.calls), 0)
            self.assertEqual(sorted(p["status"] for p in self.passes(tmp)), ["ok", "ok"])

    def test_area_month_cap(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            t = datetime(2026, 10, 30, 9, 52, 8, tzinfo=timezone.utc)
            prods = [product("C", t, 171, "ASCENDING", box(123.5, 24.5, 125.5, 26.5))]
            cfgp = small_config(tmp)
            cfg = json.loads(cfgp.read_text(encoding="utf-8"))
            for a in cfg["areas"]:
                a["pu_month_cap"] = 0.001
            cfgp.write_text(json.dumps(cfg), encoding="utf-8")
            s, c = self.go(tmp, prods, config=cfgp)
            self.assertEqual(c.calls, [])
            self.assertEqual({x["verdict"] for x in s["tasks"]}, {"budget"})
            self.assertEqual({p["status"] for p in self.passes(tmp)}, {"budget"})

    def test_pass_larger_than_a_run_is_fetched_in_parts(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            t = datetime(2026, 10, 30, 9, 52, 8, tzinfo=timezone.utc)
            prods = [product("C", t, 171, "ASCENDING", box(123.5, 24.5, 125.5, 26.5))]
            cfgp = small_config(tmp, max_cells=1)       # 16 cells of 0.1 deg per area, one request each
            one = cdse.estimate_pu(*wide.rect_px((124.0, 25.0, 124.1, 25.1)), 3)
            s, c = self.go(tmp, prods, config=cfgp, max_pu=one * 6.5)
            self.assertEqual(len(c.calls), 6)
            st = {p["area"]: p for p in self.passes(tmp)}
            self.assertEqual(st["T"]["status"], "part")
            self.assertEqual(st["M"]["status"], "deferred")
            self.assertLess(st["T"]["observed_share"], 0.5)
            s2, c2 = self.go(tmp, prods, config=cfgp)
            self.assertEqual(len(c2.calls), 10 + 16)     # the rest of T, all of M
            rows = [p for p in self.passes(tmp) if p["area"] == "T"]
            self.assertEqual(sorted(p["status"] for p in rows), ["ok", "part"])
            got = sorted(tuple(o[:2]) for p in rows for o in p["observed_cells"])
            self.assertEqual(len(got), 16)
            self.assertEqual(len(set(got)), 16)           # no cell fetched twice
            s3, c3 = self.go(tmp, prods, config=cfgp)
            self.assertEqual(c3.calls, [])

    def test_parts_keep_earlier_features_and_sum_in_the_series(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            t = datetime(2026, 10, 30, 9, 52, 8, tzinfo=timezone.utc)
            prods = [product("C", t, 171, "ASCENDING", box(123.5, 24.5, 125.5, 26.5))]
            cfgp = small_config(tmp, max_cells=1, count_min_share=0.5)
            one = cdse.estimate_pu(*wide.rect_px((124.0, 25.0, 124.1, 25.1)), 3)

            def cells(kind):
                fc = json.loads((tmp / "monitor" / kind / "2026-10-30.geojson").read_text(encoding="utf-8"))
                out = []
                for f in fc["features"]:
                    if f["properties"]["area"] == "T":
                        ring = f["geometry"]["coordinates"][0]
                        out.append((ring[0][0], ring[0][1], round((ring[1][0] - ring[0][0]) / 0.1)))
                return fc, out
            self.go(tmp, prods, config=cfgp, max_pu=one * 6.5)
            first = cells("coverage")[1]
            self.assertTrue(first)
            self.assertLess(sum(c[2] for c in first), 16)
            ser = [r for r in csv_rows(tmp / "monitor" / "series.csv") if r["area"] == "T"]
            self.assertEqual(len(ser), 1)
            self.assertEqual(ser[0]["status"], "part")
            self.go(tmp, prods, config=cfgp)
            fc, second = cells("coverage")
            self.assertEqual(sum(c[2] for c in second), 16)            # the first run's cells stayed
            self.assertTrue(set(first) <= set(second))
            self.assertEqual(len(second), len(set(second)))
            # one row per pass and area, with the sum of the two runs
            rows = [p for p in self.passes(tmp) if p["area"] == "T"]
            ser = [r for r in csv_rows(tmp / "monitor" / "series.csv") if r["area"] == "T"]
            self.assertEqual(len(ser), 1)
            self.assertEqual(ser[0]["status"], "ok")
            self.assertAlmostEqual(float(ser[0]["pu"]), sum(p["pu"] for p in rows), places=2)
            self.assertAlmostEqual(float(ser[0]["observed_sea_km2"]), sum(p["observed_sea_km2"] for p in rows), delta=2)
            self.assertIn("合算", json.loads((tmp / "monitor" / "series.json").read_text(encoding="utf-8"))["null_rule"])

    def test_series_applies_the_share_rule_to_the_sum(self):
        base = {"area": "T", "acquired_utc": "2026-10-30T09:52:08Z", "platform": "S1C", "area_sea_km2": 1000,
                "pu": 10.0}
        r1 = {**base, "status": "part", "processed_utc": "2026-10-30T19:41:00Z", "observed_sea_km2": 200,
              "observed_share": 0.2, "vv_median_db": -20.0,
              "counts": {"A": None, "B": None, "published_A": 2, "published_B": 1, "published_A_ge120": 1,
                         "published_clusters": 0}}
        r2 = {**base, "status": "ok", "processed_utc": "2026-10-31T19:41:00Z", "observed_sea_km2": 200,
              "observed_share": 0.2, "vv_median_db": -22.0,
              "counts": {"A": None, "B": None, "published_A": 3, "published_B": 0, "published_A_ge120": 0,
                         "published_clusters": 1}}
        # each part is under 30% (null), the sum (40%) is not: counts are added up, density uses the summed area
        [row] = m.series_rows([r2, r1], 0.3)
        self.assertEqual((row["count_A"], row["count_B"], row["clusters"], row["count_A_ge120_unconfirmed"]), (5, 1, 1, 1))
        self.assertEqual(row["observed_share"], 0.4)
        self.assertEqual(row["status"], "ok")
        self.assertEqual(row["pu"], 20.0)
        self.assertAlmostEqual(row["density_A_per_1000km2"], 12.5)
        # the sum is still under the share: null
        [row] = m.series_rows([r1, r2], 0.5)
        self.assertIsNone(row["count_A"])
        self.assertIsNone(row["density_A_per_1000km2"])
        # a part alone is one row as it is
        [row] = m.series_rows([r1], 0.3)
        self.assertEqual(row["status"], "part")

    def test_merge_day_append_keeps_and_dedupes(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "x.geojson"
            key = lambda q: (q.get("acquired_utc"), q.get("area"))

            def f(lon):
                return {"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, 25.0]},
                        "properties": {"acquired_utc": "2026-10-30T09:52:08Z", "area": "T"}}
            at = lambda times: "x"
            m.merge_day(path, [f(124.0), f(124.1)], key, at)
            m.merge_day(path, [f(124.1), f(124.2)], key, at, append=True)
            got = json.loads(path.read_text(encoding="utf-8"))["features"]
            self.assertEqual(sorted(x["geometry"]["coordinates"][0] for x in got), [124.0, 124.1, 124.2])
            m.merge_day(path, [f(124.3)], key, at)    # not a continuation: replaced
            got = json.loads(path.read_text(encoding="utf-8"))["features"]
            self.assertEqual([x["geometry"]["coordinates"][0] for x in got], [124.3])

    def test_time_stop_makes_a_part(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            t = datetime(2026, 10, 30, 9, 52, 8, tzinfo=timezone.utc)
            prods = [product("C", t, 171, "ASCENDING", box(123.5, 24.5, 125.5, 26.5))]
            cfgp = small_config(tmp, max_cells=1)
            self.go(tmp, prods, config=cfgp, max_minutes=-1)   # the deadline has passed before the first request
            self.assertEqual([p for p in self.passes(tmp) if p["area"] == "T"], [])
            from unittest import mock
            ticks = iter([0.0, 0.0, 0.0, 10 ** 6, 10 ** 6, 10 ** 6, 10 ** 6, 10 ** 6, 10 ** 6, 10 ** 6, 10 ** 6, 10 ** 6])
            with mock.patch.object(m.time, "monotonic", side_effect=lambda: next(ticks, 10 ** 6)):
                c = self.go(tmp, prods, config=cfgp, max_minutes=1)[1]
            rows = [p for p in self.passes(tmp) if p["area"] == "T"]
            self.assertEqual([p["status"] for p in rows], ["part"])
            self.assertGreater(len(c.calls), 0)

    def test_broken_passes_json_stops_the_run(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            t = datetime(2026, 10, 30, 9, 52, 8, tzinfo=timezone.utc)
            prods = [product("C", t, 171, "ASCENDING", box(123.5, 24.5, 125.5, 26.5))]
            out = tmp / "monitor"
            out.mkdir()
            (out / "passes.json").write_text("{\"passes\": [", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                self.go(tmp, prods)
            self.assertEqual((out / "passes.json").read_text(encoding="utf-8"), "{\"passes\": [")
            self.assertFalse((out / "candidates").exists())
            self.assertFalse((out / "meta.json").exists())

    def test_usage_row_is_not_counted_twice_when_saving_stops(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            t = datetime(2026, 10, 30, 9, 52, 8, tzinfo=timezone.utc)
            prods = [product("C", t, 171, "ASCENDING", box(123.5, 24.5, 125.5, 26.5))]
            client = Client()
            real = m.save_state
            n = {"k": 0}

            def flaky(*a, **kw):
                n["k"] += 1
                if n["k"] == 2:      # the save after the first pass was added
                    raise OSError("disk")
                return real(*a, **kw)
            with mock.patch.object(m, "save_state", side_effect=flaky):
                with self.assertRaises(OSError):
                    self.go(tmp, prods, client=client)
            rows = [p for p in self.passes(tmp)]
            self.assertEqual([p["status"] for p in rows if p["area"] == "T"].count("aborted"), 0)
            self.assertEqual(len([p for p in rows if p["area"] == "T"]), 1)

    def test_requests_left_is_a_cap(self):
        from unittest import mock
        orig = cp.budget
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(cp, "budget", side_effect=lambda a, n: {**orig(a, n), "requests_left": 3}):
            tmp = Path(d)
            t = datetime(2026, 10, 30, 9, 52, 8, tzinfo=timezone.utc)
            prods = [product("C", t, 171, "ASCENDING", box(123.5, 24.5, 125.5, 26.5))]
            s, c = self.go(tmp, prods, config=small_config(tmp, max_cells=2))
            self.assertLessEqual(len(c.calls), 3)

    def test_aborted_fetch_is_saved_and_counted(self):
        import urllib.error
        for exc in (urllib.error.URLError("connection reset"), SystemExit(143)):
            with self.subTest(exc=type(exc).__name__), tempfile.TemporaryDirectory() as d:
                tmp = Path(d)
                t = datetime(2026, 10, 30, 9, 52, 8, tzinfo=timezone.utc)
                prods = [product("C", t, 171, "ASCENDING", box(123.5, 24.5, 125.5, 26.5))]
                # an orphan from an earlier cut run: not in passes.json, so it must not stay published
                orphan = tmp / "monitor" / "candidates" / "2026-10-29.geojson"
                orphan.parent.mkdir(parents=True)
                orphan.write_text(json.dumps({"type": "FeatureCollection", "features": [
                    {"type": "Feature", "geometry": {"type": "Point", "coordinates": [124.1, 25.1]},
                     "properties": {"acquired_utc": "2026-10-29T09:00:00Z", "area": "T"}}]}), encoding="utf-8")
                client = Breaking(at=2, exc=exc)                 # T is fetched, M breaks after its PU were spent
                with self.assertRaises(type(exc)):
                    self.go(tmp, prods, client=client)
                st = {p["area"]: p for p in self.passes(tmp)}
                self.assertEqual(st["T"]["status"], "ok")
                self.assertEqual(st["M"]["status"], "aborted")
                self.assertGreater(st["M"]["pu"], 0)
                usage = csv_rows(tmp / "usage.csv")
                self.assertAlmostEqual(float(usage[0]["processing_units"]), client.processing_units, places=2)
                cands = json.loads((tmp / "monitor" / "candidates" / "2026-10-30.geojson").read_text(encoding="utf-8"))
                self.assertEqual({f["properties"]["area"] for f in cands["features"]} - {"T"}, set())
                self.assertEqual(json.loads(orphan.read_text(encoding="utf-8"))["features"], [])
                self.assertEqual({r["area"] for r in csv_rows(tmp / "monitor" / "series.csv")}, {"T"})
                # the next run: T is not fetched again, M is (its aborted PU count in its month cap)
                s2, c2 = self.go(tmp, prods)
                self.assertEqual(len(c2.calls), 1)
                self.assertEqual(sorted(p["status"] for p in self.passes(tmp) if p["area"] == "M"), ["aborted", "ok"])
                (tmp / "x").mkdir()
                cfgp = small_config(tmp / "x")
                cfg = json.loads(cfgp.read_text(encoding="utf-8"))
                cfg["areas"][1]["pu_month_cap"] = st["M"]["pu"] + 0.001   # the aborted PU fill the month cap
                cfgp.write_text(json.dumps(cfg), encoding="utf-8")
                rows = [p for p in self.passes(tmp) if not (p["area"] == "M" and p["status"] == "ok")]
                (tmp / "monitor" / "passes.json").write_text(json.dumps({"passes": rows}), encoding="utf-8")
                s3, c3 = self.go(tmp, prods, config=cfgp)
                self.assertEqual(c3.calls, [])
                self.assertEqual([x["verdict"] for x in s3["tasks"] if x["area"] == "M"], ["budget"])

    def test_months_are_processing_months(self):
        cfg = m.load_config()
        area = {"id": "T", "bbox": [124.0, 25.0, 124.4, 25.4], "mode": "monthly"}
        cells = m.AreaCells(area)
        full = np.ones((cells.ny, cells.nx))
        seen = [[124.0 + 0.1 * i, 25.0 + 0.1 * j, 1.0] for j in range(4) for i in range(4)]
        # an October pass processed on 1 November is November's look
        hist = [{"acquired_utc": "2026-10-31T21:51:00Z", "processed_utc": "2026-11-01T19:41:00Z", "status": "ok",
                 "observed_cells": seen}]
        acq = {"acquired_utc": "2026-11-05T09:28:00Z"}
        self.assertEqual(m.decide(area, cfg, cells, acq, full, hist, "2026-11")[0], "seen_this_month")
        self.assertEqual(m.decide(area, cfg, cells, acq, full, hist, "2026-12")[0], "take")
        self.assertEqual(m.processed_month(hist[0]), "2026-11")

    def test_area_cap_counts_the_processing_month(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            t = datetime(2026, 10, 30, 9, 52, 8, tzinfo=timezone.utc)
            prods = [product("C", t, 171, "ASCENDING", box(123.5, 24.5, 125.5, 26.5))]
            out = tmp / "monitor"
            out.mkdir()
            spent = [{"area": "T", "acquired_utc": "2026-09-30T21:51:00Z", "processed_utc": "2026-10-01T19:41:00Z",
                      "status": "ok", "pu": 500.0},
                     {"area": "M", "acquired_utc": "2026-10-02T09:52:08Z", "processed_utc": "2026-09-30T19:41:00Z",
                      "status": "aborted", "pu": 500.0}]
            (out / "passes.json").write_text(json.dumps({"passes": spent}), encoding="utf-8")
            s, c = self.go(tmp, prods)
            v = {x["area"]: x["verdict"] for x in s["tasks"]}
            self.assertEqual(v["T"], "budget")      # September's pass processed in October counts in October
            self.assertEqual(v["M"], "take")        # PU of a September run do not

    def test_dry_run_writes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            t = datetime(2026, 10, 30, 9, 52, 8, tzinfo=timezone.utc)
            prods = [product("C", t, 171, "ASCENDING", box(123.5, 24.5, 125.5, 26.5))]
            s, c = self.go(tmp, prods, dry_run=True)
            self.assertEqual(c.calls, [])
            self.assertEqual(c.requests, 0)
            self.assertFalse((tmp / "monitor").exists())
            self.assertFalse((tmp / "usage.csv").exists())
            self.assertTrue(all(x["verdict"] == "planned" for x in s["tasks"]))
            self.assertGreater(s["planned_pu"], 0)
            self.assertIn("dry-run", (tmp / "report" / "report.txt").read_text(encoding="utf-8"))

    def test_other_month_sends_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            with self.assertRaises(cp.MonthStop):
                self.go(tmp, [], budget_month="2026-11")

    def test_no_new_pass_no_output_change(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            s, c = self.go(tmp, [])
            self.assertEqual(c.requests, 0)
            self.assertFalse((tmp / "usage.csv").exists())
            self.assertTrue((tmp / "monitor" / "meta.json").exists())   # first run: the static files
            before = (tmp / "monitor" / "meta.json").read_text(encoding="utf-8")
            self.go(tmp, [], now=NOW + timedelta(hours=1))
            self.assertEqual((tmp / "monitor" / "meta.json").read_text(encoding="utf-8"), before)


    def test_meta_notes_the_cover_of_east_of_taiwan(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            m.write_meta(out, m.load_config(), [], {"points": []}, NOW)
            meta = json.loads((out / "meta.json").read_text(encoding="utf-8"))
            twe = next(a for a in meta["areas"] if a["id"] == "TWE_S")
            self.assertIn("D69・C/D105 の撮影が域の約3割未満しか覆わないため、月の観測は約1.8回", twe["note"])
            self.assertIn("BASHI", [a["id"] for a in meta["areas"]])
            self.assertIn("2部が月 1 回見直す", meta["static_learned_review"])
            self.assertIn("count_A_ge120_unconfirmed", meta["headline"])
            self.assertIn("見出しに使わない", meta["headline"])
            self.assertIn("処理した月", meta["months"])

def assert_no_area(tc: unittest.TestCase, out: Path, area: str) -> None:
    """No public file (outside held/) holds a record, a candidate, a cell, a row or a count of ``area``; meta.json
    names it only in held_areas, with a reason that has no number in it."""
    def walk(x, path):
        if isinstance(x, dict):
            for k in ("area", "id"):
                tc.assertNotEqual(x.get(k), area, f"{path}: {k}={area}")
            for k, v in x.items():
                walk(v, path)
        elif isinstance(x, list):
            for v in x:
                walk(v, path)
    for f in sorted(out.rglob("*")):
        rel = f.relative_to(out)
        if not f.is_file() or rel.parts[0] == m.HELD_DIR or rel.parts[0] == "osm":
            continue
        if f.suffix == ".csv":
            tc.assertNotIn(area, {r["area"] for r in csv_rows(f)}, str(rel))
            continue
        if f.suffix not in (".json", ".geojson"):
            continue
        doc = json.loads(f.read_text(encoding="utf-8"))
        if rel.name == "meta.json":
            held = doc.get("held_areas") or []
            for h in held:
                tc.assertIsNone(re.search(r"[0-9０-９]", h.get("reason") or ""), h)
            doc = {k: v for k, v in doc.items() if k != "held_areas"}
        walk(doc, str(rel))


@unittest.skipUnless(np is not None, "numpy not installed")
class ClusterDenseHoldTest(unittest.TestCase):
    """ocean-monitor-2 (2026-11-03): cluster radius beyond cfar-v1's ring, dense fields, publish＝hold."""

    def test_cluster_radius_must_exceed_the_cfar_ring(self):
        cfg = m.load_config()
        self.assertEqual(m.suppression_m(), 480.0)
        for a in cfg["areas"]:
            self.assertGreater(m.rule(cfg, a, "cluster")["radius_m"], m.suppression_m(), a["id"])
        with tempfile.TemporaryDirectory() as d:
            bad = small_config(Path(d), cluster={"radius_m": 500, "min_n": 5})    # ocean-monitor-1
            with self.assertRaises(ValueError):
                m.load_config(bad)
            bad2 = small_config(Path(d))
            c = json.loads(bad2.read_text(encoding="utf-8"))
            c["areas"][0]["cluster"] = {"radius_m": 900}
            bad2.write_text(json.dumps(c), encoding="utf-8")
            with self.assertRaises(ValueError):
                m.load_config(bad2)
            c["areas"][0]["cluster"] = {"radius_m": 1000}
            c["areas"][1]["publish"] = "maybe"
            bad2.write_text(json.dumps(c), encoding="utf-8")
            with self.assertRaises(ValueError):
                m.load_config(bad2)
            c["areas"][1]["publish"] = "hold"
            bad2.write_text(json.dumps(c), encoding="utf-8")
            self.assertEqual(m.held_ids(m.load_config(bad2)), {"M"})

    def test_boats_spaced_beyond_the_ring_now_form_a_cluster(self):
        # six boats about 700 m apart in a line: never closer than the 480 m ring, as in the detections of ZSN
        pts = [{"lon": 122.9 + 0.0072 * k, "lat": 29.6} for k in range(6)]
        self.assertEqual(m.clusters([dict(p) for p in pts], 500, 5), 0)    # ocean-monitor-1
        cfg = m.load_config()
        self.assertEqual(m.clusters(pts, cfg["cluster"]["radius_m"], cfg["cluster"]["min_n"]), 1)

    def test_dense_field(self):
        rng = np.random.default_rng(1)
        field = [{"lon": 122.9 + float(x), "lat": 29.6 + float(y)} for x, y in rng.uniform(-0.015, 0.015, (12, 2))]
        lone = [{"lon": 123.5, "lat": 30.5}, {"lon": 123.52, "lat": 30.5}]
        pts = field + lone
        self.assertEqual(m.dense_fields(pts, 5000, 8), 12)
        self.assertTrue(all(p["dense"] for p in field))
        self.assertFalse(any(p["dense"] for p in lone))
        self.assertEqual(m.dense_fields(pts[:5], 5000, 8), 0)

    def test_dense_takes_a_candidate_out_of_the_headline(self):
        c = {"confidence": "high", "v2_confidence": "A", "edge": False, "ambiguity_suspect": False, "cluster": None}
        self.assertEqual(m.classify(c), ("A", None))
        self.assertEqual(m.classify({**c, "dense": True}), ("B", None))

    def test_area_rule_overrides(self):
        cfg = m.load_config()
        a = {"id": "Z", "dense": {"min_n": 12}}
        self.assertEqual(m.rule(cfg, a, "dense"), {**cfg["dense"], "min_n": 12})
        self.assertEqual(m.rule(cfg, {"id": "Y"}, "cluster"), cfg["cluster"])

    def test_zsn_is_held_and_left_out_of_the_published_meta(self):
        cfg = m.load_config()
        self.assertEqual(m.held_ids(cfg), {"ZSN"})
        zsn = next(a for a in cfg["areas"] if a["id"] == "ZSN")
        self.assertTrue(zsn["enabled"])                     # still fetched and recorded
        self.assertIn("ZSN", [a["id"] for a in m.areas_in_order(cfg)])
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            m.write_meta(out, cfg, [], {"points": []}, NOW)
            m.write_areas(out, cfg, NOW)
            meta = json.loads((out / "meta.json").read_text(encoding="utf-8"))
            self.assertNotIn("ZSN", [a["id"] for a in meta["areas"]])
            self.assertEqual([h["id"] for h in meta["held_areas"]], ["ZSN"])
            self.assertEqual(meta["series_breaks"][0]["to_version"], "ocean-monitor-2")
            ids = [f["properties"]["id"] for f in json.loads((out / "areas.geojson").read_text(encoding="utf-8"))["features"]]
            self.assertNotIn("ZSN", ids)
            self.assertIn("TWE_S", ids)


@unittest.skipUnless(np is not None, "numpy not installed")
class HoldRunTest(unittest.TestCase):
    """A held area is fetched and recorded, but nothing of it reaches the files the site reads."""
    setUp, tearDown = RunTest.setUp, RunTest.tearDown

    def go(self, tmp, prods, **kw):
        """RunTest.go with one strong candidate added at the centre of every request (the fake images have none)."""
        from unittest import mock
        orig = wide.detect_rect

        def detect(vv, vh, lia, land, static, g, a, datamask=None):
            out, info = orig(vv, vh, lia, land, static, g, a, datamask=datamask)
            lon, lat = (g.west + g.east) / 2, (g.south + g.north) / 2
            out.append({"lon": round(lon, 5), "lat": round(lat, 5), "acquired_utc": a["acquired_utc"],
                        "platform": a.get("platform"), "orbit_direction": a.get("orbit_direction"),
                        "relative_orbit": a.get("relative_orbit"), "length_m_est": 200, "width_m_est": 40,
                        "length_class": "ge200", "pixels_40m": 12, "peak_vv_db": 5.0, "contrast_vv_db": 20.0,
                        "vh_ratio_db": 15.0, "near_coast": False, "static": False, "edge": False, "confidence": "high",
                        "v2_match": True, "v2_confidence": "A", "v2_length_m": 200})
            return out, info
        with mock.patch.object(wide, "detect_rect", detect):
            return RunTest.go(self, tmp, prods, **kw)

    def _cfg(self, tmp, hold):
        p = small_config(tmp)
        c = json.loads(p.read_text(encoding="utf-8"))
        for a in c["areas"]:
            if a["id"] == "T":
                a["publish"] = "hold" if hold else "publish"
        p.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
        return p

    def test_held_area_goes_to_held_only_and_moves_back(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            t = datetime(2026, 10, 30, 9, 52, 8, tzinfo=timezone.utc)
            prods = [product("C", t, 171, "ASCENDING", box(123.5, 24.5, 125.5, 26.5))]
            s, c = self.go(tmp, prods, config=self._cfg(tmp, True))
            self.assertGreater(len(c.calls), 0)
            out = tmp / "monitor"
            passes = json.loads((out / "passes.json").read_text(encoding="utf-8"))["passes"]
            self.assertEqual({p["area"] for p in passes}, {"M"})               # public: published areas only
            hp = json.loads((out / "held/passes.json").read_text(encoding="utf-8"))["passes"]
            self.assertEqual({p["area"] for p in hp}, {"T"})                   # recorded in held/
            self.assertTrue(all(p["method_version"] == m.VERSION for p in passes + hp))
            self.assertEqual(json.loads((out / "meta.json").read_text(encoding="utf-8"))["passes"], 1)
            assert_no_area(self, out, "T")
            pub = json.loads((out / "candidates/2026-10-30.geojson").read_text(encoding="utf-8"))["features"]
            held = json.loads((out / "held/candidates/2026-10-30.geojson").read_text(encoding="utf-8"))["features"]
            self.assertEqual({f["properties"]["area"] for f in pub}, {"M"} if pub else set())
            self.assertTrue(held)
            self.assertEqual({f["properties"]["area"] for f in held}, {"T"})
            cov = json.loads((out / "coverage/2026-10-30.geojson").read_text(encoding="utf-8"))["features"]
            self.assertNotIn("T", {f["properties"]["area"] for f in cov})
            self.assertEqual({r["area"] for r in csv_rows(out / "series.csv")}, {"M"})
            self.assertEqual({r["area"] for r in json.loads((out / "series.json").read_text(encoding="utf-8"))["rows"]}, {"M"})
            self.assertEqual([r["area"] for r in json.loads((out / "held/series.json").read_text(encoding="utf-8"))["rows"]], ["T"])
            meta = json.loads((out / "meta.json").read_text(encoding="utf-8"))
            self.assertEqual([a["id"] for a in meta["areas"]], ["M"])
            self.assertEqual([h["id"] for h in meta["held_areas"]], ["T"])
            n_held = len(held)
            # released: the next run (no new pass, no PU) moves T back to the public files
            s2, c2 = self.go(tmp, prods, config=self._cfg(tmp, False), now=NOW + timedelta(hours=1))
            self.assertEqual(c2.calls, [])
            pub = json.loads((out / "candidates/2026-10-30.geojson").read_text(encoding="utf-8"))["features"]
            self.assertEqual(sum(f["properties"]["area"] == "T" for f in pub), n_held)
            self.assertFalse((out / "held/candidates/2026-10-30.geojson").exists())
            self.assertEqual({r["area"] for r in csv_rows(out / "series.csv")}, {"T", "M"})
            self.assertEqual(json.loads((out / "held/series.json").read_text(encoding="utf-8"))["rows"], [])
            self.assertEqual({p["area"] for p in json.loads((out / "passes.json").read_text(encoding="utf-8"))["passes"]},
                             {"T", "M"})
            self.assertEqual(json.loads((out / "held/passes.json").read_text(encoding="utf-8"))["passes"], [])
            # held again by republish (no network): out of the public files again
            m.republish(out, m.load_config(self._cfg(tmp, True)), NOW + timedelta(hours=2))
            pub = json.loads((out / "candidates/2026-10-30.geojson").read_text(encoding="utf-8"))["features"]
            self.assertFalse(any(f["properties"]["area"] == "T" for f in pub))
            self.assertEqual(len(json.loads((out / "held/candidates/2026-10-30.geojson").read_text(encoding="utf-8"))["features"]), n_held)
            assert_no_area(self, out, "T")
            # the next run reads held/ too: the pass of T is not fetched again
            s3, c3 = self.go(tmp, prods, config=self._cfg(tmp, True), now=NOW + timedelta(hours=3))
            self.assertEqual(c3.calls, [])
            self.assertEqual(len(json.loads((out / "held/passes.json").read_text(encoding="utf-8"))["passes"]), 1)

    def test_held_learned_points_stay_in_held(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "monitor"
            cfg = m.load_config(self._cfg(Path(d), True))
            rows = [{"area": "T", "acquired_utc": "2026-10-30T09:52:08Z", "status": "ok", "observed_share": 0.9,
                     "counts": {"A": 3, "B": 1}, "observed_cells": [[124.0, 25.0, 1.0]], "excluded": {"cluster": 0}},
                    {"area": "M", "acquired_utc": "2026-10-30T09:52:08Z", "status": "ok", "observed_share": 0.9,
                     "counts": {"A": 1, "B": 0}}]
            learned = {"points": [{"lon": 124.1, "lat": 25.1, "added_utc": "2026-10-30T09:52:08Z", "area": "T"},
                                  {"lon": 124.5, "lat": 25.1, "added_utc": "2026-10-30T09:52:08Z", "area": "M"}]}
            m.save_state(out, cfg, rows, learned, NOW)
            pub = json.loads((out / "static_learned.json").read_text(encoding="utf-8"))["points"]
            self.assertEqual([q["area"] for q in pub], ["M"])
            self.assertEqual(json.loads((out / "meta.json").read_text(encoding="utf-8"))["static_learned_points"], 1)
            rows2, learned2 = m.load_state(out)
            self.assertEqual(sorted(r["area"] for r in rows2), ["M", "T"])
            self.assertEqual(sorted(q["area"] for q in learned2["points"]), ["M", "T"])
            assert_no_area(self, out, "T")

    def test_series_csv_adds_method_version_last(self):
        self.assertEqual(m.SERIES_FIELDS[-2:], ["source", "method_version"])
        self.assertNotIn("source", m.SERIES_JSON_FIELDS)
        self.assertIn("method_version", m.SERIES_JSON_FIELDS)

    def test_republish_of_the_published_data_leaves_no_trace_of_zsn(self):
        """The repository's own published data under the current config: ZSN only in held/."""
        import shutil
        src = ROOT / "docs" / "data" / "ocean" / "monitor"
        if not (src / "passes.json").exists():
            self.skipTest("no published data")
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "monitor"
            shutil.copytree(src, out)
            before, _ = m.load_state(out)
            m.republish(out, m.load_config(), NOW)
            assert_no_area(self, out, "ZSN")
            after, _ = m.load_state(out)
            self.assertEqual(len(after), len(before))     # nothing lost: the held rows are in held/

    def test_old_rows_are_marked_as_version_1(self):
        rows = [{"area": "T", "acquired_utc": "2026-10-30T09:52:08Z", "status": "ok", "observed_share": 0.9,
                 "counts": {"A": 1, "B": 0}}]
        self.assertEqual(m.series_rows(rows)[0]["method_version"], "ocean-monitor-1")


@unittest.skipUnless(np is not None, "numpy not installed")
class PlanMonthTest(unittest.TestCase):
    def test_plan_month_counts_passes_and_pu(self):
        cfg = json.loads(small_config(Path(tempfile.mkdtemp())).read_text(encoding="utf-8"))
        prods = []
        for k in range(3):
            t = datetime(2026, 10, 3, 9, 52, 8, tzinfo=timezone.utc) + timedelta(days=12 * k)
            prods.append(product("C", t, 171, "ASCENDING", box(123.5, 24.5, 125.5, 26.5)))
            prods.append(product("D", t + timedelta(days=2), 105, "DESCENDING", box(123.5, 24.5, 124.2, 26.5)))
        prods.append(product("C", datetime(2026, 11, 1, 9, 0, tzinfo=timezone.utc), 171, "ASCENDING", box(123, 24, 126, 27)))
        res = m.plan_month(cfg, "2026-10", get=odata(prods), log=lambda x: None, sleep=lambda x: None)
        t = res["areas"]["T"]
        self.assertEqual(t["passes_touching"], 6)
        self.assertEqual(t["taken"], 3)               # C171 every 12 days; D105 covers half and 2 days later
        self.assertEqual(t["skipped_revisit"], 3)
        self.assertGreater(t["est_pu_month"], 0)
        mo = res["areas"]["M"]
        self.assertEqual(mo["taken"], 1)                # monthly: once
        self.assertIn("X", res["areas"])               # disabled areas are planned too
        self.assertFalse(res["areas"]["X"]["enabled"])
        self.assertEqual(res["total_enabled"]["passes_taken"], 4)
        self.assertIn("PU 0", m.plan_report(res))


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(np is not None, "numpy not installed")
class AreaOsmFallbackTest(unittest.TestCase):
    """2026-12-05・12-08: Overpass に届かず（Network is unreachable）、30 日を過ぎた域の通過が落ちた。"""

    def _old(self, out, area_id, fetched):
        p = m.osm_path(out, area_id)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"area": area_id, "fetched_utc": fetched, "elements": [{"type": "node", "id": 1}]}),
                     encoding="utf-8")

    def _fail(self, q):
        raise OSError("Network is unreachable")

    def test_stale_saved_elements_used_when_overpass_fails(self):
        cfg = {"osm_refresh_days": 30, "osm_static": {"seamark_types": "^x$"}}
        area = {"id": "T", "bbox": [123.5, 24.5, 125.5, 26.5]}
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            self._old(out, "T", "2026-09-01T00:00:00Z")
            logs = []
            data = m.area_osm(out, area, cfg, self._fail, NOW, logs.append)
            self.assertEqual(data["elements"], [{"type": "node", "id": 1}])
            self.assertEqual(data["fetched_utc"], "2026-09-01T00:00:00Z")   # the next run tries the refresh again
            self.assertTrue(any("更新できず" in x for x in logs))

    def test_failure_raised_without_saved_elements(self):
        cfg = {"osm_refresh_days": 30, "osm_static": {"seamark_types": "^x$"}}
        area = {"id": "T", "bbox": [123.5, 24.5, 125.5, 26.5]}
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(OSError):
                m.area_osm(Path(d), area, cfg, self._fail, NOW, lambda x: None)
