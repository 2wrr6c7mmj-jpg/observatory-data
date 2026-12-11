"""ocean/gfw_match.py: marks of the open-sea candidates against GFW's detections (standard library only; no network, no token)."""
from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ocean import gfw_match as gm

ACQ = "2026-10-31T10:08:57Z"
T = gm.parse_utc(ACQ)
BBOX = [119.5, 25.3, 121.0, 26.5]
AREAS = {"TSN": {"id": "TSN", "bbox": BBOX}}


def report_doc(cells, date="2026-10-31 10:00", key="public-global-sar-presence:v5.0"):
    return {"entries": [{key: [{"date": date, "detections": 1, "flag": "", "lat": la, "lon": lo, "vesselIDs": 1} for la, lo in cells]}], "total": 1}


def monitor_dir(root: Path, feats, day="2026-10-31"):
    d = root / "monitor" / "candidates"
    d.mkdir(parents=True)
    fc = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]},
         "properties": {"area": area, "acquired_utc": acq, "class": cls}} for lon, lat, cls, area, acq in feats]}
    (d / f"{day}.geojson").write_text(json.dumps(fc), encoding="utf-8")
    return root / "monitor"


class Fake:
    """Each kind of cells is a list, or {bbox tuple: list} for several areas."""

    def __init__(self, with_ais=(), without=(), fail=None, fishing=(), non_fishing=(), fail_type=None, date="2026-10-31 10:00",
                 matched_nf=(), fail_matched_nf=None):
        self.date, self.with_ais, self.without, self.fail, self.calls = date, with_ais, without, fail, []
        self.typed = {"fishing": fishing, "non_fishing": non_fishing}
        self.fail_type, self.matched_nf, self.fail_matched_nf = fail_type, matched_nf, fail_matched_nf

    def __call__(self, bbox, days, matched, vessel_type=None):
        self.calls.append((tuple(bbox), days, matched) + ((vessel_type,) if vessel_type else ()))

        def of(x):
            return x.get(tuple(bbox), []) if isinstance(x, dict) else x
        if self.fail:
            raise gm.GfwError(self.fail)
        if vessel_type and matched:
            if self.fail_matched_nf:
                raise gm.GfwError(self.fail_matched_nf)
            return report_doc(of(self.matched_nf), date=self.date)
        if vessel_type:
            if self.fail_type:
                raise gm.GfwError(self.fail_type)
            return report_doc(of(self.typed[vessel_type]), date=self.date)
        return report_doc(of(self.with_ais if matched else self.without), date=self.date)


def lane_doc(cells_hours, key="public-global-presence:v3.0"):
    """A cargo presence report: {(lat, lon): hours a month} given for each of the twelve months, split over two flags."""
    rows = []
    for (la, lo), h in cells_hours.items():
        for mo in range(1, 13):
            rows += [{"date": f"2026-{mo:02d}", "flag": f, "hours": h / 2, "lat": la, "lon": lo, "vesselIDs": 3} for f in ("PAN", "LBR")]
    return {"entries": [{key: rows}]}


class GfwMatchTest(unittest.TestCase):
    def test_rows_and_cells(self):
        doc = report_doc([(25.5, 120.0)])
        self.assertEqual(len(gm.rows_of(doc)), 1)
        self.assertEqual(gm.rows_of({"entries": [{"x": None}]}), [])            # a dataset without data
        self.assertEqual(gm.cells(doc, gm.hours_of(T)), [(25.5, 120.0)])
        self.assertEqual(gm.cells(report_doc([(25.5, 120.0)], date="2026-10-31 21:00"), gm.hours_of(T)), [])   # another pass of the day
        self.assertEqual(gm.cells({"entries": [{"k": [{"date": "2026-10-31 10:00", "detections": 0, "lat": 1, "lon": 2}]}]}, gm.hours_of(T)), [])

    def test_hours_near_the_hour_and_date_range(self):
        self.assertEqual(gm.hours_of(gm.parse_utc("2026-10-31T10:30:00Z")), {"2026-10-31 10:00"})
        self.assertEqual(gm.hours_of(T), {"2026-10-31 09:00", "2026-10-31 10:00"})                 # 10:08: the hour before counts too
        self.assertEqual(gm.hours_of(gm.parse_utc("2026-10-31T09:55:00Z")), {"2026-10-31 09:00", "2026-10-31 10:00"})
        self.assertEqual(gm.date_range(T), "2026-10-31,2026-11-01")
        self.assertEqual(gm.date_range(gm.parse_utc("2026-10-31T23:58:00Z")), "2026-10-31,2026-11-02")
        self.assertEqual(gm.date_range(gm.parse_utc("2026-11-01T00:03:00Z")), "2026-10-31,2026-11-02")

    def test_classify(self):
        a, n = [(25.50, 120.00)], [(25.60, 120.10)]
        self.assertEqual(gm.classify(25.503, 120.003, a, n), "ais")         # ~0.45 km from the AIS cell
        self.assertEqual(gm.classify(25.602, 120.099, a, n), "no_ais")
        self.assertEqual(gm.classify(25.55, 120.05, a, n), "none")          # kilometres from both
        self.assertEqual(gm.classify(25.508, 120.0, a, n), "none")          # 0.88 km: outside the radius
        self.assertEqual(gm.classify(25.5, 120.0, [(25.505, 120.0)], [(25.502, 120.0)]), "no_ais")   # the nearer kind wins
        self.assertEqual(gm.classify(25.5, 120.0, [], []), "none")

    def test_due(self):
        self.assertFalse(gm.due(T, None, T + timedelta(days=4, hours=23)))
        self.assertTrue(gm.due(T, None, T + timedelta(days=5, hours=1)))
        done = {"status": "done"}
        self.assertTrue(gm.due(T, done, T + timedelta(days=8)))
        self.assertFalse(gm.due(T, done, T + timedelta(days=9, hours=1)))     # recheck days over
        self.assertTrue(gm.due(T, {"status": "waiting"}, T + timedelta(days=15)))
        self.assertFalse(gm.due(T, {"status": "waiting"}, T + timedelta(days=22)))

    def test_run_marks_counts_and_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mon = monitor_dir(root, [(120.000, 25.500, "A", "TSN", ACQ), (120.100, 25.600, "A", "TSN", ACQ), (120.300, 25.900, "A", "TSN", ACQ),
                                     (120.001, 25.501, "B", "TSN", ACQ), (114.0, 22.0, "A", "XXX", ACQ)])
            fake = Fake(with_ais=[(25.50, 120.00)], without=[(25.60, 120.10)])
            now = T + timedelta(days=6)
            s = gm.run(mon, root / "gfw", fake, now, AREAS, pause=lambda _: None)
            self.assertEqual((s["asked"], s["done"], s["waiting"], s["failed"]), (1, 1, 0, 0))   # the unknown area is not asked for
            self.assertEqual([c[2:] for c in fake.calls], [(True,), (False,), (False, "fishing"), (False, "non_fishing")])
            self.assertEqual(fake.calls[0][:2], (tuple(BBOX), "2026-10-31,2026-11-01"))
            st = json.loads((root / "gfw" / "passes.json").read_text(encoding="utf-8"))
            e = st["passes"][0]
            self.assertEqual((e["status"], e["A_ais"], e["A_no_ais"], e["A_none"], e["B_ais"]), ("done", 1, 1, 1, 1))
            self.assertEqual(st["attribution"], gm.ATTRIBUTION)
            m = json.loads((root / "gfw" / "matches" / "2026-10-31.json").read_text(encoding="utf-8"))
            self.assertEqual(m["fields"], ["lon", "lat", "class", "mark", "type", "discount"])
            self.assertEqual(m["passes"][0]["candidates"][0], [120.0, 25.5, "A", "ais", None, None])
            self.assertEqual(sorted(c[3] for c in m["passes"][0]["candidates"]), ["ais", "ais", "no_ais", "none"])
            self.assertEqual([c[4] for c in m["passes"][0]["candidates"] if c[3] == "no_ais"], ["mid"])   # no typed cell near it
            self.assertEqual((e["A_no_ais_mid"], e["A_no_ais_fishing"], e["gfw_cells_fishing"]), (1, 0, 0))
            rows = json.loads((root / "gfw" / "series.json").read_text(encoding="utf-8"))["rows"]
            self.assertEqual(rows[0]["A_no_ais"], 1)
            self.assertIn("Powered by Global Fishing Watch", json.loads((root / "gfw" / "meta.json").read_text(encoding="utf-8"))["attribution"])
            # GFW's own rows and identifiers are not in what is written
            text = "".join(p.read_text(encoding="utf-8") for p in (root / "gfw").rglob("*.json"))
            self.assertNotIn("vesselIDs", text)
            self.assertNotIn("detections", text)
            # the recheck days over: not asked again, files unchanged
            fake2 = Fake()
            s2 = gm.run(mon, root / "gfw", fake2, T + timedelta(days=12), AREAS, pause=lambda _: None)
            self.assertEqual((s2["asked"], fake2.calls), (0, []))

    def test_filter_and_vessel_type(self):
        self.assertEqual(gm.report_filter(True), "matched='true'")
        self.assertEqual(gm.report_filter(False, "fishing"), "matched='false' AND neural_vessel_type='Likely Fishing'")
        self.assertEqual(gm.report_filter(False, "non_fishing"), "matched='false' AND neural_vessel_type='Likely non-fishing'")
        near, far = (25.501, 120.0), (25.5063, 120.0)                      # 0.11 km and 0.70 km from the candidate
        self.assertEqual(gm.vessel_type(25.5, 120.0, [near, far], {"non_fishing": [far]}), "mid")    # the call of another cell is not taken
        self.assertEqual(gm.vessel_type(25.5, 120.0, [near, far], {"fishing": [near], "non_fishing": [far]}), "fishing")
        self.assertEqual(gm.vessel_type(25.5, 120.0, [near], {"non_fishing": [(25.5014, 120.0004)]}), "non_fishing")   # the same cell
        self.assertEqual(gm.vessel_type(25.5, 120.0, [near], {"non_fishing": [(25.511, 120.0)]}), "mid")             # the next cell
        self.assertEqual(gm.vessel_type(25.5, 120.0, [near], {"fishing": [near], "non_fishing": [near]}), "mid")     # both on it
        self.assertEqual(gm.vessel_type(25.5, 120.0, [], {"fishing": [near]}), "mid")
        self.assertEqual(gm.vessel_type(25.5, 120.0, [(25.51, 120.0)], {"fishing": [(25.51, 120.0)]}), "mid")       # 1.1 km: not its detection

    def test_types_of_no_ais_and_series(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mon = monitor_dir(root, [(120.0, 25.5, "A", "TSN", ACQ), (120.1, 25.6, "A", "TSN", ACQ), (120.2, 25.7, "B", "TSN", ACQ),
                                     (120.3, 25.8, "B", "TSN", ACQ)])
            fake = Fake(with_ais=[(25.5, 120.0)], without=[(25.6, 120.1), (25.7, 120.2), (25.8, 120.3)],
                        fishing=[(25.6, 120.1)], non_fishing=[(25.7, 120.2)])
            gm.run(mon, root / "gfw", fake, T + timedelta(days=6), AREAS, pause=lambda _: None)
            self.assertEqual([c[2:] for c in fake.calls], [(True,), (False,), (False, "fishing"), (False, "non_fishing")])
            m = json.loads((root / "gfw" / "matches" / "2026-10-31.json").read_text(encoding="utf-8"))
            self.assertEqual([c[3:5] for c in m["passes"][0]["candidates"]],
                             [["ais", None], ["no_ais", "fishing"], ["no_ais", "non_fishing"], ["no_ais", "mid"]])
            row = json.loads((root / "gfw" / "series.json").read_text(encoding="utf-8"))["rows"][0]
            self.assertEqual((row["A_no_ais_fishing"], row["B_no_ais_non_fishing"], row["B_no_ais_mid"], row["A_no_ais_mid"]), (1, 1, 1, 0))
            self.assertEqual((row["gfw_cells_fishing"], row["gfw_cells_non_fishing"]), (1, 1))
            self.assertTrue(row["type_checked_utc"])
            self.assertEqual(json.loads((root / "gfw" / "meta.json").read_text(encoding="utf-8"))["version"], "gfw-match-3")
            # no no_ais candidate: the typed reports are not asked for
            mon2 = monitor_dir(root / "b", [(120.0, 25.5, "A", "TSN", ACQ)])
            fake2 = Fake(with_ais=[(25.5, 120.0)])
            gm.run(mon2, root / "b" / "gfw", fake2, T + timedelta(days=6), AREAS, pause=lambda _: None)
            self.assertEqual([c[2:] for c in fake2.calls], [(True,), (False,)])
            e = json.loads((root / "b" / "gfw" / "passes.json").read_text(encoding="utf-8"))["passes"][0]
            self.assertEqual((e["gfw_cells_fishing"], e["A_no_ais_mid"]), (None, 0))
            self.assertTrue(e["type_checked_utc"])

    def test_type_failure_keeps_the_match_without_type(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mon = monitor_dir(root, [(120.1, 25.6, "A", "TSN", ACQ), (120.0, 25.5, "A", "TSN", ACQ)])
            fake = Fake(with_ais=[(25.5, 120.0)], without=[(25.6, 120.1)], fail_type="HTTP 404")
            s = gm.run(mon, root / "gfw", fake, T + timedelta(days=6), AREAS, pause=lambda _: None)
            self.assertEqual((s["failed"], s["done"], s["type_failed"], s["typed"]), (0, 1, 1, 0))
            self.assertEqual(len(fake.calls), 3)                              # not asked again by the later pass of the same run
            e = json.loads((root / "gfw" / "passes.json").read_text(encoding="utf-8"))["passes"][0]
            self.assertEqual((e["status"], e["A_no_ais"], e["A_ais"], e["A_no_ais_mid"], e["gfw_cells_fishing"]), ("done", 1, 1, None, None))
            self.assertNotIn("type_checked_utc", e)
            m = json.loads((root / "gfw" / "matches" / "2026-10-31.json").read_text(encoding="utf-8"))
            self.assertEqual([c[3:] for c in m["passes"][0]["candidates"]], [["no_ais", None, None], ["ais", None, None]])
            # out of the recheck days, the later path gives it (the "not matched" cells asked again)
            fake2 = Fake(without=[(25.6, 120.1)], non_fishing=[(25.6, 120.1)])
            s2 = gm.run(mon, root / "gfw", fake2, T + timedelta(days=12), AREAS, pause=lambda _: None)
            self.assertEqual((s2["asked"], s2["typed"]), (0, 1))
            self.assertEqual([c[2:] for c in fake2.calls], [(False,), (False, "fishing"), (False, "non_fishing")])
            m = json.loads((root / "gfw" / "matches" / "2026-10-31.json").read_text(encoding="utf-8"))
            self.assertEqual([c[3:] for c in m["passes"][0]["candidates"]], [["no_ais", "non_fishing", None], ["ais", None, None]])

    def old_state(self, out: Path, acqs, no_ais_days=None):
        """gfw-match-1 files: done, four fields, no type."""
        (out / "matches").mkdir(parents=True)
        entries = []
        for a in acqs:
            mark = "no_ais" if no_ais_days is None or a[:10] in no_ais_days else "ais"
            entries.append({"area": "TSN", "acquired_utc": a, "status": "done", "checked_utc": a, "first_done_utc": a,
                            "A_ais": int(mark == "ais"), "A_no_ais": int(mark == "no_ais"), "A_none": 0, "B_ais": 0, "B_no_ais": 0, "B_none": 0,
                            "gfw_cells_ais": 1, "gfw_cells_no_ais": 1})
            (out / "matches" / f"{a[:10]}.json").write_text(json.dumps({"version": "gfw-match-1", "fields": ["lon", "lat", "class", "mark"],
                "passes": [{"area": "TSN", "acquired_utc": a, "candidates": [[120.1, 25.6, "A", mark]]}]}), encoding="utf-8")
        (out / "passes.json").write_text(json.dumps({"passes": entries}), encoding="utf-8")

    def test_backfill_of_passes_matched_before_the_type(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            acqs = [f"2026-10-{d:02d}T10:08:57Z" for d in (25, 26, 27)]
            mon = monitor_dir(root, [(120.1, 25.6, "A", "TSN", a) for a in acqs])
            out = root / "gfw"
            self.old_state(out, acqs, no_ais_days={"2026-10-25", "2026-10-27"})   # the 26th has no no_ais candidate
            now = T + timedelta(days=20)                       # all out of their recheck days
            fake = Fake(without=[(25.6, 120.1)], non_fishing=[(25.6, 120.1)], date="2026-10-25 10:00")
            s = gm.run(mon, out, fake, now, AREAS, pause=lambda _: None, max_type_passes=1)
            self.assertEqual((s["asked"], s["typed"], s["type_asked"]), (0, 2, 1))   # the 25th asked, the 26th needs no report; cap 1
            self.assertEqual([c[2:] for c in fake.calls], [(False,), (False, "fishing"), (False, "non_fishing")])
            self.assertEqual(fake.calls[0][1], "2026-10-25,2026-10-26")
            m25 = json.loads((out / "matches" / "2026-10-25.json").read_text(encoding="utf-8"))
            self.assertEqual((m25["fields"][4], m25["passes"][0]["candidates"][0]), ("type", [120.1, 25.6, "A", "no_ais", "non_fishing", None]))
            self.assertEqual(json.loads((out / "matches" / "2026-10-26.json").read_text(encoding="utf-8"))["passes"][0]["candidates"][0][4], None)
            self.assertEqual(json.loads((out / "matches" / "2026-10-27.json").read_text(encoding="utf-8"))["fields"], ["lon", "lat", "class", "mark"])
            st = {e["acquired_utc"][:10]: e for e in json.loads((out / "passes.json").read_text(encoding="utf-8"))["passes"]}
            self.assertEqual((st["2026-10-25"]["A_no_ais_non_fishing"], st["2026-10-25"]["A_ais"], st["2026-10-25"]["checked_utc"]), (1, 0, acqs[0]))
            self.assertNotIn("type_checked_utc", st["2026-10-27"])
            # the next run: the 27th only, then nothing is asked again
            fake2 = Fake(without=[(25.6, 120.1)], fishing=[(25.6, 120.1)], date="2026-10-27 10:00")
            s2 = gm.run(mon, out, fake2, now, AREAS, pause=lambda _: None, max_type_passes=1)
            self.assertEqual((s2["typed"], len(fake2.calls)), (1, 3))
            fake3 = Fake()
            gm.run(mon, out, fake3, now, AREAS, pause=lambda _: None)
            self.assertEqual(fake3.calls, [])
            self.assertEqual(json.loads((out / "series.json").read_text(encoding="utf-8"))["rows"][2]["A_no_ais_fishing"], 1)

    def test_backfill_failure_changes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            acqs = [f"2026-10-{d:02d}T10:08:57Z" for d in (20, 21, 22, 23, 24)]
            mon = monitor_dir(root, [(120.1, 25.6, "A", "TSN", a) for a in acqs])
            out = root / "gfw"
            self.old_state(out, acqs)
            before_matches = {p.name: p.read_bytes() for p in (out / "matches").glob("*.json")}
            before_passes = json.loads((out / "passes.json").read_text(encoding="utf-8"))["passes"]
            fake = Fake(without=[(25.6, 120.1)], fail_type="HTTP 500")
            s = gm.run(mon, out, fake, T + timedelta(days=20), AREAS, pause=lambda _: None)
            self.assertEqual((s["typed"], s["type_failed"]), (0, 3))        # stops after three failures in a row
            self.assertEqual(len(fake.calls), 6)                             # "not matched" and the first typed report, three times
            self.assertEqual({p.name: p.read_bytes() for p in (out / "matches").glob("*.json")}, before_matches)
            self.assertEqual(json.loads((out / "passes.json").read_text(encoding="utf-8"))["passes"], before_passes)

    def test_no_backfill_when_the_service_is_down(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old = [f"2026-10-{d:02d}T10:08:57Z" for d in (10, 11)]
            new = [f"2026-10-{d:02d}T10:08:57Z" for d in (25, 26, 27, 28)]
            mon = monitor_dir(root, [(120.1, 25.6, "A", "TSN", a) for a in old + new])
            out = root / "gfw"
            self.old_state(out, old)
            fake = Fake(fail="HTTP 401")
            s = gm.run(mon, out, fake, T + timedelta(days=1), AREAS, pause=lambda _: None)
            self.assertEqual((s["failed"], s["type_asked"]), (3, 0))
            self.assertEqual(len(fake.calls), 3)

    def test_out_of_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            acqs = [f"2026-10-{d:02d}T10:08:57Z" for d in (25, 26)]
            mon = monitor_dir(root, [(120.1, 25.6, "A", "TSN", a) for a in acqs])
            fake = Fake(without=[(25.6, 120.1)], fishing=[(25.6, 120.1)], date="2026-10-25 10:00")
            # the time is used up after two reports: the first pass is kept without its type, nothing more is asked
            report = gm.retrying(fake, pause=lambda _: None, deadline=2, clock=lambda: len(fake.calls))
            s = gm.run(mon, root / "gfw", report, T + timedelta(days=1), AREAS, pause=lambda _: None)
            self.assertTrue(s["out_of_time"])
            self.assertEqual((s["asked"], s["done"], s["failed"], len(fake.calls)), (1, 1, 0, 2))
            e = json.loads((root / "gfw" / "passes.json").read_text(encoding="utf-8"))["passes"]
            self.assertEqual(len(e), 1)
            self.assertNotIn("type_checked_utc", e[0])
            # the next run matches the second pass (the first, still in its recheck days, comes back empty and is kept)
            # and the later path gives the first its type
            fake2 = Fake(without=[(25.6, 120.1)], date="2026-10-26 10:00")
            s2 = gm.run(mon, root / "gfw", fake2, T + timedelta(days=1), AREAS, pause=lambda _: None)
            self.assertEqual((s2["asked"], s2["done"], s2["typed"], s2["out_of_time"]), (2, 1, 1, False))
            self.assertTrue(all(e.get("type_checked_utc") for e in json.loads((root / "gfw" / "passes.json").read_text(encoding="utf-8"))["passes"]))

    def test_retrying(self):
        calls, waits = [], []

        def flaky(*a, **kw):
            calls.append(a)
            if len(calls) < 3:
                raise gm.GfwError("HTTP 404", retry=True)
            return {"ok": 1}
        self.assertEqual(gm.retrying(flaky, pause=waits.append)(1, 2, False, "fishing"), {"ok": 1})
        self.assertEqual((len(calls), len(waits)), (3, 2))

    def test_http_report_asks_again_by_status(self):
        import io
        import urllib.error
        from unittest import mock

        def http(code):
            return urllib.error.HTTPError(gm.URL, code, "x", {}, io.BytesIO(b'{"messages":[{"detail":"d"}]}'))
        cases = [(http(401), False), (http(403), False), (http(404), True), (http(429), True), (http(500), True), (http(503), True),
                 (TimeoutError("t"), False), (urllib.error.URLError(TimeoutError("t")), False),
                 (urllib.error.URLError(ConnectionResetError("r")), True), (ConnectionResetError("r"), True)]
        for exc, again in cases:
            with self.subTest(exc=repr(exc)):
                with mock.patch.object(gm.urllib.request, "urlopen", side_effect=exc) as op:
                    ask = gm.retrying(lambda *a: gm.http_report("tok", BBOX, "2026-10-31,2026-11-01", *a), pause=lambda _: None)
                    with self.assertRaises(gm.GfwError) as cm:
                        ask(False, "fishing")
                    self.assertEqual(cm.exception.retry, again)
                    self.assertEqual(op.call_count, gm.TRIES if again else 1)
                    self.assertNotIn("tok", str(cm.exception))
        with mock.patch.object(gm.urllib.request, "urlopen") as op:
            op.return_value.__enter__.return_value.read.return_value = b'{"entries":[]}'
            self.assertEqual(gm.http_report("tok", BBOX, "d", False, "non_fishing"), {"entries": []})
            q = op.call_args[0][0].full_url
            self.assertIn("neural_vessel_type%3D%27Likely+non-fishing%27", q)
            self.assertEqual(op.call_args[1]["timeout"], gm.TIMEOUT_S)

    def test_waiting_then_done_and_never_taken_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mon = monitor_dir(root, [(120.0, 25.5, "A", "TSN", ACQ)])
            s = gm.run(mon, root / "gfw", Fake(), T + timedelta(days=5, hours=2), AREAS, pause=lambda _: None)
            self.assertEqual((s["done"], s["waiting"]), (0, 1))
            self.assertEqual(json.loads((root / "gfw" / "passes.json").read_text(encoding="utf-8"))["passes"][0]["status"], "waiting")
            self.assertFalse((root / "gfw" / "matches").exists())
            gm.run(mon, root / "gfw", Fake(with_ais=[(25.5, 120.0)]), T + timedelta(days=6), AREAS, pause=lambda _: None)
            e = json.loads((root / "gfw" / "passes.json").read_text(encoding="utf-8"))["passes"][0]
            self.assertEqual((e["status"], e["A_ais"]), ("done", 1))
            first = e["first_done_utc"]
            gm.run(mon, root / "gfw", Fake(), T + timedelta(days=7), AREAS, pause=lambda _: None)   # an empty answer later
            e = json.loads((root / "gfw" / "passes.json").read_text(encoding="utf-8"))["passes"][0]
            self.assertEqual((e["status"], e["A_ais"], e["first_done_utc"]), ("done", 1, first))

    def test_no_gfw_after_the_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mon = monitor_dir(root, [(120.0, 25.5, "A", "TSN", ACQ)])
            gm.run(mon, root / "gfw", Fake(), T + timedelta(days=20, hours=12), AREAS, pause=lambda _: None)
            self.assertEqual(json.loads((root / "gfw" / "passes.json").read_text(encoding="utf-8"))["passes"][0]["status"], "no_gfw")

    def test_errors_stop_and_keep_the_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            feats = [(120.0, 25.5, "A", "TSN", f"2026-10-{d:02d}T10:08:57Z") for d in (25, 26, 27, 28, 29)]
            mon = monitor_dir(root, feats)
            fake = Fake(fail="HTTP 401")
            s = gm.run(mon, root / "gfw", fake, T + timedelta(days=6), AREAS, pause=lambda _: None)
            self.assertEqual((s["failed"], s["done"]), (3, 0))          # stops after three failures in a row from the start
            self.assertEqual(len(fake.calls), 3)
            self.assertEqual(json.loads((root / "gfw" / "passes.json").read_text(encoding="utf-8"))["passes"], [])

    def test_lane_period_and_bands(self):
        self.assertEqual(gm.lane_period(datetime(2026, 12, 11, tzinfo=timezone.utc)), ("lanes-202512-202611", "2025-12-01,2026-12-01"))
        self.assertEqual(gm.lane_period(datetime(2026, 12, 5, tzinfo=timezone.utc))[0], "lanes-202512-202611")
        self.assertEqual(gm.lane_period(datetime(2026, 12, 4, 23, tzinfo=timezone.utc)), ("lanes-202511-202610", "2025-11-01,2026-11-01"))
        self.assertEqual(gm.lane_period(datetime(2027, 1, 5, tzinfo=timezone.utc)), ("lanes-202601-202612", "2026-01-01,2027-01-01"))
        self.assertEqual(gm.lane_period(datetime(2027, 1, 1, tzinfo=timezone.utc))[0], "lanes-202512-202611")
        self.assertEqual([gm.band(h) for h in (0, 29.9, 30, 99.9, 100, 299, 300, 5000)], [0, 0, 1, 1, 2, 2, 3, 3])
        self.assertEqual(gm.cell_key(25.64, 120.06), "25.6,120.1")
        self.assertEqual(gm.cell_key(26.8, 122.6), "26.8,122.6")
        grid = gm.lane_bands(lane_doc({(25.6, 120.1): 350, (25.4, 120.5): 150, (25.9, 120.3): 50, (26.0, 120.0): 20}))
        self.assertEqual(grid, {"25.6,120.1": 3, "25.4,120.5": 2, "25.9,120.3": 1})   # the twelve months averaged, the flags summed
        self.assertTrue(gm.in_lane(grid, 25.42, 120.48))
        self.assertFalse(gm.in_lane(grid, 25.9, 120.3))     # band 1 is not a lane
        self.assertFalse(gm.in_lane(grid, 20.0, 120.0))

    def test_owned_counts_an_overlap_once(self):
        areas = {"TWE_S": {"bbox": [121.5, 21.8, 122.6, 23.6]}, "BASHI": {"bbox": [120.3, 20.5, 122.0, 22.0]}}
        self.assertTrue(gm.owned(21.9, 121.8, "TWE_S", areas))
        self.assertFalse(gm.owned(21.9, 121.8, "BASHI", areas))
        self.assertTrue(gm.owned(21.0, 121.0, "BASHI", areas))

    GRID = {(25.6, 120.1): 350, (25.4, 120.5): 150, (25.9, 120.3): 50, (25.6, 121.5): 120}
    CANDS = [(120.1, 25.6, "A"), (120.3, 25.9, "A"), (120.5, 25.4, "A"), (120.48, 25.42, "B"), (120.0, 25.3, "A")]

    def lane_fake(self, matched_nf, **kw):
        """c1 lane non_fishing, c2 non_fishing off the lanes (band 1), c3 fishing on a lane, c4 B non_fishing on a lane, c5 ais."""
        return Fake(with_ais=[(25.3, 120.0)], without=[(25.6, 120.1), (25.9, 120.3), (25.4, 120.5), (25.42, 120.48)],
                    fishing=[(25.4, 120.5)], non_fishing=[(25.6, 120.1), (25.9, 120.3), (25.42, 120.48)], matched_nf=matched_nf, **kw)

    def test_lanes_and_reception_on_new_matches(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mon = monitor_dir(root, [c + ("TSN", ACQ) for c in self.CANDS])
            asked = []

            def lane_report(days):
                asked.append(days)
                return lane_doc(self.GRID)
            on_lane = [(25.6, round(120.06 + 0.008 * i, 3)) for i in range(10)]          # 10 matched + 2 not matched on the lanes: 0.833
            fake = self.lane_fake(on_lane + [(25.9, 120.3)] * 5)             # off the lanes: not counted
            now = T + timedelta(days=6)                                       # 2026-11-06
            s = gm.run(mon, root / "gfw", fake, now, AREAS, pause=lambda _: None, lane_report=lane_report)
            self.assertEqual((asked, s["lane_grid"], s["laned"], s["lane_asked"]), (["2025-11-01,2026-11-01"], "lanes-202511-202610", 0, 0))
            # the "not matched" non-fishing cells of the type are used again: one more report
            self.assertEqual([c[2:] for c in fake.calls], [(True,), (False,), (False, "fishing"), (False, "non_fishing"), (True, "non_fishing")])
            lanes = json.loads((root / "gfw" / "lanes.json").read_text(encoding="utf-8"))
            self.assertEqual((lanes["version"], lanes["cells"]), ("lanes-202511-202610", {"1": ["25.9,120.3"], "2": ["25.4,120.5", "25.6,121.5"], "3": ["25.6,120.1"]}))
            self.assertIn("Powered by Global Fishing Watch", lanes["attribution"])
            self.assertIn("CC BY-NC 4.0", lanes["license"])
            text = (root / "gfw" / "lanes.json").read_text(encoding="utf-8")
            for word in ("hours\"", "vesselIDs", "PAN", "350"):
                self.assertNotIn(word, text)
            m = json.loads((root / "gfw" / "matches" / "2026-10-31.json").read_text(encoding="utf-8"))
            self.assertEqual([c[3:] for c in m["passes"][0]["candidates"]],
                             [["no_ais", "non_fishing", "lane"], ["no_ais", "non_fishing", None], ["no_ais", "fishing", None],
                              ["no_ais", "non_fishing", "lane"], ["ais", None, None]])
            e = json.loads((root / "gfw" / "passes.json").read_text(encoding="utf-8"))["passes"][0]
            self.assertEqual({k: e[k] for k in gm.LANE_KEYS},
                             {"A_no_ais_non_fishing_counted": 1, "A_no_ais_non_fishing_lane": 1, "B_no_ais_non_fishing_lane": 1,
                              "rx_lane_matched": 10, "rx_lane_unmatched": 2, "rx_rate": 0.833, "rx_ok": True, "lane_grid": "lanes-202511-202610"})
            row = json.loads((root / "gfw" / "series.json").read_text(encoding="utf-8"))["rows"][0]
            self.assertEqual((row["A_no_ais_non_fishing"], row["A_no_ais_non_fishing_counted"], row["rx_ok"]), (2, 1, True))
            meta = json.loads((root / "gfw" / "meta.json").read_text(encoding="utf-8"))
            self.assertEqual((meta["version"], meta["fields"][5]), ("gfw-match-3", "discount"))
            self.assertEqual(set(meta["discounts"]), {"null", "lane", "rx"})
            # the grid of this month is not asked again; the next one from the 2nd of the month
            gm.run(mon, root / "gfw", self.lane_fake(on_lane), now + timedelta(days=1), AREAS, pause=lambda _: None, lane_report=lane_report)
            self.assertEqual(len(asked), 1)

    def test_poor_reception_and_too_few(self):
        for matched, rate, ok, discounts in ((8, 0.8, True, [None, None]), (7, None, None, [None, None]), (9, 0.75, False, ["rx", "rx"])):
            with self.subTest(matched=matched), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                mon = monitor_dir(root, [c + ("TSN", ACQ) for c in self.CANDS])
                # not matched on the lanes: c1, c4 and (for the third) one more
                fake = self.lane_fake([(25.6, round(120.06 + 0.008 * i, 3)) for i in range(matched)])
                if matched == 9:
                    fake.typed["non_fishing"] = fake.typed["non_fishing"] + [(25.62, 120.12)]
                gm.run(mon, root / "gfw", fake, T + timedelta(days=6), AREAS, pause=lambda _: None, lane_report=lambda d: lane_doc(self.GRID))
                e = json.loads((root / "gfw" / "passes.json").read_text(encoding="utf-8"))["passes"][0]
                self.assertEqual((e["rx_rate"], e["rx_ok"]), (rate, ok))
                c = json.loads((root / "gfw" / "matches" / "2026-10-31.json").read_text(encoding="utf-8"))["passes"][0]["candidates"]
                self.assertEqual([c[1][5], c[2][5]], discounts)        # the no_ais candidates off the lanes (non-fishing, fishing)
                self.assertEqual((c[0][5], c[4][5]), ("lane", None))  # lane stays lane; the ais candidate gets nothing
                self.assertEqual(e["A_no_ais_non_fishing_counted"], 0 if ok is False else 1)

    def test_reception_over_the_areas_of_one_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            twn = [121.0, 25.3, 122.6, 26.6]
            areas = {"TSN": {"id": "TSN", "bbox": BBOX}, "TWN": {"id": "TWN", "bbox": twn}}
            mon = monitor_dir(root, [c + ("TSN", ACQ) for c in self.CANDS] + [(121.5, 25.6, "A", "TWN", ACQ), (121.8, 26.2, "A", "TWN", ACQ)])
            tsn, twn_t = tuple(BBOX), tuple(twn)
            fake = Fake(with_ais={tsn: [(25.3, 120.0)]},
                        without={tsn: [(25.6, 120.1), (25.9, 120.3), (25.4, 120.5), (25.42, 120.48)], twn_t: [(25.6, 121.5), (26.2, 121.8)]},
                        fishing={tsn: [(25.4, 120.5)]},
                        non_fishing={tsn: [(25.6, 120.1), (25.9, 120.3), (25.42, 120.48)], twn_t: [(25.6, 121.5), (26.2, 121.8), (25.61, 121.5)]},
                        matched_nf={tsn: [(25.6, round(120.06 + 0.008 * i, 3)) for i in range(4)], twn_t: [(25.6, 121.5 + i * 0.01) for i in range(3)]})
            gm.run(mon, root / "gfw", fake, T + timedelta(days=6), areas, pause=lambda _: None, lane_report=lambda d: lane_doc(self.GRID))
            es = {e["area"]: e for e in json.loads((root / "gfw" / "passes.json").read_text(encoding="utf-8"))["passes"]}
            # TSN 4 + 2, TWN 3 + 2: each under ten, together 7 / 11
            self.assertEqual([(es[a]["rx_lane_matched"], es[a]["rx_lane_unmatched"]) for a in ("TSN", "TWN")], [(4, 2), (3, 2)])
            self.assertEqual({(e["rx_rate"], e["rx_ok"]) for e in es.values()}, {(0.636, False)})
            m = json.loads((root / "gfw" / "matches" / "2026-10-31.json").read_text(encoding="utf-8"))
            twn_marks = [p for p in m["passes"] if p["area"] == "TWN"][0]["candidates"]
            self.assertEqual([c[5] for c in twn_marks], ["lane", "rx"])
            self.assertEqual((es["TWN"]["A_no_ais_non_fishing_counted"], es["TSN"]["A_no_ais_non_fishing_counted"]), (0, 0))

    def typed_state(self, out: Path, acqs):
        """gfw-match-2 files: done, typed, five fields, no discounts (one non-fishing candidate on a lane, one off it)."""
        (out / "matches").mkdir(parents=True)
        entries = []
        for a in acqs:
            entries.append({"area": "TSN", "acquired_utc": a, "status": "done", "checked_utc": a, "first_done_utc": a, "type_checked_utc": a,
                            "A_ais": 0, "A_no_ais": 2, "A_none": 0, "B_ais": 0, "B_no_ais": 0, "B_none": 0, "A_no_ais_non_fishing": 2,
                            "gfw_cells_ais": 1, "gfw_cells_no_ais": 2})
            (out / "matches" / f"{a[:10]}.json").write_text(json.dumps({"version": "gfw-match-2", "fields": ["lon", "lat", "class", "mark", "type"],
                "passes": [{"area": "TSN", "acquired_utc": a, "candidates": [[120.1, 25.6, "A", "no_ais", "non_fishing"],
                                                                             [120.3, 25.9, "A", "no_ais", "non_fishing"]]}]}), encoding="utf-8")
        (out / "passes.json").write_text(json.dumps({"passes": entries}), encoding="utf-8")
        gm.write_lanes(out, "lanes-202510-202609", "2025-10-01,2026-10-01", gm.lane_bands(lane_doc(self.GRID)), T)

    def test_backfill_of_the_discounts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            acqs = [f"2026-10-{d:02d}T10:08:57Z" for d in (25, 26, 27)]
            mon = monitor_dir(root, [(120.1, 25.6, "A", "TSN", a) for a in acqs])
            out = root / "gfw"
            self.typed_state(out, acqs)
            fake = Fake(matched_nf=[(25.6, round(120.06 + 0.008 * i, 3)) for i in range(12)], non_fishing=[(25.6, 120.1)], date="2026-10-25 10:00")
            s = gm.run(mon, out, fake, T + timedelta(days=20), AREAS, pause=lambda _: None, max_lane_passes=2)
            self.assertEqual((s["asked"], s["typed"], s["laned"], s["lane_asked"]), (0, 0, 2, 2))
            self.assertEqual([c[2:] for c in fake.calls], [(True, "non_fishing"), (False, "non_fishing")] * 2)
            m25 = json.loads((out / "matches" / "2026-10-25.json").read_text(encoding="utf-8"))
            self.assertEqual((m25["fields"][5], [c[5] for c in m25["passes"][0]["candidates"]]), ("discount", ["lane", None]))
            self.assertEqual(json.loads((out / "matches" / "2026-10-27.json").read_text(encoding="utf-8"))["version"], "gfw-match-2")
            st = {e["acquired_utc"][:10]: e for e in json.loads((out / "passes.json").read_text(encoding="utf-8"))["passes"]}
            self.assertEqual((st["2026-10-25"]["A_no_ais_non_fishing_counted"], st["2026-10-25"]["rx_ok"], st["2026-10-25"]["lane_grid"]),
                             (1, True, "lanes-202510-202609"))
            self.assertIsNone(st["2026-10-27"].get("lane_grid"))
            rows = json.loads((out / "series.json").read_text(encoding="utf-8"))["rows"]
            self.assertEqual([(r["A_no_ais_non_fishing_counted"], r["rx_ok"]) for r in rows], [(1, True), (1, None), (None, None)])   # the 26th: no detection that hour
            # the next run: the 27th, then nothing is asked again
            gm.run(mon, out, Fake(date="2026-10-27 10:00"), T + timedelta(days=20), AREAS, pause=lambda _: None)
            fake3 = Fake()
            gm.run(mon, out, fake3, T + timedelta(days=20), AREAS, pause=lambda _: None)
            self.assertEqual(fake3.calls, [])

    def test_discount_backfill_failure_changes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            acqs = [f"2026-10-{d:02d}T10:08:57Z" for d in (20, 21, 22, 23, 24)]
            mon = monitor_dir(root, [(120.1, 25.6, "A", "TSN", a) for a in acqs])
            out = root / "gfw"
            self.typed_state(out, acqs)
            before_matches = {p.name: p.read_bytes() for p in (out / "matches").glob("*.json")}
            before_passes = json.loads((out / "passes.json").read_text(encoding="utf-8"))["passes"]
            fake = Fake(fail_matched_nf="HTTP 500")
            s = gm.run(mon, out, fake, T + timedelta(days=20), AREAS, pause=lambda _: None)
            self.assertEqual((s["laned"], s["lane_failed"], len(fake.calls)), (0, 3, 3))   # stops after three failures in a row
            self.assertEqual({p.name: p.read_bytes() for p in (out / "matches").glob("*.json")}, before_matches)
            self.assertEqual(json.loads((out / "passes.json").read_text(encoding="utf-8"))["passes"], before_passes)

    def test_lane_failure_on_a_new_match_keeps_match_and_type(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mon = monitor_dir(root, [c + ("TSN", ACQ) for c in self.CANDS])
            fake = self.lane_fake([], fail_matched_nf="HTTP 404")
            s = gm.run(mon, root / "gfw", fake, T + timedelta(days=6), AREAS, pause=lambda _: None, lane_report=lambda d: lane_doc(self.GRID))
            self.assertEqual((s["done"], s["typed"], s["lane_failed"], s["laned"]), (1, 0, 1, 0))   # not asked again in the same run
            e = json.loads((root / "gfw" / "passes.json").read_text(encoding="utf-8"))["passes"][0]
            self.assertEqual((e["A_no_ais_non_fishing"], e["lane_grid"], e["A_no_ais_non_fishing_counted"]), (2, None, None))
            c = json.loads((root / "gfw" / "matches" / "2026-10-31.json").read_text(encoding="utf-8"))["passes"][0]["candidates"]
            self.assertEqual([x[5] for x in c], [None] * 5)
            # out of the recheck days, the later path gives the discounts
            fake2 = self.lane_fake([(25.6, round(120.06 + 0.008 * i, 3)) for i in range(10)])
            s2 = gm.run(mon, root / "gfw", fake2, T + timedelta(days=12), AREAS, pause=lambda _: None)
            self.assertEqual((s2["asked"], s2["laned"]), (0, 1))
            c = json.loads((root / "gfw" / "matches" / "2026-10-31.json").read_text(encoding="utf-8"))["passes"][0]["candidates"]
            self.assertEqual([x[5] for x in c], ["lane", None, None, "lane", None])

    def test_grid_failure_keeps_the_grid(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "gfw"
            out.mkdir()
            gm.write_lanes(out, "lanes-202509-202608", "x", {"25.6,120.1": 3}, T)
            mon = monitor_dir(root, [c + ("TSN", ACQ) for c in self.CANDS])

            def broken(days):
                raise gm.GfwError("HTTP 503")
            s = gm.run(mon, out, self.lane_fake([]), T + timedelta(days=6), AREAS, pause=lambda _: None, lane_report=broken)
            self.assertTrue(s["lane_grid_failed"])
            self.assertEqual(gm.load_lanes(out), ("lanes-202509-202608", {"25.6,120.1": 3}))
            e = json.loads((out / "passes.json").read_text(encoding="utf-8"))["passes"][0]
            self.assertEqual(e["lane_grid"], "lanes-202509-202608")       # the old grid is used
            s2 = gm.run(mon, out, self.lane_fake([]), T + timedelta(days=6), AREAS, pause=lambda _: None, lane_report=lambda d: {"entries": []})
            self.assertTrue(s2["lane_grid_failed"])                       # an empty answer does not replace it
            self.assertEqual(gm.load_lanes(out)[0], "lanes-202509-202608")

    def test_grid_with_far_fewer_lanes_is_not_taken(self):
        old = {f"25.{i},120.1": 2 for i in range(10)}
        for n_new, taken in ((6, False), (7, True), (12, True)):
            with self.subTest(n_new=n_new), tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp)
                gm.write_lanes(out, "lanes-202509-202608", "x", old, T)
                summary = {"errors": [], "lane_grid_failed": False, "lane_grid": None, "out_of_time": False}
                new = {(25.0 + i / 10, 121.1): 150 for i in range(n_new)}
                version, grid = gm.refresh_lanes(out, lambda d: lane_doc(new), datetime(2026, 11, 6, tzinfo=timezone.utc), summary)
                self.assertEqual(version, "lanes-202511-202610" if taken else "lanes-202509-202608")
                self.assertEqual(summary["lane_grid_failed"], not taken)
                self.assertEqual(gm.load_lanes(out)[0], version)
                if not taken:
                    self.assertIn("10 → 6", summary["errors"][0])
        with tempfile.TemporaryDirectory() as tmp:            # no grid before: any answer with cells is taken
            summary = {"errors": [], "lane_grid_failed": False, "lane_grid": None, "out_of_time": False}
            version, _ = gm.refresh_lanes(Path(tmp), lambda d: lane_doc({(25.0, 121.1): 150}), datetime(2026, 11, 6, tzinfo=timezone.utc), summary)
            self.assertEqual(version, "lanes-202511-202610")

    def test_rx_compared_before_rounding(self):
        e = {"lane_grid": "g", "rx_lane_matched": 1999, "rx_lane_unmatched": 501}      # 0.7996
        self.assertEqual(gm.rx_of([e]), (0.8, False))
        self.assertEqual(gm.rx_of([dict(e, rx_lane_matched=2000, rx_lane_unmatched=500)]), (0.8, True))
        self.assertEqual(gm.rx_of([dict(e, lane_grid=None)]), (None, None))     # not measured with a grid

    def test_recheck_keeps_the_discounts_when_only_they_fail(self):
        on_lane = [(25.6, round(120.06 + 0.008 * i, 3)) for i in range(10)]
        for same, want in ((True, ["lane", None, None, "lane", None]), (False, [None] * 5)):
            with self.subTest(same=same), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                mon = monitor_dir(root, [c + ("TSN", ACQ) for c in self.CANDS])
                lanes = lambda d: lane_doc(self.GRID)   # noqa: E731
                gm.run(mon, root / "gfw", self.lane_fake(on_lane), T + timedelta(days=6), AREAS, pause=lambda _: None, lane_report=lanes)
                before = json.loads((root / "gfw" / "passes.json").read_text(encoding="utf-8"))["passes"][0]
                fake = self.lane_fake(on_lane, fail_matched_nf="HTTP 500")
                if not same:
                    fake.typed["non_fishing"] = [(25.9, 120.3), (25.42, 120.48)]   # c1 is now mid: its type changed
                s = gm.run(mon, root / "gfw", fake, T + timedelta(days=7), AREAS, pause=lambda _: None, lane_report=lanes)
                self.assertEqual((s["done"], s["lane_failed"]), (1, 1))
                e = json.loads((root / "gfw" / "passes.json").read_text(encoding="utf-8"))["passes"][0]
                c = json.loads((root / "gfw" / "matches" / "2026-10-31.json").read_text(encoding="utf-8"))["passes"][0]["candidates"]
                self.assertEqual([x[5] for x in c], want)
                if same:
                    self.assertEqual({k: e[k] for k in gm.LANE_KEYS}, {k: before[k] for k in gm.LANE_KEYS})
                    self.assertNotEqual(e["checked_utc"], before["checked_utc"])
                else:
                    self.assertEqual((e["lane_grid"], e["A_no_ais_non_fishing_counted"]), (None, None))   # given later (needs_lane)

    def test_old_marks_are_read_as_not_discounted(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "d.json"
            path.write_text(json.dumps({"passes": [{"area": "TSN", "acquired_utc": "2026-10-01T00:00:00Z", "candidates": [[1, 2, "A", "ais"], [1, 2, "A", "no_ais", "mid"]]}]}), encoding="utf-8")
            gm.write_day(path, {("TWN", ACQ): [[3, 4, "A", "ais", None]]})
            doc = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual([c for p in doc["passes"] for c in p["candidates"]],
                             [[1, 2, "A", "ais", None, None], [1, 2, "A", "no_ais", "mid", None], [3, 4, "A", "ais", None, None]])

    def test_http_lanes_query(self):
        from unittest import mock
        with mock.patch.object(gm.urllib.request, "urlopen") as op:
            op.return_value.__enter__.return_value.read.return_value = b'{"entries":[]}'
            gm.http_lanes("tok", "2025-12-01,2026-12-01")
            q = op.call_args[0][0].full_url
            for part in ("public-global-presence", "vessel_type+%3D+%27cargo%27", "spatial-resolution=LOW", "temporal-resolution=MONTHLY"):
                self.assertIn(part, q)
            self.assertEqual(op.call_args[1]["timeout"], gm.LANE_TIMEOUT_S)

    def test_main_without_token(self):
        import contextlib
        import io
        import os
        old = os.environ.pop("GFW_API_TOKEN", None)
        try:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                self.assertEqual(gm.main([]), 0)
            self.assertIn("GFW_API_TOKEN", buf.getvalue())
        finally:
            if old is not None:
                os.environ["GFW_API_TOKEN"] = old


if __name__ == "__main__":
    unittest.main()
