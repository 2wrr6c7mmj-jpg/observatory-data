"""nk.specs（弾種と発射台の諸元の表）の試験。"""
import copy
import unittest

from nk import specs as SP


def base():
    src = {"field": ["range_km"], "org": "防衛省", "title": "t", "url": "https://www.mod.go.jp/x.pdf", "accessed": "2026-12-16"}
    return {"generated": "2026-12-16",
            "missiles": [{"key": "kn-25", "name_ja": "KN-25", "class": "SRBM", "range_km": {"min": 380, "max": 400},
                          "range_flown_km": None, "launchers": ["tel-a"], "first_flight": "2019-07-31",
                          "sources": [dict(src)]}],
            "launchers": [{"key": "tel-a", "name_ja": "車両", "kind": "装輪", "axles": 4, "missiles_per_launcher": 1,
                           "carries": ["kn-25"], "first_seen": "2019", "sources": [dict(src, field=["axles"])]}]}


def img(**k):
    x = {"target": "kn-25", "target_kind": "missile", "page_url": "http://kcna.kp/a", "image_url": None,
         "published": "2024-01-01", "caption": "c", "found_via": None}
    x.update(k)
    return x


class TestValidate(unittest.TestCase):
    def errs(self, doc, images=(), cns=frozenset()):
        return SP.validate(doc, list(images), set(cns))

    def test_ok(self):
        self.assertEqual(self.errs(base(), [img()], {"kn-25"}), [])

    def test_duplicate_key(self):
        d = base()
        d["missiles"].append(copy.deepcopy(d["missiles"][0]))
        self.assertTrue(any("重複" in e for e in self.errs(d)))

    def test_cns_key_missing(self):
        self.assertTrue(any("hwasong-99" in e for e in self.errs(base(), cns={"kn-25", "hwasong-99"})))

    def test_numbers(self):
        for bad in ({"min": 500, "max": 400}, {"min": 400, "max": 400}, {"min": None, "max": None}, "400", -1,
                    {"lo": 1, "hi": 2}, True):
            d = base()
            d["missiles"][0]["range_km"] = bad
            self.assertTrue(any("range_km" in e for e in self.errs(d)), bad)
        for good in (400, 400.5, None, {"min": 450, "max": None}, {"min": None, "max": 800}):
            d = base()
            d["missiles"][0]["range_km"] = good
            self.assertEqual(self.errs(d), [], good)

    def test_url_https(self):
        d = base()
        d["missiles"][0]["sources"][0]["url"] = "http://www.mod.go.jp/x.pdf"
        self.assertTrue(any("https" in e for e in self.errs(d)))
        # 北朝鮮の国営媒体は http で配っている
        d["missiles"][0]["sources"][0]["url"] = "http://www.kcna.co.jp/a.html"
        self.assertEqual(self.errs(d), [])

    def test_range_needs_source(self):
        d = base()
        d["missiles"][0]["range_flown_km"] = 400
        self.assertTrue(any("range_flown_km: 出典" in e for e in self.errs(d)))

    def test_source_field_must_exist(self):
        d = base()
        d["missiles"][0]["sources"][0]["field"] = ["nonexistent"]
        self.assertTrue(any("nonexistent" in e for e in self.errs(d)))

    def test_cross_references(self):
        d = base()
        d["missiles"][0]["launchers"] = ["tel-z"]
        d["launchers"][0]["carries"] = ["scud-z"]
        es = self.errs(d)
        self.assertTrue(any("tel-z" in e for e in es) and any("scud-z" in e for e in es))

    def test_image_hosts(self):
        for ok in (img(), img(page_url="https://commons.wikimedia.org/wiki/File:A.jpg"),
                   img(page_url="http://www.rodong.rep.kp/en/x"), img(page_url=None, image_url="http://kcna.kp/p.jpg")):
            self.assertEqual(self.errs(base(), [ok]), [], ok)
        for bad in (img(page_url="https://en.wikipedia.org/wiki/KN-25"), img(page_url="https://kcna.kp.evil.com/a"),
                    img(page_url=None), img(target="nope"), img(image_url="https://example.com/a.jpg")):
            self.assertNotEqual(self.errs(base(), [bad]), [], bad)

    def test_estimate_range(self):
        m = base()["missiles"][0]
        self.assertEqual(SP.estimate_range(m), (380, "範囲の小さい側"))
        self.assertEqual(SP.estimate_range(dict(m, range_km=500)), (500, "値"))
        self.assertEqual(SP.estimate_range(dict(m, range_flown_km=400)), (400, "実績"))
        self.assertIsNone(SP.estimate_range(dict(m, range_km={"min": None, "max": 800})))
        self.assertIsNone(SP.estimate_range(dict(m, range_km=None)))
        self.assertIsNone(SP.estimate_range(None))


class TestRepoTable(unittest.TestCase):
    """リポジトリの表の形（中身の数には完全一致を求めない）。"""

    def test_table_is_valid(self):
        self.assertEqual(SP.validate(SP.load(), SP.load_images(), SP.cns_missile_keys()), [])

    def test_no_operator_contact(self):
        text = (SP.SPECS.read_text(encoding="utf-8") + SP.IMAGES.read_text(encoding="utf-8")).lower()
        self.assertNotIn("@", text)


if __name__ == "__main__":
    unittest.main()
