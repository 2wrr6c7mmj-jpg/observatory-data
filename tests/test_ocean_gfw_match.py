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
    def __init__(self, with_ais=(), without=(), fail=None, fishing=(), non_fishing=(), fail_type=None, date="2026-10-31 10:00"):
        self.date, self.with_ais, self.without, self.fail, self.calls = date, with_ais, without, fail, []
        self.typed = {"fishing": fishing, "non_fishing": non_fishing}
        self.fail_type = fail_type

    def __call__(self, bbox, days, matched, vessel_type=None):
        self.calls.append((tuple(bbox), days, matched) + ((vessel_type,) if vessel_type else ()))
        if self.fail:
            raise gm.GfwError(self.fail)
        if vessel_type:
            if self.fail_type:
                raise gm.GfwError(self.fail_type)
            return report_doc(self.typed[vessel_type], date=self.date)
        return report_doc(self.with_ais if matched else self.without, date=self.date)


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
            self.assertEqual(m["fields"], ["lon", "lat", "class", "mark", "type"])
            self.assertEqual(m["passes"][0]["candidates"][0], [120.0, 25.5, "A", "ais", None])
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
            self.assertEqual([c[3:] for c in m["passes"][0]["candidates"]],
                             [["ais", None], ["no_ais", "fishing"], ["no_ais", "non_fishing"], ["no_ais", "mid"]])
            row = json.loads((root / "gfw" / "series.json").read_text(encoding="utf-8"))["rows"][0]
            self.assertEqual((row["A_no_ais_fishing"], row["B_no_ais_non_fishing"], row["B_no_ais_mid"], row["A_no_ais_mid"]), (1, 1, 1, 0))
            self.assertEqual((row["gfw_cells_fishing"], row["gfw_cells_non_fishing"]), (1, 1))
            self.assertTrue(row["type_checked_utc"])
            self.assertEqual(json.loads((root / "gfw" / "meta.json").read_text(encoding="utf-8"))["version"], "gfw-match-2")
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
            self.assertEqual([c[3:] for c in m["passes"][0]["candidates"]], [["no_ais", None], ["ais", None]])
            # out of the recheck days, the later path gives it (the "not matched" cells asked again)
            fake2 = Fake(without=[(25.6, 120.1)], non_fishing=[(25.6, 120.1)])
            s2 = gm.run(mon, root / "gfw", fake2, T + timedelta(days=12), AREAS, pause=lambda _: None)
            self.assertEqual((s2["asked"], s2["typed"]), (0, 1))
            self.assertEqual([c[2:] for c in fake2.calls], [(False,), (False, "fishing"), (False, "non_fishing")])
            m = json.loads((root / "gfw" / "matches" / "2026-10-31.json").read_text(encoding="utf-8"))
            self.assertEqual([c[3:] for c in m["passes"][0]["candidates"]], [["no_ais", "non_fishing"], ["ais", None]])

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
            self.assertEqual((m25["fields"][4], m25["passes"][0]["candidates"][0]), ("type", [120.1, 25.6, "A", "no_ais", "non_fishing"]))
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
