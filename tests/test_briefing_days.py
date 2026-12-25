import json
import os
import tempfile
import unittest

from briefing.days import keep_day


class Days(unittest.TestCase):
    def put(self, root, created, voice):
        with open(os.path.join(root, 'latest.json'), 'w', encoding='utf-8') as f:
            json.dump({'createdAt': created}, f)
        with open(os.path.join(root, 'latest.mp3'), 'wb') as f:
            f.write(voice)

    def test_day_in_japan_and_thirty_days(self):
        with tempfile.TemporaryDirectory() as root:
            days = os.path.join(root, 'days')
            os.makedirs(days)
            for name in ('2026-11-25.json', '2026-11-25.mp3', '2026-11-26.json', 'README.md'):
                open(os.path.join(days, name), 'w').close()
            self.put(root, 1798144229834, b'a')   # 2026-12-24T20:30Z = 12-25 の朝
            self.assertEqual(keep_day(root), '2026-12-25')
            self.assertEqual(sorted(os.listdir(days)), ['2026-11-26.json', '2026-12-25.json', '2026-12-25.mp3', 'README.md'])
            self.put(root, 1798144229834 + 7200000, b'b')   # 予備の回が作り直した
            keep_day(root)
            with open(os.path.join(days, '2026-12-25.mp3'), 'rb') as f:
                self.assertEqual(f.read(), b'b')


if __name__ == '__main__':
    unittest.main()
