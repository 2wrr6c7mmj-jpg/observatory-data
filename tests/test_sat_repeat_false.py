"""rf-1 (trial): the sections of repeated false alarms (sat/repeat_false.py). Pure Python: runs without numpy too.

The main points: one "present" answer takes a section out, no answer of the scene's day or later is used, a row of the log is
not rewritten, and the map's counts do not change whatever happens here."""
from __future__ import annotations

import csv
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from sat import eval_presence as ep
from sat import repeat_false as rf

NOW = datetime(2026, 12, 23, 6, 0, tzinfo=timezone.utc)
WAY, LAT0 = "77", 21.2
LINE = [[110.400 + 0.0001 * i, 21.2] for i in range(16)]        # about 155 m along the quay
LINE_B = [[110.403 + 0.0001 * i, 21.2] for i in range(16)]


def cell(sec, s1, y, p=1.0, date=None):
    return {"section_id": sec, "s1": s1 + "T10:00:00Z", "date": date or s1, "y": y, "p": p, "p_blind1": p}


class RuleTest(unittest.TestCase):
    ROWS = [cell("A", "2026-01-01", 0), cell("A", "2026-02-01", 0), cell("A", "2026-03-01", 0, 0.0),
            cell("B", "2026-01-01", 0), cell("B", "2026-02-01", 0), cell("C", "2026-01-01", 0)]
    ANS = {"A": {"2026-01-01": 0, "2026-02-01": 0, "2026-03-01": 0}, "B": {"2026-01-01": 0, "2026-02-01": 0, "2026-02-10": 1},
           "C": {"2026-01-01": 0}}

    def setUp(self):
        self.al = rf.false_alarms([self.ROWS])

    def test_two_false_alarms_and_no_present(self):
        self.assertEqual({k: len(v) for k, v in self.al.items()}, {"A": 2, "B": 2, "C": 1})      # a silent scene is no alarm
        self.assertTrue(rf.is_repeat("A", "2026-03-01", self.al, self.ANS))
        self.assertFalse(rf.is_repeat("C", "2026-03-01", self.al, self.ANS))
        self.assertFalse(rf.is_repeat("nowhere", "2026-03-01", self.al, self.ANS))

    def test_one_present_answer_takes_the_section_out(self):
        self.assertTrue(rf.is_repeat("B", "2026-02-10", self.al, self.ANS))      # the answer of the day itself is not used
        self.assertFalse(rf.is_repeat("B", "2026-02-11", self.al, self.ANS))

    def test_only_days_strictly_before(self):
        self.assertFalse(rf.is_repeat("A", "2026-02-01T10:00:00Z", self.al, self.ANS))
        self.assertTrue(rf.is_repeat("A", "2026-02-02", self.al, self.ANS))
        late = rf.false_alarms([[cell("D", "2026-01-01", 0, date="2026-01-04"), cell("D", "2026-01-02", 0)]])
        self.assertFalse(rf.is_repeat("D", "2026-01-04", late, {}))              # the label's day counts, not the scene's
        self.assertTrue(rf.is_repeat("D", "2026-01-05", late, {}))

    def test_a_scene_answered_twice(self):
        two = rf.false_alarms([[cell("A", "2026-01-01", 0)], [cell("A", "2026-01-01", 0)]])
        self.assertEqual(len(two["A"]), 1)
        self.assertEqual(rf.false_alarms([[cell("A", "2026-01-01", 0)], [cell("A", "2026-01-01", 1)]]), {})

    def test_past_does_not_read_the_future(self):
        rows = [cell("A", "2026-01-01", 0), cell("A", "2026-02-01", 0), cell("A", "2026-03-01", 0), cell("A", "2026-04-01", 1)]
        al = {"X": rf.false_alarms([rows])}
        ans = {"X": {"A": {r["date"]: r["y"] for r in rows}}}
        p = rf.past({"X": rows}, al, ans)
        self.assertEqual((p["current"]["fp"], p["current"]["tp"]), (3, 1))
        self.assertEqual((p["rf"]["fp"], p["rf"]["tp"], p["rf"]["fn"]), (2, 0, 1))      # the arrival is held: the rule's weakness
        self.assertEqual(p["arrivals"], {"n": 1, "current_seen": 1, "rf_seen": 0})


class AnswersTest(unittest.TestCase):
    def test_all_sources_present_wins(self):
        with tempfile.TemporaryDirectory() as d:
            lab = Path(d) / "labels"
            lab.mkdir()
            (lab / "TST-s2-answers.csv").write_text("site_id,section_id,date,verified,verified_occupied\nTST,A,2026-01-01,1,0\nTST,A,2026-01-02,0,1\n")
            (lab / "TST-s1-answers.csv").write_text("site_id,section_id,s1_acquired_utc,verified,verified_occupied\nTST,A,2026-01-01T10:00:00Z,1,1\n")
            (lab / "TST-confirm-answers.csv").write_text("site_id,section_id,date,verified,verified_occupied,verified_by\n"
                                                         "TST,A,2026-02-01,1,1,owner\nTST,A,2026-02-02,1,1,ai\nTST,B,2026-02-01,1,0,owner\n")
            self.assertEqual(rf.answers(Path(d), "TST"), {"A": {"2026-01-01": 1, "2026-02-01": 1}, "B": {"2026-02-01": 0}})


class SceneTest(unittest.TestCase):
    """The count without the held stretch, on a site of two sections with a stretch each."""
    ALARMS = {"A": {"s1": "2026-01-01", "s2": "2026-01-02"}, "B": {"s1": "2026-01-01", "s2": "2026-01-02"}}

    def rows(self, ans, sts=None, feats=None):
        secs = {k: {"way_id": WAY, "side": 1, "length_m": 150.0, "line": ln, "eligible": True} for k, ln in (("A", LINE), ("B", LINE_B))}
        sts = sts or [{"n": 1, "osm_way": WAY, "side": 1, "ship_length_m": 100, "k": 1, "c_mean": 1, "p_real": 1},
                      {"n": 2, "osm_way": WAY, "side": 1, "ship_length_m": 120, "k": 1, "c_mean": 1, "p_real": 1}]
        feats = feats or [{"n": 1, "coords": LINE}, {"n": 2, "coords": LINE_B}]
        with mock.patch.object(ep, "site_sections", return_value=secs), mock.patch.object(ep, "quay_features", return_value={}), \
                mock.patch.object(ep, "est2_scenes", return_value={"2026-02-01T10:00:00Z": {"stretches": sts}}), \
                mock.patch.object(ep, "scene_features", return_value=feats), mock.patch.object(ep, "load_lines", return_value=None), \
                mock.patch("sat.berths.Berths"), mock.patch("sat.berths.feature_ok", return_value=True):
            return rf.scene_counts(Path("."), {"id": "TST", "center_lat": LAT0}, self.ALARMS, ans, NOW)

    def test_held_stretch_is_not_counted(self):
        r = self.rows({"B": {"2026-01-03": 1}})[0]                # B had a ship once
        self.assertEqual((r["warship_50"], r["warship_50_rf"], r["held_n"], r["held_sections"]), (2, 1, 1, "A"))

    def test_shared_stretch_stays(self):
        long = [{"n": 1, "osm_way": WAY, "side": 1, "ship_length_m": 180, "k": 1, "c_mean": 1, "p_real": 1}]
        feats = [{"n": 1, "coords": [LINE[0], LINE_B[-1]]}]
        r = self.rows({"B": {"2026-01-03": 1}}, long, feats)[0]
        self.assertEqual((r["warship_50"], r["warship_50_rf"], r["held_n"]), (1, 1, 0))
        r = self.rows({}, long, feats)[0]
        self.assertEqual((r["warship_50_rf"], r["held_sections"]), (0, "A+B"))


class LogTest(unittest.TestCase):
    def row(self, acq, held, n=3):
        return {"site_id": "TST", "acquired_utc": acq, "warship_50": n, "held_sections": held}

    def test_a_row_is_written_once(self):
        old = [self.row("2026-12-24T10:00:00Z", "A")]
        got = rf.merge_log(old, [self.row("2026-12-24T10:00:00Z", "", 9), self.row("2026-12-25T10:00:00Z", "B")])
        self.assertEqual([(r["held_sections"], r["warship_50"]) for r in got], [("A", 3), ("B", 3)])

    def test_since_scores_only_after_the_freeze(self):
        log = [self.row("2026-12-22T10:00:00Z", "A"), self.row("2026-12-24T10:00:00Z", "A+B"), self.row("2027-01-10T10:00:00Z", "A")]
        ans = {"TST": {"A": {"2026-12-22": 0, "2026-12-23": 0, "2026-12-26": 1, "2027-01-09": 0, "2027-01-13": 0}, "B": {"2026-12-24": 0}}}
        s = rf.since(log, ans)
        self.assertEqual((s["scenes"], s["held"], s["answered"], s["absent"], s["present"]), (2, 3, 2, 1, 1))   # an earlier day never scores
        self.assertFalse(s["adopt_met"])

    def test_adopt_line(self):
        log = [{"site_id": s, "acquired_utc": f"2026-12-{24 + i}T10:00:00Z", "held_sections": "A"} for s in ("X", "Y", "Z") for i in range(4)]
        ans = {s: {"A": {f"2026-12-{24 + i}": 0 for i in range(4)}} for s in ("X", "Y", "Z")}
        self.assertTrue(rf.since(log, ans)["adopt_met"])
        self.assertFalse(rf.since(log, {k: ans[k] for k in ("X", "Y")})["adopt_met"])


class StoredTest(unittest.TestCase):
    """On the published files (their contents change every day: only relations that always hold)."""

    @classmethod
    def setUpClass(cls):
        cls.sites = [s for s in ep.load_sites() if s["id"] in ("SLP", "LSN", "ZJG")]
        cls.res = ep.evaluate(ep.OUT, cls.sites, NOW)
        cls.doc, cls.log = rf.build(ep.OUT, cls.sites, cls.res, NOW)

    def test_counts_and_sites(self):
        n50 = {(r["site_id"], r["acquired_utc"]): r["warship_50"] for r in ep.naval50_counts(ep.OUT, self.sites)}
        new = [r for r in rf.scene_counts(ep.OUT, self.sites[-1], {}, {}, NOW)]
        for r in new:
            self.assertEqual(r["warship_50"], n50[(r["site_id"], r["acquired_utc"])])      # the map's own number
            self.assertEqual((r["warship_50_rf"], r["held_n"]), (r["warship_50"], 0))      # nothing held without an alarm
        self.assertTrue(all(int(r["warship_50_rf"]) <= int(r["warship_50"]) for r in self.log))
        self.assertNotIn("ZJG", {r["site_id"] for r in self.log})
        self.assertEqual(set(self.doc["past"]) - {"note"}, {"s1", "s2"})
        for t in ("s1", "s2"):
            self.assertLessEqual(self.doc["past"][t]["rf"]["fp"], self.doc["past"][t]["current"]["fp"])

    def test_zhanjiang_alone_writes_nothing(self):
        zjg = [s for s in self.sites if s["id"] == "ZJG"]
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(rf.write(Path(d), zjg, ep.evaluate(ep.OUT, zjg, NOW), NOW), {"sections": {}})
            self.assertEqual(list(Path(d).iterdir()), [])

    def test_files_and_failure(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            with mock.patch.object(rf, "build", return_value=(self.doc, self.log)):
                rf.write(out, self.sites, self.res, NOW)
            with (out / rf.LOG_FILE).open(encoding="utf-8", newline="") as f:
                got = list(csv.DictReader(f))
            self.assertEqual(len(got), len(self.log))
            self.assertEqual(json.loads((out / rf.JSON_FILE).read_text(encoding="utf-8"))["version"], rf.VERSION)
            before = {p.name: p.read_bytes() for p in out.iterdir()}
            buf = io.StringIO()
            with mock.patch.object(rf, "build", side_effect=KeyError("x")), redirect_stdout(buf):
                self.assertIn("KeyError", rf.safe_write(out, self.sites, self.res)["error"])
            self.assertIn("::warning", buf.getvalue())
            self.assertEqual({p.name: p.read_bytes() for p in out.iterdir()}, before)


if __name__ == "__main__":
    unittest.main()
