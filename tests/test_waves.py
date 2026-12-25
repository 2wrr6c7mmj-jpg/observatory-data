"""波浪予報の切り出し（waves/collect.py）。通信も numpy も使わない。"""
import http.client
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from unittest import mock

from waves import collect as w

RUN = datetime(2026, 12, 25, tzinfo=timezone.utc)
IDX = "\n".join(["1:0:d=2026122500:WIND:surface:24 hour fcst:", "2:100:d=2026122500:HTSGW:surface:24 hour fcst:",
                 "3:250:d=2026122500:SWELL:1 in sequence:24 hour fcst:", "4:300:d=2026122500:DIRPW:surface:24 hour fcst:"])


def sea(h=2.0):
    return [[h] * w.NX for _ in range(w.NY)]


def way(d=90.0):
    return [[d] * w.DX for _ in range(w.DY)]


class Waves(unittest.TestCase):
    def test_grid_size(self):
        self.assertEqual((w.NX, w.NY, w.DX, w.DY), (137, 109, 69, 55))

    def test_span_of_a_field(self):
        self.assertEqual(w.span_of(IDX, "HTSGW"), (100, 249))
        self.assertEqual(w.span_of(IDX, "DIRPW"), (300, None))
        with self.assertRaises(w.Bad):
            w.span_of(IDX, "PERPW")

    def test_pack_and_back(self):
        rows = [[0, 255, 3, 254, 255], [255, 0, 0, 1, 72]]
        self.assertEqual(w.unpack(w.pack(rows), 5), rows)

    def test_newest_complete_run(self):
        now = RUN + timedelta(hours=13, minutes=40)
        self.assertEqual(w.latest_run(now, lambda r: r <= RUN + timedelta(hours=6)), RUN + timedelta(hours=6))
        with self.assertRaises(w.Bad):
            w.latest_run(now, lambda r: False)

    def test_a_server_error_is_not_a_missing_run(self):
        def down(run):
            raise urllib.error.HTTPError("", 500, "", None, None)
        with self.assertRaises(urllib.error.HTTPError):
            w.latest_run(RUN, down)

    def test_a_cut_off_answer_is_asked_again(self):
        class Answer:
            status = 206
            def __init__(self, body): self.body = body
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self):
                if self.body is None:
                    raise http.client.IncompleteRead(b"x")
                return self.body
        with mock.patch.object(w.time, "sleep"), mock.patch.object(w.urllib.request, "urlopen", side_effect=[Answer(None), Answer(b"ab"), Answer(b"abc")]):
            self.assertEqual(w.get("https://example.org/", (0, 2)), b"abc")

    def test_values(self):
        cells = sea()
        cells[0][0], cells[0][1], cells[0][2] = None, 12.34, 0.04
        self.assertEqual(w.heights(cells)[0][:4], [255, 123, 0, 20])
        d = way()
        d[0][0], d[0][1] = None, 359.0
        self.assertEqual(w.directions(d)[0][:3], [255, 0, 18])

    def test_odd_values_stop_the_run(self):
        for cells in (sea(30.0), sea(-1.0), sea(0.1), sea()[1:], [[None] * w.NX for _ in range(w.NY)]):
            with self.assertRaises(w.Bad):
                w.heights(cells)
        with self.assertRaises(w.Bad):
            w.directions(way(400.0))
        with self.assertRaises(w.Bad):
            w.directions([[None] * w.DX for _ in range(w.DY)])

    def test_all_hours_or_nothing(self):
        frames = [(sea(), way())] * len(w.HOURS)
        out = w.build(RUN, frames)
        self.assertEqual((out["run"], out["step_h"], len(out["height"]["frames"])), ("2026-12-25T00:00:00Z", 6, 29))
        self.assertEqual(w.unpack(out["height"]["frames"][3], w.NX)[5][7], 20)
        with self.assertRaises(w.Bad):
            w.build(RUN, frames[1:])


if __name__ == "__main__":
    unittest.main()
