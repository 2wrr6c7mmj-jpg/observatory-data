import math
import unittest

from notam import launches as L


def dest(lat, lon, az, km):
    d, la, lo, a = km / L.EARTH_KM, math.radians(lat), math.radians(lon), math.radians(az)
    la2 = math.asin(math.sin(la) * math.cos(d) + math.cos(la) * math.sin(d) * math.cos(a))
    lo2 = lo + math.atan2(math.sin(a) * math.sin(d) * math.cos(la), math.cos(d) - math.sin(la) * math.sin(la2))
    return round(math.degrees(la2), 4), round(math.degrees(lo2), 4)


def notice(key, point, start="2026-11-01T01:00:00Z", end="2026-11-01T03:00:00Z"):
    return {"key": key, "start_utc": start, "end_utc": end, "shapes": [{"kind": "circle", "points": [list(point)], "radius": 20000}]}


class Inference(unittest.TestCase):
    def test_aligned_areas_point_back_to_the_launch_site(self):
        lat, lon = L.SITES["酒泉"][:2]
        areas = [dest(lat, lon, 150, km) for km in (500, 1300, 2400)]
        ev = L.events([notice(f"a{i}", p) for i, p in enumerate(areas)])
        self.assertEqual(len(ev), 1)
        e = ev[0]
        self.assertEqual((e["method"], e["site"]), ("aligned", "酒泉"))
        self.assertAlmostEqual(e["azimuth_deg"], 150, delta=1.5)
        self.assertAlmostEqual(e["inclination_deg"], 67.8, delta=1.5)

    def test_due_east_from_wenchang_gives_low_inclination(self):
        self.assertAlmostEqual(L.inclination(L.SITES["文昌"][0], 90), 19.6, delta=0.2)

    def test_separate_times_are_separate_events_and_single_area_is_weak(self):
        lat, lon = L.SITES["西昌"][:2]
        ev = L.events([notice("x", dest(lat, lon, 120, 400)),
                       notice("y", dest(lat, lon, 120, 900), "2026-11-05T01:00:00Z", "2026-11-05T02:00:00Z")])
        self.assertEqual([e["method"] for e in ev], ["nearest-only", "nearest-only"])
        self.assertEqual(ev[0]["site"], "西昌")

    def test_scattered_areas_are_not_forced_onto_a_site(self):
        ev = L.events([notice("p", (30.0, 125.0)), notice("q", (20.0, 135.0)), notice("r", (35.0, 140.0))])
        self.assertEqual(ev[0]["method"], "unaligned")

    def test_duplicate_places_count_once(self):
        lat, lon = L.SITES["太原"][:2]
        p = dest(lat, lon, 170, 800)
        ev = L.events([notice("aviation:1", p), notice("maritime:1", (p[0] + 0.05, p[1]))])
        self.assertEqual((len(ev[0]["areas"]), len(ev[0]["notices"])), (1, 2))

    def test_recorded_launch_matches_event_by_time_and_site(self):
        lat, lon = L.SITES["酒泉"][:2]
        ev = L.events([notice(f"a{i}", dest(lat, lon, 150, km)) for i, km in enumerate((500, 1300))])
        ll2 = [{"ll2_id": "x", "name": "Long March 2D | Yaogan", "status": "Success", "net_utc": "2026-11-01T02:10:00Z",
                "lat": 40.96, "lon": 100.30, "rocket": "Long March 2D", "orbit": "SSO", "pad": "LC-43/94"},
               {"ll2_id": "y", "name": "elsewhere", "net_utc": "2026-11-01T02:10:00Z", "lat": 28.25, "lon": 102.03},
               {"ll2_id": "z", "name": "Falcon 9", "net_utc": "2026-11-01T02:10:00Z", "lat": 28.5, "lon": -80.6}]
        rec = L.match_launches(ev, ll2)
        self.assertEqual([(r["ll2_id"], r["event_index"]) for r in rec], [("x", 0), ("y", None)])  # z is outside East Asia
        self.assertEqual(ev[0]["recorded_launches"][0]["name"], "Long March 2D | Yaogan")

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

    def test_notices_of_a_launching_country_get_only_its_own_sites(self):
        from notam import launch_zones as Z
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
        ev = L.events(ns)
        self.assertEqual(len(ev), 1)
        self.assertEqual(L.SITES[ev[0]["site"]][2], "CN")   # once 西海（東倉里）, North Korea
        self.assertEqual(ev[0]["site"], "太原")              # Long March 6A, Taiyuan, 2026-11-27 13:05 UTC (Launch Library 2)
        # one Chinese MSA warning in the East China Sea: the nearest Chinese site, never 済州沖 (South Korea)
        m = {"key": "maritime:沪航警561/26", "id": "沪航警561/26", "source": "maritime", "country": "CN", **notice("x", (31.2, 123.7))}
        self.assertEqual(L.infer_site([(31.2, 123.7)], L.site_countries([m]))["site"], "海陽（海上発射）")
        self.assertEqual(L.infer_site([(31.2, 123.7)])["site"], "済州沖（海上発射）")
        # Japan and the Philippines publish other countries' downrange areas: they do not decide; two launching countries: none
        self.assertIsNone(L.site_countries([{"country": "JP"}, {"country": "PH"}, {}]))
        self.assertIsNone(L.site_countries([{"country": "KR"}, {"country": "JP"}]))  # KR also gives the drop areas of the North's launches
        self.assertEqual(L.infer_site([(31.2, 123.7)], L.site_countries([{"country": "CN"}, {"country": "KP"}])), {"method": "none"})


if __name__ == "__main__":
    unittest.main()
