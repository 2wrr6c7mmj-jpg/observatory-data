import unittest
from datetime import datetime, timezone

from notam import attribution as A
from notam import falls as F
from notam import launch_zones as Z
from notam import launches as L

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
# 2026-12-16..21 (live data): one corridor over the North Pacific in three publishers' notices, a second one that crosses it
# further east at another hour, and an area in the Arafura Sea
RING_A = [[23.9333, 144.6167], [26.15, 151.2333], [27.7667, 156.6], [29.4667, 165.1667], [30.7167, 172.7333], [31.1667, 178.0], [31.2667, -175.0167],
          [31.35, -171.45], [30.55, -161.25], [29.6167, -155.6667], [28.8167, -151.5833], [26.8833, -145.4333], [26.8333, -145.4667], [24.05, -154.5333],
          [23.7667, -156.1833], [24.8667, -159.3167], [27.6333, -167.8167], [29.3833, -175.0], [29.5833, -176.6], [29.6167, -179.9667], [29.4667, 176.2167],
          [29.1833, 170.1667], [28.2, 163.75], [26.65, 156.2833], [23.45, 144.8167]]
RING_A_JP = [[23.9333, 144.6167], [26.15, 151.2333], [27.7667, 156.6], [29.45, 165.0], [28.4, 165.0], [28.2, 163.75], [27.0, 157.8167], [27.0, 155.0], [26.3333, 155.0], [23.45, 144.8167]]
RING_B = [[9.15, 153.7667], [10.8, 156.3], [14.0667, 162.0667], [16.1167, 165.5833], [20.6333, 174.5167], [22.7167, 179.25], [24.85, -176.2167], [25.8833, -173.3333],
          [26.0667, -171.0333], [28.5167, -161.2333], [30.55, -150.2667], [29.3833, -150.25], [26.0167, -153.8167], [24.7667, -154.9], [25.4, -157.7667], [24.9, -161.7],
          [23.1833, -168.5333], [22.1333, -173.1333], [20.2, -179.1167], [19.35, 178.2], [18.2167, 174.9667], [17.0333, 170.2833], [15.1833, 165.9333], [11.9167, 159.4333], [8.8, 154.1]]
ARAFURA = [[-9.902, 137.339], [-9.525, 137.962], [-13.372, 140.369], [-13.753, 139.741]]


def n(nid, ring, text, start=None, end=None, source="maritime"):
    return Z.normalise({"key": f"{source}:{nid}", "id": nid, "source": source, "first_seen_utc": "2026-12-17T00:00:00Z", "start_utc": start, "end_utc": end,
                        "shapes": [{"kind": "polygon", "points": ring}], "text": text})


NOTICES = [
    n("NAVAREA XI 26-0553", RING_A, "NORTH PACIFIC.\nSPACE DEBRIS.\n2345Z TO 0316Z COMMENCING DAILY 20 TO 22\nDEC AND 04 TO 07 JAN 2027.\nAREA BOUNDED BY"),
    n("NAVAREA XI 26-0554", RING_B, "NORTH PACIFIC.\nSPACE DEBRIS.\n2032Z TO 2358Z DAILY 21 TO 23 DEC AND\n05 TO 08 JAN 2027.\nAREA BOUNDED BY"),
    n("P6288/26", RING_A_JP, "P6288/26 NOTAMN\nQ)RJJJ/QXXXX/IV/NBO/E/000/999/2630N15445E573\nD)2345/0316\nE)DUE TO AN AEROSPACE FLIGHT ACTIVITY", "2026-12-20T23:45:00Z", "2026-12-21T03:16:00Z", "aviation"),
    n("HYDROPAC 3711/2026", RING_A, "HYDROPAC 3711/2026\n海域：NORTH PACIFIC / MIDWAY ISLANDS\n内容：宇宙物体の落下・危険な作業・活動", "2027-01-04T00:00:00Z", "2027-01-08T00:00:00Z"),
    n("NAVAREA XI 26-0556", ARAFURA, "ARAFURA SEA.\nSPACE DEBRIS. 211737Z TO 212337Z DEC.\nAREA BOUNDED BY", "2026-12-21T17:37:00Z", "2026-12-21T23:37:00Z"),
]


def built(now=NOW, more=()):
    return Z.build({x["key"]: x for x in [*NOTICES, *more]}, L.SITES, now, [])


class Falls(unittest.TestCase):
    def test_one_entry_an_area_with_every_publisher(self):
        out = built()
        self.assertEqual(out["launches"], [])     # the NOTAM of the Fukuoka FIR (its middle at 155E) is no launch of an unknown site
        self.assertEqual([(x["region"], x["window_start_utc"], [(m["id"], m["role"]) for m in x["notices"]]) for x in out["falls"]], [
            ("北太平洋", "2026-12-20T23:45:00Z", [("NAVAREA XI 26-0553", "main"), ("P6288/26", "main"), ("HYDROPAC 3711/2026", "other_day")]),
            ("アラフラ海", "2026-12-21T17:37:00Z", [("NAVAREA XI 26-0556", "main")]),
            ("北太平洋", "2026-12-21T20:32:00Z", [("NAVAREA XI 26-0554", "main")])])
        self.assertTrue(all(x["site"] is None and x["basis"] == "fall" for x in out["falls"]))
        self.assertEqual(out["falls"][0]["notices"][2]["issuer"], "米国（国家地理空間情報局）")

    def test_the_pacific_is_written_in_one_piece(self):
        for x in built()["falls"]:
            for m in x["notices"]:
                for ring in m["polygons"]:
                    lons = [p[1] for p in ring]
                    self.assertTrue(100 <= min(lons) and max(lons) <= 240 and max(lons) - min(lons) < 90)

    def test_an_area_cut_at_the_date_line_is_one_ring_again(self):
        # HYDROPAC 3738/2026, its corners shortened: west of the line, then east of it
        west = [[9.15, 153.77], [20.63, 174.52], [22.72, 179.25], [23.13, 180], [19.92, 180], [19.35, 178.2], [8.8, 154.1]]
        east = [[23.13, -180], [24.85, -176.22], [30.55, -150.27], [29.38, -150.25], [20.2, -179.12], [19.92, -180]]
        whole = [[9.15, 153.77], [20.63, 174.52], [22.72, 179.25], [24.85, 183.78], [30.55, 209.73], [29.38, 209.75], [20.2, 180.88], [19.35, 178.2], [8.8, 154.1]]
        for b in (east, east[::-1]):
            out = F.shift_east({"polygons": [west, b], "circles": []})["polygons"]
            self.assertEqual(len(out), 1)
            ring = out[0]
            turns = [x[k:] + x[:k] for x in (whole, whole[::-1]) for k in range(len(whole))]
            self.assertIn(ring, turns)
        apart = [[r[0] + 5, r[1]] for r in east]     # another area on the line stays apart
        self.assertEqual(len(F.shift_east({"polygons": [west, apart], "circles": []})["polygons"]), 2)

    def test_the_days_after_the_first_range_are_read(self):
        jan = built(datetime(2027, 1, 1, tzinfo=timezone.utc))["falls"]
        self.assertEqual([(x["window_start_utc"], x["notices"][0]["id"]) for x in jan], [("2027-01-04T23:45:00Z", "NAVAREA XI 26-0553"), ("2027-01-05T20:32:00Z", "NAVAREA XI 26-0554")])
        self.assertEqual([m["role"] for m in jan[0]["notices"]], ["main", "long"])
        self.assertEqual(built(datetime(2026, 12, 25, tzinfo=timezone.utc))["falls"], [])   # between the two ranges, more than a week ahead
        self.assertEqual(built(datetime(2027, 1, 10, tzinfo=timezone.utc))["falls"], [])

    def test_a_notice_of_a_launch_is_not_listed_twice(self):
        # downrange of 種子島, its middle east of 145E, with a launch in the schedule
        pad = L.SITES["種子島"][:2]
        far = n("P7000/26", [[25.0, 146.0], [25.6, 146.2], [24.6, 149.2], [24.0, 149.0]], "P7000/26 NOTAMN\nQ)RJJJ/QXXXX/\nE)ROCKET LAUNCH VEHICLE WILL BE LAUNCHED",
                "2026-12-22T01:00:00Z", "2026-12-22T03:00:00Z", "aviation")
        ll2 = [{"ll2_id": "h3", "name": "H3 | X", "status": "Go", "net_utc": "2026-12-22T02:00:00Z", "rocket": "H3", "lat": pad[0], "lon": pad[1], "country": "JPN"}]
        ns = {x["key"]: x for x in [*NOTICES, far]}
        out = Z.build(ns, L.SITES, NOW, ll2)
        self.assertEqual([m["id"] for m in out["launches"][0]["notices"]], ["P7000/26"])
        self.assertNotIn("P7000/26", [m["id"] for x in out["falls"] for m in x["notices"]])
        self.assertIn("P7000/26", [m["id"] for x in Z.build(ns, L.SITES, NOW, [])["falls"] + Z.build(ns, L.SITES, NOW, [])["launches"] for m in x["notices"]])   # and never lost

    def test_a_group_that_reaches_west_stays_with_the_launches_and_is_listed_once(self):
        two = [n(f"P710{i}/26", [[24.5, lon - .5], [25.5, lon - .5], [25.5, lon + .5], [24.5, lon + .5]], f"P710{i}/26 NOTAMN\nQ)RJJJ/QXXXX/\nE)DUE TO AN AEROSPACE FLIGHT ACTIVITY",
                 "2026-12-22T10:00:00Z", "2026-12-22T11:00:00Z", "aviation") for i, lon in enumerate((143, 147))]
        out = built(more=two)
        self.assertEqual([sorted(m["id"] for m in x["notices"]) for x in out["launches"]], [["P7100/26", "P7101/26"]])
        self.assertNotIn("P7101/26", [m["id"] for x in out["falls"] for m in x["notices"]])

    def test_the_notams_of_the_pacific_centre_join_the_same_area(self):
        def k(nid, ring, text, key="KZAK"):
            return Z.normalise({"key": f"aviation:{key}:{nid}", "id": nid, "source": "aviation", "location": key, "authority": key, "evidence": ["pacific-fall", "STARSHIP"],
                                "first_seen_utc": "2026-12-19T00:00:00Z", "last_seen_utc": "2026-12-20T10:00:00Z", "start_utc": "2026-12-20T23:45:00Z", "end_utc": "2026-12-21T03:16:00Z",
                                "shapes": [{"kind": "polygon", "points": ring}], "text": f"{nid} NOTAMN\nQ) KZAK/QRAXX/IV/NBO/W/000/999/\nA) KZAK E) {text}"})
        east = [p for p in RING_A if p[1] < 0 or p[1] > 165]
        z = k("A6119/26", east, "ZAK AIRSPACE DCC STARSHIP FLT 16 STNR ALT RESERVATION REENTRY WI AN AREA")
        self.assertEqual((z["kind"], z["issuer"], z["country"]), ("fall", "米国（航空当局 KZAK）", "US"))
        first = built(more=[z])["falls"][0]
        self.assertEqual(sorted(m["id"] for m in first["notices"] if m["role"] == "main"), ["A6119/26", "NAVAREA XI 26-0553", "P6288/26"])
        # an American launch is not one from East Asia at the same hour, and its notice is a falling area in the list whatever it says
        near = k("A6151/26", [[26, 150], [26, 160], [25, 160], [25, 150]], "SPACEX HAS PLANNED A ROCKET LAUNCH. DEBRIS FM THIS LAUNCH WILL FALL")
        pad = L.SITES["種子島"][:2]
        h3 = [{"ll2_id": "h3", "name": "H3 | X", "status": "Go", "net_utc": "2026-12-21T01:00:00Z", "rocket": "H3", "lat": pad[0], "lon": pad[1], "country": "JPN"}]
        out = Z.build({near["key"]: near}, L.SITES, NOW, h3)
        self.assertEqual([[m["id"] for m in x["notices"]] for x in out["launches"]], [[]])
        self.assertEqual([(m["id"], m["kind_ja"]) for x in out["falls"] for m in x["notices"]], [("A6151/26", "落下区域")])
        # off California: the areas of the launches from there
        off = k("A6200/26", [[33, -125], [33, -121], [30, -121], [30, -125]], "SPACEX HAS PLANNED A ROCKET LAUNCH")
        self.assertNotIn("A6200/26", [m["id"] for x in built(more=[off])["falls"] for m in x["notices"]])

    def test_a_pacific_location_not_read_keeps_its_notices(self):
        note = lambda key, seen: {"key": key, "first_seen_utc": "a", "last_seen_utc": seen}
        last, now = "2026-12-20T00:00:00Z", "2026-12-20T02:00:00Z"
        ns = [note("aviation:KZAK:A1/26", last), note("aviation:KZAK:A2/26", "2026-12-19T20:00:00Z"), note("aviation:A1/26", last), note("aviation:PGUM:A1/26", last)]
        h = L.merge({"last_retrieved_utc": last, "notices": {x["key"]: x for x in ns}}, {"retrieved_utc": now, "notices": [], "pacific_missing": ["KZAK"]})
        # what was there the time before is kept; what had gone, China's of the same number and a location that was read are not
        self.assertEqual([h["notices"][x["key"]]["last_seen_utc"] for x in ns], [now, "2026-12-19T20:00:00Z", last, last])

    def test_the_days_left_are_counted(self):
        left = lambda now: next(m["reserve_slots"] for x in built(now)["falls"] for m in x["notices"] if m["id"] == "NAVAREA XI 26-0553")
        self.assertEqual((left(NOW), left(datetime(2026, 12, 22, 12, tzinfo=timezone.utc))), (6, 4))

    def test_the_ways_a_warning_lists_its_days(self):
        ref = datetime(2026, 12, 17, tzinfo=timezone.utc)
        for days, want in {"20 TO 22 DEC AND 04 TO 05 JAN 2027. AREA": [20, 21, 22, 4, 5], "20 TO 22 DEC AND 04 JAN. AREA": [20, 21, 22, 4],
                           "20 TO 21 AND 24 TO 26 DEC. AREA": [20, 21, 24, 25, 26], "14 TO 15 DEC.\nAREA": [14, 15], "14 TO 15 DECEMBER. AREA": [14, 15], "14 TO 15 AREA": [], "20 TO 22. AREA": []}.items():
            with self.subTest(days=days):
                self.assertEqual([a.day for a, _ in Z.text_periods("SPACE DEBRIS. 2032Z TO 2358Z DAILY " + days, ref)], want)

    def test_the_sulu_sea_and_other_oceans_are_not_the_pacific(self):
        at = lambda lat, lon: {"areas": [{"centre": (lat, lon)}]}
        self.assertEqual([F.is_pacific(at(*p)) for p in ((9, 119), (30, 130), (-11.6, 138.8), (30, -178), (15, 160), (-30, 80), (30, -60))],
                         [False, False, True, True, True, False, False])
        self.assertFalse(F.is_pacific({"areas": []}))


if __name__ == "__main__":
    unittest.main()
