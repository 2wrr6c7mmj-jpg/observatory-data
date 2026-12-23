"""carrier-1 (sat/carrier.py): a carrier-size ship at the carrier pier. Pure Python, except the reading of an image."""
import json
import tempfile
import unittest
from pathlib import Path

from sat import carrier

try:
    import numpy as np
    from PIL import Image
except ImportError:
    np = None

BBOX = [119.955, 35.7, 120.032, 35.745]
W, H = 698, 499
FACE = {f["id"]: f for f in carrier.FACES["QGZ"]}


def sea():
    return [[-20.0] * W for _ in range(H)]


def ship(vv, face, length_m, off=None):
    """Bright pixels along the face from its start, on the measured lines (``off``: the first n lines only)."""
    for line in carrier.samples(face, BBOX, W, H)[:off]:
        for c, r in line[10:10 + int(length_m // carrier.STEP_M)]:
            for dc in (-1, 0, 1):
                vv[r][c + dc] = 0.0
    return vv


class CarrierTest(unittest.TestCase):
    def test_empty_pier(self):
        self.assertEqual(carrier.state(carrier.measure(sea(), BBOX, FACE["west"])), "absent")

    def test_carrier_on_one_side_only(self):
        vv = ship(sea(), FACE["west"], 240)
        self.assertEqual(carrier.state(carrier.measure(vv, BBOX, FACE["west"])), "present")
        self.assertEqual(carrier.state(carrier.measure(vv, BBOX, FACE["east"])), "absent")

    def test_between_is_unclear(self):
        self.assertEqual([carrier.state(x) for x in (0, 60, 70, 130, 140)], ["absent", "absent", "unclear", "unclear", "present"])

    def test_measured_off_the_quay_towards_the_water(self):
        west = carrier.samples(FACE["west"], BBOX, W, H)
        east = carrier.samples(FACE["east"], BBOX, W, H)
        self.assertLess(west[2][15][0], west[0][15][0])
        self.assertGreater(east[2][15][0], east[0][15][0])

    def test_face_outside_the_image(self):
        self.assertIsNone(carrier.measure(sea(), [119.955, 35.72, 120.032, 35.745], FACE["west"]))
        self.assertEqual(carrier.state(None), "outside")

    def test_face_not_imaged(self):
        self.assertIsNone(carrier.measure([[float("nan")] * W for _ in range(H)], BBOX, FACE["west"]))

    def test_no_data_breaks_a_run(self):
        self.assertEqual(carrier.run_m([0, 0, None, 0]), 20.0)

    def test_unverified_face_is_not_measured_and_old_rows_are_kept(self):
        with tempfile.TemporaryDirectory() as t:
            out = Path(t)
            row = {"north": {"state": "present", "run_m": 200.0}}
            (out / carrier.FILE).write_text(json.dumps({"version": carrier.VERSION, "sites": {"SYL": {"scenes": {"2026-01-01T00:00:00Z": row}}}}))
            doc = carrier.build(out)
            self.assertEqual(doc["sites"]["SYL"]["scenes"], {"2026-01-01T00:00:00Z": row})
            self.assertTrue([f for f in doc["sites"]["SYL"]["faces"] if f["id"] == "south"][0]["unverified"])

    def test_a_run_of_other_ports_writes_nothing(self):
        with tempfile.TemporaryDirectory() as t:
            carrier.write(Path(t))
            self.assertEqual(list(Path(t).iterdir()), [])

    @unittest.skipUnless(np is not None, "numpy and pillow")
    def test_from_a_published_image(self):
        with tempfile.TemporaryDirectory() as t:
            out = Path(t)
            vv = np.array(ship(sea(), FACE["east"], 240))
            red = np.clip((vv + 22) / 22 * 255, 0, 255).astype("uint8")
            (out / "chips" / "QGZ").mkdir(parents=True)
            blue = np.full_like(red, 120)
            Image.fromarray(np.dstack([red, red, blue])).save(out / "x.webp", quality=90)
            chip = {"acquired_utc": "2026-12-20T09:55:40Z", "bbox": BBOX, "chip_px": [W, H], "image": "x.webp"}
            (out / "chips" / "QGZ" / "a.json").write_text(json.dumps(chip))
            doc = carrier.write(out)
            got = doc["sites"]["QGZ"]["scenes"]["2026-12-20T09:55:40Z"]
            self.assertEqual({k: v["state"] for k, v in got.items()}, {"west": "absent", "east": "present"})
            Image.new("RGB", (W, H + 20)).save(out / "x.webp", quality=90)      # the edge of the pass: nothing imaged
            got = carrier.build(out)["sites"]["QGZ"]["scenes"]["2026-12-20T09:55:40Z"]
            self.assertEqual({v["state"] for v in got.values()}, {"outside"})
            self.assertEqual(json.loads((out / carrier.FILE).read_text(encoding="utf-8")), doc)


if __name__ == "__main__":
    unittest.main()
