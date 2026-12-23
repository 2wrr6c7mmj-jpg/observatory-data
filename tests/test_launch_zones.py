import unittest
from datetime import datetime, timezone

from notam import launch_zones as Z
from notam import launches as L

REF = datetime(2026, 11, 11, 7, 0, tzinfo=timezone.utc)


class Kinds(unittest.TestCase):
    def test_languages(self):
        self.assertEqual(Z.kind_of("鲁航警993/26，黄海，预计有火箭残骸落在…"), "fall")
        self.assertEqual(Z.kind_of("SD907/26 YELLOW SEA, ROCKET DEBRIS FALL IN AREA"), "fall")
        self.assertEqual(Z.kind_of("NORTH PACIFIC.\nROCKET LAUNCHING.\n"), "rocket")
        self.assertEqual(Z.kind_of("E)SPACE LAUNCH VEHICLE WILL BE LAUNCHED AS FLW"), "rocket")
        self.assertEqual(Z.kind_of("ANTIBALLISTIC MISSILE … DESTRUCTION OF AN OBJECT"), "intercept")
        self.assertEqual(Z.kind_of("E)TEMPO DANGER AREA ACT AS FLW DUE TO CHINA SPACE ACTIVITY AREA BOUNDED BY"), "related")

    def test_not_launches(self):
        self.assertIsNone(Z.kind_of("E)FRNG:\nWEAPON: MISSILE\n(HOKKAIDODAI MANEUVERING AREA SHIMAMATSU)"))
        self.assertIsNone(Z.kind_of("E)ALTN RTE ARE ESTABLISHED DUE TO AN AEROSPACE FLIGHT ACTIVITY."))
        self.assertIsNone(Z.kind_of("E) SMALL ROCKET LAUNCH ACT WILL TAKE PLACE WI: 5NM RADIUS\nRMK: EDUCATIONAL ROCKETRY ONLY."))
        self.assertIsNone(Z.kind_of("NORTH PACIFIC, NANPO SHOTO.\nROCKET FIRING. 062100Z TO 070800Z DEC"))   # gunnery

    def test_the_english_of_china_s_maritime_warnings(self):
        self.assertEqual(Z.kind_of("HN265/26 SOUTH CHINA SEA WRECKAGE FROM THE ROCKET WILL FALL IN AREA BOUNDED BY"), "fall")
        self.assertEqual(Z.kind_of("HN255/26 SOUTH CHINA SEA .ROCKET FIRING IN AREA WITHIN 5.4 SEA MILES RADIUS OF 19-35.85N 110-56.18E "
                                   "FROM 0740 UTC TO 0940 UTC DAILY FROM 10 TO 11 DEC. ENTERING PROHIBITED. HAINAN MSA CHINA."), "rocket")
        n = {"id": "ZJ385/2026", "source": "maritime", "text": "ZJ385/26 EAST CHINA SEA WRECKAGE FROM THE ROCKET ... ZHEJIANG\u3000 MSA\u3000CHINA."}
        self.assertEqual(Z.issuer_of(n)[0], "CN")

    def test_the_actor_a_notice_names(self):
        self.assertEqual(Z.actor_of("SPECIAL OPS (AEROSPACE FLT ACT) WILL BE CONDUCTED BY CHINA."), "CN")
        self.assertEqual(Z.actor_of("TEMPO DANGER AREA ACT AS FLW DUE TO CHINA SPACE ACTIVITY"), "CN")
        self.assertEqual(Z.actor_of("ROCKET EXPECTED TO BE LAUNCHED FROM NORTH KOREA"), "KP")
        self.assertIsNone(Z.actor_of("DUE TO AN AEROSPACE FLIGHT ACTIVITY"))


class Periods(unittest.TestCase):
    def test_navarea(self):
        p = Z.text_periods("ROCKET LAUNCHING.\n130500Z TO 130900Z NOV. AREAS", REF)
        self.assertEqual([(a.isoformat(), b.isoformat()) for a, b in p],
                         [("2026-11-13T05:00:00+00:00", "2026-11-13T09:00:00+00:00")])

    def test_msa_english(self):
        p = Z.text_periods("SD907/26 YELLOW SEA，121400 UTC TO 122100UTC NOV , ROCKET DEBRIS", REF)
        self.assertEqual(p[0][0].hour, 14)
        self.assertEqual(p[0][1].hour, 21)

    def test_msa_chinese_is_beijing_time(self):
        p = Z.text_periods("鲁航警993/26，黄海，青岛，11月12日2200时至13日0500时，预计有火箭残骸", REF)
        self.assertEqual((p[0][0].day, p[0][0].hour, p[0][1].day, p[0][1].hour), (12, 14, 12, 21))

    def test_reserve_days_run_until_the_notice_cancels_itself(self):
        n = Z.normalise({"key": "maritime:NAVAREA XI 26-0486", "id": "NAVAREA XI 26-0486", "source": "maritime",
                         "first_seen_utc": "2026-10-30T00:00:00Z", "start_utc": None, "end_utc": None,
                         "text": "ROCKET LAUNCHING.\n040500Z TO 040900Z NOV,\nALTERNATE 0500Z TO 0900Z DAILY 02, 03\n"
                                 "AND 05 TO 30 NOV.\nCANCEL THIS MSG 301000Z NOV."})
        self.assertEqual((n["start_utc"], n["end_utc"], n["alternate"]), ("2026-11-04T05:00:00Z", "2026-11-30T10:00:00Z", True))

    def test_a_slot_a_day(self):
        utc = lambda *a: datetime(*a, tzinfo=timezone.utc)
        text = "B6158/26 NOTAMN\nQ) RPHI/QWMLW/IV/BO /W /000/999/0907N11917E023\nA) RPHI B) 2612100700 C) 2612131000\nD) 0700-1000\nE) SPECIAL OPS"
        ds = Z.daily_slots(text, utc(2026, 12, 10, 7), utc(2026, 12, 13, 10))
        self.assertEqual([(a.day, a.hour, b.day, b.hour) for a, b in ds], [(10, 7, 10, 10), (11, 7, 11, 10), (12, 7, 12, 10), (13, 7, 13, 10)])
        # over midnight, and the first and last slots are cut to the period
        ds = Z.daily_slots("B) 2612162345 C) 2612230316\nD)2345/0316\nE)DUE TO", utc(2026, 12, 16, 23, 45), utc(2026, 12, 23, 3, 16))
        self.assertEqual((len(ds), ds[0][0].day, ds[0][1].day, ds[-1][1].day, ds[-1][1].hour), (7, 16, 17, 23, 3))
        # the hours in the text when there is no field D (M0627/26)
        ds = Z.daily_slots("B) 2611140130 \nC) 2611200501 \nE) ... THRU NOV 14-20 2026, 0130-0501 DLY. AREA:", utc(2026, 11, 14, 1, 30), utc(2026, 11, 20, 5, 1))
        self.assertEqual((len(ds), ds[0][0].hour, ds[0][1].hour), (7, 1, 5))
        # more than one pair of times a day stays one period
        self.assertEqual(Z.daily_slots("D)16 2200/0300 17 0400/1100 2200/0300\nE)FRNG", utc(2026, 12, 16, 22), utc(2026, 12, 18, 11)), [])
        n = Z.normalise({"key": "aviation:B6158/26", "id": "B6158/26", "source": "aviation", "first_seen_utc": "2026-12-01T00:00:00Z",
                         "start_utc": "2026-12-10T07:00:00Z", "end_utc": "2026-12-13T10:00:00Z", "shapes": [], "text": text})
        self.assertEqual(len(n["periods"]), 4)
        # China's maritime English: "FROM 0740 UTC TO 0940 UTC DAILY FROM 10 TO 11 DEC"
        p = Z.text_periods("ROCKET FIRING ... FROM 0740 UTC TO 0940 UTC DAILY FROM 10 TO 11 DEC. HAINAN MSA CHINA.", datetime(2026, 12, 6, tzinfo=timezone.utc))
        self.assertEqual([(a.day, a.hour, a.minute, b.hour, b.minute) for a, b in p], [(10, 7, 40, 9, 40), (11, 7, 40, 9, 40)])

    def test_slots_with_their_own_days(self):
        utc = lambda *a: datetime(*a, tzinfo=timezone.utc)
        ds = Z.dated_slots("D)1300-1518 ON 17, 0220-0438 ON 18 \nE) A", utc(2026, 12, 17, 13), utc(2026, 12, 18, 4, 38))
        self.assertEqual(ds, [(utc(2026, 12, 17, 13), utc(2026, 12, 17, 15, 18)), (utc(2026, 12, 18, 2, 20), utc(2026, 12, 18, 4, 38))])
        ds = Z.dated_slots("D)0220-0620 ON DEC 07 0300-0700 ON DEC 10-12 \nE) A", utc(2026, 12, 7, 2, 20), utc(2026, 12, 12, 7))
        self.assertEqual([(a.day, a.hour) for a, _ in ds], [(7, 2), (10, 3), (11, 3), (12, 3)])
        ds = Z.dated_slots("D)2300-0100 ON 30-01\nE) A", utc(2026, 11, 30, 23), utc(2026, 12, 2, 1))
        self.assertEqual([(a.month, a.day, b.day) for a, b in ds], [(11, 30, 1), (12, 1, 2)])
        self.assertEqual(Z.dated_slots("D)1300-1518 ON 17, 0220-0438\nE) A", utc(2026, 12, 17, 13), utc(2026, 12, 18, 4, 38)), [])   # a pair with no day
        # anything it cannot read: the notice stays one period, no day is dropped or added
        for days in ("ON 17 TO 19", "ON 17 THRU 19", "ON 17/18", "ON 17 18 19", "ON 17 & 19", "ON 17-19 EXC 18", "ON 17 AND SR-SS ON 18", "ON 17, H24 ON 18"):
            with self.subTest(days=days):
                self.assertEqual(Z.dated_slots(f"D)0100-0200 {days}\nE) A", utc(2026, 12, 17, 1), utc(2026, 12, 20, 2)), [])
        self.assertEqual(Z.dated_slots("D)0700-1000\nE) A", utc(2026, 12, 17, 7), utc(2026, 12, 18, 10)), [])

    def test_navarea_cancellation(self):
        gone = Z.cancelled_keys([{"key": "maritime:NAVAREA XI 26-0511", "id": "NAVAREA XI 26-0511",
                                  "text": "ROCKET LAUNCHING SUSPENDED.\nCANCEL 0508/26 AND THIS MSG."}])
        self.assertEqual(gone, {"maritime:NAVAREA XI 26-0508", "maritime:NAVAREA XI 26-0511"})
        # a list, and numbers of three figures
        gone = Z.cancelled_keys([{"key": "maritime:NAVAREA XI 26-0513", "id": "NAVAREA XI 26-0513", "text": "SPACE DEBRIS. CONCLUDED.\nCANCEL 504, 507/26 AND THIS MSG."},
                                 {"key": "maritime:NAVAREA XI 26-0547", "id": "NAVAREA XI 26-0547", "text": "CANCEL 0541/26, 0542/26, 0543/26,\n0544/26 AND THIS MSG."}])
        self.assertEqual(gone, {f"maritime:NAVAREA XI 26-{x}" for x in ("0504", "0507", "0541", "0542", "0543", "0544")})

    def test_navarea_daily_and_a_month_with_a_dot(self):
        p = Z.text_periods("SPACE DEBRIS.\n0130Z TO 0501Z DAILY 14 TO\n20 NOV. AREA BOUNDED BY", REF)
        self.assertEqual((len(p), p[0][0].day, p[0][0].hour, p[0][1].hour, p[-1][0].day), (7, 14, 1, 5, 20))
        p = Z.text_periods("SPACE DEBRIS.\n2217Z TO 0144Z COMMENCING DAILY 14 TO 20 NOV.", REF)
        self.assertEqual((p[0][0].day, p[0][0].hour, p[0][1].day, p[0][1].hour), (14, 22, 15, 1))     # over midnight
        p = Z.text_periods("GD753/26 SOUTH CHINA SEA ROCKET DEBRIS … FROM 302300 UTC NOV. TO 010430 UTC DEC. GUANGDONG MSA CHINA", datetime(2026, 11, 30, tzinfo=timezone.utc))
        self.assertEqual([(a.month, a.day, a.hour, b.month, b.day, b.hour) for a, b in p], [(11, 30, 23, 12, 1, 4)])


class Withdrawn(unittest.TestCase):
    """A launch that slips is notified again and the old notice is taken down (2026-12-11: the 区域 screen kept D3775/26,
    P6086/26 and B6158/26, cancelled days before, and put them on a launch they were never issued for)."""
    def history(self, last="2026-12-11T10:00:00Z"):
        def n(key, start, end, seen, text="", **more):
            return {"key": key, "id": key.split(":")[1], "source": key.split(":")[0], "start_utc": start, "end_utc": end,
                    "first_seen_utc": "2026-12-01T00:00:00Z", "last_seen_utc": seen, "text": text or key, "shapes": [], **more}
        return {"last_retrieved_utc": last, "notices": {x["key"]: x for x in [
            n("aviation:P6086/26", "2026-12-10T00:00:00Z", "2026-12-15T03:00:00Z", "2026-12-04T10:50:00Z", location="RJJJ"),
            n("aviation:P6152/26", "2026-12-04T10:14:00Z", "2026-12-07T10:14:00Z", "2026-12-07T10:33:00Z", "P6152/26 NOTAMC P6086/26\nQ)RJJJ/QXXXX/", location="RJJJ"),
            n("aviation:D3775/26", "2026-12-10T00:00:00Z", "2026-12-15T03:00:00Z", "2026-12-04T09:03:00Z", location="RKRR"),     # gone, no NOTAMC seen
            n("aviation:P5747/26", "2026-11-16T02:36:00Z", "2027-02-15T15:00:00Z", last, location="RJJJ"),                       # still published
            n("aviation:A6094/26", "2026-11-25T00:08:00Z", "2026-11-25T00:48:00Z", "2026-11-25T00:01:00Z", location="ZLHW"),     # ran its course
            n("aviation:P3998/26", "2026-08-17T07:09:00Z", "2026-11-16T15:00:00Z", "2026-11-16T03:00:00Z", location="RJJJ"),     # replaced while in force
            n("aviation:A6150/26", "2026-11-27T05:00:00Z", "2026-11-27T05:38:00Z", "2026-11-27T05:20:00Z", location="ZWUQ"),
            n("aviation:B5920/26", "2026-11-08T20:17:00Z", "2026-11-08T20:47:00Z", "2026-11-08T07:35:00Z", location="RPHI"),     # no collection until 11-09 08:13
            n("aviation:P6999/26", "2026-12-09T02:00:00Z", "2026-12-12T06:00:00Z", "2026-12-09T23:00:00Z", location="RJJJ"),     # cancelled on its second day
            n("aviation:P7000/26", "2026-12-10T03:00:00Z", "2026-12-13T03:00:00Z", "2026-12-10T12:17:00Z", "P7000/26 NOTAMC P6999/26\nQ)RJJJ/QXXXX/", location="RJJJ"),
            n("maritime:NAVPHIL-240", "2026-11-08T20:17:00Z", "2026-11-08T20:47:00Z", last, cancelled=True),
            n("maritime:琼航警263/2026", "2026-12-10T07:40:00Z", "2026-12-11T09:40:00Z", last),
            # the English copy of a warning comes without a period: its end is read from its text
            n("maritime:HN900/2026", None, None, "2026-12-04T09:03:00Z", "HN900/26 SOUTH CHINA SEA ROCKET DEBRIS FALL IN AREA … FROM 140230 UTC TO 140400 UTC DEC. HAINAN MSA CHINA."),
        ]}, "replaced": {"aviation:P3998/26": [{"by": "P5747/26", "how": "replaced", "location": "RJJJ", "at": "2026-11-16T02:36:00Z"}],
                         "aviation:A6150/26": [{"by": "A8699/26", "how": "replaced", "location": "UEEE", "at": None}]}}   # another state's A6150/26

    def test_cancelled_replaced_and_gone(self):
        drop, cut = Z.withdrawn(self.history())
        # never in force: a NOTAMC before it began (P6086), gone from the collections before it began (D3775, HN900)
        self.assertEqual(drop, {"aviation:P6086/26", "aviation:D3775/26", "maritime:HN900/2026"})
        # ended while in force, at the time of the NOTAM that ended it
        self.assertEqual(cut, {"aviation:P3998/26": "2026-11-16T02:36:00Z", "aviation:P6999/26": "2026-12-10T03:00:00Z"})
        # B5920/26 ran its course between two collections a day apart; A6150/26 was "replaced" by another state's number
        self.assertNotIn("aviation:B5920/26", drop | set(cut))
        self.assertNotIn("aviation:A6150/26", drop | set(cut))

    def test_one_collection_without_a_notice_does_not_take_it_down(self):
        def n(key, start, end, first, seen):
            return {"key": key, "id": key.split(":")[1], "source": "aviation", "start_utc": start, "end_utc": end, "first_seen_utc": first, "last_seen_utc": seen, "text": key, "shapes": []}
        soon = n("aviation:B1/26", "2026-12-20T23:00:00Z", "2026-12-24T02:00:00Z", "2026-12-08T00:00:00Z", "2026-12-10T12:00:00Z")
        other = n("aviation:B2/26", "2026-12-21T00:00:00Z", "2026-12-22T00:00:00Z", "2026-12-08T00:00:00Z", "2026-12-10T18:00:00Z")
        h = {"last_retrieved_utc": "2026-12-10T18:00:00Z", "notices": {x["key"]: x for x in (soon, other)}}
        self.assertEqual(Z.withdrawn(h), (set(), {}))
        # the next collection does not have it either (the stored times of the collections keep the one at 18:00)
        other["last_seen_utc"] = h["last_retrieved_utc"] = "2026-12-11T00:00:00Z"
        h["retrievals"] = ["2026-12-10T12:00:00Z", "2026-12-10T18:00:00Z", "2026-12-11T00:00:00Z"]
        self.assertEqual(Z.withdrawn(h), ({"aviation:B1/26"}, {}))
        # gone while in force: it ended at the first collection that did not have it
        soon["start_utc"] = "2026-12-10T00:00:00Z"
        self.assertEqual(Z.withdrawn(h), (set(), {"aviation:B1/26": "2026-12-10T18:00:00Z"}))

    def test_the_stored_notices_as_they_are_used(self):
        live = L.live_notices(self.history())
        self.assertNotIn("aviation:P6086/26", live)
        self.assertNotIn("aviation:D3775/26", live)
        self.assertEqual(live["aviation:P3998/26"]["end_utc"], "2026-11-16T02:36:00Z")
        self.assertEqual(live["aviation:A6150/26"]["end_utc"], "2026-11-27T05:38:00Z")

    def test_a_cut_notice_keeps_the_slots_it_had(self):
        n = {"end_utc": "2026-12-15T03:00:00Z", "periods": [{"start_utc": f"2026-12-{d}T00:00:00Z", "end_utc": f"2026-12-{d}T03:00:00Z"} for d in (10, 11, 12)]}
        out = Z.cut_short(n, "2026-12-11T01:00:00Z")
        self.assertEqual(out["periods"], [{"start_utc": "2026-12-10T00:00:00Z", "end_utc": "2026-12-10T03:00:00Z"},
                                          {"start_utc": "2026-12-11T00:00:00Z", "end_utc": "2026-12-11T01:00:00Z"}])

    def test_one_warning_under_two_numbers_or_in_two_languages_is_one_entry(self):
        ring = [[30.578, 125.997], [30.068, 126.855], [29.622, 126.503], [30.129, 125.647]]
        def w(key, text, shapes, start="2026-12-09T23:20:00Z"):
            return Z.normalise({"key": "maritime:" + key, "id": key, "source": "maritime", "first_seen_utc": "2026-12-05T00:00:00Z",
                                "start_utc": start, "end_utc": "2026-12-10T00:21:00Z" if start else None, "shapes": shapes, "text": text})
        poly = [{"kind": "polygon", "points": ring}]
        points = [{"kind": "point", "points": [p]} for p in ring]
        zh = "浙航警1110/26，东海，12月10日0720时至0821时在…诸点连线范围内水域，有火箭残骸掉落，禁止驶入。"
        en = "ZJ434/26 EAST CHINA SEA ROCKET DEBRIS FALL IN AREA BOUNDED BY THE LINES JOINING … FROM 092320UTC TO 100021UTC DEC. ZHEJIANG MSA CHINA."
        ns = [w("浙航警1110/2026", zh, poly), w("浙航警1110/26", zh, poly), w("ZJ434/2026", en, points, None), w("ZJ434/26", en, points, None),
              w("NAVAREA XI 26-0550", "SPACE DEBRIS. AREA BOUNDED BY", poly)]   # another office's warning of the same area stays
        out = Z.dedupe({n["key"]: n for n in ns})
        self.assertEqual(sorted(out), ["maritime:NAVAREA XI 26-0550", "maritime:浙航警1110/2026"])
        self.assertEqual(out["maritime:浙航警1110/2026"]["also"], ["ZJ434/2026", "ZJ434/26", "浙航警1110/26"])


class Sites(unittest.TestCase):
    def test_stated_site(self):
        self.assertEqual(Z.stated_site("- LAUNCH SITE : 330842N1262718E"), [33.145, 126.455])

    def test_stated_site_names_the_known_site_and_gives_the_azimuth(self):
        n = Z.normalise({"key": "aviation:Z0834/26", "id": "Z0834/26", "source": "aviation", "first_seen_utc": "2026-11-05T00:00:00Z",
                         "start_utc": "2026-11-10T06:00:00Z", "end_utc": "2026-11-10T09:00:00Z",
                         "shapes": [{"kind": "polygon", "points": [[30.6, 128.2], [30.4, 128.9], [26.4, 132.3], [26.6, 131.6]]}],
                         "text": "Z0834/26 NOTAMN Q)RKRR/QWMLW/IV/BO/W/000/999/ E)SPACE LAUNCH VEHICLE WILL BE LAUNCHED - LAUNCH SITE : 330842N1262718E"})
        ev, _ = L.events({n["key"]: n}, [], REF)
        self.assertEqual((ev[0]["method"], ev[0]["site"], ev[0]["site_latlon"]), ("stated", "済州沖（海上発射）", [33.145, 126.455]))
        self.assertAlmostEqual(ev[0]["azimuth_deg"], 145, delta=5)

    def test_ground_firing_is_not_a_launch_event(self):
        n = Z.normalise({"key": "aviation:P5732/26", "id": "P5732/26", "source": "aviation", "first_seen_utc": "2026-11-14T00:00:00Z",
                         "start_utc": "2026-11-30T22:00:00Z", "end_utc": "2026-12-02T08:00:00Z",
                         "shapes": [{"kind": "polygon", "points": [[42.9, 141.5], [42.8, 141.5], [42.8, 141.4]]}],
                         "text": "P5732/26 NOTAMN Q)RJJJ/QWMLW/ E)FRNG EXER\nWEAPON: MISSILE\n(HOKKAIDODAI MANEUVERING AREA SHIMAMATSU)"})
        self.assertIsNone(n["kind"])
        self.assertEqual(L.events({n["key"]: n}, [], REF), ([], []))

    def test_vehicle_names(self):
        self.assertEqual(Z.rocket_ja("Long March 8A"), "長征8A号")
        self.assertEqual(Z.rocket_ja("Long March 2F/G"), "長征2F/G号")


if __name__ == "__main__":
    unittest.main()


# ---------- launches first (2026-11-23) ----------
NOW = datetime(2026, 11, 23, 14, 0, tzinfo=timezone.utc)


def closure(nid, start, end, pts):
    return {"key": "aviation:" + nid, "id": nid, "source": "aviation", "first_seen_utc": "2026-11-21T00:00:00Z",
            "start_utc": start, "end_utc": end, "evidence": ["cn-closure"], "shapes": [{"kind": "polygon", "points": pts}],
            "text": f"{nid} NOTAMN Q)ZXXX/QRTCA/IV/BO/W/000/999/3812N11017E516 E) A TEMPORARY RESTRICTED AREA ESTABLISHED"}


JIUQUAN_CORRIDOR = [[41.398, 100.42], [39.843, 106.163], [37.204, 115.908], [35.912, 120.678], [35.013, 120.163],
                    [36.318, 115.424], [38.917, 105.994], [40.518, 100.159]]
YELLOW_SEA = [[36.211, 121.187], [35.09, 124.0], [32.918, 124.0], [34.499, 120.216]]
LL2 = [
    {"ll2_id": "sz24", "name": "Long March 2F/G | Shenzhou 24", "status": "Go", "net_utc": "2026-11-25T00:18:00Z",
     "rocket": "Long March 2F/G", "lat": 40.958, "lon": 100.291, "location": "Jiuquan", "pad": "SLS-1"},
    {"ll2_id": "tai", "name": "Long March 6A | X", "status": "Go", "net_utc": "2026-11-27T13:00:00Z",
     "rocket": "Long March 6A", "lat": 38.85, "lon": 111.61, "location": "Taiyuan"},
    {"ll2_id": "sea", "name": "Kinetica 1 | X", "status": "TBC", "net_utc": "2026-11-29T01:00:00Z",
     "rocket": "Kinetica 1", "lat": 19.61, "lon": 110.95, "location": "Wenchang"},
    {"ll2_id": "done", "name": "Long March 8A | X", "status": "Success", "net_utc": "2026-11-22T00:00:00Z",
     "rocket": "Long March 8A", "lat": 19.61, "lon": 110.95},
    {"ll2_id": "far", "name": "H3 | X", "status": "TBD", "net_utc": "2026-12-31T00:00:00Z", "rocket": "H3", "lat": 30.4, "lon": 130.97},
]


def launches_of(raw):
    notices = {n["key"]: Z.normalise(n) for n in raw}
    return Z.build_launches(LL2, notices, L.SITES, NOW)


class LaunchesFirst(unittest.TestCase):
    def test_china_closures_are_matched_to_the_launch_from_the_site_they_reach(self):
        out = launches_of([closure("A6094/26", "2026-11-25T00:08:00Z", "2026-11-25T00:48:00Z", JIUQUAN_CORRIDOR),
                           closure("A6095/26", "2026-11-25T00:08:00Z", "2026-11-25T00:50:00Z", YELLOW_SEA)])
        sz = next(x for x in out if x["id"] == "ll2:sz24")
        self.assertEqual(sz["site"]["name"], "酒泉")
        self.assertEqual([n["id"] for n in sz["notices"]], ["A6094/26", "A6095/26"])
        self.assertEqual({n["kind"] for n in sz["notices"]}, {"closure"})
        self.assertEqual(sz["estimated_window"], {"start_utc": "2026-11-25T00:08:00Z", "end_utc": "2026-11-25T00:48:00Z"})

    def test_notices_and_launches_carry_their_links(self):
        a = dict(closure("A6094/26", "2026-11-25T00:08:00Z", "2026-11-25T00:48:00Z", JIUQUAN_CORRIDOR),
                 url=L.FAA_SEARCH, location="ZLHW")
        b = closure("A6095/26", "2026-11-25T00:08:00Z", "2026-11-25T00:50:00Z", YELLOW_SEA)
        ll2 = [dict(r, url=f"https://ll.thespacedevs.com/2.2.0/launch/{r['ll2_id']}/", slug=f"slug-{r['ll2_id']}") for r in LL2]
        notices = {n["key"]: Z.normalise(n) for n in (a, b)}
        sz = next(x for x in Z.build_launches(ll2, notices, L.SITES, NOW) if x["id"] == "ll2:sz24")
        self.assertEqual((sz["url"], sz["slug"]), ("https://ll.thespacedevs.com/2.2.0/launch/sz24/", "slug-sz24"))
        self.assertEqual([(n["url"], n["location"]) for n in sz["notices"]], [(L.FAA_SEARCH, "ZLHW"), (None, None)])
        self.assertEqual(Z.build(notices, L.SITES, NOW, ll2)["launches"][0]["notices"][0]["url"], L.FAA_SEARCH)

    def test_inland_without_notice_is_left_out_sea_without_notice_waits_done_and_far_are_out(self):
        out = launches_of([])
        self.assertEqual([x["id"] for x in out], ["ll2:sea"])
        self.assertEqual(out[0]["notice_state"], "waiting")
        self.assertIsNone(out[0]["estimated_window"])

    def test_reserve_days_and_long_notices(self):
        n = {"start_utc": "2026-11-24T07:00:00Z", "end_utc": "2026-11-27T10:00:00Z",
             "periods": [{"start_utc": f"2026-11-{d}T07:00:00Z", "end_utc": f"2026-11-{d}T10:00:00Z"} for d in (24, 25, 26, 27)]}
        slot, reserve = Z.slot_for(n, datetime(2026, 11, 26, 9, 35, tzinfo=timezone.utc))
        self.assertEqual((slot[0].day, reserve), (26, 3))
        self.assertIsNone(Z.estimated_window([(datetime(2026, 11, 1, tzinfo=timezone.utc), datetime(2026, 11, 30, tzinfo=timezone.utc))]))

    def test_an_expired_notice_is_not_listed(self):
        out = launches_of([closure("A6107/26", "2026-11-27T12:53:00Z", "2026-11-27T13:15:00Z", [[38.9, 111.7], [38.0, 113.0], [37.8, 112.8]]),
                           closure("OLD", "2026-11-20T12:53:00Z", "2026-11-20T13:15:00Z", [[38.9, 111.7], [38.0, 113.0], [37.8, 112.8]])])
        tai = next(x for x in out if x["id"] == "ll2:tai")
        self.assertEqual([n["id"] for n in tai["notices"]], ["A6107/26"])

    def test_a_notice_on_the_line_but_on_another_day_is_not_joined(self):
        # A6149/26: a small 太原 danger area two days later that lies on 酒泉's bearing line (2026-11-24, live data)
        out = launches_of([closure("A6094/26", "2026-11-25T00:08:00Z", "2026-11-25T00:48:00Z", JIUQUAN_CORRIDOR),
                           closure("A6095/26", "2026-11-25T00:08:00Z", "2026-11-25T00:50:00Z", YELLOW_SEA),
                           closure("A6149/26", "2026-11-27T04:59:00Z", "2026-11-27T05:28:00Z",
                                   [[39.217, 109.533], [39.15, 110.117], [38.9, 110.083], [38.967, 109.483]])])
        sz = next(x for x in out if x["id"] == "ll2:sz24")
        self.assertEqual([n["id"] for n in sz["notices"]], ["A6094/26", "A6095/26"])
        self.assertEqual(sz["estimated_window"]["start_utc"], "2026-11-25T00:08:00Z")


class Sources(unittest.TestCase):
    """The 区域 screen of 2026-12-11 (live data): what each launch is given, and what no launch is given."""
    NOW = datetime(2026, 12, 11, 11, 0, tzinfo=timezone.utc)
    PAD = (35.15, 120.766667)

    def raw(self):
        def av(nid, start, end, shapes, text, **more):
            return {"key": "aviation:" + nid, "id": nid, "source": "aviation", "first_seen_utc": "2026-12-08T00:00:00Z", "last_seen_utc": "2026-12-11T10:25:00Z",
                    "start_utc": start, "end_utc": end, "shapes": shapes, "text": f"{nid} NOTAMN\n{text}", **more}
        cn = "Q)ZSHA/QRDCA/IV/BO/W/000/999/3509N12046E011\nA)ZSHA\nE) A TEMPORARY DANGER AREA ESTABLISHED"
        strips = [[25.8833, 130.3167], [25.7167, 130.0833], [26.45, 129.4167], [26.6167, 129.65], [25.8833, 130.3167],
                  [26.15, 130.0833], [25.9833, 129.85], [26.7167, 129.1833], [26.8833, 129.4167], [26.15, 130.0833]]
        sulu = [[9.2667, 118.95], [9.4667, 119.2167], [8.95, 119.6], [8.75, 119.3333]]
        return [
            av("A6471/26", "2026-12-15T03:11:00Z", "2026-12-15T04:26:00Z", [{"kind": "circle", "points": [[35.15, 120.7667]], "radius": 20000}], cn, evidence=["cn-closure"]),
            av("A6472/26", "2026-12-15T03:12:00Z", "2026-12-15T04:28:00Z",
               [{"kind": "polygon", "points": [[34.4, 121.8667], [34.2167, 121.6167], [34.4333, 121.3833], [34.6167, 121.65]]}], cn, evidence=["cn-closure"]),
            av("P6145/26", "2026-12-17T02:00:00Z", "2026-12-22T06:00:00Z", [{"kind": "line", "points": strips}],
               "Q)RJJJ/QXXXX/IV/NBO/E/000/999/2618N12945E040\nA)RJJJ B)2612170200 C)2612220600\nD)0200/0600\nE)DUE TO AN AEROSPACE FLIGHT ACTIVITY"),
            av("B6480/26", "2026-12-14T07:18:00Z", "2026-12-14T07:48:00Z", [{"kind": "polygon", "points": sulu}],
               "Q) RPHI/QWMLW/IV/BO /W /000/999/0907N11917E023\nE) SPECIAL OPS (AEROSPACE FLT ACT) WILL BE CONDUCTED BY CHINA.\nEST FALL AREA OF UNBURNED DEBRIS WI:"),
            # the notice of the days the 文昌 launch slipped from, cancelled by B6477/26 before it began
            av("B6158/26", "2026-12-10T07:00:00Z", "2026-12-13T10:00:00Z", [{"kind": "polygon", "points": sulu}],
               "Q) RPHI/QWMLW/IV/BO /W /000/999/0907N11917E023\nA) RPHI B) 2612100700 C) 2612131000\nD) 0700-1000\nE) SPECIAL OPS (AEROSPACE FLT ACT) WILL BE CONDUCTED BY CHINA.\nEST FALL AREA OF UNBURNED DEBRIS WI:",
               last_seen_utc="2026-12-07T12:21:00Z", location="RPHI"),
            av("B6477/26", "2026-12-07T11:11:00Z", "2026-12-10T11:11:00Z", [], "B6477/26 NOTAMC B6158/26\nQ) RPHI/QWMXX/", location="RPHI", last_seen_utc="2026-12-10T12:17:00Z"),
            # a closure in Xinjiang no site lines up with
            av("A6500/26", "2026-12-12T02:33:00Z", "2026-12-12T03:59:00Z",
               [{"kind": "polygon", "points": [[38.3889, 88.8211], [39.0289, 87.6653], [38.5411, 87.2308], [37.9047, 88.3836]]}],
               "Q)ZWUQ/QRDCA/IV/BO/W/000/999/3828N08801E038\nA)ZWUQ\nE) A TEMPORARY DANGER AREA ESTABLISHED", evidence=["cn-closure"]),
            {"key": "maritime:NAVAREA XI 26-0548", "id": "NAVAREA XI 26-0548", "source": "maritime", "first_seen_utc": "2026-12-10T12:00:00Z",
             "last_seen_utc": "2026-12-11T10:25:00Z", "start_utc": "2026-12-14T05:00:00Z", "end_utc": "2026-12-14T11:00:00Z",
             "shapes": [{"kind": "polygon", "points": [[9.28, 118.99], [9.4, 119.15], [9.1, 119.37], [8.99, 119.21]]}, {"kind": "polygon", "points": sulu}],
             "text": "NO.26-0548\nSULU SEA.\nSPACE DEBRIS.\n140500Z TO 141100Z DEC. AREAS BOUNDED BY", "url": "https://www1.kaiho.mlit.go.jp/TUHO/x"},
        ]

    LL2 = [
        {"ll2_id": "lm12", "name": "Long March 12 | SatNet", "status": "Go", "net_utc": "2026-12-14T07:25:00Z", "rocket": "Long March 12",
         "lat": 19.59755, "lon": 110.936481, "pad": "Commercial LC-2", "window_start_utc": "2026-12-14T07:18:00Z", "window_end_utc": "2026-12-14T07:48:00Z"},
        {"ll2_id": "k1", "name": "Kinetica 1 | Unknown Payload", "status": "Go", "net_utc": "2026-12-15T03:15:00Z", "rocket": "Kinetica 1",
         "lat": 35.15, "lon": 120.766667, "pad": "Yellow Sea (launch location 6)", "window_start_utc": "2026-12-15T03:11:00Z", "window_end_utc": "2026-12-15T04:26:00Z"},
    ]

    def launches(self, now=None, ll2=None):
        history = {"last_retrieved_utc": "2026-12-11T10:25:00Z", "notices": {n["key"]: n for n in self.raw()}}
        return Z.build_launches(self.LL2 if ll2 is None else ll2, L.live_notices(history), L.SITES, now or self.NOW)

    def test_each_area_goes_to_the_launch_it_is_downrange_of(self):
        out = {x["id"]: x for x in self.launches()}
        self.assertEqual(sorted(out), ["ll2:k1", "ll2:lm12", "notice:2026-12-12T02:33Z:unknown:A6500/26"])
        lm12, k1 = out["ll2:lm12"], out["ll2:k1"]
        # 文昌: the Sulu Sea areas, in the navigational warning and in the NOTAM; the cancelled B6158/26 is on no launch
        self.assertEqual([(n["id"], n["dataset"], n["place"], n["role"]) for n in lm12["notices"]],
                         [("NAVAREA XI 26-0548", "maritime", "track", "main"), ("B6480/26", "aviation", "track", "main")])
        self.assertTrue(all(n["axis_gap_deg"] < 2 for n in lm12["notices"]))
        self.assertAlmostEqual(lm12["azimuth_deg"], 141.3, delta=1)
        self.assertEqual(lm12["site"]["name"], "文昌")
        # the sea launch: the circle on the launch point, the area next to it, and the two strips downrange for other days
        self.assertEqual([(n["id"], n["place"], n["role"]) for n in k1["notices"]],
                         [("A6471/26", "pad", "main"), ("A6472/26", "track", "main"), ("P6145/26", "track", "other_day")])
        self.assertEqual(len(k1["notices"][2]["polygons"]), 2)             # two rings from one line
        self.assertEqual(len(k1["notices"][0]["circles"]), 1)
        self.assertEqual((k1["notices"][2]["slot_start_utc"], k1["notices"][2]["reserve_slots"]), ("2026-12-17T02:00:00Z", 5))
        self.assertAlmostEqual(k1["inclination_deg"], 55, delta=1.5)
        self.assertEqual(k1["estimated_window"], {"start_utc": "2026-12-15T03:12:00Z", "end_utc": "2026-12-15T04:26:00Z"})

    def test_a_westward_launch_is_told_from_its_closures_with_a_reserve_day(self):
        # 2026-12-17/18 (live data): the closure in Xinjiang alone names no site; the two east of it, given for both days in
        # one field D, line it up with 太原 (and not with 酒泉, which lies between them)
        def cl(nid, start, end, pts, d=""):
            return {**closure(nid, start, end, pts), "first_seen_utc": "2026-12-16T09:32:54Z",
                    "text": f"{nid} NOTAMN\nQ)ZLHW/QRDCA/IV/BO/W/000/999/\nA)ZLHW B)x C)y\n{d}E) A TEMPORARY DANGER AREA ESTABLISHED"}
        west = cl("A6564/26", "2026-12-17T12:40:00Z", "2026-12-17T15:10:00Z",
                  [[40.2933, 92.09], [40.2572, 90.9356], [39.5833, 88.0833], [38.4167, 88.5], [40.3333, 92.9833]])
        two = "D)1300-1518 ON 17, 0220-0438 ON 18\n"
        near = [cl("A6547/26", "2026-12-17T13:00:00Z", "2026-12-18T04:38:00Z", [[40.1822, 101.9131], [40.1958, 101.1564], [39.5228, 101.1589], [39.5208, 101.935]], two),
                cl("A6548/26", "2026-12-17T13:00:00Z", "2026-12-18T04:38:00Z", [[40.07, 105.68], [40.0881, 105.2686], [39.4642, 105.1975], [39.4583, 105.6367]], two)]
        now = datetime(2026, 12, 17, 10, 0, tzinfo=timezone.utc)
        def built(ns):
            return Z.build_launches([], {n["key"]: Z.normalise(n) for n in ns}, L.SITES, now)
        self.assertEqual([x["site"] for x in built([west])], [None])
        out = built([west, *near])
        self.assertEqual([(x["site"]["name"], x["site"]["method"], len(x["notices"])) for x in out], [("太原", "aligned", 3)])
        self.assertTrue(270 < out[0]["azimuth_deg"] < 290)
        self.assertEqual([n["reserve_slots"] for n in out[0]["notices"] if n["id"] != "A6564/26"], [1, 1])

    def test_an_area_with_no_source_is_listed_without_a_site(self):
        x = next(x for x in self.launches() if x["id"].startswith("notice:"))
        self.assertIsNone(x["site"])
        self.assertEqual((x["basis"], x["notices"][0]["kind"], x["estimated_window"]["start_utc"]), ("notices", "closure", "2026-12-12T02:33:00Z"))
        self.assertEqual([x["id"] for x in self.launches(datetime(2026, 12, 12, 4, 0, tzinfo=timezone.utc)) if x["id"].startswith("notice:")], [])

    def test_once_the_launch_is_past_its_notice_for_another_day_is_a_launch_of_its_own(self):
        done = [dict(r, status="Success") if r["ll2_id"] == "k1" else r for r in self.LL2]
        out = self.launches(datetime(2026, 12, 16, 0, 0, tzinfo=timezone.utc), done)
        self.assertEqual([(x["id"], x["site"]["name"], x["site"]["method"], [n["id"] for n in x["notices"]]) for x in out],
                         [("notice:2026-12-17T02:00Z:海陽（海上発射）", "海陽（海上発射）", "axis", ["P6145/26"])])
        self.assertEqual((out[0]["site"]["lat"], out[0]["site"]["lon"]), self.PAD)   # the pad the schedule used, not the listed point


class Attempts(unittest.TestCase):
    """済州沖 2026-11: 11/10, 11/11 and 11/13, a new notice for each day; the orphans of the earlier days stay published."""
    def test_attempts_of_one_launch_are_one_entry_at_the_day_its_own_notice_gives(self):
        raw = PastAttempts().raw()[:2]   # the launching country's notices for 11/10 and 11/11
        raw.append({"key": "maritime:NAVAREA XI 26-0498", "id": "NAVAREA XI 26-0498", "source": "maritime", "first_seen_utc": "2026-11-07T00:00:00Z",
                    "start_utc": "2026-11-10T06:00:00Z", "end_utc": "2026-11-10T09:00:00Z", "text": "NORTH PACIFIC.\nROCKET LAUNCHING.\n100600Z TO 100900Z NOV.",
                    "shapes": [{"kind": "polygon", "points": [[24.475, 132.768], [25.042, 133.779], [22.193, 135.664], [21.63, 134.66]]}]})
        raw[0]["last_seen_utc"], raw[0]["first_seen_utc"] = "2026-11-06T08:00:00Z", "2026-11-05T08:00:00Z"   # replaced by the notice for 11/11
        history = {"last_retrieved_utc": "2026-11-09T12:00:00Z", "notices": {n["key"]: n for n in raw}}
        out = Z.build_launches([], L.live_notices(history), L.SITES, datetime(2026, 11, 9, 12, 0, tzinfo=timezone.utc))
        self.assertEqual([x["id"] for x in out], ["notice:2026-11-11T05:00Z:済州沖（海上発射）"])
        self.assertEqual([(n["id"], n["role"]) for n in out[0]["notices"]], [("NAVAREA XI 26-0498", "other_day"), ("Z0843/26", "main")])
        self.assertEqual(out[0]["site"]["method"], "stated")

    def test_two_launches_from_one_site_at_different_hours_stay_apart(self):
        wen = L.SITES["文昌"][:2]
        def pad(nid, start, end):
            return {"key": "maritime:" + nid, "id": nid, "source": "maritime", "first_seen_utc": "2026-11-15T00:00:00Z", "start_utc": start, "end_utc": end,
                    "shapes": [{"kind": "circle", "points": [list(wen)], "radius": 10000}], "text": nid + "，南海，在以…为中心的圆形区域内进行火箭发射，禁止驶入。"}
        ns = {n["key"]: Z.normalise(n) for n in (pad("琼航警239/26", "2026-11-20T11:00:00Z", "2026-11-20T13:00:00Z"),
                                                  pad("琼航警245/26", "2026-11-22T07:00:00Z", "2026-11-22T09:00:00Z"))}
        out = Z.build_launches([], ns, L.SITES, datetime(2026, 11, 19, tzinfo=timezone.utc))
        self.assertEqual(len(out), 2)


class PastAttempts(unittest.TestCase):
    """済州沖 2026-11: day notices for 11/10, 11/11 and 11/13, each with a long notice whose reserve days run to 11/30."""
    def raw(self):
        def kr(nid, day, h):
            return {"key": "aviation:" + nid, "id": nid, "source": "aviation", "first_seen_utc": "2026-11-09T00:00:00Z",
                    "start_utc": f"2026-11-{day}T0{h}:00:00Z", "end_utc": f"2026-11-{day}T09:00:00Z", "evidence": ["kr-slv"],
                    "shapes": [{"kind": "polygon", "points": [[33.085, 126.3089], [33.2361, 126.3831], [33.2361, 126.7919],
                                                              [32.8928, 127.12], [32.5942, 126.5861]]}],
                    "text": (f"{nid} NOTAMN Q)RKRR/QWMLW/IV/BO/W/000/999/3535N12700E999 A)RKRR E)SPACE LAUNCH VEHICLE WILL BE LAUNCHED AS FLW "
                             "- LAUNCH SITE : 330842N1262718E INITIAL LAUNCH STAGE AREA : 1. AREA : "
                             "330506N1261832E-331410N1262259E-331410N1264731E-325334N1270712E-323539N1263510E-330506N1261832E")}
        long_ = dict(kr("Z0857/26", 13, 5), end_utc="2026-11-30T09:34:00Z")  # reserve days to 11/30
        return [kr("Z0834/26", 10, 6), kr("Z0843/26", 11, 5), kr("Z0856/26", 13, 5), long_]

    def ids(self, now):
        notices = {n["key"]: Z.normalise(n) for n in self.raw()}
        return [x["id"] for x in Z.build_launches([], notices, L.SITES, now)]

    def test_a_passed_attempt_leaves_the_list(self):
        before = self.ids(datetime(2026, 11, 12, 0, 0, tzinfo=timezone.utc))
        self.assertEqual(len(before), 1)
        self.assertIn("2026-11-13", before[0])
        self.assertEqual(self.ids(datetime(2026, 11, 30, 0, 0, tzinfo=timezone.utc)), [])

    def test_an_ll2_launch_past_its_notice_window_leaves_the_list(self):
        long_ = {"key": "aviation:LONG", "id": "LONG", "source": "aviation", "first_seen_utc": "2026-11-21T00:00:00Z",
                 "start_utc": "2026-11-27T12:53:00Z", "end_utc": "2026-12-05T13:15:00Z", "evidence": ["cn-closure"],
                 "shapes": [{"kind": "polygon", "points": [[38.9, 111.7], [38.0, 113.0], [37.8, 112.8]]}],
                 "text": "LONG NOTAMN Q)ZXXX/QRTCA/IV/BO/W/000/999/3812N11017E516 E) A TEMPORARY RESTRICTED AREA ESTABLISHED"}
        day = dict(long_, key="aviation:DAY", id="DAY", end_utc="2026-11-27T13:15:00Z", text=long_["text"].replace("LONG", "DAY"))
        notices = {n["key"]: Z.normalise(n) for n in (long_, day)}
        after = Z.build_launches(LL2, notices, L.SITES, datetime(2026, 11, 28, 0, 0, tzinfo=timezone.utc))
        self.assertNotIn("ll2:tai", [x["id"] for x in after])
        # postponed: the schedule moves to a later day, so the launch stays while the long notice holds
        moved = [dict(r, net_utc="2026-11-29T13:00:00Z") if r["ll2_id"] == "tai" else r for r in LL2]
        later = Z.build_launches(moved, notices, L.SITES, datetime(2026, 11, 28, 0, 0, tzinfo=timezone.utc))
        self.assertIn("ll2:tai", [x["id"] for x in later])

    def test_a_longer_warning_in_the_group_does_not_keep_a_closed_launch(self):
        # 酒泉 2026-11-30: a 30-minute closure grouped with a 36-hour warning; the launch is over when the closure ends
        raw = [dict(closure("SHORT", "2026-11-25T00:08:00Z", "2026-11-25T00:38:00Z", JIUQUAN_CORRIDOR)),
               dict(closure("WIDE", "2026-11-24T16:00:00Z", "2026-11-26T04:00:00Z", JIUQUAN_CORRIDOR))]
        notices = {n["key"]: Z.normalise(n) for n in raw}
        ids = lambda now: [x["id"] for x in Z.build_launches([], notices, L.SITES, now) if "酒泉" in x["id"]]
        self.assertTrue(ids(datetime(2026, 11, 25, 0, 0, tzinfo=timezone.utc)))
        self.assertEqual(ids(datetime(2026, 11, 25, 3, 0, tzinfo=timezone.utc)), [])

    def test_a_later_starting_shorter_notice_does_not_close_the_launch_early(self):
        # 2026-11-27: A6229/26 12:51-13:37Z and A6107/26 12:53-13:15Z; the launch stays until 13:37Z
        raw = [closure("A6229/26", "2026-11-25T00:01:00Z", "2026-11-25T00:47:00Z", JIUQUAN_CORRIDOR),
               closure("A6107/26", "2026-11-25T00:03:00Z", "2026-11-25T00:25:00Z", JIUQUAN_CORRIDOR)]
        notices = {n["key"]: Z.normalise(n) for n in raw}
        ids = lambda now: [x["id"] for x in Z.build_launches([], notices, L.SITES, now) if "酒泉" in x["id"]]
        self.assertTrue(ids(datetime(2026, 11, 25, 0, 30, tzinfo=timezone.utc)))
        self.assertEqual(ids(datetime(2026, 11, 25, 0, 50, tzinfo=timezone.utc)), [])


class NoticeUrls(unittest.TestCase):
    def test_only_an_outside_publisher_url_reaches_the_output(self):
        from analysis.links import external
        self.assertIsNone(external("https://notam-watch.pages.dev/n/A6096"))
        self.assertEqual(external("https://www.msa.gov.cn/x.html"), "https://www.msa.gov.cn/x.html")
        self.assertIn("external(n.get(\"url\"))", open(Z.__file__, encoding="utf-8").read())
