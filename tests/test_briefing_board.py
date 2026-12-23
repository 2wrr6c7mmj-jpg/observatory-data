import csv
import datetime
import os
import tempfile
import unittest

from briefing import board as O
from briefing import script as T

DAY = datetime.date(2026, 12, 23)
SCRIPT = {'headline': '中国軍機11機が中間線越え', 'lines': [
    {'text': '台湾国防部は、中国軍機14機が台湾の周辺に出て、うち11機が中間線を越えたと発表しました。'},
    {'text': '軍機は中国の艦艇と合わせて戦備警戒の巡航を行いました。'}]}
ARTS = [{'title': '11架次共機越中線', 'summary': 'J-16 fighters', 'titleJa': ''}]


def rows(*rs, path='/nonexistent'):
    return O.rows_of({'rows': list(rs)}, SCRIPT, ARTS, DAY, path)


def daily(folder, last, n=30, value=lambda i: 3):
    p = os.path.join(folder, 'daily.csv')
    with open(p, 'w', encoding='utf-8', newline='') as f:
        w = csv.writer(f)
        w.writerow(['date', 'aircraft_total'])
        for i in range(n):
            w.writerow([(last - datetime.timedelta(days=n - 1 - i)).isoformat(), value(i)])
    return p


class Rows(unittest.TestCase):
    def test_good_rows_pass(self):
        got, why = rows({'k': '発表', 'v': '台湾国防部', 'cue': '台湾国防部'}, {'k': '中間線越え', 'v': '11', 'unit': '機', 'cue': '11機', 'hot': True})
        self.assertEqual(why, [])
        self.assertEqual(got[1], {'k': '中間線越え', 'v': '11', 'cue': '11機', 'unit': '機', 'hot': True})

    def test_bad_rows_are_dropped_and_the_rest_stay(self):
        bad = [{'k': '機数', 'v': '20', 'unit': '機', 'cue': '14機'},          # 文に無い数
               {'k': '機数', 'v': '11', 'unit': '隻', 'cue': '11機'},          # 単位が違う
               {'k': '艦', 'v': 'ニミッツ', 'cue': '艦艇'},                    # 文にも記事にも無い名前
               {'k': '発表', 'v': '台湾国防部', 'cue': '米軍'},                # 文に無い合図
               {'k': '発表', 'v': 'https://x', 'cue': '台湾'},
               {'k': '評価', 'v': '卑劣な行為', 'cue': '巡航'},
               {'k': 'あ' * 11, 'v': 'x', 'cue': '台湾'}, 'x', {'k': 1, 'v': 2}]
        got, why = rows(*bad, {'k': '機種', 'v': 'J-16', 'cue': '軍機'})
        self.assertEqual([r['v'] for r in got], ['J-16'])
        self.assertEqual(len(why), len(bad))

    def test_one_hot_row_and_five_rows(self):
        r = {'k': '機数', 'v': '14', 'unit': '機', 'cue': '14機', 'hot': True}
        got, why = rows(*[dict(r) for _ in range(7)])
        self.assertEqual((len(got), sum('hot' in x for x in got), len(why)), (O.ROWS_MAX, 1, 1))

    def test_not_a_list(self):
        self.assertEqual(O.rows_of({'rows': 'x'}, SCRIPT, ARTS, DAY), ([], []))
        self.assertEqual(O.rows_of({}, SCRIPT, ARTS, DAY), ([], []))


class Base(unittest.TestCase):
    def test_median_and_freshness(self):
        with tempfile.TemporaryDirectory() as d:
            p = daily(d, DAY - datetime.timedelta(days=1), value=lambda i: 40 if i < 5 else 3)
            got, why = rows({'k': '周辺の軍機', 'v': '14', 'unit': '機', 'cue': '14機'}, {'base': 'tw-aircraft'}, path=p)
            self.assertEqual(why, [])
            self.assertEqual((got[1]['v'], got[1]['cue']), ('1日 3機（30日の中央値）', '14機'))
            self.assertIn('CC BY 4.0', got[1]['note'])
            self.assertIsNone(O.base_tw_aircraft(DAY + datetime.timedelta(days=9), p), '古い集計からは出さない')
            self.assertIsNone(O.base_tw_aircraft(DAY, daily(d, DAY, n=10)), '日数が足りない')
        self.assertIsNone(O.base_tw_aircraft(DAY, '/nonexistent'))
        self.assertEqual(rows({'base': 'unknown'})[0], [])


class Anim(unittest.TestCase):
    def anim(self, **a):
        return O.anim_extra({'map': {'anim': dict({'kind': 'aircraft'}, **a)}}, SCRIPT)

    def test_counts_are_the_ones_read_out(self):
        self.assertEqual(self.anim(count=14, over=11, line='tw-median', cue='越えた'), ({'count': 14, 'over': 11, 'line': 'tw-median', 'cue': '越えた'}, []))
        got, why = self.anim(count=20, over=11, line='x', zone='tw-adiz', cue='無い語')
        self.assertEqual(got, {'zone': 'tw-adiz'})
        self.assertEqual(len(why), 4)
        self.assertEqual(self.anim(count=True)[0], {})
        self.assertEqual(O.anim_extra({}, SCRIPT), ({}, []))


class Times(unittest.TestCase):
    LINES = [{'start': 10.0, 'text': 'あいうえおかきくけこ'}, {'start': 20.3, 'text': 'さしすせそ'}]

    def test_time_of(self):
        self.assertEqual(O.time_of('か', self.LINES, 30), 15.0)
        self.assertEqual(O.time_of('さ', self.LINES, 30), 20.3)
        self.assertEqual(O.time_of('無', self.LINES, 30), 10.0)
        self.assertEqual(O.time_of(None, self.LINES, 30), 10.0)
        self.assertEqual(O.for_screen([{'k': 'a', 'v': 'b', 'cue': 'か'}], self.LINES, 30), [{'k': 'a', 'v': 'b', 'at': 15.0}])


class Length(unittest.TestCase):
    def test_three_sentences_only_for_the_hand_written(self):
        s = {'headline': '台湾の巡視艇が並ぶ', 'lines': [{'text': '台湾の海巡署は、新しい巡視艇を港に並べました。', 'sub': ''}] * 3}
        arts = [{'title': '台湾', 'summary': ''}]
        self.assertTrue(any('文の数' in w for w in T.verify(s, arts, [], [])[0]))
        self.assertEqual(T.verify(s, arts, [], [], lines_max=T.HAND_LINES_MAX, body_max=T.HAND_BODY_MAX)[0], [])


if __name__ == '__main__':
    unittest.main()
