"""Cyber-Watch（cyber/）の試験。ネットに出ない。毎日変わる公開データとの完全一致は求めない。"""
import contextlib
import copy
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from cyber import build as B
from cyber import update as U


def quiet(f, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()):
        return f(*a, **k)


def vuln(n, day="2026-12-01", **k):
    return {"cveID": f"CVE-2026-{n:04d}", "vendorProject": "V", "product": "P", "dateAdded": day,
            "knownRansomwareCampaignUse": "Unknown", **k}


def kev(n, **k):
    return {"catalogVersion": "2026.12.22", "vulnerabilities": [vuln(i + 1000, **k) for i in range(n)]}


def ext(i):
    return [{"source_name": "mitre-attack", "external_id": i}]


def stix(groups=2):
    o = [{"type": "intrusion-set", "id": f"intrusion-set--{i}", "name": f"Group {i}", "aliases": [f"Group {i}", f"Alias{i}"],
          "description": f"About. (Citation: Rep{i})",
          "external_references": ext(f"G{i:04d}") + [{"source_name": f"Rep{i}", "description": "X. (2024, May 1). T."}]}
         for i in range(1, groups + 1)]
    o += [{"type": "malware", "id": "malware--1", "name": "Bad\u202eRAT", "description": "SECRET HOWTO", "external_references": ext("S0001")},
          {"type": "tool", "id": "tool--1", "name": "Tool", "description": "SECRET HOWTO", "external_references": ext("S0002")},
          {"type": "campaign", "id": "campaign--1", "name": "Camp", "first_seen": "2024-02-01T00:00:00Z",
           "last_seen": "2024-03-01T00:00:00Z", "external_references": ext("C0001")}]
    rel = lambda t, a, b, d="", **k: {"type": "relationship", "id": f"r{a}{b}", "relationship_type": t, "source_ref": a,
                                      "target_ref": b, "description": d, **k}
    o += [rel("uses", "intrusion-set--1", "malware--1", "via CVE-2024-1234 SECRET HOWTO"),
          rel("uses", "intrusion-set--2", "malware--1", revoked=True),
          rel("attributed-to", "campaign--1", "intrusion-set--2"), rel("uses", "campaign--1", "tool--1")]
    return {"objects": o}


class Kev(unittest.TestCase):
    def test_rows_are_newest_first_and_clean(self):
        d = kev(1)
        d["vulnerabilities"].append(vuln(1, "2026-12-22", vendorProject=" A\x07 B ", knownRansomwareCampaignUse="Known"))
        self.assertEqual(U.parse_kev(d)["rows"][0], ["CVE-2026-0001", "A B", "P", "2026-12-22", 1])

    def test_broken_lists_are_refused(self):
        old = U.parse_kev(kev(100))
        self.assertEqual(len(U.parse_kev(kev(80), old)["rows"]), 80)
        for bad in (kev(79), {}, [], {"catalogVersion": "x", "vulnerabilities": []}, kev(100, dateAdded="12/01/2026"),
                    {"catalogVersion": "x", "vulnerabilities": [None]}):
            with self.assertRaises(U.Broken):
                U.parse_kev(bad, old)


class Attack(unittest.TestCase):
    def test_links_through_campaigns_and_no_descriptions(self):
        a = U.parse_attack(stix(), "20.1")
        self.assertEqual(a["groups"]["G0001"]["tools"], ["S0001"])
        self.assertEqual(a["groups"]["G0002"]["tools"], ["S0002"])   # 作戦を通した分。取り消された線は数えない
        self.assertEqual(a["groups"]["G0001"]["cves"], ["CVE-2024-1234"])
        self.assertEqual(a["groups"]["G0001"]["report_years"], [(2024, 1)])
        self.assertEqual(a["tools"]["S0001"], ["Bad RAT", 1])
        self.assertNotIn("SECRET", json.dumps(a))

    def test_shrunk_or_changed_is_refused(self):
        old = U.parse_attack(stix(10), "20.1")
        for bad in (stix(7), {}, {"objects": []}):
            with self.assertRaises(U.Broken):
                U.parse_attack(bad, "20.2", old)

    def test_country_needs_agreement(self):
        a = U.parse_attack(stix(), "20.1")
        m = {"values": [{"value": "alias 1", "meta": {"country": "CN"}}, {"value": "Group 2", "meta": {"country": "CN"}},
                        {"value": "other", "meta": {"country": "RU", "synonyms": ["Group 2"]}}, {"value": "no meta"}]}
        self.assertEqual(U.parse_misp(m, a), {"G0001": "CN"})


class Run(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)

    def test_only_a_new_version_is_downloaded(self):
        U.dump("attack.json", U.parse_attack(stix(), "20.1"), self.dir)
        asked = []

        def get(url):
            asked.append(url)
            return {"collections": [{"name": "Enterprise ATT&CK", "versions": [{"version": "9.0"}, {"version": "20.1"}]}]}
        self.assertFalse(quiet(U.run_attack, get, self.dir))
        self.assertEqual(asked, [U.INDEX_URL])

    def test_a_broken_misp_leaves_attack_as_it_was(self):
        U.dump("attack.json", U.parse_attack(stix(), "20.1"), self.dir)
        before = (self.dir / "attack.json").read_bytes()
        answers = {U.INDEX_URL: {"collections": [{"name": "Enterprise ATT&CK", "versions": [{"version": "20.2"}]}]},
                   U.ATTACK_URL.format("20.2"): stix(3), U.MISP_URL: {"values": []}}
        with self.assertRaises(U.Broken):
            quiet(U.run_attack, answers.get, self.dir)
        self.assertEqual((self.dir / "attack.json").read_bytes(), before)


class Build(unittest.TestCase):
    """実物の表を写して組み立てる。"""
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.src, self.out = self.dir / "s", self.dir / "o"
        shutil.copytree(U.SOURCE, self.src)

    def make(self, day="2027-01-10"):
        r = B.build(self.src, self.out, day)
        return (*(json.loads((self.out / f"{n}.json").read_text("utf-8")) for n in ("graph", "changes", "meta")), r[1])

    def edit(self, name, f):
        d = U.load(name, source=self.src)
        f(d)
        U.dump(name, d, self.src)

    def test_same_input_same_output_and_links_exist(self):
        g, _, _, _ = self.make()
        self.assertEqual(g, self.make()[0])
        for x in g["g"]:
            self.assertTrue(all(0 <= i < len(g["s"]) for i in x[4]) and all(0 <= i < len(g["c"]) for i in x[5]))
            self.assertTrue(all(isinstance(v, int) for v in x[7:9]))
        users = [0] * len(g["s"])
        for x in g["g"]:
            for i in x[4]:
                users[i] += 1
        self.assertTrue(all((len(s) == 6) == (n > 1) for s, n in zip(g["s"], users)))

    def test_public_data_has_only_https_links_and_no_tool_links(self):
        g, ch, meta, _ = self.make()
        text = json.dumps([g, ch, meta], ensure_ascii=False)
        self.assertNotIn("attack.mitre.org/software", text)
        for bad in ("javascript:", "[.]", "hxxp"):
            self.assertNotIn(bad, text)
        links = [u for x in g["g"] for u in [e[4] for e in x[9]["e"]] + [o[2] for o in x[9].get("o", [])] + [x[9].get("u", "")]]
        self.assertGreater(len(links), 500)
        self.assertEqual([u for u in links if u and not u.startswith("https://")], [])
        self.assertTrue(all(len(s) in (4, 6) for s in g["s"]))

    def test_new_group_appears_without_moving_the_old_ones(self):
        before = U.load("layout.json", source=self.src)

        def add(a):
            a["groups"]["G9999"] = {"name": "Newcomer", "aliases": [], "tools": ["S0002", "S9999"], "cves": [], "reports": 0,
                                    "report_years": []}
            a["tools"]["S9999"] = ["Unknown Thing", 1]
        self.edit("attack.json", add)
        g, ch, _, todo = self.make()
        after = U.load("layout.json", source=self.src)
        self.assertEqual({k: after[k] for k in before}, before)
        row = next(x for x in g["g"] if x[1] == "G9999")
        self.assertEqual((row[9]["w"], row[9]["p"]), (B.PENDING, 1))
        self.assertIn(B.UNSORTED, g["f"])
        self.assertIn(["2027-01-10", "Newcomer"], ch["groups"])
        self.assertEqual((todo["説明"], todo["道具の種類"]), (["Newcomer"], ["Unknown Thing"]))
        self.assertNotIn(["2027-01-10", "Newcomer"], self.make("2027-02-20")[1]["groups"])

    def test_retired_group_does_not_stop_the_build(self):
        gid = U.load("recent.json", source=self.src)["events"][0]["group"]
        self.edit("attack.json", lambda a: a["groups"].pop(gid))
        self.assertIn(gid, self.make()[3]["ATT&CK の番号（取り下げ）"])

    def test_mistakes_in_the_hand_written_tables_are_named(self):
        src = B.load_all(self.src)
        self.assertEqual(B.check(src), [])
        for change, word in ((dict(url="http://a.b/"), "出典"), (dict(by=""), "出典"), (dict(group="X-none"), "番号"),
                             (dict(date="2026/04"), "時期"), (dict(country="日本", japan=0), "日本")):
            s = copy.deepcopy(src)
            s["recent"]["events"][0].update(change)
            self.assertTrue(any(word in b for b in B.check(s)), change)


if __name__ == "__main__":
    unittest.main()
