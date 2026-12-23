import datetime as dt
import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from estimates import history, judge, v2

D = dt.date.fromisoformat
NOW = "2026-12-09T00:00:00Z"  # registration time for score_all; never the clock (the tests must not age)
FIX = Path(__file__).parent / "fixtures" / "estimates" / "items"
STRAITS = {"tsushima", "miyako", "yonaguni_iriomote", "yonaguni_taiwan", "osumi", "soya"}
SITES = {"ZJG", "SYL"}
URL = "https://www.mod.go.jp/js/pdf/{}.pdf"


def item(**kw):
    base = {"id": "2026-12-09-ru339-return", "created": "2026-12-09T09:30:00+09:00", "trigger": ["2026/p20261207_01"],
            "nation": "RU", "hulls": ["339"], "title": "t", "estimate": "e",
            "basis": [{"text": "b", "url": "https://www.mod.go.jp/js/pdf/2026/p20261207_01.pdf"}], "confidence": "中",
            "check": {"type": "transit", "hulls": ["339"], "match": "any", "straits": ["yonaguni_iriomote", "miyako"],
                      "toward": "東シナ海", "from": "2026-12-20", "to": "2027-02-28"}}
    base.update(kw)
    return base


def chk(**kw):
    c = dict(item()["check"])
    c.update(kw)
    return c


def passage(sid, date, strait, frm, to, hulls, nation="RU", rel=None, **kw):
    rel = rel or f"2026/p{date.replace('-', '')}_0{sid % 10}"
    kw.setdefault("pub_date", date)
    kw.setdefault("units", " / ".join(f"艦({h})" for h in hulls.split()))
    return dict(sighting_id=sid, release_id=rel, nation=nation, date=date, strait=strait, strait_jp=strait,
                waters_from=frm, waters_to=to, hulls=hulls, activity=None, url=URL.format(rel), has_aor=0, has_cv=0,
                has_agi=0, **kw)


def scene(utc, n, site="ZJG"):
    return dict(acquired_utc=utc, date=judge.scene_date(utc), warship_median=n, p10=n - 2, p90=n + 2,
                mask_version=f"{site}-land-v2", est2_version="est-2.1", file=f"https://example.org/{site}.csv")


class Validate(unittest.TestCase):
    def errs(self, it, name="2026-12-09-ru339-return"):
        return judge.validate(it, STRAITS, SITES, name)

    def test_a_good_item_has_no_error(self):
        self.assertEqual(self.errs(item()), [])

    def test_fixtures_are_valid_against_the_real_straits_and_sites(self):
        files = sorted(FIX.glob("*.json"))
        self.assertGreaterEqual(len(files), 2)
        for p in files:
            self.assertEqual(judge.validate(json.loads(p.read_text(encoding="utf-8")), judge.strait_keys(),
                                            set(judge.site_keys()), p.stem), [], p.name)

    def test_missing_and_unknown_fields(self):
        it = item()
        del it["basis"], it["confidence"]
        it["extra"] = 1
        e = self.errs(it)
        self.assertIn("missing basis", e)
        self.assertIn("missing confidence", e)
        self.assertIn("unknown field extra", e)

    def test_id_must_be_the_file_name_and_created_jst(self):
        e = self.errs(item(created="2026-12-09T00:30:00Z"), "other-name")
        self.assertTrue(any("file name" in x for x in e))
        self.assertTrue(any("+09:00" in x for x in e))

    def test_unknown_strait_basin_and_reversed_period(self):
        e = self.errs(item(check=chk(straits=["kanmon"], toward="黄海", **{"from": "2027-03-01"})))
        self.assertTrue(any("unknown strait 'kanmon'" in x for x in e))
        self.assertTrue(any("toward" in x for x in e))
        self.assertTrue(any("is after to" in x for x in e))

    def test_sat_count_needs_known_sites_and_a_known_op(self):
        c = {"type": "sat_count", "sites": ["ZJG", "XXX"], "op": "change>=", "value": 2, "from": "2026-12-10", "to": "2026-12-20"}
        e = self.errs(item(check=c))
        self.assertTrue(any("unknown site 'XXX'" in x for x in e))
        c.update(sites=["ZJG"], baseline_days=200)
        self.assertTrue(any("baseline_days" in x for x in self.errs(item(check=c))))
        c.update(baseline_days=30, op="==")
        self.assertTrue(any("op" in x for x in self.errs(item(check=c))))

    def test_the_period_starts_on_or_after_the_day_it_was_written(self):
        # 審査 #237-1: an estimate cannot be scored on a period before it was written
        e = self.errs(item(check=chk(**{"from": "2026-12-08"})))
        self.assertTrue(any("created" in x for x in e))
        self.assertEqual(self.errs(item(check=chk(**{"from": "2026-12-09"}))), [])

    def test_toward_is_required_for_transits(self):
        c = chk()
        del c["toward"]
        self.assertTrue(any("toward" in x for x in self.errs(item(check=c))))

    def test_bad_basis_url_and_confidence(self):
        e = self.errs(item(basis=[{"text": "x", "url": "mod.go.jp"}], confidence="大"))
        self.assertTrue(any(x.startswith("basis") for x in e))
        self.assertTrue(any(x.startswith("confidence") for x in e))


V2FIX = Path(__file__).parent / "fixtures" / "estimates" / "v2" / "2026-12-16-ru339-v2.json"


def v2item(**kw):
    """The schema 2 fixture (three courses of action: a likely with a transit check, b dangerous without a check,
    c other with a no_transit check), with fields replaced by kw."""
    base = json.loads(V2FIX.read_text(encoding="utf-8"))
    base.update(kw)
    return base


def coas(*changes):
    """The fixture's coas with one dict of changes per course of action (None: leave it out)."""
    out = []
    for c, ch in zip(v2item()["coas"], changes + ({},) * 3):
        if ch is not None:
            out.append({k: v for k, v in dict(c, **ch).items() if v is not ...})
    return out


class V2Validate(unittest.TestCase):
    def errs(self, it, name=None):
        return judge.validate(it, STRAITS, SITES, name)

    def test_the_fixture_is_valid(self):
        self.assertEqual(self.errs(v2item(), "2026-12-16-ru339-v2"), [])
        self.assertEqual(judge.validate(v2item(), judge.strait_keys(), set(judge.site_keys()), V2FIX.stem), [])
        self.assertTrue(v2.is_v2(v2item()))
        self.assertFalse(v2.is_v2(item()))

    def test_missing_and_unknown_fields(self):
        it = v2item(estimate="e")
        del it["situation"], it["indicators"]
        e = " ".join(self.errs(it))
        for word in ("missing situation", "missing indicators", "unknown field estimate"):
            self.assertIn(word, e)
        self.assertTrue(self.errs(v2item(schema=3)))
        self.assertIn("unknown field x", " ".join(self.errs(v2item(coas=coas({"x": 1})))))
        self.assertIn("is not the file name", " ".join(self.errs(v2item(), "other-name")))

    def test_roles(self):
        self.assertTrue(self.errs(v2item(coas=coas({}, {"role": "likely", "check": chk()}))))     # two likely, no dangerous
        self.assertTrue(self.errs(v2item(coas=coas({}, {"role": "other"}))))                      # no dangerous
        self.assertTrue(self.errs(v2item(coas=coas({"p": 0.05}))))                                # likely is not the largest
        self.assertTrue(self.errs(v2item(coas=coas({"check": ...}))))                             # likely needs a check
        self.assertTrue(self.errs(v2item(coas=coas({}, None, None))))                             # one course of action
        self.assertTrue(self.errs(v2item(coas=coas({}, {"key": "a"}))))                           # the same key twice
        self.assertEqual(self.errs(v2item(coas=coas({}, {"p": 0.89}))), [])                       # a tie is allowed

    def test_p_must_be_a_float_in_range(self):
        for bad in (1, 0, True, "0.6", 0.995, 0.001, None):
            self.assertTrue(self.errs(v2item(coas=coas({}, {"p": bad}))), bad)
        self.assertEqual(self.errs(v2item(coas=coas({"p": 0.99}, {"p": 0.01}))), [])

    def test_basis_needs_a_rating(self):
        b = v2item()["basis"]
        self.assertTrue(self.errs(v2item(basis=[{k: v for k, v in b[0].items() if k != "rating"}])))
        for bad in ("G2", "A7", "a2", "A", 2):
            self.assertTrue(self.errs(v2item(basis=[dict(b[0], rating=bad)])), bad)

    def test_indicators(self):
        ind = v2item()["indicators"]
        self.assertTrue(self.errs(v2item(indicators=ind[:1])))
        self.assertTrue(self.errs(v2item(indicators=[dict(ind[0], coa="z"), ind[1]])))
        self.assertTrue(self.errs(v2item(indicators=[{"observe": "o"}, ind[1]])))
        self.assertEqual(self.errs(v2item(indicators=ind[:2])), [])

    def test_data_cutoff_not_after_created(self):
        self.assertTrue(self.errs(v2item(data_cutoff="2026-12-17")))
        self.assertTrue(self.errs(v2item(data_cutoff="12/15")))
        self.assertEqual(self.errs(v2item(data_cutoff="2026-12-16")), [])

    def test_each_check_is_validated_and_looks_forward(self):
        self.assertIn("unknown strait", " ".join(self.errs(v2item(coas=coas({"check": chk(straits=["nowhere"])})))))
        early = dict(v2item()["coas"][2]["check"], **{"from": "2026-12-15"})
        self.assertIn("before the created date", " ".join(self.errs(v2item(coas=coas({}, {}, {"check": early})))))

    def test_old_shape_is_refused_from_the_cutover(self):
        self.assertEqual(v2.V2_FROM, "2026-12-17")
        late = item(id="2026-12-17-x", created="2026-12-17T00:10:00+09:00", check=chk(**{"from": "2026-12-20"}))
        self.assertIn("use schema 2", " ".join(self.errs(late)))
        self.assertEqual(self.errs(item(id="2026-12-16-x", created="2026-12-16T23:50:00+09:00")), [])

    def test_word_bands(self):
        for p, w in ((0.01, "ほぼあり得ない"), (0.05, "可能性は非常に低い"), (0.449, "可能性は低い"), (0.45, "五分五分"),
                     (0.55, "可能性が高い"), (0.8, "可能性が非常に高い"), (0.95, "ほぼ確実"), (0.99, "ほぼ確実")):
            self.assertEqual(v2.word(p)["word"], w, p)
        self.assertEqual(v2.word(0.89), {"word": "可能性が非常に高い", "lo": 0.8, "hi": 0.95})


V2NOW = "2026-12-16T01:00:00Z"   # registered on 12-16 JST: the checks start on 12-18


def v2data(*rows, last="2027-01-15"):
    return {"passages": list(rows), "sat": {}, "round_trips": [], "sightings": [], "jso_last_release": last}


def north(date="2026-12-20"):
    return passage(5, date, "tsushima", "東シナ海", "日本海", "339")


class V2Score(unittest.TestCase):
    def score(self, items=None, data=None, today="2027-01-15", ledger=None, now=V2NOW):
        return judge.score_all(items or [v2item()], data or v2data(north()), D(today), ledger, now)

    def test_each_coa_is_judged_on_its_own(self):
        scored, ledger, failed = self.score()
        self.assertEqual(failed, [])
        row = scored[0]
        got = {c["key"]: c["result"] and c["result"]["status"] for c in row["coas"]}
        self.assertEqual(got, {"a": "hit", "b": None, "c": "miss"})
        self.assertEqual(row["result"]["status"], "hit")                    # the item's result is the likely one's
        self.assertEqual((row["coas"][0]["word"], row["coas"][0]["band"]), ("可能性が非常に高い", [0.8, 0.95]))
        self.assertEqual(row["coas"][1]["word"], "可能性は非常に低い")
        self.assertEqual(row["coas"][0]["result"]["evidence"][0]["strait"], "tsushima")

    def test_a_transit_coa_with_no_release_by_the_due_date_is_a_miss(self):
        # a course of action says a release will come: none by the period's end + the grace days is a miss (the first
        # shape waits, see Transit.test_absence_alone_never_misses), and the opposite no_transit course is a hit
        scored, _, _ = self.score(data=v2data(last="2027-01-12"), today="2027-01-12")
        got = {c["key"]: c["result"] and c["result"]["status"] for c in scored[0]["coas"]}
        self.assertEqual(got, {"a": "miss", "b": None, "c": "hit"})
        self.assertIn("公表なし", scored[0]["coas"][0]["result"]["reason"])

    def test_a_transit_coa_waits_until_the_releases_reach_the_due_date(self):
        scored, _, _ = self.score(data=v2data(last="2027-01-05"), today="2027-01-12")
        self.assertEqual(scored[0]["coas"][0]["result"]["status"], "open")

    def test_a_coa_without_a_check_has_no_result(self):
        scored, ledger, _ = self.score(data=v2data(), today="2026-12-20")
        self.assertEqual([c["result"] and c["result"]["status"] for c in scored[0]["coas"]], ["open", None, "open"])
        self.assertEqual(sorted(ledger), ["2026-12-16-ru339-v2", "2026-12-16-ru339-v2#a", "2026-12-16-ru339-v2#c"])
        self.assertNotIn("result", ledger["2026-12-16-ru339-v2"])

    def test_settled_coas_stay_in_the_ledger(self):
        _, ledger, _ = self.score()
        a = ledger["2026-12-16-ru339-v2#a"]
        self.assertEqual((a["registered_utc"], a["result"]["status"]), (V2NOW, "hit"))
        self.assertEqual(ledger["2026-12-16-ru339-v2#c"]["result"]["status"], "miss")
        again, ledger2, _ = self.score(data=v2data(), today="2027-01-16", ledger=ledger)   # the release was withdrawn
        self.assertEqual([c["result"] and c["result"]["status"] for c in again[0]["coas"]], ["hit", None, "miss"])
        self.assertEqual(ledger2["2026-12-16-ru339-v2#a"]["result"]["settled_utc"], a["result"]["settled_utc"])
        self.assertEqual(judge.ledger_errors(json.dumps({"entries": ledger}), json.dumps({"entries": ledger2})), [])

    def test_a_changed_item_keeps_its_results_and_is_flagged(self):
        _, ledger, _ = self.score()
        changed = v2item(coas=coas({"p": 0.99}))
        again, _, _ = self.score(items=[changed], ledger=ledger)
        r = again[0]["coas"][0]["result"]
        self.assertEqual((r["status"], r.get("item_changed")), ("hit", True))

    def test_legacy_fields_for_the_old_screen(self):
        row = self.score()[0][0]
        self.assertTrue(row["estimate"].startswith("年内に対馬海峡を北上し日本海へ戻る。南西諸島を北上して"))
        self.assertEqual(row["check"], v2item()["coas"][0]["check"])
        self.assertEqual(row["activity_summary"], v2item()["situation"])
        for k in ("registered_utc", "last_info_date", "long_deployment", "auto", "title", "confidence", "situation"):
            self.assertIn(k, row)
        self.assertEqual(v2.legacy(v2item(coas=coas({"label": "戻る。"})))["estimate"][:4], "戻る。南")

    def test_superseded_v2(self):
        b = v2item(id="2026-12-20-ru339-v2b", created="2026-12-20T09:00:00+09:00", data_cutoff="2026-12-19",
                   supersedes="2026-12-16-ru339-v2",
                   coas=coas({"check": dict(v2item()["coas"][0]["check"], **{"from": "2026-12-22"})}, {},
                             {"check": dict(v2item()["coas"][2]["check"], **{"from": "2026-12-22"})}))
        self.assertEqual(judge.validate(b, STRAITS, SITES), [])
        scored, _, failed = self.score(items=[v2item(), b])
        self.assertEqual(failed, [])
        old = next(r for r in scored if r["id"] == "2026-12-16-ru339-v2")
        self.assertEqual((old["result"]["status"], old["result"]["judged"], old["result"]["superseded_by"]),
                         ("superseded", "hit", "2026-12-20-ru339-v2b"))
        self.assertEqual([c["result"] and (c["result"]["status"], c["result"]["judged"]) for c in old["coas"]],
                         [("superseded", "hit"), None, ("superseded", "miss")])

    def test_one_item_replaces_several(self):
        # the estimates of one group are joined into one: supersedes takes a list of ids
        a, b = item(), item(id="2026-12-09-ru339-other")
        new = v2item(supersedes=[a["id"], b["id"]])
        self.assertEqual(judge.validate(new, STRAITS, SITES), [])
        scored, _, failed = self.score(items=[a, b, new])
        self.assertEqual(failed, [])
        got = {r["id"]: (r["result"]["status"], r["result"].get("superseded_by")) for r in scored if r["id"] != new["id"]}
        self.assertEqual(got, {a["id"]: ("superseded", new["id"]), b["id"]: ("superseded", new["id"])})
        for bad in ([], [a["id"], a["id"]], [new["id"]], ["x"], [a["id"], 3]):
            self.assertTrue(any("supersedes" in e for e in judge.validate(v2item(supersedes=bad), STRAITS, SITES)), bad)

    def test_a_passage_before_the_period_is_left_out_of_the_score(self):
        # registered 12-16, the period starts 12-18: a passage on 12-17 happened before the period, so neither the
        # transit course nor its opposite is scored (the first shape calls it a miss on timing)
        scored, _, _ = self.score(data=v2data(north("2026-12-17")))
        got = {c["key"]: c["result"] and c["result"]["status"] for c in scored[0]["coas"]}
        self.assertEqual(got, {"a": "void", "b": None, "c": "void"})
        self.assertEqual(judge.summary(scored)["v2"]["brier"], {"n": 0, "mean": None})

    def test_a_v2_item_replaces_an_old_one(self):
        new = v2item(supersedes="2026-12-09-ru339-return")
        scored, _, _ = self.score(items=[item(), new])
        self.assertEqual(next(r for r in scored if r["id"] == "2026-12-09-ru339-return")["result"]["status"], "superseded")

    def test_one_failing_coa_does_not_stop_the_others(self):
        bad = v2item(id="2026-12-16-bad")
        bad["coas"][0]["check"] = dict(bad["coas"][0]["check"], hulls=None)
        scored, _, failed = self.score(items=[v2item(), bad])
        self.assertEqual([r["id"] for r in scored], ["2026-12-16-ru339-v2"])
        self.assertEqual([f["id"] for f in failed], ["2026-12-16-bad"])


FINDING = {"headline": "339 が 1 年で 3 回、東シナ海へ出た", "changed": "去年は 1 回だった。", "how": "補給艦を伴わず 14 日で戻った。",
           "means": "短い展開を重ねる型が続いている。"}


def finding_item(**kw):
    """The schema 2 fixture as written from v2.FINDING_FROM on: with a finding and only courses of action that would show."""
    base = v2item(id="2026-12-23-ru339", created="2026-12-23T11:00:00+09:00", finding=dict(FINDING),
                  coas=[{"key": "a", "role": "likely", "label": "339 が対馬海峡を南下する公表が出る", "p": 0.3, "reasoning": "r",
                         "check": chk(straits=["tsushima"], **{"from": "2026-12-25"})},
                        {"key": "b", "role": "dangerous", "label": "339 が尖閣諸島の接続水域へ再び入る", "p": 0.1, "reasoning": "r"}])
    base["indicators"] = [dict(x, coa="a") for x in base["indicators"][:2]]
    base.update(kw)
    return base


class Finding(unittest.TestCase):
    """Written from what was learned (the owner, 2026-12-23): 「〜日まで出てこない」 is no analysis."""
    def errs(self, it):
        return judge.validate(it, STRAITS, SITES, it["id"])

    def test_a_good_item_and_the_cutover(self):
        self.assertEqual(self.errs(finding_item()), [])
        it = finding_item()
        del it["finding"]
        self.assertIn("finding", " ".join(self.errs(it)))
        self.assertEqual(self.errs(v2item()), [])   # written before the cutover: as it was

    def test_every_part_is_text(self):
        for k in FINDING:
            self.assertIn("finding", " ".join(self.errs(finding_item(finding={x: v for x, v in FINDING.items() if x != k}))), k)
        self.assertIn("finding", " ".join(self.errs(finding_item(finding=dict(FINDING, x="y")))))
        self.assertIn("finding", " ".join(self.errs(finding_item(finding="text"))))

    def test_an_absence_is_no_headline_and_no_course_of_action(self):
        for bad in ("1/31 まで、339 が太平洋へ出る公表が出ない", "339 は 1 月 10 日までは戻らない", "3 隻の戻りの公表なし",
                    "1/31 まで出てこない。", "339 は出ていません"):
            self.assertIn("headline", " ".join(self.errs(finding_item(finding=dict(FINDING, headline=bad)))), bad)
            c = finding_item()["coas"]
            self.assertIn("label", " ".join(self.errs(finding_item(coas=[dict(c[0], label=bad), c[1]]))), bad)
        c = finding_item()["coas"]
        self.assertIn("no_transit", " ".join(self.errs(finding_item(coas=[dict(c[0], check=dict(c[0]["check"], type="no_transit")), c[1]]))))

    def test_a_course_that_did_not_happen_scores_by_its_p(self):
        rows, _, _ = judge.score_all([finding_item()], v2data(last="2027-03-20"), D("2027-03-21"), now="2026-12-23T03:00:00Z")
        self.assertEqual(rows[0]["coas"][0]["result"]["status"], "miss")
        self.assertEqual(rows[0]["finding"], FINDING)
        self.assertAlmostEqual(judge.summary(rows)["v2"]["brier"]["mean"], 0.09)


def weekly(**kw):
    base = {"id": "2026-12-23", "created": "2026-12-23T11:00:00+09:00", "data_cutoff": "2026-12-22", "headline": "ロシア艦の通過が過去最多",
            "points": [{"nation": "RU", "text": "t", "basis": [{"text": "b", "url": URL.format("2026/p20261216_01"), "rating": "A2"}]}],
            "watch": [{"observe": "o", "means": "m"}]}
    base.update(kw)
    return base


class Weekly(unittest.TestCase):
    def test_validate(self):
        self.assertEqual(v2.weekly_errors(weekly(), "2026-12-23"), [])
        for bad in ({"id": "2026-12-24"}, {"points": []}, {"points": [{"nation": "JP", "text": "t", "basis": []}]}, {"watch": []}, {"x": 1},
                    {"headline": "1/31 まで動きなし"}, {"data_cutoff": "2026-12-24"}, {"created": "2026-12-23"}):
            self.assertTrue(v2.weekly_errors(weekly(**bad), "2026-12-23"), bad)

    def test_the_newest_valid_one_is_published(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(v2.load_weekly(Path(d) / "none"), (None, []))
            for n, w in (("2026-12-16", weekly(id="2026-12-16")), ("2026-12-23", weekly()), ("2026-12-30", weekly(id="x"))):
                (Path(d) / f"{n}.json").write_text(json.dumps(w), encoding="utf-8")
            got, bad = v2.load_weekly(Path(d))
        self.assertEqual(got["id"], "2026-12-23")
        self.assertEqual([b["file"] for b in bad], ["2026-12-30.json"])

    def test_the_repository_ones_are_valid(self):
        self.assertEqual(v2.load_weekly()[1], [])


class V2Summary(unittest.TestCase):
    def rows(self, **kw):
        return V2Score().score(**kw)[0]

    def test_brier_and_bands(self):
        s = judge.summary(self.rows())["v2"]
        self.assertEqual(s["items"], {"open": 0, "settled": 1, "superseded": 0})
        self.assertEqual((s["coas"], s["brier"]), (3, {"n": 2, "mean": 0.0121}))
        self.assertEqual(s["by_role"]["likely"], {"n": 1, "mean": 0.0121})
        self.assertEqual(s["by_role"]["dangerous"], {"n": 0, "mean": None})
        self.assertEqual(s["by_nation"]["RU"]["n"], 2)
        bands = {b["word"]: b for b in s["bands"]}
        self.assertEqual(len(bands), 7)
        self.assertEqual({k: bands["可能性が非常に高い"][k] for k in ("lo", "hi", "n", "happened", "rate")},
                         {"lo": 0.8, "hi": 0.95, "n": 1, "happened": 1, "rate": 1.0})
        self.assertEqual((bands["可能性は非常に低い"]["n"], bands["可能性は非常に低い"]["happened"]), (1, 0))
        self.assertEqual(bands["五分五分"]["rate"], None)

    def test_a_likely_coa_that_did_not_happen_scores_high(self):
        # no release by the due date: a (transit, p 0.89) misses and c (no_transit, p 0.11) hits
        s = judge.summary(self.rows(data=v2data()))["v2"]
        self.assertEqual(s["brier"], {"n": 2, "mean": 0.7921})
        self.assertEqual(s["by_role"]["likely"], {"n": 1, "mean": 0.7921})
        self.assertEqual(s["by_role"]["other"], {"n": 1, "mean": 0.7921})
        bands = {b["word"]: b for b in s["bands"]}
        self.assertEqual((bands["可能性が非常に高い"]["n"], bands["可能性が非常に高い"]["happened"]), (1, 0))

    def test_superseded_void_and_open_are_left_out(self):
        s = judge.summary(self.rows(data=v2data(), today="2026-12-20"))["v2"]
        self.assertEqual((s["items"]["open"], s["brier"]), (1, {"n": 0, "mean": None}))
        b = v2item(id="2026-12-20-ru339-v2b", created="2026-12-20T09:00:00+09:00", supersedes="2026-12-16-ru339-v2")
        s = judge.summary(self.rows(items=[v2item(), b], data=v2data(north("2026-12-19"))))["v2"]
        # the first is superseded; the second was registered with it (12-16) and scores on its own
        self.assertEqual(s["items"]["superseded"], 1)
        self.assertEqual(s["brier"]["n"], 2)

    def test_old_keys_count_only_old_items(self):
        s = judge.summary(self.rows(items=[item(), v2item()]))
        self.assertEqual(sum(s["all"][k] for k in judge.STATUSES), 1)
        self.assertEqual(s["v2"]["items"]["settled"], 1)

    def test_without_v2_items_the_old_output_is_the_same(self):
        data = v2data(north(), passage(2, "2027-01-05", "miyako", "太平洋", "東シナ海", "339"))
        alone, l1, _ = judge.score_all([item()], dict(data), D("2027-03-20"), now=NOW)
        both, l2, _ = judge.score_all([item(), v2item()], dict(data), D("2027-03-20"), now=NOW)
        self.assertEqual(alone[0], next(r for r in both if r["id"] == alone[0]["id"]))
        self.assertEqual(l1["2026-12-09-ru339-return"], l2["2026-12-09-ru339-return"])
        a, b = judge.summary(alone), judge.summary(both)
        self.assertEqual({k: a[k] for k in a if k != "v2"}, {k: b[k] for k in b if k != "v2"})
        self.assertEqual(a["v2"]["brier"], {"n": 0, "mean": None})


class LoadItems(unittest.TestCase):
    def test_a_broken_item_is_skipped_and_the_rest_are_kept(self):
        with tempfile.TemporaryDirectory() as d:
            for p in FIX.glob("*.json"):
                shutil.copy(p, d)
            Path(d, "2026-12-10-broken.json").write_text("{not json", encoding="utf-8")
            Path(d, "2026-12-10-bad-check.json").write_text(json.dumps(item(id="2026-12-10-bad-check",
                                                                            check=chk(straits=["nowhere"]))), encoding="utf-8")
            Path(d, "2026-12-10-orphan.json").write_text(json.dumps(item(id="2026-12-10-orphan",
                                                                         supersedes="2026-01-01-none")), encoding="utf-8")
            good, bad = judge.load_items(Path(d), judge.strait_keys(), set(judge.site_keys()))
        self.assertEqual(sorted(i["id"] for i in good), ["2026-12-09-ru339-return", "2026-12-09-zjg-count"])
        self.assertEqual(sorted(b["file"] for b in bad),
                         ["2026-12-10-bad-check.json", "2026-12-10-broken.json", "2026-12-10-orphan.json"])


class Transit(unittest.TestCase):
    TRIG = passage(1, "2026-12-04", "yonaguni_iriomote", "東シナ海", "太平洋", "339", rel="2026/p20261207_01")

    def judge(self, rows, today, last="2027-12-31", **kw):
        return judge.judge(item(**kw), {"passages": [self.TRIG] + rows, "jso_last_release": last}, D(today))

    def test_hit_in_the_period(self):
        r = self.judge([passage(2, "2027-01-20", "miyako", "太平洋", "東シナ海", "339 343")], "2027-01-25")
        self.assertEqual(r["status"], "hit")
        self.assertEqual(r["evidence"][0]["url"], URL.format("2026/p20270120_02"))

    def test_absence_alone_never_misses(self):
        # 所有者の決定: a return need not be published; no passage by the due date leaves the estimate open
        self.assertEqual(judge.GRACE_DAYS, 10)  # 審査 #237-6: about 5% of releases since 2020 came 4+ days late
        r = self.judge([], "2027-03-20")
        self.assertEqual((r["status"], r["due"]), ("open", "2027-03-10"))

    def test_a_return_after_the_period_is_a_miss(self):
        r = self.judge([passage(2, "2027-03-05", "miyako", "太平洋", "東シナ海", "339")], "2027-03-06")
        self.assertEqual(r["status"], "miss")
        self.assertIn("期限の後", r["reason"])

    def test_a_return_by_another_way_is_a_miss(self):
        r = self.judge([passage(2, "2027-01-10", "osumi", "太平洋", "東シナ海", "339")], "2027-01-11")
        self.assertEqual(r["status"], "miss")
        self.assertIn("別の経路", r["reason"])

    def test_a_return_known_only_from_the_next_departure_is_void(self):
        # 339 left from the home side again on 03-01: it came back unreported before
        rows = [passage(0, "2026-12-02", "tsushima", "日本海", "東シナ海", "339"),
                passage(2, "2027-03-01", "tsushima", "日本海", "東シナ海", "339")]
        r = self.judge(rows, "2027-03-02")
        self.assertEqual(r["status"], "void")
        self.assertIn("帰路の公表なし", r["reason"])
        self.assertEqual(r["evidence"][0]["method"], "inferred-by-next-out")

    def test_a_reported_return_is_void(self):
        rep = {"text": "帰港の発表", "url": "https://example.org/r", "kind": "return", "date": "2027-02-10", "place": "ウラジオストク"}
        r = judge.score_all([item(news=[dict(rep, title="帰港")])], self.data_for([]), D("2027-02-11"), now=NOW)[0][0]["result"]
        self.assertEqual(r["status"], "void")
        self.assertIn("報告", r["reason"])

    def test_far_deployment_after_the_period_is_a_miss_and_unlocated_is_void(self):
        seen = {"text": "寄港", "url": "https://example.org/s", "kind": "sighting", "date": "2027-03-08", "place": "ダナン"}
        r = judge.score_all([item(news=[dict(seen, title="寄港")])], self.data_for([]), D("2027-03-11"), now=NOW)[0][0]["result"]
        self.assertEqual(r["status"], "miss")
        self.assertIn("日本の外", r["reason"])
        # no report at all: 所在不明 after the limit (at least 120 days without a report) -> void
        r = judge.score_all([item()], self.data_for([]), D("2027-04-10"), now=NOW)[0][0]["result"]
        self.assertEqual(r["status"], "void")
        self.assertIn("所在不明", r["reason"])

    def data_for(self, rows):
        return {"passages": [self.TRIG, passage(0, "2026-12-02", "tsushima", "日本海", "東シナ海", "339")] + rows,
                "sat": {}, "round_trips": [], "sightings": [], "jso_last_release": "2027-12-31"}

    def test_a_period_before_the_estimate_reached_main_is_void(self):
        # 審査 #237 再: the scores start when a run first saw the estimate, not at the created time
        ledger = {"2026-12-09-ru339-return": {"registered_utc": "2026-12-25T00:00:00Z", "item_sha": "x"}}
        r = judge.score_all([item()], self.data_for([]), D("2026-12-26"), ledger)[0][0]
        self.assertEqual(r["result"]["status"], "void")
        self.assertEqual(r["registered_utc"], "2026-12-25T00:00:00Z")
        self.assertIn("登録された日", r["result"]["reason"])
        self.assertNotIn("main", r["result"]["reason"])   # the reason is shown on the site: no word of how it is run
        ledger["2026-12-09-ru339-return"]["registered_utc"] = "2026-12-12T00:00:00Z"
        old = passage(2, "2026-12-21", "miyako", "太平洋", "東シナ海", "339", pub_date="2026-12-11")
        r = judge.score_all([item()], self.data_for([old]), D("2026-12-26"), ledger)[0][0]["result"]
        self.assertEqual(r["status"], "open")   # published before it was registered

    def test_part_of_the_way_home_is_not_another_way(self):
        # 審査 #237 再々-3: "対馬を北上して日本海へ" (toward 日本海); 与那国 太平洋→東シナ海 is on the way, not a miss
        c = chk(straits=["tsushima"], toward="日本海")
        r = self.judge([passage(2, "2027-01-10", "yonaguni_iriomote", "太平洋", "東シナ海", "339")], "2027-01-11", check=c)
        self.assertEqual(r["status"], "open")
        r = self.judge([passage(2, "2027-01-10", "tsugaru", "太平洋", "日本海", "339")], "2027-01-11", check=c)
        self.assertEqual(r["status"], "miss")

    def test_match_all_counts_another_way_home_only_for_all_the_ships(self):
        # 審査 #237 再々-7: one ship of two going home another way is no miss of "all"
        c = chk(hulls=["339", "343"], match="all")
        r = self.judge([passage(2, "2027-01-10", "osumi", "太平洋", "東シナ海", "339")], "2027-01-11", check=c, hulls=["339", "343"])
        self.assertEqual(r["status"], "open")
        r = self.judge([passage(2, "2027-01-10", "osumi", "太平洋", "東シナ海", "339 343")], "2027-01-11", check=c,
                       hulls=["339", "343"])
        self.assertEqual(r["status"], "miss")

    def test_the_registration_day_itself_does_not_count(self):
        # 審査 #237 再々-2: from and the releases used must be after the day the estimate was registered
        ledger = {"2026-12-09-ru339-return": {"registered_utc": "2026-12-20T00:00:00Z", "item_sha": "x"}}   # 09:00 JST 12-20
        r = judge.score_all([item()], self.data_for([]), D("2026-12-21"), ledger)[0][0]["result"]
        self.assertEqual(r["status"], "void")          # from 12-20 is the registration day
        ledger["2026-12-09-ru339-return"]["registered_utc"] = "2026-12-12T00:00:00Z"
        same_day = passage(2, "2026-12-21", "miyako", "太平洋", "東シナ海", "339", pub_date="2026-12-12")
        r = judge.score_all([item()], self.data_for([same_day]), D("2026-12-26"), ledger)[0][0]["result"]
        self.assertEqual(r["status"], "open")

    def test_reports_come_only_from_estimates_registered_before_the_due_date(self):
        # 審査 #237 再々-4: a report written into another estimate later does not change this one
        rep = {"text": "帰港", "url": "https://example.org/r", "kind": "return", "date": "2027-02-10", "title": "帰港"}
        other = item(id="2027-03-20-ru339-note", created="2027-03-20T09:00:00+09:00", news=[rep],
                     check=chk(**{"from": "2027-03-21", "to": "2027-04-30"}))
        ledger = {"2026-12-09-ru339-return": {"registered_utc": "2026-12-09T01:00:00Z", "item_sha": "x"},
                  "2027-03-20-ru339-note": {"registered_utc": "2027-03-20T01:00:00Z", "item_sha": "y"}}
        out = {r["id"]: r["result"] for r in judge.score_all([item(), other], self.data_for([]), D("2027-03-21"), ledger)[0]}
        self.assertEqual(out["2026-12-09-ru339-return"]["status"], "open")   # registered after 03-10, the due date
        ledger["2027-03-20-ru339-note"]["registered_utc"] = "2027-02-12T01:00:00Z"
        other["check"] = chk(**{"from": "2027-02-13", "to": "2027-04-30"})
        out = {r["id"]: r["result"] for r in judge.score_all([item(), other], self.data_for([]), D("2027-03-21"), ledger)[0]}
        self.assertEqual(out["2026-12-09-ru339-return"]["status"], "void")
        self.assertEqual(out["2026-12-09-ru339-return"]["reports_used"][0]["item"], "2027-03-20-ru339-note")

    def test_a_reported_return_after_the_due_date_is_no_void(self):
        rep = {"text": "帰港", "url": "https://example.org/r", "kind": "return", "date": "2027-03-15", "title": "帰港"}
        r = judge.score_all([item(news=[rep])], self.data_for([]), D("2027-03-16"), now=NOW)[0][0]["result"]
        self.assertEqual(r["status"], "open")

    def test_a_match_before_the_period_is_a_miss_on_timing(self):
        r = self.judge([passage(2, "2026-12-12", "miyako", "太平洋", "東シナ海", "339"),
                        passage(3, "2027-01-20", "miyako", "太平洋", "東シナ海", "339")], "2027-01-25")
        self.assertEqual(r["status"], "miss")
        self.assertIn("時期", r["reason"])

    def test_only_releases_published_after_the_estimate_count(self):
        # 審査 #237-1: a passage published before the estimate was written is known, not foreseen
        old = passage(2, "2026-12-20", "miyako", "太平洋", "東シナ海", "339", pub_date="2026-12-08")
        self.assertEqual(self.judge([old], "2027-01-25")["status"], "open")

    def test_wrong_strait_direction_navy_or_trigger_does_not_count(self):
        rows = [passage(3, "2027-01-11", "miyako", "東シナ海", "太平洋", "339"),         # heading out
                passage(4, "2027-01-12", "miyako", "太平洋", "東シナ海", "339", nation="CN")]
        self.assertEqual(self.judge(rows, "2027-01-25")["status"], "open")

    def test_a_joint_release_counts_only_ships_of_the_same_navy(self):
        # 審査 #237-10: CN and RU hull numbers overlap (548); the class decides in a joint CN-RU release
        known = [passage(5, "2026-06-01", "tsushima", "東シナ海", "日本海", "548", nation="RU", units="ウダロイⅠ級駆逐艦(548)"),
                 passage(6, "2026-06-02", "osumi", "東シナ海", "太平洋", "548", nation="CN", units="ジャンカイⅠ級フリゲート(548)")]
        joint = passage(7, "2027-01-20", "miyako", "太平洋", "東シナ海", "548 101", nation="CNRU",
                        units="ジャンカイⅠ級フリゲート(548) / レンハイ級ミサイル駆逐艦(101)")
        c = chk(hulls=["548"])
        self.assertEqual(self.judge(known + [joint], "2027-01-25", check=c, hulls=["548"])["status"], "open")
        self.assertEqual(self.judge(known + [joint], "2027-01-25", check=c, hulls=["548"], nation="CN")["status"], "hit")

    def test_match_all_needs_every_hull_in_one_passage(self):
        c = chk(hulls=["339", "343"], match="all")
        self.assertEqual(self.judge([passage(2, "2027-01-20", "miyako", "太平洋", "東シナ海", "339")], "2027-03-20",
                                    check=c)["status"], "open")   # 343 not seen: no hit, and only one ship went home
        self.assertEqual(self.judge([passage(2, "2027-01-20", "miyako", "太平洋", "東シナ海", "339 343")], "2027-01-21",
                                    check=c)["status"], "hit")

    def test_no_transit(self):
        c = chk(type="no_transit")
        self.assertEqual(self.judge([], "2027-03-10", check=c)["status"], "open")
        self.assertEqual(self.judge([], "2027-03-11", check=c)["status"], "hit")
        self.assertEqual(self.judge([], "2027-03-11", check=c, last="2027-02-01")["status"], "open")
        self.assertEqual(self.judge([passage(2, "2027-01-20", "miyako", "太平洋", "東シナ海", "339")], "2027-01-21",
                                    check=c)["status"], "miss")


def series(site, pairs):
    return [scene(f"{d}T10:48:00Z", n, site) for d, n in pairs]


class SatCount(unittest.TestCase):
    # created 2026-12-09: the baseline is the 30 days before it
    ZJG = series("ZJG", [("2026-11-12", 18), ("2026-11-20", 16), ("2026-11-25", 10), ("2026-12-01", 11), ("2026-12-02", 17),
                         ("2026-12-11", 9), ("2026-12-14", 8), ("2026-12-20", 9), ("2026-12-27", 12)])
    SYL = series("SYL", [("2026-11-19", 7), ("2026-12-01", 6), ("2026-12-05", 7), ("2026-12-13", 5), ("2026-12-26", 6)])

    def run_check(self, today, sat=None, **c):
        base = {"type": "sat_count", "sites": ["ZJG"], "op": "<=", "value": 10, "from": "2026-12-10", "to": "2026-12-25"}
        base.update(c)
        return judge.judge(item(check=base), {"sat": sat or {"ZJG": self.ZJG, "SYL": self.SYL}}, D(today))

    def test_median_of_every_scene_in_the_period(self):
        # 審査 #237-3: one scene swings 16 -> 10 -> 11; the median of the period's scenes decides (9, 8, 9 -> 9)
        early = {"ZJG": [r for r in self.ZJG if r["date"] <= "2026-12-20"]}
        self.assertEqual(self.run_check("2026-12-24", sat=early)["status"], "open")   # the period is not over in the data
        r = self.run_check("2026-12-28")
        self.assertEqual((r["status"], r["value"]), ("hit", 9))
        self.assertEqual(r["evidence"][0]["scenes"], 3)
        self.assertEqual(self.run_check("2026-12-28", op=">=", value=10)["status"], "miss")

    def test_absolute_count_with_a_port_without_a_scene_is_void(self):
        # 審査 #237-2
        sat = {"ZJG": self.ZJG, "SYL": series("SYL", [("2026-11-19", 7), ("2026-12-26", 6)])}
        r = self.run_check("2027-01-10", sat=sat, sites=["ZJG", "SYL"], op=">=", value=5)
        self.assertEqual(r["status"], "void")
        self.assertIn("SYL", r["reason"])
        r = self.run_check("2026-12-28", sites=["ZJG", "SYL"], op=">=", value=14)
        self.assertEqual((r["status"], r["value"]), ("hit", 14))   # 9 + 5

    def test_change_against_the_baseline_median_and_its_spread(self):
        # baseline (11-09..12-08): ZJG 18 16 10 11 17 -> median 16, p10..p90 about 10..18
        swing = series("ZJG", [("2026-11-12", 18), ("2026-11-20", 16), ("2026-11-25", 10), ("2026-12-01", 11),
                               ("2026-12-02", 17), ("2026-12-11", 11), ("2026-12-14", 10), ("2026-12-20", 12),
                               ("2026-12-27", 12)])
        r = self.run_check("2026-12-28", sat={"ZJG": swing}, op="change<=", value=-3)
        self.assertEqual((r["status"], r["value"]), ("void", -5))  # 11 lies inside the baseline's own swing 10.4..17.6
        self.assertIn("揺れ", r["reason"])
        steady = series("ZJG", [("2026-11-12", 16), ("2026-11-20", 16), ("2026-11-25", 15), ("2026-12-01", 16),
                                ("2026-12-11", 9), ("2026-12-14", 8), ("2026-12-20", 9), ("2026-12-27", 12)])
        r = self.run_check("2026-12-28", sat={"ZJG": steady}, op="change<=", value=-3)
        self.assertEqual((r["status"], r["value"]), ("hit", -7))
        self.assertTrue(r["reason"].endswith("条件 3 隻以上の減り"), r["reason"])

    def test_the_condition_in_the_reason_is_in_words(self):
        self.assertEqual([judge.op_text(o, v) for o, v in [(">=", 5), ("<=", 10), ("change>=", 2), ("change>=", -1),
                                                            ("change<=", -3), ("change<=", 1)]],
                         ["5 隻以上", "10 隻以下", "2 隻以上の増え", "減りが 1 隻以内", "3 隻以上の減り", "増えが 1 隻以内"])
        r = self.run_check("2026-12-28")
        self.assertTrue(r["reason"].endswith("条件 10 隻以下"), r["reason"])
        self.assertNotRegex(r["reason"], r"[<>]=|change")

    def test_change_uses_the_ports_with_both_and_says_so(self):
        steady = series("ZJG", [("2026-11-12", 16), ("2026-11-20", 16), ("2026-11-25", 15), ("2026-12-01", 16),
                                ("2026-12-11", 9), ("2026-12-27", 12)])
        syl = series("SYL", [("2026-12-26", 6)])   # no baseline
        r = self.run_check("2026-12-28", sat={"ZJG": steady, "SYL": syl}, sites=["ZJG", "SYL"], op="change<=", value=-3)
        self.assertEqual(r["status"], "hit")
        self.assertIn("SYL", r["reason"])

    def test_no_scene_waits_for_the_data_then_is_void(self):
        sat = {"ZJG": series("ZJG", [("2026-12-01", 20)])}
        self.assertEqual(self.run_check("2027-01-10", sat=sat)["status"], "open")   # the data stops before the end
        sat = {"ZJG": series("ZJG", [("2026-12-01", 20), ("2026-12-27", 20)])}
        r = self.run_check("2027-01-10", sat=sat, **{"to": "2026-12-12"})
        self.assertEqual(r["status"], "void")

    def test_a_port_whose_scenes_stopped_is_void_30_days_after_the_due_date(self):
        sat = {"ZJG": series("ZJG", [("2026-12-01", 20), ("2026-12-15", 18)])}
        self.assertEqual(self.run_check("2027-02-03", sat=sat)["status"], "open")   # due 01-04 + 30 days
        self.assertEqual(self.run_check("2027-02-04", sat=sat)["status"], "void")

    def test_scene_date_is_jst(self):
        self.assertEqual(judge.scene_date("2026-12-09T16:00:00Z"), "2026-12-10")


class Summary(unittest.TestCase):
    def test_rate_leaves_out_void_open_and_superseded(self):
        rows = [dict(item(), result={"status": s}) for s in ("hit", "hit", "miss", "void", "open", "superseded")]
        s = judge.summary(rows)
        self.assertEqual((s["all"]["judged"], s["all"]["hit_rate"]), (3, 0.667))
        self.assertEqual(s["by_type"]["sat_count"]["hit_rate"], None)

    def test_superseded_keeps_its_own_judgement(self):
        a, b = item(), item(id="2026-12-15-ru339-return-2", supersedes="2026-12-09-ru339-return")
        data = {"passages": [passage(2, "2027-03-05", "miyako", "太平洋", "東シナ海", "339")], "sat": {}, "round_trips": [],
                "sightings": [], "jso_last_release": "2027-03-20"}
        out = {r["id"]: r["result"] for r in judge.score_all([a, b], data, D("2027-03-20"), now=NOW)[0]}
        self.assertEqual(out["2026-12-09-ru339-return"]["status"], "superseded")
        self.assertEqual(out["2026-12-09-ru339-return"]["judged"], "miss")
        self.assertEqual(out["2026-12-15-ru339-return-2"]["status"], "miss")


class Ledger(unittest.TestCase):
    """審査 #237-7: a result, once given, is kept as it was."""

    def data(self, rows=()):
        return {"passages": list(rows), "sat": {}, "round_trips": [], "sightings": [], "jso_last_release": "2027-03-20"}

    def test_a_settled_result_does_not_change_when_the_data_does(self):
        late = passage(2, "2027-03-05", "miyako", "太平洋", "東シナ海", "339")
        scored, ledger, failed = judge.score_all([item()], self.data([late]), D("2027-03-20"), now="2026-12-09T01:00:00Z")
        self.assertEqual(scored[0]["result"]["status"], "miss")
        entry = ledger["2026-12-09-ru339-return"]
        self.assertEqual((entry["registered_utc"], entry["result"]["status"]), ("2026-12-09T01:00:00Z", "miss"))
        fixed = passage(3, "2027-01-20", "miyako", "太平洋", "東シナ海", "339", pub_date="2027-03-19")  # a corrected release
        again, ledger2, _ = judge.score_all([item()], self.data([late, fixed]), D("2027-03-21"), ledger)
        self.assertEqual(again[0]["result"]["status"], "miss")
        self.assertEqual(again[0]["result"]["settled_utc"], entry["result"]["settled_utc"])
        fresh = judge.score_all([item()], self.data([late, fixed]), D("2027-03-21"), now="2026-12-09T01:00:00Z")
        self.assertEqual(fresh[0][0]["result"]["status"], "hit")

    def test_open_results_are_registered_but_not_fixed(self):
        _, ledger, _ = judge.score_all([item()], self.data(), D("2027-01-01"), now="2026-12-09T01:00:00Z")
        self.assertEqual(ledger, {"2026-12-09-ru339-return": {"registered_utc": "2026-12-09T01:00:00Z",
                                                               "item_sha": judge.item_hash(item())}})

    def test_ledger_entries_on_main_stay(self):
        base = json.dumps({"entries": {"a": {"registered_utc": "t1", "result": {"status": "hit"}}, "b": {"registered_utc": "t2"}}})
        self.assertEqual(judge.ledger_errors(base, base), [])
        now = json.dumps({"entries": {"a": {"registered_utc": "t1", "result": {"status": "miss"}}}})
        self.assertEqual(len(judge.ledger_errors(base, now)), 2)   # a changed, b removed
        grown = json.dumps({"entries": {"a": {"registered_utc": "t1", "result": {"status": "hit"}},
                                        "b": {"registered_utc": "t2", "result": {"status": "void"}}, "c": {}}})
        # 審査 #237 再々-1: only the daily run adds to the ledger; a PR's ledger is main's as it is
        self.assertEqual(len(judge.ledger_errors(base, grown)), 2)
        self.assertEqual(len(judge.ledger_errors(None, json.dumps({"entries": {"c": {"registered_utc": "t0"}}}))), 1)
        self.assertEqual(judge.ledger_errors(None, json.dumps({"entries": {}})), [])

    def test_an_unreadable_ledger_stops_the_run(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "ledger.json").write_text("{broken", encoding="utf-8")
            old = (judge.ITEMS, judge.load_data)
            judge.ITEMS, judge.load_data = Path(d) / "none", lambda: History().data()
            try:
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = judge.run(D("2026-12-12"), out=Path(d))
            finally:
                judge.ITEMS, judge.load_data = old
            self.assertEqual(rc, 1)
            self.assertIn("::error", buf.getvalue())
            self.assertEqual(sorted(x.name for x in Path(d).iterdir()), ["ledger.json"])

    def test_one_failing_item_does_not_stop_the_others(self):
        # 審査 #237-9
        bad = item(id="2026-12-09-bad")
        bad["check"] = dict(bad["check"], hulls=None)   # breaks the matcher
        data = {"passages": [], "sat": {}, "round_trips": [], "sightings": [], "jso_last_release": "2027-03-20"}
        scored, _, failed = judge.score_all([item(), bad], data, D("2027-03-20"), now=NOW)
        self.assertEqual([r["id"] for r in scored], ["2026-12-09-ru339-return"])
        self.assertEqual([f["id"] for f in failed], ["2026-12-09-bad"])


class Check(unittest.TestCase):
    """審査 #237-1・7: CI refuses changes to estimates already on main and a created time after the commit."""

    def test_changed_or_deleted_items_on_main_are_refused(self):
        base = {"a.json": '{"x": 1}', "b.json": '{"y": 2}'}
        now = {"a.json": '{"x": 1}', "c.json": '{"z": 3}'}
        self.assertEqual(judge.frozen_errors(base, now), ["b.json: main にある見積もりは消せない（置き換えは supersedes）"])
        now["b.json"] = '{"y": 3}'
        self.assertEqual(judge.frozen_errors(base, now), ["b.json: main にある見積もりは変えられない（置き換えは supersedes）"])
        now["b.json"] = '{ "y": 2 }'   # formatting only
        self.assertEqual(judge.frozen_errors(base, now), [])

    def test_an_unknown_base_is_an_error(self):
        err = judge.check("no-such-ref-xyz")
        self.assertTrue(any("no such commit" in e for e in err))

    def test_a_period_starting_too_soon_warns(self):
        # 審査 #237 再々-8: the daily run registers the estimate after the merge; a period from today may start before it
        it = item(check=chk(**{"from": "2026-12-10"}))
        self.assertTrue(judge.soon_warnings(it, D("2026-12-09")))
        self.assertEqual(judge.soon_warnings(item(check=chk(**{"from": "2026-12-11"})), D("2026-12-09")), [])

    def test_created_must_not_be_after_the_commit(self):
        it = item()
        now = dt.datetime(2026, 12, 10, tzinfo=dt.timezone.utc)
        self.assertEqual(judge.created_errors(it, "2026-12-09T01:00:00+00:00", now), [])   # 10:00 JST
        self.assertTrue(judge.created_errors(it, "2026-12-09T00:00:00+00:00", now))        # 09:00 JST < 09:30
        self.assertTrue(judge.created_errors(it, None, dt.datetime(2026, 12, 8, tzinfo=dt.timezone.utc)))  # future


def trip(out_sid, in_sid, od, ost, idt, ist, days, nation="RU", units="艦(339)", direction="進出→帰投"):
    return dict(method="stated", out_sighting=str(out_sid), in_sighting=str(in_sid), out_date=od, out_strait=ost,
                out_strait_jp=ost, in_date=idt, in_strait=ist, in_strait_jp=ist, days_away=str(days), direction=direction,
                nation=nation, units=units, with_aor="0", has_cv="0", out_release="r", in_release="r",
                in_url="https://www.mod.go.jp/js/pdf/x.pdf", shared_hulls="")


class History(unittest.TestCase):
    def data(self):
        ps = [passage(10, "2026-02-16", "yonaguni_iriomote", "東シナ海", "太平洋", "333 343"),
              passage(11, "2026-04-22", "yonaguni_iriomote", "太平洋", "東シナ海", "333 343"),
              passage(12, "2025-03-01", "yonaguni_iriomote", "東シナ海", "太平洋", "548"),
              passage(13, "2025-04-20", "miyako", "太平洋", "東シナ海", "548"),
              passage(14, "2025-11-01", "yonaguni_iriomote", "東シナ海", "太平洋", "339"),
              passage(15, "2025-12-10", "yonaguni_iriomote", "太平洋", "東シナ海", "339"),
              passage(1, "2026-12-02", "tsushima", "日本海", "東シナ海", "339"),
              passage(2, "2026-12-04", "yonaguni_iriomote", "東シナ海", "太平洋", "339", pla_ex_offset=3, pla_ex_name="X")]
        ps += [passage(16, "2024-05-01", "yonaguni_iriomote", "太平洋", "東シナ海", "601"),   # an inbound out leg
               passage(17, "2024-05-03", "yonaguni_iriomote", "東シナ海", "太平洋", "601")]
        rt = [trip(10, 11, "2026-02-16", "yonaguni_iriomote", "2026-04-22", "yonaguni_iriomote", 65),
              trip(16, 17, "2024-05-01", "yonaguni_iriomote", "2024-05-03", "yonaguni_iriomote", 2),
              trip(77, 78, "2024-06-01", "yonaguni_iriomote", "2024-06-03", "yonaguni_iriomote", 2),   # no out row
              trip(12, 13, "2025-03-01", "yonaguni_iriomote", "2025-04-20", "miyako", 50),
              trip(14, 15, "2025-11-01", "yonaguni_iriomote", "2025-12-10", "yonaguni_iriomote", 39),
              trip(1, 2, "2026-12-02", "tsushima", "2026-12-04", "yonaguni_iriomote", 2, direction="継続")]
        sights = [dict(sighting_id=99, release_id="2026/p20261207_01", nation="RU", pub_date="2026-12-07", date="2026-12-05", time="10:00",
                       place="宮古島の南約100km", lat=None, lon=None, heading="東進", activity="発着艦", activity_count=None,
                       text="ヘリの発着艦を確認した。", url=URL.format("2026/p20261207_01"), units="艦(339)", hulls="339")]
        ctx = [dict(date_start="2026-12-10", date_end="2026-12-12", actor="USJP", category="exercise", name="演習A",
                    region="pacific", notes="", source_url="https://example.org/a"),
               dict(date_start="2026-12-08", date_end="2026-12-08", actor="CN", category="exercise", name="中国だけ",
                    region="taiwan", notes="", source_url="https://example.org/c"),
               dict(date_start="2026-10-01", date_end="2026-10-02", actor="CN", category="exercise", name="遠い",
                    region="taiwan", notes="", source_url="https://example.org/b")]
        news = [dict(date="2026-12-05", nation="RU", hulls="339", title="報道", reporter="MEDIA", strait="luzon",
                     units="艦(339)", url="https://example.org/n"),
                dict(date="2019-05-05", nation="RU", hulls="339", title="古い", reporter="MEDIA", strait="luzon",
                     units="艦(339)", url="https://example.org/old")]
        return {"passages": ps, "round_trips": rt, "sightings": sights, "context": ctx, "exercises": [], "news": news}

    def test_history_newest_first_with_sightings_and_pairs(self):
        h = history.history({"339"}, "RU", self.data(), D("2026-12-09"))
        self.assertEqual([(r["kind"], r["date"]) for r in h],
                         [("sighting", "2026-12-05"), ("passage", "2026-12-04"), ("passage", "2026-12-02")])
        self.assertEqual(h[1]["pairs"][0]["direction"], "継続")
        self.assertEqual(h[0]["activity"], "発着艦")

    def test_open_leg_counts_days_out(self):
        # the deployment began 12-02 (対馬, from the home side); 12-04 与那国 is the same deployment going on
        o = history.open_leg({"339"}, "RU", self.data(), D("2026-12-09"))
        self.assertEqual((o["status"], o["since"], o["days_out"], o["out_strait"]), ("out", "2026-12-02", 7, "tsushima"))
        self.assertEqual(o["limit_days"], 120)   # 1.5 x the longest like trip (65) is less than the floor
        d = self.data()
        d["passages"].append(passage(20, "2027-01-10", "tsushima", "東シナ海", "日本海", "339"))
        self.assertIsNone(history.open_leg({"339"}, "RU", d, D("2027-01-11")))

    def test_unreported_return_and_far_deployment_and_unlocated(self):
        d = self.data()
        d["passages"].append(passage(21, "2027-03-01", "tsushima", "日本海", "東シナ海", "339"))   # out again
        done, cur = history.deployments({"339"}, "RU", d, D("2027-03-02"))
        self.assertEqual(done[-1]["ret"]["method"], "inferred-by-next-out")
        self.assertEqual((done[-1]["ret"]["after"], done[-1]["ret"]["before"]), ("2026-12-04", "2027-03-01"))
        h = history.history({"339"}, "RU", d, D("2027-03-02"))
        self.assertIn("return_inferred", [x["kind"] for x in h])
        # 所在不明 after 120 days without a report; a far-deployment report holds it (365 days) and shows where
        d = self.data()
        self.assertEqual(history.open_leg({"339"}, "RU", d, D("2027-04-04"))["status"], "unlocated")
        d["evidence"] = [{"item": "x", "nation": "RU", "hulls": ["339"], "kind": "sighting", "date": "2027-02-01",
                          "place": "カムラン", "url": "https://example.org/s", "text": "寄港"}]
        o = history.open_leg({"339"}, "RU", d, D("2027-04-04"))
        self.assertEqual((o["status"], o["limit_days"], o["last_seen"]["place"]), ("far-deployment", 365, "カムラン"))
        g = history.bundle({"339"}, "RU", d, D("2027-04-04"))
        self.assertTrue(g["long_deployment"])
        self.assertIn("report", [x["kind"] for x in g["history"]])

    def test_last_info_date_and_long_deployment(self):
        g = history.bundle({"339"}, "RU", self.data(), D("2026-12-09"))
        self.assertEqual((g["last_info_date"], g["long_deployment"]), ("2026-12-07", False))   # the sighting's release
        g = history.bundle({"339"}, "RU", self.data(), D("2027-01-06"))
        self.assertTrue(g["long_deployment"])   # out, and 30 days since the newest release
        # 審査 #237 再々-5: a group back home is never 長期展開, however old its newest release
        d = self.data()
        d["passages"].append(passage(22, "2026-12-08", "tsushima", "東シナ海", "日本海", "339"))
        self.assertFalse(history.bundle({"339"}, "RU", d, D("2027-03-01"))["long_deployment"])

    def test_base_rates_from_like_trips(self):
        b = history.bundle({"339"}, "RU", self.data(), D("2026-12-09"))["base_rates"]
        self.assertEqual(b["reference"]["date"], "2026-12-04")
        self.assertEqual(b["days_to_return"], {"n": 3, "median": 50, "p25": 44.5, "p75": 57.5, "min": 39, "max": 65})
        self.assertEqual(b["return_straits"][0], {"strait_jp": "yonaguni_iriomote", "n": 2, "share": 0.667})
        self.assertEqual(b["same_season"]["n"], 1)          # 2025-11-01 is within a month of December
        self.assertEqual([x["out_date"] for x in b["same_hulls"]], ["2025-11-01"])
        self.assertTrue(b["examples"][0]["out_url"].startswith("https://www.mod.go.jp/"))
        # 2026-02-16, 2025-03-01, 2025-11-01 came back through a strait; 2024-05-03 (601) has no published return
        self.assertEqual(b["unreported_returns"]["outbound"], 4)
        self.assertEqual(b["unreported_returns"]["without_published_return"], 1)

    def test_base_rates_keep_far_deployments_apart(self):
        d = self.data()
        d["evidence"] = [{"item": "x", "nation": "RU", "hulls": ["343"], "kind": "sighting", "date": "2026-03-20",
                          "place": "ダナン", "url": "https://example.org/s", "text": "寄港"}]
        b = history.bundle({"339"}, "RU", d, D("2026-12-09"))["base_rates"]
        self.assertEqual((b["days_to_return"]["n"], b["far_deployment"]["n"]), (2, 1))

    def test_context_news_and_season(self):
        b = history.bundle({"339"}, "RU", self.data(), D("2026-12-09"))
        self.assertEqual([e["name"] for e in b["context"]["events"]], ["演習A"])
        self.assertEqual(b["context"]["events"][0]["offset"], 6)
        self.assertEqual(b["context"]["nearest_in_passages"]["pla_ex"], {"offset": 3, "name": "X"})
        self.assertEqual([n["url"] for n in b["news"]], ["https://example.org/n"])
        s = b["season"]
        self.assertEqual((s["straits"], s["years"], s["months"], s["period_count"]), (["yonaguni_iriomote"], [2021, 2025], [12], 1))

    def test_item_season_counts_the_check_months_and_straits(self):
        a = history.for_item(item(), self.data(), D("2026-12-09"))["season"]
        self.assertEqual((a["straits"], a["months"]), (["miyako", "yonaguni_iriomote"], [12, 1, 2]))
        self.assertEqual(a["period_count"], 1)

    def test_groups_join_ships_named_in_one_release(self):
        d = self.data()
        d["passages"].append(passage(3, "2026-12-01", "tsushima", "日本海", "東シナ海", "343 335",
                                     rel="2026/p20261202_01"))
        gs = sorted((n, sorted(h)) for n, h in history.groups(d, D("2026-12-09")))
        self.assertEqual(gs, [("RU", ["335", "339", "343"])])  # 339 shares the 12-02 release

    def test_tracks_link_estimates(self):
        scored = [dict(item(), result={"status": "open"})]
        t = history.tracks(self.data(), D("2026-12-09"), scored)
        self.assertEqual([(g["id"], g["estimates"]) for g in t["groups"]], [("RU-339", ["2026-12-09-ru339-return"])])


class Run(unittest.TestCase):
    def test_run_writes_every_file_and_skips_broken_items(self):
        with tempfile.TemporaryDirectory() as d:
            items = Path(d) / "items"
            items.mkdir()
            for p in FIX.glob("*.json"):
                shutil.copy(p, items)
            (items / "2026-12-10-broken.json").write_text("[", encoding="utf-8")
            data = History().data()
            data["sat"] = {"ZJG": [scene("2026-12-01T10:48:44Z", 20), scene("2026-12-11T10:48:44Z", 16)]}
            data["jso_last_release"] = "2026-12-12"
            old = (judge.ITEMS, judge.load_data)
            judge.ITEMS, judge.load_data = items, lambda: data
            try:
                buf = io.StringIO()
                with redirect_stdout(buf):
                    judge.run(D("2026-12-12"), out=Path(d) / "out", now=NOW)
            finally:
                judge.ITEMS, judge.load_data = old
            out = {p.name: json.loads(p.read_text(encoding="utf-8")) for p in (Path(d) / "out").glob("*.json")}
        self.assertIn("::warning title=estimates::2026-12-10-broken.json", buf.getvalue())
        self.assertEqual(sorted(out), ["estimates.json", "ledger.json", "status.json", "summary.json", "tracks.json",
                                       "weekly.json"])
        res = {i["id"]: i["result"]["status"] for i in out["estimates.json"]["items"]}
        self.assertEqual(res, {"2026-12-09-ru339-return": "open", "2026-12-09-zjg-count": "open"})
        self.assertEqual(out["status.json"]["invalid"][0]["file"], "2026-12-10-broken.json")
        self.assertEqual(out["summary.json"]["all"]["hit_rate"], None)
        ru = next(i for i in out["estimates.json"]["items"] if i["nation"] == "RU")
        self.assertEqual(ru["auto"]["open_leg"]["days_out"], 10)
        self.assertEqual(sorted(out["ledger.json"]["entries"]), ["2026-12-09-ru339-return", "2026-12-09-zjg-count"])
        self.assertTrue(ru["registered_utc"])
        self.assertIn("last_info_date", ru)
        self.assertIn("long_deployment", ru)

    def test_run_with_a_v2_item(self):
        with tempfile.TemporaryDirectory() as d:
            items = Path(d) / "items"
            items.mkdir()
            for p in list(FIX.glob("*.json")) + [V2FIX]:
                shutil.copy(p, items)
            data = History().data()
            data["sat"] = {"ZJG": [scene("2026-12-01T10:48:44Z", 20), scene("2026-12-11T10:48:44Z", 16)]}
            data["jso_last_release"] = "2026-12-16"
            old = (judge.ITEMS, judge.load_data)
            judge.ITEMS, judge.load_data = items, lambda: data
            try:
                with redirect_stdout(io.StringIO()):
                    rc = judge.run(D("2026-12-16"), out=Path(d) / "out", now=V2NOW)
            finally:
                judge.ITEMS, judge.load_data = old
            out = {p.name: json.loads(p.read_text(encoding="utf-8")) for p in (Path(d) / "out").glob("*.json")}
        self.assertEqual(rc, 0)
        self.assertEqual(out["status.json"]["v2_items"], 1)
        self.assertEqual(out["status.json"]["failed"], [])
        row = next(i for i in out["estimates.json"]["items"] if i.get("schema") == 2)
        self.assertEqual([c["result"] and c["result"]["status"] for c in row["coas"]], ["open", None, "open"])
        self.assertEqual(out["summary.json"]["v2"]["items"]["open"], 1)
        self.assertIn("2026-12-16-ru339-v2#a", out["ledger.json"]["entries"])
        self.assertIn("2026-12-16-ru339-v2", next(g for g in out["tracks.json"]["groups"] if "339" in g["hulls"])["estimates"])

    def test_meta_describes_the_second_shape(self):
        meta = json.loads((judge.OUT / "meta.json").read_text(encoding="utf-8"))
        for k in v2.REQUIRED + v2.OPTIONAL:
            self.assertIn(k, meta["item_fields_v2"])
        self.assertEqual([b["word"] for b in meta["bands"]], [w for _, _, w in v2.BANDS])
        self.assertIn("v2", meta["files"]["summary.json"])

    def test_meta_describes_every_file_and_status(self):
        meta = json.loads((judge.OUT / "meta.json").read_text(encoding="utf-8"))
        for k in ("estimates.json", "summary.json", "tracks.json", "status.json", "ledger.json", "weekly.json"):
            self.assertIn(k, meta["files"])
        for s in judge.STATUSES:
            self.assertIn(s, meta["statuses"])



class LedgerFixes(unittest.TestCase):
    """A settled result is never recomputed; a passage later found wrong in its evidence is replaced once by a hand fix
    the owner approved (estimates/ledger_fixes.json, 2026-12-15: 339's 12/14 与那国－台湾 was a position report)."""

    def setUp(self):
        ev = lambda strait, jp: {"kind": "passage", "date": "2026-12-14", "strait": strait, "strait_jp": jp,
                                 "waters_from": "太平洋", "waters_to": "東シナ海", "hulls": "339",
                                 "release_id": "2026/p20261214_03"}
        self.ledger = {
            "a": {"registered_utc": "2026-12-09T00:17:46Z", "item_sha": "x",
                  "result": {"status": "miss", "evidence": [ev("yonaguni_taiwan", "与那国－台湾")]}},
            "b": {"registered_utc": "2026-12-09T00:17:46Z", "item_sha": "y",
                  "result": {"status": "miss", "evidence": [ev("yonaguni_taiwan", "与那国－台湾"),
                                                            ev("yonaguni_iriomote", "与那国－西表")]}},
            "c": {"registered_utc": "2026-12-09T00:17:46Z", "item_sha": "z", "result": {"status": "hit", "evidence": []}}}
        self.passages = [{"release_id": "2026/p20261214_03", "date": "2026-12-14", "strait": "yonaguni_iriomote",
                          "strait_jp": "与那国－西表", "waters_from": "太平洋", "waters_to": "東シナ海"}]
        fix = lambda i: {"id": i, "release_id": "2026/p20261214_03", "date": "2026-12-14", "from_strait": "yonaguni_taiwan",
                         "to_strait": "yonaguni_iriomote", "reason": "位置の報告を通過と数えていた", "approved": "所有者 2026-12-15"}
        self.fixes = [fix("a"), fix("b")]

    def test_the_wrong_passage_is_replaced_and_nothing_else_changes(self):
        led = judge.apply_ledger_fixes(json.loads(json.dumps(self.ledger)), self.fixes, self.passages)
        self.assertEqual([e["strait"] for e in led["a"]["result"]["evidence"]], ["yonaguni_iriomote"])
        self.assertEqual(led["a"]["result"]["evidence"][0]["strait_jp"], "与那国－西表")
        self.assertEqual([e["strait"] for e in led["b"]["result"]["evidence"]], ["yonaguni_iriomote"])  # no twin row
        for k in ("a", "b"):
            self.assertEqual(led[k]["result"]["status"], "miss")
            self.assertEqual(led[k]["registered_utc"], self.ledger[k]["registered_utc"])
            self.assertEqual(led[k]["item_sha"], self.ledger[k]["item_sha"])
            self.assertEqual(led[k]["result"]["corrections"][0]["approved"], "所有者 2026-12-15")
        self.assertEqual(led["c"], self.ledger["c"])

    def test_applied_once(self):
        once = judge.apply_ledger_fixes(json.loads(json.dumps(self.ledger)), self.fixes, self.passages)
        twice = judge.apply_ledger_fixes(json.loads(json.dumps(once)), self.fixes, self.passages)
        self.assertEqual(once, twice)

    def test_no_replacement_in_the_data_leaves_the_result(self):
        led = judge.apply_ledger_fixes(json.loads(json.dumps(self.ledger)), self.fixes, [])
        self.assertEqual(led, self.ledger)

    def test_the_repository_fixes_name_settled_results(self):
        fixes = judge.load_ledger_fixes()
        ledger = json.loads((judge.OUT / "ledger.json").read_text(encoding="utf-8"))["entries"]
        self.assertTrue(fixes)
        for f in fixes:
            self.assertIn(f["id"], ledger)
            self.assertTrue(f["reason"] and f["approved"])

    def test_a_fix_row_is_checked_and_rows_on_main_stay(self):
        fix = self.fixes[0]
        self.assertEqual(judge.ledger_fix_errors(None, [fix], self.ledger), [])
        self.assertTrue(judge.ledger_fix_errors(json.dumps({"fixes": [fix]}), [], self.ledger))  # removed
        self.assertTrue(judge.ledger_fix_errors(None, [dict(fix, approved="")], self.ledger))
        self.assertTrue(judge.ledger_fix_errors(None, [dict(fix, from_strait="miyako")], self.ledger))
        self.assertTrue(judge.ledger_fix_errors(None, [dict(fix, id="c")], self.ledger))
        self.assertEqual(judge.ledger_fix_errors(json.dumps({"fixes": [fix]}), [fix], {}), [])  # applied before: no check

if __name__ == "__main__":
    unittest.main()
