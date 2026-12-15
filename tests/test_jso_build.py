import datetime as dt
import unittest

from jso import build

D = dt.date.fromisoformat
EVENTS = [(D("2024-05-23"), D("2024-05-24"), "CN", "exercise", "Joint Sword-2024A", "taiwan_strait"),
          (D("2010-01-01"), D("2010-01-01"), "CN", "exercise", "far away", "taiwan_strait")]
ANY = lambda a, cat, reg: True


def p(sid, date, hulls, frm, to, nation="CN"):
    return dict(sighting_id=sid, date=date, hulls=hulls, waters_from=frm, waters_to=to, nation=nation, strait="miyako",
                strait_jp="宮古海峡", units="u", has_aor=0, has_cv=0, release_id=f"r{sid}", url=f"u{sid}")


class Context(unittest.TestCase):
    def test_only_events_within_the_window(self):
        self.assertEqual(build.nearest(D("2024-05-20"), EVENTS, ANY), (3, "Joint Sword-2024A"))
        self.assertEqual(build.nearest(D("2024-05-24"), EVENTS, ANY), (0, "Joint Sword-2024A"))
        self.assertEqual(build.nearest(D("2024-05-30"), EVENTS, ANY), (-6, "Joint Sword-2024A"))
        self.assertEqual(build.nearest(D("2024-08-01"), EVENTS, ANY), (None, None))


class HullPairs(unittest.TestCase):
    def test_return_through_another_strait(self):
        ps = [p(1, "2025-03-01", "101 102 103", "東シナ海", "太平洋"),
              p(2, "2025-03-01", "101 102 103", "東シナ海", "太平洋"),   # same-day duplicate is skipped
              p(3, "2025-03-09", "101 102", "太平洋(西)", "東シナ海")]
        pairs = build.hull_pairs(ps, [])
        self.assertEqual([(x["out_sighting"], x["in_sighting"], x["days_away"], x["method"]) for x in pairs],
                         [(1, 3, 8, "hull-match")])

    def test_no_pair_when_next_sighting_goes_further_or_nation_differs(self):
        ps = [p(1, "2025-03-01", "101", "東シナ海", "太平洋"), p(2, "2025-03-05", "101", "太平洋", "東シナ海", nation="RU"),
              p(3, "2025-04-01", "201", "日本海", "太平洋"), p(4, "2025-04-03", "201", "日本海", "太平洋")]
        self.assertEqual(build.hull_pairs(ps, []), [])

    def test_stated_pairs_take_precedence(self):
        ps = [p(1, "2025-03-01", "101", "東シナ海", "太平洋"), p(3, "2025-03-09", "101", "太平洋", "東シナ海")]
        self.assertEqual(build.hull_pairs(ps, [{"out_sighting": 1, "in_sighting": 3}]), [])

    def test_pair_stated_on_a_repeat_blocks_the_kept_row(self):
        # 9 was dropped as a repeat of 1; a pair stated on 9 must keep 1 out of hull matching.
        ps = [p(1, "2025-03-01", "101", "東シナ海", "太平洋"), p(3, "2025-03-09", "101", "太平洋", "東シナ海")]
        stated = [{"out_sighting": 7, "in_sighting": 9}]
        self.assertEqual(len(build.hull_pairs(ps, stated)), 1)
        self.assertEqual(build.hull_pairs(ps, stated, {9: 1}), [])

    def test_ships_heading_further_out_are_not_a_return(self):
        # RU 339: 対馬海峡 日本海→東シナ海 on 12/2, then 与那国－西表 東シナ海→太平洋 on 12/4 (still outbound).
        ps = [p(1, "2026-12-02", "339", "日本海", "東シナ海", nation="RU"),
              p(2, "2026-12-04", "339", "東シナ海", "太平洋", nation="RU")]
        self.assertEqual(build.hull_pairs(ps, []), [])

    def test_two_stage_route_pairs_each_leg_with_its_homeward_passage(self):
        # 対馬南下 → 与那国南下 → (weeks) 与那国北上 → 対馬北上, as the 2026 RU deployments.
        ps = [p(1, "2026-02-14", "339 343", "日本海", "東シナ海", nation="RU"),
              p(2, "2026-02-16", "339 343", "東シナ海", "太平洋", nation="RU"),
              p(3, "2026-04-20", "339 343", "太平洋", "東シナ海", nation="RU"),
              p(4, "2026-04-23", "339 343", "東シナ海", "日本海", nation="RU")]
        pairs = build.hull_pairs(ps, [])
        self.assertEqual(sorted((x["out_sighting"], x["in_sighting"], x["days_away"]) for x in pairs),
                         [(1, 4, 68), (2, 3, 63)])
        self.assertEqual({x["direction"] for x in pairs}, {"進出→帰投"})

    def test_round_the_islands_returns_through_another_strait(self):
        # CN: 対馬 東シナ海→日本海, 津軽 日本海→太平洋 (onward, not a return), 宮古 太平洋→東シナ海 (home).
        ps = [p(1, "2025-06-01", "101 102", "東シナ海", "日本海"), p(2, "2025-06-05", "101 102", "日本海", "太平洋"),
              p(3, "2025-06-12", "101 102", "太平洋", "東シナ海")]
        self.assertEqual([(x["out_sighting"], x["in_sighting"]) for x in build.hull_pairs(ps, [])], [(1, 3)])

    def test_a_leg_heading_home_is_never_the_outbound_leg(self):
        ps = [p(1, "2025-03-01", "101", "太平洋", "東シナ海"), p(2, "2025-03-09", "101", "東シナ海", "太平洋")]
        self.assertEqual(build.hull_pairs(ps, []), [])

    def test_return_reaches_the_side_it_left(self):
        # RU 333 335 (2023): 対馬 日本海→東シナ海, (太平洋へは未公表) 宮古 太平洋→東シナ海, 対馬 東シナ海→日本海.
        ps = [p(1, "2023-05-12", "333 335", "日本海", "東シナ海", nation="RU"),
              p(2, "2023-06-30", "333 335", "太平洋", "東シナ海", nation="RU"),
              p(3, "2023-07-12", "333 335", "東シナ海", "日本海", nation="RU")]
        self.assertEqual([(x["out_sighting"], x["in_sighting"]) for x in build.hull_pairs(ps, [])], [(1, 3)])

    def test_new_departure_ends_the_search(self):
        # CN 530 (2025): out 5/16, out again 7/02 (return not reported), back 7/06 -> only the second trip.
        ps = [p(1, "2025-05-16", "530", "東シナ海", "太平洋"), p(2, "2025-07-02", "530", "東シナ海", "太平洋"),
              p(3, "2025-07-06", "530", "太平洋", "東シナ海")]
        self.assertEqual([(x["out_sighting"], x["in_sighting"]) for x in build.hull_pairs(ps, [])], [(2, 3)])

    def test_stated_pair_blocks_only_its_own_ships(self):
        # 審査 #236-1: rows merged from paragraphs carry several groups; a stated pair blocks a row only for its ships.
        # 2023: the stated pair 1713 (547) -> 1723 (103) shares no ship; 1723 was merged into 1722.
        ps = [p(1711, "2023-06-03", "103", "東シナ海", "日本海"), p(1713, "2023-06-04", "547", "東シナ海", "日本海"),
              p(1722, "2023-06-07", "103", "日本海", "東シナ海")]
        stated = [{"out_sighting": 1713, "in_sighting": 1723, "shared_hulls": None, "direction": "進出→帰投",
                   "_out_hulls": {"547"}, "_in_hulls": {"103"}}]
        self.assertEqual([(x["out_sighting"], x["in_sighting"]) for x in build.hull_pairs(ps, stated, {1723: 1722})],
                         [(1711, 1722)])
        # 2026: 117・546 stated 2921 -> 2963 (merged into 2962 with 102・903); 102・903 left 10-27 through 宮古 (2919)
        ps = [p(2919, "2026-10-27", "102 903", "東シナ海", "太平洋"), p(2921, "2026-10-27", "117 546", "東シナ海", "太平洋"),
              p(2962, "2026-11-24", "102 117 546 903", "太平洋", "東シナ海")]
        stated = [{"out_sighting": 2921, "in_sighting": 2963, "shared_hulls": "117 546", "direction": "進出→帰投",
                   "_out_hulls": {"117", "546"}, "_in_hulls": {"102", "117", "546", "903"}}]
        self.assertEqual([(x["out_sighting"], x["in_sighting"]) for x in build.hull_pairs(ps, stated, {2963: 2962})],
                         [(2919, 2962)])
        # the stated ships themselves stay out of hull matching
        ps = [p(2921, "2026-10-27", "117 546", "東シナ海", "太平洋"), p(2962, "2026-11-24", "117 546", "太平洋", "東シナ海")]
        self.assertEqual(build.hull_pairs(ps, stated, {2963: 2962}), [])

    def test_a_stated_pair_without_hull_numbers_on_one_side_blocks_by_the_rows(self):
        # 審査 #236 再: the sentence of one side names no hull number, so the stated ships are taken from the rows.
        # 2026-07-01 対馬 011 -> its return stated on a sighting that is no strait row: the outbound row is taken.
        ps = [p(1, "2026-07-01", "011", "日本海", "東シナ海", nation="RU"), p(2, "2026-07-15", "011", "東シナ海", "日本海", nation="RU")]
        stated = [{"out_sighting": 1, "in_sighting": 9, "shared_hulls": None, "direction": "進出→帰投",
                   "_out_hulls": {"011"}, "_in_hulls": None}]
        self.assertEqual(build.hull_pairs(ps, stated), [])
        # 2014-12-04 大隅 -> 12-15 宮古 (116): both rows exist, the in sentence names no hull number
        ps = [p(1, "2014-12-04", "116 538", "東シナ海", "太平洋"), p(2, "2014-12-15", "116 538", "太平洋", "東シナ海")]
        stated = [{"out_sighting": 1, "in_sighting": 7, "shared_hulls": None, "direction": "進出→帰投",
                   "_out_hulls": {"116", "538"}, "_in_hulls": None}]
        self.assertEqual(build.hull_pairs(ps, stated, {7: 2}), [])

    def test_an_outbound_row_with_a_stated_return_gets_no_other_return(self):
        # 2021-08-22 対馬 101 119 903: stated return 08-24; hull matching must not add 09-11 大隅 as well
        # (the stated return is a sighting that is no strait row, 2021-09-10)
        ps = [p(1, "2021-08-22", "101 119 903", "東シナ海", "日本海"), p(3, "2021-09-11", "101 119 903", "太平洋", "東シナ海")]
        stated = [{"out_sighting": 1, "in_sighting": 8, "shared_hulls": None, "direction": "進出→帰投",
                   "_out_hulls": {"101", "119", "903"}, "_in_hulls": None}]
        self.assertEqual(build.hull_pairs(ps, stated), [])

    def test_a_stated_pair_of_an_aircraft_release_blocks_nothing(self):
        # 2026-11-02: the WZ-7 drone sighting linked to the ship's return; 121 went out 11-02 and back 11-04
        ps = [p(1, "2026-11-02", "121", "東シナ海", "太平洋"), p(2, "2026-11-04", "121", "太平洋", "東シナ海")]
        stated = [{"out_sighting": 7, "in_sighting": 2, "shared_hulls": None, "direction": "不明",
                   "_out_hulls": None, "_in_hulls": {"121"}, "_air": True}]
        self.assertEqual([(x["out_sighting"], x["in_sighting"]) for x in build.hull_pairs(ps, stated)], [(1, 2)])

    def test_stated_links_to_aircraft_sightings_are_not_round_trips(self):
        # 2023-01-19 (BZK-005) and 2026-11-02 (WZ-7): "同一である" was resolved to a drone release
        pairs = [{"out_sighting": 1595, "in_sighting": 1598, "_air": True}, {"out_sighting": 1, "in_sighting": 2, "_air": False}]
        self.assertEqual([x["out_sighting"] for x in build.ship_pairs(pairs)], [1])

    def test_a_stated_pair_of_other_ships_is_marked_and_no_stay(self):
        # 審査 #236 再々: the rows of both sides (after merging) name hull numbers and none is shared
        rows = {1713: {"547"}, 1722: {"103"}, 474: {"112", "116", "538"}, 484: {"116"}, 9: set()}
        self.assertEqual(build.pair_note({"out_sighting": 1713, "in_sighting": 1722}, rows), "艦番号不一致")
        self.assertIsNone(build.pair_note({"out_sighting": 474, "in_sighting": 484}, rows))
        self.assertIsNone(build.pair_note({"out_sighting": 1713, "in_sighting": 9}, rows))     # a side without numbers
        self.assertIsNone(build.pair_note({"out_sighting": 1713, "in_sighting": 77}, rows))    # no row
        self.assertFalse(build.is_stay({"direction": "進出→帰投", "in_strait": "tsushima", "pair_note": "艦番号不一致"}))

    def test_mismatch_is_judged_on_the_merged_rows(self):
        # 審査 #236 4回目: the sentences of these stated pairs name other paragraphs' ships, but the merged rows share
        # the ships the release calls the same; they are stays. The rest keep the mark.
        import sqlite3
        import tempfile
        from pathlib import Path
        from jso import update
        with tempfile.TemporaryDirectory() as d:
            con = sqlite3.connect(update.working_db(Path(d) / "jso.sqlite"))
            passages, _, pairs = build.compute(con.cursor())
            con.close()
        rows = {p["sighting_id"]: p for p in passages}
        right = {(474, 484), (549, 553), (1870, 1888), (2140, 2182), (2845, 2877)}
        got = {(p["out_sighting"], p["in_sighting"]): p for p in pairs if p["method"] == "stated"}
        for k in right:
            self.assertIsNone(got[k]["pair_note"], k)
            self.assertTrue(build.is_stay(got[k]), k)
            self.assertEqual(rows[k[1]]["days_away"], got[k]["days_away"], k)
        marked = [k for k, p in got.items() if p["pair_note"]]
        self.assertEqual(len(marked), 19)
        for k in marked:
            self.assertFalse(set(rows[k[0]]["hulls"].split()) & set(rows[k[1]]["hulls"].split()), k)
        # the other 16 of the 35 marked before have no row on one side (the return is no strait passage): no mark, no stay
        rowless = [p for k, p in got.items() if k[1] not in rows and k[0] in (1321, 1383, 1562, 2744)]
        self.assertGreaterEqual(len(rowless), 16)
        self.assertFalse([p for p in rowless if p["pair_note"] or build.is_stay(p)])

    def test_a_hand_fix_corrects_the_hull_numbers_of_the_base_database(self):
        # 審査 #236 再々: 2026/p20260810_03 events 3-4 are 921 924 and an Amga (the base database had 916 946).
        # With the fix the 7/20 -> 8/27 hull-number pair goes and only the stated 8/10 -> 8/27 pair stays.
        import sqlite3
        import tempfile
        from pathlib import Path
        from jso import update
        with tempfile.TemporaryDirectory() as d:
            con = sqlite3.connect(update.working_db(Path(d) / "jso.sqlite"))
            units = con.execute("SELECT s.seq, u.hull_no, u.class_jp FROM sighting_units u JOIN sightings s USING(sighting_id) "
                                "WHERE s.release_id='2026/p20260810_03' AND s.seq IN (3, 4) ORDER BY s.seq, u.id").fetchall()
            c = con.cursor()
            raw, merged = build.load_passages(c)
            ps, alias, _ = build.dedupe(raw)
            for k, v in merged.items():
                alias[k] = alias.get(v, v)
            stated = build.ship_pairs(build.stated_pairs(c))
            pairs = build.hull_pairs(ps, stated, alias)
            con.close()
        self.assertEqual([u[1] for u in units], ["921", "924", None, "921", "924", None])
        self.assertIn("アムガ級", units[2][2])
        self.assertFalse([x for x in pairs if (x["out_date"], x["in_date"]) == ("2026-07-20", "2026-08-27")])
        self.assertTrue([x for x in stated if (x["out_date"], x["in_date"]) == ("2026-08-10", "2026-08-27")])

    def test_stated_pairs_are_written_with_the_rows_they_were_merged_into(self):
        pairs = [{"out_sighting": 1713, "in_sighting": 1723}, {"out_sighting": 5, "in_sighting": 6}]
        self.assertEqual(build.resolve_pairs(pairs, {1723: 1722, 1713: 1711}),
                         [{"out_sighting": 1711, "in_sighting": 1722}, {"out_sighting": 5, "in_sighting": 6}])


def row(sid, rid, date, strait, inferred=0, hulls="101", to="太平洋", dir="SE", pub="2025-03-01", nation="CN"):
    return dict(sighting_id=sid, release_id=rid, pub_date=pub, date=date, strait=strait, inferred=inferred, hulls=hulls,
                waters_to=to, dir=dir, nation=nation)


class Dedupe(unittest.TestCase):
    def test_inferred_row_near_a_stated_passage_in_the_same_release_is_dropped(self):
        rows = [row(1, "r1", "2025-03-01", "yonaguni_taiwan", inferred=1), row(2, "r1", "2025-03-02", "yonaguni_iriomote"),
                row(3, "r2", "2025-06-01", "miyako", inferred=1, hulls="999")]
        kept, alias, n = build.dedupe(rows)
        self.assertEqual([r["sighting_id"] for r in kept], [2, 3])
        self.assertEqual(n["inferred_near_stated"], 1)

    def test_inferred_row_far_from_stated_passages_is_kept(self):
        rows = [row(1, "r1", "2025-03-01", "yonaguni_taiwan", inferred=1), row(2, "r1", "2025-03-04", "yonaguni_iriomote"),
                row(3, "r2", "2025-03-01", "miyako")]  # another release does not count for A1
        kept, alias, n = build.dedupe(rows)
        self.assertEqual(sorted(r["sighting_id"] for r in kept), [1, 2, 3])
        self.assertEqual(n["inferred_near_stated"], 0)

    def test_repeat_in_a_later_release_keeps_the_earliest(self):
        rows = [row(5, "r9", "2025-03-02", "miyako", dir="E", pub="2025-03-20"),   # return release re-reports it
                row(4, "r8", "2025-03-01", "miyako", dir="SE", pub="2025-03-02"),
                row(6, "r9", "2025-03-01", "miyako", to="東シナ海", pub="2025-03-20")]  # other direction: kept
        kept, alias, n = build.dedupe(rows)
        self.assertEqual(sorted(r["sighting_id"] for r in kept), [4, 6])
        self.assertEqual(alias, {5: 4})

    def test_a_passage_after_going_back_through_the_strait_is_no_repeat(self):
        # 2024-01: 011 南西進 then back 北東進 on 1/22 (one release, two passages), 南西進 again on 1/24 (another release)
        rows = [dict(row(1, "r1", "2024-01-22", "tsushima", hulls="011", to="東シナ海", dir="SW", pub="2024-01-23"), seq=2),
                dict(row(2, "r1", "2024-01-22", "tsushima", hulls="011", to="日本海", dir="NE", pub="2024-01-23"), seq=3),
                dict(row(3, "r2", "2024-01-24", "tsushima", hulls="011", to="東シナ海", dir="SW", pub="2024-01-25"), seq=2)]
        kept, alias, n = build.dedupe(rows)
        self.assertEqual(sorted(r["sighting_id"] for r in kept), [1, 2, 3])
        self.assertEqual(alias, {})

    def test_repeat_beyond_two_days_or_through_another_strait_is_kept(self):
        rows = [row(4, "r8", "2025-03-01", "miyako", pub="2025-03-02"), row(5, "r9", "2025-03-04", "miyako", pub="2025-03-20"),
                row(6, "r9", "2025-03-01", "osumi", pub="2025-03-20")]
        kept, alias, n = build.dedupe(rows)
        self.assertEqual(sorted(r["sighting_id"] for r in kept), [4, 5, 6])
        self.assertEqual(n["repeated_in_later_release"], 0)

    def test_joint_release_repeat_is_removed_but_cn_and_ru_hulls_never_match(self):
        rows = [row(1, "r1", "2025-03-01", "tsushima", hulls="101 172", pub="2025-03-02", nation="CN"),
                row(2, "r2", "2025-03-01", "tsushima", hulls="101 172 548", pub="2025-03-10", nation="CNRU"),
                row(3, "r3", "2025-05-01", "tsushima", hulls="548", pub="2025-05-02", nation="RU"),
                row(4, "r4", "2025-05-02", "tsushima", hulls="548", pub="2025-05-03", nation="CN")]
        kept, alias, n = build.dedupe(rows)
        self.assertEqual(sorted(r["sighting_id"] for r in kept), [1, 3, 4])
        self.assertEqual(alias, {2: 1})


class MultiParagraph(unittest.TestCase):
    """2026/p20261202_01: 102 in the first paragraph, 117 and 546 in the second ("また、同日、…"), the same strait,
    day and direction. One passage row with all three ships (it kept only 102)."""
    TEXT = (
        "令和８年１２月２日\n統 合 幕 僚 監 部\n（お知らせ）\n中国海軍艦艇の動向について\n\n"
        "令和８年１２月１日（火）午前８時頃、海上自衛隊は、対馬（長崎県）の東約５０\nｋｍの海域において、同海域を南西進する"
        "中国海軍レンハイ級ミサイル駆逐艦（艦\n番号「１０２」）を確認した。\nその後、当該艦艇が対馬海峡を南西進し、東シナ海へ向けて"
        "航行したことを確認し\nた。\nまた、同日、午前１１時頃、海上自衛隊は、対馬（長崎県）の北東約９０ｋｍの海\n域において、"
        "同海域を南西進する中国海軍ルーヤンⅢ級ミサイル駆逐艦（艦番号「１\n１７」）及びジャンカイⅡ級フリゲート（艦番号「５４６」）"
        "の計２隻を確認した。\nその後、これらの艦艇が対馬海峡を南西進し、東シナ海へ向けて航行したことを確\n認した。\n"
        "なお、これらの艦艇は、１１月２６日（木）に対馬海峡を北東進したものと同一で\nある。\n")

    def test_ships_of_every_paragraph_are_kept(self):
        import shutil
        import sqlite3
        import tempfile
        from pathlib import Path
        from jso import update
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "jso.sqlite"
            shutil.copyfile(update.BASE_DB, db)
            con = sqlite3.connect(db)
            k = "2026/p20261202_01"
            update.apply(con, [dict(release_id=k, pub_date="2026-12-02", pages=1, text=self.TEXT,
                                    title="2026年12月02日 公表 中国海軍艦艇の動向について（レンハイ、ルーヤンⅢ、ジャンカイⅡ／対馬海峡南西進）")])
            sids = [r[0] for r in con.execute("SELECT sighting_id FROM sightings WHERE release_id=? ORDER BY seq", (k,))]
            rows, alias = build.load_passages(con.cursor())
            con.close()
        mine = [r for r in rows if r["release_id"] == k]
        self.assertEqual([(r["date"], r["strait"], r["hulls"], r["n_units"]) for r in mine],
                         [("2026-12-01", "tsushima", "102 117 546", 3)])
        self.assertIn("ジャンカイⅡ級フリゲート(546)", mine[0]["units"])
        # the sighting that carries "同一である" (the last one) points at the kept row
        self.assertEqual(alias.get(sids[-1], sids[-1]), mine[0]["sighting_id"])

    def test_merge_keeps_opposite_directions_apart(self):
        a = dict(sighting_id=1, release_id="r", strait="soya", date="2015-09-27", dir="E", waters_to="オホーツク海",
                 inferred=0, units="A(1)", hulls="1", n_units=1)
        b = dict(a, sighting_id=2, dir="W", waters_to="日本海", units="B(2)", hulls="2")
        self.assertEqual(build.passage_key(a) == build.passage_key(b), False)

    @staticmethod
    def ev(sid, strait, to, units, sentence, dir="SW", inferred=0, rid="r", date="2024-12-03", frm=None):
        return dict(sighting_id=sid, release_id=rid, nation="RU", pub_date=date, date=date, date_end=None, strait=strait,
                    strait_jp=strait, dir=dir, waters_from=frm, waters_to=to, inferred=inferred, activity=None,
                    n_units=len(units.split(" / ")), units=units, hulls=" ".join(build.HULL_RX.findall(units)) or None,
                    has_cv=0, has_aor=0, has_agi=0, has_sub=0, n_combat=0, linked_release=None, title="t", url="u",
                    sentence=sentence)

    def test_an_event_without_a_direction_joins_the_passage(self):
        # 審査 #236-2: 2024/p20241203_01 「…航行したことを確認したのは初めてである」 is no second passage.
        ev = self.ev
        rows, alias = build.group_rows([
            ev(2240, "yonaguni_iriomote", "東シナ海", "イングル級救難えい船 / キロ改級潜水艦",
               "その後、これらの艦艇が与那国島と西表島（沖縄県）との間の海域を北東進し、東シナ海へ向けて航行したことを確認した。", dir="NE"),
            ev(2241, "yonaguni_iriomote", None, "イングル級救難えい船 / キロ改級潜水艦",
               "なお、ロシア海軍の潜水艦が与那国島と西表島との間の海域を航行したことを確認したのは初めてである。", dir=None)])
        self.assertEqual([r["sighting_id"] for r in rows], [2240])
        self.assertEqual(alias, {2241: 2240})

    def test_a_first_sighting_of_ships_that_turned_back_is_dropped(self):
        # 審査 #236-2: 2022/p20220322_01: 535 seen heading SW near 対馬, then went down the strait, turned and came back north.
        ev = self.ev
        rows, alias = build.group_rows([
            ev(1295, "tsushima", "東シナ海", "ヴィシニャ級情報収集艦(535)",
               "3月20日（日）午前2時頃、海上自衛隊は、対馬の東北東約40kmの海域において、同海域を南西進するロシア海軍ヴィシニャ級情報収集艦を確認した。",
               date="2022-03-20"),
            ev(1296, "tsushima", "日本海", "ヴィシニャ級情報収集艦(535)",
               "その後、当該艦艇が対馬海峡を南下し、対馬の南西約70kmの海域において反転し、対馬海峡を北上して日本海へ向けて航行したことを確認した。",
               dir="S", date="2022-03-20")])
        self.assertEqual([r["sighting_id"] for r in rows], [1296])
        self.assertEqual(alias, {1295: 1296})

    def test_ships_of_a_first_sighting_counted_in_the_passage_are_kept(self):
        # 審査 #236 再々（任意）: 2023/p20231030_02 "これら計3隻" passed 奄美; 795 was named only in the first sighting
        ev = self.ev
        rows, alias = build.group_rows([
            ev(1868, "amami_yokoate", "太平洋", "ドンディアオ級情報収集艦(795)", "…横当島の南西約70kmの海域において…確認した。",
               dir="NE", inferred=1, date="2023-10-29"),
            ev(1869, "amami_yokoate", "太平洋", "レンハイ級ミサイル駆逐艦(101) / フチ級補給艦(903)", "…横当島の西約60kmの海域において…",
               dir="NE", inferred=1, date="2023-10-29"),
            dict(ev(1870, "amami_yokoate", "太平洋", "レンハイ級ミサイル駆逐艦(101) / フチ級補給艦(903)",
                    "その後、…これら計3隻の艦艇が奄美大島（鹿児島県）と横当島との間の海域を北東進し…", dir="NE", date="2023-10-29"),
                 n_units=3)])
        self.assertEqual([(r["sighting_id"], r["hulls"], r["n_units"]) for r in rows], [(1870, "101 795 903", 3)])

    def test_two_passages_the_other_way_stay_apart(self):
        ev = self.ev
        rows, _ = build.group_rows([
            ev(1, "soya", "オホーツク海", "スラバ級ミサイル巡洋艦(011)", "その後、当該艦艇が宗谷海峡を東進したことを確認した。", dir="E"),
            ev(2, "soya", "日本海", "ウダロイⅠ級駆逐艦(548)", "また、当該艦艇が宗谷海峡を西進したことを確認した。", dir="W")])
        self.assertEqual(sorted(r["sighting_id"] for r in rows), [1, 2])


class Stay(unittest.TestCase):
    def test_return_without_a_strait_is_not_a_stay(self):
        self.assertTrue(build.is_stay({"direction": "進出→帰投", "in_strait": "miyako"}))
        self.assertFalse(build.is_stay({"direction": "進出→帰投", "in_strait": None}))  # e.g. flight operations next day
        self.assertFalse(build.is_stay({"direction": "帰投→再進出", "in_strait": "miyako"}))
        self.assertFalse(build.is_stay({"direction": "不明", "in_strait": "miyako"}))

    def test_stated_link_to_a_passage_heading_further_out_is_onward_not_a_return(self):
        # 2026/p20261204: 339 at 与那国－西表 "is the same as" the 12/2 対馬 passage, heading further out.
        self.assertEqual(build.pair_direction("RU", "日本海", "東シナ海", "東シナ海", "太平洋"), "継続")
        self.assertEqual(build.pair_direction("RU", "日本海", "東シナ海", "東シナ海", "日本海"), "進出→帰投")
        self.assertEqual(build.pair_direction("CN", "太平洋", "東シナ海", "東シナ海", "太平洋"), "帰投→再進出")
        self.assertFalse(build.is_stay({"direction": "継続", "in_strait": "yonaguni_iriomote"}))

    def test_onward_stated_link_does_not_block_the_return(self):
        ps = [p(1, "2026-12-02", "339", "日本海", "東シナ海", nation="RU"),
              p(2, "2026-12-04", "339", "東シナ海", "太平洋", nation="RU"),
              p(3, "2027-01-20", "339", "太平洋", "東シナ海", nation="RU"),
              p(4, "2027-01-23", "339", "東シナ海", "日本海", nation="RU")]
        stated = [{"out_sighting": 1, "in_sighting": 2, "direction": "継続"}]
        self.assertEqual(sorted((x["out_sighting"], x["in_sighting"]) for x in build.hull_pairs(ps, stated)),
                         [(1, 4), (2, 3)])

    def test_a_stated_pair_on_the_way_home_is_not_a_stay(self):
        # 審査 #236-4: RU 2025-06-13 与那国 太平洋→東シナ海, then 06-15 対馬 東シナ海→日本海 (both homeward)
        self.assertEqual(build.pair_direction("RU", "太平洋", "東シナ海", "東シナ海", "日本海"), "帰投途中")
        self.assertEqual(build.pair_direction("RU", "太平洋", "東シナ海", "東シナ海", "太平洋"), "帰投→再進出")
        self.assertFalse(build.is_stay({"direction": "帰投途中", "in_strait": "tsushima"}))


class Direction(unittest.TestCase):
    def test_outbound_leg_heading_home_is_a_return_first(self):
        self.assertEqual(build.direction("CN", "太平洋(西)"), "進出→帰投")
        self.assertEqual(build.direction("CN", "東シナ海"), "帰投→再進出")
        self.assertEqual(build.direction("RU", "日本海"), "帰投→再進出")
        self.assertEqual(build.direction("RU", "オホーツク海"), "進出→帰投")

    def test_no_destination_or_same_basin_is_unknown(self):
        self.assertEqual(build.direction("CN", None), "不明")
        self.assertEqual(build.direction("CN", "東シナ海", "東シナ海"), "不明")
        self.assertEqual(build.direction("CN", "太平洋(東)", "太平洋(西)"), "不明")
        self.assertEqual(build.direction("CN", "太平洋", "東シナ海"), "進出→帰投")


class ReferencePoints(unittest.TestCase):
    def test_shiretoko_is_not_mapped_to_soya(self):
        import ast
        from pathlib import Path
        src = (Path(build.__file__).parent / "pipeline" / "jsoparse.py").read_text(encoding="utf-8")
        node = next(n for n in ast.parse(src).body if isinstance(n, ast.Assign)
                    and getattr(n.targets[0], "id", "") == "NEAR_STRAIT")
        near = ast.literal_eval(node.value)
        self.assertNotIn("知床岬", near)
        self.assertEqual(near["宗谷岬"], "soya")


if __name__ == "__main__":
    unittest.main()
