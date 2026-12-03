"""quay_ports.json (sat/quay_ports.py): the per-port est-2 and blind-1 tables in one file for the map. Pure Python."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sat import quay_ports


class QuayPortsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, rel: str, text: str) -> None:
        p = self.out / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def test_holds_each_file_as_written_and_leaves_out_ports_without_one(self):
        est = "site_id,acquired_utc,warship_median,calib_label\nSYL,2026-11-01T10:48:16Z,7,湛江流用（未較正）\n"
        self.put("quay_est2/SYL.csv", est)
        self.put("quay_est2/QGZ.csv", "site_id,acquired_utc\nQGZ,2026-11-02T10:00:00Z\n")
        self.put("quay_est2/SYL.json", "{}")                  # the per-scene detail is not the map's
        self.put("quay_blind/QDH.csv", "site_id,acquired_utc,warship_blind\nQDH,2026-11-01T10:00:00Z,2\n")
        self.put("quay_est2.csv", "site_id\nZJG\n")            # Zhanjiang's shared file stays out
        n = quay_ports.write(self.out)
        doc = json.loads((self.out / quay_ports.FILE).read_text(encoding="utf-8"))
        self.assertEqual(n, {"est2": 2, "blind": 1})
        self.assertEqual(doc["version"], quay_ports.VERSION)
        self.assertEqual(list(doc["est2"]), ["QGZ", "SYL"])
        self.assertEqual(doc["est2"]["SYL"], est)
        self.assertEqual(doc["blind"], {"QDH": "site_id,acquired_utc,warship_blind\nQDH,2026-11-01T10:00:00Z,2\n"})
        self.assertNotIn("ZJG", doc["est2"])
        self.assertIn("湛江流用", (self.out / quay_ports.FILE).read_text(encoding="utf-8"))   # UTF-8 as is, not \\u escapes

    def test_a_port_that_loses_its_table_leaves_the_file(self):
        self.put("quay_blind/LSN.csv", "site_id\nLSN\n")
        quay_ports.write(self.out)
        (self.out / "quay_blind" / "LSN.csv").unlink()      # write_blind removes the table of a port without rows
        quay_ports.write(self.out)
        doc = json.loads((self.out / quay_ports.FILE).read_text(encoding="utf-8"))
        self.assertEqual(doc["blind"], {})
        self.assertEqual(doc["est2"], {})

    def test_safe_write_never_raises(self):
        with mock.patch.object(quay_ports, "write", side_effect=OSError("disk")):
            self.assertIsNone(quay_ports.safe_write(self.out))



PUBLISHED = Path(__file__).resolve().parent.parent / "docs" / "data" / "sat"


# The published file against the published per-port files (no clock, no fixed numbers: the two are written together every day).
# A change that writes quay_blind/ or quay_est2/ without the file (an answer merged by hand, 2026-12-03 review) shows here in the
# pull request. Run only in pull requests and by hand (no GITHUB_EVENT_NAME): every other run (schedule, workflow_dispatch,
# workflow_run, push to main) tests before it collects, and there a mismatch must not stop the day's collection (CLAUDE.md).
@unittest.skipUnless(os.environ.get("GITHUB_EVENT_NAME") in (None, "pull_request"), "checked in pull requests and by hand")
@unittest.skipUnless((PUBLISHED / quay_ports.FILE).exists(), "no published quay_ports.json")
class PublishedQuayPortsTest(unittest.TestCase):
    def test_published_file_is_made_from_the_published_tables(self):
        doc = json.loads((PUBLISHED / quay_ports.FILE).read_text(encoding="utf-8"))
        fresh = quay_ports.build(PUBLISHED)
        for key in quay_ports.DIRS:
            self.assertEqual(sorted(doc[key]), sorted(fresh[key]), f"{key}: ports (python -m sat.quay_ports で作り直す)")
            for site, text in fresh[key].items():
                self.assertEqual(doc[key][site], text, f"{key} {site}: quay_ports.json is older than the table (python -m sat.quay_ports で作り直す)")


if __name__ == "__main__":
    unittest.main()
