"""feeds/snapshot.py：報道の一覧の静的な写し（形は /api/feeds と同じ、要約は SUMMARY_MAX 字まで）と、読み手の読み方。"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from feeds import snapshot as S

NOW = 1_800_000_000  # s
H = 3600_000


def feed(served=NOW * 1000, **extra):
    return {'records': [{'id': 'a', 'title': 'PLA Navy drills', 'summary': 'x' * 2000, 'source': 'usni'},
                        {'id': 'b', 'title': 'Coast Guard patrol', 'titleJa': '海警が巡視', 'source': 'twz', 'summary': '短い'},
                        {'id': 'c', 'title': 'No summary', 'source': 'cna'}],
            'sources': [{'id': 'usni', 'status': 'ok'}], 'servedAt': served, 'mode': 'connected', 'revision': 'r3',
            'translation': {'ready': 1}, **extra}


class Make(unittest.TestCase):
    def test_same_shape_short_summaries_and_new_translations(self):
        c = S.make(feed(), {'PLA Navy drills': '中国海軍が演習', 'Coast Guard patrol': '別の訳'})
        self.assertEqual(list(c), ['records', 'sources', 'servedAt', 'mode', 'revision', 'translation'])
        a, b, n = c['records']
        self.assertLessEqual(len(a['summary']), S.SUMMARY_MAX)
        self.assertTrue(a['summary'].endswith('…'))
        self.assertEqual((a['titleJa'], a['translation']), ('中国海軍が演習', 'machine'))
        self.assertEqual(b['titleJa'], '海警が巡視')       # the site's own translation stays
        self.assertEqual(b['summary'], '短い')
        self.assertNotIn('summary', n)
        self.assertEqual(json.loads(S.dumps(c)), c)       # the text is plain JSON

    def test_clip_at_a_space(self):
        text = ('word ' * 200).strip()
        out = S.clip(text, 100)
        self.assertLessEqual(len(out), 100)
        self.assertTrue(out.endswith('word…'))
        self.assertEqual(S.clip('short', 100), 'short')
        self.assertIsNone(S.clip(None))

    def test_no_records_or_no_time_makes_nothing(self):
        for f in ({}, {'records': []}, {'records': [{'id': 'a'}]}, feed(served=None), feed(served='x'), [], None):
            with self.subTest(f=f):
                self.assertIsNone(S.make(f))

    def test_one_record_per_line(self):
        text = S.dumps(S.make(feed()))
        self.assertEqual(sum(1 for ln in text.splitlines() if ln.startswith('{"id":')), 4)   # 3 records + 1 source


class Write(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'feeds' / 'latest.json'

    def test_written_and_never_replaced_by_an_older_copy(self):
        self.assertTrue(S.write(self.path, S.make(feed())))
        self.assertEqual(S.read(self.path)['servedAt'], NOW * 1000)
        self.assertFalse(S.write(self.path, S.make(feed(served=NOW * 1000 - H))))
        self.assertFalse(S.write(self.path, S.make(feed())))
        self.assertTrue(S.write(self.path, S.make(feed(served=NOW * 1000 + H))))
        self.assertEqual(sorted(os.listdir(self.path.parent)), ['latest.json'])   # no .tmp left


class Load(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'latest.json'

    def load(self, fetch, **kw):
        with mock.patch('sys.stderr'):
            return S.load(path=self.path, fetch=fetch, now=NOW, **kw)

    def site(self, *_):
        return feed(served=NOW * 1000, revision='site')

    def down(self, *_):
        raise OSError('quota')

    def test_fresh_copy_does_not_ask_the_site(self):
        S.write(self.path, S.make(feed(served=NOW * 1000 - H)))
        got, where = self.load(self.down)
        self.assertEqual((where, got['servedAt']), ('copy', NOW * 1000 - H))

    def test_old_copy_asks_the_site(self):
        S.write(self.path, S.make(feed(served=NOW * 1000 - 3 * H)))
        got, where = self.load(self.site)
        self.assertEqual((where, got['revision']), ('site', 'site'))
        got, where = self.load(self.site, max_age_h=4)
        self.assertEqual(where, 'copy')

    def test_site_down_falls_back_to_the_old_copy(self):
        S.write(self.path, S.make(feed(served=NOW * 1000 - 5 * H)))
        self.assertEqual(self.load(self.down)[1], 'old copy')
        self.assertEqual(self.load(lambda *_: {'records': []})[1], 'old copy')

    def test_no_copy(self):
        self.assertEqual(self.load(self.site)[1], 'site')
        with self.assertRaises(RuntimeError):
            self.load(self.down)


if __name__ == '__main__':
    unittest.main()
