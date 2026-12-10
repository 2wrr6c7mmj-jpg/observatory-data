"""berth-1 (2026-11-01): only the berth lines (piers, quays, hand-drawn lines, listed coastline sections)
count in the quay count, est-1, est-2 and the published chips; open-water candidates are kept."""
import json
import unittest
from pathlib import Path

try:
    import numpy as np
except ImportError:  # the collect workflows do not install numpy; Tests does
    np = None

from sat import berths

ROOT = Path(__file__).resolve().parent.parent
SITES = {s["id"]: s for s in json.loads((ROOT / "sat" / "sites.json").read_text(encoding="utf-8"))["sites"]}


def lines_of(site: dict) -> dict:
    lv = int(site.get("quay_lines_version", 1))
    return json.loads((ROOT / "sat" / "masks" / f"{site['id']}-quay-v{lv}.json").read_text(encoding="utf-8"))


class BerthsFileTest(unittest.TestCase):
    def test_entries_point_at_real_ways_and_sectors(self):
        conf = berths.load()
        self.assertEqual(conf["version"], berths.VERSION)
        for sid, sc in conf["sites"].items():
            self.assertIn(sid, SITES)
            kinds = {str(w["id"]): w["kind"] for w in lines_of(SITES[sid])["ways"]}
            secs = {x["id"] for x in SITES[sid].get("sectors") or []}
            for e in sc.get("coastline") or []:
                self.assertEqual(kinds.get(str(e["way"])), "coastline", (sid, e))
                self.assertTrue(e.get("sector") in secs or e.get("bbox"), (sid, e))
            # an excluded way is a line of the current version or of an earlier one (QJG -1: v2 only, kept out in case a
            # stored feature still carries it)
            lv = int(SITES[sid].get("quay_lines_version", 1))
            known = {str(w["id"]) for v in range(1, lv + 1)
                     for w in json.loads((ROOT / "sat" / "masks" / f"{sid}-quay-v{v}.json").read_text(encoding="utf-8"))["ways"]}
            for w in sc.get("exclude_ways") or []:
                self.assertIn(str(w), known, (sid, w))

    def test_zjg_rule(self):
        site = SITES["ZJG"]
        b = berths.Berths(site, lines_of(site))
        for w in lines_of(site)["ways"]:
            c = w["coords"]
            want = w["kind"] == "pier" and w["id"] != 971239820   # every coastline and the hard pier are out
            self.assertEqual(b.stretch_ok(w["kind"], w["id"], c), want, w["id"])
        self.assertEqual(b.counts()["coastline_sections"], 0)

    def test_listed_coastline_only_inside_its_sector(self):
        site = SITES["ZDH"]
        b = berths.Berths(site, lines_of(site))
        way = next(w for w in lines_of(site)["ways"] if w["id"] == 597183279)
        a1 = next(x for x in site["sectors"] if x["id"] == "A1")
        inside = [c for c in way["coords"] if berths._in_area(a1, c[0], c[1])]
        outside = [c for c in way["coords"] if not berths._in_area(a1, c[0], c[1])
                   and not any(berths._in_area(x, c[0], c[1]) for x in site["sectors"])]
        self.assertTrue(inside and outside)
        self.assertTrue(b.point_ok("coastline", 597183279, *inside[0]))
        self.assertFalse(b.point_ok("coastline", 597183279, *outside[0]))
        self.assertFalse(b.point_ok("coastline", 9977048, *inside[0]))   # another coastline: never


@unittest.skipUnless(np is not None, "numpy not installed")
class ClassifyTest(unittest.TestCase):
    LINES = {"ways": [
        {"id": 1, "kind": "pier", "coords": [[110.0, 21.0], [110.0, 21.002]]},
        {"id": 2, "kind": "coastline", "coords": [[110.01, 21.0], [110.01, 21.002]]},
    ]}

    def test_candidates(self):
        b = berths.Berths({"id": "TST"}, self.LINES)
        m = 111320.0 * np.cos(np.radians(21.001))
        pts = [(110.0 + 30 / m, 21.001),     # 30 m off the pier
               (110.01 - 30 / m, 21.001),    # 30 m off the coastline
               (110.005, 21.001)]            # ~520 m from both
        self.assertEqual(b.classify(pts), ["", "coastline", "off_berth"])
        self.assertEqual(berths.Berths({"id": "TST"}, {"ways": []}).classify(pts[:1]), ["off_berth"])

    def test_chips_leave_out_only_band_candidates(self):
        from sat import chips
        from sat.grid import Grid
        site = {"id": "TST", "bbox": [109.99, 20.99, 110.02, 21.01], "pixel_m": 10}
        g = Grid.for_site(site)
        f = lambda n, lon, zone: {"geometry": {"coordinates": [lon, 21.001]},
                                  "properties": {"n": n, "zone": zone, "length_m": 50, "width_m": 10}}
        feats = [f(1, 110.0003, "quay"), f(2, 110.0097, "quay"), f(3, 110.0097, "harbour")]
        b = berths.Berths(site, self.LINES)
        band = [x for x in feats if x["properties"]["zone"] == "quay"]
        why = b.classify([tuple(x["geometry"]["coordinates"]) for x in band])
        self.assertEqual(why, ["", "coastline"])
        keep = [x for x in feats if x not in band or not why[band.index(x)]]
        doc = chips.scene_doc(site, g, {"acquired_utc": "2026-11-01T00:00:00Z", "color_image": "c.webp"}, keep, (10, 10),
                              None, "TST-land-v1", {"off_berth": 0, "coastline": 1})
        self.assertEqual([c["n"] for c in doc["candidates"]], [1, 3])   # the open-water candidate stays
        self.assertEqual(doc["excluded_counts"], {"off_berth": 0, "coastline": 1})

    def test_series_break_and_meta(self):
        from sat import run
        sites = [s for s in SITES.values() if s.get("enabled")]
        br = [x for x in run.series_breaks(sites) if x.get("kind") == "berth_only"]
        self.assertEqual({x["site_id"] for x in br}, {s["id"] for s in sites})
        self.assertTrue(all("岸壁に限定" in x["note"] and x["date_utc"] == berths.SINCE_UTC for x in br))
        # 15 = 12 + the new big pier 1582265890 and the two small piers of ZJG-quay-v2 (2026-12-11)
        self.assertEqual(run.site_status(SITES["ZJG"])["quay"]["berths"]["berth_lines"], 15)


class NoBerthTest(unittest.TestCase):
    """naval-1 "berth": false (2026-11-07, A-1): a naval line where no warship berths is not a berth in the naval variant (the
    whole way, or the part), keeps its class, and stays a berth-1 berth before NAVAL_SINCE. Pure Python."""

    def test_rule(self):
        site = {"id": "T", "sectors": [{"id": "A", "bbox": [0, 0, 1, 1]}]}
        lines = {"ways": [{"id": 1, "kind": "pier", "coords": [[0.1, 0.1], [0.2, 0.1]]}, {"id": 2, "kind": "coastline", "coords": [[0.1, 0.5], [0.9, 0.5]]},
                          {"id": 3, "kind": "pier", "coords": [[0.3, 0.3], [0.4, 0.3]]}]}
        cls = {"default": "unknown", "lines": [
            {"way": 1, "kind": "pier", "class": "naval", "berth": False, "fixed": True},
            {"way": 2, "kind": "coastline", "class": "naval", "berth": False, "part": {"bbox": [0.0, 0.4, 0.5, 0.6]}},
            {"way": 2, "kind": "coastline", "class": "naval", "part": {"sector": "A"}},
            {"way": 3, "kind": "pier", "class": "naval"}]}
        conf = {"sites": {"T": {"coastline": [{"way": 2, "sector": "A"}]}}}
        nv = berths.Berths(site, lines, conf=conf, classes=cls, naval=True)
        b1 = berths.Berths(site, lines, conf=conf, classes=cls, naval=False)
        self.assertFalse(nv.point_ok("pier", 1, 0.15, 0.1))          # the whole jetty: no berth
        self.assertTrue(b1.point_ok("pier", 1, 0.15, 0.1))           # berth-1 (before naval-1): as before
        self.assertEqual(nv.line_class(1, 0.15, 0.1), "naval")       # the class stays
        self.assertFalse(nv.point_ok("coastline", 2, 0.2, 0.5))      # the part of the shore in the bbox: no berth
        self.assertTrue(nv.point_ok("coastline", 2, 0.8, 0.5))       # the rest of the shore: a berth (berths.json / sector A)
        self.assertTrue(b1.point_ok("coastline", 2, 0.2, 0.5))
        self.assertTrue(nv.point_ok("pier", 3, 0.35, 0.3))
        self.assertFalse(berths.feature_ok(nv, {"line_kind": "pier", "osm_way": 1, "acquired_utc": "2026-11-07T10:00:00Z"}, [[0.1, 0.1], [0.2, 0.1]]))
        self.assertTrue(berths.feature_ok(nv, {"line_kind": "pier", "osm_way": 3, "acquired_utc": "2026-11-07T10:00:00Z"}, [[0.3, 0.3], [0.4, 0.3]]))
        self.assertEqual(nv.counts()["no_berth_parts"], 2)
        self.assertEqual(b1.counts()["no_berth_parts"], 0)

    def test_gu_zhenkou_file(self):
        """The yard shore of 15387629 (section L:06) and the sections of A-1 where no ship berths are berth false with a basis.
        hires-1 (2026-11-18, the owner: the high-resolution imagery wins over the owner's answers): the north-west face of the
        fitting-out pier 582517902 (frigates in 2019 and 2025) and 15388243:L:15 (ships on all five dates) are berths again;
        the revetments and seaward faces beside the kept sections are no berth now."""
        site = SITES["QGZ"]
        nv = berths.Berths(site, lines_of(site), naval=True)
        self.assertTrue(nv.point_ok("pier", 582517902, 119.978061, 35.730221))      # 582517902:L:01, the north-west face
        self.assertFalse(nv.point_ok("pier", 582517902, 119.978814, 35.729829))     # 582517902:L:02, the south-east face
        self.assertEqual(nv.line_class(582517902, 119.978814, 35.729829), "naval")
        self.assertFalse(nv.point_ok("coastline", 15387629, 119.96573, 35.73866))   # L:06, the yard shore
        self.assertFalse(nv.point_ok("coastline", 15387629, 119.96455, 35.73951))   # L:05 next to it: a revetment (hires-1)
        # A-1 of 2026-11-10 (検品_古鎮口の非盲域の外れ §2.1): three of its four sections stay off, by the midpoint of the section
        for way, lon, lat in ((219848837, 119.969684, 35.725118), (219848837, 119.964851, 35.731194),
                              (1564921419, 119.968165, 35.726132)):
            self.assertFalse(nv.point_ok("pier", way, lon, lat), way)
            self.assertEqual(nv.line_class(way, lon, lat), "naval")
        self.assertTrue(nv.point_ok("pier", 15388243, 119.987205, 35.720096))       # 15388243:L:15: a berth again (hires-1)
        self.assertFalse(nv.point_ok("pier", 15388243, 119.980372, 35.716429))      # 15388243:L:01: the seaward face (hires-1)
        self.assertTrue(nv.point_ok("pier", 1564921419, 119.968889, 35.725746))     # 1564921419:L:00, 60 m east of R:00
        # 2026-11-12 (the mask check of every port): the reclaimed platform at the root of the northernmost slanted pier (water
        # until 2026-04, land in S2 2026-09-22) is still water in QGZ-land-v1, so the coastline's band lay on it: sections L:00, L:01;
        # hires-1: L:02 next to them is the shore between two piers, no berth either
        for lon, lat in ((119.981059, 35.731404), (119.982146, 35.730975), (119.983065, 35.730142)):
            self.assertFalse(nv.point_ok("coastline", 219848835, lon, lat))
            self.assertEqual(nv.line_class(219848835, lon, lat), "naval")
        self.assertTrue(nv.point_ok("pier", 219848836, 119.981059, 35.731404))       # the pier beside the platform is not touched
        cls = berths.load_classes("QGZ")
        self.assertGreaterEqual(sum(1 for e in cls["lines"] if e.get("berth") is False), 7)
        for e in cls["lines"]:
            if e.get("berth") is False:
                self.assertTrue(e.get("fixed") and any("berth false" in b for b in e["basis"]), e["way"])


class NoBerthPhotoTest(unittest.TestCase):
    """2026-11-13: sections the owner's photo answers call empty on all 8 days, where the radar count said "present" again and
    again, and the photos show no place for a warship (a pier's own echo, a headland's edge across a narrow channel, the end
    face of a jetty, a boat basin, a tidal flat). The sections held back because the photos show a quay face stay berths.

    hires-1 (2026-11-18, the owner: "the high-resolution imagery wins over my answers; every port"): three of those five sections
    berth warships on the 0.3-0.6 m imagery of several dates (a ship lying close against a quay, or a black submarine, does not
    show on the 10 m photos) and are berths again; the boat basin and the tidal flat stay off."""

    RESTORED = {   # site: [(kind, way, the section's middle point)]
        "LSN": [("coastline", 696162852, (121.256177, 38.800634)),      # 696162852:L:09: frigates 2019, 2025, 2026
                ("pier", 1026281591, (121.237495, 38.790571)),          # 1026281591:L:01: submarines on the finger piers
                ("pier", 1026281591, (121.237494, 38.790535))],         # 1026281591:R:00
        "QDH": [("coastline", 69732073, (120.319682, 36.092023))],      # 69732073:L:25: ships across the end face of pier 3
    }
    KEPT = {"QDH": [("coastline", 69732009, (120.312445, 36.096774))],      # 69732009:L:32, the boat basin
            "QJG": [("coastline", 43251729, (120.583626, 36.112915))]}      # 43251729:L:12, the tidal flat
    HELD = {"LSN": ("pier", 995530596, (121.247763, 38.804574)),           # 995530596:R:01: the face of a pier
            "QDH": ("coastline", 69732073, (120.324203, 36.091828)),       # 69732073:L:22: the north face of pier 3
            "QJG": ("coastline", 43251729, (120.583595, 36.107857))}       # 43251729:L:17: the west face of the L-shaped quay

    def test_files(self):
        sites = {s["id"]: s for s in json.loads((ROOT / "sat" / "sites.json").read_text(encoding="utf-8"))["sites"]}
        for sid in ("LSN", "QDH", "QJG"):
            nv = berths.Berths(sites[sid], lines_of(sites[sid]), naval=True)
            for kind, way, mid in self.RESTORED.get(sid, []):
                self.assertTrue(nv.point_ok(kind, way, *mid), (sid, way))
                self.assertFalse(nv.no_berth_at(way, *mid), (sid, way))
                self.assertEqual(nv.line_class(way, *mid), "naval", (sid, way))
            for kind, way, mid in self.KEPT.get(sid, []):
                self.assertFalse(nv.point_ok(kind, way, *mid), (sid, way))
                self.assertTrue(nv.no_berth_at(way, *mid), (sid, way))
                self.assertEqual(nv.line_class(way, *mid), "naval", (sid, way))    # the class stays: only "not a berth"
            kind, way, mid = self.HELD[sid]
            self.assertTrue(nv.point_ok(kind, way, *mid), (sid, way))
            cls = berths.load_classes(sid)
            for e in cls["lines"]:
                if e.get("berth") is False:
                    self.assertTrue(e.get("fixed") and any("berth false" in b for b in e["basis"]), (sid, e["way"]))

    def test_degaussing_pier_stays(self):
        """SLP 230360728 (the c-shaped degaussing pier, FAS 2008): its outer face R:02 meets the first two conditions (the
        owner's photo answers say empty on all 8 days, the radar said "present" on 3 of 8), but ships lie between the two arms
        and the pier's brightness changes from scene to scene (2026-10-26 strong over its whole length, 11-07 weak): it
        stays a berth, with the reason in the basis. hires-1 (2026-11-18): the link bridge to the shore and the row of
        dolphins are no berth; the pier's own faces stay."""
        sites = {s["id"]: s for s in json.loads((ROOT / "sat" / "sites.json").read_text(encoding="utf-8"))["sites"]}
        nv = berths.Berths(sites["SLP"], lines_of(sites["SLP"]), naval=True)
        self.assertTrue(nv.point_ok("pier", 230360728, 109.68984, 18.188029))      # 230360728:R:02
        self.assertFalse(nv.no_berth_at(230360728, 109.68984, 18.188029))
        cls = berths.load_classes("SLP")
        e = next(e for e in cls["lines"] if e["way"] == 230360728 and e.get("berth") is not False)
        self.assertTrue(e.get("fixed") and any("消磁施設" in b and "berth false）にしない" in b for b in e["basis"]))



class HiresAddedLinesTest(unittest.TestCase):
    """2026-11-18 (the owner: "go on"): quays that berth warships on the 0.3-0.6 m imagery of several dates but had no berth
    line, because OSM has them as a coastline only, are berth lines by an ``added`` entry of the class file (a band along the
    section's display line, naval). The quay lines' version and the land mask are not changed. Shantou's L:39 (the north tip
    of the boat basin's mouth) was read "no berth" in hires-1 by mistake: type 022 boats lie there in 2018-05 and 2023-03."""

    ADDED = {   # site: [(way, the section's middle point)]
        "STU": [(23732560, (116.654529, 23.339554)), (23732560, (116.652937, 23.339088)),   # L:32, L:33: type 022 missile boats
                (23732560, (116.65139, 23.338085))],                                         # L:39: berth again
        "SYL": [(14129398, (109.562533, 18.187043)), (14129398, (109.561172, 18.18641)),    # L:78, L:79, L:80: the carrier
                (14129398, (109.559791, 18.185819))],                                        # on the north face of the big pier
        "LSN": [(696162852, (121.245591, 38.805118)), (696162852, (121.247067, 38.804918))],   # L:01, L:02: the west harbour
        "WHI": [(379500262, (122.125091, 37.509258))],                                      # L:02: the repair yard's quay
    }

    def test_files(self):
        sites = {s["id"]: s for s in json.loads((ROOT / "sat" / "sites.json").read_text(encoding="utf-8"))["sites"]}
        for sid, rows in self.ADDED.items():
            nv = berths.Berths(sites[sid], lines_of(sites[sid]), naval=True)
            for way, mid in rows:
                self.assertTrue(nv.point_ok("coastline", way, *mid), (sid, way, mid))
                self.assertFalse(nv.no_berth_at(way, *mid), (sid, way, mid))
                self.assertEqual(nv.line_class(way, *mid), "naval", (sid, way, mid))
            added = [e for e in berths.load_classes(sid)["lines"] if e.get("added_utc") == "2026-11-18"]
            self.assertEqual(len(added), 1, sid)
            self.assertTrue(added[0].get("added") and added[0].get("fixed") and added[0]["class"] == "naval", sid)


class BerthReview1211Test(unittest.TestCase):
    """berth-review-1211 (2026-12-11, the owner: every quay where warships berth is counted, none where they do not):
    the NW quay of Longpo (SLP, coastline 14125006) is a naval berth in sector A4; the counted sections that fell in
    sector B now sit in naval sectors; the Lianyungang jetty of the white government ships is civil."""

    @unittest.skipUnless(np is not None, "numpy not installed")   # quay_lines needs numpy
    def test_slp_nw_quay(self):
        b = berths.for_site(SITES["SLP"], naval=True)
        self.assertEqual(b.line_class(14125006, 109.6916, 18.2197), "naval")
        self.assertNotEqual(b.line_class(14125006, 109.6885, 18.2168), "naval")   # south of A4: the sub-base shore (A1)
        self.assertNotEqual(b.line_class(14125006, 109.7054, 18.2169), "naval")   # the open coast to the east
        a4 = next(x for x in SITES["SLP"]["sectors"] if x["id"] == "A4")
        self.assertEqual(a4["role"], "naval")

    def test_new_naval_sectors(self):
        want = {"LSN": "A2", "STU": "A3", "SYL": "A4", "HPU": "A2", "SLP": "A4"}
        for sid, sec in want.items():
            self.assertEqual(next(x for x in SITES[sid]["sectors"] if x["id"] == sec)["role"], "naval", sid)

    @unittest.skipUnless(np is not None, "numpy not installed")
    def test_lyg_government_jetty(self):
        b = berths.for_site(SITES["LYG"], naval=True)
        self.assertEqual(b.line_class(1062479732, 119.4508, 34.7565), "civil")


@unittest.skipUnless(np is not None, "numpy not installed")
class EsriPiersTest(unittest.TestCase):
    """naval-1 (2026-11-05): the piers read from Esri World Imagery (QDH -1..-4, QJG -2 in place of the S2 line -1) are
    berth lines only in the naval variant (scenes from NAVAL_SINCE), naval, and never lie on an existing line (a band
    pixel within quay.own_tolerance_m of two lines is owned by both: a ship would be counted twice)."""
    NEW = {"QDH": [-1, -2, -3, -4], "QJG": [-2]}

    def test_berth_only_from_naval_since(self):
        for sid, ids in self.NEW.items():
            site, lines = SITES[sid], lines_of(SITES[sid])
            ways = {w["id"]: w for w in lines["ways"]}
            b1, nv = berths.Berths(site, lines), berths.Berths(site, lines, naval=True)
            for i in ids:
                c = ways[i]["coords"]
                self.assertEqual(ways[i]["kind"], "pier", (sid, i))
                self.assertFalse(b1.stretch_ok("pier", i, c), (sid, i))           # berth-1 (before NAVAL_SINCE): out
                self.assertTrue(nv.stretch_ok("pier", i, c), (sid, i))            # naval-1: a berth line
                self.assertEqual(nv.stretch_class(i, c), "naval", (sid, i))
        self.assertNotIn(-1, {w["id"] for w in lines_of(SITES["QJG"])["ways"]})   # the S2 line is replaced, not doubled

    def test_osm_part_unchanged(self):
        for sid, old in (("QDH", 1), ("QJG", 2)):
            prev = json.loads((ROOT / "sat" / "masks" / f"{sid}-quay-v{old}.json").read_text(encoding="utf-8"))
            osm = lambda d: [w for w in d["ways"] if w["id"] > 0]
            self.assertEqual(osm(lines_of(SITES[sid])), osm(prev), sid)

    def test_no_line_on_another(self):
        from sat import quay
        tol = quay.DEFAULTS["own_tolerance_m"]
        for sid, ids in self.NEW.items():
            ways = lines_of(SITES[sid])["ways"]
            lat0 = SITES[sid]["center_lat"]
            mx, my = 111320.0 * np.cos(np.radians(lat0)), 111132.0
            for i in ids:
                c = np.array(next(w for w in ways if w["id"] == i)["coords"], float)
                pts = [c[0] + (c[1] - c[0]) * t for t in np.linspace(0.2, 1.0, 9)]   # past the root on the shore
                for w in ways:
                    if w["id"] == i:
                        continue
                    o = np.array(w["coords"], float)
                    for p in pts:
                        d = min(_seg_m(p, a, b, mx, my) for a, b in zip(o, o[1:]))
                        self.assertGreater(d, tol, (sid, i, w["id"]))


@unittest.skipUnless(np is not None, "numpy not installed")   # sat.run needs numpy
class QuayAttributionTest(unittest.TestCase):
    """The quay GeoJSON credits the lines drawn from imagery (1部の審査 PR #73): Esri for QDH -1..-4 and QJG -2, Copernicus
    for the S2 line QJG -1 (v2); a site with OSM lines only (Zhanjiang) keeps the OSM-only text."""

    def test_credits(self):
        from sat import run
        zjg = run.quay_fc_attribution("2026", [SITES["ZJG"]])
        self.assertEqual(zjg, run.quay_fc_attribution("2026"))
        self.assertIn("線の幾何は OpenStreetMap に由来）", zjg["license"])
        self.assertNotIn("Esri", zjg["attribution"])
        for sid in ("QDH", "QJG"):
            a = run.quay_fc_attribution("2026", [SITES[sid]])
            for k in ("attribution", "license"):
                self.assertIn("Source: Esri, Vantor, Earthstar Geographics, and the GIS User Community", a[k], (sid, k))
                self.assertIn("一部は衛星画像の目視判読", a[k], (sid, k))
                self.assertIn("© OpenStreetMap contributors", a[k], (sid, k))
            self.assertIn("ODbL", a["license"])
        self.assertIn("Copernicus Sentinel data 2026", run.quay_fc_attribution(None, [SITES["QJG"]])["license"])
        self.assertNotIn("Copernicus", run.quay_fc_attribution(None, [SITES["QDH"]])["license"])
        self.assertEqual(run.manual_line_credits(SITES["MAW"]), [])   # MAW -1 follows an OSM outline


def _seg_m(p, a, b, mx, my) -> float:
    px, py, ax, ay, bx, by = p[0] * mx, p[1] * my, a[0] * mx, a[1] * my, b[0] * mx, b[1] * my
    dx, dy = bx - ax, by - ay
    dd = dx * dx + dy * dy
    t = 0.0 if dd == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / dd))
    return float(np.hypot(px - ax - t * dx, py - ay - t * dy))


if __name__ == "__main__":
    unittest.main()
