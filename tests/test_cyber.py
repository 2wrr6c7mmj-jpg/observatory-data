"""Cyber-Watch（cyber/）の試験。ネットに出ない。毎日変わる公開データとの完全一致は求めない。"""
import contextlib
import copy
import http.client
import io
import json
import math
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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
        for bad in (kev(79), {}, [], {"catalogVersion": "x", "vulnerabilities": []}, kev(100, dateAdded="12/01/2026"), kev(100, dateAdded="2026-99-99"), {**kev(100), "catalogVersion": "2026.12.21"},
                    {"catalogVersion": "x", "vulnerabilities": [None]}):
            with self.assertRaises(U.Broken):
                U.parse_kev(bad, old)


    def test_a_lost_ransomware_column_is_refused(self):
        old = U.parse_kev(kev(10, knownRansomwareCampaignUse="Known"))
        with self.assertRaises(U.Broken):
            U.parse_kev(kev(10), old)


class Attack(unittest.TestCase):
    def test_links_through_campaigns_and_no_descriptions(self):
        a = U.parse_attack(stix(), "20.1")
        self.assertEqual(a["groups"]["G0001"]["tools"], ["S0001"])
        self.assertEqual(a["groups"]["G0002"]["tools"], ["S0002"])   # 作戦を通した分。取り消された線は数えない
        self.assertEqual(a["groups"]["G0001"]["cves"], ["CVE-2024-1234"])
        self.assertEqual(a["groups"]["G0001"]["report_years"], [(2024, 1)])
        self.assertEqual(a["tools"]["S0001"], ["Bad RAT", 1])
        self.assertNotIn("SECRET", json.dumps(a))

    def test_a_version_that_lost_its_contents_is_refused(self):
        old = U.parse_attack(stix(), "20.1")
        no_text, no_camp = stix(), stix()
        for x in no_text["objects"]:
            x.pop("description", None)
        no_camp["objects"] = [x for x in no_camp["objects"] if x["type"] != "campaign"]
        for bad in (no_text, no_camp):
            with self.assertRaises(U.Broken):
                U.parse_attack(bad, "20.2", old)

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
        self.assertIn("attack", U.load("checked.json", source=self.dir))

    def test_an_older_version_is_refused(self):
        U.dump("attack.json", U.parse_attack(stix(), "20.1"), self.dir)
        with self.assertRaises(U.Broken):
            quiet(U.run_attack, lambda _: {"collections": [{"name": "Enterprise ATT&CK", "versions": [{"version": "19.0"}]}]},
                  self.dir)

    def test_every_failure_is_said_in_an_annotation(self):
        for e in (http.client.IncompleteRead(b""), KeyError("type"), U.Broken("x"), TimeoutError()):
            out = io.StringIO()
            with mock.patch.object(U, "run_kev", side_effect=e), contextlib.redirect_stdout(out):
                self.assertEqual(U.main(["kev"]), 1)
            self.assertTrue(out.getvalue().startswith("::error title=cyber-update kev::"))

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
            self.assertTrue(all(isinstance(v, (int, float)) for v in x[7:9]))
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
        self.assertIn("Newcomer", todo["説明"])
        self.assertIn("Unknown Thing", todo["道具の種類"])
        self.assertNotIn(["2027-01-10", "Newcomer"], self.make("2027-02-20")[1]["groups"])

    def test_every_group_is_filed_under_its_country_and_no_two_dots_overlap(self):
        self.edit("profiles.json", lambda p: p["G0032"].update(country="CN"))   # 国の評価が変わった集団は移る
        before = U.load("layout.json", source=self.src)
        g = self.make()[0]
        after = U.load("layout.json", source=self.src)
        self.assertEqual([k for k in before if after[k] != before[k]], ["G0032"])
        ids = {x[0]: x for x in g["g"]}
        for k, p in U.load("profiles.json", source=self.src).items():
            if k in after and p["name"] in ids:
                self.assertEqual(after[k][3], B.galaxy(p["country"]), k)
        dots = [tuple(v[:2]) for v in after.values()]
        near = min(math.dist(a, b) for i, a in enumerate(dots) for b in dots[:i])
        self.assertGreater(near, 11)

    def test_units_and_reasons_say_whose_view_it_is(self):
        g = self.make()[0]
        names = {x[0] for x in g["g"]}
        for u in g["n"]:
            self.assertTrue(u[4] and u[5], u[1])
            self.assertLessEqual(set(u[6]), names)
            self.assertTrue(all(c[2] and c[3].startswith("https://") for c in u[7]))
        src = B.load_all(self.src)
        for change in (dict(by=""), dict(sources=[]), dict(groups=["X-none"]), dict(country="XX")):
            s = copy.deepcopy(src)
            s["units"]["units"][0].update(change)
            self.assertTrue(any("units" in b for b in B.check(s)), change)

    def test_many_new_things_find_free_places(self):
        def add(a):
            for i in range(30):
                a["tools"][f"S99{i:02d}"] = [f"Thing {i}", 1]
                for k in ("G0032", "G0016"):
                    a["groups"][k]["tools"].append(f"S99{i:02d}")
                a["groups"][f"G99{i:02d}"] = {"name": f"New {i}", "aliases": [], "tools": [], "cves": [], "reports": 0, "report_years": []}
        self.edit("attack.json", add)
        self.make()
        dots = [tuple(v[:2]) for v in U.load("layout.json", source=self.src).values()]
        self.assertGreater(min(math.dist(a, b) for i, a in enumerate(dots) for b in dots[:i]), 11)

    def test_named_victims_have_a_source_and_every_detail_finds_its_event(self):
        g = self.make()[0]
        named = [e for x in g["g"] for e in x[9]["e"] if len(e) > 9 and e[9]]
        self.assertGreater(len(named), 3)
        self.assertTrue(all(e[4].startswith("https://") and e[7] and e[10] for e in named))
        rows = {(e[0], e[4]) for v in U.load("events.json", source=self.src).values() for e in v}
        rows |= {(e["date"], e["url"]) for e in U.load("recent.json", source=self.src)["events"]}
        self.assertEqual([d for d in U.load("japan.json", source=self.src)["details"] if (d["date"], d["url"]) not in rows], [])

    def test_events_are_merged_and_details_attach_to_them(self):
        src = B.load_all(self.src)
        row = ["2020", "日本", "企業", "侵入", "https://a.example/", 1, 1]
        gs = sorted(src["attack"]["groups"])[:2]
        i = B.event_id(*row[:5])
        src["events"] = {g: [row] for g in gs}
        src["recent"]["events"] = []
        src["ransom"]["events"] = []
        src["stories"] = {i: {"title": "題", "how": "手口。", "result": "", "names": "某社"}}
        name = src["attack"]["groups"][gs[0]]["name"]
        page = {"key": "k", "group": name, "date": "2020-01", "country": "日本", "target": "企業", "kind": "侵入", "victim": "大社", "title": "大", "how": "", "result": "",
                "steps": [["春", "入る", "文"]], "basis": [["庁", "文"]], "sources": [["a", "https://a.example/"], ["b", "https://b.example/"]]}
        src["deep"] = {"events": [], "groups": []}
        out = B.stories(src)
        self.assertEqual([(e[0], len(e[7]), e[8], e[9]) for e in out["e"]], [(i, 2, "某社", "題")])
        src["deep"]["events"] = [{**page, "event": i}, {**page, "key": "new"}]
        out = B.stories(src)
        self.assertEqual({e[0] for e in out["e"]}, {i, "d-new"})
        self.assertEqual([e[9] for e in out["e"]], ["大", "大"])
        self.assertEqual({e[1] for e in out["e"]}, {"2020-01"})   # 詳しい頁に書いた時期・標的・種類が画面に出る
        bad = lambda: [b for b in B.check(src) if b.startswith("deep")]
        self.assertEqual(bad(), [])
        src["deep"]["events"][0]["nums"] = [["最大3,500万ドル", "損害"]]
        self.assertEqual(len(bad()), 1)
        src["deep"]["events"][0]["nums"] = []
        src["deep"]["events"][0]["event"] = "zzz"
        src["deep"]["events"][1]["sources"] = []
        self.assertEqual(len(bad()), 2)

    def test_ransom_keeps_the_claim_apart_from_what_the_victim_admits(self):
        src = B.load_all(self.src)
        B.drop_retired(src)
        row = {"key": "k", "date": "2025-01", "victim": "某社", "target": "製造", "title": "題", "how": "", "entry": "境目の機器", "result": "止まった。", "actor": "甲", "claim": "甲が盗んだと主張した。",
               "confirmed": "会社は流出を認めていない。", "paid": "", "after": [], "gaps": [], "sources": [["a", "https://a.example/"], ["b", "https://b.example/"]], "url": "https://a.example/", "by": "某社の公表", "added": "2026-12-25"}
        src["ransom"] = {"stats": None, "events": [row]}
        i, bad = B.ransom_id(row), lambda: [b for b in B.check(src) if b.startswith("ransom")]
        out = B.stories(src)
        e = next(e for e in out["e"] if e[0] == i)
        self.assertEqual((e[7], e[14], e[15]), ([], "hole", {"a": "甲", "c": row["claim"], "f": row["confirmed"]}))
        self.assertNotIn(row["claim"], e[11])
        self.assertEqual(list(out["d"][i]), ["sources"])
        self.assertEqual(bad(), [])
        for k, v in (("confirmed", ""), ("entry", "うわさ"), ("sources", []), ("title", "甲の攻撃"), ("result", "")):
            src["ransom"]["events"] = [{**row, k: v}]
            self.assertEqual(len(bad()), 1, k)

    def test_entries_and_organisations_say_what_they_point_at(self):
        src = B.load_all(self.src)
        B.drop_retired(src)
        self.assertEqual([b for b in B.check(src) if b.startswith(("entries", "org"))], [])
        src["entries"] = {**src["entries"], "zzz": "mail"}
        src["org"]["tree"][0]["orgs"][0]["groups"] = [["G0001", "", "https://a.example/"]]
        self.assertEqual(len([b for b in B.check(src) if b.startswith(("entries", "org"))]), 2)

    def test_retired_group_takes_its_detailed_pages_with_it(self):
        src = B.load_all(self.src)
        row = ["2020", "日本", "企業", "侵入", "https://a.example/", 1, 1]
        src["events"], src["recent"] = {"G9996": [row]}, {**src["recent"], "events": [], "official": []}
        src["deep"] = {"events": [{"key": "k", "event": B.event_id(*row[:5])}], "groups": []}
        self.assertIn("G9996", B.drop_retired(src))
        self.assertEqual(src["deep"]["events"], [])

    def test_every_written_story_finds_its_event(self):
        src = B.load_all(self.src)
        have = {B.event_id(*r[:5]) for rows in src["events"].values() for r in rows}
        have |= {B.event_id(*(r[k] for k in ("date", "country", "target", "kind", "url"))) for r in src["recent"]["events"]}
        self.assertEqual(set(src["stories"]) - have, set())

    def test_retired_group_does_not_stop_the_build(self):
        at, ex = (U.load(n, source=self.src) for n in ("attack.json", "extra.json"))
        gid = next(r["group"] for r in U.load("recent.json", source=self.src)["events"] if r["group"] in at["groups"])
        tid = next(t for g in ex["groups"].values() for t in g["tools"] if t in at["tools"])

        def drop(a):
            a["groups"].pop(gid)
            a["tools"].pop(tid)
            for g in a["groups"].values():
                g["tools"] = [t for t in g["tools"] if t != tid]
        self.edit("attack.json", drop)
        said = self.make()[3]["ATT&CK の番号（取り下げ）"]
        self.assertIn(gid, said)
        self.assertIn(tid, said)

    def test_mistakes_in_the_hand_written_tables_are_named(self):
        src = B.load_all(self.src)
        B.drop_retired(src)
        self.assertEqual(B.check(src), [])
        for change, word in ((dict(url="http://a.b/"), "出典"), (dict(by=""), "出典"), (dict(group="X-none"), "番号"),
                             (dict(date="2026/04"), "時期"), (dict(country="日本", japan=0), "日本")):
            s = copy.deepcopy(src)
            s["recent"]["events"][0].update(change)
            self.assertTrue(any(word in b for b in B.check(s)), change)


class BuildAfterAnUpdate(Build):
    """新しい集団・道具・作戦が載り、使っていた集団が取り下げられた後の表でも、上の試験が全部通る（止まると他の収集も止まる）。"""
    def setUp(self):
        super().setUp()

        def change(a):
            gid = next(r["group"] for r in U.load("recent.json", source=self.src)["events"] if r["group"] in a["groups"])
            a["groups"].pop(gid)
            for c in a["campaigns"].values():
                c["groups"] = [g for g in c["groups"] if g != gid]
            a["groups"]["G9998"] = {"name": "Another", "aliases": [], "tools": ["S9998"], "cves": ["CVE-2026-99999"], "reports": 0,
                                    "report_years": []}
            a["tools"]["S9998"] = ["Another Thing", 1]
            a["campaigns"]["C9998"] = {"name": "Camp", "first": "2026-01", "last": "2026-02", "groups": ["G9998"]}
        self.edit("attack.json", change)
        self.make("2027-01-01")


if __name__ == "__main__":
    unittest.main()
