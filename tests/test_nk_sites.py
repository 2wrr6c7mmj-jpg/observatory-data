"""nk/sites.json（発射地点の表）の形を確かめる。"""
import json
import unittest
from pathlib import Path

PATH = Path(__file__).resolve().parents[1] / "nk" / "sites.json"
FIELDS = {"key", "name_ja", "reading_ja", "name_en", "parent", "aliases_ko", "aliases_ja",
          "lat", "lon", "cns_events", "cns_shots", "cns_first", "cns_last", "frequent"}


class TestSites(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = json.loads(PATH.read_text(encoding="utf-8"))
        cls.sites = cls.doc["sites"]
        cls.by_key = {s["key"]: s for s in cls.sites}

    def test_fields(self):
        for s in self.sites:
            self.assertEqual(set(s), FIELDS, s["key"])

    def test_keys_unique(self):
        self.assertEqual(len(self.by_key), len(self.sites))

    def test_coords_in_north_korea_box(self):
        for s in self.sites:
            self.assertTrue(37.6 <= s["lat"] <= 43.1, s["key"])
            self.assertTrue(124.0 <= s["lon"] <= 130.8, s["key"])

    def test_aliases_point_to_one_site(self):
        owner = {}
        for s in self.sites:
            for a in [s["name_ja"], *s["aliases_ko"], *s["aliases_ja"]]:
                self.assertTrue(a.strip(), s["key"])
                self.assertNotIn(a, owner, f"{a} は {owner.get(a)} と {s['key']} の両方にある")
                owner[a] = s["key"]

    def test_parent_is_top_level_site(self):
        for s in self.sites:
            if s["parent"] is not None:
                self.assertIn(s["parent"], self.by_key, s["key"])
                self.assertIsNone(self.by_key[s["parent"]]["parent"], s["key"])

    def test_frequent_rule(self):
        for s in self.sites:
            want = s["cns_events"] >= 4 or (s["cns_events"] >= 2 and (s["cns_last"] or "") >= "2022")
            self.assertEqual(s["frequent"], want, s["key"])

    def test_main_sites_present(self):
        for k in ("pyongyang", "wonsan", "sohae", "tonghae", "sinpo", "samsok-test", "chunghwa"):
            self.assertTrue(self.by_key[k]["frequent"], k)

    def test_source_named(self):
        text = self.doc["coord_source"]["text"]
        self.assertIn("CNS North Korea Missile Test Database", text)
        self.assertIn("Apache License 2.0", text)

    def test_bases(self):
        bases = self.doc["bases"]
        self.assertGreaterEqual(len(bases), 9)
        keys = [b["key"] for b in bases]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertFalse(set(keys) & set(self.by_key), "基地と発射地点で同じ key")
        for b in bases:
            self.assertEqual(set(b), {"key", "name_ja", "name_ko", "name_en", "lat", "lon", "province", "units", "url"}, b["key"])
            self.assertTrue(37.6 <= b["lat"] <= 43.1 and 124.0 <= b["lon"] <= 130.8, b["key"])
            self.assertTrue(b["url"].startswith("https://beyondparallel.csis.org/"), b["key"])
        self.assertIn("Beyond Parallel", self.doc["bases_source"]["text"])


if __name__ == "__main__":
    unittest.main()
