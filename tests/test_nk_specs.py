"""nk.specs（弾種と発射台の諸元の表）の試験。"""
import copy
import tempfile
import unittest
from pathlib import Path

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
    """Commons の CC BY-SA の 1 枚。"""
    x = {"target": "kn-25", "target_kind": "missile", "file": "kn-25-1.jpg", "origin": "commons",
         "page_url": "https://commons.wikimedia.org/wiki/File:A.jpg",
         "image_url": "https://upload.wikimedia.org/wikipedia/commons/a/ab/A.jpg", "retrieved": "2026-12-16",
         "author": "Someone", "license": "CC BY-SA 4.0", "license_url": "https://creativecommons.org/licenses/by-sa/4.0",
         "media": None, "published": None, "caption": "c"}
    x.update(k)
    return x


def kcna(**k):
    return img(**dict({"origin": "kcna", "page_url": "http://kcna.kp/en/article/detail/x",
                       "image_url": "http://kcna.kp/siteFiles/photo/202411/PIC1.jpg", "author": None,
                       "license": "朝鮮中央通信の掲載写真（所有者の判断で参考として載せる）", "license_url": None,
                       "media": "朝鮮中央通信", "published": "2024-11-01"}, **k))


def jpeg_width(path: Path) -> int:
    """JPEG の幅（SOF の欄を読む。pillow 無しで動く）。"""
    b = path.read_bytes()
    i = 2
    while i < len(b) - 9:
        if b[i] != 0xFF:
            i += 1
            continue
        m = b[i + 1]
        if m in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            return int.from_bytes(b[i + 7:i + 9], "big")
        i += 2 + int.from_bytes(b[i + 2:i + 4], "big")
    raise ValueError(f"{path}: JPEG の幅が読めない")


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

    def test_image_records(self):
        for ok in (img(), img(license="CC0", author=None), img(license="Public domain", author=None),
                   img(license="CC BY 2.0"), kcna(), kcna(page_url=None),
                   kcna(origin="rodong", media="労働新聞", page_url="http://www.rodong.rep.kp/en/x",
                        image_url="http://www.rodong.rep.kp/photo/a.jpg")):
            self.assertEqual(self.errs(base(), [ok]), [], ok)
        for bad in (img(page_url="https://en.wikipedia.org/wiki/KN-25"), img(page_url=None),
                    img(image_url="https://example.com/a.jpg"), img(target="nope", file="nope-1.jpg"),
                    img(file="kn-25.jpg"), img(file="tel-a-1.jpg"), img(license=""), img(license=None),
                    img(license="Fair use"), img(author=None), img(author=" "), img(license="CC BY 4.0", author=""),
                    img(retrieved=None), img(caption=""), img(origin="flickr"),
                    kcna(media=None), kcna(published=None), kcna(page_url="https://kcna.kp.evil.com/a"),
                    kcna(page_url=None, image_url=None), kcna(license=" ")):
            self.assertNotEqual(self.errs(base(), [bad]), [], bad)

    def test_image_count_and_duplicates(self):
        four = [img(file=f"kn-25-{i}.jpg") for i in range(1, 5)]
        self.assertTrue(any("3 枚" in e for e in self.errs(base(), four)))
        self.assertTrue(any("重複" in e for e in self.errs(base(), [img(), img()])))

    def test_image_file_exists(self):
        with tempfile.TemporaryDirectory() as d:
            es = SP.validate(base(), [img()], set(), Path(d))
            self.assertTrue(any("kn-25-1.jpg が無い" in e for e in es))
            (Path(d) / "kn-25-1.jpg").write_bytes(b"x")
            self.assertEqual(SP.validate(base(), [img()], set(), Path(d)), [])

    def test_public_attaches_images(self):
        pub = SP.public(base(), [img(), img(file="kn-25-2.jpg")])
        self.assertNotIn("images", {k for k in pub if k not in ("missiles", "launchers", "generated")})
        ims = pub["missiles"][0]["images"]
        self.assertEqual([x["file"] for x in ims], ["img/kn-25-1.jpg", "img/kn-25-2.jpg"])
        self.assertEqual(ims[0]["license"], "CC BY-SA 4.0")
        self.assertEqual(pub["launchers"][0]["images"], [])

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
        # cns.json の弾種の鍵とは照らさない。cns.json は定期の取り込みが書き換えるので、表に無い鍵が来た日に
        # この試験（取り込みの前段の門）が落ちると、取り込みと公開が止まる。表に無い鍵は組み立てが
        # docs/data/nk/status.json の unknown_keys に出し、取り込みの実行が公開の後に失敗で知らせる。
        # 手元で照らすのは python -m nk.specs。
        self.assertEqual(SP.validate(SP.load(), SP.load_images(), None, SP.IMG_DIR), [])

    def test_image_files(self):
        """画像は幅 960px 以下・合計 30 MB 以内で、記録の無いファイルを置かない。"""
        recorded = {im["file"] for im in SP.load_images()}
        on_disk = {p.name for p in SP.IMG_DIR.glob("*")} if SP.IMG_DIR.exists() else set()
        self.assertEqual(on_disk - recorded, set())
        self.assertLessEqual(sum((SP.IMG_DIR / f).stat().st_size for f in recorded), 30_000_000)
        for f in recorded:
            self.assertLessEqual(jpeg_width(SP.IMG_DIR / f), SP.IMG_WIDTH_MAX, f)

    def test_no_operator_contact(self):
        text = (SP.SPECS.read_text(encoding="utf-8") + SP.IMAGES.read_text(encoding="utf-8")).lower()
        self.assertNotIn("@", text)


if __name__ == "__main__":
    unittest.main()
