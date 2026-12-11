import math
import unittest
from datetime import datetime, timezone

from notam import attribution as A
from notam import launch_zones as Z
from notam import launches as L

NOW = datetime(2026, 11, 1, 0, 0, tzinfo=timezone.utc)
TEXT = {"fall": "SPACE DEBRIS. AREA BOUNDED BY", "rocket": "ROCKET LAUNCHING.", "closure": "A TEMPORARY DANGER AREA ESTABLISHED"}


def dest(lat, lon, az, km):
    d, la, lo, a = km / A.EARTH_KM, math.radians(lat), math.radians(lon), math.radians(az)
    la2 = math.asin(math.sin(la) * math.cos(d) + math.cos(la) * math.sin(d) * math.cos(a))
    lo2 = lo + math.atan2(math.sin(a) * math.sin(d) * math.cos(la), math.cos(d) - math.sin(la) * math.sin(la2))
    return round(math.degrees(la2), 4), round(math.degrees(lo2), 4)


def strip(pad, az, km, length=100, width=40):
    """A debris area downrange of a pad: a rectangle whose long side lies along the flight."""
    c = dest(pad[0], pad[1], az, km)
    h = A.heading_at(pad, c)
    f, b = dest(c[0], c[1], h, length / 2), dest(c[0], c[1], (h + 180) % 360, length / 2)
    return [list(dest(f[0], f[1], (h + 90) % 360, width / 2)), list(dest(f[0], f[1], (h - 90) % 360, width / 2)),
            list(dest(b[0], b[1], (h - 90) % 360, width / 2)), list(dest(b[0], b[1], (h + 90) % 360, width / 2))]


def notice(key, shape, start="2026-11-01T01:00:00Z", end="2026-11-01T03:00:00Z", kind="fall", source="maritime", **more):
    """A stored notice, as notam/launch_zones.py normalises it. `shape`: a point (a 20 km circle) or a ring of corners."""
    shapes = [{"kind": "polygon", "points": shape}] if isinstance(shape[0], (list, tuple)) else [{"kind": "circle", "points": [list(shape)], "radius": 20000}]
    evidence = ["cn-closure"] if kind == "closure" else []
    text = more.pop("text", f"{key} {TEXT[kind]}") if kind != "closure" else f"{key} NOTAMN Q)ZXXX/QRDCA/IV/BO/W/000/999/ E) {TEXT[kind]}"
    return Z.normalise({"key": f"{source}:{key}", "id": key, "source": source, "first_seen_utc": "2026-10-30T00:00:00Z",
                        "start_utc": start, "end_utc": end, "evidence": evidence, "shapes": shapes, "text": text, **more})


def events(ns, ll2=None, now=NOW):
    return L.events({n["key"]: n for n in ns}, ll2 or [], now)


def launch(ll2_id, site, net, **more):
    lat, lon = (L.SITES[site][:2] if isinstance(site, str) else site)
    return {"ll2_id": ll2_id, "name": f"{ll2_id} | payload", "status": "Go", "net_utc": net, "lat": lat, "lon": lon, "rocket": ll2_id, **more}


class Sources(unittest.TestCase):
    def test_places_that_line_up_point_back_to_the_site(self):
        pad = L.SITES["酒泉"][:2]
        ev, _ = events([notice(f"a{i}", dest(*pad, 150, km)) for i, km in enumerate((500, 1300, 2400))])
        self.assertEqual(len(ev), 1)
        self.assertEqual((ev[0]["method"], ev[0]["site"], len(ev[0]["areas"])), ("aligned", "酒泉", 3))
        self.assertAlmostEqual(ev[0]["azimuth_deg"], 150, delta=1.5)
        self.assertAlmostEqual(ev[0]["inclination_deg"], 67.8, delta=1.5)

    def test_due_east_from_wenchang_gives_low_inclination(self):
        self.assertAlmostEqual(L.inclination(L.SITES["文昌"][0], 90), 19.6, delta=0.2)

    def test_one_round_area_names_no_site_and_separate_times_are_separate(self):
        pad = L.SITES["西昌"][:2]
        ev, _ = events([notice("x", dest(*pad, 120, 400)), notice("y", dest(*pad, 120, 900), "2026-11-05T01:00:00Z", "2026-11-05T02:00:00Z")])
        self.assertEqual([(e["method"], e["site"]) for e in ev], [("none", None), ("none", None)])   # once the nearest site

    def test_the_long_side_of_one_area_points_back_at_its_site(self):
        ev, _ = events([notice("x", strip(L.SITES["太原"][:2], 190, 2000))])
        self.assertEqual((ev[0]["method"], ev[0]["site"]), ("axis", "太原"))
        self.assertAlmostEqual(ev[0]["azimuth_deg"], 190, delta=1)
        # 西昌, 文昌 and the Sulu Sea lie on one line: an area there, alone, points back at both
        ev, _ = events([notice("x", strip(L.SITES["文昌"][:2], 141, 1400))])
        self.assertEqual((ev[0]["method"], ev[0]["site"], ev[0]["site_candidates"]), ("none", None, ["文昌", "西昌"]))

    def test_an_area_used_from_one_site_before_is_that_site_s_again(self):
        # 2026-11: B5831/26, the Sulu Sea area of 文昌's launches, was given to a 西昌 launch whose time fell in one of
        # its daily slots. The same area with 文昌's own pad closure (琼航警) had been used from 文昌 before.
        wen = L.SITES["文昌"][:2]
        sulu = strip(wen, 141, 1400)
        before = [notice("琼航警1/26", wen, "2026-10-20T07:00:00Z", "2026-10-20T09:00:00Z", "rocket", text="琼航警1/26，南海，进行火箭发射"),
                  notice("B1/26", sulu, "2026-10-20T07:10:00Z", "2026-10-20T07:40:00Z", source="aviation", text="B1/26 EST FALL AREA OF UNBURNED DEBRIS")]
        later = notice("B2/26", sulu, "2026-11-05T07:00:00Z", "2026-11-05T10:00:00Z", source="aviation", text="B2/26 EST FALL AREA OF UNBURNED DEBRIS")
        ll2 = [launch("LM12", "文昌", "2026-10-20T07:25:00Z", status="Success"), launch("LM2D", "西昌", "2026-11-05T09:38:00Z")]
        ev, rec = events(before + [later], ll2, datetime(2026, 11, 1, tzinfo=timezone.utc))
        got = {tuple(e["notices"]): (e["method"], e["site"]) for e in ev}
        self.assertEqual(got[("aviation:B2/26",)], ("axis", "文昌"))
        self.assertIsNone(next(r for r in rec if r["ll2_id"] == "LM2D")["event_index"])
        # with nothing known of the area, the 西昌 launch whose time it holds takes it
        ev, rec = events([later], ll2[1:], datetime(2026, 11, 1, tzinfo=timezone.utc))
        self.assertEqual((ev[0]["method"], ev[0]["site"]), ("schedule", "西昌"))

    def test_scattered_areas_are_not_forced_onto_a_site(self):
        ev, _ = events([notice("p", (30.0, 125.0)), notice("q", (20.0, 135.0)), notice("r", (35.0, 140.0))])
        self.assertEqual({(e["method"], e["site"]) for e in ev}, {("none", None)})

    def test_two_round_areas_that_line_up_with_a_site_are_not_enough(self):
        # 太原 lies on one line with (30N 125E) and (20N 135E); two places line up with one of the sites by chance
        ty = L.SITES["太原"][:2]
        two = [notice("p", dest(*ty, 125, 1500)), notice("q", dest(*ty, 125, 2600))]
        self.assertEqual({(e["method"], e["site"]) for e in events(two)[0]}, {("none", None)})
        # ... a long side that points back at the site is the second sign
        ev, _ = events([two[0], notice("q", strip(ty, 125, 2600))])
        self.assertEqual([(e["method"], e["site"]) for e in ev], [("aligned", "太原")])
        # ... or closures of the site's own country that begin together
        cn = [notice("A1/26", strip(ty, 125, 300, 30, 30), "2026-11-01T01:00:00Z", "2026-11-01T01:30:00Z", "closure", "aviation"),
              notice("A2/26", strip(ty, 125, 700, 30, 30), "2026-11-01T01:01:00Z", "2026-11-01T01:35:00Z", "closure", "aviation")]
        self.assertEqual([(e["method"], e["site"]) for e in events(cn)[0]], [("aligned", "太原")])

    def test_duplicate_places_count_once(self):
        p = dest(*L.SITES["太原"][:2], 170, 800)
        ev, _ = events([notice("1", p, source="aviation", text="1 ROCKET DEBRIS"), notice("M1", (p[0] + 0.05, p[1]))])
        self.assertEqual((len(ev), len(ev[0]["areas"]), len(ev[0]["notices"])), (1, 1, 2))

    def test_a_launch_of_the_schedule_takes_the_notices_that_hold_its_time_on_its_track(self):
        pad = L.SITES["酒泉"][:2]
        ns = [notice(f"a{i}", dest(*pad, 150, km)) for i, km in enumerate((500, 1300))]
        ll2 = [launch("x", "酒泉", "2026-11-01T02:10:00Z", name="Long March 2D | Yaogan", status="Success", orbit="SSO"),
               launch("y", "西昌", "2026-11-01T02:10:00Z"),
               {"ll2_id": "z", "name": "Falcon 9", "net_utc": "2026-11-01T02:10:00Z", "lat": 28.5, "lon": -80.6}]
        ev, rec = events(ns, ll2)
        self.assertEqual([(r["ll2_id"], r["event_index"]) for r in rec], [("x", 0), ("y", None)])  # z is outside East Asia
        self.assertEqual((ev[0]["method"], ev[0]["site"], ev[0]["recorded_launches"][0]["name"]), ("schedule", "酒泉", "Long March 2D | Yaogan"))
        self.assertAlmostEqual(ev[0]["azimuth_deg"], 150, delta=1.5)

    def test_a_notice_goes_to_one_launch_only(self):
        # two launches on one day; the area lies downrange of both pads, and its slot holds only the second
        wen = L.SITES["文昌"][:2]
        sulu = notice("B1/26", strip(wen, 141, 1400), "2026-11-05T21:10:00Z", "2026-11-05T21:39:00Z", source="aviation", text="B1/26 EST FALL AREA OF UNBURNED DEBRIS")
        ll2 = [launch("LM2C", "西昌", "2026-11-05T15:58:00Z", window_start_utc="2026-11-05T15:52:00Z", window_end_utc="2026-11-05T16:16:00Z"),
               launch("LM12", "文昌", "2026-11-05T21:17:00Z")]
        ev, rec = events([sulu], ll2)
        self.assertEqual({r["ll2_id"]: r["event_index"] for r in rec}, {"LM2C": None, "LM12": 0})

    def test_a_warning_that_closes_a_launch_point_is_not_another_pad_s_downrange_area(self):
        # 琼航警221/26 (the sea around 文昌's pad) was taken for a stage area of a 西昌 launch five hours earlier
        wen = L.SITES["文昌"][:2]
        pad = notice("琼航警221/26", wen, "2026-11-05T15:20:00Z", "2026-11-05T17:20:00Z", "rocket", text="琼航警221/26，南海，在以…为中心的圆形区域内进行火箭发射")
        ev, rec = events([pad], [launch("LM2C", "西昌", "2026-11-05T15:58:00Z")])
        self.assertIsNone(rec[0]["event_index"])
        self.assertEqual((ev[0]["method"], ev[0]["site"]), ("stated", "文昌"))

    def test_bearings_a_site_does_not_launch_on(self):
        # P5648/26, a debris corridor in the Pacific, was given to a ボストーチヌイ launch on a south-east bearing
        vos = L.SITES["ボストーチヌイ"][:2]
        n = notice("P1/26", dest(*vos, 130, 3000), "2026-11-14T01:00:00Z", "2026-11-14T05:00:00Z", source="aviation", text="P1/26 AEROSPACE FLIGHT ACTIVITY")
        ev, rec = events([n], [launch("Soyuz", "ボストーチヌイ", "2026-11-14T01:16:00Z")])
        self.assertIsNone(rec[0]["event_index"])
        self.assertEqual(ev[0]["method"], "none")

    def test_a_notice_of_many_days_near_a_launch_needs_the_track(self):
        # D3775/26 and P6086/26 (12/10-15, 0000-0300 daily) were issued for the 酒泉 launch that then flew at 23:27 on 12/9,
        # 33 minutes before their first slot; a 太原 launch at 03:10 on 12/11 was nearer in time.
        jq, ty = L.SITES["酒泉"][:2], L.SITES["太原"][:2]
        ecs = dest(*jq, 106, 2700)
        periods = [{"start_utc": f"2026-12-{d}T00:00:00Z", "end_utc": f"2026-12-{d}T03:00:00Z"} for d in range(10, 16)]
        prelim = notice("P6086/26", ecs, "2026-12-10T00:00:00Z", "2026-12-15T03:00:00Z", source="aviation", text="P6086/26 AEROSPACE FLIGHT ACTIVITY", periods=periods)
        own = [notice("A1/26", strip(jq, 106, 600, 30, 30), "2026-12-09T23:19:00Z", "2026-12-09T23:41:00Z", "closure", "aviation"),
               notice("A2/26", strip(jq, 106, 800, 30, 30), "2026-12-09T23:20:00Z", "2026-12-09T23:45:00Z", "closure", "aviation")]
        ll2 = [launch("LM4B-J", "酒泉", "2026-12-09T23:27:00Z", window_start_utc="2026-12-09T23:19:00Z", window_end_utc="2026-12-09T23:41:00Z"),
               launch("LM4B-T", "太原", "2026-12-11T03:10:00Z", window_start_utc="2026-12-11T03:03:00Z", window_end_utc="2026-12-11T03:31:00Z")]
        self.assertLess(A.distance_km(ty, ecs), A.MAX_KM)
        ev, rec = events(own + [prelim], ll2, datetime(2026, 12, 4, tzinfo=timezone.utc))
        self.assertEqual({r["ll2_id"]: r["event_index"] for r in rec}, {"LM4B-J": 0, "LM4B-T": None})
        self.assertIn("aviation:P6086/26", ev[0]["notices"])
        # alone, with no track to lie on, it is no launch's; Korea's notice of the same days is in the same group
        kr = notice("D3775/26", dest(*jq, 106, 2640), "2026-12-10T00:00:00Z", "2026-12-15T03:00:00Z", source="aviation",
                    text="D3775/26 Q)RKRR/QRDCA/ TEMPO DANGER AREA ACT AS FLW DUE TO CHINA SPACE ACTIVITY", periods=periods)
        ev, rec = events([prelim, kr], ll2, datetime(2026, 12, 4, tzinfo=timezone.utc))
        self.assertEqual([r["event_index"] for r in rec], [None, None])
        self.assertEqual([(e["method"], sorted(e["notices"])) for e in ev], [("none", ["aviation:D3775/26", "aviation:P6086/26"])])

    def test_a_notice_for_another_day_of_a_launch_still_ahead(self):
        # P6145/26: areas on the track of the sea launch of 12/15 03:15, in force 12/17-22 at 0200-0600 daily
        pad = (35.15, 120.7667)
        periods = [{"start_utc": f"2026-12-{d}T02:00:00Z", "end_utc": f"2026-12-{d}T06:00:00Z"} for d in range(17, 23)]
        n = notice("P6145/26", strip(pad, 137, 1300), "2026-12-17T02:00:00Z", "2026-12-22T06:00:00Z", source="aviation", text="P6145/26 AEROSPACE FLIGHT ACTIVITY", periods=periods)
        ll2 = [launch("K1", pad, "2026-12-15T03:15:00Z", pad="Yellow Sea (launch location 6)")]
        ev, rec = events([n], ll2, datetime(2026, 12, 11, tzinfo=timezone.utc))
        self.assertEqual((rec[0]["event_index"], ev[0]["other_day"], ev[0]["site"]), (0, ["aviation:P6145/26"], "海陽（海上発射）"))
        # once the launch time is past, the notice stands for a launch of its own from the same waters
        ev, rec = events([n], [dict(ll2[0], status="Success")], datetime(2026, 12, 16, tzinfo=timezone.utc))
        self.assertIsNone(rec[0]["event_index"])
        self.assertEqual((ev[0]["method"], ev[0]["site"]), ("axis", "海陽（海上発射）"))

    def test_nearness_in_time_alone_ties_nothing(self):
        # a 酒泉 launch at 03:00 and a Philippine area three hours later: downrange of 酒泉 by distance and bearing only
        jq = L.SITES["酒泉"][:2]
        late = notice("B1/26", dest(*jq, 150, 3500), "2026-11-01T06:00:00Z", "2026-11-01T06:40:00Z", source="aviation", text="B1/26 EST FALL AREA OF UNBURNED DEBRIS")
        ev, rec = events([late], [launch("LM2D", "酒泉", "2026-11-01T03:00:00Z")])
        self.assertIsNone(rec[0]["event_index"])
        # its long side pointing back at the pad is a sign of its own
        late = notice("B1/26", strip(jq, 150, 3500), "2026-11-01T06:00:00Z", "2026-11-01T06:40:00Z", source="aviation", text="B1/26 EST FALL AREA OF UNBURNED DEBRIS")
        self.assertEqual(events([late], [launch("LM2D", "酒泉", "2026-11-01T03:00:00Z")])[1][0]["event_index"], 0)

    def test_a_warning_with_the_launch_point_and_the_debris_areas_in_one(self):
        # 鲁航警906/26: "…进行海上火箭发射活动。安全管控区域一为以35-23.50N 119-35.92E为中心…残骸落区…": a "fall" notice by its kind
        n = Z.normalise({"key": "maritime:鲁航警906/26", "id": "鲁航警906/26", "source": "maritime", "first_seen_utc": "2026-10-15T00:00:00Z",
                         "start_utc": "2026-10-18T22:00:00Z", "end_utc": "2026-10-19T07:00:00Z",
                         "shapes": [{"kind": "circle", "points": [[35.3917, 119.5987]], "radius": 3000},
                                    {"kind": "polygon", "points": strip((35.3917, 119.5987), 150, 60, 50, 22)}],
                         "text": "鲁航警906/26，黄海，“东方航天港”轮在日照水域进行海上火箭发射活动。安全管控区域一为以35-23.50N 119-35.92E为中心，3千米为半径的圆形区域…火箭残骸落区"})
        self.assertEqual((n["kind"], n["launch_text"]), ("fall", True))
        self.assertEqual(A.launch_point(n), (35.3917, 119.5987))
        ev, _ = events([n], [], datetime(2026, 10, 16, tzinfo=timezone.utc))
        self.assertEqual((ev[0]["method"], ev[0]["site"], ev[0]["site_latlon"]), ("stated", "海陽（海上発射）", [35.3917, 119.5987]))
        # a debris warning that only mentions a rocket gives no launch point
        self.assertFalse(notice("x", (30.0, 125.0))["launch_text"])

    def test_a_corridor_over_the_listed_point_of_a_sea_site_does_not_reach_it(self):
        # A6095/26, the Yellow Sea part of a corridor from 酒泉, runs over 海陽's listed point (35.0N 122.0E)
        n = notice("A6095/26", [[36.211, 121.187], [35.09, 124.0], [32.918, 124.0], [34.499, 120.216]], "2026-11-25T00:08:00Z", "2026-11-25T00:50:00Z", "closure", "aviation")
        ev, _ = events([n])
        # ... and its long side, cut at the FIR boundary, points at 太原: from a NOTAM alone that is a candidate, not the site
        self.assertEqual((ev[0]["method"], ev[0]["site"], ev[0]["site_candidates"]), ("none", None, ["太原"]))

    def test_a_ring_across_the_date_line_does_not_hold_the_rest_of_the_world(self):
        # NAVAREA XI 26-0504: a corridor from 144E to 160W (NOTAM Watch gives -180..180); 種子島 was "inside" it
        ring = [[23.93, 144.62], [29.47, 165.17], [31.17, 178.0], [31.35, -171.45], [30.55, -161.25], [27.0, -161.0], [27.5, 178.0], [25.0, 165.0], [21.0, 145.0]]
        area = {"centre": (28.0, 172.0), "ring": ring, "parts": [ring], "radius_km": None, "axis": None, "length_km": 5000}
        self.assertFalse(A.on_pad(area, L.SITES["種子島"][:2]))
        self.assertFalse(A.on_pad(area, L.SITES["文昌"][:2]))
        self.assertTrue(A._inside((29.0, 179.5), ring))
        self.assertTrue(A._inside((29.0, -179.5), ring))

    def test_a_launch_at_sea_far_from_the_known_sea_site_is_named_after_its_sea(self):
        self.assertEqual(A.site_name((21.1333, 112.6833), L.SITES, {"pad": "South China Sea (launch location 4)"}), "南シナ海（海上発射）")
        self.assertEqual(A.site_name((35.15, 120.7667), L.SITES, {"pad": "Yellow Sea (launch location 6)"}), "海陽（海上発射）")
        self.assertEqual(A.site_name((19.5975, 110.9365), L.SITES, {"pad": "Commercial LC-2"}), "文昌")


class Areas(unittest.TestCase):
    def test_two_areas_written_as_one_line_are_two_rings(self):
        # P6145/26 "AREA1: a-b-c-d-a AREA2: e-f-g-h-e" arrives from NOTAM Watch as one line of ten points
        a = [[25.88, 130.32], [25.72, 130.08], [26.45, 129.42], [26.62, 129.65]]
        b = [[26.15, 130.08], [25.98, 129.85], [26.72, 129.18], [26.88, 129.42]]
        rings = A.rings_of([{"kind": "line", "points": a + [a[0]] + b + [b[0]]}])
        self.assertEqual(rings, [a, b])
        self.assertEqual(A.rings_of([{"kind": "line", "points": a}]), [])          # a route, not an area

    def test_corners_given_as_points_are_one_ring_when_the_text_says_so(self):
        pts = [{"kind": "point", "points": [p]} for p in ([15.27, 110.76], [14.37, 110.72], [14.39, 110.17], [15.29, 110.2])]
        self.assertEqual(len(A.rings_of(pts, "WRECKAGE FROM THE ROCKET WILL FALL IN AREA BOUNDED BY THE LINES JOINING")), 1)
        self.assertEqual(A.rings_of(pts, "ROCKET FIRING"), [])

    def test_the_long_side_of_an_area(self):
        pad = L.SITES["文昌"][:2]
        n = notice("x", strip(pad, 141, 1400))
        self.assertAlmostEqual(n["areas"][0]["axis"], A.heading_at(pad, n["areas"][0]["centre"]) % 180, delta=0.5)
        self.assertIsNone(notice("x", strip(pad, 141, 1400, 55, 9))["areas"][0]["axis"])    # a sliver along an FIR boundary
        self.assertIsNone(notice("x", strip(pad, 141, 1400, 32, 31))["areas"][0]["axis"])   # a square

    def test_a_notice_with_only_the_centre_of_its_q_line_has_no_area(self):
        n = Z.normalise({"key": "aviation:Z0935/26", "id": "Z0935/26", "source": "aviation", "first_seen_utc": "2026-12-10T08:00:00Z",
                         "start_utc": "2026-12-10T07:13:00Z", "end_utc": "2026-12-10T15:00:00Z", "shapes": [{"kind": "point", "points": [[35.5833, 127.0]]}],
                         "text": "Z0935/26 NOTAMN\nQ)RKRR/QWMLW/IV/BO/W/000/999/3535N12700E999\nE)MISSILE LAUNCHED FROM NORTH KOREA"})
        self.assertTrue(n["q_only"])
        self.assertEqual(n["areas"], [])
        self.assertFalse(A.usable(n))


class History(unittest.TestCase):
    def test_history_keeps_first_seen(self):
        h = L.merge({}, {"retrieved_utc": "2026-11-01T00:00:00Z", "notices": [{"key": "k"}]})
        h = L.merge(h, {"retrieved_utc": "2026-11-02T00:00:00Z", "notices": [{"key": "k"}]})
        self.assertEqual((h["notices"]["k"]["first_seen_utc"], h["notices"]["k"]["last_seen_utc"]),
                         ("2026-11-01T00:00:00Z", "2026-11-02T00:00:00Z"))

    def test_backfill_gives_old_notices_their_publisher_url_and_location(self):
        kaiho = "https://www1.kaiho.mlit.go.jp/TUHO/keiho/cgi/disp_warnings.cgi?TYPE=NAVAREA11&TANA=260486&LANG=JP"
        h = {"notices": {
            "maritime:NAVAREA XI 26-0486": {"key": "maritime:NAVAREA XI 26-0486", "source": "maritime"},
            "maritime:M2": {"key": "maritime:M2", "source": "maritime"},
            "maritime:M3": {"key": "maritime:M3", "source": "maritime", "url": "https://kept.example/"},
            "maritime:M4": {"key": "maritime:M4", "source": "maritime"},
            "aviation:P5747/26": {"key": "aviation:P5747/26", "source": "aviation", "authority": "RJJJ"},
            "aviation:A1": {"key": "aviation:A1", "source": "aviation", "authority": "ZBPE"},
        }}
        military = {"items": [
            {"key": "maritime:NAVAREA XI 26-0486", "issuer": {"code": None}, "source": {"url": kaiho}},
            {"key": "maritime:M3", "source": {"url": "https://other.example/"}},
            {"key": "maritime:M4", "source": {"url": "javascript:alert(1)"}},
            {"key": "aviation:P5747/26", "issuer": {"code": "RJJJ"}, "source": {"url": L.FAA_SEARCH}},
        ]}
        n = L.backfill_links(h, military)["notices"]
        self.assertEqual(n["maritime:NAVAREA XI 26-0486"]["url"], kaiho)
        self.assertNotIn("url", n["maritime:M2"])
        self.assertEqual(n["maritime:M3"]["url"], "https://kept.example/")
        self.assertNotIn("url", n["maritime:M4"])
        self.assertEqual((n["aviation:P5747/26"]["url"], n["aviation:P5747/26"]["location"]), (L.FAA_SEARCH, "RJJJ"))
        self.assertEqual((n["aviation:A1"]["url"], n["aviation:A1"]["location"]), (L.FAA_SEARCH, "ZBPE"))
        self.assertEqual(L.backfill_links({"notices": {}}, None), {"notices": {}})

    def test_the_end_of_a_notam_is_kept_only_for_the_notices_stored_here_and_the_collections_are_logged(self):
        ended = [{"by": "P6267/26", "how": "cancelled", "location": "RJJJ", "at": "2026-12-11T03:52:00Z"}]
        h = L.merge({}, {"retrieved_utc": "2026-12-11T00:00:00Z", "notices": [{"key": "aviation:P6201/26"}],
                         "replaced": {"aviation:P6201/26": ended, "aviation:V2703/26": [{"by": "V3828/26", "how": "replaced", "location": "VVHN", "at": None}]}})
        self.assertEqual(h["replaced"], {"aviation:P6201/26": ended})
        h = L.merge(h, {"retrieved_utc": "2026-12-11T06:00:00Z", "notices": []})          # an extract without the field (an older run)
        self.assertEqual((h["replaced"], h["retrievals"]), ({"aviation:P6201/26": ended}, ["2026-12-11T00:00:00Z", "2026-12-11T06:00:00Z"]))

    def test_notices_of_a_launching_country_get_only_its_own_sites(self):
        a = {"key": "aviation:A6229/26", "id": "A6229/26", "source": "aviation", "start_utc": "2026-11-27T12:51:00Z", "end_utc": "2026-11-27T13:37:00Z",
             "evidence": ["cn-closure"], "first_seen_utc": "2026-11-27T00:00:00Z",
             "shapes": [{"kind": "polygon", "points": [[36.2308, 101.9236], [35.7197, 102.1872], [35.3953, 101.2483], [35.905, 100.9847]]}],
             "text": "A6229/26 NOTAMN Q)ZLHW/QRTCA/IV/BO/W/000/999/ A)ZLHW E) ALL ACFT ARE FORBIDDEN TO FLY INTO THE AREA"}
        b = {"key": "aviation:A6107/26", "id": "A6107/26", "source": "aviation", "start_utc": "2026-11-27T12:53:00Z", "end_utc": "2026-11-27T13:15:00Z",
             "evidence": ["cn-closure"], "first_seen_utc": "2026-11-27T00:00:00Z",
             "shapes": [{"kind": "polygon", "points": [[38.1333, 107.9333], [37.95, 108.0], [37.85, 107.55], [38.0333, 107.4833]]}],
             "text": "A6107/26 NOTAMN Q)ZLHW/QRDCA/IV/BO/W/000/999/3800N10745E012 A)ZLHW E) A TEMPORARY DANGER AREA ESTABLISHED"}
        ns = [Z.normalise(n) for n in (a, b)]
        self.assertEqual({n["country"] for n in ns}, {"CN"})
        ev, _ = events(ns)
        self.assertEqual(len(ev), 1)
        self.assertEqual(L.SITES[ev[0]["site"]][2], "CN")   # once 西海（東倉里）, North Korea
        self.assertEqual(ev[0]["site"], "太原")              # Long March 6A, Taiyuan, 2026-11-27 13:05 UTC (Launch Library 2)
        # a Chinese notice is for a Chinese launch: never a pad of another country, however well the place fits
        self.assertFalse(A.allowed(ns[0], "KP"))
        self.assertTrue(A.allowed(ns[0], "CN"))
        # Japan and the Philippines publish other countries' downrange areas: they do not decide, unless the text names the actor
        ph = notice("B1/26", (9.1, 119.2), source="aviation", text="B1/26 Q)RPHI/QWMLW/ SPECIAL OPS (AEROSPACE FLT ACT) WILL BE CONDUCTED BY CHINA. EST FALL AREA OF UNBURNED DEBRIS")
        self.assertEqual((ph["country"], ph["actor"]), ("PH", "CN"))
        self.assertTrue(A.allowed(ph, "CN"))
        self.assertFalse(A.allowed(ph, "KR"))
        self.assertTrue(A.allowed(notice("P1/26", (9.1, 119.2), source="aviation", text="P1/26 Q)RJJJ/QXXXX/ AEROSPACE FLIGHT ACTIVITY"), "KR"))


if __name__ == "__main__":
    unittest.main()
