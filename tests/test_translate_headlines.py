import json
import os
import tempfile
import unittest
import urllib.error
from unittest import mock

from translate import headlines as H
from translate.headlines import pending_titles, valid

NOW = 1_800_000_000_000  # ms
DAY = 86400000


class PendingTitles(unittest.TestCase):
    def test_selects_untranslated_newest_first(self):
        recs = [
            {'title': 'Old one', 'source': 'usni', 'publishedAt': 1},
            {'title': 'New one', 'source': 'usni', 'publishedAt': 5},
            {'title': 'New one', 'source': 'twz', 'publishedAt': 4},
            {'title': 'Has ja', 'source': 'usni', 'titleJa': '訳あり', 'publishedAt': 3},
            {'title': '防衛省の発表', 'source': 'x', 'publishedAt': 2},
            {'title': 'NHK item', 'source': 'nhk', 'publishedAt': 2},
            {'title': '解放军海军舰艇编队', 'source': 'ecns', 'publishedAt': 0},
        ]
        self.assertEqual(pending_titles(recs), ['New one', 'Old one', '解放军海军舰艇编队'])

    def test_east_asia_and_military_first(self):
        recs = [
            {'title': 'World news', 'source': 'bbc', 'publishedAt': 9, 'category': 'diplomacy'},
            {'title': 'Drone strike', 'source': 'aj', 'publishedAt': 5, 'category': 'conflict'},
            {'title': '國防部記者會', 'source': 'cna', 'publishedAt': 1, 'scope': 'TW', 'category': 'military'},
        ]
        self.assertEqual(pending_titles(recs), ['國防部記者會', 'Drone strike', 'World news'])

    def test_valid(self):
        self.assertTrue(valid('PLA Navy drills', '中国海軍が演習'))
        self.assertFalse(valid('PLA Navy drills', 'PLA Navy drills'))
        self.assertFalse(valid('abc', ''))
        self.assertFalse(valid('解放军', '解放军'))


def answer(pairs):
    """The model's message content for [(n, ja), ...]."""
    return json.dumps({'items': [{'n': n, 'ja': ja} for n, ja in pairs]}, ensure_ascii=False)


class FakeModel:
    """Stands in for the model server: answers each numbered title from ``table``."""

    def __init__(self, table, reverse=False, fail=False):
        self.table, self.reverse, self.fail, self.calls = table, reverse, fail, 0

    def __call__(self, server, body):
        self.calls += 1
        if self.fail:
            raise OSError('connection refused')
        text = body['messages'][1]['content']
        numbered = json.loads(text[text.index('\n') + 1:])
        pairs = [(x['n'], self.table[x['title']]) for x in numbered]
        return answer(pairs[::-1] if self.reverse else pairs)


class MatchBatch(unittest.TestCase):
    TITLES = ['PLA Navy drills', 'Coast Guard patrol', 'Pentagon budget']

    def test_taken_by_number_not_by_position(self):
        got = H.match_batch(self.TITLES, answer([(3, '米国防総省の予算'), (1, '中国海軍が演習'), (2, '海警が巡視')]))
        self.assertEqual(got, ['中国海軍が演習', '海警が巡視', '米国防総省の予算'])

    def test_missing_repeated_and_out_of_range_numbers_are_not_used(self):
        got = H.match_batch(self.TITLES, answer([(1, '中国海軍が演習'), (1, '海警が巡視'), (4, '米国防総省の予算'), (0, 'x')]))
        self.assertEqual(got, [None, None, None])
        got = H.match_batch(self.TITLES, answer([(2, '海警が巡視'), ('3', '米国防総省の予算')]))
        self.assertEqual(got, [None, '海警が巡視', '米国防総省の予算'])

    def test_number_of_another_headline_means_a_swap(self):
        titles = ['Type 055 destroyer sails', 'Unit 1105 returns', 'PLA Navy drills']
        got = H.match_batch(titles, answer([(1, '第1105部隊が帰還'), (2, '055型駆逐艦が出航'), (3, '中国海軍が演習')]))
        self.assertEqual(got, [None, None, '中国海軍が演習'])
        # numbers of the headline itself (also full-width, with separators) are fine
        got = H.match_batch(['10,000 troops', 'F-35 crash'], answer([(1, '兵１００００人'), (2, 'F-35が墜落')]))
        self.assertEqual(got, ['兵１００００人', 'F-35が墜落'])

    def test_short_or_rewritten_numbers_are_not_taken_for_a_swap(self):
        cases = [
            # one- and two-digit numbers are too common: "2" and "25" also appear in the other headlines
            (['Two sailors injured in fire', '2 carriers sail', '25th Infantry Division arrives'],
             ['水兵2人が火災で負傷', '空母2隻が出航', '第25歩兵師団が到着']),
            # 100,000 written as 10万 (a "10" of another headline is not a sign of a swap)
            (['100,000 drones ordered', 'Top 10 warships'], ['無人機10万機を発注', '軍艦トップ10']),
            # a number in words: digits in its translation are not checked
            (['One hundred fifty jets', 'Exercise 150 ends'], ['ジェット機150機', '演習150が終了']),
            (['一百五十架次', 'Unit 150 deploys'], ['150機', '第150部隊が展開']),
        ]
        for titles, ja in cases:
            with self.subTest(titles=titles):
                got = H.match_batch(titles, answer(list(enumerate(ja, 1))))
                self.assertEqual(got, ja)

    def test_unusable_answer(self):
        for content in ('not json', '[]', '{"ja": ["a", "b", "c"]}', '{"items": "x"}', None):
            self.assertIsNone(H.match_batch(self.TITLES, content), content)


class Main(unittest.TestCase):
    TABLE = {'PLA Navy drills': '中国海軍が演習', 'Coast Guard patrol': '海警が巡視', 'Pentagon budget': '米国防総省の予算'}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = tmp.name
        self.cache_path = os.path.join(self.out, 'cache.json')
        self.pub_path = os.path.join(self.out, 'headlines-ja.json')

    def feed(self, titles):
        return {'records': [{'title': t, 'source': 'usni', 'publishedAt': 100 - i} for i, t in enumerate(titles)]}

    def run_main(self, feed, model, now=NOW):
        with mock.patch.object(H, 'get_json', return_value=feed), mock.patch.object(H, 'chat', model), \
                mock.patch.object(H.time, 'time', return_value=now / 1000), mock.patch('builtins.print'):
            return H.main(['--out', self.out, '--model', 'm'])

    def read(self, path):
        with open(path, encoding='utf-8') as f:
            return json.load(f)

    def files(self):
        out = []
        for path in (self.cache_path, self.pub_path):
            with open(path, 'rb') as f:
                out.append(f.read())
        return tuple(out)

    def write_existing(self):
        H.write(self.cache_path, {'items': {
            H.key('Pentagon budget'): {'o': 'Pentagon budget', 't': '米国防総省の予算', 'seen': NOW - 5 * DAY},
            H.key('Old seen'): {'o': 'Old seen', 't': '古い訳', 'seen': NOW - 29 * DAY},
            H.key('Expired'): {'o': 'Expired', 't': '期限切れ', 'seen': NOW - 31 * DAY},
        }})
        H.write(self.pub_path, {'updatedAt': 1, 'model': 'm', 'pending': 1,
                                'items': [{'original': 'Pentagon budget', 'translated': '米国防総省の予算'}]})
        return self.files()

    def test_translates_publishes_and_prunes_the_cache(self):
        self.write_existing()
        model = FakeModel(self.TABLE, reverse=True)  # answers out of order: matched by number
        self.assertEqual(self.run_main(self.feed(['PLA Navy drills', 'Coast Guard patrol', 'Pentagon budget']), model), 0)
        self.assertEqual(model.calls, 1)  # only the two titles not in the cache, in one batch
        cache = self.read(self.cache_path)['items']
        self.assertNotIn(H.key('Expired'), cache)  # unseen for more than 30 days
        self.assertEqual(cache[H.key('Old seen')]['seen'], NOW - 29 * DAY)  # kept, not refreshed
        self.assertEqual(cache[H.key('Pentagon budget')]['seen'], NOW)  # still pending: refreshed
        self.assertEqual(cache[H.key('Coast Guard patrol')], {'o': 'Coast Guard patrol', 't': '海警が巡視', 'seen': NOW})
        pub = self.read(self.pub_path)
        self.assertEqual((pub['updatedAt'], pub['model'], pub['pending']), (NOW, 'm', 3))
        # only the titles the site still lacks, in the feed's order (not "Old seen")
        self.assertEqual(pub['items'], [{'original': t, 'translated': self.TABLE[t]}
                                        for t in ['PLA Navy drills', 'Coast Guard patrol', 'Pentagon budget']])
        self.assertEqual(sorted(os.listdir(self.out)), ['cache.json', 'headlines-ja.json'])  # no .tmp left

    def test_published_items_are_capped(self):
        titles = [f'Headline number {i}' for i in range(H.PUBLISH_MAX + 5)]
        H.write(self.cache_path, {'items': {H.key(t): {'o': t, 't': f'見出し{i}', 'seen': NOW} for i, t in enumerate(titles)}})
        self.assertEqual(self.run_main(self.feed(titles), FakeModel({})), 0)
        self.assertEqual(len(self.read(self.pub_path)['items']), H.PUBLISH_MAX)

    def test_feed_without_records_keeps_the_published_files(self):
        before = self.write_existing()
        for feed in ({}, {'records': []}, {'records': None}, {'records': ['x']}, [], {'error': 'down'}):
            with self.subTest(feed=feed):
                model = FakeModel(self.TABLE)
                self.assertNotEqual(self.run_main(feed, model), 0)
                self.assertEqual(model.calls, 0)
                self.assertEqual(self.files(), before)

    def test_unreadable_feed_keeps_the_published_files(self):
        before = self.write_existing()
        with mock.patch.object(H, 'get_json', side_effect=ValueError('not JSON')), mock.patch('builtins.print'):
            self.assertNotEqual(H.main(['--out', self.out]), 0)
        self.assertEqual(self.files(), before)

    def test_all_batches_failing_keeps_the_published_files(self):
        before = self.write_existing()
        titles = [f'Headline {chr(65 + i)}' for i in range(H.BATCH + 3)]  # two batches
        for model in (FakeModel({}, fail=True), lambda server, body: 'not json',
                      lambda server, body: '{"items": "x"}'):
            with self.subTest(model=model):
                self.assertEqual(self.run_main(self.feed(titles), model), 1)
                self.assertEqual(self.files(), before)

    def test_one_failed_batch_does_not_stop_the_rest(self):
        titles = [f'Headline {chr(65 + i)}' for i in range(H.BATCH + 2)]
        table = {t: f'見出し{t[-1]}' for t in titles}
        model = FakeModel(table)
        calls = []

        def flaky(server, body):
            calls.append(1)
            if len(calls) == 1:
                raise TimeoutError('timed out')
            return model(server, body)
        self.assertEqual(self.run_main(self.feed(titles), flaky), 0)
        pub = self.read(self.pub_path)
        self.assertEqual([x['original'] for x in pub['items']], titles[H.BATCH:])

    def test_swapped_answers_are_not_cached(self):
        titles = ['Unit 1105 returns', 'Type 055 destroyer sails', 'Coast Guard patrol']
        model = lambda server, body: answer([(1, '055型駆逐艦が出航'), (2, '第1105部隊が帰還'), (3, '海警が巡視')])
        self.assertEqual(self.run_main(self.feed(titles), model), 0)
        self.assertEqual([v['o'] for v in self.read(self.cache_path)['items'].values()], ['Coast Guard patrol'])

    def test_dropped_translations_are_not_a_failure(self):
        # the only new headline cannot be translated (the answer equals the original, so valid() drops it):
        # the run still writes (seen refreshed, expired entries pruned) and ends with 0, not 1 every hour
        self.write_existing()
        for model in (lambda server, body: answer([(1, 'HIMARS')]), lambda server, body: answer([(1, 'not japanese')])):
            with self.subTest(model=model):
                self.assertEqual(self.run_main(self.feed(['HIMARS', 'Pentagon budget']), model), 0)
                cache = self.read(self.cache_path)['items']
                self.assertNotIn(H.key('HIMARS'), cache)
                self.assertNotIn(H.key('Expired'), cache)
                self.assertEqual(cache[H.key('Pentagon budget')]['seen'], NOW)
                pub = self.read(self.pub_path)
                self.assertEqual((pub['updatedAt'], pub['pending'], pub['items']),
                                 (NOW, 2, [{'original': 'Pentagon budget', 'translated': '米国防総省の予算'}]))


class Names(unittest.TestCase):
    """聯合ニュースの「李대통령」（李は互換漢字 U+F9E1）が「文在寅大統領」と訳されていた（2026-12-04 に 3 件）。"""
    YONHAP = '李대통령 "韓, 대체불가 무역강국으로 우뚝…실용국익외교 지속"'

    def test_compatibility_ideographs_are_folded_for_the_model(self):
        self.assertEqual(H.plain(self.YONHAP)[0], '李')
        self.assertEqual(H.plain('Pentagon budget'), 'Pentagon budget')

    def test_a_name_the_headline_does_not_have_is_refused(self):
        self.assertFalse(valid(self.YONHAP, '文在寅大統領「韓国、代替不可能な貿易強国として立つ」'))
        self.assertTrue(valid(self.YONHAP, '李大統領「韓国、代替不可能な貿易強国として立つ」'))
        self.assertTrue(valid('문재인 전 대통령, 평산 책방서 강연', '文在寅前大統領、平山の書店で講演'))
        self.assertTrue(valid('文대통령 비서실장 출신 인사 출마', '文在寅元大統領の秘書室長出身の人物が出馬'))
        self.assertFalse(valid('Former South Korean president speaks', '尹錫悦前大統領が発言'))
        self.assertTrue(valid("Seoul court reduces Yoon's jail sentence to 23 years", 'ソウルの裁判所、尹錫悦被告の刑を23年に減刑'))
        self.assertTrue(valid('濫權、通敵兩罪合併計算 尹錫悅無人機案二審減刑至23年', '職権乱用と利敵の2罪 尹錫悦氏の無人機事件、二審で23年に減刑'))
        self.assertFalse(valid('Xi backs Seoul’s push for US-North Korea dialogue', '習近平氏が李明博氏との会談で米朝対話を支持'))
        # the short forms in a translation count as naming the person
        self.assertFalse(valid('\uf9e1, 푸틴과 취임 후 첫 대면', '文大統領、プーチン氏と就任後初対面'))
        self.assertFalse(valid('South Korea’s dilemma over Kim’s China trip', '韓国の文大統領の中国訪問のジレンマ'))
        self.assertTrue(valid('\uf9e1, 푸틴과 취임 후 첫 대면', '李大統領、プーチン氏と就任後初対面'))
        # a lone 尹 or 文 inside Korean text, and 윤 전 대통령, name the person; 文 in a Chinese word does not
        self.assertTrue(valid('“\uf9e1가 尹탄핵 반대” 내분', '「李氏が尹錫悦弾劾に反対」内紛'))
        self.assertTrue(valid('윤 전 대통령 재판 출석', '尹前大統領が裁判に出廷'))
        self.assertTrue(valid('文 정부 때 결정', '文政権の時の決定'))
        self.assertFalse(valid('國防部公布文件', '国防部が文大統領の文書を公表'))
        self.assertTrue(valid('Мун Чжэ Ин выступил', '文在寅氏が演説'))
        self.assertTrue(valid('蔣萬安：蔡英文任內核定', '蒋万安氏「蔡英文政権の時に決定」'))

    def test_the_model_gets_the_folded_title_and_the_key_stays_the_original(self):
        sent = []

        def model(server, body):
            text = body['messages'][1]['content']
            numbered = json.loads(text[text.index('\n') + 1:])
            sent.extend(x['title'] for x in numbered)
            return answer([(x['n'], '李大統領「貿易強国」') for x in numbered])

        with tempfile.TemporaryDirectory() as out:
            feed = {'records': [{'title': self.YONHAP, 'source': 'yonhap', 'scope': 'KR', 'publishedAt': 1}]}
            with mock.patch.object(H, 'get_json', return_value=feed), mock.patch.object(H, 'chat', model), \
                    mock.patch.object(H.time, 'time', return_value=NOW / 1000), mock.patch('builtins.print'):
                self.assertEqual(H.main(['--out', out, '--model', 'm']), 0)
            self.assertEqual(sent, [H.plain(self.YONHAP)])
            with open(os.path.join(out, 'headlines-ja.json'), encoding='utf-8') as f:
                self.assertEqual(json.load(f)['items'], [{'original': self.YONHAP, 'translated': '李大統領「貿易強国」'}])

    def test_saved_wrong_names_are_translated_again(self):
        with tempfile.TemporaryDirectory() as out:
            H.write(os.path.join(out, 'cache.json'), {'items': {
                H.key(self.YONHAP): {'o': self.YONHAP, 't': '文在寅大統領「貿易強国」', 'seen': NOW - DAY}}})
            feed = {'records': [{'title': self.YONHAP, 'source': 'yonhap', 'scope': 'KR', 'publishedAt': 1}]}
            model = FakeModel({H.plain(self.YONHAP): '李大統領「貿易強国」'})
            with mock.patch.object(H, 'get_json', return_value=feed), mock.patch.object(H, 'chat', model), \
                    mock.patch.object(H.time, 'time', return_value=NOW / 1000), mock.patch('builtins.print'):
                self.assertEqual(H.main(['--out', out, '--model', 'm']), 0)
            self.assertEqual(model.calls, 1)
            with open(os.path.join(out, 'cache.json'), encoding='utf-8') as f:
                self.assertEqual(json.load(f)['items'][H.key(self.YONHAP)]['t'], '李大統領「貿易強国」')




class Tidy(unittest.TestCase):
    def test_chinese_forms_names_and_korean_tags_become_japanese(self):
        self.assertEqual(H.tidy(' [兩岸]國防部：川普と習近平が會談 '), '［両岸］国防部：トランプと習近平が会談')
        self.assertEqual(H.tidy('美军舰通过台灣海峽'), '美軍艦通過台湾海峡')
        self.assertEqual(H.tidy('[속보] 尹前大統領に判決（종합）'), '［速報］ 尹前大統領に判決（総合）')
        # names that keep their old form in Japanese stay
        self.assertEqual(H.tidy('澤田氏、廣島へ'), '澤田氏、廣島へ')

    def test_hangul_or_a_character_japanese_does_not_use_is_refused(self):
        self.assertTrue(H.foreign('국힘が反発'))
        self.assertTrue(H.foreign('他们が反発'))
        self.assertFalse(H.foreign('国民の力が反発'))
        self.assertFalse(valid('국힘 반발', '국힘が反発'))
        self.assertTrue(valid('국힘 반발', '国民の力が反発'))

    def test_a_copy_of_a_chinese_headline_is_not_a_translation(self):
        self.assertFalse(valid('美国军舰通过台湾海峡', '美国軍艦通過台湾海峡'))
        self.assertTrue(valid('美国军舰通过台湾海峡', '米軍艦が台湾海峡を通過'))


    def test_a_head_label_dropped_by_the_model_is_put_back(self):
        self.assertEqual(H.labelled('[쇼츠] 美, 日 요청 거부', '米、日本の要請を拒否'), '［ショート動画］米、日本の要請を拒否')
        self.assertEqual(H.labelled('[國際] 克里姆林宮警告', '［国際］クレムリンが警告'), '［国際］クレムリンが警告')
        self.assertEqual(H.labelled('[政治] 投票', '[政治] 投票用紙に書き込み'), '［政治］投票用紙に書き込み')
        # a label the list does not know keeps the model's wording, in full-width brackets
        self.assertEqual(H.labelled('[北韓單信] 黨細胞', '[北朝鮮短信] 党細胞'), '［北朝鮮短信］党細胞')
        self.assertEqual(H.labelled('Kim visits plant', '金総書記が工場視察'), '金総書記が工場視察')
        self.assertEqual(H.labelled('國防支出攀升 顧立雄：編特別預算', '［国防］国防費増額 顧立雄：特別予算を編成'),
                         '国防費増額 顧立雄：特別予算を編成')  # a label the headline does not have
        # written once when the model used other brackets
        self.assertEqual(H.labelled('[國際] 克里姆林宮警告', '【国際】クレムリンが警告'), '［国際］クレムリンが警告')
        self.assertEqual(H.labelled('[속보] 판결', '〔速報〕判決'), '［速報］判決')

    def test_names_written_in_jis_x_0213_kanji_are_kept(self):
        for t in ('深圳でAPEC首脳会議', '傅崐萁氏が訪米', '資格剝奪', '李在明大統領'):
            self.assertFalse(H.foreign(H.tidy(t)), t)
        self.assertEqual(H.tidy('吳氏が調查'), '呉氏が調査')
        self.assertEqual(H.tidy('\uf9e1在明大統領'), '李在明大統領')  # compatibility ideograph (Yonhap)
        self.assertFalse(H.foreign('髙橋氏が会見'))
        self.assertEqual(H.tidy('步兵が每日'), '歩兵が毎日')

    def test_simplified_forms_in_jis_x_0213_are_still_refused(self):
        for t in ('［両岸］陳吉宁被査落馬', '外交部盼摒弃政治考量', '幫助', '呼籲停火', '筹備'):
            self.assertTrue(H.foreign(H.tidy(t)), t)

    def test_a_chinese_headline_copied_in_kanji_alone_is_not_a_translation(self):
        self.assertFalse(valid('中共19機艦擾台 國軍嚴密監控應處', '中共19機艦擾台 国軍厳密監視応処'))
        self.assertTrue(valid('中共19機艦擾台 國軍嚴密監控應處', '中国軍機19機が台湾周辺で活動　国軍が監視'))
        self.assertTrue(valid('PLA drills near Taiwan', '台湾周辺演習'))  # not a Chinese headline: kanji alone is fine
        # a few Latin letters do not make a Chinese headline something else
        self.assertFalse(valid('DeepSeek設AI三級風險評估與倫理委員會', 'DeepSeek設AI三級風険評估与倫理委員会'))

    def test_a_second_label_the_model_kept_is_not_lost(self):
        self.assertEqual(H.labelled('[속보][단독] 판결', '［独自］判決'), '［速報］［独自］判決')
        # the model's own words for the label are one label, not two
        self.assertEqual(H.labelled('[쇼츠] 美 거부', '[ショツ] 米が拒否'), '［ショート動画］米が拒否')
        self.assertEqual(H.labelled('[단독] 판결', '【独占】判決'), '［独自］判決')
        self.assertEqual(H.labelled('[속보][단독] 판결', '［速報］判決'), '［速報］判決')
        self.assertEqual(H.labelled('[國際] 路透：俄船隊折返', '国際：ロイター、ロシア船団が引き返す'), '［国際］ロイター、ロシア船団が引き返す')
        self.assertEqual(H.labelled('[Vantage Point] Who pays', '［展望］誰が払うのか'), '［展望］誰が払うのか')

    def test_place_and_personal_names_outside_shift_jis_are_kept(self):
        for t in ('漳州で演習', '大埕湾に上陸艦', '龔明鑫経済部長', '莆田の港', '林郁婷選手', '閩南語', '塡補', '鷗外'):
            self.assertFalse(H.foreign(t), t)
        for t in ('你が知る', '中国の嗎', '陥阱に', '水壩が決壊'):
            self.assertTrue(H.foreign(t), t)


def http_error(code):
    return urllib.error.HTTPError('https://observatory-watch.pages.dev/api/maintenance/translations', code, 'x', {}, None)


class Push(unittest.TestCase):
    """--push: the untranslated headlines come from the site and the translations go back to it at once."""
    TABLE = Main.TABLE
    setUp, feed, read = Main.setUp, Main.feed, Main.read

    def run_push(self, site_answers, model, token='secret', extra=()):
        calls = []

        def site_call(url, tok, body=None, timeout=60):
            calls.append((url, tok, body))
            answer = site_answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

        token_file = os.path.join(self.out, 'token')
        with open(token_file, 'w') as f:
            f.write(token)
        feed = self.feed(['Pentagon budget'])
        with mock.patch.object(H, 'site_call', site_call), mock.patch.object(H, 'get_json', return_value=feed) as get, \
                mock.patch.object(H, 'chat', model), mock.patch.object(H.time, 'time', return_value=NOW / 1000), \
                mock.patch.object(H.time, 'sleep'), mock.patch.dict(os.environ, {'UPKEEP_TOKEN_FILE': token_file}), \
                mock.patch('builtins.print'):
            code = H.main(['--out', self.out, '--model', 'm', '--push', *extra])
        return code, calls, get.called

    def test_translations_of_the_site_headlines_are_sent_back(self):
        waiting = {'records': [{'title': 'PLA Navy drills', 'source': 'usni', 'publishedAt': 2},
                               {'title': 'Coast Guard patrol', 'source': 'usni', 'publishedAt': 1}]}
        code, calls, feed_read = self.run_push([waiting, {'task': 'translation-push:2', 'saved': 2}], FakeModel(self.TABLE))
        self.assertEqual(code, 0)
        self.assertFalse(feed_read)
        self.assertEqual([c[1] for c in calls], ['secret', 'secret'])
        self.assertTrue(calls[0][0].endswith('/api/maintenance/translations') and calls[0][2] is None)
        self.assertEqual(calls[1][2], {'items': [{'original': 'PLA Navy drills', 'translated': '中国海軍が演習'},
                                                 {'original': 'Coast Guard patrol', 'translated': '海警が巡視'}]})
        self.assertEqual(len(self.read(self.pub_path)['items']), 2)

    def test_a_busy_site_is_asked_again(self):
        waiting = {'records': [{'title': 'PLA Navy drills', 'source': 'usni', 'publishedAt': 2}]}
        code, calls, _ = self.run_push([waiting, {'task': 'busy', 'saved': 0}, {'task': 'translation-push:1', 'saved': 1}],
                                       FakeModel(self.TABLE))
        self.assertEqual((code, len(calls)), (0, 3))

    def test_a_site_that_refuses_the_token_falls_back_to_the_feed(self):
        code, calls, feed_read = self.run_push([http_error(401)], FakeModel(self.TABLE))
        self.assertEqual(code, 0)
        self.assertTrue(feed_read)
        self.assertEqual(len(calls), 1)  # nothing is sent to a site that refused the token
        self.assertEqual(self.read(self.pub_path)['items'], [{'original': 'Pentagon budget', 'translated': '米国防総省の予算'}])

    def test_without_a_token_the_site_is_not_asked(self):
        code, calls, feed_read = self.run_push([], FakeModel(self.TABLE), token='')
        self.assertEqual((code, calls, feed_read), (0, [], True))

    def test_nothing_waiting_writes_nothing(self):
        code, calls, feed_read = self.run_push([{'records': []}], FakeModel(self.TABLE))
        self.assertEqual((code, len(calls), feed_read), (0, 1, False))
        self.assertFalse(os.path.exists(self.pub_path))

    def test_site_only_tells_a_refusal_from_a_passing_failure(self):
        for answer, code in ((http_error(401), 4), (http_error(404), 4), (http_error(503), 3), (OSError('reset'), 3)):
            got, calls, feed_read = self.run_push([answer], FakeModel(self.TABLE), extra=('--site-only',))
            self.assertEqual((got, len(calls), feed_read), (code, 1, False), answer)
        got, calls, _ = self.run_push([], FakeModel(self.TABLE), token='', extra=('--site-only',))
        self.assertEqual((got, calls), (4, []))

    def test_a_5xx_is_sent_again_and_a_failed_save_is_not_counted(self):
        waiting = {'records': [{'title': 'PLA Navy drills', 'source': 'usni', 'publishedAt': 2}]}
        code, calls, _ = self.run_push([waiting, http_error(503), {'task': 'translation-push:1', 'saved': 1}],
                                       FakeModel(self.TABLE))
        self.assertEqual((code, len(calls)), (0, 3))
        with mock.patch.object(H, 'site_call', return_value={'task': 'failed:translation-push', 'saved': 0}), \
                mock.patch('builtins.print'):
            self.assertIsNone(H.push('https://observatory-watch.pages.dev', 't', [{'original': 'a', 'translated': 'あ'}]))
        with mock.patch.object(H, 'site_call', side_effect=http_error(400)) as call, mock.patch('builtins.print'):
            self.assertIsNone(H.push('https://observatory-watch.pages.dev', 't', [{'original': 'a', 'translated': 'あ'}]))
        self.assertEqual(call.call_count, 1)  # a 4xx is not sent again

    def test_a_site_address_that_is_not_the_site_is_a_refusal(self):
        with mock.patch('builtins.print'):
            self.assertEqual(H.waiting_records('https://example.com', 'secret'), (None, True))

    def test_a_redirect_is_not_followed(self):
        handler = H.NoRedirect()
        self.assertIsNone(handler.redirect_request(None, None, 302, 'Found', {}, 'https://example.com/'))

    def test_the_token_goes_to_the_site_only(self):
        for url in ('https://example.com/api/maintenance/translations', 'http://observatory-watch.pages.dev/x',
                    'https://observatory-watch.pages.dev.example.com/x'):
            with self.assertRaises(ValueError):
                H.site_call(url, 'secret')


class Misses(unittest.TestCase):
    """A headline whose translation was refused waits before it is tried again, so it does not take every round."""
    TABLE = Main.TABLE
    setUp, feed, read, run_main = Main.setUp, Main.feed, Main.read, Main.run_main

    def test_a_refused_headline_waits_one_hour_then_six(self):
        feed = self.feed(['PLA Navy drills'])
        model = FakeModel({'PLA Navy drills': '국힘が演習'})  # hangul: refused
        self.run_main(feed, model)
        self.assertEqual(model.calls, 1)
        self.run_main(feed, model, now=NOW + 30 * 60 * 1000)
        self.assertEqual(model.calls, 1)  # not yet
        self.run_main(feed, model, now=NOW + 61 * 60 * 1000)
        self.assertEqual(model.calls, 2)
        self.run_main(feed, model, now=NOW + 3 * 3600 * 1000)
        self.assertEqual(model.calls, 2)  # the second wait is six hours
        good = FakeModel(self.TABLE)
        self.run_main(feed, good, now=NOW + 8 * 3600 * 1000)
        cache = self.read(self.cache_path)
        self.assertEqual(cache['items'][H.key('PLA Navy drills')]['t'], '中国海軍が演習')
        self.assertEqual(cache['misses'], {})

    def test_saved_translations_get_the_character_fixes(self):
        H.write(self.cache_path, {'items': {H.key('Customs'): {'o': 'Customs', 't': '海關が検査', 'seen': NOW}}})
        self.run_main(self.feed(['Customs']), FakeModel({}))
        self.assertEqual(self.read(self.pub_path)['items'], [{'original': 'Customs', 'translated': '海関が検査'}])


class Glossary(unittest.TestCase):
    def test_the_file_loads_and_every_term_has_a_form(self):
        self.assertGreater(len(H.GLOSSARY), 100)
        for pattern, src, ja in H.GLOSSARY:
            self.assertTrue(src.strip() and ja.strip(), src)

    def test_hints_for_the_terms_in_the_batch_only(self):
        hints = H.glossary_hints(['Russian invaders drop seven guided aerial bombs on Kherson CHP plant',
                                  '[政治] 立陶宛部長稱設台灣代表處是錯誤'])
        self.assertEqual(hints, ['Kherson→ヘルソン', '立陶宛→リトアニア'])
        self.assertEqual(H.glossary_hints(['PLA Navy drills']), [])

    def test_latin_terms_match_whole_words_in_any_case(self):
        self.assertEqual(H.glossary_hints(['DPRK fires missiles']), [])
        self.assertEqual(H.glossary_hints(['kyiv says']), ['kyiv→キーウ'])
        self.assertEqual(len(H.glossary_hints(['DPR reports strike'])), 1)

    def test_terms_that_are_part_of_another_word_are_left(self):
        self.assertEqual(H.glossary_hints(['日本擬修非核三原則']), [])
        self.assertEqual(H.glossary_hints(['核三重啟']), ['核三→第3原発'])
        self.assertEqual(H.glossary_hints(['總統府秘書長潘孟安今出訪']), [])
        self.assertEqual(H.glossary_hints(['China keeps LPR unchanged']), [])
        self.assertEqual(H.glossary_hints(['China anti-graft watchdog expels official']), [])

    def test_a_longer_term_wins_at_the_same_place(self):
        hints = H.glossary_hints(['대법원장 탄핵소추 파문'])
        self.assertIn('탄핵소추→弾劾訴追', hints)
        self.assertNotIn('탄핵→弾劾', hints)

    def test_hints_go_to_the_model_with_the_batch(self):
        seen = {}

        def fake(server, body):
            seen['system'] = body['messages'][0]['content']
            return answer([(1, 'ロシア軍、ヘルソンに誘導爆弾')])
        with mock.patch.object(H, 'chat', fake):
            H.translate_batch('http://x', ['Russia bombs Kherson'])
        self.assertIn('語の訳', seen['system'])
        self.assertIn('Kherson→ヘルソン', seen['system'])


class SaidOnly(unittest.TestCase):
    def test_north_korea_only_when_the_headline_says_so(self):
        self.assertFalse(valid('DPR reports attempted Ukrainian drone strike', '北朝鮮が無人機攻撃を報告'))
        self.assertTrue(valid('DPRK fires ballistic missile', '北朝鮮が弾道ミサイル発射'))
        self.assertTrue(valid('北韓連兩日發射短程彈道飛彈', '北朝鮮が2日連続で弾道ミサイルを発射'))
        self.assertTrue(valid('北, G20 목전 탄도미사일 도발', '北朝鮮、G20直前に弾道ミサイル'))

    def test_chinese_place_names_are_not_kept(self):
        self.assertFalse(valid('Congress probes Iran school blast', '議会、伊朗学校爆発を調査'))
        self.assertTrue(valid('Congress probes Iran school blast', '議会、イランの学校爆発を調査'))
        self.assertTrue(valid('Vietnam Defense Expo opens', 'ベトナム防衛展が開幕'))

    def test_yen_only_when_the_headline_says_so(self):
        self.assertFalse(valid('「馬德」涉國安法獲50萬交保', '「馬徳」が国家安全法違反で50万円で保釈'))
        self.assertTrue(valid('「馬德」涉國安法獲50萬交保', '「馬徳」が国家安全法違反で50万台湾ドルで保釈'))
        self.assertTrue(valid('Yen slides past 160 per dollar', '円安が進み1ドル160円台に'))
        self.assertTrue(valid('Leaders hold roundtable on Gaza', 'ガザめぐり首脳が円卓会議'))
        self.assertTrue(valid('Talks went smoothly', '協議は円滑に進む'))

    def test_a_lone_north_counts_in_korean_headlines_only(self):
        self.assertTrue(valid('北, 탄도미사일 발사', '北朝鮮、弾道ミサイル発射'))
        self.assertFalse(valid('台北市長出訪', '北朝鮮の市長が訪問'))
        self.assertFalse(valid('北約秘書長訪問法國', '北朝鮮総書記がフランス訪問'))



class MarksAndScripts(unittest.TestCase):
    def test_other_scripts_are_not_kept(self):
        self.assertFalse(valid('Russia, CSTO still Armenia\'s only real security guarantors',
                               'ロシアとCSTOのみがアルメニアの安全保障の गारंटर'))
        self.assertFalse(valid('Kremlin says', 'Кремль 発表'))
        self.assertFalse(valid("Albania's Rama visits", 'アلبانياのラマ首相が訪問'))

    def test_yonhap_update_marks_come_from_the_original(self):
        self.assertEqual(H.update_mark('임웅순 청문보고서…(종합)', 'イム氏の報告書（合同3報）'), 'イム氏の報告書（総合）')
        self.assertEqual(H.update_mark('北, G20 목전 도발(종합3보)', '北朝鮮、G20直前に挑発（総合3報）'), '北朝鮮、G20直前に挑発（総合第3報）')
        self.assertEqual(H.update_mark('속보 (2보)', '速報'), '速報（第2報）')
        self.assertEqual(H.update_mark('China drills (2026)', '中国が演習（2026）'), '中国が演習（2026）')
        self.assertEqual(H.update_mark('중국 발표(2보)', '中国の発表（新華社通信報道）'), '中国の発表（新華社通信報道）（第2報）')
        self.assertEqual(H.update_mark('도발(종합2보)', '挑発（総合2報）。'), '挑発（総合第2報）')
        self.assertEqual(H.update_mark('도발(종합2보)', '挑発［総合2報］'), '挑発（総合第2報）')
        self.assertEqual(H.update_mark('발표(1보)', '発表'), '発表（第1報）')
        self.assertEqual(H.update_mark('발표(보)', '発表'), '発表')
        self.assertEqual(H.update_mark('발표()', '発表'), '発表')

    def test_saved_translations_get_the_mark(self):
        with tempfile.TemporaryDirectory() as out:
            title = '北, 탄도미사일 도발(종합2보)'
            with open(out + '/cache.json', 'w', encoding='utf-8') as f:
                json.dump({'items': {H.key(title): {'o': title, 't': '北朝鮮、弾道ミサイル挑発（総合2報）', 'seen': NOW}}}, f, ensure_ascii=False)
            with mock.patch.object(H, 'get_json', return_value={'records': [{'title': title, 'source': 'yna'}]}), \
                    mock.patch.object(H, 'chat', side_effect=AssertionError('no model call')):
                self.assertEqual(H.main(['--out', out, '--model', 'm']), 0)
            pub = json.load(open(out + '/headlines-ja.json', encoding='utf-8'))
            self.assertEqual(pub['items'][0]['translated'], '北朝鮮、弾道ミサイル挑発（総合第2報）')

    def test_korean_labels(self):
        self.assertEqual(H.labelled('[영상] 미 공군 APKWS 도입', '映像：米空軍がAPKWS導入'), '［映像］米空軍がAPKWS導入')
        self.assertEqual(H.labelled('[북한단신] 자강도 발전소', '北朝鮮短信：慈江道に発電所'), '［北朝鮮短信］慈江道に発電所')


if __name__ == '__main__':
    unittest.main()
