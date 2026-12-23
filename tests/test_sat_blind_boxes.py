"""quay_blind/<site>.json: the frames of the resident quays behind ``warship_blind`` (user 2026-12-23: frames and count agree)."""
import unittest

from sat import eval_presence as ep


class BlindBoxesTest(unittest.TestCase):
    def test_a_frame_for_every_resident_section_the_radar_did_not_see(self):
        boxes = {}
        res = ep.blind_counts(ep.OUT, None, {}, boxes)
        for sid, rows in res.items():
            for r in rows:
                got = boxes[sid][r["acquired_utc"]]
                self.assertEqual(len(got), r["resident_sections"] - r["resident_seen"], (sid, r["acquired_utc"]))
                for b in got:
                    w, s, e, n = b["box_lonlat"]
                    self.assertTrue(w < e and s < n and 0 < b["ships"] <= 1, (sid, b))

    def test_doc_keeps_the_newest_scenes_with_their_count(self):
        rows = [{"acquired_utc": f"2026-11-{d:02d}T00:00:00Z", "warship_blind": d} for d in range(1, 15)]
        doc = ep.blind_box_doc("XSN", rows, {})
        self.assertEqual(len(doc["scenes"]), ep.NAVAL50_BOX_SCENES)
        self.assertEqual(doc["scenes"]["2026-11-14T00:00:00Z"], {"warship_blind": 14, "boxes": []})


if __name__ == "__main__":
    unittest.main()
